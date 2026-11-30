"""StreamElements activity feed -> names for "auto:" lines."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import credits_server as cs  # noqa: E402

FEED = [  # newest first, like the API
    {"type": "raid", "createdAt": "2026-11-27T22:05:00Z", "data": {"username": "raidguy", "displayName": "RaidGuy"}},
    {"type": "subscriber", "createdAt": "2026-11-27T22:04:00Z",
     "data": {"username": "lucky", "displayName": "Lucky", "gifted": True, "sender": "Generous"}},
    {"type": "cheer", "createdAt": "2026-11-27T22:03:00Z", "data": {"username": "bits4days"}},
    {"type": "follow", "createdAt": "2026-11-27T22:02:00Z", "data": {"username": "second", "displayName": "Second"}},
    {"type": "follow", "createdAt": "2026-11-27T22:01:00Z", "data": {"username": "first", "displayName": "First"}},
]


class StreamElementsTest(unittest.TestCase):
    def fetch(self, feed):
        calls = []

        def fake_http(method, url, data=None, headers=None, form=False):
            calls.append((url, headers))
            return 200, ({"_id": "chan123"} if url.endswith("/channels/me") else feed)
        with mock.patch.object(cs, "_http", fake_http), \
                mock.patch.object(cs, "load_settings", lambda: {"seJwt": "secret-jwt"}):
            return cs.streamelements_credits(1_700_000_000_000), calls

    def test_maps_activity_types_oldest_first(self):
        out, _ = self.fetch(FEED)
        e = out["events"]
        self.assertEqual(e["follows"], ["First", "Second"])
        self.assertEqual(e["subs"], ["Lucky"])
        self.assertEqual(e["gifts"], ["Generous"])
        self.assertEqual(e["cheers"], ["bits4days"])  # falls back to username
        self.assertEqual(e["raided"], ["RaidGuy"])

    def test_asks_for_this_channel_since_stream_start_with_jwt(self):
        _, calls = self.fetch({"docs": FEED})  # v3-style response shape works too
        url, headers = calls[1]
        self.assertIn("/activities/chan123?", url)
        self.assertIn("after=2023-11-14T22%3A13%3A20Z", url)  # ISO date, which StreamElements requires
        self.assertEqual(headers["Authorization"], "Bearer secret-jwt")

    def test_needs_a_jwt(self):
        with mock.patch.object(cs, "load_settings", lambda: {}):
            with self.assertRaises(cs.SpotifyError):
                cs.streamelements_credits(0)


if __name__ == "__main__":
    unittest.main()
