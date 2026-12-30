"""Web server: dashboard at / and JSON API for tender compliance audits.

Run:  python app.py            (then open http://localhost:8000)
Port: set the PORT environment variable to change it.
"""
from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import sys
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from compliance_auditor.cli import audit  # noqa: E402
from compliance_auditor.report import render_markdown, render_text  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(message)s")
LOGGER = logging.getLogger(__name__)
def _log(event, **fields):
    LOGGER.info(json.dumps({"event": event, **fields}))
MAX_BODY = int(os.environ.get("MAX_BODY_BYTES", str(5 * 1024 * 1024)))


def extract_pdf_text(pdf_bytes: bytes) -> str:
    """Extract text page by page, keeping [Page N] markers for citations.

    Uses pypdf when installed (see requirements.txt). Raises RuntimeError
    with install instructions when it is missing, so callers can fall back
    to asking for pasted text instead of failing obscurely.
    """
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            from PyPDF2 import PdfReader  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "PDF upload needs the optional pypdf package: "
                "pip install pypdf  (or paste the document text instead)"
            ) from exc
    import io

    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages = []
    for number, page in enumerate(reader.pages, start=1):
        pages.append(f"[Page {number}]\n{page.extract_text() or ''}")
    return "\n".join(pages)


def document_text(item: dict, label: str) -> str:
    """Accept {"text": ...} or {"pdf_base64": ...} for one document."""
    if item.get("text"):
        return str(item["text"])
    encoded = item.get("pdf_base64")
    if encoded:
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(f"{label}: pdf_base64 is not valid base64") from exc
        return extract_pdf_text(raw)
    raise ValueError(f"{label}: provide 'text' or 'pdf_base64'")


def run_audit(payload: dict) -> dict:
    tender_item = payload.get("tender") or {}
    if payload.get("tender_text"):
        tender_item = {"text": payload["tender_text"]}
    elif payload.get("tender_pdf_base64"):
        tender_item = {"pdf_base64": payload["tender_pdf_base64"]}
    tender_text = document_text(tender_item, "tender")

    evidence_items = payload.get("evidence") or []
    if payload.get("evidence_text"):
        evidence_items = [{"name": "evidence", "text": payload["evidence_text"]}]
    if not evidence_items:
        raise ValueError("provide at least one evidence document")
    evidence = []
    for index, item in enumerate(evidence_items, start=1):
        name = str(item.get("name") or f"evidence-{index}")
        evidence.append((name, document_text(item, name)))

    result = audit(tender_text, evidence)
    findings = []
    for finding in result.findings:
        row = asdict(finding)
        row["status"] = finding.status.value
        row["tender_citation"] = finding.tender_citation
        row["evidence_citation"] = finding.evidence_citation
        # TF-IDF semantic fields (additive; existing keys are unchanged).
        # asdict already carries semantic_score / semantic_evidence_* /
        # semantic_matched_terms; add an alias, the citation, and a
        # grouped best-evidence object for convenience.
        row["semantic_similarity"] = finding.semantic_score
        row["semantic_citation"] = finding.semantic_citation
        row["semantic_best_evidence"] = (
            {
                "score": finding.semantic_score,
                "source": finding.semantic_evidence_source,
                "page": finding.semantic_evidence_page,
                "citation": finding.semantic_citation,
                "text": finding.semantic_evidence_text,
                "matched_terms": list(finding.semantic_matched_terms),
            }
            if finding.semantic_evidence_text else None
        )
        findings.append(row)
    return {
        "score_percent": result.score_percent,
        "counts": result.counts,
        "total_requirements": len(result.findings),
        # Average best-match TF-IDF cosine similarity across findings.
        "semantic_coverage": result.semantic_coverage,
        "average_semantic_score": result.average_semantic_score,
        "semantic_coverage_percent": result.semantic_coverage_percent,
        "semantic": {
            "method": "tf-idf cosine similarity (local, standard library)",
            "average_score": result.average_semantic_score,
            "coverage": result.semantic_coverage,
            "coverage_percent": result.semantic_coverage_percent,
        },
        "findings": findings,
        "report_text": render_text(result),
        "report_markdown": render_markdown(result),
    }


def demo_payload() -> dict:
    data = ROOT / "data"
    return run_audit({
        "tender_text": (data / "sample_tender.txt").read_text(encoding="utf-8"),
        "evidence": [
            {"name": "sample_invoice",
             "text": (data / "sample_invoice.txt").read_text(encoding="utf-8")},
            {"name": "sample_lab_report",
             "text": (data / "sample_lab_report.txt").read_text(encoding="utf-8")},
        ],
    })


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload).encode(), "application/json")

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        if self.path in ("/", "/index.html", "/dashboard.html"):
            page = (ROOT / "dashboard.html").read_bytes()
            self._send(200, page, "text/html; charset=utf-8")
        elif self.path in ("/health", "/api/health"):
            self._json(200, {"status": "ok", "service": "tender-compliance-auditor"})
        elif self.path == "/api/demo":
            self._json(200, demo_payload())
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        if self.path != "/api/audit":
            self._json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self._json(400, {"error": "invalid Content-Length"}); return
        if length <= 0 or length > MAX_BODY:
            self._json(413, {"error": "request body missing or too large"})
            return
        try:
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("JSON object body is required")
            self._json(200, run_audit(payload))
        except (ValueError, RuntimeError) as exc:
            self._json(400, {"error": str(exc)})
        except Exception as exc:  # keep the server up on bad input
            self._json(500, {"error": "internal server error"})

    def log_message(self, format, *args) -> None:
        _log("http_request", method=self.command, path=self.path, client=self.client_address[0])


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Tender Compliance Auditor running at http://localhost:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
