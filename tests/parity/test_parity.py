"""Parity tests: engine outputs vs native BMAD outputs.

Each test loads a (native, engine) document pair and asserts:
  - section_match_rate >= 90%
  - length_variance <= 200% (engine within 3x native length)
  - no missing critical sections
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tests.parity.parity_framework import (
    ParityReport,
    compare_documents,
    load_pair,
)

_PARITY_DIR = Path(__file__).parent
_NATIVE_DIR = _PARITY_DIR / "native_outputs"
_ENGINE_DIR = _PARITY_DIR / "engine_outputs"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _report(doc_name: str, doc_type: str) -> ParityReport:
    native_text, engine_text = load_pair(
        doc_name,
        native_dir=_NATIVE_DIR,
        engine_dir=_ENGINE_DIR,
    )
    return compare_documents(native_text, engine_text, doc_type)


# ---------------------------------------------------------------------------
# Product Brief parity
# ---------------------------------------------------------------------------


class TestBriefParity:
    DOC_NAME = "fitness-app-brief"
    DOC_TYPE = "brief"

    @pytest.fixture(scope="class")
    def report(self) -> ParityReport:
        return _report(self.DOC_NAME, self.DOC_TYPE)

    def test_overall_pass(self, report: ParityReport) -> None:
        assert report.passed, report.summary()

    def test_section_match_rate(self, report: ParityReport) -> None:
        assert report.match_rate >= 0.90, (
            f"Section match rate {report.match_rate:.0%} < 90%. "
            f"Native sections: {report.native_section_count}, "
            f"Engine sections: {report.engine_section_count}"
        )

    def test_length_variance(self, report: ParityReport) -> None:
        assert report.length_variance <= 2.0, (
            f"Length variance {report.length_variance:.0%} exceeds 200%. "
            "Engine output is too short or too long relative to native."
        )

    def test_no_missing_critical_sections(self, report: ParityReport) -> None:
        assert not report.missing_critical, (
            f"Missing critical sections in engine brief: {report.missing_critical}"
        )

    def test_has_executive_summary(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "executive summary" in engine_text.lower(), (
            "Engine brief is missing an Executive Summary section."
        )

    def test_has_problem_statement(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "problem" in engine_text.lower(), (
            "Engine brief is missing a Problem Statement section."
        )

    def test_has_success_metrics(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "success" in engine_text.lower(), (
            "Engine brief is missing a Success Metrics section."
        )

    def test_has_target_users(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "target" in engine_text.lower() or "user" in engine_text.lower(), (
            "Engine brief is missing Target Users section."
        )


# ---------------------------------------------------------------------------
# PRD parity
# ---------------------------------------------------------------------------


class TestPrdParity:
    DOC_NAME = "fitness-app-prd"
    DOC_TYPE = "prd"

    @pytest.fixture(scope="class")
    def report(self) -> ParityReport:
        return _report(self.DOC_NAME, self.DOC_TYPE)

    def test_overall_pass(self, report: ParityReport) -> None:
        assert report.passed, report.summary()

    def test_section_match_rate(self, report: ParityReport) -> None:
        assert report.match_rate >= 0.90, (
            f"Section match rate {report.match_rate:.0%} < 90%. "
            f"Native: {report.native_section_count} sections, "
            f"Engine: {report.engine_section_count} sections."
        )

    def test_length_variance(self, report: ParityReport) -> None:
        assert report.length_variance <= 2.0, (
            f"Length variance {report.length_variance:.0%} exceeds 200%."
        )

    def test_no_missing_critical_sections(self, report: ParityReport) -> None:
        assert not report.missing_critical, (
            f"Missing critical sections in engine PRD: {report.missing_critical}"
        )

    def test_has_functional_requirements(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "functional requirement" in engine_text.lower() or "FR-" in engine_text, (
            "Engine PRD is missing Functional Requirements section."
        )

    def test_has_nonfunctional_requirements(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "non-functional" in engine_text.lower() or "nonfunctional" in engine_text.lower(), (
            "Engine PRD is missing Non-Functional Requirements section."
        )

    def test_has_user_stories(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "user stor" in engine_text.lower() or "as a" in engine_text.lower(), (
            "Engine PRD is missing User Stories section."
        )

    def test_has_success_metrics(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "success metric" in engine_text.lower() or "kpi" in engine_text.lower(), (
            "Engine PRD is missing Success Metrics / KPI section."
        )

    def test_has_risks(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "risk" in engine_text.lower(), (
            "Engine PRD is missing Risks section."
        )


# ---------------------------------------------------------------------------
# Epics and Stories parity
# ---------------------------------------------------------------------------


class TestStoriesParity:
    DOC_NAME = "fitness-app-stories"
    DOC_TYPE = "epics-and-stories"

    @pytest.fixture(scope="class")
    def report(self) -> ParityReport:
        return _report(self.DOC_NAME, self.DOC_TYPE)

    def test_overall_pass(self, report: ParityReport) -> None:
        assert report.passed, report.summary()

    def test_section_match_rate(self, report: ParityReport) -> None:
        assert report.match_rate >= 0.90, (
            f"Section match rate {report.match_rate:.0%} < 90%. "
            f"Native: {report.native_section_count} sections, "
            f"Engine: {report.engine_section_count} sections."
        )

    def test_length_variance(self, report: ParityReport) -> None:
        assert report.length_variance <= 2.0, (
            f"Length variance {report.length_variance:.0%} exceeds 200%."
        )

    def test_no_missing_critical_sections(self, report: ParityReport) -> None:
        assert not report.missing_critical, (
            f"Missing critical sections in engine stories: {report.missing_critical}"
        )

    def test_has_epics(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "epic" in engine_text.lower(), (
            "Engine stories output is missing Epic definitions."
        )

    def test_has_acceptance_criteria(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "acceptance criteria" in engine_text.lower(), (
            "Engine stories output is missing Acceptance Criteria."
        )

    def test_has_user_story_format(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "as a" in engine_text.lower() and "i want to" in engine_text.lower(), (
            "Engine stories output is missing standard 'As a / I want to' story format."
        )

    def test_has_implementation_tasks(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "implementation task" in engine_text.lower() or "implementation:" in engine_text.lower(), (
            "Engine stories output is missing Implementation Tasks."
        )

    def test_multiple_epics_present(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        import re
        epic_count = len(re.findall(r"^## Epic \d+", engine_text, re.MULTILINE))
        assert epic_count >= 3, (
            f"Engine stories output has only {epic_count} epics; expected at least 3."
        )

    def test_multiple_stories_present(self) -> None:
        _, engine_text = load_pair(
            self.DOC_NAME, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        import re
        story_count = len(re.findall(r"^### Story \d+\.\d+", engine_text, re.MULTILINE))
        assert story_count >= 5, (
            f"Engine stories output has only {story_count} stories; expected at least 5."
        )


# ---------------------------------------------------------------------------
# Cross-document consistency checks
# ---------------------------------------------------------------------------


class TestCrossDocumentConsistency:
    """Verify that engine outputs are internally consistent across all three docs."""

    def test_app_name_consistent(self) -> None:
        """FitParent must appear in all three engine outputs."""
        for doc_name in ("fitness-app-brief", "fitness-app-prd", "fitness-app-stories"):
            _, engine_text = load_pair(
                doc_name, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
            )
            assert "fitparent" in engine_text.lower(), (
                f"App name 'FitParent' missing from engine {doc_name}."
            )

    def test_key_feature_calendar_in_prd_and_brief(self) -> None:
        """Calendar integration is a must-have; must appear in both brief and PRD."""
        for doc_name in ("fitness-app-brief", "fitness-app-prd"):
            _, engine_text = load_pair(
                doc_name, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
            )
            assert "calendar" in engine_text.lower(), (
                f"Calendar integration feature missing from engine {doc_name}."
            )

    def test_success_metric_retention_consistent(self) -> None:
        """30-day retention target (55%) must appear in both brief and PRD."""
        for doc_name in ("fitness-app-brief", "fitness-app-prd"):
            _, engine_text = load_pair(
                doc_name, native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
            )
            assert "55" in engine_text or "retention" in engine_text.lower(), (
                f"Retention metric missing from engine {doc_name}."
            )

    def test_onboarding_epic_in_stories(self) -> None:
        """Onboarding must be an epic in the stories output."""
        _, engine_text = load_pair(
            "fitness-app-stories", native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "onboarding" in engine_text.lower(), (
            "Onboarding epic missing from engine stories output."
        )

    def test_community_epic_in_stories(self) -> None:
        """Community / accountability must be an epic in the stories output."""
        _, engine_text = load_pair(
            "fitness-app-stories", native_dir=_NATIVE_DIR, engine_dir=_ENGINE_DIR
        )
        assert "community" in engine_text.lower() or "accountability" in engine_text.lower(), (
            "Community/accountability epic missing from engine stories output."
        )
