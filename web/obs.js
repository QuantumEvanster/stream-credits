// Tiny obs-websocket v5 client (built into OBS 28+). No libraries needed.
class OBS {
  constructor() { this.ws = null; this.pending = new Map(); this.n = 0; }

  connect(port = 4455, password = "") {
    return new Promise((resolve, reject) => {
      let ws;
      try { ws = new WebSocket(`ws://127.0.0.1:${port}`); } catch (e) { return reject(e); }
      this.ws = ws;
      const timer = setTimeout(() => { reject(new Error("OBS did not answer. Is WebSocket Server enabled?")); try { ws.close(); } catch {} }, 4000);
      ws.onerror = () => { clearTimeout(timer); reject(new Error("Could not reach OBS WebSocket on port " + port)); };
      ws.onclose = (ev) => {
        clearTimeout(timer);
        if (ev.code === 4009) reject(new Error("OBS WebSocket password is wrong"));
        for (const [, p] of this.pending) p.reject(new Error("OBS connection closed"));
        this.pending.clear();
      };
      ws.onmessage = async (ev) => {
        const msg = JSON.parse(ev.data);
        if (msg.op === 0) { // Hello
          const ident = { rpcVersion: 1, eventSubscriptions: 0 };
          const a = msg.d.authentication;
          if (a) {
            const secret = await OBS.sha256b64(password + a.salt);
            ident.authentication = await OBS.sha256b64(secret + a.challenge);
          }
          ws.send(JSON.stringify({ op: 1, d: ident }));
        } else if (msg.op === 2) { // Identified
          clearTimeout(timer); resolve(this);
        } else if (msg.op === 7) { // RequestResponse
          const p = this.pending.get(msg.d.requestId);
          if (!p) return;
          this.pending.delete(msg.d.requestId);
          if (msg.d.requestStatus.result) p.resolve(msg.d.responseData || {});
          else p.reject(new Error(msg.d.requestStatus.comment || ("OBS error " + msg.d.requestStatus.code)));
        }
      };
    });
  }

  call(requestType, requestData = {}) {
    const requestId = "r" + (++this.n);
    return new Promise((resolve, reject) => {
      this.pending.set(requestId, { resolve, reject });
      this.ws.send(JSON.stringify({ op: 6, d: { requestType, requestId, requestData } }));
    });
  }

  // fire and forget (used 60x a second while sliding)
  send(requestType, requestData = {}) {
    if (this.ws && this.ws.readyState === 1)
      this.ws.send(JSON.stringify({ op: 6, d: { requestType, requestId: "f" + (++this.n), requestData } }));
  }

  close() { try { this.ws.close(); } catch {} }

  static async sha256b64(text) {
    const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
    let s = ""; new Uint8Array(buf).forEach(b => s += String.fromCharCode(b));
    return btoa(s);
  }
}

// Shared credits.txt parser (used by the overlay and the panel preview)
function parseCredits(text) {
  const out = { sections: [], title: "", subtitle: "" };
  let cur = null;
  const newSection = (heading = "") => { cur = { heading, lines: [], images: [] }; out.sections.push(cur); };
  for (let raw of (text || "").split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("//")) continue;
    let m;
    if ((m = line.match(/^##\s*(.*)$/))) { newSection(m[1].trim()); continue; }
    if (line === "---") { newSection(""); continue; }
    if ((m = line.match(/^title\s*:\s*(.*)$/i))) { out.title = m[1].trim(); continue; }
    if ((m = line.match(/^subtitle\s*:\s*(.*)$/i))) { out.subtitle = m[1].trim(); continue; }
    if ((m = line.match(/^images?\s*:\s*(.*)$/i))) {
      if (!cur) newSection("");
      cur.images.push(...m[1].split(",").map(s => s.trim()).filter(Boolean));
      continue;
    }
    if (!cur) newSection("");
    cur.lines.push(line);
  }
  out.sections = out.sections.filter(s => s.heading || s.lines.length || s.images.length);
  return out;
}

// "Music by: anything" shows the chosen song instead, unless autoMusicBy is off.
function fillMusicBy(text, s) {
  const t = s.musicMode === "spotify" && s.track ? `${s.track.name}, ${s.track.artists}`
          : s.musicMode === "file" && s.file ? s.file.replace(/\.[^.]+$/, "") : "";
  if (!t || s.autoMusicBy === false) return text;
  return (text || "").replace(/^(\s*Music by\s*:).*$/gim, (_, k) => `${k} ${t}`);
}

// ---------------------------------------------------------------- StreamElements "auto:" lines
// "auto: follows, raids" in credits.txt becomes one line per name from your StreamElements activity feed.
const AUTO_LISTS = {
  follows: e => [e.follows], subs: e => [e.subs], gifts: e => [e.gifts], cheers: e => [e.cheers],
  tips: e => [e.tips], raids: e => [e.raided], redemptions: e => [e.rewardredemptions],
};
const AUTO_LINE = /^\s*auto\s*:\s*(.*)$/i;

function hasAutoLines(text) { return (text || "").split(/\r?\n/).some(l => AUTO_LINE.test(l)); }

// credits = /api/streamelements data (or null). placeholder = show sample text when a list is empty.
function expandAuto(text, credits, placeholder) {
  const events = (credits && credits.events) || {};
  return (text || "").split(/\r?\n/).flatMap((line) => {
    const m = line.match(AUTO_LINE);
    if (!m) return [line];
    const keys = m[1].split(",").map(k => k.trim().toLowerCase()).filter(Boolean);
    const names = [];
    for (const k of keys) for (const list of (AUTO_LISTS[k] ? AUTO_LISTS[k](events) : [])) for (const n of (list || []))
      if (n && !names.includes(n)) names.push(n);
    if (!names.length && placeholder) return [`(${keys.join(", ")} show here)`];
    return names;
  }).join("\n");
}

// since = when the stream started (ms), or null for the last few hours.
async function getAutoCredits(since) {
  const r = await fetch("/api/streamelements" + (since ? "?since=" + Math.round(since) : ""));
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || ("HTTP " + r.status));
  return data;
}
