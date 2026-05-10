"""CLI commands: bmad-engine session list / show / abandon."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

session_app = typer.Typer(
    name="session", help="Manage skill sessions.", no_args_is_help=True
)
console = Console()


def _load_engine_and_project(storage_dir: Path, project_name: str):
    from bmad_engine.engine import Engine

    async def _run():
        engine = Engine(storage_dir=storage_dir)
        try:
            p = await engine.get_project(project_name)
            if p is None:
                p = await engine.get_project_by_name(project_name)
            return engine, p
        except Exception:
            await engine.close()
            raise

    return asyncio.run(_run())


@session_app.command("list")
def session_list(
    project: str = typer.Option(..., "--project", "-p", help="Project name or ID."),
    storage_dir: Path = typer.Option(..., "--storage-dir", help="Engine storage directory."),
    status: Optional[str] = typer.Option(None, "--status", help="Filter by status."),
) -> None:
    """List skill sessions for a project."""

    async def _run():
        from bmad_engine.db.repositories import SkillSessionRepository
        from bmad_engine.engine import Engine

        engine = Engine(storage_dir=storage_dir.expanduser().resolve())
        try:
            p = await engine.get_project(project) or await engine.get_project_by_name(project)
            if p is None:
                console.print(f"[red]Project not found:[/red] {project}")
                raise typer.Exit(1)

            async with engine._session_factory() as db:
                repo = SkillSessionRepository(db)
                sessions = await repo.list_for_project(p.id, status=status)

            if not sessions:
                console.print("[yellow]No sessions found.[/yellow]")
                return

            table = Table(title=f"Sessions — {p.name}", show_lines=False)
            table.add_column("ID", style="dim", max_width=12)
            table.add_column("Skill")
            table.add_column("Kind")
            table.add_column("Status")
            table.add_column("Created")

            for s in sessions:
                table.add_row(
                    s.id[:8],
                    s.skill_name,
                    s.skill_kind,
                    s.status,
                    str(s.created_at)[:16] if s.created_at else "",
                )
            console.print(table)
        finally:
            await engine.close()

    asyncio.run(_run())


@session_app.command("show")
def session_show(
    session_id: str = typer.Argument(..., help="Session ID (or prefix)."),
    storage_dir: Path = typer.Option(..., "--storage-dir", help="Engine storage directory."),
) -> None:
    """Show details for a session."""

    async def _run():
        from bmad_engine.db.repositories import ConversationTurnRepository, SkillSessionRepository
        from bmad_engine.engine import Engine

        engine = Engine(storage_dir=storage_dir.expanduser().resolve())
        try:
            async with engine._session_factory() as db:
                repo = SkillSessionRepository(db)
                s = await repo.get(session_id)
                if s is None:
                    console.print(f"[red]Session not found:[/red] {session_id}")
                    raise typer.Exit(1)

                console.print(f"[bold cyan]{s.id}[/bold cyan]")
                console.print(f"  Skill:   {s.skill_name}  [{s.skill_kind}]")
                console.print(f"  Status:  {s.status}")
                if s.suspended_reason:
                    console.print(f"  Suspended: {s.suspended_reason}")
                if s.pending_question:
                    console.print(f"  Question: {s.pending_question}")
                if s.current_step_id:
                    console.print(f"  Step:    {s.current_step_id}")
                if s.current_stage_id:
                    console.print(f"  Stage:   {s.current_stage_id}")
                console.print()

                turn_repo = ConversationTurnRepository(db)
                turns = await turn_repo.list_for_session(session_id)
                if turns:
                    console.print(f"[bold]Conversation ({len(turns)} turns):[/bold]")
                    for t in turns:
                        role_color = "cyan" if t.role == "assistant" else "yellow"
                        snippet = t.content[:120].replace("\n", " ")
                        if len(t.content) > 120:
                            snippet += "..."
                        console.print(f"  [{role_color}]{t.role}[/{role_color}]: {snippet}")
        finally:
            await engine.close()

    asyncio.run(_run())


@session_app.command("resume")
def session_resume(
    session_id: str = typer.Argument(..., help="Session ID to resume."),
    storage_dir: Path = typer.Option(..., "--storage-dir", help="Engine storage directory."),
) -> None:
    """Resume a suspended skill session."""
    asyncio.run(_resume_session_interactive(storage_dir.expanduser().resolve(), session_id))


async def _resume_session_interactive(storage_dir: Path, session_id: str) -> None:
    from bmad_engine.bmad.manifest import ManifestRegistry
    from bmad_engine.bmad.skills import SkillLoader
    from bmad_engine.db.repositories import SkillSessionRepository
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
        async with engine._session_factory() as db:
            session_repo = SkillSessionRepository(db)
            session_row = await session_repo.get(session_id)
            if session_row is None:
                console.print(f"[red]Session not found:[/red] {session_id}")
                raise typer.Exit(1)

            if session_row.status not in ("suspended", "active"):
                console.print(
                    f"[yellow]Session {session_id[:8]} is {session_row.status} — "
                    "only suspended/active sessions can be resumed.[/yellow]"
                )
                raise typer.Exit(1)

            from bmad_engine.db.repositories import ProjectRepository

            proj_repo = ProjectRepository(db)
            project_row = await proj_repo.get(session_row.project_id)
            if project_row is None:
                console.print("[red]Project for this session not found.[/red]")
                raise typer.Exit(1)

            # Mark active before re-entering handler
            session_row.status = "active"
            session_row.suspended_reason = None
            await session_repo.save(session_row)

            manifest = ManifestRegistry(project_row.bmad_skills_root)
            manifest.load()
            files = SkillLoader(project_row.bmad_skills_root)
            input_queue: asyncio.Queue = asyncio.Queue()

            async for event in route_skill(
                session_row,
                None,  # no new initial input — resume from stored state
                input_queue,
                db_session=db,
                files=files,
                manifest=manifest,
                llm=engine.llm,
                project_row=project_row,
            ):
                if isinstance(event, DocStreamToken):
                    print(event.token, end="", flush=True)

                elif isinstance(event, UserInputRequired):
                    print(f"\n\n{event.question}")
                    try:
                        reply = input("> ").strip()
                    except EOFError:
                        reply = ""
                    await input_queue.put(reply)

                elif isinstance(event, MenuPresented):
                    print("\n")
                    for item in event.menu:
                        print(f"  [{item.get('code', '?')}] {item.get('description', '')}")
                    try:
                        choice = input("\nChoice: ").strip()
                    except EOFError:
                        choice = ""
                    await input_queue.put(choice)

                elif isinstance(event, SubSkillInvoked):
                    console.print(f"\n[dim][Invoking {event.sub_skill_name}...][/dim]")

                elif isinstance(event, SkillComplete):
                    print()
                    console.print("[green]Done.[/green]")

                elif isinstance(event, SkillError):
                    print()
                    console.print(f"[red]Error:[/red] {event.message}")
                    raise typer.Exit(1)

            await db.commit()
    finally:
        await engine.close()


@session_app.command("abandon")
def session_abandon(
    session_id: str = typer.Argument(..., help="Session ID to abandon."),
    storage_dir: Path = typer.Option(..., "--storage-dir", help="Engine storage directory."),
) -> None:
    """Mark a session as abandoned."""

    async def _run():
        from bmad_engine.db.repositories import SkillSessionRepository
        from bmad_engine.engine import Engine

        engine = Engine(storage_dir=storage_dir.expanduser().resolve())
        try:
            async with engine._session_factory() as db:
                repo = SkillSessionRepository(db)
                s = await repo.get(session_id)
                if s is None:
                    console.print(f"[red]Session not found:[/red] {session_id}")
                    raise typer.Exit(1)
                s.status = "abandoned"
                await repo.save(s)
                await db.commit()
            console.print(f"[yellow]Session {session_id[:8]} abandoned.[/yellow]")
        finally:
            await engine.close()

    asyncio.run(_run())
