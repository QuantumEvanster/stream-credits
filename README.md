# Stream Credits

Movie-style outro for OBS: your main screen slides down, the credits ride down with it, photos travel next to the text, a title card stops in the middle, and your song starts at the exact second you pick.

## What's in the folder
| File | What it is |
|---|---|
| `start.bat` | Double-click to run the app (keep its window open while streaming) |
| `credits.txt` | Your credits text (easier to edit in the panel) |
| `images/` | Drop photos here for the credits |
| `music/` | Drop .mp3 / .wav / .m4a files here if you're not using Spotify |
| `web/` | The panel and the overlay (no need to touch) |

---

## 1. Install Python (one time)
Get it from python.org/downloads. During install, **tick "Add python.exe to PATH"**.

## 2. Start the app
Double-click **`start.bat`**. The control panel opens at `http://127.0.0.1:8888/panel`.

## 3. Connect Spotify (one time, needs Premium)
1. Go to **developer.spotify.com/dashboard**, log in, click **Create app**.
2. Name: anything. Redirect URI: **`http://127.0.0.1:8888/callback`** (click Add). Tick **Web API**. Save.
3. Open the app's **Settings**, copy the **Client ID**.
4. Paste it in the panel, click **Connect Spotify**, approve.
5. Keep the **Spotify desktop app open** while streaming (that's where the song plays).

## 4. Set up OBS (one time, OBS 28 or newer)
1. **Tools → WebSocket Server Settings** → tick **Enable WebSocket server**. Click **Show Connect Info**, copy the password into the panel's OBS section.
2. Make a scene called **`Outro`**.
3. In `Outro`, add your normal scene as a source: **+ → Scene → pick your main scene**. Rename that source to **`Main`** (right-click → Rename). This is what slides down.
4. Add **+ → Browser** above it:
   - URL: `http://127.0.0.1:8888/credits`
   - Width **1920**, Height **1080** (match your canvas)
   - Tick **Refresh browser when scene becomes active**
   - Tick **Control audio via OBS** (only matters if you use a music file)
5. In the panel, click **Test OBS connection**. It should say "All good".
6. Spotify plays through your PC, so make sure OBS is capturing it (Desktop Audio, or an Application Audio Capture source for Spotify).

## 5. Roll it
Any of these work, because the credits start the moment the `Outro` scene goes live:
- The **▶ Roll credits** button in the panel
- A **Stream Deck** button: add the **OBS Studio → Scene** action and pick `Outro`
- An OBS hotkey for switching to `Outro`

**Tip:** add the panel as a dock inside OBS: **Docks → Custom Browser Docks**, name `Credits`, URL `http://127.0.0.1:8888/panel`.

---

## Picking the song and the needle drop
- Search, click a song, then drag the **Needle drop** slider (or type `1:42`).
- **Test from needle drop** plays it on Spotify from that second. Use **−5s / +5s** to fine-tune.
- **Stop the music when credits finish** fades and stops it at the end.

## Editing the credits
```
Directed by: Evan          <- first section (rolls in first)
Music by: Kanye

## Cast                    <- new section with a heading
images: me.jpg, squad.png  <- photos that ride down with this section
The Streamer: Evan

title: Evan: The Stream    <- final card, stops in the middle
```
Click **Save text**, then **Preview below** to watch it without OBS.

## Placing photos
Panel → **Photo layout**: drag a photo to move it, scroll on it to resize, Shift+scroll to tilt, double-click to reset. It saves by itself.

## Tuning (panel → Look and timing)
- **Style**: Purple glow (default) or Classic black. **Accent color** changes the glow, headings and photo frames.
- **Credits speed**: 95 is close to the clip. Higher is faster.
- **Main screen slide**: 0 keeps the screen glued under the credits (like the clip). Put a number to make it slide off faster.
- **Title hold / Fade out / Text size**: what they say.

## Troubleshooting
- **Nothing moves in OBS**: open `http://127.0.0.1:8888/credits?debug=1` as the browser source URL to see error messages on screen.
- **Main screen stuck at the bottom**: panel → **Put main screen back**.
- **Moved the Main source on purpose**: panel → OBS → **Forget saved position**.
- **"No Spotify device found"**: open the Spotify app and play anything for a second.
- **Port 8888 busy**: the app is already running in another window.

## Heads-up on music
Twitch and YouTube can mute VODs or issue strikes for copyrighted songs, and Spotify's terms don't allow broadcasting its music. Royalty-free or DMCA-safe tracks in the `music/` folder avoid that.

---

## Development (VS Code + GitHub)
- **Run:** press **F5** in VS Code (uses `.vscode/launch.json`). Breakpoints work in `credits_server.py`.
- **Test without OBS or Spotify:** `http://127.0.0.1:8888/credits?preview=1` (Space restarts). Add `&debug=1` to see errors.
- **Automated tests:** Terminal → Run Task → **Run tests**, or `python -m unittest discover -s tests -v`. GitHub runs them on every push (`.github/workflows/tests.yml`).
- **Never commit `settings.json`.** It holds your Spotify login. `.gitignore` already blocks it, plus your images and music.
- Working on something risky? Make a branch (bottom-left branch name in VS Code → Create new branch), test it, then merge.
