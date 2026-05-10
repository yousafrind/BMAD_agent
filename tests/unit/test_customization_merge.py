"""Tests for CustomizationResolver (three-tier TOML merge)."""
from __future__ import annotations

from pathlib import Path

import pytest

from bmad_engine.bmad.customization import CustomizationResolver, _merge, _merge_lists


# ---------------------------------------------------------------------------
# _merge and _merge_lists unit tests
# ---------------------------------------------------------------------------

def test_merge_scalar_overlay_wins():
    result = _merge({"icon": "A"}, {"icon": "B"})
    assert result["icon"] == "B"


def test_merge_new_key_added():
    result = _merge({"a": 1}, {"b": 2})
    assert result == {"a": 1, "b": 2}


def test_merge_nested_dict_deep_merge():
    base = {"outer": {"a": 1, "b": 2}}
    overlay = {"outer": {"b": 99, "c": 3}}
    result = _merge(base, overlay)
    assert result["outer"] == {"a": 1, "b": 99, "c": 3}


def test_merge_lists_plain_append():
    result = _merge_lists(["x", "y"], ["z"])
    assert result == ["x", "y", "z"]


def test_merge_lists_dicts_with_code_replace():
    base = [{"code": "A", "description": "old"}]
    overlay = [{"code": "A", "description": "new"}]
    result = _merge_lists(base, overlay)
    assert len(result) == 1
    assert result[0]["description"] == "new"


def test_merge_lists_dicts_with_code_append_new():
    base = [{"code": "A", "description": "first"}]
    overlay = [{"code": "B", "description": "second"}]
    result = _merge_lists(base, overlay)
    assert len(result) == 2


def test_merge_lists_no_code_field_plain_append():
    base = [{"name": "foo"}]
    overlay = [{"name": "bar"}]
    result = _merge_lists(base, overlay)
    assert len(result) == 2


# ---------------------------------------------------------------------------
# CustomizationResolver — filesystem fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def fake_skill_tree(tmp_path: Path):
    skills = tmp_path / "skills"
    meta = tmp_path / "meta"
    custom = meta / "custom"
    custom.mkdir(parents=True)

    skill_dir = skills / "bmad-agent-analyst"
    skill_dir.mkdir(parents=True)

    # Base customize.toml
    (skill_dir / "customize.toml").write_text(
        '[agent]\nicon = "A"\nrole = "base role"\n\n'
        '[[agent.menu]]\ncode = "BP"\ndescription = "Brainstorm"\nskill = "bmad-brainstorming"\n'
    )
    return skills, meta, custom


def test_resolver_base_only(fake_skill_tree):
    skills, meta, _ = fake_skill_tree
    resolver = CustomizationResolver(skills, meta)
    block = resolver.resolve("bmad-agent-analyst")
    assert block["icon"] == "A"
    assert block["role"] == "base role"


def test_resolver_team_override_scalar(fake_skill_tree):
    skills, meta, custom = fake_skill_tree
    (custom / "bmad-agent-analyst.toml").write_text('[agent]\nicon = "T"\n')
    resolver = CustomizationResolver(skills, meta)
    block = resolver.resolve("bmad-agent-analyst")
    assert block["icon"] == "T"
    assert block["role"] == "base role"  # still from base


def test_resolver_user_override_wins(fake_skill_tree):
    skills, meta, custom = fake_skill_tree
    (custom / "bmad-agent-analyst.toml").write_text('[agent]\nicon = "T"\n')
    (custom / "bmad-agent-analyst.user.toml").write_text('[agent]\nicon = "U"\n')
    resolver = CustomizationResolver(skills, meta)
    block = resolver.resolve("bmad-agent-analyst")
    assert block["icon"] == "U"


def test_resolver_menu_replace_by_code(fake_skill_tree):
    skills, meta, custom = fake_skill_tree
    (custom / "bmad-agent-analyst.toml").write_text(
        '[agent]\n\n[[agent.menu]]\ncode = "BP"\ndescription = "Replaced"\nskill = "bmad-new"\n'
    )
    resolver = CustomizationResolver(skills, meta)
    block = resolver.resolve("bmad-agent-analyst")
    menu = block["menu"]
    assert len(menu) == 1
    assert menu[0]["description"] == "Replaced"


def test_resolver_menu_append_new_code(fake_skill_tree):
    skills, meta, custom = fake_skill_tree
    (custom / "bmad-agent-analyst.toml").write_text(
        '[agent]\n\n[[agent.menu]]\ncode = "MR"\ndescription = "Market Research"\nskill = "bmad-market-research"\n'
    )
    resolver = CustomizationResolver(skills, meta)
    block = resolver.resolve("bmad-agent-analyst")
    codes = [e["code"] for e in block["menu"]]
    assert "BP" in codes
    assert "MR" in codes


def test_resolver_missing_skill_returns_empty(fake_skill_tree):
    skills, meta, _ = fake_skill_tree
    resolver = CustomizationResolver(skills, meta)
    block = resolver.resolve("bmad-nonexistent")
    assert block == {}


def test_resolver_workflow_key(fake_skill_tree):
    skills, meta, _ = fake_skill_tree
    skill_dir = skills / "bmad-create-prd"
    skill_dir.mkdir()
    (skill_dir / "customize.toml").write_text('[workflow]\nmode = "headless"\n')
    resolver = CustomizationResolver(skills, meta)
    block = resolver.resolve("bmad-create-prd", key="workflow")
    assert block["mode"] == "headless"
