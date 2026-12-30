import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from compliance_auditor import (Status, TfidfVectorizer, audit,  # noqa: E402
                                best_semantic_match, chunk_evidence,
                                cosine_similarity, extract_evidence,
                                extract_requirements, match, rank_chunks,
                                render_markdown, render_text, similarity,
                                tokenize)

DATA = ROOT / "data"


def load_app():
    spec = importlib.util.spec_from_file_location("auditor_app", ROOT / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestTokenizeAndVectorizer(unittest.TestCase):
    def test_tokenize_stopwords_plurals_and_numbers(self):
        self.assertEqual(
            tokenize("The certificates shall be submitted for ISO 9001."),
            ["certificate", "iso", "9001"])
        self.assertEqual(tokenize("GSTIN copy"), ["gst"])  # synonym folded
        self.assertEqual(tokenize(""), [])
        self.assertEqual(tokenize("the and of shall must"), [])

    def test_idf_rare_terms_weigh_more_than_common_terms(self):
        vectorizer = TfidfVectorizer().fit([
            "concrete grade certificate",
            "concrete steel certificate",
            "concrete cement certificate",
            "concrete nabl certificate",
        ])
        self.assertGreater(vectorizer.idf_["nabl"], vectorizer.idf_["concrete"])
        self.assertGreater(vectorizer.idf_["concrete"], 0.0)  # smoothed
        vector = vectorizer.transform("concrete nabl")
        self.assertGreater(vector["nabl"], vector["concrete"])

    def test_vectors_are_sparse_and_normalised(self):
        vectorizer = TfidfVectorizer().fit(["compressive strength concrete"])
        vector = vectorizer.transform("compressive strength concrete")
        self.assertIsInstance(vector, dict)
        self.assertAlmostEqual(
            sum(w * w for w in vector.values()), 1.0, places=6)
        self.assertEqual(vectorizer.transform("the and of"), {})


class TestSimilarity(unittest.TestCase):
    def test_identical_text_scores_one(self):
        text = "Minimum compressive strength shall be 25 MPa."
        self.assertAlmostEqual(similarity(text, text), 1.0, places=6)

    def test_unrelated_text_scores_zero(self):
        self.assertEqual(
            similarity("Compressive strength of concrete cubes",
                       "Quarterly marketing budget for social media"), 0.0)
        self.assertEqual(similarity("", "concrete"), 0.0)
        self.assertEqual(cosine_similarity({}, {"concrete": 1.0}), 0.0)

    def test_partial_overlap_between_zero_and_one(self):
        score = similarity("ISO 9001 certificate enclosed",
                           "ISO 9001 certificate validity checked annually")
        self.assertGreater(score, 0.0)
        self.assertLess(score, 1.0)


class TestRanking(unittest.TestCase):
    CHUNKS = chunk_evidence([
        ("invoice", "[Page 1]\nGSTIN and PAN details of supplier.\n"
                    "[Page 2]\nISO 9001 certificate enclosed."),
        ("lab", "[Page 5]\nCompressive strength achieved: 21.5 MPa.\n"
                "Slump measured 85 mm."),
    ])

    def test_chunks_keep_citations(self):
        self.assertEqual([c.citation for c in self.CHUNKS],
                         ["invoice p.1", "invoice p.2", "lab p.5", "lab p.5"])

    def test_ranking_order_best_chunk_first(self):
        ranked = rank_chunks(
            "Minimum compressive strength of concrete shall be 25 MPa.",
            self.CHUNKS)
        self.assertEqual(ranked[0].citation, "lab p.5")
        self.assertIn("compressive", ranked[0].matched_terms)
        self.assertIn("strength", ranked[0].matched_terms)
        scores = [m.score for m in ranked]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertGreater(ranked[0].score, ranked[-1].score)

    def test_best_match_for_certificate_and_no_match(self):
        best = best_semantic_match(
            "Bidder must submit ISO 9001 certificate.", self.CHUNKS)
        self.assertEqual(best.citation, "invoice p.2")
        self.assertGreater(best.score, 0.5)
        none = best_semantic_match("NABL accreditation is mandatory.",
                                   self.CHUNKS)
        self.assertEqual(none.score, 0.0)
        self.assertEqual(none.citation, "—")
        self.assertEqual(none.matched_terms, [])


class TestAuditSemanticOutput(unittest.TestCase):
    def setUp(self):
        self.result = audit(
            (DATA / "sample_tender.txt").read_text(encoding="utf-8"),
            [("sample_invoice",
              (DATA / "sample_invoice.txt").read_text(encoding="utf-8")),
             ("sample_lab_report",
              (DATA / "sample_lab_report.txt").read_text(encoding="utf-8"))])
        self.by_key = {f.requirement.key: f for f in self.result.findings}

    def test_every_finding_carries_a_score_in_range(self):
        for finding in self.result.findings:
            self.assertGreaterEqual(finding.semantic_score, 0.0)
            self.assertLessEqual(finding.semantic_score, 1.0)
        strength = self.by_key["compressive_strength"]
        self.assertIs(strength.status, Status.FAIL)  # verdict unchanged
        self.assertGreater(strength.semantic_score, 0.4)
        self.assertEqual(strength.semantic_citation, "sample_lab_report p.2")
        self.assertIn("compressive", strength.semantic_matched_terms)
        iso = self.by_key["iso_9001"]
        self.assertGreater(iso.semantic_score, 0.5)
        self.assertEqual(iso.semantic_citation, "sample_invoice p.2")

    def test_average_semantic_coverage(self):
        expected = round(
            sum(f.semantic_score for f in self.result.findings)
            / len(self.result.findings), 4)
        self.assertEqual(self.result.average_semantic_score, expected)
        self.assertEqual(self.result.semantic_coverage, expected)
        self.assertGreater(expected, 0.0)
        self.assertLess(expected, 1.0)
        self.assertEqual(self.result.semantic_coverage_percent,
                         round(100 * expected, 1))

    def test_reports_contain_semantic_scores(self):
        for report in (render_text(self.result),
                       render_markdown(self.result)):
            self.assertIn("Semantic coverage (TF-IDF)", report)
            self.assertIn("semantic", report.lower())
        markdown = render_markdown(self.result)
        self.assertIn("semantic best match", markdown)
        self.assertIn("matched terms:", markdown)

    def test_match_without_raw_texts_still_annotates(self):
        # Original two-argument API: semantic matching falls back to the
        # extracted evidence lines.
        requirements = extract_requirements(
            "Minimum compressive strength shall be 25 MPa.")
        evidence = extract_evidence(
            "[Page 5]\nCompressive strength achieved: 30 MPa.", source="lab")
        result = match(requirements, evidence)
        self.assertGreater(result.findings[0].semantic_score, 0.0)
        self.assertEqual(result.findings[0].semantic_citation, "lab p.5")

    def test_missing_row_still_shows_closest_chunk(self):
        result = audit(
            "Performance guarantee shall be furnished.",
            [("invoice", "Guarantee amount discussion pending with the bank.")])
        finding = result.findings[0]
        self.assertIs(finding.status, Status.MISSING)
        self.assertGreater(finding.semantic_score, 0.0)
        self.assertIn("guarantee", finding.semantic_matched_terms)


class TestApiSemanticFields(unittest.TestCase):
    def test_demo_and_audit_payloads_include_semantic_fields(self):
        app = load_app()
        for payload in (app.demo_payload(), app.run_audit({
                "tender_text": "Minimum compressive strength shall be 25 MPa.\n"
                               "Bidder must submit ISO 9001 certificate.",
                "evidence_text": "Compressive strength achieved: 30 MPa.\n"
                                 "ISO 9001 certificate enclosed."})):
            # Backward-compatible keys are still present.
            for key in ("score_percent", "counts", "total_requirements",
                        "findings", "report_text", "report_markdown"):
                self.assertIn(key, payload)
            self.assertIn("semantic_coverage", payload)
            self.assertIn("average_semantic_score", payload)
            self.assertIn("semantic_coverage_percent", payload)
            self.assertGreater(payload["semantic_coverage"], 0.0)
            for row in payload["findings"]:
                self.assertIn("semantic_score", row)
                self.assertEqual(row["semantic_similarity"],
                                 row["semantic_score"])
                self.assertIn("semantic_citation", row)
                self.assertIn("semantic_matched_terms", row)
                self.assertIn("semantic_best_evidence", row)
            all_terms = [term for row in payload["findings"]
                         for term in row["semantic_matched_terms"]]
            self.assertIn("compressive", all_terms)
            self.assertTrue(any(
                row["semantic_best_evidence"] for row in payload["findings"]))


if __name__ == "__main__":
    unittest.main()
