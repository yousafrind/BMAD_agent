"""Parity comparison utilities for native-BMAD vs engine outputs."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


# ---------------------------------------------------------------------------
# Section extraction
# ---------------------------------------------------------------------------

_HEADER_RE = re.compile(r"^(#{1,4})\s+(.+)$", re.MULTILINE)


def extract_sections(text: str) -> list[str]:
    """Return all markdown section titles (H1–H4) in document order."""
    return [m.group(2).strip() for m in _HEADER_RE.finditer(text)]


def extract_h2_sections(text: str) -> list[str]:
    """Return only H2 section titles."""
    return [m.group(2).strip() for m in _HEADER_RE.finditer(text) if len(m.group(1)) == 2]


def extract_critical_keywords(text: str) -> set[str]:
    """Return lowercase words found in section headers — used for fuzzy matching."""
    words: set[str] = set()
    for title in extract_sections(text):
        words.update(w.lower() for w in re.split(r"\W+", title) if len(w) > 3)
    return words


# ---------------------------------------------------------------------------
# Matching helpers
# ---------------------------------------------------------------------------


def _normalise(title: str) -> str:
    return re.sub(r"\W+", " ", title).strip().lower()


def _sections_match(native: str, engine: str) -> bool:
    """True when two section titles are equivalent.

    Accepts:
    - exact match after normalisation
    - ≥60% word overlap (handles synonym/rewordings)
    """
    n, e = _normalise(native), _normalise(engine)
    if n == e:
        return True
    n_words = set(n.split())
    e_words = set(e.split())
    if not n_words:
        return True
    overlap = len(n_words & e_words) / len(n_words)
    return overlap >= 0.6


def section_match_rate(native_sections: list[str], engine_sections: list[str]) -> float:
    """Fraction of *native* sections that have a match in *engine* output."""
    if not native_sections:
        return 1.0
    matched = sum(
        1
        for ns in native_sections
        if any(_sections_match(ns, es) for es in engine_sections)
    )
    return matched / len(native_sections)


def length_variance(native_len: int, engine_len: int) -> float:
    """Absolute fractional length difference relative to native length."""
    if native_len == 0:
        return 0.0
    return abs(engine_len - native_len) / native_len


# ---------------------------------------------------------------------------
# Critical section checks
# ---------------------------------------------------------------------------

# Sections that MUST be present in any conformant document, by doc_type.
CRITICAL_SECTIONS: dict[str, list[str]] = {
    "brief": [
        "Executive Summary",
        "Problem",
        "Target",
        "Solution",
        "Success",
    ],
    "prd": [
        "Overview",
        "Problem",
        "Goals",
        "Requirements",
        "Success",
    ],
    "epics-and-stories": [
        "Epic",
        "Story",
        "Acceptance Criteria",
    ],
}


def missing_critical_sections(
    text: str, doc_type: str
) -> list[str]:
    """Return critical section keywords absent from *text*.

    Checks both markdown headers (H1-H4) and raw document body text so that
    bold headings like ``**Acceptance Criteria:**`` are also recognised.
    """
    engine_sections = extract_sections(text)
    text_lower = text.lower()
    critical = CRITICAL_SECTIONS.get(doc_type, [])
    missing = []
    for kw in critical:
        kw_norm = _normalise(kw)
        in_headers = any(
            kw_norm in _normalise(s) or _sections_match(kw, s)
            for s in engine_sections
        )
        in_body = kw_norm in text_lower
        if not in_headers and not in_body:
            missing.append(kw)
    return missing


# ---------------------------------------------------------------------------
# Parity report
# ---------------------------------------------------------------------------


@dataclass
class ParityReport:
    doc_type: str
    native_section_count: int
    engine_section_count: int
    match_rate: float
    length_variance: float
    missing_critical: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return (
            self.match_rate >= 0.90
            and self.length_variance <= 2.0   # engine output within 3× native length
            and not self.missing_critical
        )

    def summary(self) -> str:
        status = "PASS" if self.passed else "FAIL"
        return (
            f"[{status}] {self.doc_type}: "
            f"section_match={self.match_rate:.0%} "
            f"length_variance={self.length_variance:.0%} "
            f"missing_critical={self.missing_critical or 'none'}"
        )


def compare_documents(
    native_text: str,
    engine_text: str,
    doc_type: str,
) -> ParityReport:
    """Produce a full parity report comparing two documents."""
    native_sections = extract_sections(native_text)
    engine_sections = extract_sections(engine_text)

    rate = section_match_rate(native_sections, engine_sections)
    lv = length_variance(len(native_text), len(engine_text))
    missing = missing_critical_sections(engine_text, doc_type)

    return ParityReport(
        doc_type=doc_type,
        native_section_count=len(native_sections),
        engine_section_count=len(engine_sections),
        match_rate=rate,
        length_variance=lv,
        missing_critical=missing,
    )


def load_pair(
    doc_name: str,
    *,
    native_dir: Path,
    engine_dir: Path,
) -> tuple[str, str]:
    """Load (native_text, engine_text) for a named document."""
    native_text = (native_dir / f"{doc_name}.md").read_text(encoding="utf-8")
    engine_text = (engine_dir / f"{doc_name}.md").read_text(encoding="utf-8")
    return native_text, engine_text
