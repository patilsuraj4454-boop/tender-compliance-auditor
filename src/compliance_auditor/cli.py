"""Command-line interface.

Examples:
    python -m compliance_auditor --demo
    python -m compliance_auditor --tender tender.txt \
        --evidence invoice.txt --evidence lab.txt --format html --out report.html
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .matcher import match
from .parser import extract_evidence, extract_requirements
from .report import render_html, render_markdown, render_text

_RENDERERS = {"text": render_text, "markdown": render_markdown, "html": render_html}
_DATA = Path(__file__).resolve().parents[2] / "data"


def audit(tender_text: str, evidence_texts: list[tuple[str, str]]):
    """Run a full audit. evidence_texts = [(source_name, text), ...]."""
    requirements = extract_requirements(tender_text, source="tender")
    evidence = []
    for name, text in evidence_texts:
        evidence.extend(extract_evidence(text, source=name))
    return match(requirements, evidence, evidence_texts=evidence_texts)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="compliance-auditor",
        description="Audit invoice/lab evidence against tender requirements.")
    ap.add_argument("--demo", action="store_true",
                    help="run on the bundled sample tender + invoice + lab report")
    ap.add_argument("--tender", help="tender text file (PDF-extracted text)")
    ap.add_argument("--evidence", action="append", default=[],
                    help="evidence text file; repeat for invoice, lab report, ...")
    ap.add_argument("--format", choices=sorted(_RENDERERS), default="text")
    ap.add_argument("--out", help="write report to this file instead of stdout")
    ap.add_argument("--fail-on", choices=["fail", "missing", "never"], default="never",
                    help="exit 1 if any FAIL (or FAIL/MISSING) is found; for CI gates")
    args = ap.parse_args(argv)

    if args.demo:
        tender_path = _DATA / "sample_tender.txt"
        evidence_paths = [_DATA / "sample_invoice.txt", _DATA / "sample_lab_report.txt"]
    elif args.tender and args.evidence:
        tender_path = Path(args.tender)
        evidence_paths = [Path(p) for p in args.evidence]
    else:
        ap.error("use --demo, or --tender FILE with at least one --evidence FILE")

    try:
        tender_text = tender_path.read_text(encoding="utf-8")
        evidence_texts = [(p.stem, p.read_text(encoding="utf-8"))
                          for p in evidence_paths]
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    result = audit(tender_text, evidence_texts)
    if not result.findings:
        print("warning: no requirements extracted from tender text", file=sys.stderr)
    report = _RENDERERS[args.format](result)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
        print(f"Wrote {args.out} ({result.counts}, score {result.score_percent}%)")
    else:
        print(report, end="")

    if args.fail_on == "fail" and result.counts["FAIL"]:
        return 1
    if args.fail_on == "missing" and (result.counts["FAIL"] or result.counts["MISSING"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
