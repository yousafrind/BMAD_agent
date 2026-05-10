"""Tests for SkillLoader and frontmatter parser."""
from __future__ import annotations

from pathlib import Path

import pytest

from bmad_engine.bmad.frontmatter import parse_frontmatter
from bmad_engine.bmad.skills import SkillLoader


# ---------------------------------------------------------------------------
# Frontmatter parser
# ---------------------------------------------------------------------------

def test_parse_frontmatter_basic():
    text = "---\nname: foo\ndescription: bar\n---\n\n# Body"
    fm, body = parse_frontmatter(text)
    assert fm == {"name": "foo", "description": "bar"}
    assert body.startswith("# Body")


def test_parse_frontmatter_no_frontmatter():
    text = "# Just a body\nNo YAML here."
    fm, body = parse_frontmatter(text)
    assert fm == {}
    assert body == text


def test_parse_frontmatter_empty_block():
    text = "---\n---\n\nBody only."
    fm, body = parse_frontmatter(text)
    assert fm == {}
    assert "Body only" in body


def test_parse_frontmatter_multiline_description():
    text = "---\nname: test\ndescription: 'A multi-word description here'\n---\nBody"
    fm, body = parse_frontmatter(text)
    assert fm["description"] == "A multi-word description here"


# ---------------------------------------------------------------------------
# SkillLoader (uses tmp_path fixture to create a fake skill tree)
# ---------------------------------------------------------------------------

@pytest.fixture
def fake_skills_root(tmp_path: Path) -> Path:
    root = tmp_path / "skills"

    # Agent skill
    agent = root / "bmad-agent-test"
    agent.mkdir(parents=True)
    (agent / "SKILL.md").write_text(
        "---\nname: bmad-agent-test\ndescription: Test agent\n---\n\n# Body"
    )
    (agent / "customize.toml").write_text(
        '[agent]\nname="Tester"\n\n[[agent.menu]]\ncode="BP"\ndescription="Brainstorm"\nskill="bmad-brainstorming"\n'
    )

    # Step workflow skill
    step_wf = root / "bmad-create-thing"
    step_wf.mkdir(parents=True)
    (step_wf / "SKILL.md").write_text(
        "---\nname: bmad-create-thing\ndescription: Creates a thing\n---\n\n# Body"
    )
    steps = step_wf / "steps-c"
    steps.mkdir()
    for name in ("step-01-init.md", "step-02-build.md", "step-03-done.md"):
        (steps / name).write_text(f"# {name}")

    # Stage workflow skill
    stage_wf = root / "bmad-brief-thing"
    stage_wf.mkdir(parents=True)
    (stage_wf / "SKILL.md").write_text(
        "---\nname: bmad-brief-thing\ndescription: Stage skill\n---\n\n# Body"
    )
    (stage_wf / "prompts").mkdir()
    (stage_wf / "prompts" / "stage-one.md").write_text("# Stage one")
    (stage_wf / "prompts" / "stage-two.md").write_text("# Stage two")
    agents_dir = stage_wf / "agents"
    agents_dir.mkdir()
    (agents_dir / "reviewer.md").write_text("# Reviewer persona")

    return root


def test_skill_loader_skill_md(fake_skills_root: Path):
    loader = SkillLoader(fake_skills_root)
    content = loader.skill_md("bmad-agent-test")
    assert "Test agent" in content


def test_skill_loader_list_steps(fake_skills_root: Path):
    loader = SkillLoader(fake_skills_root)
    steps = loader.list_steps("bmad-create-thing")
    assert steps == ["step-01-init.md", "step-02-build.md", "step-03-done.md"]


def test_skill_loader_list_steps_empty_for_agent(fake_skills_root: Path):
    loader = SkillLoader(fake_skills_root)
    assert loader.list_steps("bmad-agent-test") == []


def test_skill_loader_list_prompts(fake_skills_root: Path):
    loader = SkillLoader(fake_skills_root)
    prompts = loader.list_prompts("bmad-brief-thing")
    assert "stage-one.md" in prompts
    assert "stage-two.md" in prompts


def test_skill_loader_list_sub_agents(fake_skills_root: Path):
    loader = SkillLoader(fake_skills_root)
    agents = loader.list_sub_agents("bmad-brief-thing")
    assert agents == ["reviewer.md"]


def test_skill_loader_customize_toml(fake_skills_root: Path):
    loader = SkillLoader(fake_skills_root)
    data = loader.customize_toml("bmad-agent-test")
    assert data["agent"]["name"] == "Tester"
    assert data["agent"]["menu"][0]["code"] == "BP"
