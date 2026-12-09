# PocketMedia Studio — Quick Start & Launch Guide

PocketMedia Studio is a native desktop media converter and downloader for **macOS** and **Windows 11**, built for **YP3 MP3/MP4 players** (`128×160` MJPEG AVI) as well as **360p–4K MP4 (30/60 FPS)** and **MP3 / M4A / WAV** audio.

---

## Installation

### macOS
1. Open `build/PocketMedia Studio.app` (or drag it into `/Applications`).
2. Requires `ffmpeg`, `ffprobe`, and `yt-dlp` (already detected automatically from Homebrew / Python user bins).

### Windows 11
1. Unzip `PocketMedia-Studio-Windows11.zip`.
2. **First-time setup:** Double-click `Install & Launch (Windows 11).bat` to install Python, FFmpeg, `yt-dlp`, and Pillow via `winget`, create your Desktop shortcut, and launch the app.
3. **Every time after:** Double-click the **PocketMedia Studio** Desktop shortcut or `PocketMedia Studio.vbs` (launches with no terminal window).
4. **Optional standalone `.exe`:** Run `build_windows.bat` on Windows 11 to generate `dist\PocketMedia Studio.exe`.

---

## Features & Tabs

### 1. From Computer
- Drag & drop videos or folders (`.mp4`, `.mov`, `.mkv`, `.avi`, `.webm`, `.m4v`, `.flv`, `.wmv`, `.ts`, `.3gp`, `.mpg`, etc.) or use **Add Videos…** / **Add Folder…**.
- Pick your target preset:
  - **YP3 (128×160 AVI):** Exact hardware profile (`transpose=1`, `mjpeg`, `q:v 1`, `128×160`, `20 fps`, `pcm_s16le`, `22050 Hz`). Choose **Enhanced Detail** for Lanczos scaling and gentle sharpening.
  - **MP4 Video:** `360p`, `480p`, `720p HD`, `1080p Full HD`, `4K UHD (2160p)`, or `Original`, with `Original / 30 / 60 FPS`, quality, and rotation controls.
  - **Audio Only:** `MP3`, `M4A (AAC)`, or `WAV`, with `96–320 kbps` bitrate selection.
- Click the **Preview** button on any video to watch it at original resolution with full playback controls.
- Open **Options** on any queued video to set that video’s output name, format, quality, and clip range. Choose the full video, a start-to-end range, a start time through the end, or the beginning through an end time. Enter minutes and seconds (seconds must be 0–59); trimmed files get a `_clip` filename suffix. Up to 10 conversions can run at once.

### MP4 Repair & MP3 Name Fixer
- Use **MP4 Repair** to remux MKV or mislabeled files into MP4 without re-encoding. If the streams are incompatible with MP4, use the regular MP4 conversion presets to re-encode.
- Use **MP3 Name Fixer** to scan a drive, review downloader-label removals and singer/title filename order, check conflicts, then apply chosen changes. The full guide is bundled with the app.

### 2. YouTube
- Use the **Filter** bar (**All**, **Artist**, **Videos**, **Playlist**) to search for videos, songs, artists, or playlists.
- Returns up to **100** results per batch, with a **Load More (+100)** button at the bottom to keep loading more results.
- Paste any **YouTube Playlist URL** (or click **Open Playlist** on a playlist search result) and click **Download All as ZIP** to save all tracks in `<Playlist Name>.zip`.
- Click **Preview** to watch before downloading, or **Download** to choose exact format, FPS, and audio bitrate.

### 3. Spotify
- Paste a public **Spotify playlist link** (`https://open.spotify.com/playlist/...`) and choose **Download Playlist ZIP** to download its tracks in playlist order into `<Playlist Name>.zip`.
- This tab loads public Spotify playlists only.

### 4. Side Downloads Bar
- Keep adding downloads across searches while the right-hand **Downloads** bar downloads, converts, and reveals finished files in Finder / Explorer.
