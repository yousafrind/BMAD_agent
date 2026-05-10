"""Zip builder — creates a canonical BMAD handoff archive from a snapshot."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path


def build_handoff_zip(
    snapshot: dict,
    artifact_count: dict,
    project_name: str,
    version: int,
) -> bytes:
    """Return the raw bytes of a zip archive in canonical BMAD handoff format.

    Layout inside the zip:
        handoff-{project_name}-v{version}/
        ├── handoff-manifest.json
        ├── planning-artifacts/
        │   └── {doc_type}.md   (for each present doc)
        ├── implementation-artifacts/
        │   ├── epics/
        │   ├── stories/
        │   └── tech-specs/
        └── test-artifacts/
            └── {doc_type}.md
    """
    root = f"handoff-{project_name}-v{version}"
    buf = io.BytesIO()

    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        # --- handoff-manifest.json ---
        manifest = {
            "project": project_name,
            "version": version,
            "artifact_count": artifact_count,
            "planning_documents": snapshot.get("planning_documents", []),
            "epics": [{"slug": e["slug"], "name": e["name"]} for e in snapshot.get("epics", [])],
            "stories": [{"slug": s["slug"], "title": s["title"]} for s in snapshot.get("stories", [])],
            "tech_specs": [{"slug": t["slug"], "title": t["title"]} for t in snapshot.get("tech_specs", [])],
            "test_arch_docs": [{"doc_type": d["doc_type"]} for d in snapshot.get("test_arch_docs", [])],
            "findings_open": sum(
                1 for f in snapshot.get("findings", []) if f.get("status") == "open"
            ),
        }
        zf.writestr(
            f"{root}/handoff-manifest.json",
            json.dumps(manifest, indent=2),
        )

        # --- Planning artifacts ---
        _PLAN_DOC_FILENAMES = {
            "brief": "product-brief.md",
            "prd": "prd.md",
            "architecture": "architecture.md",
            "ux-spec": "ux-spec.md",
            "research": "research.md",
            "brainstorm-report": "brainstorm-report.md",
            "implementation-readiness": "implementation-readiness.md",
        }
        for doc in snapshot.get("planning_documents", []):
            filename = _PLAN_DOC_FILENAMES.get(doc["doc_type"], f"{doc['doc_type']}.md")
            content = _read_file_or_placeholder(doc.get("output_path", ""), doc["doc_type"])
            zf.writestr(f"{root}/planning-artifacts/{filename}", content)

        # --- Epics ---
        for epic in snapshot.get("epics", []):
            content = _read_file_or_placeholder(epic.get("output_path", ""), f"Epic: {epic['name']}")
            zf.writestr(f"{root}/implementation-artifacts/epics/epic-{epic['slug']}.md", content)

        # --- Stories ---
        for story in snapshot.get("stories", []):
            content = _read_file_or_placeholder(story.get("output_path", ""), f"Story: {story['title']}")
            zf.writestr(f"{root}/implementation-artifacts/stories/{story['slug']}.md", content)

        # --- Tech specs ---
        for spec in snapshot.get("tech_specs", []):
            content = _read_file_or_placeholder(spec.get("output_path", ""), f"Tech Spec: {spec['title']}")
            zf.writestr(f"{root}/implementation-artifacts/tech-specs/{spec['slug']}.md", content)

        # --- Test arch docs ---
        for doc in snapshot.get("test_arch_docs", []):
            content = _read_file_or_placeholder(doc.get("output_path", ""), f"Test Arch: {doc['doc_type']}")
            zf.writestr(f"{root}/test-artifacts/{doc['doc_type']}.md", content)

        # --- Sprint status (combined yaml, one file for all sprints) ---
        sprints = snapshot.get("sprints", [])
        if sprints:
            # All sprints share the same output_path (combined file written by flush_artifacts_to_disk).
            # Use the first sprint's path; fall back to placeholder if not set.
            sprint_path = next(
                (sp.get("output_path", "") for sp in sprints if sp.get("output_path")),
                "",
            )
            sprint_content = _read_file_or_placeholder(
                sprint_path, "Sprint Status"
            )
            zf.writestr(
                f"{root}/implementation-artifacts/sprint-status.yaml",
                sprint_content,
            )

    return buf.getvalue()


def _read_file_or_placeholder(path: str, label: str) -> str:
    if path:
        try:
            return Path(path).read_text(encoding="utf-8")
        except OSError:
            pass
    return f"# {label}\n\n*Content not available.*\n"
