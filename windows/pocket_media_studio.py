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
import webbrowser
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
TRIM_MODES = ["Full video", "From time to time", "From time to end", "Start to time"]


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
    trim_start: float | None = None,
    trim_end: float | None = None,
    yp3_detail: str = "Standard",
) -> list[str]:
    args = [ffmpeg_bin, "-y"]
    if trim_start is not None and trim_start > 0:
        args += ["-ss", f"{trim_start:.3f}"]
    args += ["-i", input_path]
    if trim_end is not None:
        args += ["-t", f"{max(0.0, trim_end - (trim_start or 0.0)):.3f}"]
    if preset == "YP3 (128x160 AVI)":
        vf = "transpose=1"
        if yp3_detail == "Enhanced Detail":
            vf += ",scale=128:160:flags=lanczos+accurate_rnd+full_chroma_int,unsharp=5:5:0.5:3:3:0.25"
        args += [
            "-vf", vf,
            "-sws_flags", "lanczos+accurate_rnd+full_chroma_int",
            "-vcodec", "mjpeg",
            "-q:v", "1",
            "-qmin", "1",
            "-qmax", "1",
            "-r", "20",
            "-acodec", "pcm_s16le",
            "-ac", "2",
            "-ar", "22050",
        ]
        if yp3_detail == "Standard":
            args += ["-s", "128x160"]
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
        self.root.withdraw()
        self.root.title("PocketMedia Studio")
        self.root.geometry("1380x860")
        self.root.minsize(1120, 720)
        self._apply_window_icon()
        self._apply_visual_theme()

        self.ffmpeg_bin = find_bin("ffmpeg")
        self.ffplay_bin = find_bin("ffplay")
        self.ytdlp_bin = find_bin("yt-dlp")

        self.preset_var = tk.StringVar(value=PRESETS[0])
        self.yp3_detail_var = tk.StringVar(value="Standard")
        self.bitrate_var = tk.StringVar(value="192k")
        self.fps_var = tk.StringVar(value=FPS_OPTIONS[0])
        self.output_dir_var = tk.StringVar(value=str(Path.home() / "Downloads" / "PocketMedia"))
        self.local_files: list[Path] = []
        self.local_jobs: dict[str, dict] = {}
        self.local_active_paths: set[str] = set()
        self.thumb_cache: dict[str, object] = {}
        self.download_executor = ThreadPoolExecutor(max_workers=2)
        self.local_executor = ThreadPoolExecutor(max_workers=10)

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
        self._show_loading_screen()
        self.root.after(950, self._finish_loading_screen)
        self.root.after(1200, self._maybe_show_startup_guide)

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

    def _apply_visual_theme(self):
        """Apply a clean, consistent Windows theme with clear selection states."""
        palette = {
            "window": "#F4F7FB",
            "surface": "#FFFFFF",
            "text": "#172033",
            "muted": "#65738A",
            "accent": "#3157D5",
            "accent_hover": "#2647B8",
            "border": "#D9E1EE",
            "selected": "#E4ECFF",
        }
        self.root.configure(bg=palette["window"])
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=palette["window"])
        style.configure("Card.TFrame", background=palette["surface"])
        style.configure("TLabel", background=palette["window"], foreground=palette["text"], font=("Segoe UI", 9))
        style.configure("Muted.TLabel", background=palette["window"], foreground=palette["muted"])
        style.configure("Title.TLabel", background=palette["window"], foreground=palette["text"], font=("Segoe UI", 17, "bold"))
        style.configure("TLabelframe", background=palette["window"], bordercolor=palette["border"])
        style.configure("TLabelframe.Label", background=palette["window"], foreground=palette["muted"], font=("Segoe UI", 9, "bold"))
        style.configure("TButton", font=("Segoe UI", 9), padding=(10, 6))
        style.map("TButton", background=[("active", palette["selected"])], foreground=[("disabled", "#9AA5B5")])
        style.configure("Accent.TButton", background=palette["accent"], foreground="#FFFFFF", font=("Segoe UI", 9, "bold"), padding=(12, 7), borderwidth=0)
        style.map("Accent.TButton", background=[("disabled", "#AAB7DB"), ("active", palette["accent_hover"]), ("!disabled", palette["accent"])], foreground=[("!disabled", "#FFFFFF")])
        style.configure("TNotebook", background=palette["window"], borderwidth=0)
        style.configure("TNotebook.Tab", background="#E9EEF6", foreground=palette["muted"], padding=(16, 9), font=("Segoe UI", 9, "bold"))
        style.map("TNotebook.Tab", background=[("selected", palette["surface"]), ("active", palette["selected"])], foreground=[("selected", palette["accent"])])
        style.configure("Treeview", background=palette["surface"], fieldbackground=palette["surface"], foreground=palette["text"], rowheight=30, bordercolor=palette["border"], borderwidth=1, font=("Segoe UI", 9))
        style.map("Treeview", background=[("selected", palette["selected"])], foreground=[("selected", palette["text"])])
        style.configure("Treeview.Heading", background="#EDF2F8", foreground=palette["muted"], font=("Segoe UI", 9, "bold"), padding=(8, 7), relief="flat")
        style.map("Treeview.Heading", background=[("active", palette["selected"])])

    def _show_loading_screen(self):
        self._splash = tk.Toplevel(self.root)
        self._splash.overrideredirect(True)
        self._splash.configure(bg="#10182B")
        width, height = 480, 360
        x = max(0, (self._splash.winfo_screenwidth() - width) // 2)
        y = max(0, (self._splash.winfo_screenheight() - height) // 2)
        self._splash.geometry(f"{width}x{height}+{x}+{y}")

        content = tk.Frame(self._splash, bg="#10182B", padx=36, pady=30)
        content.pack(fill=tk.BOTH, expand=True)
        if HAS_PIL:
            try:
                logo = Image.open(self._resource_path("logo.png")).convert("RGBA")
                logo.thumbnail((132, 132), Image.Resampling.LANCZOS)
                self._splash_logo = ImageTk.PhotoImage(logo)
                tk.Label(content, image=self._splash_logo, bg="#10182B", borderwidth=0).pack(pady=(0, 16))
            except Exception:
                pass
        tk.Label(content, text="PocketMedia Studio", bg="#10182B", fg="#FFFFFF", font=("Segoe UI", 20, "bold")).pack()
        tk.Label(content, text="Getting your media workspace ready", bg="#10182B", fg="#AEBBD2", font=("Segoe UI", 10)).pack(pady=(8, 18))
        creator = tk.Label(content, text="Built by Krishna  ·  @krishna_shade", bg="#10182B", fg="#D2DDF0", font=("Segoe UI", 9), cursor="hand2")
        creator.pack(pady=(0, 14))
        creator.bind("<Button-1>", lambda _event: webbrowser.open("https://www.instagram.com/krishna_shade/"))
        self._splash_progress = ttk.Progressbar(content, mode="indeterminate", length=190)
        self._splash_progress.pack()
        self._splash_progress.start(12)
        self._splash.lift()

    def _finish_loading_screen(self):
        if hasattr(self, "_splash_progress"):
            self._splash_progress.stop()
        if hasattr(self, "_splash") and self._splash.winfo_exists():
            self._splash.destroy()
        self.root.deiconify()
        self.root.lift()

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
            ("1. From Computer", "Add video files or folders, select a trim mode (full video, a min:sec range, from a time to the end, or from the beginning to a time), choose an output format, and batch convert."),
            ("2. YouTube Tab", "Search YouTube with All / Artist / Videos / Playlist filters (100+ results with Load More), preview before downloading, or paste a YouTube playlist URL to export all songs into a .zip."),
            ("3. Spotify Tab", "Paste a public Spotify playlist link, load its tracks in order, then download them into a named .zip archive."),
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
                try:
                    config = json.loads(self._config_file().read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    config = {}
                config["hide_guide"] = bool(hide_var.get())
                self._config_file().write_text(json.dumps(config, indent=2), encoding="utf-8")
            except Exception:
                pass
            win.destroy()

        ttk.Button(bottom, text="Get Started", command=close_guide).pack(side=tk.RIGHT)

    def _build_ui(self):
        header = ttk.Frame(self.root, padding=(14, 10))
        header.pack(fill=tk.X)

        if hasattr(self, "_tk_logo"):
            ttk.Label(header, image=self._tk_logo).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Label(header, text="PocketMedia Studio", style="Title.TLabel").pack(side=tk.LEFT)
        creator = ttk.Label(header, text="Built by Krishna  ·  @krishna_shade", cursor="hand2")
        creator.pack(side=tk.LEFT, padx=(12, 0))
        creator.bind("<Button-1>", lambda _event: webbrowser.open("https://www.instagram.com/krishna_shade/"))

        right_hdr = ttk.Frame(header)
        right_hdr.pack(side=tk.RIGHT)
        ttk.Button(right_hdr, text="Quick Start Guide", command=self.show_guide_dialog).pack(side=tk.LEFT, padx=(0, 10))
        status_txt = f"FFmpeg: {'Ready' if self.ffmpeg_bin else 'Missing'} | yt-dlp: {'Ready' if self.ytdlp_bin else 'Missing'}"
        ttk.Label(right_hdr, text=status_txt).pack(side=tk.LEFT)

        preset_bar = ttk.Frame(self.root, padding=(14, 6))
        preset_bar.pack(fill=tk.X)

        ttk.Label(preset_bar, text="Format:").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Combobox(preset_bar, textvariable=self.preset_var, values=PRESETS, state="readonly", width=22).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(preset_bar, text="YP3 Detail:").pack(side=tk.LEFT, padx=(0, 6))
        self.yp3_detail_combo = ttk.Combobox(preset_bar, textvariable=self.yp3_detail_var, values=("Standard", "Enhanced Detail"), state="readonly", width=17)
        self.yp3_detail_combo.pack(side=tk.LEFT, padx=(0, 12))
        self.preset_var.trace_add("write", lambda *_: self._update_yp3_detail_control())
        self._update_yp3_detail_control()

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
        self.tools_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.local_tab, text="From Computer")
        self.notebook.add(self.yt_tab, text="YouTube")
        self.notebook.add(self.sp_tab, text="Spotify")
        self.notebook.add(self.tools_tab, text="Tools")

        self._build_local_tab()
        self.yt_widgets = self._build_online_tab(
            self.yt_tab, platform="youtube", query_var=self.yt_query_var, filter_var=self.yt_filter_var
        )
        self.sp_widgets = self._build_online_tab(
            self.sp_tab, platform="spotify", query_var=self.sp_query_var, filter_var=self.sp_filter_var
        )
        self._build_tools_tab()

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

    def _build_tools_tab(self):
        frame = ttk.Frame(self.tools_tab, padding=18)
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text="MP4 Repair & Remux", font=("Segoe UI", 17, "bold")).pack(anchor=tk.W)
        ttk.Label(frame, text="Repackage MKV or mislabeled videos as MP4 without re-encoding, or use the normal converter for H.264/AAC compatibility.", wraplength=760, foreground="#65738A").pack(anchor=tk.W, pady=(4, 14))
        row = ttk.Frame(frame); row.pack(fill=tk.X)
        self.remux_input_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.remux_input_var).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        ttk.Button(row, text="Choose Video…", command=self._choose_remux_input).pack(side=tk.LEFT)
        row2 = ttk.Frame(frame); row2.pack(fill=tk.X, pady=(10, 0))
        self.remux_output_var = tk.StringVar()
        ttk.Entry(row2, textvariable=self.remux_output_var).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        ttk.Button(row2, text="Output…", command=self._choose_remux_output).pack(side=tk.LEFT)
        self.remux_status = tk.StringVar(value="Select a source and output path.")
        ttk.Label(frame, textvariable=self.remux_status, foreground="#3157D5", wraplength=760).pack(anchor=tk.W, pady=12)
        actions = ttk.Frame(frame); actions.pack(fill=tk.X, pady=(4, 20))
        ttk.Button(actions, text="Create MP4 · Copy Streams", style="Accent.TButton", command=self._run_remux).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(actions, text="MP3 Name Fixer…", command=self._launch_mp3_fixer).pack(side=tk.LEFT)
        ttk.Label(frame, text="The MP3 Name Fixer scans all folders, previews proposed names and collision warnings, and applies only selected renames. Its complete guide is in the bundled MP3-Name-Fixer folder.", wraplength=760, foreground="#65738A").pack(anchor=tk.W)

    def _choose_remux_input(self):
        path = filedialog.askopenfilename(title="Choose video to remux", filetypes=[("Video files", "*.mkv *.mp4 *.mov *.avi *.webm *.m4v"), ("All files", "*.*")])
        if path:
            self.remux_input_var.set(path)
            self.remux_output_var.set(str(Path(path).with_name(Path(path).stem + "_Fixed.mp4")))

    def _choose_remux_output(self):
        path = filedialog.asksaveasfilename(title="Save MP4 as", defaultextension=".mp4", filetypes=[("MP4 Video", "*.mp4")])
        if path: self.remux_output_var.set(path)

    def _run_remux(self):
        source, output = self.remux_input_var.get().strip(), self.remux_output_var.get().strip()
        if not self.ffmpeg_bin or not Path(source).is_file() or not output:
            messagebox.showerror("Choose Files", "Choose a valid input video and output MP4 first."); return
        self.remux_status.set("Remuxing streams without re-encoding…")
        def worker():
            args = [self.ffmpeg_bin, "-y", "-i", source, "-map", "0:v:0", "-map", "0:a?", "-c", "copy", "-movflags", "+faststart", output]
            result = subprocess.run(args, capture_output=True, text=True, creationflags=subprocess_flags())
            def finish():
                if result.returncode == 0: self.remux_status.set(f"MP4 created: {output}")
                else:
                    self.remux_status.set("Stream copy failed. Use From Computer → MP4 format to re-encode unsupported codecs.")
                    messagebox.showerror("Remux Failed", (result.stderr or "FFmpeg could not remux this file.")[-1800:])
            self.root.after(0, finish)
        threading.Thread(target=worker, daemon=True).start()

    def _launch_mp3_fixer(self):
        script = self._resource_path("MP3-Name-Fixer") / "web_ui.py"
        if not script.exists():
            messagebox.showerror("MP3 Name Fixer Missing", "The fixer files are missing from this setup bundle."); return
        try:
            subprocess.Popen([sys.executable, "-u", str(script)], cwd=str(script.parent), creationflags=subprocess_flags())
        except Exception as exc: messagebox.showerror("Could Not Launch Fixer", str(exc))

    def _update_yp3_detail_control(self):
        state = "readonly" if self.preset_var.get() == PRESETS[0] else "disabled"
        self.yp3_detail_combo.configure(state=state)

    def _build_local_tab(self):
        bar = ttk.Frame(self.local_tab, padding=8)
        bar.pack(fill=tk.X)
        ttk.Button(bar, text="Add Videos...", command=self.add_local_videos).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(bar, text="Add Folder...", command=self.add_local_folder).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(bar, text="Preview Selected", command=self.preview_selected_local).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(bar, text="Video Options...", command=self.edit_selected_local_options).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(bar, text="Clear List", command=self.clear_local).pack(side=tk.LEFT)
        self.convert_local_button = ttk.Button(bar, text="Convert All · 10 slots", style="Accent.TButton", command=self.convert_local_all)
        self.convert_local_button.pack(side=tk.RIGHT)
        ttk.Label(self.local_tab, text="Use Video Options on each row to set its own format, clip range, and output name. Up to 10 conversions run at once.", foreground="#65738A").pack(anchor=tk.W, padx=10, pady=(0, 5))

        cols = ("file", "clip", "format", "output", "status", "options")
        self.local_tree = ttk.Treeview(self.local_tab, columns=cols, show="headings")
        self.local_tree.heading("file", text="Source File")
        self.local_tree.heading("clip", text="Clip")
        self.local_tree.heading("format", text="Format")
        self.local_tree.heading("output", text="Output File")
        self.local_tree.heading("status", text="Status")
        self.local_tree.heading("options", text="Options")
        self.local_tree.tag_configure("new-row", background="#E4ECFF")
        self.local_tree.column("file", width=210)
        self.local_tree.column("clip", width=130)
        self.local_tree.column("format", width=145)
        self.local_tree.column("output", width=230)
        self.local_tree.column("status", width=100)
        self.local_tree.column("options", width=76, anchor=tk.CENTER, stretch=False)
        self.local_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        self.local_tree.bind("<Double-1>", self._on_local_tree_double_click)
        self.local_tree.bind("<ButtonRelease-1>", self._on_local_tree_click)

    def _on_local_tree_double_click(self, event):
        if self.local_tree.identify_column(event.x) != "#6":
            self.edit_selected_local_options()

    def _on_local_tree_click(self, event):
        row = self.local_tree.identify_row(event.y)
        column = self.local_tree.identify_column(event.x)
        if row and column == "#6":
            self.local_tree.selection_set(row)
            self.root.after(1, self.edit_selected_local_options)

    @staticmethod
    def _format_local_time(seconds: float | None) -> str:
        if seconds is None:
            return "End"
        total = max(0, int(seconds))
        return f"{total // 60}:{total % 60:02d}"

    def _local_clip_label(self, config: dict) -> str:
        mode = config["trim_mode"]
        if mode == TRIM_MODES[0]:
            return "Full video"
        start, end = config.get("trim_start"), config.get("trim_end")
        if mode == TRIM_MODES[1]:
            return f"{self._format_local_time(start)} → {self._format_local_time(end)}"
        if mode == TRIM_MODES[2]:
            return f"{self._format_local_time(start)} → End"
        return f"Start → {self._format_local_time(end)}"

    def _local_output_name(self, path: Path, config: dict) -> str:
        suffix, ext = preset_suffix_and_ext(config["preset"])
        clip = "_clip" if config["trim_mode"] != TRIM_MODES[0] else ""
        base = sanitize_filename(config.get("output_name", "").strip(), path.stem)
        return f"{base}{clip}{suffix}.{ext}"

    def _refresh_local_row(self, path: Path):
        key = str(path)
        if not self.local_tree.exists(key):
            return
        config = self.local_jobs[key]
        self.local_tree.item(key, values=(path.name, self._local_clip_label(config), config["preset"], self._local_output_name(path, config), self.local_tree.set(key, "status"), "Edit…"))

    def edit_selected_local_options(self):
        selection = self.local_tree.selection()
        if not selection:
            messagebox.showinfo("Select a Video", "Select one video row first.")
            return
        key = selection[0]
        if key in self.local_active_paths:
            messagebox.showinfo("Conversion Running", "Wait for this video to finish before changing its options.")
            return
        path = Path(key)
        current = dict(self.local_jobs[key])
        dlg = tk.Toplevel(self.root)
        dlg.title("Video Options")
        dlg.geometry("520x550")
        dlg.transient(self.root)
        dlg.grab_set()
        frame = ttk.Frame(dlg, padding=18)
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text=path.name, font=("Segoe UI", 12, "bold"), wraplength=470).pack(anchor=tk.W, pady=(0, 14))

        name_var = tk.StringVar(value=current["output_name"])
        format_var = tk.StringVar(value=current["preset"])
        mode_var = tk.StringVar(value=current["trim_mode"])
        bitrate_var = tk.StringVar(value=current["bitrate"])
        fps_var = tk.StringVar(value=current["fps"])
        detail_var = tk.StringVar(value=current["yp3_detail"])
        start_value = current.get("trim_start")
        end_value = current.get("trim_end")
        start_min_var = tk.StringVar(value=str(int(start_value or 0) // 60))
        start_sec_var = tk.StringVar(value=str(int(start_value or 0) % 60))
        end_min_var = tk.StringVar(value=str(int(end_value if end_value is not None else 30) // 60))
        end_sec_var = tk.StringVar(value=str(int(end_value if end_value is not None else 30) % 60))

        name_box = ttk.LabelFrame(frame, text="Output name", padding=9)
        name_box.pack(fill=tk.X, pady=(0, 10))
        ttk.Entry(name_box, textvariable=name_var).pack(fill=tk.X)
        ttk.Label(name_box, text="The selected format adds the file extension automatically.", foreground="#65738A").pack(anchor=tk.W, pady=(5, 0))

        format_box = ttk.LabelFrame(frame, text="Format and quality", padding=9)
        format_box.pack(fill=tk.X, pady=(0, 10))
        ttk.Label(format_box, text="Format").grid(row=0, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        ttk.Combobox(format_box, textvariable=format_var, values=PRESETS, state="readonly", width=28).grid(row=0, column=1, sticky=tk.EW, pady=4)
        ttk.Label(format_box, text="YP3 detail").grid(row=1, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        detail_combo = ttk.Combobox(format_box, textvariable=detail_var, values=("Standard", "Enhanced Detail"), state="readonly", width=18)
        detail_combo.grid(row=1, column=1, sticky=tk.W, pady=4)
        ttk.Label(format_box, text="Frame rate").grid(row=2, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        ttk.Combobox(format_box, textvariable=fps_var, values=FPS_OPTIONS, state="readonly", width=18).grid(row=2, column=1, sticky=tk.W, pady=4)
        ttk.Label(format_box, text="Audio bitrate").grid(row=3, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        ttk.Combobox(format_box, textvariable=bitrate_var, values=BITRATES, state="readonly", width=18).grid(row=3, column=1, sticky=tk.W, pady=4)
        format_box.columnconfigure(1, weight=1)

        trim_box = ttk.LabelFrame(frame, text="Clip range · minutes and seconds", padding=9)
        trim_box.pack(fill=tk.X, pady=(0, 10))
        ttk.Combobox(trim_box, textvariable=mode_var, values=TRIM_MODES, state="readonly", width=25).pack(anchor=tk.W, pady=(0, 8))
        time_row = ttk.Frame(trim_box)
        time_row.pack(anchor=tk.W)
        ttk.Label(time_row, text="From").grid(row=0, column=0, padx=(0, 5))
        start_min_entry = ttk.Entry(time_row, textvariable=start_min_var, width=5)
        start_min_entry.grid(row=0, column=1)
        ttk.Label(time_row, text="min :").grid(row=0, column=2, padx=3)
        start_sec_entry = ttk.Entry(time_row, textvariable=start_sec_var, width=5)
        start_sec_entry.grid(row=0, column=3)
        ttk.Label(time_row, text="sec").grid(row=0, column=4, padx=(3, 14))
        ttk.Label(time_row, text="To").grid(row=0, column=5, padx=(0, 5))
        end_min_entry = ttk.Entry(time_row, textvariable=end_min_var, width=5)
        end_min_entry.grid(row=0, column=6)
        ttk.Label(time_row, text="min :").grid(row=0, column=7, padx=3)
        end_sec_entry = ttk.Entry(time_row, textvariable=end_sec_var, width=5)
        end_sec_entry.grid(row=0, column=8)
        ttk.Label(time_row, text="sec").grid(row=0, column=9, padx=(3, 0))

        preview_var = tk.StringVar()
        ttk.Label(frame, textvariable=preview_var, foreground="#3157D5", font=("Segoe UI", 9, "bold"), wraplength=470).pack(anchor=tk.W, pady=(0, 10))

        def update_controls(*_args):
            mode = mode_var.get()
            start_state = "normal" if mode in (TRIM_MODES[1], TRIM_MODES[2]) else "disabled"
            end_state = "normal" if mode in (TRIM_MODES[1], TRIM_MODES[3]) else "disabled"
            for widget in (start_min_entry, start_sec_entry): widget.configure(state=start_state)
            for widget in (end_min_entry, end_sec_entry): widget.configure(state=end_state)
            detail_combo.configure(state="readonly" if format_var.get() == PRESETS[0] else "disabled")
            preview_var.set("Output: " + self._local_output_name(path, {"output_name": name_var.get(), "preset": format_var.get(), "trim_mode": mode}))

        for variable in (mode_var, format_var, name_var):
            variable.trace_add("write", update_controls)
        update_controls()

        def save_options():
            def read_time(minute_raw: str, second_raw: str, label: str) -> float:
                try:
                    minute, second = int(minute_raw), int(second_raw)
                except ValueError as exc:
                    raise ValueError(f"Enter {label} as minutes and seconds.") from exc
                if minute < 0 or not 0 <= second < 60:
                    raise ValueError("Minutes must be zero or greater and seconds must be between 0 and 59.")
                return minute * 60 + second
            mode = mode_var.get()
            try:
                if mode == TRIM_MODES[0]:
                    trim_start, trim_end = None, None
                elif mode == TRIM_MODES[1]:
                    trim_start = read_time(start_min_var.get(), start_sec_var.get(), "start")
                    trim_end = read_time(end_min_var.get(), end_sec_var.get(), "end")
                    if trim_end <= trim_start:
                        raise ValueError("End time must be greater than start time.")
                elif mode == TRIM_MODES[2]:
                    trim_start = read_time(start_min_var.get(), start_sec_var.get(), "start")
                    trim_end = None
                else:
                    trim_start = 0.0
                    trim_end = read_time(end_min_var.get(), end_sec_var.get(), "end")
                    if trim_end <= 0:
                        raise ValueError("End time must be greater than zero.")
            except ValueError as exc:
                messagebox.showerror("Check Clip Range", str(exc), parent=dlg)
                return
            safe_name = sanitize_filename(name_var.get().strip(), path.stem)
            self.local_jobs[key] = {
                "output_name": safe_name, "preset": format_var.get(), "bitrate": bitrate_var.get(),
                "fps": fps_var.get(), "yp3_detail": detail_var.get(), "trim_mode": mode,
                "trim_start": trim_start, "trim_end": trim_end,
            }
            self._refresh_local_row(path)
            dlg.destroy()

        buttons = ttk.Frame(frame)
        buttons.pack(fill=tk.X, side=tk.BOTTOM, pady=(8, 0))
        ttk.Button(buttons, text="Cancel", command=dlg.destroy).pack(side=tk.RIGHT)
        ttk.Button(buttons, text="Save Options", style="Accent.TButton", command=save_options).pack(side=tk.RIGHT, padx=(0, 8))

    def _build_online_tab(self, parent: ttk.Frame, platform: str, query_var: tk.StringVar, filter_var: tk.StringVar) -> dict:
        top = ttk.Frame(parent, padding=8)
        top.pack(fill=tk.X)

        if platform == "youtube":
            ttk.Label(top, text="Filter:").pack(side=tk.LEFT, padx=(0, 4))
            ttk.Combobox(top, textvariable=filter_var, values=FILTER_OPTIONS, state="readonly", width=10).pack(side=tk.LEFT, padx=(0, 8))
        else:
            ttk.Label(top, text="Playlist link:").pack(side=tk.LEFT, padx=(0, 6))

        entry = ttk.Entry(top, textvariable=query_var)
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        entry.bind("<Return>", lambda _e: self.perform_search(platform))
        ttk.Button(top, text="Search / Load" if platform == "youtube" else "Load Playlist", command=lambda: self.perform_search(platform)).pack(side=tk.LEFT, padx=(0, 8))

        zip_btn = ttk.Button(top, text="Download Playlist ZIP", style="Accent.TButton", command=lambda: self.download_playlist_zip(platform), state=tk.DISABLED)
        zip_btn.pack(side=tk.LEFT)

        cols = ("order", "title", "artist", "duration") if platform == "spotify" else ("title", "artist", "duration")
        tree = ttk.Treeview(parent, columns=cols, show="tree headings")
        tree.tag_configure("new-row", background="#E4ECFF")
        tree.heading("#0", text="Cover" if platform == "spotify" else "Thumb")
        if platform == "spotify":
            tree.heading("order", text="#")
            tree.column("order", width=46, stretch=False, anchor=tk.CENTER)
        tree.heading("title", text="Title")
        tree.heading("artist", text="Channel / Artist")
        tree.heading("duration", text="Duration")
        tree.column("#0", width=96, stretch=False)
        tree.column("title", width=340)
        tree.column("artist", width=150)
        tree.column("duration", width=70)

        if platform == "spotify":
            ttk.Label(parent, text="Paste a public Spotify playlist link. Track numbers follow the playlist order.").pack(anchor=tk.W, padx=12, pady=(0, 4))
        tree.pack(fill=tk.BOTH, expand=True, padx=8)

        action_bar = ttk.Frame(parent, padding=8)
        action_bar.pack(fill=tk.X)
        ttk.Button(action_bar, text="Preview Selected", command=lambda: self.preview_selected_online(platform)).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(action_bar, text="Download Selected...", command=lambda: self.prompt_download_selected(platform)).pack(side=tk.LEFT, padx=(0, 8))
        if platform == "youtube":
            ttk.Button(action_bar, text="Open Selected Playlist", command=lambda: self.open_selected_playlist(platform)).pack(side=tk.LEFT, padx=(0, 8))
            load_more_btn = ttk.Button(action_bar, text="Load More (+100)", command=lambda: self.load_more(platform), state=tk.DISABLED)
            load_more_btn.pack(side=tk.RIGHT)
        else:
            load_more_btn = ttk.Button(action_bar, text="Load More (+100)", state=tk.DISABLED)
        count_lbl = ttk.Label(action_bar, text="0 results")
        count_lbl.pack(side=tk.RIGHT, padx=(0, 10))

        return {"tree": tree, "zip_btn": zip_btn, "load_more_btn": load_more_btn, "count_lbl": count_lbl}

    def _flash_tree_row(self, tree: ttk.Treeview, iid: str):
        """Briefly highlight new queue and search rows as they arrive."""
        tree.item(iid, tags=("new-row",))
        self.root.after(650, lambda: tree.item(iid, tags=()) if tree.exists(iid) else None)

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
        self.local_files.append(path)
        key = f"{path}::{uuid.uuid4()}"
        config = {
            "source": path,
            "output_name": path.stem,
            "preset": self.preset_var.get(),
            "bitrate": self.bitrate_var.get(),
            "fps": self.fps_var.get(),
            "yp3_detail": self.yp3_detail_var.get(),
            "trim_mode": TRIM_MODES[0],
            "trim_start": None,
            "trim_end": None,
        }
        self.local_jobs[key] = config
        self.local_tree.insert("", tk.END, iid=key, values=(path.name, "Full video", config["preset"], self._local_output_name(path, config), "Pending", "Edit…"))
        self._flash_tree_row(self.local_tree, key)

    def clear_local(self):
        if self.local_active_paths:
            messagebox.showinfo("Conversion Running", "Wait for the active videos to finish before clearing the list.")
            return
        self.local_files.clear()
        self.local_jobs.clear()
        for item in self.local_tree.get_children():
            self.local_tree.delete(item)

    def preview_selected_local(self):
        sel = self.local_tree.selection()
        if not sel:
            return
        path = str(self.local_jobs[sel[0]]["source"])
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
        pending = [key for key in self.local_tree.get_children() if key not in self.local_active_paths and self.local_tree.set(key, "status") != "Converting..."]
        if not pending:
            return
        self.convert_local_button.configure(state=tk.DISABLED)

        for key in pending:
            config = dict(self.local_jobs[key])
            path = Path(config["source"])
            out_path = out_dir / self._local_output_name(path, config)
            self.local_active_paths.add(key)
            self.local_tree.set(key, "status", "Converting...")

            def worker(src=path, dst=out_path, options=config, row=key):
                args = build_ffmpeg_args(
                    self.ffmpeg_bin, str(src), str(dst), options["preset"], options["bitrate"],
                    options["fps"], options.get("trim_start"), options.get("trim_end"), options["yp3_detail"]
                )
                try:
                    proc = subprocess.run(args, capture_output=True, creationflags=subprocess_flags())
                    result = "Done" if proc.returncode == 0 else "Failed"
                except Exception:
                    result = "Failed"
                def finish():
                    if self.local_tree.exists(row):
                        self.local_tree.set(row, "status", result)
                    self.local_active_paths.discard(row)
                    if not self.local_active_paths:
                        self.convert_local_button.configure(state=tk.NORMAL)
                self.root.after(0, finish)

            self.local_executor.submit(worker)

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
                if platform == "spotify":
                    pl_title, items = self._fetch_spotify_playlist(query)
                elif ("youtube.com/" in query.lower() or "youtu.be/" in query.lower()) and "list=" in query.lower():
                    pl_title, items = self._ytdlp_dump(query)
                else:
                    _, items = self._ytdlp_search_page(query, flt, 1, 100)

                self.root.after(0, lambda: self._populate_results(platform, pl_title, items, append=False))
            except Exception as exc:
                def show_error(error=str(exc)):
                    widgets["count_lbl"].config(text="Search failed")
                    messagebox.showerror("Search Error", error)
                self.root.after(0, show_error)

        threading.Thread(target=task, daemon=True).start()

    def load_more(self, platform: str):
        query = (self.yt_query_var if platform == "youtube" else self.sp_query_var).get().strip()
        if not query:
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
            values = (f"{idx + 1:02d}", item["title"], item["channel"], dur) if platform == "spotify" else (item["title"], item["channel"], dur)
            tree.insert("", tk.END, iid=iid, text="", values=values)
            self._flash_tree_row(tree, iid)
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
        value = url_or_uri.strip()
        if value.lower().startswith("spotify:playlist:"):
            pid = value.split(":", 2)[2].split("?", 1)[0]
        else:
            parsed = urllib.parse.urlparse(value)
            match = re.fullmatch(r"/playlist/([A-Za-z0-9]+)(?:/)?", parsed.path)
            if parsed.hostname != "open.spotify.com" or not match:
                raise RuntimeError("Paste a Spotify playlist link (open.spotify.com/playlist/…).")
            pid = match.group(1)
        if not re.fullmatch(r"[A-Za-z0-9]+", pid):
            raise RuntimeError("Paste a valid Spotify playlist link.")
        req = urllib.request.Request(f"https://open.spotify.com/embed/playlist/{pid}", headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", errors="ignore")
        match = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html)
        if not match:
            raise RuntimeError("Could not load this Spotify playlist. Check that the playlist is public and the link is correct.")
        entity = json.loads(match.group(1))["props"]["pageProps"]["state"]["data"]["entity"]
        title = entity.get("name") or entity.get("title") or "Spotify Playlist"
        cover_art = entity.get("coverArt") or {}
        cover_sources = cover_art.get("sources") or []
        cover_url = cover_sources[0].get("url") if cover_sources else None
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
                "thumb": cover_url,
                "url": f"https://open.spotify.com/playlist/{pid}",
                "is_playlist": False,
                "fallback_query": f"{name} {artist} official audio",
            })
        return title, items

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
