"""
Stream Credits - local app
--------------------------
Run:  python credits_server.py      (or double-click start.bat)
Then open the control panel:  http://127.0.0.1:8888/panel

Only uses the Python standard library (Python 3.9+). Nothing to pip install.
Everything stays on your PC: settings.json holds your Spotify login.
"""
import base64
import hashlib
import json
import mimetypes
import os
import secrets
import socket
import ssl
import struct
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = int(os.environ.get("CREDITS_PORT", "8888"))  # tests use another port
REDIRECT_URI = f"http://{HOST}:{PORT}/callback"
SCOPES = "user-modify-playback-state user-read-playback-state"

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ROOT, "web")
IMAGES = os.path.join(ROOT, "images")
MUSIC = os.path.join(ROOT, "music")
SETTINGS_FILE = os.path.join(ROOT, "settings.json")
CREDITS_FILE = os.path.join(ROOT, "credits.txt")
HISTORY_FILE = os.path.join(ROOT, "credits_history.json")  # the last 10 saved versions, for undo

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
AUDIO_EXT = {".mp3", ".wav", ".ogg", ".m4a", ".flac"}

DEFAULT_SETTINGS = {
    # Spotify
    "clientId": "",
    "musicMode": "spotify",          # "spotify", "file", or "none"
    "track": None,                    # {uri, name, artists, art, durationMs}
    "file": "",                       # file name inside /music
    "startSeconds": 0,                # the needle drop: the part of the song that hits when the screen slides
    "leadInSeconds": 0,               # build-up: start the song this many seconds before the drop
    "volume": 100,                    # file mode only, 0-100
    "pauseAtEnd": True,               # stop the music when the credits finish
    "autoMusicBy": True,              # fill the "Music by:" credit with the chosen song
    "endAtSeconds": 0,                # song time when the outro fades to black (0 = when the credits finish)
    "endImage": "",                   # image from /images that slides in after the credits
    # OBS
    "obsPort": 4455,
    "obsPassword": "",
    "outroScene": "Outro",
    "mainSource": "Main",             # the source that slides down
    "mainHome": None,                 # remembered resting position of mainSource
    # Look and timing
    "slideSeconds": 0,                # 0 = main screen slides at the same speed as the credits
    "startDelay": 0.5,                # seconds before everything starts moving
    "speed": 95,                      # credits speed in pixels per second (1080p canvas)
    "titleHoldSeconds": 5,
    "fadeOutSeconds": 2,
    "fontSize": 46,
    "theme": "classic",               # credits look: "classic" (plain black) or "purple"
    "accent": "#b388ff",              # glow / heading / photo frame color
    "imageLayout": {},                # photo positions from the panel's layout editor
    "seJwt": "",                      # StreamElements JWT for "auto:" lines (secret, never sent to the pages)
    "slToken": "",                    # Streamlabs Socket API token (secret, never sent to the pages)
    "fallbackHours": 6,               # not live: "auto:" lines use the last N hours of activity
    "presets": {},                    # name -> saved song, needle drop, credits text and photo layout
}

_roll = {"state": "idle", "phase": "", "endsAt": None, "cancel": False, "problems": []}  # what the overlay is doing right now
_lock = threading.RLock()  # held across read-modify-write so two saves can't undo each other
_pkce = {}  # state -> verifier


# ---------------------------------------------------------------- storage
def load_settings():
    data = dict(DEFAULT_SETTINGS)
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data.update(json.load(f))
        except Exception as e:  # corrupt file, keep defaults
            print("Could not read settings.json:", e)
    return data


def save_settings(data):
    with _lock:
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, SETTINGS_FILE)


# Never put these in a backup file: logins, keys and this PC's OBS position.
BACKUP_SKIP = ("refreshToken", "accessToken", "tokenExpires", "seJwt", "slToken", "obsPassword", "mainHome")


def make_backup():
    s = load_settings()
    return {"app": "stream-credits", "version": 1, "exported": time.strftime("%Y-%m-%d %H:%M"),
            "settings": {k: v for k, v in s.items() if k in DEFAULT_SETTINGS and k not in BACKUP_SKIP},
            "credits": read_credits_text()}


def restore_backup(data):
    if not isinstance(data, dict) or data.get("app") != "stream-credits":
        raise ValueError("That file isn't a Stream Credits backup.")
    with _lock:
        s = load_settings()
        for k, v in (data.get("settings") or {}).items():
            if k in DEFAULT_SETTINGS and k not in BACKUP_SKIP:
                s[k] = v
        save_settings(s)
    if isinstance(data.get("credits"), str):
        write_credits(data["credits"])
    return s


def public_settings(s):
    """Settings safe to send to the pages (no tokens)."""
    out = {k: v for k, v in s.items() if k not in ("refreshToken", "accessToken", "tokenExpires", "seJwt", "slToken")}
    out["spotifyConnected"] = bool(s.get("refreshToken"))
    out["seConnected"] = bool(s.get("seJwt"))
    out["slConnected"] = bool(s.get("slToken"))
    return out


def list_files(folder, exts):
    if not os.path.isdir(folder):
        return []
    return sorted(f for f in os.listdir(folder) if os.path.splitext(f)[1].lower() in exts)


# ---------------------------------------------------------------- spotify
class SpotifyError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _http(method, url, data=None, headers=None, form=False):
    headers = dict(headers or {})
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            payload = json.loads(raw)
            err = payload.get("error")
            msg = err.get("message") if isinstance(err, dict) else (payload.get("error_description") or str(err))
        except Exception:
            msg = raw.decode(errors="ignore") or str(e)
        raise SpotifyError(e.code, msg)


def get_access_token():
    with _lock:
        return _get_access_token()


def _get_access_token():
    s = load_settings()
    if not s.get("refreshToken"):
        raise SpotifyError(401, "Spotify is not connected. Click 'Connect Spotify' in the panel.")
    if s.get("accessToken") and s.get("tokenExpires", 0) > time.time() + 60:
        return s["accessToken"]
    _, tok = _http("POST", "https://accounts.spotify.com/api/token", {
        "grant_type": "refresh_token",
        "refresh_token": s["refreshToken"],
        "client_id": s["clientId"],
    }, form=True)
    s["accessToken"] = tok["access_token"]
    s["tokenExpires"] = time.time() + tok.get("expires_in", 3600)
    if tok.get("refresh_token"):
        s["refreshToken"] = tok["refresh_token"]
    save_settings(s)
    return s["accessToken"]


def spotify(method, path, data=None):
    token = get_access_token()
    return _http(method, "https://api.spotify.com/v1" + path, data,
                 headers={"Authorization": "Bearer " + token})


def this_pc_device():
    """The Spotify app on this PC, so the outro never plays on a speaker or phone that happens to be active."""
    _, dev = spotify("GET", "/me/player/devices")
    pcs = [d for d in (dev or {}).get("devices", []) if d.get("type") == "Computer"]
    if not pcs:
        raise SpotifyError(404, "Spotify isn't open on this PC. Open the Spotify app here, then try again.")
    host = socket.gethostname().lower()
    return next((d for d in pcs if (d.get("name") or "").lower() == host), pcs[0])


def spotify_play(uri, start_ms):
    """Start a track at a position on this PC's Spotify app.

    Spotify often ignores position_ms when a new track starts, so after
    starting we watch the player and seek to the needle drop ourselves.
    While that happens the volume is muted, then faded back in, so viewers
    never hear the intro. Returns where the song is now (ms), or None.
    """
    start_ms = int(max(0, start_ms))
    device = this_pc_device()
    on = "&device_id=" + urllib.parse.quote(device["id"])
    volume = device.get("volume_percent") if start_ms >= 1500 else None
    if volume:
        try:
            spotify("PUT", "/me/player/volume?volume_percent=0" + on)
        except SpotifyError:
            volume = None  # some devices don't allow volume control; just skip the mute
    try:
        _play_and_seek(uri, start_ms, on)
    finally:
        if volume:
            for v in (20, 40, 60, 80, 100):
                try:
                    spotify("PUT", f"/me/player/volume?volume_percent={round(volume * v / 100)}" + on)
                except SpotifyError:
                    break
                time.sleep(0.15)
    try:
        _, st = spotify("GET", "/me/player")
        return (st or {}).get("progress_ms")
    except SpotifyError:
        return None


def _play_and_seek(uri, start_ms, device_q):
    body = {"uris": [uri], "position_ms": start_ms}
    spotify("PUT", "/me/player/play?" + device_q.lstrip("&"), body)
    if start_ms < 1500:
        return
    seek = f"/me/player/seek?position_ms={start_ms}{device_q}"
    deadline = time.time() + 4
    seeked = False
    while time.time() < deadline:
        time.sleep(0.15)
        try:
            _, st = spotify("GET", "/me/player")
        except SpotifyError:
            continue
        item = (st or {}).get("item") or {}
        if item.get("uri") != uri:
            continue  # new track hasn't loaded yet
        progress = st.get("progress_ms") or 0
        if abs(progress - start_ms) < 2500:
            return  # we're at the needle drop
        try:
            spotify("PUT", seek)
            seeked = True
        except SpotifyError:
            pass
        time.sleep(0.25)
    if not seeked:
        try:
            spotify("PUT", seek)  # last try
        except SpotifyError:
            pass


# ---------------------------------------------------------------- StreamElements
SE_API = "https://api.streamelements.com/kappa/v2"
# StreamElements activity type -> list name used by "auto:" lines
SE_LISTS = {"follow": "follows", "subscriber": "subs", "cheer": "cheers", "raid": "raided",
            "tip": "tips", "redemption": "rewardredemptions"}


def streamelements_credits(since_ms):
    """Names from your StreamElements activity feed since since_ms, oldest first."""
    jwt = load_settings().get("seJwt")
    if not jwt:
        raise SpotifyError(400, "Paste your StreamElements JWT in the panel first.")
    headers = {"Authorization": "Bearer " + jwt, "Accept": "application/json"}
    _, me = _http("GET", SE_API + "/channels/me", headers=headers)
    query = [("after", int(since_ms)), ("before", int(time.time() * 1000)), ("limit", 500), ("origin", "feed")]
    query += [("types", t) for t in SE_LISTS]
    _, acts = _http("GET", f"{SE_API}/activities/{me['_id']}?{urllib.parse.urlencode(query)}", headers=headers)
    if isinstance(acts, dict):
        acts = acts.get("docs", [])
    events = {name: [] for name in SE_LISTS.values()}
    events["gifts"] = []
    for a in sorted(acts, key=lambda a: a.get("createdAt", "")):
        d = a.get("data") or {}
        name = d.get("displayName") or d.get("username")
        kind = SE_LISTS.get(a.get("type"))
        if name and kind:
            events[kind].append(name)
        if a.get("type") == "subscriber" and d.get("gifted") and d.get("sender"):
            events["gifts"].append(d["sender"])
    return {"events": events}


# ---------------------------------------------------------------- Streamlabs (live events)
# Streamlabs has no history API for follows/subs/raids, only a live socket. So while Stream Credits
# runs, a background thread listens and saves names to streamlabs_events.json (last 48 hours).
SL_URL = os.environ.get("STREAMLABS_URL", "wss://sockets.streamlabs.com/socket.io/?EIO=3&transport=websocket&token=")
SL_FILE = os.path.join(ROOT, "streamlabs_events.json")
SL_KINDS = {"follow": "follows", "subscription": "subs", "resubscription": "subs", "bits": "cheers",
            "raid": "raided", "raids": "raided", "donation": "tips", "superchat": "tips"}
_sl = {"state": "off", "error": "", "ws": None}
_sl_stop = threading.Event()  # tests use this to end the background thread
_sl_lock = threading.Lock()


class _WebSocket:
    """Just enough of a WebSocket client for the Streamlabs socket (stdlib only)."""
    def __init__(self, url, timeout=90):
        u = urllib.parse.urlparse(url)
        raw = socket.create_connection((u.hostname, u.port or (443 if u.scheme == "wss" else 80)), timeout=15)
        self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=u.hostname) if u.scheme == "wss" else raw
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {u.path}?{u.query} HTTP/1.1\r\nHost: {u.hostname}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        self.buf, self.send_lock = b"", threading.Lock()
        while b"\r\n\r\n" not in self.buf:
            self._fill()
        head, self.buf = self.buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0] + b" ":
            raise ConnectionError(head.split(b"\r\n")[0].decode(errors="replace"))
        self.sock.settimeout(timeout)

    def _fill(self):
        chunk = self.sock.recv(4096)
        if not chunk:
            raise ConnectionError("Streamlabs closed the connection")
        self.buf += chunk

    def _read(self, n):
        while len(self.buf) < n:
            self._fill()
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def send(self, text, opcode=1):
        data, mask = text.encode(), os.urandom(4)
        n = len(data)
        head = bytes([0x80 | opcode]) + (bytes([0x80 | n]) if n < 126 else
                                         bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536 else
                                         bytes([0x80 | 127]) + struct.pack(">Q", n))
        with self.send_lock:
            self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self):
        """Next text message, or None when the server closes."""
        parts = b""
        while True:
            b1, b2 = self._read(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            op = b1 & 0x0F
            if op == 8:
                return None
            if op == 9:
                self.send(data.decode(errors="replace"), opcode=10)
                continue
            if op in (0, 1, 2):
                parts += data
                if b1 & 0x80:
                    return parts.decode(errors="replace")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def streamlabs_names(message):
    """[(list, name)] from one socket.io message like 42["event",{"type":"follow","message":[{"name":"A"}]}]."""
    if not message.startswith("42"):
        return []
    try:
        name, ev = json.loads(message[2:])[:2]
    except (ValueError, TypeError):
        return []
    if name != "event" or not isinstance(ev, dict):
        return []
    kind, out = SL_KINDS.get(ev.get("type")), []
    msgs = ev.get("message") if isinstance(ev.get("message"), list) else [ev.get("message") or {}]
    for m in msgs:
        if not isinstance(m, dict) or m.get("isTest") or m.get("_isTest"):
            continue
        who = m.get("display_name") or m.get("name") or m.get("from")
        gifter = m.get("gifter_display_name") or m.get("gifter")
        if kind == "subs" and gifter:
            out.append(("gifts", gifter))
        if kind and who:
            out.append((kind, who))
    return out


def _sl_load():
    try:
        with open(SL_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def streamlabs_save(found, now_ms=None):
    now_ms = now_ms or time.time() * 1000
    with _sl_lock:
        keep = [e for e in _sl_load() if e["t"] > now_ms - 48 * 3600_000]
        keep += [{"t": now_ms, "kind": k, "name": n} for k, n in found]
        with open(SL_FILE, "w", encoding="utf-8") as f:
            json.dump(keep, f)


def streamlabs_events(since_ms):
    events = {k: [] for k in ("follows", "subs", "gifts", "cheers", "tips", "raided", "rewardredemptions")}
    with _sl_lock:
        for e in _sl_load():
            if e["t"] >= since_ms and e["name"] not in events.get(e["kind"], [e["name"]]):
                events.setdefault(e["kind"], []).append(e["name"])
    return events


def streamlabs_worker():
    """Stays connected to Streamlabs while there's a token; reconnects after errors or a new token."""
    while not _sl_stop.is_set():
        token = load_settings().get("slToken")
        if not token:
            _sl.update(state="off", error="")
            time.sleep(3)
            continue
        ws = None
        try:
            _sl.update(state="connecting", error="")
            ws = _WebSocket(SL_URL + urllib.parse.quote(token))
            _sl["ws"] = ws
            hello = ws.recv() or ""
            ping = json.loads(hello[1:]).get("pingInterval", 25000) / 1000 if hello.startswith("0") else 25

            def pinger():
                while _sl["ws"] is ws:
                    time.sleep(ping)
                    try:
                        ws.send("2")
                    except OSError:
                        return
            threading.Thread(target=pinger, daemon=True).start()
            while True:
                m = ws.recv()
                if m is None:
                    raise ConnectionError("Streamlabs closed the connection")
                if m.startswith("40"):
                    _sl.update(state="connected", error="")
                elif m.startswith("44"):
                    raise ConnectionError("Streamlabs refused the token. Copy it again from the dashboard.")
                found = streamlabs_names(m)
                if found:
                    streamlabs_save(found)
        except Exception as e:
            if load_settings().get("slToken") == token:  # not just a token change
                _sl.update(state="error", error=str(e) or e.__class__.__name__)
                time.sleep(10)
        finally:
            _sl["ws"] = None
            if ws:
                ws.close()


def auto_credits(since_ms):
    """Names for "auto:" lines from StreamElements and/or Streamlabs, whichever are set up."""
    s = load_settings()
    if not s.get("seJwt") and not s.get("slToken"):
        raise SpotifyError(400, "Set up StreamElements or Streamlabs in the Auto credits tab first.")
    events, errors = streamlabs_events(since_ms) if s.get("slToken") else {}, {}
    if s.get("slToken") and _sl["state"] != "connected":
        errors["Streamlabs"] = _sl["error"] or "Not connected yet"
    if s.get("seJwt"):
        try:
            for k, names in streamelements_credits(since_ms)["events"].items():
                lst = events.setdefault(k, [])
                lst += [n for n in names if n not in lst]
        except SpotifyError as e:
            errors["StreamElements"] = e.message
    return {"events": events, "errors": errors}


# ---------------------------------------------------------------- credits.txt
def _history():
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def write_credits(text):
    """Save the credits, keeping the version it replaces (last 10) so a bad edit can be undone."""
    with _lock:
        old = read_credits_text()
        if old.strip() and old != text:
            hist = [{"time": time.strftime("%Y-%m-%d %H:%M"), "text": old}] + _history()
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump(hist[:10], f, indent=1)
        with open(CREDITS_FILE, "w", encoding="utf-8") as f:
            f.write(text)


def credits_history():
    out = []
    for i, h in enumerate(_history()):
        lines = [l.strip() for l in h["text"].splitlines() if l.strip() and not l.strip().startswith("//")]
        title = next((l[6:].strip() for l in lines if l.lower().startswith("title:")), "")
        out.append({"index": i, "time": h["time"], "lines": len(lines), "title": title or (lines[0] if lines else "")})
    return out


def read_credits_text():
    if os.path.exists(CREDITS_FILE):
        with open(CREDITS_FILE, "r", encoding="utf-8") as f:
            return f.read()
    return ""


# ---------------------------------------------------------------- pre-stream check
def prestream_check():
    """Everything the server can check before going live. OBS is checked by the panel itself."""
    s, out = load_settings(), []

    def add(name, ok, detail):
        out.append({"name": name, "ok": bool(ok), "detail": detail})

    mode = s.get("musicMode")
    if mode == "spotify":
        track = s.get("track") or {}
        add("Song picked", track.get("uri"), track.get("name") or "Pick a song in Music")
        try:
            add("Spotify ready", True, "Plays on " + this_pc_device().get("name", "this PC"))
        except SpotifyError as e:
            add("Spotify ready", False, e.message)
    elif mode == "file":
        add("Music file", s.get("file") and os.path.isfile(os.path.join(MUSIC, s["file"])),
            s.get("file") or "Pick a file in Music")

    lines = [l.strip() for l in read_credits_text().splitlines()]
    title = next((l.split(":", 1)[1].strip() for l in lines if l.lower().startswith("title:")), "")
    add("Credits title", title, title or "Add a line like  title: Placeholder: The Stream")
    images = [i.strip() for l in lines if l.lower().startswith(("image:", "images:"))
              for i in l.split(":", 1)[1].split(",") if i.strip()]
    missing = [i for i in images if not os.path.isfile(os.path.join(IMAGES, i))]
    if images:
        add("Credits photos", not missing, "Missing: " + ", ".join(missing) if missing else f"{len(images)} found")
    end_img = s.get("endImage") or ""
    if end_img:
        add("End image", os.path.isfile(os.path.join(IMAGES, end_img)),
            end_img if os.path.isfile(os.path.join(IMAGES, end_img)) else f"{end_img} isn't in the images folder")
    else:
        add("End image", True, "None picked, so it goes straight to black")
    if any(l.lower().startswith("auto:") for l in lines):
        if not s.get("seJwt") and not s.get("slToken"):
            add("Auto credits", False, "Set up StreamElements or Streamlabs in the Auto credits tab")
        if s.get("seJwt"):
            try:
                feed = streamelements_credits(time.time() * 1000 - float(s.get("fallbackHours") or 6) * 3600_000)
                add("StreamElements", True, f"{sum(len(v) for v in feed['events'].values())} recent events")
            except SpotifyError as e:
                add("StreamElements", False, e.message)
        if s.get("slToken"):
            ok = _sl["state"] == "connected"
            add("Streamlabs", ok, "Listening for follows, subs, bits, raids and tips" if ok else (_sl["error"] or "Connecting…"))
    return out


# ---------------------------------------------------------------- web server
class Handler(BaseHTTPRequestHandler):
    server_version = "StreamCredits/1.0"

    def log_message(self, fmt, *args):  # quieter console
        if "/api/" in (args[0] if args else ""):
            return
        sys.stdout.write("  " + (fmt % args) + "\n")

    # helpers
    def _send(self, status, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n) or b"{}")

    def _file(self, folder, name):
        safe = os.path.normpath(os.path.join(folder, name))
        if not safe.startswith(os.path.normpath(folder) + os.sep) or not os.path.isfile(safe):
            return self._send(404, {"error": "not found"})
        ctype = mimetypes.guess_type(safe)[0] or "application/octet-stream"
        size = os.path.getsize(safe)
        rng = self.headers.get("Range")
        with open(safe, "rb") as f:
            if rng and rng.startswith("bytes="):  # audio seeking needs range support
                a, _, b = rng[6:].partition("-")
                if a:
                    start, end = int(a), min(int(b) if b else size - 1, size - 1)
                else:  # "bytes=-N" means the last N bytes
                    start, end = max(0, size - int(b)), size - 1
                if start >= size or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                f.seek(start)
                data = f.read(end - start + 1)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                data = f.read()
                self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    # routes
    def _bad_origin(self):
        # Block DNS rebinding: only answer requests addressed to this machine.
        if self.headers.get("Host") not in (f"{HOST}:{PORT}", f"localhost:{PORT}"):
            self._send(403, {"error": "forbidden host"})
            return True
        return False

    def do_GET(self):
        if self._bad_origin():
            return
        url = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(url.path)
        q = urllib.parse.parse_qs(url.query)
        try:
            if path in ("/", "/panel"):
                return self._file(WEB, "panel.html")
            if path == "/credits":
                return self._file(WEB, "credits.html")
            if path == "/obs.js":
                return self._file(WEB, "obs.js")
            if path.startswith("/images/"):
                return self._file(IMAGES, path[len("/images/"):])
            if path.startswith("/music/"):
                return self._file(MUSIC, path[len("/music/"):])
            if path == "/api/settings":
                return self._send(200, public_settings(load_settings()))
            if path == "/api/credits":
                return self._send(200, {"text": read_credits_text()})
            if path == "/api/files":
                return self._send(200, {"images": list_files(IMAGES, IMAGE_EXT),
                                        "music": list_files(MUSIC, AUDIO_EXT)})
            if path == "/api/roll":
                return self._send(200, dict(_roll, now=time.time() * 1000))
            if path == "/api/credits/history":
                return self._send(200, {"versions": credits_history()})
            if path == "/api/backup":
                return self._send(200, make_backup())
            if path == "/api/spotify/status":
                # For the header pill: logged in AND the Spotify app is open on this PC.
                try:
                    return self._send(200, {"ok": True, "device": this_pc_device().get("name")})
                except SpotifyError as e:
                    return self._send(200, {"ok": False, "error": e.message})
            if path == "/api/check":
                return self._send(200, {"checks": prestream_check()})
            if path in ("/api/autocredits", "/api/streamelements"):
                hours = float(load_settings().get("fallbackHours") or 6)
                since = float((q.get("since") or [time.time() * 1000 - hours * 3600_000])[0])
                return self._send(200, auto_credits(since))
            if path == "/api/streamlabs/status":
                return self._send(200, {"state": _sl["state"], "error": _sl["error"]})
            if path == "/api/search":
                term = (q.get("q") or [""])[0].strip()
                if not term:
                    return self._send(200, {"tracks": []})
                _, res = spotify("GET", "/search?" + urllib.parse.urlencode(
                    {"q": term, "type": "track", "limit": 10}))
                tracks = []
                for t in res.get("tracks", {}).get("items", []):
                    imgs = (t.get("album") or {}).get("images") or []
                    tracks.append({
                        "uri": t["uri"],
                        "name": t["name"],
                        "artists": ", ".join(a["name"] for a in t.get("artists", [])),
                        "art": imgs[-1]["url"] if imgs else "",
                        "durationMs": t.get("duration_ms", 0),
                    })
                return self._send(200, {"tracks": tracks})
            if path == "/login":
                s = load_settings()
                if not s.get("clientId"):
                    return self._send(400, "Paste your Spotify Client ID in the panel first.", "text/plain")
                verifier = secrets.token_urlsafe(64)
                challenge = base64.urlsafe_b64encode(
                    hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
                state = secrets.token_urlsafe(16)
                _pkce[state] = verifier
                auth = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
                    "client_id": s["clientId"], "response_type": "code",
                    "redirect_uri": REDIRECT_URI, "scope": SCOPES, "state": state,
                    "code_challenge_method": "S256", "code_challenge": challenge,
                })
                self.send_response(302)
                self.send_header("Location", auth)
                self.end_headers()
                return
            if path == "/callback":
                if "error" in q:
                    return self._send(400, "Spotify said: " + q["error"][0], "text/plain")
                state = (q.get("state") or [""])[0]
                verifier = _pkce.pop(state, None)
                if not verifier:
                    return self._send(400, "Login expired. Go back to the panel and click Connect again.", "text/plain")
                s = load_settings()
                _, tok = _http("POST", "https://accounts.spotify.com/api/token", {
                    "grant_type": "authorization_code", "code": q["code"][0],
                    "redirect_uri": REDIRECT_URI, "client_id": s["clientId"],
                    "code_verifier": verifier,
                }, form=True)
                with _lock:
                    s = load_settings()
                    s["accessToken"] = tok["access_token"]
                    s["refreshToken"] = tok["refresh_token"]
                    s["tokenExpires"] = time.time() + tok.get("expires_in", 3600)
                    save_settings(s)
                return self._send(200, "<h2 style='font-family:sans-serif'>Spotify connected. "
                                       "You can close this tab and go back to the panel.</h2>"
                                       "<script>setTimeout(()=>location.href='/panel',1200)</script>",
                                  "text/html")
            return self._send(404, {"error": "not found"})
        except SpotifyError as e:
            return self._send(e.status if e.status >= 400 else 500, {"error": e.message})
        except Exception as e:
            return self._send(500, {"error": str(e)})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            if self._bad_origin():
                return
            # Only JSON: a web page can't send that cross-site without a CORS preflight, which we never allow.
            if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
                return self._send(415, {"error": "send JSON"})
            body = self._json_body()
            if path == "/api/settings":
                with _lock:
                    s = load_settings()
                    if body.get("clientId") is not None and body["clientId"] != s.get("clientId"):
                        for k in ("refreshToken", "accessToken", "tokenExpires"):
                            s.pop(k, None)
                    for k in DEFAULT_SETTINGS:
                        if k in body:
                            s[k] = body[k]
                    save_settings(s)
                if "slToken" in body and _sl["ws"]:
                    _sl["ws"].close()  # reconnect with the new token
                return self._send(200, public_settings(s))
            if path == "/api/credits":
                write_credits(body.get("text", ""))
                return self._send(200, {"ok": True})
            if path == "/api/credits/restore":
                hist = _history()
                i = int(body.get("index", -1))
                if not 0 <= i < len(hist):
                    return self._send(400, {"error": "That version is gone."})
                write_credits(hist[i]["text"])  # the current text goes into history, so this can be undone too
                return self._send(200, {"text": hist[i]["text"]})
            if path == "/api/roll":
                # The overlay reports its progress; a new roll clears any old cancel.
                with _lock:
                    if body.get("phase") == "start":
                        _roll["cancel"] = False
                        _roll["problems"] = []
                    if body.get("problem"):  # Spotify/OBS trouble during a roll, shown in the panel
                        _roll["problems"] = (_roll["problems"] + [str(body["problem"])[:300]])[-5:]
                        return self._send(200, _roll)
                    for k in ("state", "phase", "endsAt"):
                        if k in body:
                            _roll[k] = body[k]
                return self._send(200, _roll)
            if path == "/api/restore":
                try:
                    return self._send(200, public_settings(restore_backup(body)))
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if path == "/api/roll/cancel":
                with _lock:
                    if _roll["state"] == "rolling":
                        _roll["cancel"] = True
                        _roll["phase"] = "Cancelling"
                return self._send(200, _roll)
            if path == "/api/disconnect":
                with _lock:
                    s = load_settings()
                    for k in ("refreshToken", "accessToken", "tokenExpires"):
                        s.pop(k, None)
                    save_settings(s)
                return self._send(200, public_settings(s))
            if path == "/api/play":
                # Called by the credits page when it starts (or by the panel's Test button).
                s = load_settings()
                uri = body.get("uri") or (s.get("track") or {}).get("uri")
                start = body.get("startSeconds", s.get("startSeconds", 0))
                if not uri:
                    return self._send(400, {"error": "Pick a song in the panel first."})
                progress = spotify_play(uri, float(start) * 1000)
                return self._send(200, {"ok": True, "progressMs": progress})
            if path == "/api/pause":
                spotify("PUT", "/me/player/pause")
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})
        except SpotifyError as e:
            return self._send(e.status if e.status >= 400 else 500, {"error": e.message})
        except Exception as e:
            return self._send(500, {"error": str(e)})


def main():
    os.makedirs(IMAGES, exist_ok=True)
    os.makedirs(MUSIC, exist_ok=True)
    if not os.path.exists(SETTINGS_FILE):
        save_settings(dict(DEFAULT_SETTINGS))
    try:
        httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        print(f"Port {PORT} is busy. Is Stream Credits already running?")
        input("Press Enter to close.")
        return
    print("=" * 56)
    print("  Stream Credits is running.  Keep this window open.")
    print(f"  Control panel : http://{HOST}:{PORT}/panel")
    print(f"  OBS overlay   : http://{HOST}:{PORT}/credits")
    print("  Press Ctrl+C to stop.")
    print("=" * 56)
    threading.Thread(target=streamlabs_worker, daemon=True).start()
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(f"http://{HOST}:{PORT}/panel")).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
