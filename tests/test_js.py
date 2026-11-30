import os, shutil, subprocess, unittest


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TestPanelJs(unittest.TestCase):
    def test_time_parser_and_music_by(self):
        r = subprocess.run(["node", os.path.join(os.path.dirname(__file__), "js_checks.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
