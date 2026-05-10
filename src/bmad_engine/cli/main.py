"""CLI entrypoint for bmad-engine."""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path

# Reconfigure stdout/stderr to UTF-8 on Windows to handle emoji and non-ASCII
# characters in LLM responses without crashing with UnicodeEncodeError.
if sys.platform == "win32":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

import typer
from dotenv import load_dotenv
from rich.console import Console

# Load .env from the current working directory (or any parent) so users can
# store keys like DEEPSEEK_API_KEY there instead of exporting them manually.
# override=True means the .env file always wins — this prevents stale values
# injected by IDEs (e.g. VS Code python.terminal.useEnvFile) from persisting.
load_dotenv(override=True)

# Warn early if the key is missing or looks like a placeholder so the user
# gets a clear message instead of a cryptic 401 from the API.
_PLACEHOLDER_KEYS = {"dummy", "your-key-here", "sk-your-real-key-here", "changeme", ""}
_api_key = os.environ.get("DEEPSEEK_API_KEY", "")
if not _api_key or _api_key.lower().strip() in _PLACEHOLDER_KEYS or "dummy" in _api_key.lower():
    _warn_console = Console(stderr=True)
    _warn_console.print(
        "[yellow]Warning:[/yellow] DEEPSEEK_API_KEY is not set or looks like a placeholder. "
        "Set it in your shell or in a .env file in the current directory. "
        "See .env.example for the expected format."
    )

from bmad_engine import __version__
from bmad_engine.cli.artifact_cmds import artifact_app
from bmad_engine.cli.handoff_cmds import handoff_app
from bmad_engine.cli.project_cmds import project_app
from bmad_engine.cli.session_cmds import session_app
from bmad_engine.cli.skill_cmds import skill_app

app = typer.Typer(
    name="bmad-engine",
    help="BMAD methodology engine — Python library CLI.",
    no_args_is_help=True,
    add_completion=False,
)
app.add_typer(project_app)
app.add_typer(skill_app)
app.add_typer(session_app)
app.add_typer(artifact_app)
app.add_typer(handoff_app)
console = Console()


def _find_repo_root() -> Path:
    """Walk up from this file looking for the repo root (alembic.ini marker).

    Works for editable installs (`pip install -e .` / `uv sync`). A future
    phase may bundle migrations inside the package for non-editable installs.
    """
    here = Path(__file__).resolve()
    for parent in [here, *here.parents]:
        if (parent / "alembic.ini").exists():
            return parent
    raise RuntimeError(
        "Could not locate alembic.ini. The engine currently expects an editable "
        "install from the project repository."
    )


@app.command()
def init(
    storage_dir: Path = typer.Option(
        ...,
        "--storage-dir",
        help="Root directory for engine state (SQLite DB + per-project folders).",
    ),
) -> None:
    """Initialize a fresh storage directory.

    Creates `<storage_dir>/`, `<storage_dir>/projects/`, then runs Alembic
    against `<storage_dir>/engine.db` to create all tables.
    """
    # Lazy imports — Alembic and SQLAlchemy are heavy and only needed here.
    from alembic import command
    from alembic.config import Config

    storage_dir = storage_dir.expanduser().resolve()
    storage_dir.mkdir(parents=True, exist_ok=True)
    (storage_dir / "projects").mkdir(parents=True, exist_ok=True)

    db_path = storage_dir / "engine.db"
    # Use the synchronous sqlite driver for migrations; the async driver is
    # used by the runtime engine. Both speak the same on-disk format.
    sync_db_url = f"sqlite:///{db_path.as_posix()}"

    repo_root = _find_repo_root()
    alembic_cfg = Config(str(repo_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(repo_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", sync_db_url)

    console.print(f"[cyan]Initializing engine storage at[/cyan] {storage_dir}")
    console.print(f"[cyan]Database:[/cyan] {db_path}")
    command.upgrade(alembic_cfg, "head")
    console.print(f"[green]bmad-engine {__version__} initialized.[/green]")


@app.command()
def version() -> None:
    """Print the installed bmad-engine version."""
    console.print(__version__)


if __name__ == "__main__":
    app()
