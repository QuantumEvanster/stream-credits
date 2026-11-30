# Stream Credits

Hey all, I saw this format in a Los Pollos meme and thought it would be cool to have in a stream, but there was nothing like it anywhere online. So here it is!

Movie-style outro for OBS: your main screen slides down, the credits ride down with it, photos travel next to the text, a title card stops in the middle, and your song starts at the exact second you pick. Follower and sub names can fill in from StreamElements.

<img width="800" alt="Screenshot 2026-11-27 194047" src="https://github.com/user-attachments/assets/729c5342-6cad-4728-a314-e2e96d0ac4bc" />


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
5. In the panel's OBS section, pick your **Main screen** (any scene, like `Main` or `Full Cam`) and click **Fix OBS setup**. It adds that scene to `Outro`, fits it and the credits to your canvas, puts the credits on top, and ticks the browser source settings for you. You can switch main screens any time from the same dropdown, and presets remember which one you picked.
6. Spotify plays through your PC, so make sure OBS is capturing it (Desktop Audio, or an Application Audio Capture source for Spotify).

## 5. Roll it
Any of these work, because the credits start the moment the `Outro` scene goes live:
- The **Roll credits** button in the panel
- A **Stream Deck** button: add the **OBS Studio → Scene** action and pick `Outro`
- An OBS hotkey for switching to `Outro`

Before you go live, click **Pre-stream check** at the top of the panel. It checks the song, Spotify, the credits, StreamElements and your OBS scene, and tells you what to fix.

**Tip:** add the panel as a dock inside OBS: **Docks → Custom Browser Docks**, name `Credits`, URL `http://127.0.0.1:8888/panel`.

---

## Picking the song and the needle drop
- Search, click a song, then drag the **Needle drop** slider (or type `1:42`).
- **Test from needle drop** plays it on Spotify from that second. Use **−5s / +5s** to fine-tune.
- Spotify is muted while it jumps to your second, then fades back in, so nobody hears the intro.
- **Song starts at / Needle drop at:** set both times. The song plays from **Song starts at** while the screen holds still (the build-up), and the screen starts sliding right on the **Needle drop**. The bar shows the build-up. Set both to the same time to skip the build-up. Use **−5s to +5s** to move the drop; the song start stays put.
- **Stop the music when credits finish** fades and stops it at the end.

## Editing the credits
```
Directed by: Placeholder          <- first section (rolls in first)
Music by: Kanye

## Cast                    <- new section with a heading
images: me.jpg, squad.png  <- photos that ride down with this section
The Streamer: Placeholder

title: Placeholder: The Stream    <- final card, stops in the middle
```
Click **Save text**, then **Preview below** to watch it without OBS. **Preview with music** plays your song too, so you can check the timing.

## Names from StreamElements
Write `auto: follows` (or `subs`, `gifts`, `cheers`, `tips`, `raids`, `redemptions`, or a few of them with commas) and each name gets its own line when the credits roll:
```
## Thanks for the follow
auto: follows

## Subs and gifts
auto: subs, gifts
```
While you're live it lists everyone since the stream started. Offline (like when testing), it uses the last few hours.

To connect it, paste your StreamElements JWT in the panel under **Auto credits**. Find it on the StreamElements dashboard: click your avatar (top right), pick your channel, and copy the JWT. Treat it like a password. It stays in `settings.json` on your PC.

## Presets
Save the song, needle drop, credits text and photo layout together under a name, like "Chill stream" or "Game night". Load one with one click before you go live.

## Placing photos
Panel → **Photo layout**: drag a photo to move it, scroll on it to resize, Shift+scroll to tilt, double-click to reset. It saves by itself.

## Tuning (panel → Look and timing)
- **Credits style**: Classic black (default) or Purple glow. **Accent color** changes the purple glow, headings and photo frames.
- **Credits speed**: 95 is close to the clip. Higher is faster.
- **Main screen slide**: 0 keeps the screen glued under the credits (like the clip). Put a number to make it slide off faster.
- **Title hold / Fade out / Text size**: what they say.

## While it rolls
The panel's top bar shows what's happening, like "Credits rolling, 0:24 left". **Cancel roll** fades to black, stops the music, puts your main screen back and switches OBS to your main screen's scene. It works even if you started the roll from a Stream Deck.

## Auto credits from Streamlabs
If you use Streamlabs instead of (or as well as) StreamElements:
1. On streamlabs.com go to **Dashboard → Settings → API Settings → API Tokens** and copy **Your Socket API Token**.
2. Paste it in the panel's **Auto credits** tab. The tag next to it should say **listening**.
3. Click **Test auto credits** to see the names that would show right now.

Streamlabs only sends names live, so **keep Stream Credits running for your whole stream**. Names from while it was closed are missed. They're saved in `streamlabs_events.json` (last 48 hours, never uploaded).

## Ending the outro
- **Outro ends at** (Main tab, under the needle drop): the song time when the screen fades to black and the music stops. Leave it empty to end when the credits finish. The striped part of the song timeline is what gets cut.
- **End image** (Look and timing tab): a picture from the `images` folder that slides in after the credits and stays until the outro ends.

## Undo and backups
- **Undo credits:** every save keeps the version it replaced (the last 10). Pick one next to **Save text** and click **Restore this version**.
- **Back up my setup** (in Presets) downloads your presets, credits and settings as a file. **Restore from a backup** loads one, on this PC or a new one. Backups never include your Spotify login, StreamElements JWT or OBS password, and photos and music stay in their folders.

## Troubleshooting
- **Nothing moves in OBS**: open `http://127.0.0.1:8888/credits?debug=1` as the browser source URL to see error messages on screen.
- **Main screen stuck at the bottom**: it goes back by itself after the fade. If it doesn't, panel → **Put main screen back**.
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
