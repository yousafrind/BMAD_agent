"""Three-tier TOML customization merge for BMAD skills."""
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any


def _load_toml(path: Path) -> dict:
    with path.open("rb") as fh:
        return tomllib.load(fh)


def _merge_lists(base: list, overlay: list) -> list:
    if not base or not overlay:
        return base + overlay
    if not all(isinstance(x, dict) for x in base + overlay):
        return base + overlay
    key_field: str | None = None
    if all("code" in x for x in base + overlay):
        key_field = "code"
    elif all("id" in x for x in base + overlay):
        key_field = "id"
    if key_field is None:
        return base + overlay
    result = list(base)
    base_keys = {x[key_field]: i for i, x in enumerate(base)}
    for item in overlay:
        if item[key_field] in base_keys:
            result[base_keys[item[key_field]]] = item
        else:
            result.append(item)
    return result


def _merge(base: dict, overlay: dict) -> dict:
    result = dict(base)
    for key, overlay_value in overlay.items():
        if key not in result:
            result[key] = overlay_value
            continue
        base_value = result[key]
        if isinstance(base_value, dict) and isinstance(overlay_value, dict):
            result[key] = _merge(base_value, overlay_value)
            continue
        if isinstance(base_value, list) and isinstance(overlay_value, list):
            result[key] = _merge_lists(base_value, overlay_value)
            continue
        result[key] = overlay_value
    return result


class CustomizationResolver:
    """Resolves the three-tier TOML customization for a skill.

    Layers (low → high priority):
      1. {skills_root}/{skill_name}/customize.toml  (base defaults)
      2. {meta_root}/custom/{skill_name}.toml        (team overrides)
      3. {meta_root}/custom/{skill_name}.user.toml   (personal overrides)
    """

    def __init__(self, skills_root: Path, meta_root: Path) -> None:
        self.skills_root = skills_root
        self.meta_root = meta_root

    def resolve(self, skill_name: str, key: str = "agent") -> dict[str, Any]:
        """Return the merged block at *key* (default 'agent') for *skill_name*."""
        layers: list[dict] = []

        base_path = self.skills_root / skill_name / "customize.toml"
        if base_path.exists():
            layers.append(_load_toml(base_path))

        team_path = self.meta_root / "custom" / f"{skill_name}.toml"
        if team_path.exists():
            layers.append(_load_toml(team_path))

        user_path = self.meta_root / "custom" / f"{skill_name}.user.toml"
        if user_path.exists():
            layers.append(_load_toml(user_path))

        if not layers:
            return {}

        merged = layers[0]
        for layer in layers[1:]:
            merged = _merge(merged, layer)

        return merged.get(key, {})
