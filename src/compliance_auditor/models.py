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

    @property
    def tender_citation(self) -> str:
        return f"{self.requirement.source} p.{self.requirement.page}"

    @property
    def evidence_citation(self) -> str:
        if self.evidence is None:
            return "—"
        return f"{self.evidence.source} p.{self.evidence.page}"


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
