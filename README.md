# Construction Contract & Tender Compliance Auditor

An AEC SaaS MVP that audits supplier/contractor evidence (invoices, lab
reports) against the requirements buried in a construction tender, and
produces a red/green compliance matrix where **every row cites the exact
tender page and the exact evidence page**.

## Quickstart

```bash
git clone <this-repo-url>
cd tender-compliance-auditor
pip install -r requirements.txt   # optional: enables PDF upload (pypdf)
python app.py
```

Open http://localhost:8000 for the dashboard. The JSON API accepts your own
documents: `POST /api/audit` with `{"tender_text": "...", "evidence":
[{"name": "invoice", "text": "..."}]}`, or send PDFs as base64 in
`tender_pdf_base64` / `{"name": "invoice", "pdf_base64": "..."}` (needs
pypdf; without it, paste extracted text instead). `GET /api/demo` runs the
bundled sample, `GET /api/health` is a liveness check.

With Docker instead:

```bash
docker build -t tender-compliance-auditor .
docker run -p 8000:8000 tender-compliance-auditor
```

## Problem

Tender documents run to dozens or hundreds of pages. Requirements —
submission and completion deadlines, concrete/steel/cement grades,
compressive strength, thickness, slump, water-cement ratio, curing period,
and mandatory documents (ISO 9001, BIS/ISI, GST, PAN, EMD, performance
guarantee, insurance, test certificates, NABL accreditation) — are scattered
across clauses. Checking an invoice or a cube-test report against them by
hand is slow, and a single missed clause (an expired insurance cover, a
21.5 MPa cube against a 25 MPa spec) can mean a rejected bid, a withheld
payment, or rework on site.

This tool extracts the requirements from tender text, extracts the measured
values / dates / certificates from evidence text, matches them, and reports
**PASS (green) / FAIL (red) / MISSING (amber)** with page citations and the
source excerpts, so an engineer can verify any row in seconds.

## Features

- **Requirement extraction** from tender text (plain text or PDF-extracted
  text): deadlines, numeric specs and grades (M-grade concrete, Fe-grade
  steel, cement grade, compressive strength, thickness, slump, water-cement
  ratio, curing, warranty/defect-liability periods), and mandatory
  certificates/clauses. Comparators are read from the wording
  ("minimum", "shall not exceed", "at least", …).
- **Evidence extraction** from invoice and lab-report text, including
  negation detection ("expired", "not enclosed", "invalid", "failed").
- **Auto-matching**: numeric values compared against the required threshold
  (best evidence value wins), dated events checked against the matching
  deadline type (a delivery date cannot satisfy a bid-submission deadline),
  certificates checked for presence and validity.
- **Compliance matrix** in terminal text, Markdown, or HTML with red/green
  status, required vs evidence values, a compliance score, and exact page
  citations for both sides. Page markers like `[Page 3]` in the input set
  the cited page; unmarked text is page 1.
- **CI gate**: `--fail-on fail|missing` exits non-zero, so a bid pipeline can
  block submission while rows are red.
- **Zero dependencies**: Python 3.10+ standard library only. No external
  APIs, no API keys, works fully offline.

## Run instructions

```bash
cd 01-tender-compliance-auditor

# Demo on the bundled sample tender + invoice + lab report
PYTHONPATH=src python3 -m compliance_auditor --demo

# Your own documents (text extracted from PDFs, with [Page N] markers)
PYTHONPATH=src python3 -m compliance_auditor \
    --tender tender.txt \
    --evidence invoice.txt --evidence lab_report.txt

# Markdown or HTML report to a file
PYTHONPATH=src python3 -m compliance_auditor --demo \
    --format html --out report.html
PYTHONPATH=src python3 -m compliance_auditor --demo \
    --format markdown --out report.md

# Tests
python3 -m unittest discover -s tests -v
```

Sample demo result: 19 requirements extracted — 13 PASS, 3 FAIL
(compressive strength 21.5 MPa vs 25 MPa required, water-cement ratio
0.55 vs ≤ 0.50, expired insurance), 3 MISSING (bid-submission evidence,
performance guarantee, NABL accreditation) — score 68.4%.

### Input format

Plain text, one statement per line works best. Insert page markers where
pages break in the source PDF:

```text
[Page 3]
Minimum compressive strength of concrete shall be 25 MPa at 28 days.
Bidder must submit ISO 9001 certificate copy.
```

`--- Page 3 ---` and `Page 3 of 12` markers are also recognised. Dates may
be `15 January 2027`, `January 15, 2027`, `15/01/2027`, or `2027-01-15`.

### Library use

```python
from compliance_auditor import audit, render_markdown

result = audit(tender_text, [("invoice", invoice_text), ("lab", lab_text)])
print(result.counts, result.score_percent)
print(render_markdown(result))
```

## Architecture

```text
data/                       sample tender / invoice / lab report (with [Page N])
src/compliance_auditor/
  models.py                 Requirement, Evidence, Finding, AuditResult, Status
  parser.py                 page tracking, date parsing, spec/certificate
                            catalogue, requirement + evidence extraction
  matcher.py                threshold / deadline / certificate matching,
                            PASS-FAIL-MISSING verdicts with reasons
  report.py                 text, Markdown and HTML (red/green) renderers
  cli.py                    argparse CLI, --demo, --format, --out, --fail-on
tests/test_auditor.py       unittest suite (dates, pages, extraction,
                            matching, sample matrix, reports, CLI)
```

Data flow: tender text → `extract_requirements` → requirements;
invoice/lab text → `extract_evidence` → evidence; `match` pairs them by
canonical key (e.g. `compressive_strength`, `iso_9001`,
`deadline_completion`) and emits findings; a renderer turns findings into
the matrix. Extraction is rule-based and deterministic, so every verdict is
traceable to a quoted source line and page — no black box.

## Roadmap

1. **PDF ingestion**: direct PDF upload with per-page text extraction
   (keeping the same `[Page N]` citation model), plus OCR for scanned
   certificates and stamp papers.
2. **Wider spec catalogue**: BOQ quantities/rates, bar-bending schedules,
   aggregate gradation, admixture dosage, fire-rating and electrical specs,
   unit conversion (kg/cm² ↔ MPa, inches ↔ mm).
3. **Clause-level checks**: liquidated damages, payment terms, retention,
   escalation and arbitration clauses compared across tender vs signed
   contract; cross-document conflicts flagged.
4. **Certificate validity**: parse issue/expiry dates and registration
   numbers, warn before expiry, verify formats (GSTIN/PAN checksums).
5. **Web app**: multi-project dashboard, upload-and-audit flow, role-based
   access for contractor/consultant/client, exportable PDF matrix,
   audit history and diff between submission revisions.
6. **Integrations**: email/WhatsApp alerts on new FAIL rows, ERP/accounting
   invoice sync, and a REST API for embedding the audit in existing AEC
   workflows.

## Web dashboard

Open `dashboard.html` in any browser (no server or network needed) for an interactive compliance matrix with status/category/search filters, score donut, red/green/amber rows, tender and evidence page citations, and corrective actions.
