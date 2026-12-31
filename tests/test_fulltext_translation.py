import unittest

from dermatology_agent.multiagent.fulltext import (
    chunk_text, oa_host_ok, translate_blocks, valid_article_id,
    xml_to_blocks, xml_to_text,
)


class FullTextTests(unittest.TestCase):
    def test_oa_host_allowlist(self):
        self.assertTrue(oa_host_ok("https://www.frontiersin.org/a/pdf"))
        self.assertTrue(oa_host_ok("https://www.ebi.ac.uk/europepmc/x"))
        self.assertFalse(oa_host_ok("http://www.frontiersin.org/a"))
        self.assertFalse(oa_host_ok("https://evil.example.com/a.pdf"))
        self.assertFalse(oa_host_ok("https://127.0.0.1/a.pdf"))

    def test_xml_to_text_keeps_refs(self):
        xml = "<article><p>Hello melasma.</p><ref-list><ref>Smith J. Melasma. 2024.</ref></ref-list></article>"
        text = xml_to_text(xml)
        self.assertIn("Hello melasma.", text)
        self.assertIn("Smith J. Melasma. 2024.", text)

    def test_chunking(self):
        chunks = chunk_text("Sentence one. " * 200, 900)
        self.assertTrue(all(len(c) <= 901 for c in chunks))
        self.assertGreater(len(chunks), 1)

    def test_article_id(self):
        self.assertTrue(valid_article_id(doi="10.3389/fimmu.2026.1957132"))
        self.assertTrue(valid_article_id(pmid="43249538"))
        self.assertFalse(valid_article_id(doi="not-a-doi", pmid="abc"))


    def test_full_translation_no_reduction(self):
        # Fixture article far beyond the old 18,000-char cap.
        paras = "".join(
            f"<p>Paragraph {i}: melasma treatment with tranexamic acid "
            f"250 mg twice daily was assessed in cohort {i}. " + "Detail. " * 40 + "</p>"
            for i in range(60))
        xml = ("<article><front><article-meta><title-group>"
               "<article-title>Full Article Title</article-title></title-group>"
               "<abstract><p>Abstract sentence one.</p><p>Abstract sentence two.</p></abstract>"
               "</article-meta></front><body><sec><title>Introduction</title>"
               + paras +
               "<table-wrap><caption>Table 1. Outcomes</caption><table>"
               "<tr><th>Group</th><th>Response</th></tr>"
               "<tr><td>TXA 250 mg</td><td>70%</td></tr></table></table-wrap>"
               "</sec></body><back><ref-list>"
               "<ref>Smith J. Melasma review. 2024. doi:10.1000/xyz</ref>"
               "<ref>Doe A. Tranexamic acid. 2023.</ref>"
               "</ref-list></back></article>")
        blocks = xml_to_blocks(xml)
        self.assertGreater(sum(len(b["text"]) for b in blocks), 18000)
        types = [b["type"] for b in blocks]
        self.assertIn("heading", types)
        self.assertIn("table", types)
        self.assertIn("caption", types)
        self.assertEqual(types.count("reference"), 2)
        translated = translate_blocks(blocks, lambda t: "دری: " + t)
        # Paragraph-by-paragraph completeness: counts must match exactly.
        self.assertEqual(len(translated), len(blocks))
        for original, done in zip(blocks, translated):
            self.assertEqual(done["type"], original["type"])
            if original["type"] == "reference":
                self.assertEqual(done["text"], original["text"])
            else:
                self.assertTrue(done["text"].startswith("دری: "))
        joined = "\n".join(b["text"] for b in translated)
        self.assertIn("250 mg", joined)  # doses stay Latin/unchanged


if __name__ == "__main__":
    unittest.main()
