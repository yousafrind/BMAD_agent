"""
bmad-engine demo — end-to-end fitness app product brief

This script demonstrates using bmad-engine as a Python library to:
  1. Initialize the engine
  2. Create (or reuse) a project
  3. Discover available skills
  4. Run the `bmad-product-brief` stage-based workflow
  5. Handle every event type the engine emits
  6. Inspect the produced artifact
  7. Generate a handoff package

Usage:
    # Install dependencies first
    pip install -e .

    # Set your LLM key
    export DEEPSEEK_API_KEY="sk-..."

    # Run
    python examples/demo.py

    # Skip LLM calls (dry-run — shows structure, no API calls)
    python examples/demo.py --dry-run

    # Use a specific storage dir
    python examples/demo.py --storage-dir ./my-storage
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import textwrap
from pathlib import Path


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--storage-dir",
        default=os.path.expanduser("~/.bmad-engine"),
        help="Engine storage directory (default: ~/.bmad-engine)",
    )
    parser.add_argument(
        "--project-name",
        default="fitness-app-demo",
        help="Project name (default: fitness-app-demo)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Skip actual LLM calls — useful for testing the demo script itself",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="Always choose 'Continue' at menus; skip all user-input prompts",
    )
    return parser.parse_args()


# ---------------------------------------------------------------------------
# Rich printing helpers  (graceful fallback if rich is not installed)
# ---------------------------------------------------------------------------

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
    _console = Console()

    def _header(title: str) -> None:
        _console.rule(f"[bold cyan]{title}[/bold cyan]")

    def _success(msg: str) -> None:
        _console.print(f"[bold green][OK][/bold green] {msg}")

    def _info(msg: str) -> None:
        _console.print(f"[dim]{msg}[/dim]")

    def _warn(msg: str) -> None:
        _console.print(f"[yellow][!][/yellow]  {msg}")

    def _error(msg: str) -> None:
        _console.print(f"[bold red][ERR][/bold red] {msg}")

except ImportError:
    def _header(title: str) -> None:
        print(f"\n{'='*60}\n  {title}\n{'='*60}")
    def _success(msg: str) -> None:
        print(f"[OK] {msg}")
    def _info(msg: str) -> None:
        print(f"     {msg}")
    def _warn(msg: str) -> None:
        print(f"[!]  {msg}")
    def _error(msg: str) -> None:
        print(f"[ERR] {msg}")


# ---------------------------------------------------------------------------
# Event handler
# ---------------------------------------------------------------------------

async def handle_events(
    session_row,
    initial_input: str | None,
    input_queue: asyncio.Queue,
    *,
    db_session,
    files,
    manifest,
    llm,
    project_row,
    non_interactive: bool,
) -> str:
    """Stream events from a skill session and react to each type.

    User replies are pushed into *input_queue* — the engine's handlers
    await that queue rather than reading from the session row directly.
    """
    from bmad_engine.orchestrator.router import route_skill
    from bmad_engine.events import (
        ArtifactCreated,
        CascadeNotice,
        ConfirmRequired,
        DocSectionComplete,
        DocStreamToken,
        MenuPresented,
        PhaseAdvanced,
        SkillComplete,
        SkillError,
        SubSkillComplete,
        SubSkillInvoked,
        UserInputRequired,
    )

    buffer: list[str] = []
    section_count = 0

    async for event in route_skill(
        session_row,
        initial_input,
        input_queue,
        db_session=db_session,
        files=files,
        manifest=manifest,
        llm=llm,
        project_row=project_row,
    ):

        # ── Streaming tokens ──────────────────────────────────────────────
        if isinstance(event, DocStreamToken):
            sys.stdout.write(event.token)
            sys.stdout.flush()
            buffer.append(event.token)

        # ── Section boundary ──────────────────────────────────────────────
        elif isinstance(event, DocSectionComplete):
            section_count += 1
            sys.stdout.write("\n")
            _info(f"  [section {section_count} complete: {event.section or 'unnamed'}]")

        # ── New artifact created ──────────────────────────────────────────
        elif isinstance(event, ArtifactCreated):
            _success(f"Artifact created: {event.artifact_type} ({event.artifact_id[:8]}...)")

        # ── Sub-skill dispatched ──────────────────────────────────────────
        elif isinstance(event, SubSkillInvoked):
            _header(f"Sub-skill: {event.sub_skill_name}")

        elif isinstance(event, SubSkillComplete):
            _info(f"Sub-skill finished (session {event.sub_session_id[:8]}...)")

        # ── Menu presented ────────────────────────────────────────────────
        elif isinstance(event, MenuPresented):
            sys.stdout.write("\n")
            _header("Menu")
            for item in event.menu:
                code = item.get("code", "?")
                desc = item.get("description", "")
                _info(f"  [{code}] {desc}")

            if non_interactive:
                choice = next(
                    (m["code"] for m in event.menu if m.get("code") == "C"),
                    event.menu[0]["code"] if event.menu else "C",
                )
                _info(f"(non-interactive: choosing [{choice}])")
            else:
                choice = input("Choice: ").strip() or "C"

            await input_queue.put(choice)

        # ── User input required ───────────────────────────────────────────
        elif isinstance(event, UserInputRequired):
            sys.stdout.write("\n")
            _header("Input Required")
            print(event.question)

            if non_interactive:
                _info("(non-interactive: pressing Enter)")
                answer = ""
            else:
                answer = input("> ").strip()

            await input_queue.put(answer)

        # ── Confirm required ──────────────────────────────────────────────
        elif isinstance(event, ConfirmRequired):
            sys.stdout.write("\n")
            _header("Confirmation Required")
            if event.context:
                print(textwrap.fill(event.context, width=80))
            print(event.question)

            if non_interactive:
                _info("(non-interactive: approving)")
                answer = "approve"
            else:
                answer = input("[approve/refine]: ").strip() or "approve"

            await input_queue.put(answer)

        # ── Cascade notice ────────────────────────────────────────────────
        elif isinstance(event, CascadeNotice):
            _warn(
                f"Cascade: {event.source_artifact_type} change affects "
                f"{event.affected_count} downstream artifact(s)."
            )

        # ── Phase advanced ────────────────────────────────────────────────
        elif isinstance(event, PhaseAdvanced):
            _success(f"Phase advanced: {event.old_phase} -> {event.new_phase}")

        # ── Skill complete ────────────────────────────────────────────────
        elif isinstance(event, SkillComplete):
            sys.stdout.write("\n")
            _success("Skill complete!")
            if event.artifacts:
                _info(f"Artifacts: {event.artifacts}")
            break

        # ── Skill error ───────────────────────────────────────────────────
        elif isinstance(event, SkillError):
            sys.stdout.write("\n")
            _error(f"Skill error: {event.message}")
            break

    return "".join(buffer)


# ---------------------------------------------------------------------------
# Dry-run mode: show structure without calling the LLM
# ---------------------------------------------------------------------------

async def run_dry(project, engine) -> None:
    """Show project structure and skill list without making any LLM calls."""
    _header("Project")
    _info(f"  Name:         {project.name}")
    _info(f"  ID:           {project.id}")
    _info(f"  Phase:        {project.phase}")
    _info(f"  Track:        {project.methodology_track}")
    _info(f"  Modules:      {', '.join(project.installed_modules)}")
    _info(f"  Skills root:  {project.bmad_skills_root}")
    _info(f"  Output root:  {project.output_root}")

    _header("Skill Discovery")
    skills = project.list_skills()
    _info(f"  Total skills: {len(skills)}")

    by_kind: dict[str, list] = {}
    for s in skills:
        by_kind.setdefault(s.kind, []).append(s)

    for kind, ks in sorted(by_kind.items()):
        _info(f"\n  [{kind}] ({len(ks)} skills)")
        for s in ks[:5]:
            desc = (s.description or "")[:60]
            _info(f"    {s.name:40s} {desc}")
        if len(ks) > 5:
            _info(f"    ... and {len(ks) - 5} more")

    _header("Sample Skill Detail: bmad-create-prd")
    prd_skill = project.get_skill("bmad-create-prd")
    if prd_skill:
        _info(f"  Kind:  {prd_skill.kind}")
        _info(f"  Steps: {prd_skill.steps}")
        if prd_skill.capability:
            _info(f"  Phase: {prd_skill.capability.phase}")
            _info(f"  After: {prd_skill.capability.after}")
    else:
        _warn("  bmad-create-prd not found — project may not be provisioned yet")

    _header("Dry Run Complete")
    _info("No LLM calls were made. Set DEEPSEEK_API_KEY and re-run without --dry-run to generate real artifacts.")


# ---------------------------------------------------------------------------
# Storage initializer
# ---------------------------------------------------------------------------

def _ensure_initialized(storage_dir: Path) -> None:
    """Create storage directory and apply Alembic migrations if needed.

    Mirrors the logic of `bmad-engine init` so the demo is self-contained.
    """
    db_path = storage_dir / "engine.db"
    if db_path.exists():
        return  # already initialized

    from alembic import command
    from alembic.config import Config

    storage_dir.mkdir(parents=True, exist_ok=True)
    (storage_dir / "projects").mkdir(parents=True, exist_ok=True)

    # Walk up to the repo root to find alembic.ini
    here = Path(__file__).resolve()
    repo_root: Path | None = None
    for parent in [here, *here.parents]:
        if (parent / "alembic.ini").exists():
            repo_root = parent
            break
    if repo_root is None:
        raise RuntimeError(
            "Could not locate alembic.ini. Run 'bmad-engine init' manually first."
        )

    sync_db_url = f"sqlite:///{db_path.as_posix()}"
    alembic_cfg = Config(str(repo_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(repo_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", sync_db_url)
    alembic_cfg.attributes["configure_logger"] = False  # suppress Alembic logging

    command.upgrade(alembic_cfg, "head")
    _success(f"Storage initialized at {storage_dir}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def main(args: argparse.Namespace) -> None:
    from bmad_engine import Engine
    from bmad_engine.db.repositories import (
        SkillSessionRepository,
        PlanningDocumentRepository,
    )

    storage_dir = Path(args.storage_dir).expanduser().resolve()

    # ── 1. Engine setup ───────────────────────────────────────────────────
    _header("1. Engine Setup")

    _ensure_initialized(storage_dir)

    llm_api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not llm_api_key and not args.dry_run:
        _error("DEEPSEEK_API_KEY is not set. Export it or use --dry-run.")
        sys.exit(1)

    engine = Engine(
        storage_dir=storage_dir,
        llm_api_key=llm_api_key or "dry-run-key",
    )
    _success(f"Engine initialized (storage: {storage_dir})")

    try:
        # ── 2. Project ────────────────────────────────────────────────────
        _header("2. Project")

        project = await engine.get_project_by_name(args.project_name)
        if project is None:
            _info(f"Project '{args.project_name}' not found — creating it now…")
            _info("This runs 'npx bmad-method install' and takes ~60 seconds.")
            project = await engine.create_project(
                name=args.project_name,
                description="A fitness app for busy parents who travel for work",
                user_name="Jordan",
                communication_language="English",
                document_output_language="English",
                installed_modules=["bmm", "tea"],
                methodology_track="full",
            )
            _success(f"Created project {project.id}")
        else:
            _success(f"Reusing existing project {project.id}")

        # ── 3. Dry run ────────────────────────────────────────────────────
        if args.dry_run:
            await run_dry(project, engine)
            return

        # ── 4. Skill discovery ────────────────────────────────────────────
        _header("3. Skill Discovery")
        skills = project.list_skills()
        _success(f"Found {len(skills)} skills")

        workflow_skills = project.list_skills(kind="stage_workflow")
        _info(f"  Stage workflows: {[s.name for s in workflow_skills]}")

        step_skills = project.list_skills(kind="step_workflow")
        _info(f"  Step workflows:  {len(step_skills)} skills")

        agent_skills = project.list_skills(kind="agent")
        _info(f"  Agent personas:  {[s.name for s in agent_skills]}")

        # ── 5. Run product brief ──────────────────────────────────────────
        _header("4. Running bmad-product-brief")
        _info("Skill: stage_workflow | Produces: planning-artifacts/product-brief.md")
        _info("")

        from bmad_engine.bmad.manifest import ManifestRegistry
        from bmad_engine.bmad.skills import SkillLoader

        INITIAL_INPUT = (
            "A fitness app for busy parents who travel for work. "
            "Short 10-15 minute workouts, hotel-room friendly, "
            "calendar-aware reminders, and a community of fellow traveling parents."
        )

        # Build the objects route_skill() requires
        skills_root = Path(project.bmad_skills_root)
        manifest = ManifestRegistry(skills_root)
        manifest.load()
        files = SkillLoader(skills_root)
        input_queue: asyncio.Queue = asyncio.Queue()

        async with engine._session_factory() as db:
            session_repo = SkillSessionRepository(db)

            skill_info = manifest.get_skill("bmad-product-brief")
            skill_kind = skill_info.kind if skill_info else "stage_workflow"

            session_row = await session_repo.create(
                project_id=project.id,
                skill_name="bmad-product-brief",
                skill_kind=skill_kind,
            )
            _success(f"Session created: {session_row.id}")

            await handle_events(
                session_row,
                INITIAL_INPUT,
                input_queue,
                db_session=db,
                files=files,
                manifest=manifest,
                llm=engine.llm,
                project_row=project._row,
                non_interactive=args.non_interactive,
            )
            await db.commit()

        # ── 6. Inspect the artifact ───────────────────────────────────────
        _header("5. Inspecting the Output Artifact")

        async with engine._session_factory() as db:
            doc_repo = PlanningDocumentRepository(db)
            brief = await doc_repo.get(project_id=project.id, doc_type="brief")

        if brief:
            _success(f"PlanningDocument: doc_type=brief, status={brief.status}, version={brief.version}")
            _info(f"File: {brief.output_path}")
            output_path = Path(brief.output_path)
            if output_path.exists():
                content = output_path.read_text(encoding="utf-8")
                _info(f"File size: {len(content):,} characters")
                _info("First 400 characters:")
                print()
                print(textwrap.indent(content[:400], "    "))
                print("    ...")
            else:
                _warn("Output file does not exist on disk (artifact was stored in DB only)")
        else:
            _warn("No 'brief' PlanningDocument found — the skill may not have completed successfully")

        # ── 7. List all sessions ──────────────────────────────────────────
        _header("6. Session History")

        async with engine._session_factory() as db:
            all_sessions = await SkillSessionRepository(db).list_for_project(project.id)

        _info(f"Total sessions: {len(all_sessions)}")
        for s in all_sessions[-5:]:       # show the last 5
            _info(f"  {s.id[:8]}...  {s.skill_name:35s}  {s.status}")

        # ── 8. Handoff package ────────────────────────────────────────────
        _header("7. Handoff Package")

        from bmad_engine.handoff.packager import HandoffPackageRepository, build_snapshot
        from bmad_engine.handoff.zip_builder import build_handoff_zip

        async with engine._session_factory() as db:
            snapshot, artifact_count = await build_snapshot(project.id, db)
            pkg_repo = HandoffPackageRepository(db)
            version = await pkg_repo.next_version(project.id)

            zip_bytes = build_handoff_zip(
                snapshot=snapshot,
                artifact_count=artifact_count,
                project_name=project.name,
                version=version,
            )

        zip_filename = f"handoff-{project.name}-v{version}.zip"
        zip_path = Path(".") / zip_filename
        zip_path.write_bytes(zip_bytes)

        _success(f"Handoff package written: {zip_path} ({len(zip_bytes):,} bytes)")
        _info(f"Artifact counts: {artifact_count}")

    finally:
        await engine.close()

    # ── Done ──────────────────────────────────────────────────────────────
    _header("Demo Complete")
    _success("All steps finished.")
    print()
    _info("Next steps:")
    _info("  bmad-engine skill run bmad-create-prd --project fitness-app-demo ...")
    _info("  bmad-engine skill run bmad-create-architecture --project fitness-app-demo ...")
    _info("  bmad-engine skill run bmad-create-epics-and-stories --project fitness-app-demo ...")
    _info("  bmad-engine handoff generate --project fitness-app-demo ...")


if __name__ == "__main__":
    asyncio.run(main(_parse_args()))
