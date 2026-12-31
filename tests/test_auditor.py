import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from compliance_auditor import (Status, audit, extract_evidence,
                                extract_requirements, parse_date,
                                render_html, render_markdown, render_text)
from compliance_auditor.cli import main

DATA = Path(__file__).resolve().parents[1] / "data"


def by_key(result):
    return {f.requirement.key: f for f in result.findings}


class TestDatesAndPages(unittest.TestCase):
    def test_date_formats(self):
        self.assertEqual(parse_date("due 15 January 2027"), "2027-01-15")
        self.assertEqual(parse_date("due January 15, 2027"), "2027-01-15")
        self.assertEqual(parse_date("due 15/01/2027"), "2027-01-15")
        self.assertEqual(parse_date("due 2027-01-15"), "2027-01-15")
        self.assertEqual(parse_date("due 15-Jan-2027"), "2027-01-15")
        self.assertEqual(parse_date("due 15 Sept 2027"), "2027-09-15")
        self.assertEqual(parse_date("due 15 Jan. 2027"), "2027-01-15")
        self.assertEqual(parse_date("no date here"), "")
        self.assertEqual(parse_date("due 99 January 2027"), "")

    def test_page_citations(self):
        reqs = extract_requirements(
            "[Page 3]\nMinimum compressive strength shall be 25 MPa.\n"
            "[Page 7]\nBidder must submit ISO 9001 certificate.")
        pages = {r.key: r.page for r in reqs}
        self.assertEqual(pages["compressive_strength"], 3)
        self.assertEqual(pages["iso_9001"], 7)

    def test_no_page_marker_defaults_to_page_1(self):
        reqs = extract_requirements("Steel shall be Fe500 grade.")
        self.assertEqual(reqs[0].page, 1)
        self.assertEqual(reqs[0].value, 500)


class TestExtraction(unittest.TestCase):
    def test_numeric_specs_and_comparators(self):
        reqs = {r.key: r for r in extract_requirements(
            "[Page 2]\nConcrete grade M25 shall be used.\n"
            "Slab thickness shall be minimum 150 mm.\n"
            "Maximum slump shall not exceed 100 mm.\n"
            "Water-cement ratio shall not exceed 0.50.\n"
            "Curing period shall be minimum 7 days.\n"
            "Defect liability period shall be 2 years.")}
        self.assertEqual(reqs["concrete_grade"].value, 25)
        self.assertEqual(reqs["thickness"].comparator, ">=")
        self.assertEqual(reqs["slump"].comparator, "<=")
        self.assertEqual(reqs["water_cement_ratio"].value, 0.50)
        self.assertEqual(reqs["defect_liability"].value, 24)  # years -> months

    def test_certificate_needs_mandatory_phrasing_in_tender(self):
        casual = extract_requirements("The firm holds ISO 9001 certification.")
        mandatory = extract_requirements("Bidder must submit ISO 9001 certificate.")
        self.assertEqual(casual, [])
        self.assertEqual([r.key for r in mandatory], ["iso_9001"])

    def test_deadlines_split_by_type(self):
        reqs = extract_requirements(
            "Last date for submission of bids is 15 January 2027.\n"
            "Work must be completed by 30 June 2027.")
        self.assertEqual({r.key for r in reqs},
                         {"deadline_submission", "deadline_completion"})


class TestMatching(unittest.TestCase):
    TENDER = ("[Page 2]\nMinimum compressive strength shall be 25 MPa.\n"
              "Maximum slump shall not exceed 100 mm.\n"
              "Bidder must submit ISO 9001 certificate.\n"
              "Insurance cover is mandatory.\n"
              "Performance guarantee shall be furnished.\n"
              "Work must be completed by 30 June 2027.")

    def test_pass_fail_missing(self):
        result = audit(self.TENDER, [("lab",
            "[Page 5]\nCompressive strength achieved: 21.5 MPa.\n"
            "Slump measured 85 mm.\n"
            "ISO 9001 certificate enclosed.\n"
            "Insurance cover certificate expired.\n"
            "Delivery date: 12 July 2027.")])
        f = by_key(result)
        self.assertIs(f["compressive_strength"].status, Status.FAIL)
        self.assertIs(f["slump"].status, Status.PASS)
        self.assertIs(f["iso_9001"].status, Status.PASS)
        self.assertIs(f["insurance"].status, Status.FAIL)       # expired
        self.assertIs(f["performance_guarantee"].status, Status.MISSING)
        self.assertIs(f["deadline_completion"].status, Status.FAIL)  # late
        # exact citations on both sides
        self.assertEqual(f["compressive_strength"].tender_citation, "tender p.2")
        self.assertEqual(f["compressive_strength"].evidence_citation, "lab p.5")
        self.assertEqual(result.counts, {"PASS": 2, "FAIL": 3, "MISSING": 1})

    def test_best_evidence_value_wins(self):
        result = audit("Concrete grade M25 shall be used.",
                       [("lab", "M20 grade concrete tested."),
                        ("invoice", "M25 grade concrete supplied.")])
        self.assertIs(result.findings[0].status, Status.PASS)


class TestSampleDataAndReports(unittest.TestCase):
    def setUp(self):
        self.result = audit(
            (DATA / "sample_tender.txt").read_text(encoding="utf-8"),
            [("sample_invoice", (DATA / "sample_invoice.txt").read_text(encoding="utf-8")),
             ("sample_lab_report", (DATA / "sample_lab_report.txt").read_text(encoding="utf-8"))])

    def test_sample_matrix(self):
        f = by_key(self.result)
        self.assertGreaterEqual(len(self.result.findings), 15)
        self.assertIs(f["compressive_strength"].status, Status.FAIL)   # 21.5 < 25
        self.assertIs(f["water_cement_ratio"].status, Status.FAIL)     # 0.55 > 0.50
        self.assertIs(f["insurance"].status, Status.FAIL)              # expired
        self.assertIs(f["steel_grade"].status, Status.PASS)
        self.assertIs(f["deadline_completion"].status, Status.PASS)
        self.assertIs(f["deadline_submission"].status, Status.MISSING)
        self.assertIs(f["lab_accreditation"].status, Status.MISSING)
        self.assertEqual(f["compressive_strength"].requirement.page, 3)
        self.assertEqual(f["compressive_strength"].evidence.page, 2)

    def test_reports_contain_citations_and_colours(self):
        for report in (render_text(self.result), render_markdown(self.result)):
            self.assertIn("🟢 PASS", report)
            self.assertIn("🔴 FAIL", report)
            self.assertIn("tender p.3", report)
        html = render_html(self.result)
        self.assertIn("#cf222e", html)   # red
        self.assertIn("#1a7f37", html)   # green

    def test_cli_demo_and_fail_gate(self):
        self.assertEqual(main(["--demo"]), 0)
        self.assertEqual(main(["--demo", "--fail-on", "fail"]), 1)

    def test_evidence_extraction_negation(self):
        ev = extract_evidence("Insurance cover certificate expired.", source="lab")
        self.assertTrue(ev[0].negated)


if __name__ == "__main__":
    unittest.main()
