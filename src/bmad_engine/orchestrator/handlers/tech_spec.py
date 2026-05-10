"""Tech-spec handler — runs bmad-quick-dev and similar skills.

Context strategy
----------------
Rather than injecting every artifact on every LLM call (token-expensive and
noisy), the handler:

1. Extracts intent from *initial_input* using cheap rule-based matching.
2. Loads only the artifacts that are relevant to that intent:
   - Planning docs (brief, PRD, architecture) — always, capped at 2 000 chars each
   - Sprint YAML — always, full (it is already a compact structured summary)
   - Target story — full content if a specific story/sprint+position was identified
   - Other stories — title + slug one-liners only (not full content)
   - Epics — name + slug one-liners (full content only for the target story's epic)
3. Builds the context ONCE before the conversation loop; conversation_history
   carries the back-and-forth.  The loop itself is unchanged.
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession

from bmad_engine.bmad.frontmatter import parse_frontmatter
from bmad_engine.bmad.manifest import ManifestRegistry
from bmad_engine.bmad.skills import SkillLoader
from bmad_engine.bmad.variables import substitute_vars
from bmad_engine.db.models import (
    Epic,
    Project as ProjectRow,
    SkillSession as SkillSessionRow,
    Sprint,
    Story,
)
from bmad_engine.db.repositories import (
    ConversationTurnRepository,
    EpicRepository,
    PlanningDocumentRepository,
    SkillSessionRepository,
    SprintRepository,
    StoryRepository,
    TechSpecRepository,
)
from bmad_engine.events import (
    ArtifactCreated,
    DocStreamToken,
    MenuPresented,
    SkillComplete,
    SkillError,
    UserInputRequired,
)
from bmad_engine.llm.client import LlmClient
from bmad_engine.orchestrator.activation import activate_skill
from bmad_engine.orchestrator.parser import parse_skill_output, parse_tech_spec_from_response
from bmad_engine.orchestrator.prompts import build_stage_prompt
from bmad_engine.orchestrator.scrubber import scrub

# Skills handled by TechSpecHandler
_TECH_SPEC_SKILLS: frozenset[str] = frozenset({
    "bmad-quick-dev",
    "bmad-create-tech-spec",
})

# A complete tech spec requires multiple distinct sections and is long enough
# that it cannot be a greeting or a clarifying question.
_SPEC_SECTION_RE = re.compile(r"^#{1,3}\s+\S", re.MULTILINE)
_SPEC_MIN_SECTIONS = 3   # at least 3 heading sections
_SPEC_MIN_LENGTH = 600   # and at least 600 chars

# Max chars per planning document before truncation
_PLAN_DOC_MAX_CHARS = 2_000

# Planning doc types to inject as upstream context (in priority order).
_PLAN_DOC_LABELS: list[tuple[str, str]] = [
    ("brief", "Product Brief"),
    ("prd", "Product Requirements Document"),
    ("architecture", "Architecture"),
    ("ux-spec", "UX Design"),
    ("research", "Research"),
]

# ── Intent extraction ──────────────────────────────────────────────────────

_ORDINAL_MAP = {
    "first": 0, "1st": 0,
    "second": 1, "2nd": 1,
    "third": 2, "3rd": 2,
    "fourth": 3, "4th": 3,
    "fifth": 4, "5th": 4,
}

# Matches "sprint 1", "sprint-2", "sprint2"
_SPRINT_NUM_RE = re.compile(r"sprint[\s\-]*(\d+)", re.IGNORECASE)
# Matches "first sprint", "second sprint"
_SPRINT_ORD_RE = re.compile(
    r"(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)\s+sprint",
    re.IGNORECASE,
)
# Matches "first story", "2nd story", "story 3"
_STORY_ORD_RE = re.compile(
    r"(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)\s+story"
    r"|story\s+(\d+)\b",
    re.IGNORECASE,
)
# Matches a kebab-case story slug referenced in text
_STORY_SLUG_RE = re.compile(r"\b([a-z][a-z0-9]+-[a-z][a-z0-9-]{2,})\b")


def _extract_intent(text: str | None) -> dict:
    """Rule-based intent extraction — no LLM call required.

    Returns a dict with any of:
      sprint_seq   int   — 1-based sprint sequence number
      story_index  int   — 0-based position within the sprint/story list
      story_slug   str   — explicit story slug mentioned in text
    """
    if not text:
        return {}

    intent: dict = {}
    tl = text.lower()

    # Sprint number
    m = _SPRINT_NUM_RE.search(tl)
    if m:
        intent["sprint_seq"] = int(m.group(1))
    else:
        m = _SPRINT_ORD_RE.search(tl)
        if m:
            intent["sprint_seq"] = _ORDINAL_MAP.get(m.group(1).lower(), 0) + 1

    # Story position / ordinal
    m = _STORY_ORD_RE.search(tl)
    if m:
        if m.group(1):                          # "first story" etc.
            intent["story_index"] = _ORDINAL_MAP.get(m.group(1).lower(), 0)
        elif m.group(2):                        # "story 2"
            intent["story_index"] = int(m.group(2)) - 1

    # Explicit story slug
    for candidate in _STORY_SLUG_RE.findall(tl):
        # Skip common false positives
        if candidate not in {"sprint-1", "sprint-2", "step-01", "tech-spec"}:
            intent["story_slug"] = candidate
            break

    return intent


# ── Context builder ────────────────────────────────────────────────────────


def _truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"\n\n*[truncated — {len(text) - max_chars} chars omitted]*"


def _build_context(
    intent: dict,
    plan_doc_parts: list[tuple[str, str]],
    sprints: list[Sprint],
    epics: list[Epic],
    stories: list[Story],
) -> str | None:
    """Assemble targeted context.

    Sections (in order):
      1. Planning docs — always, each capped at _PLAN_DOC_MAX_CHARS
      2. Sprint status — always full YAML (compact by nature)
      3. Story index — title+slug one-liner list; then full content for
         the target story (if resolved); other stories titles-only
      4. Epics — name+slug one-liners; full content only for target story's epic
    """
    parts: list[str] = []

    # 1. Planning docs (capped)
    for label, content in plan_doc_parts:
        parts.append(f"### {label}\n\n{_truncate(content, _PLAN_DOC_MAX_CHARS)}")

    # 2. Sprint YAML — full (already a concise structured summary)
    if sprints:
        sprint_blocks: list[str] = []
        for sp in sorted(sprints, key=lambda s: s.sequence):
            body = sp.sprint_status_yaml.strip() if sp.sprint_status_yaml else f"status: {sp.status}"
            sprint_blocks.append(f"#### Sprint {sp.sequence}: {sp.name}\n\n{body}")
        parts.append("### Sprint Status\n\n" + "\n\n---\n\n".join(sprint_blocks))

    # Resolve which story to load in full, based on intent
    target_story: Story | None = None
    sprint_seq = intent.get("sprint_seq")
    story_index = intent.get("story_index")
    story_slug = intent.get("story_slug")

    if story_slug:
        # Explicit slug match
        target_story = next((s for s in stories if s.slug == story_slug), None)

    if target_story is None and sprint_seq is not None:
        # Find stories belonging to the referenced sprint via slug prefix or
        # sequence. Sprint YAML typically lists slugs under its heading.
        # Heuristic: look for sprint stories referenced in the sprint's YAML.
        sprint = next((sp for sp in sprints if sp.sequence == sprint_seq), None)
        if sprint and sprint.sprint_status_yaml:
            yaml_text = sprint.sprint_status_yaml
            # Story slugs are bullet items in the YAML
            slug_candidates = re.findall(r"[-*]\s+([a-z][a-z0-9-]{2,})", yaml_text)
            sprint_stories = [s for s in stories if s.slug in slug_candidates]
            if not sprint_stories:
                # Fallback: any story whose slug contains the sprint number
                sprint_stories = stories  # use all, ordering by sequence
            idx = story_index if story_index is not None else 0
            if sprint_stories and idx < len(sprint_stories):
                target_story = sprint_stories[idx]
            elif sprint_stories:
                target_story = sprint_stories[0]

    if target_story is None and story_index is not None and stories:
        # Position-only reference with no sprint qualifier
        idx = story_index if story_index < len(stories) else 0
        target_story = stories[idx]

    # 3. Stories section
    if stories:
        story_lines = "\n".join(
            f"- **{s.slug}**: {s.title}"
            + (" ← target" if target_story and s.id == target_story.id else "")
            for s in stories
        )
        parts.append(f"### Story Index\n\n{story_lines}")

        if target_story:
            content = target_story.content or f"# {target_story.title}"
            parts.append(
                f"### Full Story: {target_story.slug} — {target_story.title}\n\n"
                f"{content.strip()}"
            )

    # 4. Epics section
    if epics:
        # Find target story's epic for full content
        target_epic_id = getattr(target_story, "epic_id", None) if target_story else None
        epic_lines = "\n".join(f"- **{e.slug}**: {e.name}" for e in epics)
        parts.append(f"### Epic Index\n\n{epic_lines}")

        if target_epic_id:
            te = next((e for e in epics if e.id == target_epic_id), None)
            if te:
                ec = te.content or f"# {te.name}\n\n{te.description or ''}"
                parts.append(f"### Full Epic: {te.slug} — {te.name}\n\n{ec.strip()}")

    return "\n\n---\n\n".join(parts) if parts else None


# ── Spec-complete heuristic ────────────────────────────────────────────────


def _looks_like_complete_spec(response: str) -> bool:
    """Return True only when the response looks like a real finished tech spec.

    Requires ALL of:
      - At least 3 markdown headings (## or ###)
      - At least 600 chars of total content
      - Last non-blank line does NOT end with '?' (questions are not specs)
    """
    stripped = response.strip()
    if len(stripped) < _SPEC_MIN_LENGTH:
        return False
    if len(_SPEC_SECTION_RE.findall(stripped)) < _SPEC_MIN_SECTIONS:
        return False
    last_line = next(
        (line.strip() for line in reversed(stripped.splitlines()) if line.strip()),
        "",
    )
    return not last_line.endswith("?")


# ── Handler ────────────────────────────────────────────────────────────────


class TechSpecHandler:
    """Runs a quick-dev or tech-spec skill, producing a TechSpec row.

    Context is built once from intent-extracted, targeted artifact data.
    The conversation loop is a plain while-True that keeps going until the
    LLM emits a real spec or the user abandons the session.
    """

    def __init__(
        self,
        db_session: AsyncSession,
        files: SkillLoader,
        manifest: ManifestRegistry,
        llm: LlmClient,
        project_row: ProjectRow,
    ) -> None:
        self._db = db_session
        self._files = files
        self._manifest = manifest
        self._llm = llm
        self._project = project_row

    async def run(
        self,
        session_row: SkillSessionRow,
        initial_input: str | None,
        input_queue: asyncio.Queue,
    ) -> AsyncIterator:
        session_repo = SkillSessionRepository(self._db)
        turn_repo = ConversationTurnRepository(self._db)
        spec_repo = TechSpecRepository(self._db)
        doc_repo = PlanningDocumentRepository(self._db)
        epic_repo = EpicRepository(self._db)
        story_repo = StoryRepository(self._db)
        sprint_repo = SprintRepository(self._db)

        skills_root = Path(self._project.bmad_skills_root)
        meta_root = Path(self._project.bmad_meta_root)

        activation = activate_skill(
            session_row.skill_name,
            session_row.skill_kind,
            skills_root,
            meta_root,
            self._project,
        )
        ctx = activation.ctx
        session_row.resolved_customization = activation.customization
        await session_repo.save(session_row)

        raw_md = self._files.skill_md(session_row.skill_name)
        _, skill_body = parse_frontmatter(raw_md)
        skill_body = substitute_vars(skill_body, ctx)

        # ── Extract intent and build targeted context (once, before loop) ──
        intent = _extract_intent(initial_input)

        plan_doc_parts: list[tuple[str, str]] = []
        for doc_type, label in _PLAN_DOC_LABELS:
            doc = await doc_repo.get(session_row.project_id, doc_type)
            if doc and doc.status in ("complete", "approved") and doc.content:
                plan_doc_parts.append((label, doc.content))

        sprints = await sprint_repo.list_for_project(session_row.project_id)
        epics = await epic_repo.list_for_project(session_row.project_id)
        stories = await story_repo.list_for_project(session_row.project_id)

        upstream_context = _build_context(intent, plan_doc_parts, sprints, epics, stories)

        # ── Seed conversation history ──────────────────────────────────────
        conversation_history: list[dict] = []
        if initial_input:
            await turn_repo.add(
                project_id=session_row.project_id,
                session_id=session_row.id,
                role="user",
                content=initial_input,
            )
            conversation_history.append({"role": "user", "content": initial_input})

        # ── Conversation loop ──────────────────────────────────────────────
        # Runs until LLM emits a real spec (or explicit skill_complete signal).
        # Context is fixed; conversation_history grows each turn.
        while True:
            messages = build_stage_prompt(
                skill_body,
                skill_body,
                ctx,
                conversation_history=conversation_history or None,
                upstream_context=upstream_context,
            )

            response_chunks: list[str] = []
            try:
                async for token in self._llm.stream(
                    messages,
                    agent_id=session_row.skill_name,
                    skill_kind="stage_workflow",
                ):
                    response_chunks.append(token)
                    yield DocStreamToken(token=token, doc_type="tech-spec")
            except Exception as exc:
                await session_repo.mark_error(session_row, str(exc))
                yield SkillError(message=str(exc))
                return

            response = scrub("".join(response_chunks))
            await turn_repo.add(
                project_id=session_row.project_id,
                session_id=session_row.id,
                role="assistant",
                content=response,
            )
            conversation_history.append({"role": "assistant", "content": response})

            parsed = parse_skill_output(
                response,
                expected=["user_input_required", "menu", "skill_complete"],
            )

            if parsed.kind == "skill_complete" or _looks_like_complete_spec(response):
                break

            if parsed.kind == "user_input_required":
                session_row.status = "suspended"
                session_row.suspended_reason = "SURFACE"
                session_row.pending_question = parsed.question
                await session_repo.save(session_row)
                yield UserInputRequired(question=parsed.question or "")

                user_reply: str = await input_queue.get()
                await turn_repo.add(
                    project_id=session_row.project_id,
                    session_id=session_row.id,
                    role="user",
                    content=user_reply,
                )
                conversation_history.append({"role": "user", "content": user_reply})
                session_row.status = "active"
                session_row.pending_question = None
                await session_repo.save(session_row)
                continue

            if parsed.kind == "menu" and parsed.menu:
                session_row.status = "suspended"
                session_row.suspended_reason = "MENU"
                session_row.pending_menu = parsed.menu
                await session_repo.save(session_row)
                yield MenuPresented(menu=parsed.menu)

                choice: str = await input_queue.get()
                await turn_repo.add(
                    project_id=session_row.project_id,
                    session_id=session_row.id,
                    role="user",
                    content=choice,
                )
                conversation_history.append({"role": "user", "content": choice})
                session_row.status = "active"
                session_row.pending_menu = None
                await session_repo.save(session_row)
                continue

            # Default: LLM responded but it is not a spec yet.
            # Surface the model's actual text as the question so the user
            # sees the real response rather than a hardcoded fallback message.
            session_row.status = "suspended"
            session_row.suspended_reason = "SURFACE"
            await session_repo.save(session_row)
            yield UserInputRequired(question=response)

            user_reply = await input_queue.get()
            await turn_repo.add(
                project_id=session_row.project_id,
                session_id=session_row.id,
                role="user",
                content=user_reply,
            )
            conversation_history.append({"role": "user", "content": user_reply})
            session_row.status = "active"
            await session_repo.save(session_row)

        # ── Persist ────────────────────────────────────────────────────────
        spec_data = parse_tech_spec_from_response(response)

        impl_dir = (
            Path(ctx.implementation_artifacts)
            if ctx.implementation_artifacts
            else Path(ctx.planning_artifacts).parent / "implementation-artifacts"
        )
        specs_dir = impl_dir / "tech-specs"
        try:
            specs_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

        spec_path = str(specs_dir / f"{spec_data['slug']}.md")

        spec_row = await spec_repo.create(
            project_id=session_row.project_id,
            slug=spec_data["slug"],
            title=spec_data["title"],
            content=spec_data["content"],
            output_path=spec_path,
            parent_session_id=session_row.id,
        )

        try:
            Path(spec_path).write_text(spec_data["content"], encoding="utf-8")
        except OSError:
            pass

        session_row.target_artifact_type = "tech-spec"
        session_row.target_artifact_id = spec_row.id
        await session_repo.mark_complete(session_row)

        yield ArtifactCreated(artifact_type="tech-spec", artifact_id=spec_row.id)
        yield SkillComplete(
            artifacts=[{"type": "tech-spec", "id": spec_row.id, "path": spec_path}]
        )
