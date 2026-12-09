# MP3 Name Fixer

A reusable tool + library created on Desktop that scans any drive or folder for `.mp3` files, lets you choose which filename fixes to apply, previews every change with collision detection, and renames safely.

---

## 1. What We Did (All Rules & Logic)

When cleaning up `/Volumes/NO NAME`, we solved several subtle problems so songs wouldn't get mangled:

1. **Skip system/hidden files**
   - Skips macOS AppleDouble files (`._*`) and system folders (`.Spotlight-V100`, `.Trashes`, `.fseventsd`, `System Volume Information`, `$RECYCLE.BIN`).
2. **Remove Spotify Downloader Prefixes**
   - `spotifydown.com - <Name>.mp3` → `<Name>.mp3`
   - `SpotiDown.App - <Name>.mp3` → `<Name>.mp3`
   - `spotidownloader.com - <Name>.mp3` / `SpotiDownloader.com - <Name>.mp3` → `<Name>.mp3`
   - `[SPOTDOWNLOADER.COM] <Name>.mp3` → `<Name>.mp3`
3. **Remove Spotify Downloader Suffixes**
   - `<Name>_spotdown.org.mp3` (also handles `<Name>_spotdown.org_boosted.mp3` → `<Name>_boosted.mp3`)
   - `<Name>_SpotiDost.mp3`
   - `<Name> - Spotimate.app.mp3` (also before `- Copy (2)`)
   - `<Name> (SPOTISAVER).mp3`
4. **Smart `<Singer> - <Song>` → `<Song> - <Singer>` Swapping**
   - **Why ID3 tags matter:** Some folders use `<Singer> - <Song>` (like `Billie Eilish - BIRDS OF A FEATHER.mp3`), while others already use `<Song> - <Singer>` (like `At Peace - Karan Aujla.mp3` or `Balenci - Shubh - Copy (2).mp3`), or `<Song> - Acoustic.mp3`.
   - The scanner reads ID3 `TPE1` (artist) and `TIT2` (title) tags first (via a fast header reader with `mutagen` fallback) to determine whether the left side is the singer or the song:
     - **Singer first** → swapped to `<Song> - <Singer>`.
     - **Song first** (or version suffix like `Acoustic`, `Slowed`, `Remix`, `Cover`, `From "..."`) → left unswapped.
     - **Missing ID3 tags** → flagged as `unknown` so the user decides whether to swap or skip.
   - **Multi-dash titles:** Splits on the **first** `" - "` only (`Singer - Song - Remix` → `Song - Remix - Singer`), and preserves trailing `- Copy (N)` / `_boosted` markers.
5. **FAT32 / exFAT / APFS Safety**
   - Checks all target filenames **case-insensitively** within each folder before renaming anything to catch collisions.
   - Uses a temporary name for case-only renames and never overwrites an existing file.

---

## 2. How to Run It

### Option A: Visual Web UI (Browser)
Double-click **`Launch Web UI.command`** (or run `python3 web_ui.py` in Terminal):
1. Pick any mounted drive from the dropdown (or paste a custom folder path).
2. Click **Scan Full Drive**.
3. Toggle which fixes you want (prefixes, suffixes, swap Singer-Song, unknown dashes) and filter folders if needed.
4. Review the preview table (uncheck any individual file you want to skip) and click **Apply Selected Fixes**.

### Option B: Interactive Terminal CLI
```bash
cd ~/Desktop/MP3-Name-Fixer
python3 cli.py
```
Follow the prompts to choose a drive, review the per-folder scan summary, toggle fix options, preview changes, and confirm.

---

## 3. How to Put This in Your App

You can integrate `MP3-Name-Fixer` into your own app in two ways:

### Method 1: Python Import (`mp3_fixer.py`)
```python
from mp3_fixer import FixOptions, list_drives, scan_drive, build_plan, apply_plan

drives = list_drives()
scan = scan_drive("/Volumes/NO NAME", read_id3=True)

options = FixOptions(
    remove_prefixes=True,
    remove_suffixes=True,
    swap_singer_song=True,
    swap_unknown_dash=False,
    folders=None,  # or ["English songs", "tc"]
)
plan = build_plan(scan, options)

# Preview plan["changes"] in your UI, then apply:
result = apply_plan(plan, skip_collisions=True)
```

### Method 2: Subprocess + JSON API (`cli.py` for Flutter, Swift, Node/Electron)
Call `cli.py` with `--json` from any language and parse stdout:

```bash
# 1. List mounted drives
python3 cli.py --list-drives --json

# 2. Scan a drive and preview fixes (dry run)
python3 cli.py --drive "/Volumes/NO NAME" --scan --json

# 3. Apply fixes with custom options
python3 cli.py --drive "/Volumes/NO NAME" --apply --json \
  --folders "English songs" tc
```

Available flags:
- `--no-prefixes` — keep downloader prefixes
- `--no-suffixes` — keep downloader suffixes
- `--no-swap` — disable `<Singer> - <Song>` swapping
- `--swap-unknown` — also swap `" - "` files that lack ID3 tags
- `--no-id3` — skip ID3 tag reading for faster filename-only scans
- `--folders ...` — limit fixes to specific folder names

### Files Included
- `mp3_fixer.py` — Core scanning, ID3 classification, collision checking, and rename engine
- `cli.py` — Interactive terminal runner + `--json` app integration CLI
- `web_ui.py` — Local browser GUI (`http://127.0.0.1:<port>`)
- `Launch Web UI.command` — macOS double-clickable launcher for the Web UI
- `test_mp3_fixer.py` — Automated test suite verifying all rules
