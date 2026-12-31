import pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
class WorldStandards(unittest.TestCase):
    def test_governance_docs_exist(self):
        for name in ["SECURITY.md","PRIVACY.md","CONTRIBUTING.md",
                     "docs/accessibility.md","docs/sbom.md",
                     "docs/world-standards-roadmap.md",
                     ".github/dependabot.yml",".github/CODEOWNERS"]:
            self.assertTrue((ROOT/name).is_file(), name)
    def test_dashboard_accessibility_markers(self):
        s=(ROOT/"src/dermatology_agent/dashboard.py").read_text()
        for marker in ['class="skip"','aria-live="polite"',
                       ":focus-visible","prefers-reduced-motion",
                       "min-height:44px",'id="main"']:
            self.assertIn(marker,s)
    def test_no_third_party_runtime_deps_declared(self):
        self.assertFalse((ROOT/"requirements.txt").exists())
        self.assertIn("standard library only",(ROOT/"docs/sbom.md").read_text())
if __name__=="__main__": unittest.main()
