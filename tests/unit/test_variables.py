"""Tests for VariableContext and substitute_vars."""
from __future__ import annotations

from pathlib import Path

import pytest

from bmad_engine.bmad.variables import VariableContext, substitute_vars
from bmad_engine.bmad.config import BmadConfig


def _ctx(**overrides) -> VariableContext:
    base = VariableContext(
        skill_root="/skills/bmad-create-prd",
        skill_name="bmad-create-prd",
        project_root="/projects/myproj",
        project_name="myproj",
        user_name="Alice",
        user_skill_level="intermediate",
        communication_language="English",
        document_output_language="English",
        output_folder="/out",
        planning_artifacts="/out/planning",
        implementation_artifacts="/out/impl",
        project_knowledge="/docs",
        customization={},
        date="2026-05-05",
    )
    for k, v in overrides.items():
        setattr(base, k, v)
    return base


def test_substitute_simple():
    ctx = _ctx()
    result = substitute_vars("Hello {user_name}!", ctx)
    assert result == "Hello Alice!"


def test_substitute_project_root():
    ctx = _ctx()
    result = substitute_vars("Root: {project-root}", ctx)
    assert result == "Root: /projects/myproj"


def test_substitute_skill_name():
    ctx = _ctx()
    result = substitute_vars("Skill: {skill-name}", ctx)
    assert result == "Skill: bmad-create-prd"


def test_substitute_planning_artifacts():
    ctx = _ctx()
    result = substitute_vars("Save to {planning_artifacts}/prd.md", ctx)
    assert result == "Save to /out/planning/prd.md"


def test_substitute_date():
    ctx = _ctx()
    result = substitute_vars("Date: {date}", ctx)
    assert result == "Date: 2026-05-05"


def test_unresolved_stays():
    ctx = _ctx()
    result = substitute_vars("Unknown: {totally_unknown_var}", ctx)
    assert result == "Unknown: {totally_unknown_var}"


def test_substitute_agent_dotted():
    ctx = _ctx(customization={"icon": "🦊", "role": "analyst"})
    result = substitute_vars("Icon: {agent.icon}", ctx)
    assert result == "Icon: 🦊"


def test_substitute_workflow_dotted():
    ctx = _ctx(customization={"mode": "headless"})
    result = substitute_vars("Mode: {workflow.mode}", ctx)
    assert result == "Mode: headless"


def test_substitute_menu_formatted():
    menu = [
        {"code": "BP", "description": "Brainstorm", "skill": "bmad-brainstorming"},
        {"code": "MR", "description": "Market Research", "skill": "bmad-market-research"},
    ]
    ctx = _ctx(customization={"menu": menu})
    result = substitute_vars("{agent.menu}", ctx)
    assert "[BP] Brainstorm" in result
    assert "[MR] Market Research" in result


def test_substitute_multiple_vars():
    ctx = _ctx()
    result = substitute_vars("{user_name} works on {project_name}", ctx)
    assert result == "Alice works on myproj"


def test_no_vars_unchanged():
    ctx = _ctx()
    text = "# No variables here. Just plain text."
    assert substitute_vars(text, ctx) == text


# ---------------------------------------------------------------------------
# BmadConfig loader
# ---------------------------------------------------------------------------

def test_config_load(tmp_path: Path):
    config_dir = tmp_path / "bmm"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text(
        "user_name: Bob\nuser_skill_level: expert\ncommunication_language: French\n"
        "document_output_language: French\noutput_folder: /out\n"
        "planning_artifacts: /out/planning\nimplementation_artifacts: /out/impl\n"
        "project_knowledge: /docs\nproject_name: my-project\n"
    )
    cfg = BmadConfig.load(tmp_path)
    assert cfg.user_name == "Bob"
    assert cfg.user_skill_level == "expert"
    assert cfg.communication_language == "French"
    assert cfg.project_name == "my-project"


def test_config_load_missing_file(tmp_path: Path):
    cfg = BmadConfig.load(tmp_path)
    assert cfg.user_name == "user"
    assert cfg.project_name == ""


def test_config_load_partial(tmp_path: Path):
    config_dir = tmp_path / "bmm"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text("user_name: Carol\n")
    cfg = BmadConfig.load(tmp_path)
    assert cfg.user_name == "Carol"
    assert cfg.user_skill_level == "intermediate"  # default
