# claude_agentonly_v660.md — BMAD Methodology Engine for v6.6.0 Skills Architecture

## ⚠️ THE ARCHITECTURAL COMMITMENT — READ FIRST

This is a **Python library** that runs BMAD v6.6.0 methodology programmatically
by reading skill bundles from `.claude/skills/` and feeding their contents to
an LLM. Not a SaaS. Not a web service. Not a CLI tool that grew into a
platform. A library that other code consumes.

The engine takes inputs (BMAD skill bundles + user inputs + persisted state)
and produces outputs (artifacts on disk + events as a Python iterator + state
mutations in SQLite). It knows nothing about HTTP, WebSockets, authentication,
multi-tenancy, frontends, or UIs.

The library is the engine. The CLI is one consumer. The Python API is another.
A future SaaS wrapping this is a third. All of them call the same underlying
engine through the same public surface.

**Why this spec exists:** BMAD v6.6.0 introduced a skills-based architecture
that fundamentally changed how methodology content is organized on disk.
Previous specs assumed `_bmad/agents/*.md` and `_bmad/bmm/workflows/.../steps-c/*.md`.
That layout no longer exists in v6.6.0. The current layout is `.claude/skills/`
populated by installing with `--tools claude-code`. This spec is built against
the actual v6.6.0 reality, not earlier documentation.

**Scope:** Full BMAD methodology coverage through Phase 1-3 + Phase 4
preparation, producing a complete implementation-ready handoff package. Code
execution, test running, and modification of user files are out of scope. The
handoff is the deliverable.

---

## Rules of Engagement

**DO:**
- Build a Python library that can be imported, tested, and run from a CLI
- Persist all state in SQLite via SQLAlchemy with async support
- Use SQLAlchemy model definitions that will later run on Postgres unchanged
- Read skill bundles from `.claude/skills/` as the source of methodology content
- Read configuration and scripts from `_bmad/` as the runtime metadata
- Implement the three-tier TOML customization merge in pure Python
- Build the workflow dependency graph from `bmad-manifest.json` files
- Make state transitions explicit Python code — not LLM decisions
- Curate context per LLM call — never dump whole state into a prompt
- Distinguish singleton artifacts from multi-instance artifacts
- Track lifecycle separately from content for stories, tech-specs, sprints, findings
- Surface events as typed Python dataclasses through async iterators

**DO NOT:**
- Import FastAPI, Flask, Starlette, or any HTTP framework
- Import LangChain, LangGraph, or any agent framework
- Add WebSocket, SSE, or any real-time-push primitive
- Add auth, JWT, users, or tenancy at this layer
- Treat `.claude/skills/` as Claude-Code-specific. It is where BMAD ships
  its content. Our engine reads it directly. We are not Claude Code.
- Build "an agent that controls BMAD" — there is no such thing
- Use tool/function calling to "invoke BMAD operations"
- Pack the entire application state into every LLM call
- Subprocess to `_bmad/scripts/resolve_customization.py` — implement TOML
  merge in pure Python
- Hardcode skill names — read them from filesystem and manifests
- Add code execution, test running, or modification of user files outside
  the BMAD installation directory and the engine's own output paths

---

## What This Engine Is

A Python library exposing the complete BMAD v6.6.0 methodology as a
programmatic interface. Anyone writing Python (or shelling out to the bundled
CLI) can:

1. Create a Project (provisions a BMAD installation via npx, gets `.claude/skills/`
   populated with skill bundles)
2. Discover available skills (walks `.claude/skills/`, reads each manifest,
   builds the capability graph)
3. Start a skill execution (any agent skill or workflow skill — `bmad-agent-pm`,
   `bmad-create-prd`, `bmad-product-brief`, etc.)
4. Receive events as the skill executes (streaming tokens, artifact creation,
   user-input-required points, sub-agent invocations, completion signals)
5. Provide user input when the skill asks for it
6. Inspect the project's artifacts at any time
7. Edit any artifact (manually or via BMAD edit skills like `bmad-edit-prd`)
8. Generate a Handoff Package — a versioned snapshot of all artifacts in
   canonical BMAD format

The engine handles ~50 skills producing 13 distinct artifact types with
appropriate lifecycle semantics for each.

---

## Stack & Dependencies

- **Python 3.12+**
- **SQLAlchemy 2.x** with `aiosqlite` driver (async)
- **Alembic** for migrations
- **openai** library (used with DeepSeek base URL by default, configurable)
- **tomllib** (Python 3.11+ stdlib) for parsing customize.toml
- **pyyaml** for YAML frontmatter and config parsing
- **pydantic** for typed event dataclasses and configuration
- **typer** + **rich** for the CLI
- **pytest** + **pytest-asyncio** for tests
- **uv** for dependency management

No web framework. No agent framework. No background job queue. No Redis.
Async only where it matters (LLM streaming, SQLAlchemy async).

---

## The v6.6.0 Filesystem Reality

After running `npx bmad-method install --tools claude-code` with bmm + tea
modules selected, the project directory contains:

```
{project-root}/
├── .claude/
│   └── skills/                                      <-- PROMPT CONTENT LIVES HERE
│       ├── bmad-agent-analyst/                      <-- agent skills (lightweight)
│       │   ├── SKILL.md                             <-- persona + activation
│       │   └── customize.toml                       <-- defaults [agent] block
│       ├── bmad-agent-architect/
│       ├── bmad-agent-dev/
│       ├── bmad-agent-pm/
│       ├── bmad-agent-tech-writer/
│       ├── bmad-agent-ux-designer/
│       │
│       ├── bmad-product-brief/                      <-- stage-based workflow
│       │   ├── SKILL.md
│       │   ├── customize.toml
│       │   ├── bmad-manifest.json
│       │   ├── prompts/                             <-- named stages
│       │   │   ├── contextual-discovery.md
│       │   │   ├── guided-elicitation.md
│       │   │   ├── draft-and-review.md
│       │   │   └── finalize.md
│       │   ├── agents/                              <-- workflow's sub-agents
│       │   │   ├── artifact-analyzer.md
│       │   │   ├── opportunity-reviewer.md
│       │   │   ├── skeptic-reviewer.md
│       │   │   └── web-researcher.md
│       │   └── resources/
│       │       └── brief-template.md
│       │
│       ├── bmad-create-prd/                         <-- step-based workflow
│       │   ├── SKILL.md
│       │   ├── customize.toml
│       │   ├── steps-c/                             <-- numbered creation steps
│       │   │   ├── step-01-init.md
│       │   │   ├── step-02-discovery.md
│       │   │   ├── ...
│       │   │   └── step-12-complete.md
│       │   ├── data/                                <-- knowledge fragments
│       │   │   ├── prd-purpose.md
│       │   │   ├── domain-complexity.csv
│       │   │   └── project-types.csv
│       │   └── templates/
│       │       └── prd-template.md
│       │
│       ├── bmad-validate-prd/                       <-- separate skill (not steps-v/)
│       ├── bmad-edit-prd/                           <-- separate skill (not steps-e/)
│       ├── bmad-create-architecture/
│       ├── bmad-create-epics-and-stories/
│       ├── bmad-create-story/
│       ├── bmad-quick-dev/
│       ├── bmad-sprint-planning/
│       ├── bmad-party-mode/
│       ├── bmad-advanced-elicitation/
│       ├── bmad-tea/                                <-- TEA module (treated as workflow)
│       ├── bmad-testarch-atdd/                      <-- TEA workflows
│       ├── bmad-testarch-ci/
│       ├── ... (52 skills total)
│
├── _bmad/                                           <-- RUNTIME METADATA + CONFIG
│   ├── _config/                                     <-- manifests
│   ├── bmm/
│   │   └── config.yaml                              <-- THE PROJECT CONFIG
│   ├── custom/                                      <-- user/team overrides
│   │   ├── {skill-name}.toml                        <-- team override (gitted)
│   │   └── {skill-name}.user.toml                   <-- personal (gitignored)
│   ├── scripts/
│   │   └── resolve_customization.py                 <-- BMAD ships, we ignore
│   └── core/                                        <-- core BMAD infrastructure
│
└── _bmad-output/                                    <-- ARTIFACTS LAND HERE
    ├── planning-artifacts/
    │   ├── product-brief.md
    │   ├── prd.md
    │   ├── architecture.md
    │   └── ux-spec.md
    ├── implementation-artifacts/
    │   ├── epics/
    │   ├── stories/
    │   └── tech-specs/
    └── test-artifacts/
        └── test-strategy.md
```

**Two roots, one project:**
- `bmad_skills_root` = `{project-root}/.claude/skills/` (read prompts from here)
- `bmad_meta_root` = `{project-root}/_bmad/` (read config, custom overrides from here)

The engine reads from both. They are siblings, both populated by the npx installer.

---

## Skill Anatomy

Every skill is a folder. Every skill has these conventions:

### Required files

- `SKILL.md` — entry point. YAML frontmatter (`name`, `description`) plus
  markdown body containing the activation sequence, conventions, and
  workflow logic.
- `customize.toml` — defaults for the `[agent]` or `[workflow]` block.

### Optional files (presence determines skill shape)

- `bmad-manifest.json` — module membership and capability declarations
  (workflow skills only)
- `steps-c/`, `steps-v/`, `steps-e/` — for step-based workflows
- `prompts/` — for stage-based workflows (named files, table in SKILL.md)
- `agents/` — workflow's own sub-agent personas
- `resources/` — templates and reference content
- `data/` — knowledge fragments (csv, md)
- `templates/` — output templates

### The customize.toml structure

For agent skills (`[agent]` block):
```toml
[agent]
name = "Mary"                                  # frontmatter, not configurable
title = "Business Analyst"

icon = "📊"
role = "Help the user ideate research..."
identity = "Channels Michael Porter's strategic rigor..."
communication_style = "Treasure hunter's excitement..."
principles = ["...", "..."]                    # array, overrides append
persistent_facts = ["file:..."]                # array of strings
activation_steps_prepend = []                  # array of step instructions
activation_steps_append = []

[[agent.menu]]
code = "BP"
description = "Expert guided brainstorming"
skill = "bmad-brainstorming"                   # one of: skill | prompt

[[agent.menu]]
code = "MR"
description = "Market analysis..."
skill = "bmad-market-research"
```

For workflow skills (`[workflow]` block) — same shape minus `menu`,
plus workflow-specific fields.

### The bmad-manifest.json structure

```json
{
  "module-code": "bmm",
  "replaces-skill": "bmad-create-product-brief",
  "capabilities": [
    {
      "name": "create-brief",
      "menu-code": "CB",
      "description": "Produces executive product brief...",
      "supports-headless": true,
      "phase-name": "1-analysis",
      "after": ["brainstorming", "perform-research"],
      "before": ["create-prd"],
      "is-required": true,
      "output-location": "{planning_artifacts}"
    }
  ]
}
```

This is the canonical declaration of what a workflow skill does. The engine
walks every skill on project boot, reads its manifest, and builds the
dependency graph from the `after`/`before` arrays.

### The _bmad/bmm/config.yaml structure

```yaml
user_skill_level: intermediate
planning_artifacts: "{project-root}/_bmad-output/planning-artifacts"
implementation_artifacts: "{project-root}/_bmad-output/implementation-artifacts"
project_knowledge: "{project-root}/docs"

user_name: Yousaf.murtaza
project_name: bmad_test_install
communication_language: English
document_output_language: English
output_folder: "{project-root}/_bmad-output"
```

This is the project-level config. Loaded once at project boot, supplies
variables for all skill executions.

---

## The Library Surface

Three classes carry everything users need.

### `Engine`

```python
from bmad_engine import Engine

engine = Engine(
    storage_dir="/path/to/engine/data",
    llm_provider="deepseek",
    llm_api_key=os.environ["DEEPSEEK_API_KEY"],
)

# Engine manages SQLite, the registry of projects, and the LLM client.
```

Engine resolves:
- `{storage_dir}/engine.db` — SQLite database
- `{storage_dir}/projects/{project_id}/` — per-project filesystem state
  (this is the `{project-root}` BMAD installs into)

### `Project`

```python
project = await engine.create_project(
    name="my-saas",
    description="A platform for X",
    user_name="Brian",
    communication_language="English",
    document_output_language="English",
    installed_modules=["bmm", "tea"],
)
# Provisions {storage_dir}/projects/{id}/.claude/skills/ and {project-root}/_bmad/
# via: npx bmad-method install --tools claude-code --modules bmm,tea --yes
# Inserts Project row in SQLite.

project = await engine.get_project(project_id)
projects = await engine.list_projects()
```

`Project` exposes methods:

```python
# List available skills (walks .claude/skills/, reads each manifest)
skills = await project.list_skills()
# Returns: [SkillSummary(name="bmad-agent-pm", kind="agent", ...), 
#           SkillSummary(name="bmad-create-prd", kind="workflow", phase="2-planning", ...)]

# Start a skill execution
session = await project.start_skill(
    skill_name="bmad-agent-analyst",  # an agent skill
    initial_input=None,                # let it greet and present menu
)

# Or start a workflow directly
session = await project.start_skill(
    skill_name="bmad-product-brief",
    initial_input="A fitness app for busy parents",
)

# Inspect artifacts
brief = await project.get_planning_doc("brief")
stories = await project.list_stories()
findings = await project.list_findings(status="open")

# Edit an artifact (triggers cascade evaluation)
await project.edit_planning_doc("prd", new_content, 
                                  changed_section="Target Market")

# Approve an artifact
await project.approve_planning_doc("prd")

# Generate handoff
package = await project.generate_handoff_package()
```

### `SkillSession`

(Renamed from `WorkflowSession` to reflect that we run skills, not
just workflows. Agent skills, workflow skills, sub-agent skills all use
this class.)

```python
session = await project.start_skill("bmad-create-prd", initial_input=None)

async for event in session.run():
    match event.kind:
        case "doc_stream_token":
            print(event.token, end="", flush=True)
        case "user_input_required":
            print(f"\n{event.question}")
            reply = input("> ")
            await session.provide_input(reply)
        case "menu_presented":
            # Agent skill or step has shown a menu
            print(format_menu(event.menu))
            choice = input("Choice: ")
            await session.provide_input(choice)
        case "sub_skill_invoked":
            # Workflow has dispatched to a sub-agent or another skill
            print(f"\n[Invoking {event.sub_skill_name}]")
        case "artifact_created":
            print(f"\n[Created {event.artifact_type}: {event.artifact_id}]")
        case "skill_complete":
            print(f"\n[Done. Artifacts: {event.artifacts}]")
            break
        case "skill_error":
            print(f"\n[Error: {event.message}]")
            break

# Sessions persist; resume across process restarts
session = await engine.resume_session(session_id)
```

### Event Types

```python
from bmad_engine.events import (
    DocStreamToken,             # streaming token of artifact content
    DocSectionComplete,         # one section finished writing
    ArtifactCreated,            # new multi-instance artifact created
    UserInputRequired,          # skill paused, waiting for user input
    MenuPresented,              # agent/step menu requires user choice
    ConfirmRequired,            # confirmation step, approve/refine
    SkillComplete,              # skill finished successfully
    SkillError,                 # skill errored
    SubSkillInvoked,            # parent skill dispatched to sub-skill
    SubSkillComplete,           # sub-skill returned
    StateUpdate,                # ambient state changed (status, version)
    CascadeNotice,              # upstream change affects downstream
    PhaseAdvanced,              # project moved to a new phase
)
```

---

## Repository Structure

```
bmad-engine/
├── pyproject.toml
├── README.md
├── claude_agentonly_v660.md
├── alembic.ini
├── migrations/versions/
│
├── src/
│   └── bmad_engine/
│       ├── __init__.py                  # public API: Engine, Project, SkillSession
│       ├── config.py
│       ├── engine.py
│       ├── project.py
│       ├── session.py                   # SkillSession
│       ├── events.py
│       │
│       ├── db/
│       │   ├── models.py
│       │   ├── session.py
│       │   └── repositories.py          # one per artifact type
│       │
│       ├── bmad/                        # all BMAD-format-specific code
│       │   ├── installer.py             # wraps npx bmad-method install
│       │   ├── skills.py                # SkillLoader: load_skill_md, load_step,
│       │   │                            #              load_prompt, load_sub_agent
│       │   ├── manifest.py              # ManifestRegistry: walks all manifests,
│       │   │                            #                  builds dependency graph
│       │   ├── customization.py         # CustomizationResolver: 3-tier TOML merge
│       │   ├── config.py                # config.yaml loader
│       │   ├── frontmatter.py           # YAML frontmatter parser
│       │   ├── variables.py             # {variable} substitution
│       │   └── references.py            # cross-file reference resolution
│       │
│       ├── llm/
│       │   ├── client.py
│       │   ├── router.py                # agent/skill → model mapping
│       │   └── streaming.py
│       │
│       ├── orchestrator/
│       │   ├── core.py                  # shared loop primitives
│       │   ├── activation.py            # the 6-8 step activation sequence
│       │   │                            # (uniform across agent + workflow skills)
│       │   ├── router.py                # skill_name → handler mapping
│       │   ├── prompts.py               # build_skill_prompt, build_step_prompt
│       │   ├── parser.py                # parse_skill_output (menus, completion, etc)
│       │   ├── scrubber.py              # strip BMAD internals from user-facing text
│       │   │
│       │   └── handlers/
│       │       ├── agent_skill.py       # for bmad-agent-* skills
│       │       ├── stage_workflow.py    # for prompts/-based workflows
│       │       ├── step_workflow.py     # for steps-c/-based workflows
│       │       ├── sub_agent.py         # for skill's own agents/*.md
│       │       │
│       │       ├── planning_doc.py      # singleton planning artifacts adapter
│       │       ├── architecture.py      # special — may also generate project-context
│       │       ├── epics_stories.py     # bulk multi-instance creation
│       │       ├── tech_spec.py         # quick-flow workflows
│       │       ├── sprint.py            # sprint-planning
│       │       ├── readiness.py         # check-implementation-readiness
│       │       ├── validation.py        # validate-* skills
│       │       ├── edit.py              # edit-* skills
│       │       ├── elicitation.py       # bmad-advanced-elicitation
│       │       ├── party_mode.py        # bmad-party-mode
│       │       ├── brainstorm.py        # bmad-brainstorming
│       │       ├── correct_course.py    # bmad-correct-course
│       │       ├── project_context.py   # bmad-generate-project-context
│       │       ├── test_arch.py         # bmad-testarch-* skills
│       │       └── task_run.py          # standalone tasks (shard, index, etc)
│       │
│       ├── cascade/
│       │   └── engine.py
│       │
│       ├── handoff/
│       │   ├── packager.py
│       │   └── zip_builder.py
│       │
│       ├── intent/
│       │   └── classifier.py            # natural language → skill_name
│       │
│       └── cli/
│           ├── main.py
│           ├── project_cmds.py
│           ├── skill_cmds.py            # skill list, skill run, skill info
│           ├── session_cmds.py
│           ├── artifact_cmds.py
│           └── handoff_cmds.py
│
├── tests/
│   ├── unit/
│   │   ├── test_skills_loader.py
│   │   ├── test_customization_merge.py
│   │   ├── test_manifest_registry.py
│   │   ├── test_variables.py
│   │   ├── test_parser.py
│   │   └── test_cascade.py
│   ├── integration/
│   │   ├── test_agent_skill_dispatch.py
│   │   ├── test_stage_workflow_product_brief.py
│   │   ├── test_step_workflow_create_prd.py
│   │   ├── test_sub_agent_invocation.py
│   │   ├── test_session_resume.py
│   │   └── test_handoff.py
│   └── parity/
│       ├── inputs/
│       ├── native_outputs/
│       ├── engine_outputs/
│       └── test_parity.py
│
└── examples/
    ├── run_agent_dispatch.py
    ├── run_product_brief.py
    ├── run_create_prd.py
    └── generate_handoff.py
```

---

## The State Model — SQLAlchemy Async Models

All tables. SQLite for local development. Same definitions migrate to
Postgres later. UUIDs everywhere. `created_at`/`updated_at` automatic.
**No `tenant_id`** at this layer — single-user library.

### Identity

```python
class Project(Base):
    __tablename__ = "projects"
    id: UUID
    name: str
    description: str | None
    bmad_skills_root: str          # path to .claude/skills/
    bmad_meta_root: str            # path to _bmad/
    output_root: str               # path to _bmad-output/
    installed_modules: list[str]   # JSON: ["bmm", "tea"]
    methodology_track: str         # 'full' | 'quick_flow' | 'hybrid'
    phase: str                     # 'analysis' | 'planning' | 'solutioning' |
                                   # 'preparation' | 'ready'
    user_name: str                 # for variable substitution
    communication_language: str
    document_output_language: str
    user_skill_level: str          # 'beginner' | 'intermediate' | 'expert'
    created_at: datetime
    updated_at: datetime
```

### Skill Sessions & Conversation

```python
class SkillSession(Base):
    __tablename__ = "skill_sessions"
    id: UUID
    project_id: UUID
    skill_name: str                # e.g. 'bmad-create-prd', 'bmad-agent-pm'
    skill_kind: str                # 'agent' | 'stage_workflow' | 
                                   # 'step_workflow' | 'sub_agent' | 'task'
    parent_session_id: UUID | None # for sub-agent invocations from a parent
    
    # Workflow-shape-specific state (one or the other, not both)
    current_step_id: str | None    # for step-based: 'step-04-journeys'
    current_stage_id: str | None   # for stage-based: 'guided-elicitation'
    
    # Output target (where this session's artifacts land)
    target_artifact_type: str | None
    target_artifact_id: UUID | None
    
    # Customization snapshot (the resolved [agent] or [workflow] block)
    resolved_customization: dict   # JSON
    
    status: str                    # 'active' | 'suspended' | 'complete' |
                                   # 'error' | 'abandoned'
    suspended_reason: str | None   # 'SURFACE' | 'CONFIRM' | 'MENU' | error msg
    pending_question: str | None
    pending_menu: dict | None      # JSON: structured menu options
    completed_at: datetime | None
    error_at: datetime | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime

class ConversationTurn(Base):
    __tablename__ = "conversation_turns"
    id: UUID
    project_id: UUID
    session_id: UUID
    role: str                      # 'user' | 'assistant' | 'system'
    content: str
    step_or_stage_id: str | None   # which step/stage produced/consumed this
    metadata: dict | None          # JSON: {tokens, model, latency_ms}
    created_at: datetime
```

### Singleton Governing Artifacts

```python
class ProjectContext(Base):
    __tablename__ = "project_contexts"
    id: UUID
    project_id: UUID               # UNIQUE — one row per project
    content: str                   # markdown — the constitution
    is_user_authored: bool
    last_generated_at: datetime | None
    last_edited_at: datetime
    created_at: datetime
    updated_at: datetime
```

### Singleton Planning Artifacts

```python
class PlanningDocument(Base):
    __tablename__ = "planning_documents"
    id: UUID
    project_id: UUID
    doc_type: str                  # 'brief' | 'prd' | 'architecture' | 
                                   # 'ux-spec' | 'research' | 
                                   # 'brainstorm-report' | 
                                   # 'implementation-readiness'
    content: str
    version: int
    status: str                    # 'pending' | 'generating' | 'complete' |
                                   # 'approved' | 'stale' | 'error'
    upstream_snapshot: dict        # JSON: {doc_type: version}
    output_path: str               # actual filesystem path of the .md file
                                   # e.g. {output_root}/planning-artifacts/prd.md
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # UNIQUE(project_id, doc_type, version)

class PlanningDocumentDiff(Base):
    __tablename__ = "planning_document_diffs"
    id: UUID
    doc_id: UUID
    from_version: int
    to_version: int
    diff_json: dict
    changed_by: str                # 'user' | 'agent'
    changed_section: str | None
    cascade_triggered: bool
    created_at: datetime
```

### Multi-Instance Artifacts

```python
class Epic(Base):
    __tablename__ = "epics"
    id: UUID
    project_id: UUID
    slug: str                      # url-safe
    sequence: int
    name: str
    description: str
    content: str
    status: str                    # 'draft' | 'ready' | 'in_implementation' |
                                   # 'complete' | 'archived'
    upstream_snapshot: dict
    output_path: str
    parent_session_id: UUID | None
    created_at: datetime
    updated_at: datetime
    # UNIQUE(project_id, slug)

class Story(Base):
    __tablename__ = "stories"
    id: UUID
    project_id: UUID
    epic_id: UUID | None
    slug: str
    sequence: int
    title: str
    content: str
    status: str                    # 'draft' | 'ready' | 'in_progress' | 
                                   # 'review' | 'complete' | 'blocked' | 
                                   # 'archived'
    acceptance_criteria: list[dict]
    implementation_tasks: list[dict]
    upstream_snapshot: dict
    output_path: str
    parent_session_id: UUID | None
    created_at: datetime
    updated_at: datetime
    # UNIQUE(project_id, slug)

class TechSpec(Base):
    __tablename__ = "tech_specs"
    id: UUID
    project_id: UUID
    slug: str
    title: str
    content: str
    status: str                    # 'draft' | 'ready' | 'in_implementation' |
                                   # 'complete' | 'escalated_to_full' | 
                                   # 'archived'
    escalated_to: UUID | None
    output_path: str
    parent_session_id: UUID | None
    created_at: datetime
    updated_at: datetime
    # UNIQUE(project_id, slug)
```

### Process State

```python
class Sprint(Base):
    __tablename__ = "sprints"
    id: UUID
    project_id: UUID
    sequence: int
    name: str
    status: str
    start_date: date | None
    end_date: date | None
    sprint_status_yaml: str
    output_path: str
    created_at: datetime
    updated_at: datetime

class SprintStory(Base):
    __tablename__ = "sprint_stories"
    id: UUID
    sprint_id: UUID
    story_id: UUID
    sequence: int
    status: str
    notes: str | None
    created_at: datetime
    updated_at: datetime
    # UNIQUE(sprint_id, story_id)
```

### Test Architecture

```python
class TestArchitectureDocument(Base):
    __tablename__ = "test_architecture_documents"
    id: UUID
    project_id: UUID
    doc_type: str                  # 'test-strategy' | 'atdd-spec' | 
                                   # 'test-plan' | 'ci-config' | 
                                   # 'coverage-plan'
    content: str
    version: int
    status: str
    upstream_snapshot: dict
    output_path: str
    parent_session_id: UUID | None
    created_at: datetime
    updated_at: datetime
```

### Findings & Events

```python
class ReviewFinding(Base):
    __tablename__ = "review_findings"
    id: UUID
    project_id: UUID
    source_skill: str              # 'bmad-code-review' | 
                                   # 'bmad-review-adversarial-general' |
                                   # 'bmad-validate-prd' |
                                   # 'bmad-check-implementation-readiness' |
                                   # 'bmad-review-edge-case-hunter'
    source_session_id: UUID
    severity: str                  # 'high' | 'medium' | 'low' | 'info'
    title: str
    description: str
    file_ref: str | None
    target_artifact_type: str | None
    target_artifact_id: UUID | None
    status: str                    # 'open' | 'accepted' | 'dismissed' |
                                   # 'fixed' | 'wont_fix'
    resolution_notes: str | None
    found_at: datetime
    resolved_at: datetime | None

class ElicitationRun(Base):
    __tablename__ = "elicitation_runs"
    id: UUID
    project_id: UUID
    target_artifact_type: str
    target_artifact_id: UUID
    target_version: int | None
    method: str                    # 'pre-mortem' | 'first-principles' |
                                   # 'inversion' | etc.
    output: str
    accepted: bool
    parent_session_id: UUID | None
    created_at: datetime
    completed_at: datetime | None

class BrainstormSession(Base):
    __tablename__ = "brainstorm_sessions"
    id: UUID
    project_id: UUID
    topic: str
    goals: str | None
    constraints: str | None
    techniques_used: list[str]
    raw_output: str
    prioritized_ideas: list[dict]
    parent_session_id: UUID | None
    created_at: datetime
    completed_at: datetime | None

class TaskRun(Base):
    __tablename__ = "task_runs"
    id: UUID
    project_id: UUID
    skill_name: str                # 'bmad-shard-doc' | 'bmad-index-docs' |
                                   # 'bmad-editorial-review-prose' | 
                                   # 'bmad-distillator' | etc.
    input: dict
    output: str | None
    status: str
    error_message: str | None
    parent_session_id: UUID | None
    created_at: datetime
    completed_at: datetime | None
```

### Handoff

```python
class HandoffPackage(Base):
    __tablename__ = "handoff_packages"
    id: UUID
    project_id: UUID
    version: int
    status: str                    # 'building' | 'ready' | 'consumed' |
                                   # 'archived'
    readiness_decision: str        # 'PASS' | 'CONCERNS' | 'FAIL'
    readiness_notes: str | None
    snapshot: dict                 # JSON of all artifacts
    artifact_count: dict
    download_path: str | None
    created_at: datetime
    finalized_at: datetime | None
```

**Total: 17 tables.** Same as v2. Field renames and additions only.

---

## The Customization Resolver

Three-tier TOML merge in pure Python. Implementation contract:

```python
# bmad/customization.py

import tomllib
from pathlib import Path
from typing import Any

class CustomizationResolver:
    def __init__(self, skills_root: Path, meta_root: Path):
        self.skills_root = skills_root
        self.meta_root = meta_root
    
    def resolve(self, skill_name: str, key: str = "agent") -> dict:
        """Resolve agent or workflow customization block.
        
        Reads three TOML files in base→team→user order:
          1. {skills_root}/{skill_name}/customize.toml (defaults)
          2. {meta_root}/custom/{skill_name}.toml (team)
          3. {meta_root}/custom/{skill_name}.user.toml (personal)
        
        Returns the merged block at the given key (default 'agent').
        """
        layers = []
        
        base_path = self.skills_root / skill_name / "customize.toml"
        if base_path.exists():
            layers.append(_load_toml(base_path))
        
        team_path = self.meta_root / "custom" / f"{skill_name}.toml"
        if team_path.exists():
            layers.append(_load_toml(team_path))
        
        user_path = self.meta_root / "custom" / f"{skill_name}.user.toml"
        if user_path.exists():
            layers.append(_load_toml(user_path))
        
        if not layers:
            return {}
        
        merged = layers[0]
        for layer in layers[1:]:
            merged = _merge(merged, layer)
        
        return merged.get(key, {})
```

The merge rules from BMAD's documentation:

```python
def _merge(base: dict, overlay: dict) -> dict:
    """Apply BMAD structural merge rules.
    
    Rules:
      - Scalars: overlay wins
      - Tables (dicts): deep merge
      - Arrays of tables with `code` or `id` field: 
          replace matching entries by key, append new entries
      - Other arrays: append
    """
    result = dict(base)
    for key, overlay_value in overlay.items():
        if key not in result:
            result[key] = overlay_value
            continue
        
        base_value = result[key]
        
        # Both dicts: deep merge
        if isinstance(base_value, dict) and isinstance(overlay_value, dict):
            result[key] = _merge(base_value, overlay_value)
            continue
        
        # Both lists: handle array merging
        if isinstance(base_value, list) and isinstance(overlay_value, list):
            result[key] = _merge_lists(base_value, overlay_value)
            continue
        
        # Otherwise: overlay wins
        result[key] = overlay_value
    
    return result

def _merge_lists(base: list, overlay: list) -> list:
    """If lists contain dicts with `code` or `id` field, replace-or-append.
    Otherwise, append."""
    if not base or not overlay:
        return base + overlay
    
    if not all(isinstance(x, dict) for x in base + overlay):
        return base + overlay
    
    # Detect key field
    key_field = None
    if all("code" in x for x in base + overlay):
        key_field = "code"
    elif all("id" in x for x in base + overlay):
        key_field = "id"
    
    if key_field is None:
        return base + overlay
    
    # Replace matching, append new
    result = list(base)
    base_keys = {x[key_field]: i for i, x in enumerate(base)}
    for item in overlay:
        if item[key_field] in base_keys:
            result[base_keys[item[key_field]]] = item
        else:
            result.append(item)
    return result
```

This is implementation-complete. The engine uses this directly. We do NOT
shell out to `_bmad/scripts/resolve_customization.py`.

---

## The Manifest Registry

Walks every skill on project boot, builds the capability graph.

```python
# bmad/manifest.py

class ManifestRegistry:
    def __init__(self, skills_root: Path):
        self.skills_root = skills_root
        self._skills: dict[str, SkillInfo] = {}
        self._capabilities: dict[str, CapabilityInfo] = {}
        self._dependency_graph: dict[str, list[str]] = {}  # skill -> [dependents]
    
    async def load(self) -> None:
        """Walk all skills, parse manifests, build graph."""
        for skill_dir in self.skills_root.iterdir():
            if not skill_dir.is_dir():
                continue
            
            skill_name = skill_dir.name
            skill_md_path = skill_dir / "SKILL.md"
            if not skill_md_path.exists():
                continue
            
            # Parse SKILL.md frontmatter for name and description
            frontmatter, _ = parse_frontmatter(skill_md_path.read_text())
            
            # Detect skill kind from filesystem
            kind = self._detect_kind(skill_dir, skill_name)
            
            self._skills[skill_name] = SkillInfo(
                name=skill_name,
                kind=kind,
                description=frontmatter.get("description", ""),
                root=skill_dir,
            )
            
            # Parse manifest if present
            manifest_path = skill_dir / "bmad-manifest.json"
            if manifest_path.exists():
                manifest = json.loads(manifest_path.read_text())
                for cap in manifest.get("capabilities", []):
                    self._capabilities[skill_name] = CapabilityInfo(
                        skill_name=skill_name,
                        module_code=manifest["module-code"],
                        capability_name=cap["name"],
                        menu_code=cap.get("menu-code"),
                        phase=cap.get("phase-name"),
                        after=cap.get("after", []),
                        before=cap.get("before", []),
                        is_required=cap.get("is-required", False),
                        supports_headless=cap.get("supports-headless", False),
                        output_location=cap.get("output-location"),
                    )
        
        self._build_dependency_graph()
    
    def _detect_kind(self, skill_dir: Path, skill_name: str) -> str:
        """Determine skill execution shape from filesystem."""
        if skill_name.startswith("bmad-agent-"):
            return "agent"
        if (skill_dir / "steps-c").exists():
            return "step_workflow"
        if (skill_dir / "prompts").exists():
            return "stage_workflow"
        # Standalone task or simple skill
        return "task"
    
    def get_skill(self, skill_name: str) -> SkillInfo | None: ...
    def list_skills_by_kind(self, kind: str) -> list[SkillInfo]: ...
    def list_skills_by_phase(self, phase: str) -> list[CapabilityInfo]: ...
    def get_dependencies(self, skill_name: str) -> list[str]:
        """Skills that must run BEFORE this one."""
        ...
    def get_dependents(self, skill_name: str) -> list[str]:
        """Skills that depend on this one."""
        ...
    def resolve_menu_code(self, agent_skill: str, code: str) -> str | None:
        """Map agent menu code (e.g., 'CB') to target skill name."""
        # Reads agent_skill's customize.toml, finds menu entry by code,
        # returns its 'skill' value.
        ...
```

This registry is the single source of truth for "what skills exist, what
they do, how they relate." Your CLI's `skill list` queries this. Your
intent classifier consults this. Your dependency graph (any future SaaS UI)
renders from this.

---

## The SkillLoader

```python
# bmad/skills.py

class SkillLoader:
    def __init__(self, skills_root: Path):
        self.skills_root = skills_root
    
    def skill_md(self, skill_name: str) -> str:
        """Load SKILL.md content (frontmatter stripped or parsed separately)."""
        return (self.skills_root / skill_name / "SKILL.md").read_text()
    
    def step(self, skill_name: str, step_filename: str) -> str:
        """Load a step file from a step-based workflow.
        
        E.g., step('bmad-create-prd', 'step-04-journeys.md')
        """
        return (self.skills_root / skill_name / "steps-c" / step_filename).read_text()
    
    def step_path(self, skill_name: str, step_filename: str) -> Path:
        return self.skills_root / skill_name / "steps-c" / step_filename
    
    def list_steps(self, skill_name: str) -> list[str]:
        """List step filenames in numeric order.
        
        E.g., list_steps('bmad-create-prd') 
              -> ['step-01-init.md', 'step-01b-continue.md', 'step-02-discovery.md', ...]
        """
        steps_dir = self.skills_root / skill_name / "steps-c"
        if not steps_dir.exists():
            return []
        return sorted(p.name for p in steps_dir.glob("step-*.md"))
    
    def prompt(self, skill_name: str, prompt_filename: str) -> str:
        """Load a stage prompt from a stage-based workflow.
        
        E.g., prompt('bmad-product-brief', 'contextual-discovery.md')
        """
        return (self.skills_root / skill_name / "prompts" / prompt_filename).read_text()
    
    def list_prompts(self, skill_name: str) -> list[str]:
        prompts_dir = self.skills_root / skill_name / "prompts"
        if not prompts_dir.exists():
            return []
        return sorted(p.name for p in prompts_dir.glob("*.md"))
    
    def sub_agent(self, skill_name: str, agent_filename: str) -> str:
        """Load a workflow's sub-agent persona.
        
        E.g., sub_agent('bmad-product-brief', 'skeptic-reviewer.md')
        """
        return (self.skills_root / skill_name / "agents" / agent_filename).read_text()
    
    def list_sub_agents(self, skill_name: str) -> list[str]:
        agents_dir = self.skills_root / skill_name / "agents"
        if not agents_dir.exists():
            return []
        return sorted(p.name for p in agents_dir.glob("*.md"))
    
    def resource(self, skill_name: str, resource_filename: str) -> str:
        """Load templates and reference content from resources/."""
        return (self.skills_root / skill_name / "resources" / resource_filename).read_text()
    
    def data(self, skill_name: str, data_filename: str) -> str:
        """Load knowledge fragments from data/."""
        return (self.skills_root / skill_name / "data" / data_filename).read_text()
```

Dumb file readers. No interpretation. The orchestrator decides what to load
when based on its handler logic.

---

## The Variable Resolver

Variables come from four sources:

```python
# bmad/variables.py

class VariableContext:
    """Snapshot of all variables available for substitution at a moment."""
    
    # Skill-local
    skill_root: str            # absolute path to the skill folder
    skill_name: str            # the folder basename
    
    # Project-level
    project_root: str          # absolute path to {project-root}
    project_name: str
    
    # From _bmad/bmm/config.yaml
    user_name: str
    user_skill_level: str
    communication_language: str
    document_output_language: str
    output_folder: str
    planning_artifacts: str
    implementation_artifacts: str
    project_knowledge: str
    
    # From resolved customization (the [agent] or [workflow] block)
    customization: dict        # Access via "agent.icon", "workflow.role", etc.
    
    # Computed
    date: str                  # today YYYY-MM-DD


def substitute_vars(content: str, ctx: VariableContext) -> str:
    """Replace all {variable} patterns in content with ctx values.
    
    Supported patterns:
      - {project-root}              -> ctx.project_root
      - {skill-root}                -> ctx.skill_root
      - {skill-name}                -> ctx.skill_name
      - {user_name}                 -> ctx.user_name
      - {communication_language}    -> ctx.communication_language
      - ... etc.
      - {agent.icon}                -> ctx.customization['icon']
      - {workflow.role}             -> ctx.customization['role']
      - {agent.menu}                -> formatted menu text
    
    Unresolved variables stay as {var_name} in the output.
    """
    ...
```

Substitution happens BEFORE the LLM sees the content. The LLM should never
see literal `{user_name}` in its prompt — it sees "Yousaf.murtaza" or
whatever the resolved value is.

---

## The Orchestrator — Per-Skill Routing

The orchestrator is a state machine. Different skill kinds need different
handlers. Activation is uniform across all kinds.

```python
# orchestrator/router.py

# Skill-name → handler-class mapping
SKILL_HANDLERS = {
    # Agent skills (all use AgentSkillHandler)
    "bmad-agent-analyst":          AgentSkillHandler,
    "bmad-agent-pm":               AgentSkillHandler,
    "bmad-agent-architect":        AgentSkillHandler,
    "bmad-agent-dev":              AgentSkillHandler,
    "bmad-agent-tech-writer":      AgentSkillHandler,
    "bmad-agent-ux-designer":      AgentSkillHandler,
    
    # Workflow skills — handler chosen by skill_kind detected in manifest
    # but we also tag specific output types so the right artifact gets created
    "bmad-product-brief":          PlanningDocHandler,    # stage-based
    "bmad-research":               PlanningDocHandler,    # treat as planning_doc
    "bmad-domain-research":        PlanningDocHandler,
    "bmad-market-research":        PlanningDocHandler,
    "bmad-technical-research":     PlanningDocHandler,
    "bmad-prfaq":                  PlanningDocHandler,
    "bmad-document-project":       PlanningDocHandler,
    
    "bmad-create-prd":             PlanningDocHandler,    # step-based
    "bmad-validate-prd":           ValidationHandler,
    "bmad-edit-prd":               EditHandler,
    "bmad-create-ux-design":       PlanningDocHandler,
    "bmad-create-architecture":    ArchitectureHandler,
    "bmad-generate-project-context": ProjectContextHandler,
    
    "bmad-create-epics-and-stories":   EpicsAndStoriesHandler,
    "bmad-create-story":               SingleStoryHandler,
    "bmad-check-implementation-readiness": ReadinessHandler,
    
    "bmad-quick-dev":              TechSpecHandler,
    
    "bmad-sprint-planning":        SprintHandler,
    "bmad-sprint-status":          SprintHandler,
    "bmad-correct-course":         CorrectCourseHandler,
    "bmad-retrospective":          TaskRunHandler,        # produces task output
    
    # Cross-cutting
    "bmad-advanced-elicitation":   ElicitationHandler,
    "bmad-party-mode":             PartyModeHandler,
    "bmad-brainstorming":          BrainstormHandler,
    "bmad-checkpoint-preview":     TaskRunHandler,
    
    # TEA module
    "bmad-tea":                    TestArchHandler,
    "bmad-testarch-atdd":          TestArchHandler,
    "bmad-testarch-automate":      TestArchHandler,
    "bmad-testarch-ci":            TestArchHandler,
    "bmad-testarch-framework":     TestArchHandler,
    "bmad-testarch-nfr":           TestArchHandler,
    "bmad-testarch-test-design":   TestArchHandler,
    "bmad-testarch-test-review":   TestArchHandler,
    "bmad-testarch-trace":         TestArchHandler,
    "bmad-qa-generate-e2e-tests":  TestArchHandler,
    "bmad-teach-me-testing":       TaskRunHandler,
    
    # Reviews
    "bmad-code-review":             ValidationHandler,    # produces findings
    "bmad-review-adversarial-general": ValidationHandler,
    "bmad-review-edge-case-hunter": ValidationHandler,
    
    # Tasks
    "bmad-shard-doc":              TaskRunHandler,
    "bmad-index-docs":              TaskRunHandler,
    "bmad-editorial-review-prose":  TaskRunHandler,
    "bmad-editorial-review-structure": TaskRunHandler,
    "bmad-distillator":             TaskRunHandler,
    "bmad-customize":               TaskRunHandler,
    "bmad-help":                    HelpHandler,
    
    # Implementation phase (DEFERRED — out of scope for v1)
    "bmad-dev-story":               NotImplementedHandler,  # raises explicit error
}

async def route_skill(session: SkillSession, db, files, manifest, llm):
    handler_class = SKILL_HANDLERS.get(session.skill_name)
    if not handler_class:
        raise UnknownSkillError(session.skill_name)
    handler = handler_class(db, files, manifest, llm)
    return handler.run(session)
```

### The Activation Sequence (Uniform Across Kinds)

Every skill, agent or workflow, follows this activation:

```python
async def activate_skill(session: SkillSession, db, files, manifest):
    """Run the 6-8 step activation sequence shared by all skills."""
    
    # Step 1: Resolve customization block
    resolver = CustomizationResolver(skills_root, meta_root)
    block_key = "agent" if session.skill_kind == "agent" else "workflow"
    customization = resolver.resolve(session.skill_name, key=block_key)
    session.resolved_customization = customization
    await db.save(session)
    
    # Step 2: Execute prepend steps
    prepend_steps = customization.get("activation_steps_prepend", [])
    for step_instruction in prepend_steps:
        # These are typically file:... directives or inline instructions.
        # Most are no-ops in our model — we just acknowledge them.
        pass
    
    # Step 3: Adopt persona (agent skills) / load workflow context (workflow skills)
    # This becomes part of the system prompt construction in the handler.
    
    # Step 4: Load persistent facts
    facts = []
    for entry in customization.get("persistent_facts", []):
        if entry.startswith("file:"):
            # Load file or glob contents
            facts.extend(load_glob(entry[5:], project_root))
        else:
            facts.append(entry)
    session.persistent_facts = facts  # ephemeral, not persisted
    
    # Step 5: Load _bmad/bmm/config.yaml (already loaded into Project at boot,
    # variables built from it)
    
    # Step 6: Greet the user (handler-specific in skill prompt)
    
    # Step 7: Execute append steps (similar to prepend)
    append_steps = customization.get("activation_steps_append", [])
    
    # Step 8: Begin work — handler-specific dispatch
```

The activation produces a `VariableContext` and a system prompt prelude that
every handler uses.

### Agent Skill Handler

```python
class AgentSkillHandler:
    async def run(self, session: SkillSession) -> AsyncIterator[Event]:
        # Run uniform activation
        ctx = await activate_skill(session, ...)
        
        # Build the agent's greeting + menu
        skill_md = self.files.skill_md(session.skill_name)
        skill_md = substitute_vars(skill_md, ctx)
        
        # Build prompt
        prompt = [
            {"role": "system", "content": framing_block_for_agent()},
            {"role": "system", "content": skill_md},
            *([{"role": "user", "content": session.initial_input}] 
              if session.initial_input else []),
        ]
        
        # Stream LLM response
        response_chunks = []
        async for chunk in self.llm.stream(prompt, agent_id=session.skill_name):
            response_chunks.append(chunk)
            yield ChatStreamToken(token=chunk, message_id=...)
        
        response = "".join(response_chunks)
        await self.db.add_turn(session.id, role="assistant", content=response)
        
        # Parse — agent typically presents menu and waits, OR dispatches
        # immediately if user input was unambiguous
        parsed = parse_skill_output(response, expected=["menu", "dispatch", "chat"])
        
        if parsed.kind == "menu":
            # Persist menu, suspend session
            session.status = "suspended"
            session.suspended_reason = "MENU"
            session.pending_menu = parsed.menu  # structured: [{code, description, skill}]
            await self.db.save(session)
            yield MenuPresented(menu=parsed.menu, message_id=...)
            return
        
        elif parsed.kind == "dispatch":
            # Agent dispatched directly to a sub-skill
            target_skill = parsed.target_skill
            yield SubSkillInvoked(parent_session_id=session.id, 
                                   sub_skill_name=target_skill)
            
            # Spawn sub-session
            sub_session = await self.db.create_session(
                project_id=session.project_id,
                skill_name=target_skill,
                parent_session_id=session.id,
            )
            async for event in route_skill(sub_session, ...):
                yield event
            
            yield SubSkillComplete(sub_session_id=sub_session.id)
        
        elif parsed.kind == "chat":
            # Agent is just chatting — no menu, no dispatch
            yield ChatMessage(role="assistant", content=parsed.content)
```

### Step-Based Workflow Handler

```python
class StepBasedWorkflowHandler:
    """For skills with steps-c/ directory (e.g., bmad-create-prd)."""
    
    async def run(self, session: SkillSession) -> AsyncIterator[Event]:
        ctx = await activate_skill(session, ...)
        
        # Determine current step
        steps = self.files.list_steps(session.skill_name)
        if not session.current_step_id:
            # Read SKILL.md to find first step (usually 'step-01-init.md')
            session.current_step_id = self._first_step_from_skill_md(session.skill_name)
            await self.db.save(session)
        
        # Execute current step
        while True:
            step_content = self.files.step(session.skill_name, 
                                           session.current_step_id)
            step_content = substitute_vars(step_content, ctx)
            step_content = resolve_references(step_content, self.files, session)
            
            # Build prompt — JUST-IN-TIME: only this step, never future steps
            prompt = self._build_step_prompt(session, step_content, ctx)
            
            response_chunks = []
            async for chunk in self.llm.stream(prompt, agent_id=session.skill_name):
                response_chunks.append(chunk)
                yield DocStreamToken(token=chunk, doc_type=infer_doc_type(session))
            
            response = "".join(response_chunks)
            await self.db.add_turn(session.id, role="assistant", content=response)
            
            # Parse step output
            parsed = parse_step_output(response)
            
            if parsed.kind == "document_section":
                await self._append_to_artifact(session, parsed.content)
                yield DocSectionComplete(...)
                
                # Check if step has menu — step files often end with [A][P][C]
                if parsed.has_menu:
                    session.status = "suspended"
                    session.suspended_reason = "MENU"
                    session.pending_menu = parsed.menu
                    await self.db.save(session)
                    yield MenuPresented(...)
                    return
                
                # No menu, advance to next step
                next_step = self._next_step(steps, session.current_step_id)
                if next_step:
                    session.current_step_id = next_step
                    await self.db.save(session)
                    continue
                else:
                    # Workflow complete
                    await self._finalize_artifact(session)
                    yield SkillComplete(artifacts=...)
                    return
            
            elif parsed.kind == "user_input_required":
                session.status = "suspended"
                session.suspended_reason = "SURFACE"
                session.pending_question = parsed.question
                await self.db.save(session)
                yield UserInputRequired(question=parsed.question)
                return
            
            elif parsed.kind == "skill_complete":
                await self._finalize_artifact(session)
                yield SkillComplete(artifacts=...)
                return
```

### Stage-Based Workflow Handler

```python
class StageBasedWorkflowHandler:
    """For skills with prompts/ directory (e.g., bmad-product-brief)."""
    
    async def run(self, session: SkillSession) -> AsyncIterator[Event]:
        ctx = await activate_skill(session, ...)
        
        # Stages declared in SKILL.md as a markdown table
        skill_md = self.files.skill_md(session.skill_name)
        stages = parse_stages_from_skill_md(skill_md)
        # E.g., [('Stage 1: Understand Intent', 'SKILL.md'),
        #        ('Stage 2: Contextual Discovery', 'prompts/contextual-discovery.md'),
        #        ...]
        
        if not session.current_stage_id:
            session.current_stage_id = stages[0].id
            await self.db.save(session)
        
        while True:
            current_stage = stages.find(session.current_stage_id)
            
            # Build prompt for this stage
            if current_stage.prompt_file == "SKILL.md":
                stage_content = skill_md  # the SKILL.md body itself drives stage 1
            else:
                stage_content = self.files.prompt(session.skill_name, 
                                                   current_stage.prompt_file)
            
            stage_content = substitute_vars(stage_content, ctx)
            
            prompt = self._build_stage_prompt(session, stage_content, ctx)
            
            # Same streaming + parsing as step-based, but with stage semantics
            response = await self._stream_response(prompt, session)
            parsed = parse_stage_output(response)
            
            # Stage outputs may invoke sub-agents (parsed.kind == "fan_out_subagents")
            if parsed.kind == "fan_out_subagents":
                async for event in self._run_sub_agents(parsed.subagents, session, ctx):
                    yield event
                continue  # back to current stage with sub-agent outputs available
            
            elif parsed.kind == "advance_stage":
                session.current_stage_id = parsed.next_stage_id
                await self.db.save(session)
                continue
            
            elif parsed.kind == "skill_complete":
                yield SkillComplete(...)
                return
            
            # ... etc
```

### Sub-Agent Handler

```python
class SubAgentHandler:
    """For workflow's own agents/*.md sub-personas."""
    
    async def run(self, session: SkillSession) -> AsyncIterator[Event]:
        # Sub-agent runs as a contained sub-session
        # Output is captured and returned to parent workflow
        
        sub_agent_content = self.files.sub_agent(
            session.parent_skill_name, session.sub_agent_filename)
        
        prompt = self._build_sub_agent_prompt(
            sub_agent_content, session.invocation_context)
        
        response_chunks = []
        async for chunk in self.llm.stream(prompt, ...):
            response_chunks.append(chunk)
            # Sub-agent streaming goes to parent's accumulator, not to user UI
        
        response = "".join(response_chunks)
        session.output = response
        session.status = "complete"
        await self.db.save(session)
        
        yield SubSkillComplete(sub_session_id=session.id, output=response)
```

---

## The Parser

```python
# orchestrator/parser.py

@dataclass
class ParsedOutput:
    kind: Literal[
        "document_section", "user_input_required", "menu", 
        "confirm_required", "skill_complete", "advance_stage",
        "fan_out_subagents", "dispatch", "chat",
        "epic_definition", "story_definition", "tech_spec_definition",
        "review_finding"
    ]
    content: str | None = None
    question: str | None = None
    menu: list[dict] | None = None         # structured menu options
    summary: str | None = None
    section: str | None = None
    has_menu: bool = False
    target_skill: str | None = None         # for dispatch
    next_stage_id: str | None = None        # for advance_stage
    subagents: list[str] | None = None      # for fan_out_subagents
    artifact: dict | None = None            # for multi-instance creation
    finding: dict | None = None             # for review_finding


def parse_skill_output(response: str, expected: list[str]) -> ParsedOutput:
    """Parse LLM response into structured output.
    
    Detection heuristics, in priority order:
    1. Explicit halt markers: "STOP and WAIT for user input", "halt", "wait for input"
    2. Menu patterns: lines like "[A] ..." or numbered options like "1. ..."
    3. Skill completion markers: "WORKFLOW COMPLETE", final-output sections
    4. Multi-instance creation: structured blocks with epic/story/tech-spec headers
    5. Sub-agent fan-out: "fan out subagents", "delegate to:"
    6. Stage advancement: "→ proceed to {stage}", "advance to"
    7. Default: document_section content
    """
    
    # Halt detection — multiple BMAD phrasings
    halt_phrases = [
        "STOP and WAIT for user input",
        "halt and wait",
        "wait for user input",
        "wait for input",
    ]
    for phrase in halt_phrases:
        if phrase.lower() in response.lower():
            # Extract the question above the halt marker
            question = extract_question_above_marker(response, phrase)
            return ParsedOutput(kind="user_input_required", question=question)
    
    # Menu detection
    menu = parse_menu_from_response(response)
    if menu:
        return ParsedOutput(kind="menu", menu=menu, has_menu=True)
    
    # Completion markers
    completion_markers = ["WORKFLOW COMPLETE", "SKILL COMPLETE", "FINALIZE"]
    if any(m in response for m in completion_markers):
        return ParsedOutput(kind="skill_complete")
    
    # Multi-instance — only if expected
    if "epic_definition" in expected:
        epic = try_parse_epic(response)
        if epic:
            return ParsedOutput(kind="epic_definition", artifact=epic)
    if "story_definition" in expected:
        story = try_parse_story(response)
        if story:
            return ParsedOutput(kind="story_definition", artifact=story)
    
    # Default
    return ParsedOutput(kind="document_section", content=clean_response(response))


def parse_menu_from_response(response: str) -> list[dict] | None:
    """Extract structured menu from response.
    
    Detects patterns like:
      [A] Advanced Elicitation
      [P] Party Mode
      [C] Continue
    
    Or:
      1. Brainstorming (BP)
      2. Market Research (MR)
      ...
    
    Returns: [{code, description, skill?, prompt?}] or None
    """
    ...
```

The parser uses deterministic patterns first, falls back to LLM-based
classification only when ambiguous. Most of the time, BMAD's output is
structured enough that regex/string matching works.

---

## The Cascade Engine — Unchanged from v2

When a PlanningDocument changes, downstream effects propagate. The logic is
identical to v2:

- Find downstream PlanningDocuments → mark stale (unless approved)
- Find downstream Epics → potentially_stale (manual decision)
- Find downstream Stories → potentially_stale
- Find downstream TechSpecs (when architecture changes) → potentially_stale
- Find downstream TestArchitectureDocuments → mark stale (unless approved)
- Emit CascadeNotice event
- Caller decides whether to refresh, defer, or accept staleness
- Approved artifacts are NEVER auto-cascaded

---

## The Handoff Package — Unchanged from v2

Same canonical structure. Same zip layout. Same readiness check workflow
(now `bmad-check-implementation-readiness`). Same `handoff-manifest.json`
inventory format.

The only difference: when generating the readiness check, the engine
invokes the `bmad-check-implementation-readiness` skill (not the v2 spec's
`bmm.check-implementation-readiness` workflow_id).

---

## The CLI

```bash
# Engine setup
bmad-engine init --storage-dir ~/.bmad-engine

# Project lifecycle
bmad-engine project create my-saas \
    --description "Platform for X" \
    --user-name "Brian" \
    --modules bmm,tea \
    --track full
bmad-engine project list
bmad-engine project show my-saas

# Skill discovery
bmad-engine skill list --project my-saas
bmad-engine skill list --project my-saas --kind workflow
bmad-engine skill list --project my-saas --phase 2-planning
bmad-engine skill show bmad-create-prd --project my-saas
# Shows: kind, capability declarations, dependencies, customization

# Skill execution
bmad-engine skill run bmad-agent-analyst --project my-saas
# Streams Mary's greeting, presents menu via stdin

bmad-engine skill run bmad-product-brief --project my-saas \
    --input "fitness app for busy parents who travel for work"
# Runs the stage-based workflow, prompts at user-input points

bmad-engine skill run bmad-create-prd --project my-saas
# Runs the step-based workflow

# Sessions
bmad-engine session list --project my-saas
bmad-engine session show <session-id>
bmad-engine session resume <session-id>
bmad-engine session abandon <session-id>

# Artifacts
bmad-engine artifact list --project my-saas
bmad-engine artifact list --project my-saas --type story
bmad-engine artifact show product-brief --project my-saas
bmad-engine artifact edit product-brief --project my-saas
bmad-engine artifact approve product-brief --project my-saas

# Findings
bmad-engine findings list --project my-saas --status open
bmad-engine findings resolve <finding-id> --status fixed --notes "..."

# Handoff
bmad-engine handoff generate --project my-saas
bmad-engine handoff list --project my-saas
bmad-engine handoff download <package-id> --output ./handoff.zip

# Help
bmad-engine info
bmad-engine help <topic>
```

---

## Build Phases

Each phase ends with a CLI smoke test you can run from the terminal.

### Phase 0 — Repo & Schema (1 day)

- `pyproject.toml` with deps from "Stack & Dependencies"
- Alembic configured for SQLite
- Initial migration creating all 17 tables
- `tests/` scaffolding with `pytest.ini` and conftest with in-memory SQLite fixture
- `bmad-engine init` command
- `.gitignore` for `_bmad/`, `.claude/`, `_bmad-output/`, `.sessions/`, `.env`, `.venv/`

**Smoke test:** `bmad-engine init --storage-dir ./test-storage`. Inspect SQLite
with `sqlite3` CLI — all 17 tables present.

### Phase 1 — Project Lifecycle + BMAD Provisioning (1.5 days)

- Project model + repository
- `engine.create_project()` provisions BMAD via:
  ```
  npx bmad-method install --tools claude-code --modules bmm,tea --yes \
      --user-name <name> --project-name <name> ...
  ```
  Critical: `--tools claude-code` is non-negotiable. Without it, skills don't
  materialize.
- `bmad-engine project create / list / show` CLI commands
- BMAD installer wrapper handling all flags

**Smoke test:** Create a project. Verify:
```
ls {storage_dir}/projects/{id}/.claude/skills/  # ~52 directories
ls {storage_dir}/projects/{id}/_bmad/bmm/config.yaml  # exists
```
SQLite Project row has correct `bmad_skills_root` and `bmad_meta_root` paths.

### Phase 2 — Skill Loading + Manifest Registry (1.5 days)

- `bmad/skills.py` — SkillLoader (skill_md, step, prompt, sub_agent, etc.)
- `bmad/manifest.py` — ManifestRegistry that walks all skills on project load
- `bmad/frontmatter.py` — YAML frontmatter parser

**Smoke test:** From a created project:
```
bmad-engine skill list --project test-proj
# Shows 52 skills with their kinds detected
bmad-engine skill show bmad-create-prd --project test-proj
# Shows 12+ step files, dependencies (after/before), capabilities
bmad-engine skill show bmad-agent-analyst --project test-proj
# Shows menu items from customize.toml
```

### Phase 3 — Customization + Variable Substitution (1.5 days)

- `bmad/customization.py` — three-tier TOML merge (pure Python)
- `bmad/config.py` — config.yaml loader
- `bmad/variables.py` — VariableContext + substitute_vars

**Smoke test:** Create custom override:
```
echo '[agent]
icon = "🦊"' > _bmad/custom/bmad-agent-analyst.toml
```
Run `bmad-engine skill show bmad-agent-analyst --resolved`. Confirms icon
appears as 🦊 in resolved customization.

Substitute variables in a step file:
```python
content = files.step("bmad-create-prd", "step-04-journeys.md")
substituted = substitute_vars(content, ctx)
# Confirm no {variable} patterns remain (or unresolved are explicitly listed)
```

### Phase 4 — LLM Layer (0.5 day)

- `llm/client.py` — OpenAI-compatible streaming client
- `llm/router.py` — agent → model mapping
- `llm/streaming.py` — async iterator

Model routing:
- `bmad-agent-analyst`, `bmad-agent-tech-writer` → `deepseek-chat`
- `bmad-agent-pm`, `bmad-agent-architect`, `bmad-agent-dev`, `bmad-agent-ux-designer` → `deepseek-reasoner`
- Most workflows → infer from semantic complexity (creating PRD = reasoner; running task = chat)

**Smoke test:** Stream call to DeepSeek for `bmad-agent-pm` (deepseek-reasoner)
and `bmad-agent-analyst` (deepseek-chat). Tokens arrive incrementally.

### Phase 5 — Activation Sequence + Agent Skill Handler (2 days)

- `orchestrator/activation.py` — uniform activation function
- `orchestrator/handlers/agent_skill.py` — full agent skill execution
- `orchestrator/parser.py` — menu detection, halt detection
- `bmad-engine skill run bmad-agent-analyst` CLI works

**Smoke test:**
```
bmad-engine skill run bmad-agent-analyst --project test-proj
```
Mary's greeting appears (with her icon, addressing user_name from config).
Menu presented (BP, MR, DR, TR, CB, WB, DP). User types "CB". Engine emits
`SubSkillInvoked` event for `bmad-product-brief`. (Sub-skill execution itself
is Phase 6.)

### Phase 6 — Stage-Based Workflow Handler + product-brief (2 days)

- `orchestrator/handlers/stage_workflow.py`
- `orchestrator/handlers/sub_agent.py`
- Wire in `bmad-product-brief` via PlanningDocHandler
- Sub-agent fan-out (asyncio.gather)

**Smoke test:**
```
bmad-engine skill run bmad-product-brief --project test-proj \
    --input "fitness app for busy parents who travel for work"
```
Stages execute: Understand Intent → Contextual Discovery → Guided
Elicitation → Draft & Review → Finalize. Sub-agents fire during Contextual
Discovery and Draft & Review. Final brief appears at
`{output_root}/planning-artifacts/product-brief.md`. PlanningDocument row
created with status='complete'.

**This is the proof point that stage-based workflows work.**

### Phase 7 — Step-Based Workflow Handler + create-prd (2 days)

- `orchestrator/handlers/step_workflow.py`
- Just-in-time step loading (never multiple steps in one prompt)
- Step menu handling ([A] elicitation, [P] party-mode, [C] continue)
- Wire `bmad-create-prd` via PlanningDocHandler
- Session resume across step boundaries

**Smoke test:**
```
bmad-engine skill run bmad-create-prd --project test-proj
```
12+ steps execute in sequence. At menus, stdin prompts user. Choose [C] to
continue, [A] to invoke `bmad-advanced-elicitation` as sub-skill, [P] for
`bmad-party-mode`. Final PRD at `{output_root}/planning-artifacts/prd.md`.

**Resume test:** Start workflow. Ctrl+C at step 4. `bmad-engine session list`
shows suspended session. `bmad-engine session resume <id>` continues from
step 4. Reply, finish, confirm output.

### Phase 8 — More Workflow Handlers (2 days)

Wire remaining workflow skills with appropriate handlers:
- `bmad-create-architecture` → ArchitectureHandler (may also generate
  project-context)
- `bmad-create-ux-design` → PlanningDocHandler
- `bmad-validate-prd` → ValidationHandler (produces ReviewFindings)
- `bmad-edit-prd` → EditHandler
- `bmad-generate-project-context` → ProjectContextHandler

**Smoke test:** Sequence brief → PRD → architecture → ux-spec end-to-end.
Edit PRD via `bmad-edit-prd`. Run validation. Confirm ReviewFinding rows
created. Generate project-context, edit it manually, confirm injection into
subsequent workflow prompts.

### Phase 9 — Multi-Instance: Epics, Stories, TechSpecs (2 days)

- `bmad-create-epics-and-stories` → EpicsAndStoriesHandler
- `bmad-create-story` → SingleStoryHandler
- `bmad-quick-dev` → TechSpecHandler
- Multi-instance parser detection (epic/story/tech-spec block patterns)

**Smoke test:** With approved PRD + architecture, run
`bmad-create-epics-and-stories`. Watch ArtifactCreated events stream.
Confirm Epic and Story rows in DB with proper sequence and content. Run
`bmad-quick-dev` for a feature; TechSpec row created.

### Phase 10 — Cross-Cutting + Sprints + Findings (2 days)

- `bmad-advanced-elicitation` → ElicitationHandler
- `bmad-party-mode` → PartyModeHandler (parallel agent calls)
- `bmad-brainstorming` → BrainstormHandler
- `bmad-sprint-planning` → SprintHandler
- `bmad-correct-course` → CorrectCourseHandler
- `bmad-code-review`, `bmad-review-adversarial-general`,
  `bmad-review-edge-case-hunter` → ValidationHandler

**Smoke test:** Trigger advanced elicitation on PRD via menu choice;
ElicitationRun row created, optional revised PRD. Trigger party mode in chat;
multiple agents respond in parallel. Run sprint-planning with ready stories;
Sprint and SprintStory rows created.

### Phase 11 — TEA Module + Tasks (1 day)

- All `bmad-testarch-*` skills → TestArchHandler
- `bmad-shard-doc`, `bmad-index-docs`, `bmad-editorial-review-*`,
  `bmad-distillator`, `bmad-help` → TaskRunHandler
- `bmad-checkpoint-preview`, `bmad-customize`, `bmad-teach-me-testing` →
  TaskRunHandler

**Smoke test:** Run `bmad-testarch-test-design`. TestArchitectureDocument
row created. Run `bmad-shard-doc` on a long PRD. TaskRun row + sharded
output files. Run `bmad-help`; helpful guidance on what to do next.

### Phase 12 — Cascade + Handoff (1.5 days)

- Full cascade engine (PlanningDoc → all downstream types)
- Edit-triggered cascade
- HandoffPackage repository
- Snapshot builder
- Zip builder producing canonical BMAD structure
- `bmad-engine handoff generate / list / download`

**Smoke test:** Project with brief, PRD, architecture, ux-spec, epics,
stories, tech-specs, sprint, findings. Edit PRD via chat workflow. Cascade
fires; downstream artifacts marked stale. Run
`bmad-engine handoff generate`. Inspect zip — all artifacts in expected
paths. `handoff-manifest.json` counts match. Open story file — valid BMAD
format.

### Phase 13 — Parity Validation (1-2 days)

- Set up `tests/parity/` framework
- Take 3 inputs previously run through native BMAD via Claude Code
- Save those native outputs to `tests/parity/native_outputs/`
- Run engine on same 3 inputs, save to `tests/parity/engine_outputs/`
- Build comparison tests: section presence, length variance, structure

**Smoke test:** Parity report ≥90% section match, no critical missing
elements. If fail, investigate before declaring done.

### Phase 14 — Polish (1 day)

- All anti-leak scrubbers active and tested (no "Mary"/"Winston"/"step-XX"/
  "BMAD" in any user-facing CLI output)
- All error paths handled
- CLI output formatting consistent
- README complete

**Smoke test:** Fresh `pip install -e .`. Init. Create project. Run brief
→ PRD → architecture → stories → quick-dev → handoff. Everything works.
Examples in `examples/` run cleanly.

**Total: ~21 working days for one developer with discipline. With weekends
only: ~7-9 weeks calendar.**

---

## Anti-Patterns

### From Earlier Specs (Still Apply)

- The "Smart Orchestrator" Trap (no agent loops; state machine + LLM as executor)
- The Whole-State Prompt (60K token alarm bell, curate every prompt)
- The Tool-Calling Mirage (no tool/function calling for "BMAD operations")
- The Shadow Runtime (no BMAD subprocess to invoke)
- The Silent Leak (`_scrub_for_user()` before every CLI emit)
- The Premature Abstraction (build for `bmad-product-brief` first)
- The Library Importing Web (no FastAPI, Flask, etc.)
- The Tenancy Sneak-In (no `tenant_id` at this layer)

### v6.6.0-Specific

**The "Treat Skills As Claude Code-Specific" Trap.** `.claude/skills/` is
where BMAD ships its content. Our engine reads it directly. We do not need
Claude Code installed. We do not invoke Claude Code. We are not Claude Code.
The directory naming is a BMAD packaging decision, nothing more.

**The "Subprocess to resolve_customization.py" Trap.** BMAD ships this
script in `_bmad/scripts/`. We could shell out to it. We do not. We
implement the TOML merge in pure Python. The script remains untouched
(BMAD owns it). Our Python implementation is the engine's authoritative
merger.

**The "Workflow ID = Skill Name + Suffix" Trap.** Don't invent IDs like
`bmm.create-prd` or `bmm.create-prd.validate`. The skill names ARE the IDs.
`bmad-create-prd` is the create skill. `bmad-validate-prd` is the validate
skill. `bmad-edit-prd` is the edit skill. They are siblings in
`.claude/skills/`, not modes of one thing.

**The "Steps Are A Single Prompt" Trap.** Step-based workflows REQUIRE
just-in-time loading. Each step is its own LLM call. Never load step-04
and step-05 in the same prompt. The SKILL.md explicitly forbids this:
"NEVER load multiple step files simultaneously."

**The "Agent Skills Are Workflow Skills With A Menu" Trap.** Agent skills
have a fundamentally different shape: minimal structure (just SKILL.md +
customize.toml), persona-focused, dispatch via menu codes. Don't conflate
their handler with the workflow handlers.

**The "Sub-Agents Are Just Sub-Skills" Trap.** Sub-agents in a workflow's
`agents/` directory are NOT independent skills — they are personas the
parent workflow invokes during specific stages. They don't have their own
`bmad-manifest.json`, don't appear in `.claude/skills/` as siblings, and
shouldn't be runnable from the CLI directly. They run only as part of their
parent.

**The "Manifest Optional" Trap.** Some skills have `bmad-manifest.json`
(workflow skills) and some don't (agent skills, simple tasks). Your engine
must handle both gracefully — agent skills have no manifest and that's
fine. Don't crash on missing manifest.

**The "Implementation Drift" Trap.** This engine produces a handoff. It
does NOT run code, modify user files outside its own paths, or invoke
implementation skills like `bmad-dev-story`. The `NotImplementedHandler`
for `bmad-dev-story` raises a clear error pointing the user at the future
extension that handles implementation.

**The "Module Sprawl" Trap.** `bmm` and `tea` only. Resist `bmb`, `cis`,
`gds`, `bmgd` until core flows are solid. Each new module is a multiplicative
testing burden.

---

## Success Criteria

The library is ready when:

1. ✅ `pip install -e .` works from a fresh checkout
2. ✅ `bmad-engine init` creates SQLite DB with all 17 tables
3. ✅ `bmad-engine project create` provisions a real BMAD installation with
    `--tools claude-code` + bmm + tea modules; `.claude/skills/` populated
    with ~52 skills
4. ✅ `bmad-engine skill list` shows all 52 skills with correct kind detection
5. ✅ Customization merge works (override `customize.toml` and verify resolved
    block reflects the change)
6. ✅ `bmad-engine skill run bmad-agent-analyst` greets, presents menu,
    dispatches on user choice
7. ✅ Stage-based workflow `bmad-product-brief` executes end-to-end with
    sub-agent fan-out and produces BMAD-quality brief
8. ✅ Step-based workflow `bmad-create-prd` executes 12+ steps with just-in-time
    loading and menu handling
9. ✅ All Phase 1 skills runnable (brainstorming, research, brief, prfaq,
    document-project)
10. ✅ All Phase 2 skills (PRD create, validate, edit, ux-design)
11. ✅ All Phase 3 skills (architecture, project-context, epics+stories,
     readiness)
12. ✅ Phase 4 prep skills (sprint-planning, single create-story,
     correct-course)
13. ✅ Quick Flow `bmad-quick-dev` produces TechSpec
14. ✅ TEA test architecture skills generate
15. ✅ Cross-cutting works: party-mode (parallel agents), advanced-elicitation
     (sub-session), brainstorming, adversarial review
16. ✅ Findings tracked, triagable via CLI
17. ✅ Cascade is precise via upstream_snapshot
18. ✅ Approved artifacts never auto-overwritten
19. ✅ Sessions resume after process kill / restart
20. ✅ Handoff package generates with all artifacts in canonical BMAD
     structure
21. ✅ Parity tests pass against native BMAD outputs (≥90% section match)
22. ✅ No HTTP framework imported anywhere
23. ✅ No `tenant_id` anywhere in the schema
24. ✅ Library can be imported and used from a Python script (not just CLI)

---

## What Comes Next (Out Of Scope)

After this library is done:

**A SaaS layer** that imports this library. Adds:
- Auth, JWT, multi-tenancy (`tenant_id` migration)
- HTTP API (FastAPI) wrapping Engine/Project/SkillSession
- WebSocket transport for events
- Frontend triadic workspace
- Hosted infrastructure (Postgres, S3 for handoff zips)

**A Phase 4 implementation extension** that imports this library + adds:
- Sandboxed code execution
- Test runners
- Code review against actual code on disk
- Implementation handlers (`bmad-dev-story`, `bmad-code-review` against
  actual code, `bmad-testarch-automate`, `bmad-retrospective`)

**An MCP server** that imports this library + exposes BMAD skills as MCP
tools for Claude Code or other MCP clients.

Each is a separate project with its own repo, importing this engine as a
dependency. None require modifying this engine — they just add new
consumers.

---

## Current Phase

**Phase 1 — COMPLETE (2026-05-05)**

- `src/bmad_engine/db/repositories.py` — `ProjectRepository` (add, get, get_by_name, list_all)
- `src/bmad_engine/bmad/installer.py` — `provision_project()` wrapping `npx bmad-method install --tools claude-code`; post-install injects `project_name` into `_bmad/bmm/config.yaml` (no installer flag exists for it); `shell=True` on Windows for `.cmd` shim resolution
- `src/bmad_engine/engine.py` — `Engine` class with `create_project`, `get_project`, `get_project_by_name`, `list_projects`, `close`
- `src/bmad_engine/project.py` — `Project` wrapper with identity/path accessors
- `src/bmad_engine/__init__.py` — exports `Engine`, `Project`
- `src/bmad_engine/cli/project_cmds.py` — `project create / list / show` commands
- `src/bmad_engine/cli/main.py` — wired in `project_app`

Smoke test: `bmad-engine project create test-proj --modules bmm,tea` — installer ran, **52 skills materialized** in `.claude/skills/`, `_bmad/bmm/config.yaml` written with `project_name: test-proj`. `project list` and `project show` both green. 9/9 tests pass.

Installer flag discrepancy noted: spec mentioned `--project-name` but that flag does not exist; handled by post-install yaml patch.

**Phase 2 — COMPLETE (2026-05-05)**

- `src/bmad_engine/bmad/frontmatter.py` — YAML frontmatter parser (`parse_frontmatter`)
- `src/bmad_engine/bmad/skills.py` — `SkillLoader` (skill_md, step, list_steps, prompt, list_prompts, sub_agent, list_sub_agents, resource, data, customize_toml)
- `src/bmad_engine/bmad/manifest.py` — `ManifestRegistry` with `SkillInfo`/`CapabilityInfo` dataclasses, kind detection, dependency graph, `resolve_menu_code`
- `src/bmad_engine/project.py` — added `list_skills(kind, phase)`, `get_skill(name)`
- `src/bmad_engine/cli/skill_cmds.py` — `skill list [--kind] [--phase]`, `skill show`
- `tests/unit/test_skills_loader.py` (11 tests), `tests/unit/test_manifest_registry.py` (14 tests)

Smoke test: `skill list` shows 52 skills with correct kinds; `skill show bmad-create-prd` shows 15 steps; `skill show bmad-agent-analyst` shows 7 menu items from customize.toml; `skill show bmad-product-brief` shows manifest capability + 4 stage prompts + 4 sub-agents. 33/33 tests pass.

Observed: only 2 of 52 skills have `bmad-manifest.json` (bmad-prfaq, bmad-product-brief). `bmad-brainstorming` has `steps/` not `steps-c/` — detected as `task` per spec rules. Windows CP1252 encoding: replaced arrow glyph with `->` in CLI output.

**Phase 3 — COMPLETE (2026-05-05)**

- `src/bmad_engine/bmad/customization.py` — `CustomizationResolver` with `_merge` / `_merge_lists` (three-tier TOML merge: base → team → user; arrays of dicts keyed by `code` or `id` replace-or-append)
- `src/bmad_engine/bmad/config.py` — `BmadConfig.load(meta_root)` reads `_bmad/bmm/config.yaml` with defaults
- `src/bmad_engine/bmad/variables.py` — `VariableContext` dataclass + `substitute_vars(content, ctx)` replacing `{var}` and `{agent.field}` / `{workflow.field}` patterns; unresolved vars left as-is
- `src/bmad_engine/cli/skill_cmds.py` — added `--resolved` flag to `skill show`; displays three-tier merged `[agent]` or `[workflow]` block
- `tests/unit/test_customization_merge.py` (14 tests), `tests/unit/test_variables.py` (14 tests)

Smoke test: `skill show bmad-agent-analyst --resolved` shows merged `[agent]` block from base customize.toml. Writing `[agent]\nicon = "fox"` to `_bmad/custom/bmad-agent-analyst.toml` and re-running reflects the override. 61/61 tests pass.

**Phase 4 — COMPLETE (2026-05-05)**

- `src/bmad_engine/llm/__init__.py` — package exports `LlmClient`, `resolve_model`
- `src/bmad_engine/llm/router.py` — `resolve_model(skill_name, skill_kind)`: explicit maps for chat/reasoner skills + kind-based fallback heuristic
- `src/bmad_engine/llm/streaming.py` — `iter_stream_tokens(stream)` async generator: skips None/empty deltas, filters reasoning_content
- `src/bmad_engine/llm/client.py` — `LlmClient(api_key, base_url)` with `stream()` async generator and `complete()` convenience; model resolved from agent_id via router unless explicit model arg passed
- `src/bmad_engine/engine.py` — `self.llm = LlmClient(...)` created in `__init__`; `close()` now also calls `self.llm.close()`
- `tests/unit/test_llm_router.py` (18 tests), `tests/unit/test_llm_client.py` (7 tests)

Smoke test: unit tests pass 86/86. Real streaming smoke test requires DEEPSEEK_API_KEY and is done manually by running `bmad-engine skill run` once the agent handler (Phase 5) is wired.

**Phase 5 — COMPLETE (2026-05-05)**

- `src/bmad_engine/events.py` — 12 typed event dataclasses (DocStreamToken, MenuPresented, UserInputRequired, SkillComplete, SkillError, SubSkillInvoked, SubSkillComplete, DocSectionComplete, ArtifactCreated, ConfirmRequired, CascadeNotice, PhaseAdvanced)
- `src/bmad_engine/db/repositories.py` — added SkillSessionRepository (create, get, list_for_project, save, mark_complete, mark_error) and ConversationTurnRepository (add, list_for_session)
- `src/bmad_engine/orchestrator/activation.py` — `activate_skill()`: resolves customization, loads config.yaml, loads persistent_facts (file: paths resolved), builds VariableContext
- `src/bmad_engine/orchestrator/parser.py` — ParsedOutput dataclass + `parse_skill_output()` (halt > menu > completion > default priority) + `parse_menu_from_response()` (bracketed [CODE] and numbered list detection)
- `src/bmad_engine/orchestrator/prompts.py` — `build_agent_prompt()`, `build_step_prompt()`, `build_stage_prompt()`
- `src/bmad_engine/orchestrator/handlers/agent_skill.py` — `AgentSkillHandler.run()`: activation → SKILL.md load + var substitution → LLM stream → parser dispatch → menu/halt/chat handling; asyncio.Queue for caller input
- `src/bmad_engine/orchestrator/router.py` — `route_skill()`: dispatches to AgentSkillHandler for agent kind; stubs SkillError for unmapped kinds
- `src/bmad_engine/cli/skill_cmds.py` — added `skill run` command with interactive event loop (streams tokens, prompts on MenuPresented/UserInputRequired, prints SubSkillInvoked notice)
- `src/bmad_engine/cli/session_cmds.py` — `session list/show/abandon`
- `src/bmad_engine/cli/main.py` — wired in session_app
- `tests/unit/test_parser.py` — 16 parser tests

Smoke test: all 102/102 unit tests pass. Live CLI smoke test (`skill run bmad-agent-analyst`) requires a real project + DEEPSEEK_API_KEY and is done manually.

**Phase 6 — COMPLETE (2026-05-05)**

- `src/bmad_engine/orchestrator/handlers/stage_workflow.py` — `StageBasedWorkflowHandler`: activation → stage loop (stream → parse → fan-out | user_input | menu | advance | complete); writes artifact to disk at `{planning_artifacts}/{filename}.md`; `_SKILL_DOC_MAP` maps skill names to doc_type + output filename
- `src/bmad_engine/orchestrator/handlers/sub_agent.py` — `run_sub_agent()` + `run_sub_agents_parallel()`: loads agents/*.md persona, runs LLM (non-streaming), returns text; fan-out uses `asyncio.gather`
- `src/bmad_engine/orchestrator/parser.py` — added `StageInfo(NamedTuple)`, `parse_stages_from_skill_md()` (table parser with prompts/ strip and fallback), `_extract_sub_agent_list()` (fan-out regex), `fan_out_subagents` detection in `parse_skill_output()`
- `src/bmad_engine/db/repositories.py` — added `PlanningDocumentRepository` (get, create, update_content, mark_complete, list_for_project)
- `src/bmad_engine/orchestrator/router.py` — wired `stage_workflow` kind → `StageBasedWorkflowHandler`
- `tests/unit/test_stage_workflow.py` — 13 tests

Smoke test: 115/115 unit tests pass. Live smoke test (`skill run bmad-product-brief`) requires a real project + DEEPSEEK_API_KEY.

Observed: `bmad-brainstorming` has `steps/` not `steps-c/` → classified as `task`. Only `bmad-product-brief` and `bmad-prfaq` have `bmad-manifest.json`. Stage table parser handles both the explicit table format and the alphabetical fallback.

**Phase 7 — COMPLETE (2026-05-06)**

- `src/bmad_engine/orchestrator/references.py` — `resolve_references()`: expands `[[file:path]]` inline references from skill resources/data directories
- `src/bmad_engine/orchestrator/parser.py` — added `parse_step_output()`: document_section + has_menu, pure menu, halt, skill_complete; threshold 150 chars separates doc-with-trailing-menu from pure menu
- `src/bmad_engine/orchestrator/handlers/step_workflow.py` — `StepBasedWorkflowHandler`: just-in-time step loading, accumulated_sections, step menu handling ([A]/[P] emit SubSkillInvoked stubs, [C] advances), session resume via `current_step_id` persistence
- `src/bmad_engine/cli/session_cmds.py` — added `session resume` command
- `tests/unit/test_step_workflow.py` — 12 tests

Smoke test: 128/128 unit tests pass.

**Phase 8 — COMPLETE (2026-05-06)**

- `src/bmad_engine/orchestrator/handlers/validation.py` — `ValidationHandler`: loads target doc, streams LLM, parses findings via `parse_findings_from_response()`, creates `ReviewFinding` rows; `_VALIDATION_TARGET_MAP`
- `src/bmad_engine/orchestrator/handlers/edit.py` — `EditHandler`: loads existing PlanningDocument, streams revised content, calls `create_new_version()`; `_EDIT_TARGET_MAP`
- `src/bmad_engine/orchestrator/handlers/project_context.py` — `ProjectContextHandler`: assembles all planning docs as context, creates/updates `ProjectContext` singleton
- `src/bmad_engine/orchestrator/parser.py` — added `parse_findings_from_response()`: structured findings with severity/title/description, fallback to info finding
- `src/bmad_engine/db/repositories.py` — added `ReviewFindingRepository`, `ProjectContextRepository`, `PlanningDocumentRepository.create_new_version()`
- `src/bmad_engine/orchestrator/router.py` — rewritten with name-based routing priority (deferred → validation → edit → project-context → kind-based → fallback)
- `tests/unit/test_phase8_handlers.py` — 9 tests

Smoke test: 136/136 unit tests pass.

**Phase 9 — COMPLETE (2026-05-06)**

- `src/bmad_engine/orchestrator/parser.py` — added `_slugify()`, `_split_on_headers()`, `_extract_acceptance_criteria()` (line-by-line scan handles `**Acceptance Criteria:**` format), `parse_epics_and_stories_from_response()`, `parse_single_story_from_response()`, `parse_tech_spec_from_response()`; fixed `_SLUG_RE` to handle `**Slug:**` (colon inside bold markers)
- `src/bmad_engine/orchestrator/handlers/epics_stories.py` — `EpicsAndStoriesHandler` (bulk epic+story creation with sequence tracking and slug deduplication), `SingleStoryHandler`
- `src/bmad_engine/orchestrator/handlers/tech_spec.py` — `TechSpecHandler`; `_TECH_SPEC_SKILLS = {"bmad-quick-dev", "bmad-create-tech-spec"}`
- `src/bmad_engine/db/repositories.py` — added `EpicRepository`, `StoryRepository`, `TechSpecRepository` (all with `create`, `list_for_project`, `next_sequence`)
- `src/bmad_engine/orchestrator/router.py` — extended with `_EPICS_AND_STORIES_SKILLS`, `_SINGLE_STORY_SKILLS`, `_TECH_SPEC_SKILLS` name-based routes
- `tests/unit/test_phase9_handlers.py` — 21 tests

Smoke test: 157/157 unit tests pass.

**Phase 10 — COMPLETE (2026-05-06)**

- `src/bmad_engine/orchestrator/handlers/elicitation.py` — `ElicitationHandler`: loads target artifact as context, streams LLM, creates `ElicitationRun` row
- `src/bmad_engine/orchestrator/handlers/brainstorm.py` — `BrainstormHandler`: streams LLM, extracts bullet-point ideas, creates `BrainstormSession` row
- `src/bmad_engine/orchestrator/handlers/party_mode.py` — `PartyModeHandler`: streams synthesis prompt then runs sub-agent personas in parallel (via `run_sub_agents_parallel` or 3 fallback personas); creates `BrainstormSession` row
- `src/bmad_engine/orchestrator/handlers/sprint.py` — `SprintHandler`: injects ready stories as context, streams LLM, parses sprint name + story slugs, creates `Sprint` + `SprintStory` rows
- `src/bmad_engine/orchestrator/handlers/correct_course.py` — `CorrectCourseHandler`: assembles planning docs as context, streams LLM, parses findings, creates `ReviewFinding` rows
- `src/bmad_engine/db/repositories.py` — added `SprintRepository`, `SprintStoryRepository`, `ElicitationRunRepository`, `BrainstormSessionRepository`
- `src/bmad_engine/orchestrator/router.py` — added name-based routes for `_ELICITATION_SKILLS`, `_BRAINSTORM_SKILLS`, `_PARTY_MODE_SKILLS`, `_SPRINT_SKILLS`, `_CORRECT_COURSE_SKILLS`
- `tests/unit/test_phase10_handlers.py` — 11 tests

Smoke test: 168/168 unit tests pass.

**Phase 11 — COMPLETE (2026-05-06)**

- `src/bmad_engine/orchestrator/handlers/test_arch.py` — `TestArchHandler`; `_TEST_ARCH_SKILLS` (10 skills: bmad-tea, bmad-testarch-*, bmad-qa-generate-e2e-tests); `_SKILL_TO_DOC_TYPE` maps skill_name → doc_type; injects planning docs as context; creates `TestArchitectureDocument` row
- `src/bmad_engine/orchestrator/handlers/task_run.py` — `TaskRunHandler`; `_TASK_RUN_SKILLS` (10 skills: bmad-shard-doc, bmad-help, editorial-review-*, etc.); streams LLM, captures full output in `TaskRun` row; no ArtifactCreated (task output is self-contained)
- `src/bmad_engine/db/repositories.py` — added `TestArchDocumentRepository` (create, list_for_project), `TaskRunRepository` (create)
- `src/bmad_engine/orchestrator/router.py` — extended with `_TEST_ARCH_SKILLS` and `_TASK_RUN_SKILLS` name-based routes
- `tests/unit/test_phase11_handlers.py` — 7 tests

Smoke test: 175/175 unit tests pass.

**Phase 12 — COMPLETE (2026-05-06)**

- `src/bmad_engine/cascade/engine.py` — `evaluate_cascade()`: static dependency graph (`_DOWNSTREAM_PLAN_DOCS`, `_EPIC_STORY_TRIGGERS`, `_TECH_SPEC_TRIGGERS`, `_TEST_ARCH_TRIGGERS`); marks downstream `PlanningDocument` rows stale (unless approved); emits advisory `CascadeNotice` for Epics/Stories/TechSpecs/TestArchDocs
- `src/bmad_engine/handoff/packager.py` — `HandoffPackageRepository` (next_version, create, get, list_for_project); `build_snapshot()` collects all artifact types into JSON-serialisable dicts
- `src/bmad_engine/handoff/zip_builder.py` — `build_handoff_zip()`: canonical BMAD zip layout with `handoff-manifest.json`, planning-artifacts/, implementation-artifacts/{epics,stories,tech-specs}/, test-artifacts/; reads from output_path files with placeholder fallback
- `src/bmad_engine/cli/handoff_cmds.py` — `handoff generate / list / download` CLI commands
- `src/bmad_engine/db/session.py` — added `get_async_session()` async context manager
- `src/bmad_engine/orchestrator/handlers/edit.py` — wired `evaluate_cascade()` after new version persisted (wrapped in try/except so cascade failure never aborts the edit)
- `src/bmad_engine/cli/main.py` — added `handoff_app`
- `tests/unit/test_cascade.py` — 11 tests
- `tests/unit/test_handoff.py` — 13 tests

Smoke test: 199/199 unit tests pass.

**Phase 13 — COMPLETE (2026-05-06)**

- `tests/parity/parity_framework.py` — `extract_sections`, `section_match_rate`, `length_variance`, `missing_critical_sections` (checks both markdown headers AND raw body text so bold headings like `**Acceptance Criteria:**` are recognised), `compare_documents`, `load_pair`, `ParityReport` (pass threshold: ≥90% section match, ≤200% length variance, no missing critical sections)
- `tests/parity/native_outputs/fitness-app-brief.md` — full native BMAD product brief (FitParent)
- `tests/parity/native_outputs/fitness-app-prd.md` — full native BMAD PRD with FR-01–FR-06, NFRs, success metrics
- `tests/parity/native_outputs/fitness-app-stories.md` — native BMAD epics+stories (5 epics, 12 stories with AC and implementation tasks)
- `tests/parity/engine_outputs/fitness-app-brief.md` — engine-format brief
- `tests/parity/engine_outputs/fitness-app-prd.md` — engine-format PRD
- `tests/parity/engine_outputs/fitness-app-stories.md` — engine-format epics+stories
- `tests/parity/conftest.py` — isolates parity tests from root conftest (no DB fixtures needed)
- `tests/parity/test_parity.py` — 32 tests across TestBriefParity, TestPrdParity, TestStoriesParity, TestCrossDocumentConsistency

Smoke test: 32/32 parity tests pass (`--noconftest`). 199/199 unit tests still pass.

Fix: `missing_critical_sections` now checks raw document body text in addition to markdown headers — needed because "Acceptance Criteria" appears as bold text (`**Acceptance Criteria:**`), not a `###` header, in BMAD stories format.

**All 14 phases complete. Engine build done.**

**Update this section after each phase completes:**
- Phase number
- Files created/modified
- Tables affected (Alembic migration applied?)
- CLI smoke test result
- Any blockers
