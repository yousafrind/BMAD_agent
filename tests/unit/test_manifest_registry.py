"""Tests for ManifestRegistry."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bmad_engine.bmad.manifest import ManifestRegistry


@pytest.fixture
def fake_skills_root(tmp_path: Path) -> Path:
    root = tmp_path / "skills"

    def make_skill(name: str, extra_dirs: list[str] | None = None, manifest: dict | None = None) -> Path:
        d = root / name
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: {name} description\n---\n\n# Body"
        )
        (d / "customize.toml").write_text(f'[agent]\nname="{name}"\n')
        for sub in (extra_dirs or []):
            (d / sub).mkdir()
            if sub == "steps-c":
                (d / sub / "step-01-init.md").write_text("# step 1")
                (d / sub / "step-02-done.md").write_text("# step 2")
            if sub == "prompts":
                (d / sub / "discovery.md").write_text("# discovery")
        if manifest:
            (d / "bmad-manifest.json").write_text(json.dumps(manifest))
        return d

    make_skill("bmad-agent-pm")
    make_skill("bmad-agent-analyst")
    make_skill("bmad-create-prd", extra_dirs=["steps-c"])
    make_skill(
        "bmad-product-brief",
        extra_dirs=["prompts", "agents"],
        manifest={
            "module-code": "bmm",
            "capabilities": [{
                "name": "create-brief",
                "menu-code": "CB",
                "phase-name": "1-analysis",
                "after": ["brainstorming"],
                "before": ["create-prd"],
                "is-required": True,
                "supports-headless": True,
                "output-location": "{planning_artifacts}",
            }],
        },
    )
    make_skill("bmad-brainstorming")  # task

    return root


def test_registry_loads_all_skills(fake_skills_root: Path):
    reg = ManifestRegistry(fake_skills_root)
    reg.load()
    assert len(reg) == 5


def test_registry_detects_agent_kind(fake_skills_root: Path):
    reg = ManifestRegistry(fake_skills_root)
    reg.load()
    assert reg.get_skill("bmad-agent-pm").kind == "agent"
    assert reg.get_skill("bmad-agent-analyst").kind == "agent"


def test_registry_detects_step_workflow(fake_skills_root: Path):
    reg = ManifestRegistry(fake_skills_root)
    reg.load()
    assert reg.get_skill("bmad-create-prd").kind == "step_workflow"


def test_registry_detects_stage_workflow(fake_skills_root: Path):
    reg = ManifestRegistry(fake_skills_root)
    reg.load()
    assert reg.get_skill("bmad-product-brief").kind == "stage_workflow"


def test_registry_detects_task(fake_skills_root: Path):
    reg = ManifestRegistry(fake_skills_root)
    reg.load()
    assert reg.get_skill("bmad-brainstorming").kind == "task"


def test_registry_parses_capability(fake_skills_root: Path):
    reg = ManifestRegistry(fake_skills_root)
    reg.load()
    cap = reg.get_skill("bmad-product-brief").capability
    assert cap is not None
    assert cap.capability_name == "create-brief"
    assert cap.menu_code == "CB"
    assert cap.phase == "1-analysis"
    assert cap.is_required is True
    assert cap.supports_headless is True
    assert cap.after == ["brainstorming"]
    assert cap.before == ["create-prd"]


def test_registry_lists_by_kind(fake_skills_root: Path):
    reg = ManifestRegistry(fake_skills_root)
    reg.load()
    agents = reg.list_skills_by_kind("agent")
    assert len(agents) == 2
    assert all(s.kind == "agent" for s in agents)


def test_registry_lists_by_phase(fake_skills_root: Path):
    reg = ManifestRegistry(fake_skills_root)
    reg.load()
    phase_skills = reg.list_skills_by_phase("1-analysis")
    assert len(phase_skills) == 1
    assert phase_skills[0].name == "bmad-product-brief"


def test_registry_steps_populated(fake_skills_root: Path):
    reg = ManifestRegistry(fake_skills_root)
    reg.load()
    info = reg.get_skill("bmad-create-prd")
    assert info.steps == ["step-01-init.md", "step-02-done.md"]


def test_registry_prompts_populated(fake_skills_root: Path):
    reg = ManifestRegistry(fake_skills_root)
    reg.load()
    info = reg.get_skill("bmad-product-brief")
    assert "discovery.md" in info.prompts


def test_registry_dependency_graph(fake_skills_root: Path):
    reg = ManifestRegistry(fake_skills_root)
    reg.load()
    # bmad-product-brief declares after=["brainstorming"]
    # resolved to bmad-brainstorming via heuristic
    deps = reg.get_dependencies("bmad-product-brief")
    assert "bmad-brainstorming" in deps


def test_registry_dependents(fake_skills_root: Path):
    reg = ManifestRegistry(fake_skills_root)
    reg.load()
    dependents = reg.get_dependents("bmad-brainstorming")
    assert "bmad-product-brief" in dependents


def test_registry_unknown_skill_returns_none(fake_skills_root: Path):
    reg = ManifestRegistry(fake_skills_root)
    reg.load()
    assert reg.get_skill("bmad-nonexistent") is None


def test_registry_empty_skills_root(tmp_path: Path):
    empty = tmp_path / "no-skills"
    reg = ManifestRegistry(empty)
    reg.load()
    assert len(reg) == 0
