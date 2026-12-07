# PocketMedia Studio

Native **macOS** and **Windows 11** media converter and downloader built for **YP3 MP3/MP4 players** (`128×160` MJPEG AVI), **360p–4K 60 FPS MP4** videos, **MP3 / M4A / WAV** audio, **YouTube** search, and **Spotify / YouTube Playlist → ZIP** downloads.

## Downloads

- **macOS (Apple Silicon / macOS 14+):** [Download PocketMedia-Studio-macOS.app.zip](https://github.com/CODERX-Hacker/pocketmedia-studio/raw/main/build/PocketMedia-Studio-macOS.app.zip)
- **Windows 11:** [Download PocketMedia-Studio-Windows11.zip](https://github.com/CODERX-Hacker/pocketmedia-studio/raw/main/build/PocketMedia-Studio-Windows11.zip)
- **Website:** https://coderx-hacker.github.io/pocketmedia-studio/

## Features

- **From Computer:** Drag & drop videos or folders (`MP4`, `MOV`, `MKV`, `AVI`, `WebM`, `M4V`, `FLV`, `WMV`, `TS`, `3GP`, `MPG`, etc.) and batch convert.
- **YP3 Hardware Profile:** `ffmpeg -i <input> -vf "transpose=1" -sws_flags lanczos+accurate_rnd+full_chroma_int -vcodec mjpeg -q:v 1 -qmin 1 -qmax 1 -s 128x160 -r 20 -acodec pcm_s16le -ar 22050 <name>_yp3.avi`
- **All Resolutions & Audio:** `360p`, `480p`, `720p HD`, `1080p Full HD`, `4K UHD (2160p)`, `Original MP4` (`30/60 FPS`), and `MP3 / M4A / WAV` (`96–320 kbps`).
- **YouTube & Spotify Tabs:** Separate tabs with **All / Artist / Videos / Playlist** filters, **100+ results** with **Load More (+100)**, in-app **Preview** at original resolution, and **Download All as ZIP** for playlists.
- **Side Downloads Queue:** Queue multiple downloads across searches and track progress in real time.

See [USER_GUIDE.md](USER_GUIDE.md) for full setup and usage instructions.
