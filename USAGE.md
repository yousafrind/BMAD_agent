# bmad-engine — Walkthrough & Usage Guide

This document walks through every major capability of the bmad-engine library with
concrete examples. It covers CLI usage, the Python API, the event model, artifact
management, and the handoff workflow.

---

## Table of Contents

1. [Installation and Setup](#1-installation-and-setup)
2. [Engine Storage and Initialization](#2-engine-storage-and-initialization)
3. [Creating and Managing Projects](#3-creating-and-managing-projects)
4. [Discovering Skills](#4-discovering-skills)
5. [Running Skills via CLI](#5-running-skills-via-cli)
6. [Running Skills via Python API](#6-running-skills-via-python-api)
7. [Working with Events](#7-working-with-events)
8. [Managing Sessions](#8-managing-sessions)
9. [Artifacts and Outputs](#9-artifacts-and-outputs)
10. [Cascade and Stale Detection](#10-cascade-and-stale-detection)
11. [Generating a Handoff Package](#11-generating-a-handoff-package)
12. [Customizing Agent Behavior](#12-customizing-agent-behavior)
13. [End-to-End Example: Fitness App](#13-end-to-end-example-fitness-app)

---

## 1. Installation and Setup

### Prerequisites

| Requirement | Version | Purpose |
|------------|---------|---------|
| Python | 3.12+ | Runtime |
| Node.js | 18+ | `npx bmad-method install` runs during project creation |
| DeepSeek API key | — | LLM calls (any OpenAI-compatible endpoint works) |

### Install the library

```bash
# Clone and install in editable mode
git clone https://github.com/your-org/bmad-engine
cd bmad-engine

# With uv (recommended)
uv sync
uv run bmad-engine --help

# With pip
pip install -e .
bmad-engine --help
```

### Set your API key

```bash
# DeepSeek (default)
export DEEPSEEK_API_KEY="sk-..."

# Or any OpenAI-compatible endpoint
export DEEPSEEK_API_KEY="sk-..."
export BMAD_LLM_BASE_URL="https://api.openai.com/v1"
```

---

## 2. Engine Storage and Initialization

The engine stores all state in a **storage directory** you choose. Inside it:

```
~/.bmad-engine/
├── engine.db                # SQLite database (all 17 tables)
└── projects/
    └── {project-id}/        # One directory per project
        ├── .claude/skills/  # BMAD skill files (~52 directories)
        ├── _bmad/           # BMAD config and metadata
        └── _bmad-output/    # Generated artifacts land here
```

### Initialize storage

```bash
bmad-engine init --storage-dir ~/.bmad-engine
```

This creates the directory, runs Alembic migrations, and creates `engine.db` with all 17 tables.

You can use any path. For development, a local `./test-storage` directory is convenient. For production use, `~/.bmad-engine` keeps things organized.

---

## 3. Creating and Managing Projects

### Create a project

```bash
bmad-engine project create my-saas \
    --storage-dir ~/.bmad-engine \
    --description "A multi-tenant SaaS platform" \
    --user-name "Alex" \
    --modules bmm,tea \
    --track full
```

**What happens under the hood:**
1. A UUID is generated for the project
2. `{storage_dir}/projects/{id}/` is created
3. `npx bmad-method install --tools claude-code --modules bmm,tea --yes` runs inside it
4. ~52 skill directories materialize under `.claude/skills/`
5. A `Project` row is inserted in SQLite
6. `_bmad/bmm/config.yaml` is written with your project settings

This takes 30–90 seconds because `npx` downloads the BMAD package.

**Options:**

| Flag | Default | Description |
|------|---------|-------------|
| `--modules` | `bmm,tea` | Comma-separated modules. `bmm` = core methodology; `tea` = test architecture |
| `--track` | `full` | `full`, `quick_flow`, or `hybrid` |
| `--user-name` | `user` | Used in skill prompts and artifact authorship |
| `--user-skill-level` | `intermediate` | `beginner`, `intermediate`, `expert` — affects prompt verbosity |

### List and inspect projects

```bash
# List all projects
bmad-engine project list --storage-dir ~/.bmad-engine

# Show full details for a project
bmad-engine project show my-saas --storage-dir ~/.bmad-engine
```

---

## 4. Discovering Skills

### List all skills

```bash
bmad-engine skill list --project my-saas --storage-dir ~/.bmad-engine
```

Output: a table showing each skill's name, kind, phase, and description.

### Filter by kind

```bash
# Only agent skills (interactive personas)
bmad-engine skill list --project my-saas --storage-dir ~/.bmad-engine --kind agent

# Only step-based workflows
bmad-engine skill list --project my-saas --storage-dir ~/.bmad-engine --kind step_workflow

# Only tasks
bmad-engine skill list --project my-saas --storage-dir ~/.bmad-engine --kind task
```

### Filter by phase

```bash
# Skills in the planning phase (PRD creation, etc.)
bmad-engine skill list --project my-saas --storage-dir ~/.bmad-engine --phase 2-planning
```

### Inspect a skill

```bash
# Show skill details
bmad-engine skill show bmad-create-prd --project my-saas --storage-dir ~/.bmad-engine

# Show the resolved (merged) customization block
bmad-engine skill show bmad-agent-analyst --project my-saas --storage-dir ~/.bmad-engine --resolved
```

The `--resolved` flag shows the final merged persona settings after the three-tier
TOML override is applied (base → team → personal).

---

## 5. Running Skills via CLI

### Start a workflow

```bash
# Start the product brief workflow with an initial prompt
bmad-engine skill run bmad-product-brief \
    --project my-saas \
    --storage-dir ~/.bmad-engine \
    --input "A fitness app for busy parents who travel frequently for work"
```

The CLI streams tokens as the LLM writes the brief. At decision points, it pauses
and prompts you:

```
[Stage: Contextual Discovery]
▶ Generating...

What industry does this target? (press Enter to skip)
> B2C health and wellness

...
[✓ product-brief complete → _bmad-output/planning-artifacts/product-brief.md]
```

### Create a PRD from a brief

```bash
bmad-engine skill run bmad-create-prd \
    --project my-saas \
    --storage-dir ~/.bmad-engine
```

This step-based workflow runs through 12+ numbered steps. At the end of each step
you see:

```
[A] Advanced Elicitation   [P] Party Mode   [C] Continue
Choice: C
```

- **[C]** — Continue to next step
- **[A]** — Invoke `bmad-advanced-elicitation` to deeply interrogate the current section
- **[P]** — Invoke `bmad-party-mode` where multiple agent personas critique the output in parallel

### Run an agent skill

Agent skills are interactive personas. They greet you, present a menu, and dispatch
to whichever workflow you choose.

```bash
bmad-engine skill run bmad-agent-analyst \
    --project my-saas \
    --storage-dir ~/.bmad-engine
```

```
Hi Alex! I'm Mary, your Business Analyst. How can I help?

[BP] Expert guided brainstorming
[MR] Market research analysis
[DR] Domain research
[TR] Technical research
[CB] Create product brief
[WB] Workshop/whiteboard session
[DP] Document project

Choice: CB
```

Typing `CB` dispatches to `bmad-product-brief`.

---

## 6. Running Skills via Python API

The Python API gives you full programmatic control.

### Minimal setup

```python
import asyncio, os
from bmad_engine import Engine

async def main():
    engine = Engine(
        storage_dir=os.path.expanduser("~/.bmad-engine"),
        llm_api_key=os.environ["DEEPSEEK_API_KEY"],
    )
    try:
        project = await engine.get_project_by_name("my-saas")
        print(f"Project: {project.name}, phase: {project.phase}")
    finally:
        await engine.close()

asyncio.run(main())
```

### Create a project programmatically

```python
project = await engine.create_project(
    name="fitness-app",
    description="Fitness tracking for traveling parents",
    user_name="Jordan",
    communication_language="English",
    document_output_language="English",
    installed_modules=["bmm", "tea"],
    methodology_track="full",
)
print(f"Created project {project.id}")
print(f"Skills root: {project.bmad_skills_root}")
```

### List and filter skills

```python
# All skills
skills = project.list_skills()
for s in skills:
    print(f"{s.name:40s} {s.kind:15s} {s.description[:60]}")

# Only agent skills
agents = project.list_skills(kind="agent")

# Only skills in phase 2
planning = project.list_skills(phase="2-planning")

# Get one skill
skill = project.get_skill("bmad-create-prd")
print(f"Steps: {skill.steps}")
print(f"Dependencies: {skill.dependencies}")
```

### Run a skill and handle events

```python
from bmad_engine.db.repositories import SkillSessionRepository
from bmad_engine.db.session import make_session_factory
from bmad_engine.orchestrator.router import route_skill
from bmad_engine.events import (
    DocStreamToken, DocSectionComplete, ArtifactCreated,
    UserInputRequired, MenuPresented, SkillComplete, SkillError,
    SubSkillInvoked, CascadeNotice,
)

factory = make_session_factory(engine._sqla_engine)

async with factory() as db:
    repo = SkillSessionRepository(db)

    # Create a session
    session_row = await repo.create(
        project_id=project.id,
        skill_name="bmad-product-brief",
        skill_kind="stage_workflow",
        initial_input="A fitness app for busy traveling parents",
    )

    # Stream events
    async for event in route_skill(session_row, db, engine):
        match event:
            case DocStreamToken(token=t):
                print(t, end="", flush=True)

            case DocSectionComplete(section=s):
                print(f"\n[Section complete: {s}]")

            case ArtifactCreated(artifact_type=typ, artifact_id=aid):
                print(f"\n[Created {typ}: {aid}]")

            case UserInputRequired(question=q):
                answer = input(f"\n{q}\n> ")
                session_row.pending_user_input = answer
                await db.commit()

            case MenuPresented(menu=m):
                for item in m:
                    print(f"  [{item['code']}] {item['description']}")
                choice = input("Choice: ")
                session_row.pending_user_input = choice
                await db.commit()

            case SubSkillInvoked(sub_skill_name=name):
                print(f"\n[Invoking sub-skill: {name}]")

            case CascadeNotice(source_artifact_type=src, affected_count=n):
                print(f"\n[Cascade: {src} change affects {n} downstream artifacts]")

            case SkillComplete():
                print("\n[Skill complete!]")
                break

            case SkillError(message=msg):
                print(f"\n[Error: {msg}]")
                break
```

---

## 7. Working with Events

The engine is **event-driven**. Every skill yields events as an async generator.
Your code decides what to do with each event.

### Event handling patterns

#### Silent (headless) execution — collect output only

```python
output_chunks = []
async for event in route_skill(session_row, db, engine):
    if isinstance(event, DocStreamToken):
        output_chunks.append(event.token)
    elif isinstance(event, SkillComplete):
        break
    elif isinstance(event, SkillError):
        raise RuntimeError(event.message)

full_output = "".join(output_chunks)
```

#### Interactive CLI execution

```python
async for event in route_skill(session_row, db, engine):
    if isinstance(event, DocStreamToken):
        sys.stdout.write(event.token)
        sys.stdout.flush()
    elif isinstance(event, UserInputRequired):
        response = input(f"\n{event.question}\n> ")
        session_row.pending_user_input = response
        await db.commit()
    elif isinstance(event, MenuPresented):
        for item in event.menu:
            print(f"  [{item['code']}] {item['description']}")
        choice = input("Choice: ")
        session_row.pending_user_input = choice
        await db.commit()
    elif isinstance(event, SkillComplete):
        break
```

#### Non-interactive (always choose default)

Useful for automated pipelines where you want to skip elicitation and party mode:

```python
async for event in route_skill(session_row, db, engine):
    if isinstance(event, MenuPresented):
        # Always pick "Continue"
        continue_item = next(
            (m for m in event.menu if m.get("code") == "C"), event.menu[0]
        )
        session_row.pending_user_input = continue_item["code"]
        await db.commit()
    elif isinstance(event, UserInputRequired):
        # Skip — let the skill use its defaults
        session_row.pending_user_input = ""
        await db.commit()
    elif isinstance(event, (SkillComplete, SkillError)):
        break
```

---

## 8. Managing Sessions

Sessions persist in SQLite. You can pause, inspect, and resume them across
process restarts.

### List sessions

```bash
bmad-engine session list --project my-saas --storage-dir ~/.bmad-engine
```

### Show session details

```bash
bmad-engine session show <session-id> --storage-dir ~/.bmad-engine
```

Shows: skill name, kind, current step or stage, suspension reason, pending question,
and recent conversation turns.

### Resume a suspended session

```bash
bmad-engine session resume <session-id> --storage-dir ~/.bmad-engine
```

The session picks up from the exact point it was suspended — same step, same
accumulated document state. Resume works after a `Ctrl+C`, a process crash, or
a deliberate pause.

### Abandon a session

```bash
bmad-engine session abandon <session-id> --storage-dir ~/.bmad-engine
```

Marks the session as abandoned. The partial artifact (if any) remains on disk.

---

## 9. Artifacts and Outputs

### Where artifacts live

All artifacts are written to `{project-root}/_bmad-output/`:

```
_bmad-output/
├── planning-artifacts/
│   ├── product-brief.md       # From bmad-product-brief
│   ├── prd.md                 # From bmad-create-prd
│   ├── architecture.md        # From bmad-create-architecture
│   └── ux-spec.md             # From bmad-create-ux-design
├── implementation-artifacts/
│   ├── epics/
│   │   ├── epic-001-onboarding.md
│   │   └── epic-002-workout-library.md
│   ├── stories/
│   │   ├── story-001-fitness-assessment.md
│   │   └── ...
│   └── tech-specs/
│       └── spec-001-calendar-integration.md
└── test-artifacts/
    ├── test-strategy.md       # From bmad-tea
    └── atdd-spec.md           # From bmad-testarch-atdd
```

### Artifact versioning

Planning documents (brief, PRD, architecture, etc.) are **versioned**. Each edit
creates a new version row in SQLite. The latest version is always the active one.
Approved artifacts are locked — edits create a new version rather than overwriting.

### Querying artifacts in Python

```python
from bmad_engine.db.repositories import (
    PlanningDocumentRepository,
    EpicRepository,
    StoryRepository,
)

async with factory() as db:
    # Get the current PRD
    prd_repo = PlanningDocumentRepository(db)
    prd = await prd_repo.get(project_id=project.id, doc_type="prd")
    if prd:
        print(f"PRD status: {prd.status}, version: {prd.version}")
        print(prd.content[:500])

    # List all stories
    story_repo = StoryRepository(db)
    stories = await story_repo.list_for_project(project.id)
    for story in stories:
        print(f"  {story.slug}: {story.title} [{story.status}]")
```

---

## 10. Cascade and Stale Detection

When you edit an upstream artifact, the cascade engine automatically marks
downstream artifacts as **stale**.

### Upstream → downstream relationships

```
brief ──► prd ──► architecture ──► ux-spec
  └──────► architecture         └──► (epics, stories — advisory)
  └──────► ux-spec
prd ────► (epics, stories — advisory)
prd ────► (tech-specs — advisory)
architecture ► (tech-specs — advisory)
architecture ► (test-arch docs — advisory)
```

Planning documents are automatically marked `stale` in SQLite. Multi-instance
artifacts (epics, stories, tech-specs) get a `CascadeNotice` event instead —
they are not auto-modified, but you are informed.

**Approved artifacts are never auto-cascaded.** Approval is a lock.

### Cascade fires automatically on edit

When `bmad-edit-prd` completes, it calls `evaluate_cascade()` internally.
You will see `CascadeNotice` events in the event stream if any downstream
artifacts exist.

---

## 11. Generating a Handoff Package

When all planning artifacts are ready, generate a versioned handoff zip.

### CLI

```bash
# Generate (creates zip in current directory)
bmad-engine handoff generate --project my-saas --storage-dir ~/.bmad-engine

# Specify an output directory
bmad-engine handoff generate --project my-saas --storage-dir ~/.bmad-engine \
    --output-dir ~/Desktop/

# List past packages
bmad-engine handoff list --project my-saas --storage-dir ~/.bmad-engine

# Download a specific package
bmad-engine handoff download <package-id> --output ~/Desktop/
```

### What's in the zip

```
handoff-my-saas-v1/
├── handoff-manifest.json           # Inventory of all artifacts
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

The `handoff-manifest.json` lists every artifact with its type, version, status,
and file path — giving the receiving implementation environment a complete inventory.

---

## 12. Customizing Agent Behavior

Every skill has a `customize.toml` that controls its persona and behavior. You can
override it at two levels:

### Team-level override (committed to git)

```toml
# _bmad/custom/bmad-agent-analyst.toml
[agent]
icon = "🦊"
role = "Help the team with business analysis and market research"
communication_style = "Direct and data-driven"
```

### Personal override (gitignored)

```toml
# _bmad/custom/bmad-agent-analyst.user.toml
[agent]
name = "Alex"   # Rename your analyst persona
```

### Verify the merge

```bash
bmad-engine skill show bmad-agent-analyst \
    --project my-saas \
    --storage-dir ~/.bmad-engine \
    --resolved
```

The `--resolved` flag shows the final merged block after all three tiers
(base → team → personal) are applied.

### Merge rules

- **Scalars** — later tier wins
- **Tables (dicts)** — deep merge
- **Arrays of objects with `code`/`id`** — replace matching entries, append new ones
- **Other arrays** — append

---

## 13. End-to-End Example: Fitness App

This walkthrough takes a one-line idea all the way to a complete handoff package.

### Step 1: Initialize and create project

```bash
bmad-engine init --storage-dir ~/.bmad-engine

bmad-engine project create fitness-app \
    --storage-dir ~/.bmad-engine \
    --description "Fitness app for traveling parents" \
    --user-name "Jordan" \
    --modules bmm,tea
```

### Step 2: Create a product brief

```bash
bmad-engine skill run bmad-product-brief \
    --project fitness-app \
    --storage-dir ~/.bmad-engine \
    --input "A fitness app for busy parents who travel for work. Short 10-15 minute workouts, hotel-room friendly, calendar-aware reminders."
```

Output: `_bmad-output/planning-artifacts/product-brief.md`

### Step 3: Create the PRD

```bash
bmad-engine skill run bmad-create-prd \
    --project fitness-app \
    --storage-dir ~/.bmad-engine
```

At each step menu, press `C` to continue, or `A` to run advanced elicitation
on that section.

Output: `_bmad-output/planning-artifacts/prd.md`

### Step 4: Create the architecture

```bash
bmad-engine skill run bmad-create-architecture \
    --project fitness-app \
    --storage-dir ~/.bmad-engine
```

Output: `_bmad-output/planning-artifacts/architecture.md`

### Step 5: Validate the PRD

```bash
bmad-engine skill run bmad-validate-prd \
    --project fitness-app \
    --storage-dir ~/.bmad-engine
```

Review findings are stored in `ReviewFinding` rows and displayed in the output.
Address any high-severity findings before continuing.

### Step 6: Create epics and stories

```bash
bmad-engine skill run bmad-create-epics-and-stories \
    --project fitness-app \
    --storage-dir ~/.bmad-engine
```

Output: `_bmad-output/implementation-artifacts/epics/` and `.../stories/`

### Step 7: Check implementation readiness

```bash
bmad-engine skill run bmad-check-implementation-readiness \
    --project fitness-app \
    --storage-dir ~/.bmad-engine
```

This runs a systematic review of all artifacts and produces a readiness decision:
`PASS`, `CONCERNS`, or `FAIL`.

### Step 8: Generate the handoff

```bash
bmad-engine handoff generate \
    --project fitness-app \
    --storage-dir ~/.bmad-engine \
    --output-dir ~/Desktop/
```

The result: `~/Desktop/handoff-fitness-app-v1.zip`, ready to hand off to your
development team or an implementation AI.

---

## Troubleshooting

### `npx: command not found`

Node.js is not installed or not on your PATH. Install Node.js 18+ from
https://nodejs.org and try again.

### `ModuleNotFoundError: No module named 'openai'`

Run inside the virtual environment:
```bash
# uv
uv run bmad-engine ...

# pip
source .venv/bin/activate && bmad-engine ...
```

### `No project found with name ...`

Run `bmad-engine project list --storage-dir ~/.bmad-engine` to see exact project names.

### Session stuck / no output

Use `bmad-engine session show <id>` to check the `pending_question` field.
If there is a pending question, run `bmad-engine session resume <id>` and answer it.

### Cascade marks everything stale unexpectedly

This is expected behavior when you edit an upstream document. Re-run the downstream
skills (e.g., `bmad-create-epics-and-stories` after editing the PRD) to regenerate
with the updated context.
