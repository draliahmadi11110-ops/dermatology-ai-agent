import unittest

from dermatology_agent.multiagent.fulltext import (
    chunk_text, oa_host_ok, valid_article_id, xml_to_text,
)


class FullTextTests(unittest.TestCase):
    def test_oa_host_allowlist(self):
        self.assertTrue(oa_host_ok("https://www.frontiersin.org/a/pdf"))
        self.assertTrue(oa_host_ok("https://www.ebi.ac.uk/europepmc/x"))
        self.assertFalse(oa_host_ok("http://www.frontiersin.org/a"))
        self.assertFalse(oa_host_ok("https://evil.example.com/a.pdf"))
        self.assertFalse(oa_host_ok("https://127.0.0.1/a.pdf"))

    def test_xml_to_text_strips_refs(self):
        xml = "<article><p>Hello melasma.</p><ref-list><ref>ignore</ref></ref-list></article>"
        text = xml_to_text(xml)
        self.assertIn("Hello melasma.", text)
        self.assertNotIn("ignore", text)

    def test_chunking(self):
        chunks = chunk_text("Sentence one. " * 200, 900)
        self.assertTrue(all(len(c) <= 901 for c in chunks))
        self.assertGreater(len(chunks), 1)

    def test_article_id(self):
        self.assertTrue(valid_article_id(doi="10.3389/fimmu.2026.1957132"))
        self.assertTrue(valid_article_id(pmid="43249538"))
        self.assertFalse(valid_article_id(doi="not-a-doi", pmid="abc"))


if __name__ == "__main__":
    unittest.main()
