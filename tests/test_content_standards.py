import unittest

from dermatology_agent.multiagent.content import (
    BENCHMARK_QUERIES, GUIDELINE_SOURCES, classify_evidence, content_qa,
    dari_research_report, deduplicate, exam_questions, glossary_for,
    journal_club_checklist, rank_citations, safety_block, valid_doi,
    vancouver,
)

SR = {"title": "Melasma treatment: a systematic review", "authors": ["A B"],
      "year": "2024", "journal": "J Dermatol", "doi": "10.1000/xyz",
      "pmid": "12345678", "pubtypes": ["Systematic Review"], "snippet": "TXA helped."}
CASE = {"title": "A case report of keloid", "authors": ["C D"], "year": "2015",
        "journal": "Case Rep", "doi": "10.1000/abc", "pubtypes": ["Case Reports"]}


class ContentStandardsTests(unittest.TestCase):
    def test_evidence_levels(self):
        self.assertEqual(classify_evidence(SR)["level"], 1)
        self.assertEqual(classify_evidence(CASE)["level"], 4)
        self.assertEqual(classify_evidence({"title": "Something"})["level"], 6)

    def test_vancouver_and_doi(self):
        v = vancouver(SR)
        self.assertIn("doi:10.1000/xyz", v); self.assertIn("PMID: 12345678", v)
        self.assertTrue(valid_doi("10.1000/xyz")); self.assertFalse(valid_doi("xyz"))

    def test_dedup_and_rank(self):
        ranked = rank_citations([CASE, SR, dict(SR)])
        self.assertEqual(len(ranked), 2)
        self.assertEqual(ranked[0]["evidence"]["level"], 1)
        self.assertTrue(ranked[0]["verify_links"]["doi"].startswith("https://doi.org/"))

    def test_report_no_fabrication(self):
        report = dari_research_report("melasma treatment", [CASE])
        self.assertIn("چکیده در منبع بازیابی‌شده موجود نیست", report)
        self.assertIn("علایم خطر", report); self.assertIn("Vancouver", report)

    def test_exam_open_ended(self):
        qs = exam_questions("melasma", [SR])
        self.assertTrue(qs and "نکتهٔ امتحانی" in qs[0]["exam_pearl_dari"])
        self.assertNotIn("A)", qs[0]["question_dari"])

    def test_journal_club_and_safety(self):
        jc = journal_club_checklist(SR)
        self.assertIn("population", jc["pico_dari"])
        safety = safety_block("methotrexate treatment")
        self.assertTrue(safety["drug_safety_prompts_dari"])
        self.assertFalse(safety["patient_specific_dosing"])

    def test_glossary_and_benchmark(self):
        self.assertTrue(any(g["en"] == "melasma" for g in glossary_for("melasma care")))
        self.assertEqual(len(BENCHMARK_QUERIES), 20)
        self.assertTrue(all(s["url"].startswith("https://") for s in GUIDELINE_SOURCES))

    def test_content_qa(self):
        qa = content_qa([SR, {"title": "x", "doi": "bad"}])
        self.assertEqual(qa["invalid_doi"], ["bad"])
        self.assertFalse(qa["fabricated_findings"])


if __name__ == "__main__":
    unittest.main()
