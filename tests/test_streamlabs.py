"""Streamlabs auto credits: parsing socket messages, keeping names, and a full run against a fake socket server."""
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import credits_server as cs  # noqa: E402


def ev(kind, **msg):
    return "42" + json.dumps(["event", {"type": kind, "for": "twitch_account", "message": [msg]}])


class ParseTest(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(cs.streamlabs_names(ev("follow", name="ann")), [("follows", "ann")])
        self.assertEqual(cs.streamlabs_names(ev("subscription", display_name="Bo", gifter="Cy")), [("gifts", "Cy"), ("subs", "Bo")])
        self.assertEqual(cs.streamlabs_names(ev("bits", name="dee")), [("cheers", "dee")])
        self.assertEqual(cs.streamlabs_names(ev("raid", name="eve")), [("raided", "eve")])
        self.assertEqual(cs.streamlabs_names(ev("donation", **{"from": "Fay"})), [("tips", "Fay")])

    def test_ignores_noise(self):
        for m in ("2", "3", "40", "42not json", ev("host", name="x"), ev("follow", name="t", isTest=True)):
            self.assertEqual(cs.streamlabs_names(m), [], m)


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(cs, "SL_FILE", os.path.join(self.tmp.name, "sl.json"))
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_since_dedupe_and_48h(self):
        now = time.time() * 1000
        cs.streamlabs_save([("follows", "old")], now - 49 * 3600_000)
        cs.streamlabs_save([("follows", "a"), ("follows", "a"), ("raided", "r")], now - 1000)
        ev = cs.streamlabs_events(now - 3600_000)
        self.assertEqual(ev["follows"], ["a"])
        self.assertEqual(ev["raided"], ["r"])
        self.assertEqual(cs.streamlabs_events(now)["follows"], [])  # only since the stream started

    def test_merges_with_streamelements(self):
        cs.streamlabs_save([("follows", "a"), ("tips", "t")])
        settings = {"seJwt": "x", "slToken": "y"}
        se = {"events": {"follows": ["a", "b"], "subs": ["s"]}}
        with mock.patch.object(cs, "load_settings", return_value=settings), \
             mock.patch.object(cs, "streamelements_credits", return_value=se), \
             mock.patch.dict(cs._sl, state="connected"):
            out = cs.auto_credits(0)
        self.assertEqual(out["events"]["follows"], ["a", "b"])
        self.assertEqual(out["events"]["subs"], ["s"])
        self.assertEqual(out["events"]["tips"], ["t"])
        self.assertEqual(out["errors"], {})

    def test_needs_one_service(self):
        with mock.patch.object(cs, "load_settings", return_value={}):
            with self.assertRaises(cs.SpotifyError):
                cs.auto_credits(0)


def fake_streamlabs(messages):
    """One-connection WebSocket server that sends socket.io messages like Streamlabs does."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    got = {}

    def run():
        conn, _ = srv.accept()
        req = b""
        while b"\r\n\r\n" not in req:
            req += conn.recv(1024)
        got["request"] = req.decode()
        conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
        for m in messages:
            data = m.encode()
            conn.sendall(bytes([0x81, len(data)]) + data if len(data) < 126 else bytes([0x81, 126]) + len(data).to_bytes(2, "big") + data)
        time.sleep(1)
        conn.close()
        srv.close()
    threading.Thread(target=run, daemon=True).start()
    return srv.getsockname()[1], got


class SocketTest(unittest.TestCase):
    def test_full_run_saves_names(self):
        port, got = fake_streamlabs(['0{"sid":"x","pingInterval":25000}', "40", ev("follow", name="zed")])
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(cs, "SL_FILE", os.path.join(tmp, "sl.json")), \
             mock.patch.object(cs, "SL_URL", f"ws://127.0.0.1:{port}/socket.io/?EIO=3&transport=websocket&token="), \
             mock.patch.object(cs, "load_settings", return_value={"slToken": "tok"}):
            threading.Thread(target=cs.streamlabs_worker, daemon=True).start()
            for _ in range(50):
                if cs.streamlabs_events(0)["follows"]:
                    break
                time.sleep(0.05)
            cs._sl_stop.set()
            if cs._sl["ws"]:
                cs._sl["ws"].close()
            self.assertEqual(cs.streamlabs_events(0)["follows"], ["zed"])
            self.assertIn("token=tok", got["request"])
            time.sleep(0.2)
        cs._sl_stop.clear()


if __name__ == "__main__":
    unittest.main()
