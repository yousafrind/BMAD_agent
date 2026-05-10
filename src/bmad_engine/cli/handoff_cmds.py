"""Handoff CLI commands — generate, list, download."""
from __future__ import annotations

import asyncio
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

handoff_app = typer.Typer(name="handoff", help="Handoff package commands.", no_args_is_help=True)
console = Console()


def _get_engine(storage_dir: str):
    from bmad_engine import Engine
    return Engine(storage_dir=storage_dir, llm_api_key="unused")


@handoff_app.command("generate")
def handoff_generate(
    project: str = typer.Option(..., "--project", "-p", help="Project name."),
    storage_dir: str = typer.Option(
        str(Path.home() / ".bmad-engine"), "--storage-dir", envvar="BMAD_STORAGE_DIR"
    ),
    output_dir: Path = typer.Option(
        Path("."), "--output-dir", "-o", help="Directory to write the zip file."
    ),
) -> None:
    """Generate a handoff package zip for the project."""

    async def _run():
        from bmad_engine.db.session import get_async_session
        from bmad_engine.db.repositories import ProjectRepository
        from bmad_engine.handoff.packager import (
            HandoffPackageRepository,
            build_snapshot,
            flush_artifacts_to_disk,
        )
        from bmad_engine.handoff.zip_builder import build_handoff_zip

        engine = _get_engine(storage_dir)
        db_url = f"sqlite+aiosqlite:///{Path(storage_dir) / 'engine.db'}"

        async with get_async_session(db_url) as db_session:
            proj_repo = ProjectRepository(db_session)
            proj = await proj_repo.get_by_name(project)
            if not proj:
                console.print(f"[red]Project {project!r} not found.[/red]")
                raise typer.Exit(1)

            # Write all implementation artifacts to disk first so the zip
            # builder can read them from their canonical paths.
            console.print(f"[cyan]Flushing artifacts to disk for {project!r}...[/cyan]")
            written = await flush_artifacts_to_disk(proj.id, proj.output_root, db_session)
            console.print(
                f"  Wrote: {written['epics']} epics, "
                f"{written['stories']} stories, "
                f"{written['sprints']} sprint(s)"
            )

            console.print(f"[cyan]Building snapshot for {project!r}...[/cyan]")
            snapshot, artifact_count = await build_snapshot(proj.id, db_session)

            pkg_repo = HandoffPackageRepository(db_session)
            version = await pkg_repo.next_version(proj.id)

            zip_bytes = build_handoff_zip(snapshot, artifact_count, project, version)

            output_dir.mkdir(parents=True, exist_ok=True)
            zip_path = output_dir / f"handoff-{project}-v{version}.zip"
            zip_path.write_bytes(zip_bytes)

            pkg = await pkg_repo.create(
                project_id=proj.id,
                version=version,
                snapshot=snapshot,
                artifact_count=artifact_count,
                download_path=str(zip_path),
            )
            await db_session.commit()

        console.print(f"[green]Handoff package v{version} created:[/green] {zip_path}")
        console.print(f"Package ID: {pkg.id}")
        _print_counts(artifact_count)

    asyncio.run(_run())


@handoff_app.command("list")
def handoff_list(
    project: str = typer.Option(..., "--project", "-p", help="Project name."),
    storage_dir: str = typer.Option(
        str(Path.home() / ".bmad-engine"), "--storage-dir", envvar="BMAD_STORAGE_DIR"
    ),
) -> None:
    """List handoff packages for a project."""

    async def _run():
        from bmad_engine.db.session import get_async_session
        from bmad_engine.db.repositories import ProjectRepository
        from bmad_engine.handoff.packager import HandoffPackageRepository

        db_url = f"sqlite+aiosqlite:///{Path(storage_dir) / 'engine.db'}"
        async with get_async_session(db_url) as db_session:
            proj_repo = ProjectRepository(db_session)
            proj = await proj_repo.get_by_name(project)
            if not proj:
                console.print(f"[red]Project {project!r} not found.[/red]")
                raise typer.Exit(1)

            pkg_repo = HandoffPackageRepository(db_session)
            packages = await pkg_repo.list_for_project(proj.id)

        if not packages:
            console.print(f"No handoff packages for project {project!r}.")
            return

        table = Table(title=f"Handoff packages — {project}")
        table.add_column("ID", style="dim", max_width=12)
        table.add_column("Version")
        table.add_column("Status")
        table.add_column("Readiness")
        table.add_column("Created")
        for pkg in packages:
            table.add_row(
                pkg.id[:8],
                str(pkg.version),
                pkg.status,
                pkg.readiness_decision or "-",
                str(pkg.created_at)[:19],
            )
        console.print(table)

    asyncio.run(_run())


@handoff_app.command("download")
def handoff_download(
    package_id: str = typer.Argument(..., help="Handoff package ID."),
    storage_dir: str = typer.Option(
        str(Path.home() / ".bmad-engine"), "--storage-dir", envvar="BMAD_STORAGE_DIR"
    ),
    output: Path = typer.Option(Path("."), "--output", "-o", help="Output directory."),
) -> None:
    """Download (copy) a handoff package zip to the specified directory."""

    async def _run():
        from bmad_engine.db.session import get_async_session
        from bmad_engine.handoff.packager import HandoffPackageRepository

        db_url = f"sqlite+aiosqlite:///{Path(storage_dir) / 'engine.db'}"
        async with get_async_session(db_url) as db_session:
            pkg_repo = HandoffPackageRepository(db_session)
            pkg = await pkg_repo.get(package_id)

        if not pkg:
            console.print(f"[red]Package {package_id!r} not found.[/red]")
            raise typer.Exit(1)

        if not pkg.download_path or not Path(pkg.download_path).exists():
            console.print("[red]Package zip file not found on disk.[/red]")
            raise typer.Exit(1)

        src = Path(pkg.download_path)
        output.mkdir(parents=True, exist_ok=True)
        dest = output / src.name
        dest.write_bytes(src.read_bytes())
        console.print(f"[green]Downloaded:[/green] {dest}")

    asyncio.run(_run())


def _print_counts(artifact_count: dict) -> None:
    table = Table(title="Artifact counts")
    table.add_column("Type")
    table.add_column("Count", justify="right")
    for k, v in artifact_count.items():
        table.add_row(k, str(v))
    console.print(table)
