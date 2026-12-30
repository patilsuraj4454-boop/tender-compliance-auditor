"""Core data models."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Status(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    MISSING = "MISSING"


@dataclass
class Requirement:
    key: str                 # canonical key, e.g. "compressive_strength"
    label: str               # human label
    kind: str                # "numeric" | "grade" | "deadline" | "certificate" | "clause"
    raw: str                 # exact source line (trimmed)
    page: int
    source: str = "tender"
    value: float | None = None
    unit: str = ""
    comparator: str = ">="   # >=, <=, ==, present, before
    date: str = ""           # ISO date for deadlines
    extra: str = ""          # e.g. certificate code "ISO 9001"


@dataclass
class Evidence:
    key: str
    label: str
    kind: str
    raw: str
    page: int
    source: str = "evidence"
    value: float | None = None
    unit: str = ""
    date: str = ""
    extra: str = ""
    negated: bool = False    # "expired", "not enclosed", "invalid"


@dataclass
class Finding:
    requirement: Requirement
    status: Status
    evidence: Evidence | None = None
    reason: str = ""
    # TF-IDF semantic match (see semantic.py): cosine similarity in
    # [0, 1] between the requirement line and the best-matching evidence
    # chunk, with that chunk's citation, text and top matched terms.
    # Score 0.0 with empty source/text means no chunk shared any terms.
    semantic_score: float = 0.0
    semantic_evidence_source: str = ""
    semantic_evidence_page: int | None = None
    semantic_evidence_text: str = ""
    semantic_matched_terms: list[str] = field(default_factory=list)

    @property
    def tender_citation(self) -> str:
        return f"{self.requirement.source} p.{self.requirement.page}"

    @property
    def evidence_citation(self) -> str:
        if self.evidence is None:
            return "—"
        return f"{self.evidence.source} p.{self.evidence.page}"

    @property
    def semantic_citation(self) -> str:
        if not self.semantic_evidence_source or self.semantic_evidence_page is None:
            return "—"
        return f"{self.semantic_evidence_source} p.{self.semantic_evidence_page}"


@dataclass
class AuditResult:
    findings: list[Finding] = field(default_factory=list)

    @property
    def counts(self) -> dict[str, int]:
        c = {s.value: 0 for s in Status}
        for f in self.findings:
            c[f.status.value] += 1
        return c

    @property
    def score_percent(self) -> float:
        if not self.findings:
            return 0.0
        return round(100.0 * self.counts["PASS"] / len(self.findings), 1)

    @property
    def average_semantic_score(self) -> float:
        """Mean best-match TF-IDF cosine similarity across findings (0-1)."""
        if not self.findings:
            return 0.0
        return round(
            sum(f.semantic_score for f in self.findings) / len(self.findings), 4)

    # "Semantic coverage" is the same average, named for report/API use:
    # how strongly, on average, the evidence wording covers each
    # requirement.  It is not a pass rate; see score_percent for that.
    @property
    def semantic_coverage(self) -> float:
        return self.average_semantic_score

    @property
    def semantic_coverage_percent(self) -> float:
        return round(100.0 * self.average_semantic_score, 1)
