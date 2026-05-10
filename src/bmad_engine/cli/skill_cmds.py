"""CLI commands: bmad-engine skill list / show / run."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

skill_app = typer.Typer(name="skill", help="Inspect available BMAD skills.", no_args_is_help=True)
console = Console()

_KIND_LABEL = {
    "agent": "[bold cyan]agent[/bold cyan]",
    "step_workflow": "[green]step_workflow[/green]",
    "stage_workflow": "[yellow]stage_workflow[/yellow]",
    "task": "[dim]task[/dim]",
}


def _load_project(storage_dir: Path, name_or_id: str):
    from bmad_engine.engine import Engine

    async def _run():
        engine = Engine(storage_dir=storage_dir)
        try:
            project = await engine.get_project(name_or_id)
            if project is None:
                project = await engine.get_project_by_name(name_or_id)
            return project
        finally:
            await engine.close()

    return asyncio.run(_run())


@skill_app.command("list")
def skill_list(
    project: str = typer.Option(..., "--project", "-p", help="Project name or ID."),
    storage_dir: Path = typer.Option(..., "--storage-dir", help="Engine storage directory."),
    kind: Optional[str] = typer.Option(None, "--kind", help="Filter by kind: agent|step_workflow|stage_workflow|task"),
    phase: Optional[str] = typer.Option(None, "--phase", help="Filter by phase, e.g. '1-analysis'"),
) -> None:
    """List all skills available in a project."""
    p = _load_project(storage_dir.expanduser().resolve(), project)
    if p is None:
        console.print(f"[red]Project not found:[/red] {project}")
        raise typer.Exit(1)

    skills = p.list_skills(kind=kind, phase=phase)
    if not skills:
        console.print("[yellow]No skills found.[/yellow]")
        return

    table = Table(title=f"Skills — {p.name}", show_lines=False)
    table.add_column("Name", style="bold")
    table.add_column("Kind")
    table.add_column("Phase", style="dim")
    table.add_column("Description")

    for s in skills:
        phase_str = s.capability.phase if s.capability else ""
        table.add_row(
            s.name,
            _KIND_LABEL.get(s.kind, s.kind),
            phase_str or "",
            s.description[:72] + ("…" if len(s.description) > 72 else ""),
        )

    console.print(table)
    console.print(f"[dim]Total: {len(skills)}[/dim]")


@skill_app.command("show")
def skill_show(
    skill_name: str = typer.Argument(..., help="Skill name (e.g. bmad-create-prd)."),
    project: str = typer.Option(..., "--project", "-p", help="Project name or ID."),
    storage_dir: Path = typer.Option(..., "--storage-dir", help="Engine storage directory."),
    resolved: bool = typer.Option(False, "--resolved", help="Show resolved (merged) customization block."),
) -> None:
    """Show full details for a skill."""
    p = _load_project(storage_dir.expanduser().resolve(), project)
    if p is None:
        console.print(f"[red]Project not found:[/red] {project}")
        raise typer.Exit(1)

    info = p.get_skill(skill_name)
    if info is None:
        console.print(f"[red]Skill not found:[/red] {skill_name}")
        raise typer.Exit(1)

    console.print(f"[bold cyan]{info.name}[/bold cyan]  [{info.kind}]")
    console.print(f"  {info.description}")
    console.print()

    # Capability (from manifest)
    if info.capability:
        cap = info.capability
        console.print(f"[bold]Capability:[/bold] {cap.capability_name}  (module: {cap.module_code})")
        if cap.phase:
            console.print(f"  Phase:             {cap.phase}")
        if cap.menu_code:
            console.print(f"  Menu code:         {cap.menu_code}")
        console.print(f"  Required:          {cap.is_required}")
        console.print(f"  Supports headless: {cap.supports_headless}")
        if cap.output_location:
            console.print(f"  Output location:   {cap.output_location}")
        if cap.after:
            console.print(f"  After (deps):      {', '.join(cap.after)}")
        if cap.before:
            console.print(f"  Before:            {', '.join(cap.before)}")
        console.print()

    # Steps (step_workflow)
    if info.steps:
        console.print(f"[bold]Steps ({len(info.steps)}):[/bold]")
        for step in info.steps:
            console.print(f"  {step}")
        console.print()

    # Prompts / stages (stage_workflow)
    if info.prompts:
        console.print(f"[bold]Stage prompts ({len(info.prompts)}):[/bold]")
        for prompt in info.prompts:
            console.print(f"  {prompt}")
        console.print()

    # Sub-agents
    if info.sub_agents:
        console.print(f"[bold]Sub-agents ({len(info.sub_agents)}):[/bold]")
        for agent in info.sub_agents:
            console.print(f"  {agent}")
        console.print()

    # Agent menu items (from base customize.toml)
    if info.kind == "agent":
        import tomllib

        toml_path = info.root / "customize.toml"
        if toml_path.exists():
            with toml_path.open("rb") as fh:
                toml_data = tomllib.load(fh)
            menu = toml_data.get("agent", {}).get("menu", [])
            if menu:
                console.print(f"[bold]Menu ({len(menu)} items):[/bold]")
                for entry in menu:
                    target = entry.get("skill") or entry.get("prompt", "")
                    console.print(
                        f"  [{entry.get('code', '?')}] {entry.get('description', '')}  ->  {target}"
                    )
                console.print()

    # Resolved customization (three-tier merge)
    if resolved:
        from bmad_engine.bmad.customization import CustomizationResolver
        from bmad_engine.engine import Engine

        async def _get_roots():
            engine = Engine(storage_dir=storage_dir)
            try:
                proj = await engine.get_project(project)
                if proj is None:
                    proj = await engine.get_project_by_name(project)
                if proj is None:
                    return None, None
                return Path(proj.bmad_skills_root), Path(proj.bmad_meta_root)
            finally:
                await engine.close()

        import asyncio
        skills_root, meta_root = asyncio.run(_get_roots())
        if skills_root is None:
            console.print("[red]Could not load project paths for resolver.[/red]")
        else:
            block_key = "agent" if info.kind == "agent" else "workflow"
            resolver = CustomizationResolver(skills_root, meta_root)
            block = resolver.resolve(info.name, key=block_key)
            console.print(f"[bold]Resolved customization ([{block_key}] block):[/bold]")
            if not block:
                console.print("  [dim](empty)[/dim]")
            else:
                import json
                for k, v in block.items():
                    if k == "menu":
                        continue
                    console.print(f"  {k}: {json.dumps(v) if isinstance(v, (list, dict)) else v}")
                if "menu" in block and isinstance(block["menu"], list):
                    console.print(f"  menu ({len(block['menu'])} items):")
                    for entry in block["menu"]:
                        target = entry.get("skill") or entry.get("prompt", "")
                        console.print(
                            f"    [{entry.get('code', '?')}] {entry.get('description', '')}  ->  {target}"
                        )
            console.print()


# ---------------------------------------------------------------------------
# skill run
# ---------------------------------------------------------------------------


@skill_app.command("run")
def skill_run(
    skill_name: str = typer.Argument(..., help="Skill to run (e.g. bmad-agent-analyst)."),
    project: str = typer.Option(..., "--project", "-p", help="Project name or ID."),
    storage_dir: Path = typer.Option(..., "--storage-dir", help="Engine storage directory."),
    input_text: Optional[str] = typer.Option(
        None, "--input", "-i", help="Optional initial user input."
    ),
) -> None:
    """Run a BMAD skill interactively."""
    asyncio.run(
        _run_skill_interactive(
            storage_dir.expanduser().resolve(),
            project,
            skill_name,
            input_text,
        )
    )


async def _run_skill_interactive(
    storage_dir: Path,
    project_name: str,
    skill_name: str,
    initial_input: str | None,
) -> None:
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.db.models import SkillSession as SkillSessionRow
    from bmad_engine.db.repositories import ConversationTurnRepository, SkillSessionRepository
    from bmad_engine.engine import Engine
    from bmad_engine.events import (
        DocStreamToken,
        MenuPresented,
        SkillComplete,
        SkillError,
        SubSkillInvoked,
        UserInputRequired,
    )
    from bmad_engine.orchestrator.router import route_skill

    engine = Engine(storage_dir=storage_dir)
    try:
        p = await engine.get_project(project_name)
        if p is None:
            p = await engine.get_project_by_name(project_name)
        if p is None:
            console.print(f"[red]Project not found:[/red] {project_name}")
            raise typer.Exit(1)

        manifest = ManifestRegistry(Path(p.bmad_skills_root))
        manifest.load()
        skill_info = manifest.get_skill(skill_name)
        if skill_info is None:
            console.print(f"[red]Skill not found:[/red] {skill_name}")
            raise typer.Exit(1)

        input_queue: asyncio.Queue = asyncio.Queue()

        async with engine._session_factory() as db:
            session_repo = SkillSessionRepository(db)
            turn_repo = ConversationTurnRepository(db)
            session_row = await session_repo.create(
                project_id=p.id,
                skill_name=skill_name,
                skill_kind=skill_info.kind,
            )

            files = SkillLoader(Path(p.bmad_skills_root))

            # Helper to stream one invocation of the skill and handle events.
            # Returns True if the session completed, False if it suspended without
            # the handler consuming from input_queue (needs a CLI-level resume).
            async def _stream_one(current_input: str | None) -> bool:
                nonlocal input_queue
                completed = False
                async for event in route_skill(
                    session_row,
                    current_input,
                    input_queue,
                    db_session=db,
                    files=files,
                    manifest=manifest,
                    llm=engine.llm,
                    project_row=p._row,
                ):
                    if isinstance(event, DocStreamToken):
                        try:
                            print(event.token, end="", flush=True)
                        except UnicodeEncodeError:
                            safe = event.token.encode(
                                sys.stdout.encoding or "utf-8", errors="replace"
                            ).decode(sys.stdout.encoding or "utf-8", errors="replace")
                            print(safe, end="", flush=True)

                    elif isinstance(event, UserInputRequired):
                        try:
                            print(f"\n\n{event.question}")
                        except UnicodeEncodeError:
                            safe = event.question.encode(
                                sys.stdout.encoding or "utf-8", errors="replace"
                            ).decode(sys.stdout.encoding or "utf-8", errors="replace")
                            print(f"\n\n{safe}")
                        try:
                            reply = input("> ").strip()
                        except EOFError:
                            reply = ""
                        await input_queue.put(reply)

                    elif isinstance(event, MenuPresented):
                        print("\n")
                        for item in event.menu:
                            code = item.get('code', '?')
                            desc = item.get('description', '')
                            try:
                                print(f"  [{code}] {desc}")
                            except UnicodeEncodeError:
                                safe_desc = desc.encode(
                                    sys.stdout.encoding or "utf-8", errors="replace"
                                ).decode(sys.stdout.encoding or "utf-8", errors="replace")
                                print(f"  [{code}] {safe_desc}")
                        try:
                            choice = input("\nChoice: ").strip()
                        except EOFError:
                            choice = ""
                        await input_queue.put(choice)

                    elif isinstance(event, SubSkillInvoked):
                        console.print(
                            f"\n[dim][Invoking {event.sub_skill_name}...][/dim]"
                        )

                    elif isinstance(event, SkillComplete):
                        print()
                        console.print("[green]Done.[/green]")
                        completed = True

                    elif isinstance(event, SkillError):
                        print()
                        console.print(f"[red]Error:[/red] {event.message}")
                        raise typer.Exit(1)

                return completed

            # Run first invocation with any initial input.
            done = await _stream_one(initial_input)

            # Safety-net resume loop: some handlers (agent, step-workflow) suspend the
            # session and return without consuming from input_queue.  If the session is
            # still suspended after the event stream ends, prompt the user and re-invoke
            # route_skill until the session reaches a terminal state.
            await db.refresh(session_row)
            while not done and session_row.status == "suspended":
                # Determine what to ask based on suspension reason.
                if session_row.pending_question:
                    try:
                        print(f"\n\n{session_row.pending_question}")
                    except UnicodeEncodeError:
                        print("\n\nPlease provide input:")
                    try:
                        user_reply = input("> ").strip()
                    except EOFError:
                        user_reply = ""
                elif session_row.pending_menu:
                    print("\n")
                    menu = session_row.pending_menu if isinstance(session_row.pending_menu, list) else []
                    for item in menu:
                        code = item.get('code', '?')
                        desc = item.get('description', '')
                        try:
                            print(f"  [{code}] {desc}")
                        except UnicodeEncodeError:
                            print(f"  [{code}] ...")
                    try:
                        user_reply = input("\nChoice: ").strip()
                    except EOFError:
                        user_reply = ""
                else:
                    try:
                        user_reply = input("\n> ").strip()
                    except EOFError:
                        break

                # Persist the user reply as a conversation turn and re-activate.
                await turn_repo.add(
                    project_id=session_row.project_id,
                    session_id=session_row.id,
                    role="user",
                    content=user_reply,
                )
                session_row.status = "active"
                session_row.pending_question = None
                session_row.pending_menu = None
                await session_repo.save(session_row)
                await db.commit()

                # Fresh queue for this resumption — the new handler invocation will
                # receive events directly via the event loop above.
                input_queue = asyncio.Queue()
                done = await _stream_one(user_reply)
                await db.refresh(session_row)

            await db.commit()
    finally:
        await engine.close()
