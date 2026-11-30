"""spotify_play must land on the needle drop even when Spotify ignores position_ms."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import credits_server as cs  # noqa: E402

URI = "spotify:track:abc"


class FakeSpotify:
    """Starts every new track at 0:00 (the bug) and only moves on an explicit seek."""
    def __init__(self, polls_before_loaded=2):
        self.progress, self.loaded_after, self.calls = 0, polls_before_loaded, []
        self.volume, self.volume_at_seek = 70, None

    def __call__(self, method, path, data=None):
        self.calls.append((method, path))
        if path == "/me/player/devices":
            return 200, {"devices": [{"id": "echo", "type": "Speaker", "is_active": True, "volume_percent": 30},
                                     {"id": "pc", "name": "OTHER-PC", "type": "Computer", "volume_percent": self.volume}]}
        if path.startswith("/me/player/play"):
            self.progress = 0
        elif path.startswith("/me/player/seek"):
            self.progress = int(path.split("position_ms=")[1].split("&")[0])
            self.volume_at_seek = self.volume
        elif path.startswith("/me/player/volume"):
            self.volume = int(path.split("volume_percent=")[1].split("&")[0])
        elif path == "/me/player":
            self.loaded_after -= 1
            item = {"uri": URI} if self.loaded_after < 0 else {"uri": "spotify:track:old"}
            return 200, {"item": item, "progress_ms": self.progress, "device": {"volume_percent": self.volume}}
        return 204, {}


class NeedleDropTest(unittest.TestCase):
    def run_play(self, start_ms, fake):
        with mock.patch.object(cs, "spotify", fake), mock.patch.object(cs.time, "sleep"):
            cs.spotify_play(URI, start_ms)
        return fake

    def test_seeks_when_spotify_ignores_start(self):
        fake = self.run_play(106500, FakeSpotify())
        self.assertIn(("PUT", "/me/player/seek?position_ms=106500&device_id=pc"), fake.calls)
        self.assertEqual(fake.progress, 106500)

    def test_waits_for_new_track_before_seeking(self):
        fake = self.run_play(60000, FakeSpotify(polls_before_loaded=3))
        first_seek = next(i for i, c in enumerate(fake.calls) if "seek" in c[1])
        polls_before = sum(1 for c in fake.calls[:first_seek] if c[1] == "/me/player")
        self.assertGreaterEqual(polls_before, 4)  # never seeks the old track

    def test_muted_during_seek_then_volume_restored(self):
        fake = self.run_play(106500, FakeSpotify())
        self.assertEqual(fake.volume_at_seek, 0)   # viewers don't hear the intro
        self.assertEqual(fake.volume, 70)          # back to where the user had it

    def test_volume_restored_even_if_play_fails(self):
        fake = FakeSpotify()
        real = fake.__call__

        def failing(method, path, data=None):
            if path.startswith("/me/player/play"):
                raise cs.SpotifyError(500, "boom")
            return real(method, path, data)
        with mock.patch.object(cs, "spotify", failing), mock.patch.object(cs.time, "sleep"):
            with self.assertRaises(cs.SpotifyError):
                cs.spotify_play(URI, 106500)
        self.assertEqual(fake.volume, 70)

    def test_reports_where_the_song_is(self):
        # The overlay uses this to hold the slide until the needle drop.
        with mock.patch.object(cs, "spotify", FakeSpotify()), mock.patch.object(cs.time, "sleep"):
            self.assertEqual(cs.spotify_play(URI, 96500), 96500)

    def test_plays_on_this_pc_not_the_active_speaker(self):
        fake = self.run_play(106500, FakeSpotify())
        sent = [c[1] for c in fake.calls if c[0] == "PUT"]
        self.assertTrue(sent and all(p.endswith("device_id=pc") for p in sent), sent)

    def test_prefers_the_pc_named_like_this_computer(self):
        fake = FakeSpotify()
        real = fake.__call__
        def two_pcs(method, path, data=None):
            if path == "/me/player/devices":
                return 200, {"devices": [{"id": "pc", "name": "OTHER-PC", "type": "Computer"},
                                         {"id": "me", "name": cs.socket.gethostname().upper(), "type": "Computer"}]}
            return real(method, path, data)
        with mock.patch.object(cs, "spotify", two_pcs):
            self.assertEqual(cs.this_pc_device()["id"], "me")

    def test_clear_error_when_spotify_closed_on_pc(self):
        def only_speaker(method, path, data=None):
            return 200, {"devices": [{"id": "echo", "type": "Speaker", "is_active": True}]}
        with mock.patch.object(cs, "spotify", only_speaker):
            with self.assertRaises(cs.SpotifyError) as e:
                cs.spotify_play(URI, 106500)
        self.assertIn("isn't open on this PC", e.exception.message)

    def test_no_seek_near_start(self):
        fake = self.run_play(500, FakeSpotify())
        self.assertFalse(any("seek" in c[1] for c in fake.calls))


if __name__ == "__main__":
    unittest.main()
