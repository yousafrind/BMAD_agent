"""BMAD installation wrapper.

Shells out to `npx bmad-method install` with the flags confirmed against
bmad-cli help output (2026-05-05). After installation, injects `project_name`
into _bmad/bmm/config.yaml since the CLI has no --project-name flag.

On Windows, npx is a .cmd shim so we must use shell=True. On POSIX, npx is
a regular executable and shell=False is fine (and safer).
"""
from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path

import yaml

_WINDOWS = sys.platform == "win32"


class InstallError(RuntimeError):
    """Raised when `npx bmad-method install` exits non-zero."""


async def provision_project(
    project_root: Path,
    *,
    project_name: str,
    user_name: str,
    modules: list[str],
    communication_language: str = "English",
    document_output_language: str = "English",
    user_skill_level: str = "intermediate",
) -> None:
    """Run `npx bmad-method install` inside *project_root* and post-patch config.

    Creates:
      {project_root}/.claude/skills/   — skill bundles (~52 dirs)
      {project_root}/_bmad/            — runtime config + manifests
      {project_root}/_bmad-output/     — artifact output dirs
    """
    project_root.mkdir(parents=True, exist_ok=True)

    args = [
        "npx",
        "bmad-method",
        "install",
        "--tools", "claude-code",
        "--modules", ",".join(modules),
        "--yes",
        "--directory", str(project_root),
        "--user-name", user_name,
        "--communication-language", communication_language,
        "--document-output-language", document_output_language,
        "--set", f"bmm.user_skill_level={user_skill_level}",
    ]

    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(
        None,
        lambda: subprocess.run(
            args,
            capture_output=False,
            text=True,
            shell=_WINDOWS,
        ),
    )

    if result.returncode != 0:
        raise InstallError(
            f"npx bmad-method install exited {result.returncode}.\n"
            f"Command: {' '.join(args)}"
        )

    _patch_project_name(project_root, project_name)


def _patch_project_name(project_root: Path, project_name: str) -> None:
    """Inject project_name into _bmad/bmm/config.yaml post-install."""
    config_path = project_root / "_bmad" / "bmm" / "config.yaml"
    if not config_path.exists():
        return

    with config_path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}

    data["project_name"] = project_name

    with config_path.open("w", encoding="utf-8") as fh:
        yaml.dump(data, fh, default_flow_style=False, allow_unicode=True)
