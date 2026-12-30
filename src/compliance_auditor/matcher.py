"""Match evidence against tender requirements."""
from __future__ import annotations

from .models import AuditResult, Evidence, Finding, Requirement, Status
from .semantic import annotate_findings


def _fmt(value: float | None, unit: str) -> str:
    if value is None:
        return "—"
    num = f"{value:g}"
    return f"{num} {unit}".strip()


def _best_numeric(candidates: list[Evidence], comparator: str) -> Evidence:
    """Evidence most favourable to compliance (best measured value)."""
    vals = [e for e in candidates if e.value is not None]
    if comparator == "<=":
        return min(vals, key=lambda e: e.value)
    return max(vals, key=lambda e: e.value)


def match(requirements: list[Requirement],
          evidence: list[Evidence],
          evidence_texts: list[tuple[str, str]] | None = None) -> AuditResult:
    """Verdict per requirement, plus a TF-IDF semantic match per finding.

    *evidence_texts* is ``[(source_name, full_text), ...]``; when given,
    semantic matching searches every evidence line, so even a MISSING row
    shows its closest chunk.  Without it, semantic matching falls back to
    the extracted evidence lines, preserving the original two-argument
    behaviour.  Semantic scores never change a PASS/FAIL/MISSING verdict.
    """
    by_key: dict[str, list[Evidence]] = {}
    for e in evidence:
        by_key.setdefault(e.key, []).append(e)

    findings: list[Finding] = []
    for req in requirements:
        cands = by_key.get(req.key, [])

        if req.kind == "deadline":
            dated = [e for e in cands if e.date]
            if not dated:
                findings.append(Finding(req, Status.MISSING,
                                        reason=f"No dated delivery/submission evidence; deadline {req.date}"))
            else:
                ev = min(dated, key=lambda e: e.date)  # earliest dated event
                ok = ev.date <= req.date
                findings.append(Finding(
                    req, Status.PASS if ok else Status.FAIL, ev,
                    f"Evidence date {ev.date} {'on/before' if ok else 'after'} deadline {req.date}"))

        elif req.kind == "numeric":
            if not any(e.value is not None for e in cands):
                findings.append(Finding(
                    req, Status.MISSING,
                    reason=f"No evidence for {req.label}; required {req.comparator} {_fmt(req.value, req.unit)}"))
            else:
                ev = _best_numeric(cands, req.comparator)
                if ev.negated:
                    findings.append(Finding(req, Status.FAIL, ev,
                                            "Evidence marked failed/invalid"))
                    continue
                ok = (ev.value >= req.value if req.comparator == ">="
                      else ev.value <= req.value if req.comparator == "<="
                      else ev.value == req.value)
                findings.append(Finding(
                    req, Status.PASS if ok else Status.FAIL, ev,
                    f"Evidence {_fmt(ev.value, ev.unit or req.unit)} vs required "
                    f"{req.comparator} {_fmt(req.value, req.unit)}"))

        else:  # certificate / clause
            if not cands:
                findings.append(Finding(req, Status.MISSING,
                                        reason=f"{req.label} not found in evidence"))
            else:
                ev = next((e for e in cands if not e.negated), cands[0])
                if ev.negated:
                    findings.append(Finding(req, Status.FAIL, ev,
                                            f"{req.label} present but expired/invalid/not enclosed"))
                else:
                    findings.append(Finding(req, Status.PASS, ev,
                                            f"{req.label} found in evidence"))
    if evidence_texts is None:
        # Rebuild cited pseudo-documents from extracted evidence lines.
        by_source: dict[str, list[str]] = {}
        for e in evidence:
            by_source.setdefault(e.source, []).append(
                f"[Page {e.page}]\n{e.raw}")
        evidence_texts = [(name, "\n".join(lines))
                          for name, lines in by_source.items()]
    annotate_findings(findings, evidence_texts)
    return AuditResult(findings)
