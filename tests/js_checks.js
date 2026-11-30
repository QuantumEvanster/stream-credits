// Checks for the panel's time parser and the "Music by" fill. Run by test_js.py (needs node).
const fs = require("fs"), path = require("path"), web = path.join(__dirname, "..", "web");
eval(fs.readFileSync(path.join(web, "obs.js"), "utf8"));
const parseTime = eval(fs.readFileSync(path.join(web, "panel.html"), "utf8").match(/const parseTime = (.*);\n/)[1]);
const eq = (a, b, what) => { if (JSON.stringify(a) !== JSON.stringify(b)) { console.error("FAIL", what, a, b); process.exitCode = 1; } };

for (const [t, s] of [["1:23", 83], ["83", 83], ["83.5", 83.5], [" 0:05 ", 5]]) eq(parseTime(t), s, t);
for (const bad of ["abc", "1:75", "1:2:3", "-5", "", "1e3", "12a"]) eq(isNaN(parseTime(bad)), true, bad);

const text = "Directed by: Me\nMusic by: Whoever I picked";
const song = { musicMode: "spotify", track: { name: "When The Fires Come", artists: "Kero Kero Bonito" } };
eq(fillMusicBy(text, song).split("\n")[1], "Music by: When The Fires Come, Kero Kero Bonito", "spotify");
eq(fillMusicBy(text, { musicMode: "file", file: "my song.mp3" }).split("\n")[1], "Music by: my song", "file");
eq(fillMusicBy(text, { musicMode: "spotify", track: { name: "$1 $&", artists: "A" } }).split("\n")[1], "Music by: $1 $&, A", "dollar signs");
eq(fillMusicBy(text, { ...song, autoMusicBy: false }), text, "turned off");
eq(fillMusicBy(text, { musicMode: "none" }), text, "no music");
