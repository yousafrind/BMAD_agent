"""Tests for the handoff packager and zip builder."""
from __future__ import annotations

import io
import json
import zipfile

import pytest

from bmad_engine.handoff.zip_builder import build_handoff_zip, _read_file_or_placeholder


# ---------------------------------------------------------------------------
# _read_file_or_placeholder
# ---------------------------------------------------------------------------


def test_placeholder_when_path_empty():
    result = _read_file_or_placeholder("", "My Label")
    assert "My Label" in result
    assert "*Content not available.*" in result


def test_placeholder_when_path_missing():
    result = _read_file_or_placeholder("/nonexistent/path/file.md", "Label")
    assert "Label" in result


def test_reads_real_file(tmp_path):
    f = tmp_path / "test.md"
    f.write_text("# Real content\n", encoding="utf-8")
    result = _read_file_or_placeholder(str(f), "Label")
    assert result == "# Real content\n"


# ---------------------------------------------------------------------------
# build_handoff_zip
# ---------------------------------------------------------------------------


_SAMPLE_SNAPSHOT = {
    "planning_documents": [
        {"id": "doc-1", "doc_type": "brief", "version": 1, "status": "complete", "output_path": ""},
        {"id": "doc-2", "doc_type": "prd", "version": 2, "status": "complete", "output_path": ""},
    ],
    "epics": [
        {"id": "epic-1", "slug": "user-auth", "name": "User Authentication", "output_path": ""},
    ],
    "stories": [
        {"id": "s-1", "slug": "user-auth-registration", "title": "User Registration", "output_path": ""},
        {"id": "s-2", "slug": "user-auth-login", "title": "User Login", "output_path": ""},
    ],
    "tech_specs": [
        {"id": "ts-1", "slug": "auth-service", "title": "Auth Service", "output_path": ""},
    ],
    "test_arch_docs": [
        {"id": "ta-1", "doc_type": "test-design", "output_path": ""},
    ],
    "sprints": [{"id": "sp-1", "name": "Sprint 1", "sequence": 1}],
    "findings": [
        {"id": "f-1", "severity": "high", "title": "Issue 1", "status": "open"},
        {"id": "f-2", "severity": "low", "title": "Issue 2", "status": "fixed"},
    ],
}

_SAMPLE_COUNTS = {
    "planning_documents": 2,
    "epics": 1,
    "stories": 2,
    "tech_specs": 1,
    "test_arch_docs": 1,
    "sprints": 1,
    "findings": 2,
}


def test_zip_is_valid():
    raw = build_handoff_zip(_SAMPLE_SNAPSHOT, _SAMPLE_COUNTS, "my-project", 1)
    assert zipfile.is_zipfile(io.BytesIO(raw))


def test_zip_root_folder():
    raw = build_handoff_zip(_SAMPLE_SNAPSHOT, _SAMPLE_COUNTS, "my-project", 1)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        names = zf.namelist()
    assert any(n.startswith("handoff-my-project-v1/") for n in names)


def test_zip_contains_manifest():
    raw = build_handoff_zip(_SAMPLE_SNAPSHOT, _SAMPLE_COUNTS, "my-project", 1)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        manifest_bytes = zf.read("handoff-my-project-v1/handoff-manifest.json")
    manifest = json.loads(manifest_bytes)
    assert manifest["project"] == "my-project"
    assert manifest["version"] == 1
    assert manifest["artifact_count"]["epics"] == 1
    assert manifest["artifact_count"]["stories"] == 2


def test_zip_manifest_open_findings_count():
    raw = build_handoff_zip(_SAMPLE_SNAPSHOT, _SAMPLE_COUNTS, "my-project", 1)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        manifest = json.loads(zf.read("handoff-my-project-v1/handoff-manifest.json"))
    assert manifest["findings_open"] == 1  # only "open" status counts


def test_zip_planning_artifacts_present():
    raw = build_handoff_zip(_SAMPLE_SNAPSHOT, _SAMPLE_COUNTS, "my-project", 1)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        names = zf.namelist()
    assert "handoff-my-project-v1/planning-artifacts/product-brief.md" in names
    assert "handoff-my-project-v1/planning-artifacts/prd.md" in names


def test_zip_implementation_artifacts_present():
    raw = build_handoff_zip(_SAMPLE_SNAPSHOT, _SAMPLE_COUNTS, "my-project", 1)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        names = zf.namelist()
    assert "handoff-my-project-v1/implementation-artifacts/epics/epic-user-auth.md" in names
    assert "handoff-my-project-v1/implementation-artifacts/stories/user-auth-registration.md" in names
    assert "handoff-my-project-v1/implementation-artifacts/stories/user-auth-login.md" in names
    assert "handoff-my-project-v1/implementation-artifacts/tech-specs/auth-service.md" in names


def test_zip_test_artifacts_present():
    raw = build_handoff_zip(_SAMPLE_SNAPSHOT, _SAMPLE_COUNTS, "my-project", 1)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        names = zf.namelist()
    assert "handoff-my-project-v1/test-artifacts/test-design.md" in names


def test_zip_file_content_uses_placeholder_when_no_path(tmp_path):
    raw = build_handoff_zip(_SAMPLE_SNAPSHOT, _SAMPLE_COUNTS, "my-project", 1)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        content = zf.read("handoff-my-project-v1/planning-artifacts/prd.md").decode()
    assert "*Content not available.*" in content


def test_zip_file_content_reads_real_file(tmp_path):
    snapshot = dict(_SAMPLE_SNAPSHOT)
    prd_file = tmp_path / "prd.md"
    prd_file.write_text("# PRD\n\nReal content.", encoding="utf-8")
    snapshot["planning_documents"] = [
        {"id": "doc-2", "doc_type": "prd", "version": 1, "status": "complete", "output_path": str(prd_file)},
    ]
    raw = build_handoff_zip(snapshot, _SAMPLE_COUNTS, "my-project", 1)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        content = zf.read("handoff-my-project-v1/planning-artifacts/prd.md").decode()
    assert "Real content." in content


def test_zip_version_in_root():
    raw = build_handoff_zip(_SAMPLE_SNAPSHOT, _SAMPLE_COUNTS, "test-proj", 3)
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        names = zf.namelist()
    assert any(n.startswith("handoff-test-proj-v3/") for n in names)
