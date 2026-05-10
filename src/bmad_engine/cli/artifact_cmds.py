"""CLI commands: bmad-engine artifact list / show / approve."""
from __future__ import annotations

import asyncio
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

artifact_app = typer.Typer(
    name="artifact", help="Inspect and manage project artifacts.", no_args_is_help=True
)
console = Console()


@artifact_app.command("list")
def artifact_list(
    project: str = typer.Option(..., "--project", "-p", help="Project name or ID."),
    storage_dir: Path = typer.Option(..., "--storage-dir", help="Engine storage directory."),
) -> None:
    """List planning documents for a project."""

    async def _run() -> None:
        from bmad_engine.db.repositories import PlanningDocumentRepository, ProjectRepository
        from bmad_engine.engine import Engine

        engine = Engine(storage_dir=storage_dir.expanduser().resolve())
        try:
            async with engine._session_factory() as db:
                proj_repo = ProjectRepository(db)
                p = await proj_repo.get(project) or await proj_repo.get_by_name(project)
                if p is None:
                    console.print(f"[red]Project not found:[/red] {project}")
                    raise typer.Exit(1)

                repo = PlanningDocumentRepository(db)
                docs = await repo.list_for_project(p.id)

            if not docs:
                console.print("[yellow]No planning documents found.[/yellow]")
                return

            table = Table(title=f"Artifacts — {p.name}", show_lines=False)
            table.add_column("ID", style="dim", max_width=12)
            table.add_column("Type")
            table.add_column("Version")
            table.add_column("Status")
            table.add_column("Updated")

            for d in docs:
                table.add_row(
                    d.id[:8],
                    d.doc_type,
                    str(d.version),
                    d.status,
                    str(d.updated_at)[:16] if d.updated_at else "",
                )
            console.print(table)
        finally:
            await engine.close()

    asyncio.run(_run())


@artifact_app.command("show")
def artifact_show(
    doc_type: str = typer.Argument(..., help="Document type (e.g. brief, prd, architecture)."),
    project: str = typer.Option(..., "--project", "-p", help="Project name or ID."),
    storage_dir: Path = typer.Option(..., "--storage-dir", help="Engine storage directory."),
) -> None:
    """Show a planning document's metadata and a content snippet."""

    async def _run() -> None:
        from bmad_engine.db.repositories import PlanningDocumentRepository, ProjectRepository
        from bmad_engine.engine import Engine

        engine = Engine(storage_dir=storage_dir.expanduser().resolve())
        try:
            async with engine._session_factory() as db:
                proj_repo = ProjectRepository(db)
                p = await proj_repo.get(project) or await proj_repo.get_by_name(project)
                if p is None:
                    console.print(f"[red]Project not found:[/red] {project}")
                    raise typer.Exit(1)

                repo = PlanningDocumentRepository(db)
                doc = await repo.get(p.id, doc_type)
                if doc is None:
                    console.print(f"[red]Document not found:[/red] {doc_type}")
                    raise typer.Exit(1)

            console.print(f"[bold cyan]{doc.doc_type}[/bold cyan]  (v{doc.version})")
            console.print(f"  ID:      {doc.id}")
            console.print(f"  Status:  {doc.status}")
            console.print(f"  Path:    {doc.output_path}")
            if doc.approved_at:
                console.print(f"  Approved: {doc.approved_at}")
            snippet = (doc.content or "")[:400].replace("\n", " ")
            if len(doc.content or "") > 400:
                snippet += "..."
            console.print(f"\n[dim]{snippet}[/dim]")
        finally:
            await engine.close()

    asyncio.run(_run())


@artifact_app.command("approve")
def artifact_approve(
    doc_type: str = typer.Argument(..., help="Document type to approve (e.g. prd, brief, architecture)."),
    project: str = typer.Option(..., "--project", "-p", help="Project name or ID."),
    storage_dir: Path = typer.Option(..., "--storage-dir", help="Engine storage directory."),
) -> None:
    """Approve a planning document.

    Finds the latest version of the given document type where status is
    'complete' or 'generating', sets status to 'approved', and records
    the approval timestamp. Approved artifacts are never auto-overwritten
    by the cascade engine.
    """

    async def _run() -> None:
        from bmad_engine.db.repositories import PlanningDocumentRepository, ProjectRepository
        from bmad_engine.engine import Engine

        engine = Engine(storage_dir=storage_dir.expanduser().resolve())
        try:
            async with engine._session_factory() as db:
                proj_repo = ProjectRepository(db)
                p = await proj_repo.get(project) or await proj_repo.get_by_name(project)
                if p is None:
                    console.print(f"[red]Project not found:[/red] {project}")
                    raise typer.Exit(1)

                repo = PlanningDocumentRepository(db)
                doc = await repo.get(p.id, doc_type)
                if doc is None:
                    console.print(f"[red]Document not found:[/red] {doc_type}")
                    raise typer.Exit(1)

                if doc.status not in ("complete", "generating"):
                    console.print(
                        f"[yellow]Cannot approve {doc_type!r}: "
                        f"current status is {doc.status!r}. "
                        "Only 'complete' or 'generating' documents can be approved.[/yellow]"
                    )
                    raise typer.Exit(1)

                await repo.approve(doc)
                await db.commit()

            console.print(
                f"[green]{doc_type} approved[/green] (id: {doc.id})"
            )
        finally:
            await engine.close()

    asyncio.run(_run())
