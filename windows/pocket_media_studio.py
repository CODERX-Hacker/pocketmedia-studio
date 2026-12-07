import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

try:
    from PIL import Image, ImageTk
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

VIDEO_EXTENSIONS = {
    ".mp4", ".m4v", ".mov", ".mkv", ".avi", ".webm", ".flv", ".wmv",
    ".ts", ".mts", ".m2ts", ".3gp", ".3g2", ".ogv", ".mpg", ".mpeg",
    ".vob", ".divx", ".asf", ".rm", ".rmvb"
}

PRESETS = [
    "YP3 (128x160 AVI)",
    "360p (MP4)",
    "480p (MP4)",
    "720p HD (MP4)",
    "1080p Full HD (MP4)",
    "4K UHD (2160p MP4)",
    "Original (MP4)",
    "Audio Only (MP3)",
    "Audio Only (M4A/AAC)",
    "Audio Only (WAV)",
]

BITRATES = ["96k", "128k", "192k", "256k", "320k"]
FPS_OPTIONS = ["Original FPS", "30 FPS", "60 FPS"]
FILTER_OPTIONS = ["All", "Artist", "Videos", "Playlist"]


def sanitize_filename(name: str, fallback: str = "media") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", name).strip()
    return cleaned[:80] if cleaned else fallback


def find_bin(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    local = Path.cwd() / (f"{name}.exe" if os.name == "nt" else name)
    if local.exists():
        return str(local)
    return None


def preset_suffix_and_ext(preset: str) -> tuple[str, str]:
    mapping = {
        "YP3 (128x160 AVI)": ("_yp3", "avi"),
        "360p (MP4)": ("_360p", "mp4"),
        "480p (MP4)": ("_480p", "mp4"),
        "720p HD (MP4)": ("_720p", "mp4"),
        "1080p Full HD (MP4)": ("_1080p", "mp4"),
        "4K UHD (2160p MP4)": ("_4K", "mp4"),
        "Original (MP4)": ("_converted", "mp4"),
        "Audio Only (MP3)": ("", "mp3"),
        "Audio Only (M4A/AAC)": ("", "m4a"),
        "Audio Only (WAV)": ("", "wav"),
    }
    return mapping.get(preset, ("_yp3", "avi"))


def build_ffmpeg_args(
    ffmpeg_bin: str,
    input_path: str,
    output_path: str,
    preset: str,
    bitrate: str,
    fps: str = "Original FPS",
) -> list[str]:
    args = [ffmpeg_bin, "-y", "-i", input_path]
    if preset == "YP3 (128x160 AVI)":
        args += [
            "-vf", "transpose=1",
            "-sws_flags", "lanczos+accurate_rnd+full_chroma_int",
            "-vcodec", "mjpeg",
            "-q:v", "1",
            "-qmin", "1",
            "-qmax", "1",
            "-s", "128x160",
            "-r", "20",
            "-acodec", "pcm_s16le",
            "-ar", "22050",
        ]
    elif preset == "Audio Only (MP3)":
        args += ["-vn", "-c:a", "libmp3lame", "-b:a", bitrate]
    elif preset == "Audio Only (M4A/AAC)":
        args += ["-vn", "-c:a", "aac", "-b:a", bitrate]
    elif preset == "Audio Only (WAV)":
        args += ["-vn", "-c:a", "pcm_s16le", "-ar", "44100"]
    else:
        heights = {
            "360p (MP4)": 360,
            "480p (MP4)": 480,
            "720p HD (MP4)": 720,
            "1080p Full HD (MP4)": 1080,
            "4K UHD (2160p MP4)": 2160,
        }
        if preset in heights:
            args += ["-vf", f"scale=-2:{heights[preset]}"]
        if fps == "30 FPS":
            args += ["-r", "30"]
        elif fps == "60 FPS":
            args += ["-r", "60"]
        args += [
            "-sws_flags", "lanczos+accurate_rnd+full_chroma_int",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", bitrate,
            "-movflags", "+faststart",
        ]
    args.append(output_path)
    return args


def subprocess_flags() -> int:
    if os.name == "nt":
        return subprocess.CREATE_NO_WINDOW
    return 0


class PocketMediaStudioApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("PocketMedia Studio")
        self.root.geometry("1180x740")
        self.root.minsize(960, 620)
        self._apply_window_icon()

        self.ffmpeg_bin = find_bin("ffmpeg")
        self.ffplay_bin = find_bin("ffplay")
        self.ytdlp_bin = find_bin("yt-dlp")

        self.preset_var = tk.StringVar(value=PRESETS[0])
        self.bitrate_var = tk.StringVar(value="192k")
        self.fps_var = tk.StringVar(value=FPS_OPTIONS[0])
        self.output_dir_var = tk.StringVar(value=str(Path.home() / "Downloads" / "PocketMedia"))

        self.local_files: list[Path] = []
        self.thumb_cache: dict[str, object] = {}
        self.download_executor = ThreadPoolExecutor(max_workers=2)

        # Separate state for YouTube & Spotify tabs
        self.yt_query_var = tk.StringVar()
        self.yt_filter_var = tk.StringVar(value="All")
        self.yt_results: list[dict] = []
        self.yt_playlist_title: str | None = None
        self.yt_end = 100

        self.sp_query_var = tk.StringVar()
        self.sp_filter_var = tk.StringVar(value="All")
        self.sp_results: list[dict] = []
        self.sp_playlist_title: str | None = None
        self.sp_end = 100

        self._build_ui()
        self.root.after(250, self._maybe_show_startup_guide)

    def _resource_path(self, name: str) -> Path:
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        return base / name

    def _apply_window_icon(self):
        try:
            ico = self._resource_path("app_icon.ico")
            if os.name == "nt" and ico.exists():
                self.root.iconbitmap(str(ico))
            png = self._resource_path("logo.png")
            if HAS_PIL and png.exists():
                self._tk_logo = ImageTk.PhotoImage(Image.open(png).resize((38, 38)))
                self.root.iconphoto(True, self._tk_logo)
        except Exception:
            pass

    def _config_file(self) -> Path:
        return Path.home() / ".pocketmedia_studio.json"

    def _maybe_show_startup_guide(self):
        cfg_path = self._config_file()
        if cfg_path.exists():
            try:
                data = json.loads(cfg_path.read_text(encoding="utf-8"))
                if data.get("hide_guide"):
                    return
            except Exception:
                pass
        self.show_guide_dialog()

    def show_guide_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("PocketMedia Studio — Quick Start Guide")
        win.geometry("600x470")
        win.transient(self.root)

        frame = ttk.Frame(win, padding=18)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frame, text="Welcome to PocketMedia Studio", font=("Segoe UI", 15, "bold")).pack(anchor=tk.W)
        ttk.Label(frame, text="Quick Start Guide for YP3, HD/4K Video & Playlist Downloads").pack(anchor=tk.W, pady=(2, 10))

        steps = [
            ("1. From Computer", "Add video files or folders (MP4, MOV, MKV, AVI, WebM, etc.). Choose YP3 (128x160 AVI), 360p-4K MP4, 30/60 FPS, or MP3/M4A/WAV, preview locally, and batch convert."),
            ("2. YouTube Tab", "Search YouTube with All / Artist / Videos / Playlist filters (100+ results with Load More), preview before downloading, or paste a YouTube playlist URL to export all songs into a .zip."),
            ("3. Spotify Tab", "Paste any public Spotify playlist or album URL to download all tracks into a named .zip archive, or search with All / Artist / Videos / Playlist filters."),
            ("4. Format Picker & Downloads Bar", "Press Download on any search result to pick YP3, 360p-4K, 60 FPS, or Audio-Only bitrates (96-320 kbps), and monitor progress in the right-hand Downloads bar."),
        ]
        for title, desc in steps:
            box = ttk.LabelFrame(frame, text=title, padding=8)
            box.pack(fill=tk.X, pady=4)
            ttk.Label(box, text=desc, wraplength=540, justify=tk.LEFT).pack(anchor=tk.W)

        bottom = ttk.Frame(frame)
        bottom.pack(fill=tk.X, pady=(12, 0))
        hide_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(bottom, text="Don't show automatically on startup", variable=hide_var).pack(side=tk.LEFT)

        def close_guide():
            try:
                self._config_file().write_text(json.dumps({"hide_guide": bool(hide_var.get())}), encoding="utf-8")
            except Exception:
                pass
            win.destroy()

        ttk.Button(bottom, text="Get Started", command=close_guide).pack(side=tk.RIGHT)

    def _build_ui(self):
        header = ttk.Frame(self.root, padding=(14, 10))
        header.pack(fill=tk.X)

        if hasattr(self, "_tk_logo"):
            ttk.Label(header, image=self._tk_logo).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Label(header, text="PocketMedia Studio", font=("Segoe UI", 16, "bold")).pack(side=tk.LEFT)

        right_hdr = ttk.Frame(header)
        right_hdr.pack(side=tk.RIGHT)
        ttk.Button(right_hdr, text="Quick Start Guide", command=self.show_guide_dialog).pack(side=tk.LEFT, padx=(0, 10))
        status_txt = f"FFmpeg: {'Ready' if self.ffmpeg_bin else 'Missing'} | yt-dlp: {'Ready' if self.ytdlp_bin else 'Missing'}"
        ttk.Label(right_hdr, text=status_txt).pack(side=tk.LEFT)

        preset_bar = ttk.Frame(self.root, padding=(14, 6))
        preset_bar.pack(fill=tk.X)

        ttk.Label(preset_bar, text="Format:").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Combobox(preset_bar, textvariable=self.preset_var, values=PRESETS, state="readonly", width=22).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(preset_bar, text="FPS:").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Combobox(preset_bar, textvariable=self.fps_var, values=FPS_OPTIONS, state="readonly", width=12).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(preset_bar, text="Audio Bitrate:").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Combobox(preset_bar, textvariable=self.bitrate_var, values=BITRATES, state="readonly", width=8).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(preset_bar, text="Output Folder:").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Entry(preset_bar, textvariable=self.output_dir_var, width=32).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(preset_bar, text="Browse...", command=self.choose_output_dir).pack(side=tk.LEFT)

        # Main workspace: 3 separate tabs on left + Downloads bar on right
        main_paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main_paned.pack(fill=tk.BOTH, expand=True, padx=12, pady=8)

        left_pane = ttk.Frame(main_paned)
        right_pane = ttk.Frame(main_paned, width=300)
        main_paned.add(left_pane, weight=4)
        main_paned.add(right_pane, weight=1)

        self.notebook = ttk.Notebook(left_pane)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self.local_tab = ttk.Frame(self.notebook)
        self.yt_tab = ttk.Frame(self.notebook)
        self.sp_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.local_tab, text="From Computer")
        self.notebook.add(self.yt_tab, text="YouTube")
        self.notebook.add(self.sp_tab, text="Spotify")

        self._build_local_tab()
        self.yt_widgets = self._build_online_tab(
            self.yt_tab, platform="youtube", query_var=self.yt_query_var, filter_var=self.yt_filter_var
        )
        self.sp_widgets = self._build_online_tab(
            self.sp_tab, platform="spotify", query_var=self.sp_query_var, filter_var=self.sp_filter_var
        )

        # Persistent Right-hand Downloads Sidebar
        hdr = ttk.Frame(right_pane, padding=(6, 4))
        hdr.pack(fill=tk.X)
        ttk.Label(hdr, text="Downloads Queue", font=("Segoe UI", 11, "bold")).pack(side=tk.LEFT)
        ttk.Button(hdr, text="Clear Done", command=self.clear_done_queue).pack(side=tk.RIGHT)

        self.queue_tree = ttk.Treeview(right_pane, columns=("item", "state"), show="headings")
        self.queue_tree.heading("item", text="Title")
        self.queue_tree.heading("state", text="Status")
        self.queue_tree.column("item", width=175)
        self.queue_tree.column("state", width=110)
        self.queue_tree.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 6))

    def _build_local_tab(self):
        bar = ttk.Frame(self.local_tab, padding=8)
        bar.pack(fill=tk.X)
        ttk.Button(bar, text="Add Videos...", command=self.add_local_videos).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(bar, text="Add Folder...", command=self.add_local_folder).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(bar, text="Preview Selected", command=self.preview_selected_local).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(bar, text="Clear List", command=self.clear_local).pack(side=tk.LEFT)
        ttk.Button(bar, text="Convert All", command=self.convert_local_all).pack(side=tk.RIGHT)

        cols = ("file", "output", "status")
        self.local_tree = ttk.Treeview(self.local_tab, columns=cols, show="headings")
        self.local_tree.heading("file", text="Source File")
        self.local_tree.heading("output", text="Output File")
        self.local_tree.heading("status", text="Status")
        self.local_tree.column("file", width=320)
        self.local_tree.column("output", width=320)
        self.local_tree.column("status", width=140)
        self.local_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

    def _build_online_tab(self, parent: ttk.Frame, platform: str, query_var: tk.StringVar, filter_var: tk.StringVar) -> dict:
        top = ttk.Frame(parent, padding=8)
        top.pack(fill=tk.X)

        ttk.Label(top, text="Filter:").pack(side=tk.LEFT, padx=(0, 4))
        ttk.Combobox(top, textvariable=filter_var, values=FILTER_OPTIONS, state="readonly", width=10).pack(side=tk.LEFT, padx=(0, 8))

        entry = ttk.Entry(top, textvariable=query_var)
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        entry.bind("<Return>", lambda _e: self.perform_search(platform))
        ttk.Button(top, text="Search / Load", command=lambda: self.perform_search(platform)).pack(side=tk.LEFT, padx=(0, 8))

        zip_btn = ttk.Button(top, text="Download Playlist ZIP", command=lambda: self.download_playlist_zip(platform), state=tk.DISABLED)
        zip_btn.pack(side=tk.LEFT)

        cols = ("title", "artist", "duration")
        tree = ttk.Treeview(parent, columns=cols, show="tree headings")
        tree.heading("#0", text="Thumb")
        tree.heading("title", text="Title")
        tree.heading("artist", text="Channel / Artist")
        tree.heading("duration", text="Duration")
        tree.column("#0", width=96, stretch=False)
        tree.column("title", width=340)
        tree.column("artist", width=150)
        tree.column("duration", width=70)
        tree.pack(fill=tk.BOTH, expand=True, padx=8)

        action_bar = ttk.Frame(parent, padding=8)
        action_bar.pack(fill=tk.X)
        ttk.Button(action_bar, text="Preview Selected", command=lambda: self.preview_selected_online(platform)).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(action_bar, text="Download Selected...", command=lambda: self.prompt_download_selected(platform)).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(action_bar, text="Open Selected Playlist", command=lambda: self.open_selected_playlist(platform)).pack(side=tk.LEFT, padx=(0, 8))
        load_more_btn = ttk.Button(action_bar, text="Load More (+100)", command=lambda: self.load_more(platform), state=tk.DISABLED)
        load_more_btn.pack(side=tk.RIGHT)
        count_lbl = ttk.Label(action_bar, text="0 results")
        count_lbl.pack(side=tk.RIGHT, padx=(0, 10))

        return {"tree": tree, "zip_btn": zip_btn, "load_more_btn": load_more_btn, "count_lbl": count_lbl}

    def clear_done_queue(self):
        for iid in list(self.queue_tree.get_children()):
            if self.queue_tree.set(iid, "state") == "Done":
                self.queue_tree.delete(iid)

    def choose_output_dir(self):
        chosen = filedialog.askdirectory(title="Select Output Folder")
        if chosen:
            self.output_dir_var.set(chosen)

    def add_local_videos(self):
        paths = filedialog.askopenfilenames(
            title="Select Videos",
            filetypes=[("Video Files", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v *.flv *.wmv *.ts *.3gp *.mpg *.mpeg"), ("All Files", "*.*")],
        )
        for p in paths:
            self._append_local_file(Path(p))

    def add_local_folder(self):
        folder = filedialog.askdirectory(title="Select Folder of Videos")
        if not folder:
            return
        for root_dir, _, files in os.walk(folder):
            for name in sorted(files):
                p = Path(root_dir) / name
                if p.suffix.lower() in VIDEO_EXTENSIONS:
                    self._append_local_file(p)

    def _append_local_file(self, path: Path):
        if path in self.local_files:
            return
        self.local_files.append(path)
        suffix, ext = preset_suffix_and_ext(self.preset_var.get())
        out_name = f"{path.stem}{suffix}.{ext}"
        self.local_tree.insert("", tk.END, iid=str(path), values=(path.name, out_name, "Pending"))

    def clear_local(self):
        self.local_files.clear()
        for item in self.local_tree.get_children():
            self.local_tree.delete(item)

    def preview_selected_local(self):
        sel = self.local_tree.selection()
        if not sel:
            return
        path = sel[0]
        if self.ffplay_bin:
            subprocess.Popen([self.ffplay_bin, "-autoexit", path], creationflags=subprocess_flags())
        elif os.name == "nt":
            os.startfile(path)

    def convert_local_all(self):
        if not self.ffmpeg_bin:
            messagebox.showerror("FFmpeg Missing", "ffmpeg.exe was not found in PATH.")
            return
        out_dir = Path(self.output_dir_var.get())
        out_dir.mkdir(parents=True, exist_ok=True)
        preset = self.preset_var.get()
        bitrate = self.bitrate_var.get()
        fps = self.fps_var.get()
        suffix, ext = preset_suffix_and_ext(preset)

        for path in list(self.local_files):
            out_path = out_dir / f"{path.stem}{suffix}.{ext}"
            self.local_tree.set(str(path), "status", "Converting...")

            def worker(src=path, dst=out_path):
                args = build_ffmpeg_args(self.ffmpeg_bin, str(src), str(dst), preset, bitrate, fps)
                proc = subprocess.run(args, capture_output=True, creationflags=subprocess_flags())
                status = "Done" if proc.returncode == 0 else "Failed"
                self.root.after(0, lambda: self.local_tree.set(str(src), "status", status))

            self.download_executor.submit(worker)

    def perform_search(self, platform: str):
        query = (self.yt_query_var if platform == "youtube" else self.sp_query_var).get().strip()
        if not query:
            return
        flt = (self.yt_filter_var if platform == "youtube" else self.sp_filter_var).get()
        widgets = self.yt_widgets if platform == "youtube" else self.sp_widgets
        tree = widgets["tree"]

        for item in tree.get_children():
            tree.delete(item)
        if platform == "youtube":
            self.yt_results.clear()
            self.yt_playlist_title = None
            self.yt_end = 100
        else:
            self.sp_results.clear()
            self.sp_playlist_title = None
            self.sp_end = 100

        widgets["zip_btn"].config(state=tk.DISABLED)
        widgets["load_more_btn"].config(state=tk.DISABLED)
        widgets["count_lbl"].config(text="Searching...")

        def task():
            try:
                pl_title = None
                if "open.spotify.com/" in query.lower() or query.lower().startswith("spotify:"):
                    pl_title, items = self._fetch_spotify_playlist(query)
                elif ("youtube.com/" in query.lower() or "youtu.be/" in query.lower()) and "list=" in query.lower():
                    pl_title, items = self._ytdlp_dump(query)
                elif platform == "spotify":
                    if flt == "Playlist":
                        items = self._search_deezer_playlists(query, index=0)
                        if not items and self.ytdlp_bin:
                            _, items = self._ytdlp_search_page(query, "Playlist", 1, 100)
                    elif flt == "Videos" and self.ytdlp_bin:
                        _, items = self._ytdlp_search_page(f"{query} official music video", "Videos", 1, 100)
                    else:
                        dq = f'artist:"{query}"' if flt == "Artist" else query
                        items = self._search_deezer_tracks(dq, index=0)
                        if not items:
                            items = self._search_itunes_music(query)
                        if not items and self.ytdlp_bin:
                            _, items = self._ytdlp_search_page(query, flt, 1, 100)
                else:
                    _, items = self._ytdlp_search_page(query, flt, 1, 100)

                self.root.after(0, lambda: self._populate_results(platform, pl_title, items, append=False))
            except Exception as exc:
                self.root.after(0, lambda: messagebox.showerror("Search Error", str(exc)))

        threading.Thread(target=task, daemon=True).start()

    def load_more(self, platform: str):
        query = (self.yt_query_var if platform == "youtube" else self.sp_query_var).get().strip()
        if not query or not self.ytdlp_bin:
            return
        flt = (self.yt_filter_var if platform == "youtube" else self.sp_filter_var).get()
        start = (self.yt_end if platform == "youtube" else self.sp_end) + 1
        end = start + 99
        if platform == "youtube":
            self.yt_end = end
        else:
            self.sp_end = end

        def task():
            try:
                if platform == "spotify" and flt != "Videos":
                    if flt == "Playlist":
                        items = self._search_deezer_playlists(query, index=start - 1)
                    else:
                        dq = f'artist:"{query}"' if flt == "Artist" else query
                        items = self._search_deezer_tracks(dq, index=start - 1)
                else:
                    _, items = self._ytdlp_search_page(query, flt, start, end)
                self.root.after(0, lambda: self._populate_results(platform, None, items, append=True))
            except Exception:
                pass

        threading.Thread(target=task, daemon=True).start()

    def _populate_results(self, platform: str, playlist_title: str | None, items: list[dict], append: bool):
        widgets = self.yt_widgets if platform == "youtube" else self.sp_widgets
        tree = widgets["tree"]
        store = self.yt_results if platform == "youtube" else self.sp_results

        if not append:
            if platform == "youtube":
                self.yt_playlist_title = playlist_title
            else:
                self.sp_playlist_title = playlist_title
            store.clear()

        existing_ids = {x["id"] for x in store}
        for item in items:
            if item["id"] in existing_ids:
                continue
            idx = len(store)
            store.append(item)
            iid = f"{platform}_{idx}"
            dur = "PLAYLIST" if item.get("is_playlist") else item.get("duration_str", "--:--")
            tree.insert("", tk.END, iid=iid, text="", values=(item["title"], item["channel"], dur))
            if HAS_PIL and item.get("thumb"):
                threading.Thread(target=self._load_thumb, args=(tree, iid, item["thumb"]), daemon=True).start()

        if (self.yt_playlist_title if platform == "youtube" else self.sp_playlist_title) and store:
            widgets["zip_btn"].config(state=tk.NORMAL)
        widgets["load_more_btn"].config(state=tk.NORMAL if store and not playlist_title else tk.DISABLED)
        widgets["count_lbl"].config(text=f"{len(store)} results")

    def _load_thumb(self, tree: ttk.Treeview, iid: str, url: str):
        try:
            data = urllib.request.urlopen(url, timeout=8).read()
            img = Image.open(io.BytesIO(data)).resize((80, 45))
            photo = ImageTk.PhotoImage(img)
            self.root.after(0, lambda: self._attach_thumb(tree, iid, photo))
        except Exception:
            pass

    def _attach_thumb(self, tree: ttk.Treeview, iid: str, photo):
        if tree.exists(iid):
            self.thumb_cache[iid] = photo
            tree.item(iid, image=photo)

    def _ytdlp_search_page(self, query: str, flt: str, start: int, end: int) -> tuple[str | None, list[dict]]:
        search_text = f"{query} songs" if flt == "Artist" else query
        encoded = urllib.parse.quote(search_text)
        if flt == "Videos":
            url = f"https://www.youtube.com/results?search_query={encoded}&sp=EgIQAQ%253D%253D"
        elif flt == "Playlist":
            url = f"https://www.youtube.com/results?search_query={encoded}&sp=EgIQAw%253D%253D"
        else:
            url = f"https://www.youtube.com/results?search_query={encoded}"
        return self._ytdlp_dump(url, start=start, end=end)

    def _ytdlp_dump(self, target: str, start: int | None = None, end: int | None = None) -> tuple[str | None, list[dict]]:
        if not self.ytdlp_bin:
            raise RuntimeError("yt-dlp was not found.")
        cmd = [self.ytdlp_bin, target, "--proxy", "", "--dump-json", "--flat-playlist", "--no-warnings", "--ignore-errors"]
        if start is not None:
            cmd += ["--playlist-start", str(start)]
        if end is not None:
            cmd += ["--playlist-end", str(end)]
        proc = subprocess.run(cmd, capture_output=True, text=True, creationflags=subprocess_flags())

        items = []
        playlist_title = None
        for line in proc.stdout.splitlines():
            if not line.strip():
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not playlist_title:
                playlist_title = data.get("playlist_title") or data.get("playlist")
            vid = data.get("id")
            title = data.get("title") or "Untitled"
            if title in ("[Deleted video]", "[Private video]"):
                continue
            dur = data.get("duration")
            dur_str = f"{int(dur // 60)}:{int(dur % 60):02d}" if isinstance(dur, (int, float)) else "--:--"
            thumb = data.get("thumbnail") or (f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else None)
            wurl = data.get("webpage_url") or data.get("url") or f"https://www.youtube.com/watch?v={vid}"
            is_pl = ("playlist?list=" in wurl) or (data.get("ie_key") == "YoutubeTab")
            items.append({
                "id": vid or title,
                "title": title,
                "channel": data.get("channel") or data.get("uploader") or "YouTube",
                "duration_str": dur_str,
                "thumb": thumb,
                "url": wurl,
                "is_playlist": is_pl,
                "fallback_query": None,
            })
        return playlist_title, items

    def _fetch_spotify_playlist(self, url_or_uri: str) -> tuple[str, list[dict]]:
        m = re.search(r"(playlist|album)[/:]([A-Za-z0-9]+)", url_or_uri)
        if not m:
            raise RuntimeError("Invalid Spotify playlist/album URL.")
        kind, pid = m.group(1), m.group(2)
        req = urllib.request.Request(f"https://open.spotify.com/embed/{kind}/{pid}", headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", errors="ignore")
        match = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html)
        if not match:
            raise RuntimeError("Could not load Spotify playlist.")
        entity = json.loads(match.group(1))["props"]["pageProps"]["state"]["data"]["entity"]
        title = entity.get("name") or entity.get("title") or "Spotify Playlist"
        items = []
        for idx, t in enumerate(entity.get("trackList", [])):
            name = t.get("title") or f"Track {idx + 1}"
            artist = t.get("subtitle") or "Spotify"
            sec = int((t.get("duration") or 0) / 1000)
            items.append({
                "id": f"sp_{pid}_{idx}",
                "title": f"{name} — {artist}",
                "channel": artist,
                "duration_str": f"{sec // 60}:{sec % 60:02d}" if sec else "--:--",
                "thumb": None,
                "url": url_or_uri,
                "is_playlist": False,
                "fallback_query": f"{name} {artist} official audio",
            })
        return title, items

    def _search_deezer_tracks(self, query: str, index: int = 0) -> list[dict]:
        q = urllib.parse.quote(query)
        raw = urllib.request.urlopen(f"https://api.deezer.com/search?q={q}&limit=100&index={index}", timeout=10).read()
        data = json.loads(raw)
        items = []
        for t in data.get("data", []):
            name = t.get("title", "Track")
            artist = (t.get("artist") or {}).get("name", "Artist")
            sec = int(t.get("duration") or 0)
            album = t.get("album") or {}
            items.append({
                "id": f"dz_{t.get('id')}",
                "title": f"{name} — {artist}",
                "channel": artist,
                "duration_str": f"{sec // 60}:{sec % 60:02d}" if sec else "--:--",
                "thumb": album.get("cover_medium") or album.get("cover"),
                "url": t.get("link", ""),
                "preview_url": t.get("preview") or None,
                "is_playlist": False,
                "fallback_query": f"{name} {artist} official audio",
            })
        return items

    def _search_deezer_playlists(self, query: str, index: int = 0) -> list[dict]:
        q = urllib.parse.quote(query)
        raw = urllib.request.urlopen(f"https://api.deezer.com/search/playlist?q={q}&limit=100&index={index}", timeout=10).read()
        data = json.loads(raw)
        items = []
        for pl in data.get("data", []):
            pid = pl.get("id")
            user = (pl.get("user") or {}).get("name", "Playlist")
            nb = pl.get("nb_tracks")
            items.append({
                "id": f"dz_pl_{pid}",
                "title": pl.get("title", "Playlist"),
                "channel": f"{user} • {nb} tracks" if nb else user,
                "duration_str": "PLAYLIST",
                "thumb": pl.get("picture_medium") or pl.get("picture"),
                "url": pl.get("link") or f"https://www.deezer.com/playlist/{pid}",
                "is_playlist": True,
                "fallback_query": None,
            })
        return items

    def _search_itunes_music(self, query: str) -> list[dict]:
        q = urllib.parse.quote(query)
        raw = urllib.request.urlopen(f"https://itunes.apple.com/search?term={q}&media=music&entity=song&limit=100", timeout=15).read()
        data = json.loads(raw)
        items = []
        for r in data.get("results", []):
            name = r.get("trackName", "Track")
            artist = r.get("artistName", "Artist")
            sec = int((r.get("trackTimeMillis") or 0) / 1000)
            items.append({
                "id": f"it_{r.get('trackId')}",
                "title": f"{name} — {artist}",
                "channel": artist,
                "duration_str": f"{sec // 60}:{sec % 60:02d}" if sec else "--:--",
                "thumb": r.get("artworkUrl100"),
                "url": r.get("trackViewUrl", ""),
                "preview_url": r.get("previewUrl"),
                "is_playlist": False,
                "fallback_query": f"{name} {artist} official audio",
            })
        return items

    def open_selected_playlist(self, platform: str):
        widgets = self.yt_widgets if platform == "youtube" else self.sp_widgets
        store = self.yt_results if platform == "youtube" else self.sp_results
        sel = widgets["tree"].selection()
        if not sel:
            return
        idx = int(sel[0].split("_")[-1])
        item = store[idx]
        if not item.get("is_playlist"):
            return
        (self.yt_query_var if platform == "youtube" else self.sp_query_var).set(item["url"])
        self.perform_search(platform)

    def preview_selected_online(self, platform: str):
        widgets = self.yt_widgets if platform == "youtube" else self.sp_widgets
        store = self.yt_results if platform == "youtube" else self.sp_results
        sel = widgets["tree"].selection()
        if not sel or not self.ytdlp_bin or not self.ffplay_bin:
            return
        idx = int(sel[0].split("_")[-1])
        item = store[idx]

        def task():
            if item.get("preview_url"):
                subprocess.Popen([self.ffplay_bin, "-autoexit", item["preview_url"]], creationflags=subprocess_flags())
                return
            target = item["url"]
            if item.get("fallback_query"):
                _, found = self._ytdlp_dump(f"ytsearch1:{item['fallback_query']}")
                if found:
                    target = found[0]["url"]
            proc = subprocess.run(
                [self.ytdlp_bin, "--proxy", "", "--no-warnings", "-f", "b[ext=mp4]/18/22/b", "-g", target],
                capture_output=True, text=True, creationflags=subprocess_flags()
            )
            stream_url = proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else None
            if stream_url:
                subprocess.Popen([self.ffplay_bin, "-autoexit", stream_url], creationflags=subprocess_flags())

        threading.Thread(target=task, daemon=True).start()

    def prompt_download_selected(self, platform: str):
        widgets = self.yt_widgets if platform == "youtube" else self.sp_widgets
        store = self.yt_results if platform == "youtube" else self.sp_results
        sel = widgets["tree"].selection()
        if not sel:
            return
        selected_items = [store[int(s.split("_")[-1])] for s in sel]

        dlg = tk.Toplevel(self.root)
        dlg.title("Download Options")
        dlg.geometry("380x220")
        dlg.transient(self.root)
        frame = ttk.Frame(dlg, padding=16)
        frame.pack(fill=tk.BOTH, expand=True)

        p_var = tk.StringVar(value=self.preset_var.get())
        f_var = tk.StringVar(value=self.fps_var.get())
        b_var = tk.StringVar(value=self.bitrate_var.get())

        ttk.Label(frame, text=f"Download {len(selected_items)} item(s)", font=("Segoe UI", 11, "bold")).pack(anchor=tk.W, pady=(0, 10))
        row1 = ttk.Frame(frame); row1.pack(fill=tk.X, pady=4)
        ttk.Label(row1, text="Format:", width=14).pack(side=tk.LEFT)
        ttk.Combobox(row1, textvariable=p_var, values=PRESETS, state="readonly").pack(side=tk.LEFT, fill=tk.X, expand=True)

        row2 = ttk.Frame(frame); row2.pack(fill=tk.X, pady=4)
        ttk.Label(row2, text="FPS:", width=14).pack(side=tk.LEFT)
        ttk.Combobox(row2, textvariable=f_var, values=FPS_OPTIONS, state="readonly").pack(side=tk.LEFT, fill=tk.X, expand=True)

        row3 = ttk.Frame(frame); row3.pack(fill=tk.X, pady=4)
        ttk.Label(row3, text="Audio Bitrate:", width=14).pack(side=tk.LEFT)
        ttk.Combobox(row3, textvariable=b_var, values=BITRATES, state="readonly").pack(side=tk.LEFT, fill=tk.X, expand=True)

        def confirm():
            self.preset_var.set(p_var.get())
            self.fps_var.set(f_var.get())
            self.bitrate_var.set(b_var.get())
            for item in selected_items:
                qid = f"q_{item['id']}"
                if not self.queue_tree.exists(qid):
                    self.queue_tree.insert("", tk.END, iid=qid, values=(item["title"], "Queued"))
                    self.download_executor.submit(
                        self._download_and_convert_item, qid, item, None, "", p_var.get(), b_var.get(), f_var.get()
                    )
            dlg.destroy()

        btns = ttk.Frame(frame); btns.pack(fill=tk.X, pady=(14, 0))
        ttk.Button(btns, text="Cancel", command=dlg.destroy).pack(side=tk.RIGHT)
        ttk.Button(btns, text="Start Download", command=confirm).pack(side=tk.RIGHT, padx=(0, 8))

    def _download_and_convert_item(
        self,
        qid: str,
        item: dict,
        dest_folder: Path | None = None,
        prefix: str = "",
        preset: str | None = None,
        bitrate: str | None = None,
        fps: str | None = None,
    ):
        if not self.ytdlp_bin or not self.ffmpeg_bin:
            self.root.after(0, lambda: self.queue_tree.set(qid, "state", "Missing tools"))
            return
        self.root.after(0, lambda: self.queue_tree.set(qid, "state", "Downloading..."))
        tmp_dir = Path(tempfile.mkdtemp(prefix="pms_"))
        try:
            target = item["url"]
            if item.get("fallback_query"):
                _, found = self._ytdlp_dump(f"ytsearch1:{item['fallback_query']}")
                if not found:
                    raise RuntimeError("No audio match found")
                target = found[0]["url"]
            out_tmpl = str(tmp_dir / "raw.%(ext)s")
            dl = subprocess.run(
                [
                    self.ytdlp_bin, "--proxy", "", "--no-warnings",
                    "-f", "bv*[vcodec^=avc1][ext=mp4]+ba[ext=m4a]/bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b",
                    "--merge-output-format", "mp4",
                    "-o", out_tmpl, target
                ],
                capture_output=True, creationflags=subprocess_flags()
            )
            raw_files = list(tmp_dir.glob("raw.*"))
            if dl.returncode != 0 or not raw_files:
                raise RuntimeError("Download failed")

            self.root.after(0, lambda: self.queue_tree.set(qid, "state", "Converting..."))
            out_dir = dest_folder or Path(self.output_dir_var.get())
            out_dir.mkdir(parents=True, exist_ok=True)
            chosen_preset = preset or self.preset_var.get()
            chosen_bitrate = bitrate or self.bitrate_var.get()
            chosen_fps = fps or self.fps_var.get()
            suffix, ext = preset_suffix_and_ext(chosen_preset)
            out_name = f"{prefix}{sanitize_filename(item['title'])}{suffix}.{ext}"
            conv = subprocess.run(
                build_ffmpeg_args(self.ffmpeg_bin, str(raw_files[0]), str(out_dir / out_name), chosen_preset, chosen_bitrate, chosen_fps),
                capture_output=True, creationflags=subprocess_flags()
            )
            state = "Done" if conv.returncode == 0 else "Failed"
            self.root.after(0, lambda: self.queue_tree.set(qid, "state", state))
        except Exception:
            self.root.after(0, lambda: self.queue_tree.set(qid, "state", "Failed"))
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def download_playlist_zip(self, platform: str):
        store = self.yt_results if platform == "youtube" else self.sp_results
        pl_title = self.yt_playlist_title if platform == "youtube" else self.sp_playlist_title
        if not store or not pl_title:
            return
        playlist_name = sanitize_filename(pl_title, "Playlist")
        items = list(store)
        out_dir = Path(self.output_dir_var.get())
        out_dir.mkdir(parents=True, exist_ok=True)
        preset = self.preset_var.get()
        bitrate = self.bitrate_var.get()
        fps = self.fps_var.get()

        def task():
            staging = Path(tempfile.mkdtemp(prefix="pms_zip_"))
            pl_folder = staging / playlist_name
            pl_folder.mkdir(parents=True, exist_ok=True)
            for idx, item in enumerate(items):
                qid = f"zip_{idx}_{item['id']}"
                self.root.after(0, lambda q=qid, t=item["title"]: self.queue_tree.insert("", tk.END, iid=q, values=(t, "Queued")))
                self._download_and_convert_item(qid, item, dest_folder=pl_folder, prefix=f"{idx + 1:02d} - ", preset=preset, bitrate=bitrate, fps=fps)

            zip_path = out_dir / f"{playlist_name}.zip"
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for file in sorted(pl_folder.iterdir()):
                    zf.write(file, arcname=f"{playlist_name}/{file.name}")
            shutil.rmtree(staging, ignore_errors=True)
            self.root.after(0, lambda: messagebox.showinfo("Playlist Ready", f"Saved: {zip_path}"))

        threading.Thread(target=task, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk()
    app = PocketMediaStudioApp(root)
    root.mainloop()
