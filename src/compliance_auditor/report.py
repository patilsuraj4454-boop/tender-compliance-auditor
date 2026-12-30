"""Render the compliance matrix as text, Markdown or HTML (red/green)."""
from __future__ import annotations

import html

from .models import AuditResult, Status

_ICON = {Status.PASS: "🟢 PASS", Status.FAIL: "🔴 FAIL", Status.MISSING: "🟡 MISSING"}
_COLOR = {Status.PASS: "#1a7f37", Status.FAIL: "#cf222e", Status.MISSING: "#bf8700"}


def _required(f) -> str:
    r = f.requirement
    if r.kind == "deadline":
        return f"by {r.date}"
    if r.kind == "numeric":
        return f"{r.comparator} {r.value:g} {r.unit}".strip()
    return "present"


def _evidence(f) -> str:
    e = f.evidence
    if e is None:
        return "—"
    if e.date:
        return e.date
    if e.value is not None:
        return f"{e.value:g} {e.unit}".strip()
    return "present"


def render_text(result: AuditResult) -> str:
    c = result.counts
    lines = [
        "TENDER COMPLIANCE MATRIX",
        f"Score: {result.score_percent}%  "
        f"(PASS {c['PASS']} / FAIL {c['FAIL']} / MISSING {c['MISSING']} "
        f"of {len(result.findings)})",
        f"Semantic coverage (TF-IDF): {result.semantic_coverage:.4f} "
        f"average best-match similarity ({result.semantic_coverage_percent}%)",
        "-" * 100,
    ]
    for f in result.findings:
        lines.append(
            f"{_ICON[f.status]:<12} {f.requirement.label:<38} "
            f"required {_required(f):<16} evidence {_evidence(f):<16} "
            f"[{f.tender_citation} -> {f.evidence_citation}] {f.reason} "
            f"| semantic {f.semantic_score:.4f} [{f.semantic_citation}]")
    return "\n".join(lines) + "\n"


def render_markdown(result: AuditResult) -> str:
    c = result.counts
    lines = [
        "# Tender Compliance Matrix",
        "",
        f"**Score: {result.score_percent}%** — 🟢 PASS {c['PASS']} · "
        f"🔴 FAIL {c['FAIL']} · 🟡 MISSING {c['MISSING']} "
        f"(of {len(result.findings)} requirements)",
        "",
        f"**Semantic coverage (TF-IDF): {result.semantic_coverage:.4f}** "
        f"average best-match similarity ({result.semantic_coverage_percent}%). "
        "Similarity measures wording overlap with the closest evidence "
        "chunk; the PASS/FAIL/MISSING verdict remains rule-based.",
        "",
        "| Status | Requirement | Required | Evidence | Tender cite | Evidence cite | Semantic | Reason |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for f in result.findings:
        reason = f.reason.replace("|", "/")
        lines.append(
            f"| {_ICON[f.status]} | {f.requirement.label} | {_required(f)} | "
            f"{_evidence(f)} | {f.tender_citation} | {f.evidence_citation} | "
            f"{f.semantic_score:.4f} [{f.semantic_citation}] | {reason} |")
    lines += ["", "## Source excerpts", ""]
    for f in result.findings:
        lines.append(f"- **{f.requirement.label}** ({_ICON[f.status]}): "
                     f"tender {f.tender_citation}: \"{f.requirement.raw}\"")
        if f.evidence:
            lines.append(f"  - evidence {f.evidence_citation}: \"{f.evidence.raw}\"")
        if f.semantic_evidence_text:
            terms = ", ".join(f.semantic_matched_terms)
            lines.append(
                f"  - semantic best match {f.semantic_score:.4f} "
                f"{f.semantic_citation}: \"{f.semantic_evidence_text}\""
                + (f" (matched terms: {terms})" if terms else ""))
    return "\n".join(lines) + "\n"


def render_html(result: AuditResult) -> str:
    c = result.counts
    rows = []
    for f in result.findings:
        color = _COLOR[f.status]
        rows.append(
            f'<tr><td style="color:{color};font-weight:700">{_ICON[f.status]}</td>'
            f"<td>{html.escape(f.requirement.label)}</td>"
            f"<td>{html.escape(_required(f))}</td>"
            f"<td>{html.escape(_evidence(f))}</td>"
            f"<td>{html.escape(f.tender_citation)}</td>"
            f"<td>{html.escape(f.evidence_citation)}</td>"
            f"<td>{f.semantic_score:.4f} [{html.escape(f.semantic_citation)}]</td>"
            f"<td>{html.escape(f.reason)}</td></tr>")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Tender Compliance Matrix</title>
<style>body{{font-family:system-ui,sans-serif;margin:2rem}}
table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #ccc;padding:.45rem;text-align:left}}
th{{background:#f3f4f6}}</style></head><body>
<h1>Tender Compliance Matrix</h1>
<p><strong>Score: {result.score_percent}%</strong> — PASS {c['PASS']} ·
FAIL {c['FAIL']} · MISSING {c['MISSING']} (of {len(result.findings)})</p>
<p><strong>Semantic coverage (TF-IDF): {result.semantic_coverage:.4f}</strong>
average best-match similarity ({result.semantic_coverage_percent}%)</p>
<table><thead><tr><th>Status</th><th>Requirement</th><th>Required</th>
<th>Evidence</th><th>Tender cite</th><th>Evidence cite</th><th>Semantic</th><th>Reason</th>
</tr></thead><tbody>
{''.join(rows)}
</tbody></table></body></html>
"""
