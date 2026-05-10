# bmad-engine

A standalone Python library that runs the **BMAD v6.6.0 methodology** programmatically.

The engine consumes a BMAD installation, drives 50+ BMAD skills through an explicit state machine, persists every artifact in SQLite (Postgres-compatible models), and produces a versioned, downloadable handoff package ready for an implementation environment.

**This is a library — not a service.** No HTTP framework, no agent framework, no auth layer. A library that other code imports and calls.

---

## What It Does

| Capability | Detail |
|-----------|--------|
| **Project provisioning** | Runs `npx bmad-method install` and sets up a project directory |
| **Skill discovery** | Walks `.claude/skills/`, reads manifests, builds a dependency graph |
| **Skill execution** | Runs any of 50+ BMAD skills: agent personas, stage-based workflows, step-based workflows, and utility tasks |
| **Event streaming** | Yields typed Python events (tokens, menus, questions, completions) as the skill runs |
| **Artifact persistence** | All output lands in SQLite + on disk under `_bmad-output/` |
| **Cascade tracking** | Changes to upstream artifacts (e.g. PRD) mark downstream artifacts stale |
| **Handoff packaging** | Bundles all artifacts into a versioned zip in the canonical BMAD layout |

---

## Requirements

- Python 3.12+
- Node.js 18+ (for `npx bmad-method install`)
- A [DeepSeek API key](https://platform.deepseek.com/) — or any OpenAI-compatible API

---

## Installation

```bash
# Clone the repo and install in editable mode
git clone https://github.com/your-org/bmad-engine
cd bmad-engine

# Using uv (recommended)
uv sync
uv run bmad-engine --help

# Or using pip
pip install -e .
bmad-engine --help
```

---

## 5-Minute Quickstart

```bash
# 1. Initialize engine storage (creates SQLite DB with all 17 tables)
bmad-engine init --storage-dir ~/.bmad-engine

# 2. Create a project (provisions a full BMAD installation — takes ~60s)
bmad-engine project create my-saas \
    --storage-dir ~/.bmad-engine \
    --description "A SaaS platform for X" \
    --user-name "Alex" \
    --modules bmm,tea

# 3. List available skills
bmad-engine skill list --project my-saas --storage-dir ~/.bmad-engine

# 4. Run the product brief workflow
bmad-engine skill run bmad-product-brief \
    --project my-saas \
    --storage-dir ~/.bmad-engine \
    --input "A fitness app for busy parents who travel for work"

# 5. Create a PRD from the brief
bmad-engine skill run bmad-create-prd \
    --project my-saas \
    --storage-dir ~/.bmad-engine

# 6. Generate a handoff package
bmad-engine handoff generate --project my-saas --storage-dir ~/.bmad-engine
```

---

## Python API

```python
import asyncio, os
from bmad_engine import Engine

async def main():
    engine = Engine(
        storage_dir="~/.bmad-engine",
        llm_api_key=os.environ["DEEPSEEK_API_KEY"],
    )

    # Create (or retrieve) a project
    project = await engine.create_project(
        name="my-saas",
        description="A SaaS for X",
        user_name="Alex",
    )

    # Run a skill and stream events
    from bmad_engine.orchestrator.router import route_skill
    from bmad_engine.db.repositories import SkillSessionRepository
    from bmad_engine.db.session import make_session_factory
    from bmad_engine.events import (
        DocStreamToken, UserInputRequired, MenuPresented, SkillComplete
    )

    async with make_session_factory(engine._sqla_engine)() as db:
        repo = SkillSessionRepository(db)
        session_row = await repo.create(
            project_id=project.id,
            skill_name="bmad-product-brief",
            skill_kind="stage_workflow",
            initial_input="fitness app for busy parents",
        )

        async for event in route_skill(session_row, db, engine):
            match event:
                case DocStreamToken(token=t):
                    print(t, end="", flush=True)
                case UserInputRequired(question=q):
                    reply = input(f"\n{q}\n> ")
                    session_row.pending_user_input = reply
                case MenuPresented(menu=m):
                    print(f"\nMenu: {m}")
                    choice = input("Choice: ")
                    session_row.pending_user_input = choice
                case SkillComplete():
                    print("\n[Done]")
                    break

asyncio.run(main())
```

See [`examples/demo.py`](examples/demo.py) for a complete, runnable demonstration.

---

## CLI Reference

```
bmad-engine init            Initialize engine storage directory
bmad-engine version         Print installed version

bmad-engine project create  Provision a new BMAD project
bmad-engine project list    List all projects
bmad-engine project show    Show project details

bmad-engine skill list      List available skills (filterable by kind/phase)
bmad-engine skill show      Show skill details and resolved customization
bmad-engine skill run       Run a skill interactively

bmad-engine session list    List skill sessions
bmad-engine session show    Show session details
bmad-engine session resume  Resume a suspended session
bmad-engine session abandon Mark a session as abandoned

bmad-engine handoff generate  Generate a handoff package zip
bmad-engine handoff list      List handoff packages
bmad-engine handoff download  Download a handoff package
```

---

## Skill Kinds

| Kind | Examples | Description |
|------|---------|-------------|
| `agent` | `bmad-agent-pm`, `bmad-agent-analyst` | Persona-based agents with interactive menus |
| `stage_workflow` | `bmad-product-brief`, `bmad-prfaq` | Named-stage workflows that fan out to sub-agents |
| `step_workflow` | `bmad-create-prd`, `bmad-create-architecture` | Sequential numbered-step workflows |
| `task` | `bmad-shard-doc`, `bmad-help`, `bmad-editorial-review-prose` | Single-shot utility tasks |

---

## BMAD Methodology Phases

```
Phase 1 — Analysis:     bmad-product-brief, bmad-research, bmad-brainstorming
Phase 2 — Planning:     bmad-create-prd, bmad-validate-prd, bmad-create-ux-design
Phase 3 — Solutioning:  bmad-create-architecture, bmad-create-epics-and-stories
Phase 4 — Preparation:  bmad-sprint-planning, bmad-quick-dev, bmad-create-story
TEA Module:             bmad-tea, bmad-testarch-*, bmad-qa-generate-e2e-tests
```

---

## Artifacts Produced

| Artifact | Type | Location |
|---------|------|----------|
| Product Brief | Planning Doc | `_bmad-output/planning-artifacts/product-brief.md` |
| PRD | Planning Doc | `_bmad-output/planning-artifacts/prd.md` |
| Architecture | Planning Doc | `_bmad-output/planning-artifacts/architecture.md` |
| UX Spec | Planning Doc | `_bmad-output/planning-artifacts/ux-spec.md` |
| Epics | Multi-instance | `_bmad-output/implementation-artifacts/epics/` |
| Stories | Multi-instance | `_bmad-output/implementation-artifacts/stories/` |
| Tech Specs | Multi-instance | `_bmad-output/implementation-artifacts/tech-specs/` |
| Test Strategy | Test Arch Doc | `_bmad-output/test-artifacts/test-strategy.md` |

---

## Events Reference

| Event | When emitted |
|-------|-------------|
| `DocStreamToken` | Each LLM token during artifact generation |
| `DocSectionComplete` | A document section finishes writing |
| `ArtifactCreated` | A new Epic, Story, or TechSpec is persisted |
| `UserInputRequired` | Skill paused — needs user answer |
| `MenuPresented` | Skill showing a choice menu |
| `ConfirmRequired` | Skill asking for approve/refine decision |
| `SubSkillInvoked` | Workflow dispatched to a sub-skill |
| `SubSkillComplete` | Sub-skill finished |
| `CascadeNotice` | Upstream change may affect downstream artifacts |
| `SkillComplete` | Skill finished successfully |
| `SkillError` | Skill encountered an unrecoverable error |

---

## Configuration

The engine reads from three sources, in priority order:

1. **Constructor arguments** — `Engine(storage_dir=..., llm_api_key=...)`
2. **Environment variables** — `DEEPSEEK_API_KEY`, `BMAD_STORAGE_DIR`
3. **Project-level config** — `_bmad/bmm/config.yaml` inside each project directory

---

## Architecture

```
bmad-engine/
├── src/bmad_engine/
│   ├── engine.py            # Engine — factory, project lifecycle
│   ├── project.py           # Project — identity, skill registry
│   ├── events.py            # 13 typed event dataclasses
│   ├── config.py            # EngineConfig (Pydantic)
│   ├── db/                  # SQLAlchemy models + repositories (17 tables)
│   ├── bmad/                # BMAD file format readers (manifests, skills, toml merge)
│   ├── llm/                 # LLM client + model routing
│   ├── orchestrator/        # Skill activation, routing, and per-kind handlers
│   ├── cascade/             # Artifact dependency tracking
│   ├── handoff/             # Snapshot builder + zip packager
│   └── cli/                 # Typer CLI (init, project, skill, session, handoff)
├── tests/
│   ├── unit/                # 199 unit tests
│   └── parity/              # Output parity tests (engine vs native BMAD)
└── examples/
    └── demo.py              # Complete end-to-end demonstration
```

---

## Development

```bash
# Run unit tests
uv run pytest tests/unit/ -q

# Run parity tests (no DB required)
uv run pytest tests/parity/ -v --noconftest

# Run all tests
uv run pytest

# Apply migrations
uv run alembic upgrade head
```

---

## License

Proprietary. See LICENSE for details.
