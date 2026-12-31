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
- **Semantic evidence matching (machine learning)**: a local TF-IDF model
  scores every requirement against every evidence line chunk (cosine
  similarity, 0-1) and reports the best-matching chunk, its page citation
  and the matched terms, plus an average semantic-coverage score. See
  "Machine learning: TF-IDF semantic matching" below.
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
be `15 January 2027`, `January 15, 2027`, `15/01/2027`, `2027-01-15`, or
abbreviated forms such as `15-Jan-2027` and `15 Sept 2027`.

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
  semantic.py               TF-IDF vectorizer + cosine similarity,
                            evidence chunking, best-match annotation
  report.py                 text, Markdown and HTML (red/green) renderers
  cli.py                    argparse CLI, --demo, --format, --out, --fail-on
tests/test_auditor.py       unittest suite (dates, pages, extraction,
                            matching, sample matrix, reports, CLI)
```

Data flow: tender text → `extract_requirements` → requirements;
invoice/lab text → `extract_evidence` → evidence; `match` pairs them by
canonical key (e.g. `compressive_strength`, `iso_9001`,
`deadline_completion`) and emits findings; the TF-IDF model in
`semantic.py` then annotates each finding with its closest evidence chunk;
a renderer turns findings into the matrix. Extraction and verdicts are
rule-based and deterministic, so every verdict is traceable to a quoted
source line and page — no black box.

## Machine learning: TF-IDF semantic matching

Alongside the rule-based verdicts, the auditor runs a small local
machine-learning model — TF-IDF (term frequency–inverse document
frequency) with cosine similarity — that measures how strongly the
*wording* of the evidence covers each requirement. It is implemented in
`src/compliance_auditor/semantic.py` using only the Python standard
library: no network calls, no API key, no third-party packages, and no
training data to download. The model is fitted fresh on each audit's own
documents, so it works fully offline and deterministically (the same
input always gives the same scores).

### How it works

1. **Chunking.** Each evidence document is split into chunks, one
   non-empty line per chunk, keeping the source name and page of every
   chunk so a match can cite e.g. `sample_lab_report p.2`.
2. **Tokenisation.** Requirement lines and evidence chunks are lowercased
   and split into word/number tokens. English stopwords and tender
   boilerplate ("shall", "must", "submit", "enclosed", …) are removed,
   plurals are folded ("certificates" → "certificate"), a few domain
   variants are normalised ("GSTIN" → "gst", "laboratory" → "lab"), and
   numbers are kept because grades, strengths and certificate codes
   ("25", "0.50", "9001") are strong matching signals.
3. **TF-IDF weighting.** Inverse document frequency is learned from this
   audit's corpus (all requirement lines plus all evidence chunks), so a
   term appearing everywhere ("certificate") weighs less than a rare,
   discriminating term ("compressive", "nabl"). Term frequency is
   sublinear (`1 + log(count)`) and IDF is smoothed
   (`log((1 + N) / (1 + df)) + 1`). Each text becomes a sparse vector —
   a plain `dict` of term → weight — L2-normalised to unit length.
4. **Cosine similarity.** For each requirement, the cosine similarity
   between its vector and every evidence-chunk vector is computed. The
   score is in `[0.0, 1.0]`: 1.0 for identical wording, 0.0 when no
   terms are shared. The best chunk, its citation, the score, and the
   matched terms ranked by their contribution to the score are attached
   to the finding. The mean best-match score across findings is reported
   as **semantic coverage**.

On the bundled sample this gives semantic coverage of about 0.54, with
per-requirement scores such as material test certificate ≈ 0.91,
ISO 9001 certificate ≈ 0.85, compressive strength ≈ 0.64 (closest chunk:
"Compressive strength achieved: 21.5 MPa at 28 days."), and the missing
NABL accreditation much lower, because no evidence line really covers it.
That last case is the point: a MISSING or FAIL row still shows its
closest evidence chunk, so a reviewer can see at a glance whether the
document nearly covers the requirement or does not mention it at all.

### Where the scores appear

- **Reports**: text, Markdown and HTML matrices show the semantic
  coverage in the header and a per-row semantic score with the
  best-chunk citation; the Markdown source excerpts also quote the
  best-matching chunk and its matched terms.
- **JSON API** (`POST /api/audit`, `GET /api/demo`): each finding gains
  `semantic_score` (alias `semantic_similarity`), `semantic_citation`,
  `semantic_evidence_source`, `semantic_evidence_page`,
  `semantic_evidence_text`, `semantic_matched_terms` and a grouped
  `semantic_best_evidence` object (or `null` when nothing matched); the
  top level gains `semantic_coverage`, `average_semantic_score`,
  `semantic_coverage_percent` and a `semantic` summary object. These
  fields are purely additive — existing fields are unchanged.
- **Library**: `finding.semantic_score`, `finding.semantic_citation`,
  `result.semantic_coverage`, plus the reusable pieces
  `TfidfVectorizer`, `cosine_similarity`, `similarity`, `tokenize`,
  `chunk_evidence`, `rank_chunks` and `best_semantic_match`.

### Limitations

- **Similarity is not compliance.** The score measures wording overlap
  only. An expired insurance certificate scores well against an
  insurance requirement while the verdict is still FAIL; the
  PASS/FAIL/MISSING decision always comes from the rule-based matcher
  (thresholds, dates, negation), never from the similarity score.
- **Lexical, not conceptual.** TF-IDF matches shared terms, not meaning:
  synonyms that share no words ("cube strength" vs "compressive
  strength") score low unless covered by the small normalisation map,
  and there are no learned word embeddings.
- **Negation and numbers are not understood.** "Not enclosed" and
  "enclosed" look similar, and shared dates/numbers can lift an
  unrelated chunk (a deadline line and an invoice date share month/year
  tokens). Read the quoted chunk, not just the number.
- **Small-corpus IDF.** With only a handful of chunks, IDF weights are
  coarse and scores are best compared within one audit, not across
  different document sets. Line-level chunking can also split a
  requirement whose evidence is spread over several lines.
- **English-oriented** stopwords and plural folding; other languages
  will still tokenise but score less reliably.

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


## Production readiness

This live-wired MVP runs locally or in Docker with `HOST`/`PORT`, `/health`, request-size limits, safe JSON errors, structured JSON logs, and CI. Enterprise production still requires scanned-PDF OCR, authenticated multi-tenant storage, document retention, and human legal review. No fake external integration is included.
