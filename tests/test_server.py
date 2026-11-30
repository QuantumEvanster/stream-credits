"""Smoke tests: start the app on a spare port in a temp copy and hit its endpoints.
Run:  python -m unittest discover -s tests -v   (or Ctrl+Shift+P > "Run Test Task" in VS Code)
No Spotify or OBS needed."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        for name in ("credits_server.py", "credits.txt"):
            shutil.copy(os.path.join(ROOT, name), cls.tmp)
        shutil.copytree(os.path.join(ROOT, "web"), os.path.join(cls.tmp, "web"))
        os.makedirs(os.path.join(cls.tmp, "music"))
        with open(os.path.join(cls.tmp, "music", "song.mp3"), "wb") as f:
            f.write(bytes(range(256)) * 4)  # 1024 bytes
        cls.port = free_port()
        env = dict(os.environ, CREDITS_PORT=str(cls.port))
        cls.proc = subprocess.Popen([sys.executable, "credits_server.py", "--no-browser"], cwd=cls.tmp, env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.base = f"http://127.0.0.1:{cls.port}"
        for _ in range(50):
            try:
                urllib.request.urlopen(cls.base + "/api/settings", timeout=1); break
            except Exception:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate(); cls.proc.wait(5)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as r:
            return r.status, r.read()

    def post(self, path, data):
        req = urllib.request.Request(self.base + path, data=json.dumps(data).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_pages_load(self):
        for path in ("/panel", "/credits", "/obs.js"):
            status, body = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertTrue(len(body) > 100, path)

    def test_settings_roundtrip_and_no_tokens_leak(self):
        status, s = self.post("/api/settings", {"startSeconds": 106.5, "theme": "purple",
                                                "imageLayout": {"1:a.jpg": {"x": 1, "y": 2, "h": 20, "r": 0}}})
        self.assertEqual(status, 200)
        _, raw = self.get("/api/settings")
        s = json.loads(raw)
        self.assertEqual(s["startSeconds"], 106.5)
        self.assertEqual(s["imageLayout"]["1:a.jpg"]["h"], 20)
        self.assertNotIn("refreshToken", s)
        self.post("/api/settings", {"seJwt": "secret-jwt"})
        _, raw = self.get("/api/settings")
        self.assertNotIn("secret-jwt", raw.decode())  # the JWT never reaches the pages
        self.assertTrue(json.loads(raw)["seConnected"])
        self.assertNotIn("accessToken", s)

    def test_presets_saved_and_deleted(self):
        preset = {"credits": "title: Chill", "startSeconds": 42, "track": {"uri": "spotify:track:x"}}
        _, s = self.post("/api/settings", {"presets": {"Chill": preset}})
        self.assertEqual(s["presets"]["Chill"]["startSeconds"], 42)
        _, s = self.post("/api/settings", {"presets": {}})
        self.assertEqual(s["presets"], {})

    def test_prestream_check_flags_problems(self):
        self.post("/api/settings", {"musicMode": "file", "file": "nope.mp3"})
        self.post("/api/credits", {"text": "## Cast\nimages: ghost.jpg\nA: B"})
        _, raw = self.get("/api/check")
        checks = {c["name"]: c for c in json.loads(raw)["checks"]}
        self.assertFalse(checks["Music file"]["ok"])
        self.assertFalse(checks["Credits title"]["ok"])
        self.assertIn("ghost.jpg", checks["Credits photos"]["detail"])
        self.post("/api/settings", {"file": "song.mp3"})
        self.post("/api/credits", {"text": "A: B\ntitle: Ready"})
        _, raw = self.get("/api/check")
        self.assertTrue(all(c["ok"] for c in json.loads(raw)["checks"]))
        self.post("/api/settings", {"endImage": "gone.png"})
        _, raw = self.get("/api/check")
        checks = {c["name"]: c for c in json.loads(raw)["checks"]}
        self.assertFalse(checks["End image"]["ok"])
        self.post("/api/settings", {"endImage": ""})

    def test_roll_status_and_cancel(self):
        # The overlay reports progress; the panel cancels; a new roll clears the cancel.
        self.post("/api/roll", {"state": "rolling", "phase": "start", "endsAt": 123})
        self.post("/api/roll/cancel", {})
        _, raw = self.get("/api/roll")
        self.assertTrue(json.loads(raw)["cancel"])
        self.post("/api/roll", {"state": "rolling", "phase": "start", "endsAt": 456})
        _, raw = self.get("/api/roll")
        r = json.loads(raw)
        self.assertFalse(r["cancel"])
        self.assertEqual(r["endsAt"], 456)
        self.post("/api/roll", {"state": "done", "phase": "Done"})
        _, r = self.post("/api/roll/cancel", {})
        self.assertFalse(r["cancel"])  # nothing to cancel once it's done

    def test_backup_has_no_secrets_and_restores(self):
        self.post("/api/settings", {"seJwt": "secret-jwt", "obsPassword": "obs-pass", "speed": 123,
                                    "presets": {"Chill": {"startSeconds": 9}}})
        self.post("/api/credits", {"text": "title: Backed up"})
        _, raw = self.get("/api/backup")
        backup = json.loads(raw)
        self.assertNotIn("secret-jwt", raw.decode())
        self.assertNotIn("obs-pass", raw.decode())
        self.assertEqual(backup["settings"]["speed"], 123)
        # change things, then restore
        self.post("/api/settings", {"speed": 50, "presets": {}})
        self.post("/api/credits", {"text": "title: Changed"})
        status, _ = self.post("/api/restore", backup)
        self.assertEqual(status, 200)
        _, raw = self.get("/api/settings")
        s = json.loads(raw)
        self.assertEqual(s["speed"], 123)
        self.assertIn("Chill", s["presets"])
        self.assertTrue(s["seConnected"])  # restoring never wipes the JWT already on this PC
        _, raw = self.get("/api/credits")
        self.assertIn("Backed up", json.loads(raw)["text"])
        status, body = self.post("/api/restore", {"something": "else"})
        self.assertEqual(status, 400)

    def test_credits_undo_history(self):
        for i in range(13):
            self.post("/api/credits", {"text": f"Line {i}\ntitle: Version {i}"})
        _, raw = self.get("/api/credits/history")
        versions = json.loads(raw)["versions"]
        self.assertEqual(len(versions), 10)               # only the last 10 are kept
        self.assertEqual(versions[0]["title"], "Version 11")  # newest first
        status, body = self.post("/api/credits/restore", {"index": 0})
        self.assertEqual(status, 200)
        _, raw = self.get("/api/credits")
        self.assertIn("Version 11", json.loads(raw)["text"])
        _, raw = self.get("/api/credits/history")
        self.assertEqual(json.loads(raw)["versions"][0]["title"], "Version 12")  # undo can be undone
        status, _ = self.post("/api/credits/restore", {"index": 99})
        self.assertEqual(status, 400)

    def test_unknown_settings_ignored(self):
        self.post("/api/settings", {"refreshToken": "hacked"})
        _, raw = self.get("/api/settings")
        self.assertFalse(json.loads(raw)["spotifyConnected"])

    def test_credits_save(self):
        self.post("/api/credits", {"text": "## Cast\nA: B\ntitle: Test"})
        _, raw = self.get("/api/credits")
        self.assertIn("title: Test", json.loads(raw)["text"])

    def test_play_without_song_gives_clear_error(self):
        status, body = self.post("/api/play", {})
        self.assertGreaterEqual(status, 400)
        self.assertIn("error", body)

    def test_rejects_non_json_post(self):
        # A web page can send text/plain cross-site without asking; it must be refused.
        req = urllib.request.Request(self.base + "/api/credits", data=b'{"text":"HACKED"}', method="POST",
                                     headers={"Content-Type": "text/plain"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(e.exception.code, 415)
        _, raw = self.get("/api/credits")
        self.assertNotIn("HACKED", json.loads(raw)["text"])

    def test_rejects_foreign_host(self):
        req = urllib.request.Request(self.base + "/api/settings", headers={"Host": f"evil.example:{self.port}"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(e.exception.code, 403)

    def test_parallel_saves_keep_every_change(self):
        # Before the lock covered read-modify-write, one of two parallel saves could be lost.
        import threading
        keys = ["speed", "startDelay", "titleHoldSeconds", "fadeOutSeconds", "fontSize", "slideSeconds"]
        for round_ in range(5):
            ts = [threading.Thread(target=self.post, args=("/api/settings", {k: 100 + round_})) for k in keys]
            [t.start() for t in ts]; [t.join() for t in ts]
            _, raw = self.get("/api/settings")
            s = json.loads(raw)
            self.assertEqual([s[k] for k in keys], [100 + round_] * len(keys))

    def range_get(self, rng):
        req = urllib.request.Request(self.base + "/music/song.mp3", headers={"Range": rng})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.headers.get("Content-Range"), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Range"), b""

    def test_audio_ranges(self):
        self.assertEqual(self.range_get("bytes=0-9")[:2], (206, "bytes 0-9/1024"))
        status, cr, body = self.range_get("bytes=-100")  # last 100 bytes
        self.assertEqual((status, cr, len(body)), (206, "bytes 924-1023/1024", 100))
        self.assertEqual(body[0], 924 % 256)
        self.assertEqual(self.range_get("bytes=5000-")[:2], (416, "bytes */1024"))  # past the end

    def test_no_path_escape(self):
        try:
            status, _ = self.get("/images/..%2Fcredits_server.py")
        except urllib.error.HTTPError as e:
            status = e.code
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
