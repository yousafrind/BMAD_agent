"""CLI commands: bmad-engine project create / list / show."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

project_app = typer.Typer(name="project", help="Manage BMAD projects.", no_args_is_help=True)
console = Console()


def _get_engine(storage_dir: Path):
    from bmad_engine.engine import Engine
    return Engine(storage_dir=storage_dir)


@project_app.command("create")
def project_create(
    name: str = typer.Argument(..., help="Unique project name."),
    storage_dir: Path = typer.Option(
        ..., "--storage-dir", help="Engine storage directory (must be initialized)."
    ),
    description: Optional[str] = typer.Option(None, "--description", "-d"),
    user_name: str = typer.Option("user", "--user-name"),
    modules: str = typer.Option("bmm,tea", "--modules", help="Comma-separated module IDs."),
    track: str = typer.Option("full", "--track", help="Methodology track: full|quick_flow|hybrid."),
    communication_language: str = typer.Option("English", "--communication-language"),
    document_output_language: str = typer.Option("English", "--document-output-language"),
    user_skill_level: str = typer.Option("intermediate", "--user-skill-level"),
) -> None:
    """Create a new BMAD project and provision its skill installation."""
    module_list = [m.strip() for m in modules.split(",") if m.strip()]

    async def _run() -> None:
        engine = _get_engine(storage_dir.expanduser().resolve())
        try:
            console.print(f"[cyan]Creating project[/cyan] [bold]{name}[/bold]...")
            console.print(f"  Modules: {', '.join(module_list)}")
            console.print(f"  Installing BMAD skills (this takes ~30-60 seconds)...")
            project = await engine.create_project(
                name=name,
                description=description,
                user_name=user_name,
                communication_language=communication_language,
                document_output_language=document_output_language,
                user_skill_level=user_skill_level,
                installed_modules=module_list,
                methodology_track=track,
            )
            console.print(f"[green]Project created.[/green]")
            console.print(f"  ID:   {project.id}")
            console.print(f"  Name: {project.name}")
            console.print(f"  Skills root: {project.bmad_skills_root}")
            console.print(f"  Meta root:   {project.bmad_meta_root}")
            console.print(f"  Output root: {project.output_root}")
        finally:
            await engine.close()

    asyncio.run(_run())


@project_app.command("list")
def project_list(
    storage_dir: Path = typer.Option(
        ..., "--storage-dir", help="Engine storage directory."
    ),
) -> None:
    """List all projects."""

    async def _run() -> None:
        engine = _get_engine(storage_dir.expanduser().resolve())
        try:
            projects = await engine.list_projects()
            if not projects:
                console.print("[yellow]No projects found.[/yellow]")
                return
            table = Table(title="Projects", show_lines=False)
            table.add_column("Name", style="bold cyan")
            table.add_column("ID", style="dim")
            table.add_column("Phase")
            table.add_column("Track")
            table.add_column("Modules")
            table.add_column("Created")
            for p in projects:
                table.add_row(
                    p.name,
                    p.id,
                    p.phase,
                    p.methodology_track,
                    ", ".join(p.installed_modules),
                    str(p.created_at)[:16],
                )
            console.print(table)
        finally:
            await engine.close()

    asyncio.run(_run())


@project_app.command("show")
def project_show(
    name_or_id: str = typer.Argument(..., help="Project name or UUID."),
    storage_dir: Path = typer.Option(
        ..., "--storage-dir", help="Engine storage directory."
    ),
) -> None:
    """Show full details for a project."""

    async def _run() -> None:
        engine = _get_engine(storage_dir.expanduser().resolve())
        try:
            # Try by ID first (UUID format), then by name
            project = await engine.get_project(name_or_id)
            if project is None:
                project = await engine.get_project_by_name(name_or_id)
            if project is None:
                console.print(f"[red]Project not found:[/red] {name_or_id}")
                raise typer.Exit(1)

            console.print(f"[bold cyan]{project.name}[/bold cyan]")
            console.print(f"  ID:                       {project.id}")
            if project.description:
                console.print(f"  Description:              {project.description}")
            console.print(f"  Phase:                    {project.phase}")
            console.print(f"  Track:                    {project.methodology_track}")
            console.print(f"  Modules:                  {', '.join(project.installed_modules)}")
            console.print(f"  User:                     {project.user_name}")
            console.print(f"  Skill level:              {project.user_skill_level}")
            console.print(f"  Communication language:   {project.communication_language}")
            console.print(f"  Document output language: {project.document_output_language}")
            console.print(f"  Skills root:              {project.bmad_skills_root}")
            console.print(f"  Meta root:                {project.bmad_meta_root}")
            console.print(f"  Output root:              {project.output_root}")
            console.print(f"  Created:                  {project.created_at}")
            console.print(f"  Updated:                  {project.updated_at}")
        finally:
            await engine.close()

    asyncio.run(_run())
