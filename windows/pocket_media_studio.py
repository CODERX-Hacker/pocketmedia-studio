import ctypes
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
import uuid
import webbrowser
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox

# Handle internal frozen CLI modes BEFORE importing or starting GUI
if __name__ == "__main__" and len(sys.argv) >= 2:
    if sys.argv[1] == "--ytdlp":
        import yt_dlp
        sys.exit(yt_dlp.main(sys.argv[2:]))
    if sys.argv[1] == "--mp3-fixer":
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        fixer_dir = base / "MP3-Name-Fixer"
        if str(fixer_dir) not in sys.path:
            sys.path.insert(0, str(fixer_dir))
        import web_ui
        web_ui.main()
        sys.exit(0)

try:
    import customtkinter as ctk
except ImportError as exc:
    raise SystemExit(
        "customtkinter is required to run from source. Run: pip install -r requirements.txt"
    ) from exc

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

APP_NAME = "PocketMedia Studio"
APP_VERSION = "2.3.0"

VIDEO_EXTENSIONS = {
    ".mp4", ".m4v", ".mov", ".mkv", ".avi", ".webm", ".flv", ".wmv",
    ".ts", ".mts", ".m2ts", ".3gp", ".3g2", ".ogv", ".mpg", ".mpeg",
    ".vob", ".divx", ".asf", ".rm", ".rmvb"
}

AUDIO_CLEANUP_EXTENSIONS = {".mp3", ".m4a", ".aac", ".wav", ".flac"}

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

# Palette
BG_WINDOW = "#0A0F1D"
BG_PANEL = "#11182B"
BG_CARD = "#172038"
BG_ELEVATED = "#1E2945"
BORDER_SUBTLE = "#283556"
TEXT_PRIMARY = "#F3F6FF"
TEXT_MUTED = "#96A3C2"
ACCENT_BLUE = "#3B82F6"
ACCENT_BLUE_HOVER = "#2563EB"
ACCENT_GREEN = "#22C55E"
ACCENT_RED = "#EF4444"


def sanitize_filename(name: str, fallback: str = "media") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", name).strip()
    return cleaned[:80] if cleaned else fallback


def resource_path(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / name


def find_bin(name: str) -> str | None:
    exe_name = f"{name}.exe" if os.name == "nt" else name
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        mp = Path(meipass)
        candidates.extend([mp / "bin" / exe_name, mp / exe_name])
    exe_dir = Path(sys.executable).resolve().parent
    candidates.extend([exe_dir / "bin" / exe_name, exe_dir / exe_name])
    script_dir = Path(__file__).resolve().parent
    candidates.extend([script_dir / "bin" / exe_name, script_dir / exe_name])
    cwd_dir = Path.cwd()
    candidates.extend([cwd_dir / "bin" / exe_name, cwd_dir / exe_name])

    for cand in candidates:
        if cand.is_file():
            return str(cand)

    found = shutil.which(name)
    if found:
        return found
    return None


def is_bundled_bin(bin_path: str | None) -> bool:
    if not bin_path:
        return False
    p = str(Path(bin_path).resolve())
    roots = [
        str(Path(getattr(sys, "_MEIPASS", "")).resolve()) if getattr(sys, "_MEIPASS", None) else "",
        str(Path(sys.executable).resolve().parent),
        str(Path(__file__).resolve().parent),
    ]
    return any(r and p.startswith(r) for r in roots)


def subprocess_flags() -> int:
    if os.name == "nt":
        return subprocess.CREATE_NO_WINDOW
    return 0


def subprocess_env(ffmpeg_bin: str | None) -> dict[str, str]:
    env = os.environ.copy()
    extra_dirs: list[str] = []
    if ffmpeg_bin:
        extra_dirs.append(str(Path(ffmpeg_bin).resolve().parent))
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        extra_dirs.append(str(Path(meipass) / "bin"))
    exe_bin = Path(sys.executable).resolve().parent / "bin"
    if exe_bin.exists():
        extra_dirs.append(str(exe_bin))
    if extra_dirs:
        env["PATH"] = os.pathsep.join(extra_dirs) + os.pathsep + env.get("PATH", "")
    return env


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
    args = [ffmpeg_bin, "-y", "-i", input_path]
    if trim_start is not None and trim_start > 0:
        args += ["-ss", f"{trim_start:.3f}"]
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


class PocketMediaStudioApp:
    def __init__(self, root: ctk.CTk):
        self.root = root
        self.root.withdraw()
        self.root.title(f"{APP_NAME} {APP_VERSION}")
        self.root.geometry("1380x860")
        self.root.minsize(1140, 720)
        self.root.configure(fg_color=BG_WINDOW)
        self._apply_window_icon()

        self.ffmpeg_bin = find_bin("ffmpeg")
        self.ffprobe_bin = find_bin("ffprobe")
        self.ffplay_bin = find_bin("ffplay")
        self.ytdlp_bin = find_bin("yt-dlp")

        self.preset_var = tk.StringVar(value=PRESETS[0])
        self.yp3_detail_var = tk.StringVar(value="Standard")
        self.bitrate_var = tk.StringVar(value="192k")
        self.fps_var = tk.StringVar(value=FPS_OPTIONS[0])
        self.output_dir_var = tk.StringVar(value=str(Path.home() / "Downloads" / "PocketMedia"))
        self.active_mode_var = tk.StringVar(value="From Computer")

        self.local_files: list[Path] = []
        self.local_jobs: dict[str, dict] = {}
        self.local_row_widgets: dict[str, dict] = {}
        self.local_active_paths: set[str] = set()

        self.thumb_cache: dict[str, ctk.CTkImage] = {}
        self.download_executor = ThreadPoolExecutor(max_workers=2)
        self.local_executor = ThreadPoolExecutor(max_workers=8)
        self.queue_widgets: dict[str, dict] = {}

        # Separate state for YouTube & Spotify tabs
        self.yt_query_var = tk.StringVar()
        self.yt_filter_var = tk.StringVar(value="All")
        self.yt_results: list[dict] = []
        self.yt_playlist_title: str | None = None
        self.yt_end = 100

        self.sp_query_var = tk.StringVar()
        self.sp_results: list[dict] = []
        self.sp_playlist_title: str | None = None

        self._build_ui()
        self._show_loading_screen()
        self.root.after(900, self._finish_loading_screen)
        self.root.after(1150, self._maybe_show_startup_guide)

    def _ytdlp_cmd(self, extra_args: list[str]) -> list[str]:
        if self.ytdlp_bin:
            return [self.ytdlp_bin, *extra_args]
        if getattr(sys, "frozen", False):
            return [sys.executable, "--ytdlp", *extra_args]
        return [sys.executable, "-m", "yt_dlp", *extra_args]

    def _ytdlp_ready(self) -> bool:
        if self.ytdlp_bin:
            return True
        try:
            import yt_dlp  # noqa: F401
            return True
        except ImportError:
            return False

    def _apply_window_icon(self):
        if os.name == "nt":
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.pocketmedia.studio")
            except Exception:
                pass
        try:
            ico = resource_path("app_icon.ico")
            if os.name == "nt" and ico.exists():
                self.root.iconbitmap(str(ico))
        except Exception:
            pass

    def _show_loading_screen(self):
        self._splash = ctk.CTkToplevel(self.root)
        self._splash.overrideredirect(True)
        self._splash.configure(fg_color="#090D1A")
        width, height = 460, 350
        x = max(0, (self._splash.winfo_screenwidth() - width) // 2)
        y = max(0, (self._splash.winfo_screenheight() - height) // 2)
        self._splash.geometry(f"{width}x{height}+{x}+{y}")

        card = ctk.CTkFrame(self._splash, fg_color="#0E1528", corner_radius=20, border_width=1, border_color=BORDER_SUBTLE)
        card.pack(fill="both", expand=True, padx=4, pady=4)

        if HAS_PIL:
            try:
                img = Image.open(resource_path("logo.png")).convert("RGBA")
                self._splash_ctk_logo = ctk.CTkImage(light_image=img, dark_image=img, size=(112, 112))
                ctk.CTkLabel(card, image=self._splash_ctk_logo, text="").pack(pady=(34, 14))
            except Exception:
                pass

        ctk.CTkLabel(card, text=APP_NAME, font=ctk.CTkFont(family="Segoe UI", size=24, weight="bold"), text_color=TEXT_PRIMARY).pack()
        ctk.CTkLabel(card, text="Getting your media workspace ready…", font=ctk.CTkFont(family="Segoe UI", size=12), text_color=TEXT_MUTED).pack(pady=(6, 8))

        creator = ctk.CTkLabel(card, text="Built by Krishna · @krishna_shade", font=ctk.CTkFont(family="Segoe UI", size=11), text_color=ACCENT_BLUE, cursor="hand2")
        creator.pack(pady=(0, 18))
        creator.bind("<Button-1>", lambda _e: webbrowser.open("https://www.instagram.com/krishna_shade/"))

        self._splash_bar = ctk.CTkProgressBar(card, width=220, height=6, mode="indeterminate", progress_color=ACCENT_BLUE)
        self._splash_bar.pack()
        self._splash_bar.start()
        self._splash.lift()

    def _finish_loading_screen(self):
        if hasattr(self, "_splash_bar"):
            self._splash_bar.stop()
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
        win = ctk.CTkToplevel(self.root)
        win.title(f"{APP_NAME} — Quick Start Guide")
        win.geometry("640x520")
        win.configure(fg_color=BG_WINDOW)
        win.transient(self.root)

        wrap = ctk.CTkFrame(win, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=22, pady=20)

        ctk.CTkLabel(wrap, text=f"Welcome to {APP_NAME}", font=ctk.CTkFont(size=20, weight="bold"), text_color=TEXT_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(wrap, text="All-in-one YP3, 4K Video, YouTube & Spotify Playlist Suite (Built-in FFmpeg)", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED).pack(anchor="w", pady=(2, 14))

        scroll = ctk.CTkScrollableFrame(wrap, fg_color=BG_PANEL, corner_radius=12)
        scroll.pack(fill="both", expand=True)

        steps = [
            ("1. From Computer", "Add video files or entire folders. Set your default format (YP3 128×160 AVI, 360p–4K MP4, 30/60 FPS, or MP3/M4A/WAV) or customize each video's trim range & format with Options."),
            ("2. YouTube Tab", "Search with All, Artist, Videos, or Playlist filters (100+ results with Load More). Preview videos before downloading or paste a YouTube playlist URL to save all tracks into a .zip."),
            ("3. Spotify Tab", "Paste a public Spotify playlist link to load all tracks in order, preview tracks, and export the entire playlist into a named .zip archive."),
            ("4. Built-In Tools", "Use the Tools tab for lossless MP4 Repair & Remux, Music Library Cleanup (tag-based renaming), and the MP3 Name Fixer Web UI — zero terminal setup required."),
        ]
        for title, desc in steps:
            card = ctk.CTkFrame(scroll, fg_color=BG_CARD, corner_radius=10, border_width=1, border_color=BORDER_SUBTLE)
            card.pack(fill="x", padx=8, pady=6)
            ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT_PRIMARY).pack(anchor="w", padx=14, pady=(10, 2))
            ctk.CTkLabel(card, text=desc, font=ctk.CTkFont(size=12), text_color=TEXT_MUTED, wraplength=540, justify="left").pack(anchor="w", padx=14, pady=(0, 10))

        bottom = ctk.CTkFrame(wrap, fg_color="transparent")
        bottom.pack(fill="x", pady=(14, 0))
        hide_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(bottom, text="Don't show automatically on startup", variable=hide_var, text_color=TEXT_MUTED).pack(side="left")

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

        ctk.CTkButton(bottom, text="Get Started", command=close_guide, fg_color=ACCENT_BLUE, hover_color=ACCENT_BLUE_HOVER, corner_radius=8).pack(side="right")

    def _build_ui(self):
        # Top Header
        header = ctk.CTkFrame(self.root, fg_color=BG_PANEL, corner_radius=0, height=70)
        header.pack(fill="x")
        header.pack_propagate(False)

        brand_box = ctk.CTkFrame(header, fg_color="transparent")
        brand_box.pack(side="left", padx=18, pady=10)
        if HAS_PIL:
            try:
                img = Image.open(resource_path("logo.png")).convert("RGBA")
                self._hdr_logo = ctk.CTkImage(light_image=img, dark_image=img, size=(40, 40))
                ctk.CTkLabel(brand_box, image=self._hdr_logo, text="").pack(side="left", padx=(0, 12))
            except Exception:
                pass

        title_col = ctk.CTkFrame(brand_box, fg_color="transparent")
        title_col.pack(side="left")
        ctk.CTkLabel(title_col, text=APP_NAME, font=ctk.CTkFont(size=18, weight="bold"), text_color=TEXT_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(title_col, text=f"v{APP_VERSION} · Built by Krishna (@krishna_shade)", font=ctk.CTkFont(size=11), text_color=TEXT_MUTED).pack(anchor="w")

        # Mode Switcher
        self.mode_switcher = ctk.CTkSegmentedButton(
            header,
            values=["From Computer", "YouTube", "Spotify", "Tools"],
            variable=self.active_mode_var,
            command=self._on_mode_change,
            selected_color=ACCENT_BLUE,
            selected_hover_color=ACCENT_BLUE_HOVER,
            unselected_color=BG_CARD,
            unselected_hover_color=BG_ELEVATED,
            fg_color=BG_CARD,
            font=ctk.CTkFont(size=12, weight="bold"),
            height=34,
        )
        self.mode_switcher.pack(side="left", padx=28)

        # Status & Guide on right
        right_hdr = ctk.CTkFrame(header, fg_color="transparent")
        right_hdr.pack(side="right", padx=18)

        tools_ready = bool(self.ffmpeg_bin and self._ytdlp_ready())
        bundled = is_bundled_bin(self.ffmpeg_bin)
        badge_text = "● All Tools Built-In" if (tools_ready and bundled) else ("● FFmpeg & yt-dlp Ready" if tools_ready else "● Missing FFmpeg")
        badge_color = "#132E22" if tools_ready else "#3B181E"
        badge_fg = ACCENT_GREEN if tools_ready else ACCENT_RED

        badge = ctk.CTkLabel(
            right_hdr,
            text=badge_text,
            fg_color=badge_color,
            text_color=badge_fg,
            corner_radius=999,
            padx=12,
            pady=4,
            font=ctk.CTkFont(size=11, weight="bold"),
        )
        badge.pack(side="right", padx=(10, 0))

        ctk.CTkButton(
            right_hdr,
            text="Quick Start Guide",
            command=self.show_guide_dialog,
            fg_color=BG_CARD,
            hover_color=BG_ELEVATED,
            border_width=1,
            border_color=BORDER_SUBTLE,
            width=124,
            height=32,
        ).pack(side="right")

        # Main workspace: Active Tab (left) + Persistent Downloads Sidebar (right)
        workspace = ctk.CTkFrame(self.root, fg_color="transparent")
        workspace.pack(fill="both", expand=True, padx=14, pady=12)

        self.main_container = ctk.CTkFrame(workspace, fg_color=BG_PANEL, corner_radius=14, border_width=1, border_color=BORDER_SUBTLE)
        self.main_container.pack(side="left", fill="both", expand=True, padx=(0, 12))

        self.sidebar = ctk.CTkFrame(workspace, fg_color=BG_PANEL, corner_radius=14, border_width=1, border_color=BORDER_SUBTLE, width=310)
        self.sidebar.pack(side="right", fill="y")
        self.sidebar.pack_propagate(False)
        self._build_sidebar()

        # Build the 4 pages inside main_container
        self.pages: dict[str, ctk.CTkFrame] = {
            "From Computer": ctk.CTkFrame(self.main_container, fg_color="transparent"),
            "YouTube": ctk.CTkFrame(self.main_container, fg_color="transparent"),
            "Spotify": ctk.CTkFrame(self.main_container, fg_color="transparent"),
            "Tools": ctk.CTkFrame(self.main_container, fg_color="transparent"),
        }

        self._build_local_page(self.pages["From Computer"])
        self.yt_widgets = self._build_online_page(self.pages["YouTube"], platform="youtube")
        self.sp_widgets = self._build_online_page(self.pages["Spotify"], platform="spotify")
        self._build_tools_page(self.pages["Tools"])

        self._on_mode_change("From Computer")

    def _on_mode_change(self, value: str):
        for page in self.pages.values():
            page.pack_forget()
        self.pages[value].pack(fill="both", expand=True, padx=14, pady=14)

    def _build_sidebar(self):
        hdr = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(14, 8))
        ctk.CTkLabel(hdr, text="Downloads Queue", font=ctk.CTkFont(size=14, weight="bold"), text_color=TEXT_PRIMARY).pack(side="left")
        ctk.CTkButton(
            hdr,
            text="Clear Done",
            command=self.clear_done_queue,
            fg_color="transparent",
            hover_color=BG_ELEVATED,
            text_color=TEXT_MUTED,
            width=76,
            height=26,
            font=ctk.CTkFont(size=11),
        ).pack(side="right")

        folder_bar = ctk.CTkFrame(self.sidebar, fg_color=BG_CARD, corner_radius=10)
        folder_bar.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkLabel(folder_bar, text="Save Folder:", font=ctk.CTkFont(size=11, weight="bold"), text_color=TEXT_MUTED).pack(anchor="w", padx=10, pady=(8, 2))
        row = ctk.CTkFrame(folder_bar, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=(0, 8))
        self.out_lbl = ctk.CTkLabel(row, textvariable=self.output_dir_var, font=ctk.CTkFont(size=11), text_color=TEXT_PRIMARY, anchor="w")
        self.out_lbl.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(row, text="Change", width=62, height=24, command=self.choose_output_dir, fg_color=BG_ELEVATED, hover_color=ACCENT_BLUE).pack(side="right", padx=(4, 0))
        ctk.CTkButton(row, text="Open", width=50, height=24, command=self.open_output_dir, fg_color=BG_ELEVATED, hover_color=ACCENT_BLUE).pack(side="right", padx=(4, 0))

        self.queue_scroll = ctk.CTkScrollableFrame(self.sidebar, fg_color="transparent")
        self.queue_scroll.pack(fill="both", expand=True, padx=8, pady=(0, 10))
        self.queue_empty_lbl = ctk.CTkLabel(
            self.queue_scroll,
            text="No downloads queued yet.\nSearch YouTube or load a Spotify playlist to begin.",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
            wraplength=240,
            justify="center",
        )
        self.queue_empty_lbl.pack(pady=60)

    def _upsert_queue_card(self, qid: str, title: str, state: str, progress: float | None = None):
        if hasattr(self, "queue_empty_lbl") and self.queue_empty_lbl.winfo_exists():
            self.queue_empty_lbl.pack_forget()
        if qid not in self.queue_widgets:
            card = ctk.CTkFrame(self.queue_scroll, fg_color=BG_CARD, corner_radius=10, border_width=1, border_color=BORDER_SUBTLE)
            card.pack(fill="x", padx=4, pady=4)
            t_lbl = ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=12, weight="bold"), text_color=TEXT_PRIMARY, anchor="w", wraplength=245, justify="left")
            t_lbl.pack(anchor="w", padx=10, pady=(8, 4))
            s_lbl = ctk.CTkLabel(card, text=state, font=ctk.CTkFont(size=11), text_color=TEXT_MUTED, anchor="w")
            s_lbl.pack(anchor="w", padx=10, pady=(0, 6))
            p_bar = ctk.CTkProgressBar(card, height=5, progress_color=ACCENT_BLUE)
            p_bar.set(0)
            self.queue_widgets[qid] = {"card": card, "title": t_lbl, "state": s_lbl, "bar": p_bar}

        w = self.queue_widgets[qid]
        color = ACCENT_GREEN if state == "Done" else (ACCENT_RED if state in ("Failed", "Missing tools") else TEXT_MUTED)
        w["state"].configure(text=state, text_color=color)
        if progress is not None:
            if not w["bar"].winfo_ismapped():
                w["bar"].pack(fill="x", padx=10, pady=(0, 8))
            w["bar"].set(max(0.0, min(1.0, progress)))
        elif state == "Done":
            w["bar"].configure(progress_color=ACCENT_GREEN)
            w["bar"].set(1.0)
            if not w["bar"].winfo_ismapped():
                w["bar"].pack(fill="x", padx=10, pady=(0, 8))

    def clear_done_queue(self):
        for qid in list(self.queue_widgets.keys()):
            if self.queue_widgets[qid]["state"].cget("text") == "Done":
                self.queue_widgets[qid]["card"].destroy()
                del self.queue_widgets[qid]

    # MARK: - Local Tab

    def _build_local_page(self, parent: ctk.CTkFrame):
        # Defaults row
        defaults = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER_SUBTLE)
        defaults.pack(fill="x", pady=(0, 10))

        row1 = ctk.CTkFrame(defaults, fg_color="transparent")
        row1.pack(fill="x", padx=12, pady=10)

        ctk.CTkLabel(row1, text="Format:", font=ctk.CTkFont(size=12, weight="bold"), text_color=TEXT_MUTED).pack(side="left", padx=(0, 6))
        ctk.CTkOptionMenu(row1, values=PRESETS, variable=self.preset_var, command=lambda _v: self._update_yp3_detail_control(), width=185, fg_color=BG_ELEVATED, button_color=ACCENT_BLUE).pack(side="left", padx=(0, 12))

        ctk.CTkLabel(row1, text="YP3 Detail:", font=ctk.CTkFont(size=12, weight="bold"), text_color=TEXT_MUTED).pack(side="left", padx=(0, 6))
        self.yp3_detail_menu = ctk.CTkOptionMenu(row1, values=["Standard", "Enhanced Detail"], variable=self.yp3_detail_var, width=145, fg_color=BG_ELEVATED, button_color=ACCENT_BLUE)
        self.yp3_detail_menu.pack(side="left", padx=(0, 12))

        ctk.CTkLabel(row1, text="FPS:", font=ctk.CTkFont(size=12, weight="bold"), text_color=TEXT_MUTED).pack(side="left", padx=(0, 6))
        ctk.CTkOptionMenu(row1, values=FPS_OPTIONS, variable=self.fps_var, width=120, fg_color=BG_ELEVATED, button_color=ACCENT_BLUE).pack(side="left", padx=(0, 12))

        ctk.CTkLabel(row1, text="Audio:", font=ctk.CTkFont(size=12, weight="bold"), text_color=TEXT_MUTED).pack(side="left", padx=(0, 6))
        ctk.CTkOptionMenu(row1, values=BITRATES, variable=self.bitrate_var, width=90, fg_color=BG_ELEVATED, button_color=ACCENT_BLUE).pack(side="left")

        # Actions bar
        bar = ctk.CTkFrame(parent, fg_color="transparent")
        bar.pack(fill="x", pady=(0, 10))
        ctk.CTkButton(bar, text="+ Add Videos…", command=self.add_local_videos, fg_color=ACCENT_BLUE, hover_color=ACCENT_BLUE_HOVER, width=126).pack(side="left", padx=(0, 8))
        ctk.CTkButton(bar, text="Add Folder…", command=self.add_local_folder, fg_color=BG_CARD, hover_color=BG_ELEVATED, border_width=1, border_color=BORDER_SUBTLE, width=116).pack(side="left", padx=(0, 8))
        ctk.CTkButton(bar, text="Clear List", command=self.clear_local, fg_color=BG_CARD, hover_color=BG_ELEVATED, border_width=1, border_color=BORDER_SUBTLE, width=96).pack(side="left")

        self.convert_local_btn = ctk.CTkButton(
            bar,
            text="▶ Convert All",
            command=self.convert_local_all,
            fg_color=ACCENT_GREEN,
            hover_color="#16A34A",
            text_color="#06210E",
            font=ctk.CTkFont(size=13, weight="bold"),
            width=140,
        )
        self.convert_local_btn.pack(side="right")

        self.local_scroll = ctk.CTkScrollableFrame(parent, fg_color=BG_WINDOW, corner_radius=12, border_width=1, border_color=BORDER_SUBTLE)
        self.local_scroll.pack(fill="both", expand=True)

        self.local_empty_box = ctk.CTkFrame(self.local_scroll, fg_color="transparent")
        self.local_empty_box.pack(expand=True, pady=120)
        ctk.CTkLabel(self.local_empty_box, text="Add MP4, MOV, MKV, AVI, WebM or Any Video Files", font=ctk.CTkFont(size=16, weight="bold"), text_color=TEXT_PRIMARY).pack()
        ctk.CTkLabel(self.local_empty_box, text="Click '+ Add Videos…' or 'Add Folder…' above. Customize trim range, format, and output name per video.", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED).pack(pady=(6, 0))

    def _update_yp3_detail_control(self):
        state = "normal" if self.preset_var.get() == PRESETS[0] else "disabled"
        self.yp3_detail_menu.configure(state=state)

    def choose_output_dir(self):
        chosen = filedialog.askdirectory(title="Select Output Folder")
        if chosen:
            self.output_dir_var.set(chosen)

    def open_output_dir(self):
        out_dir = Path(self.output_dir_var.get())
        out_dir.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(out_dir))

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
        if self.local_empty_box.winfo_ismapped():
            self.local_empty_box.pack_forget()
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

        card = ctk.CTkFrame(self.local_scroll, fg_color=BG_CARD, corner_radius=10, border_width=1, border_color=BORDER_SUBTLE)
        card.pack(fill="x", padx=6, pady=4)

        left = ctk.CTkFrame(card, fg_color="transparent")
        left.pack(side="left", fill="x", expand=True, padx=12, pady=10)

        title_lbl = ctk.CTkLabel(left, text=f"{path.name}  →  {self._local_output_name(path, config)}", font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT_PRIMARY, anchor="w")
        title_lbl.pack(anchor="w")
        meta_lbl = ctk.CTkLabel(left, text=f"{config['preset']}  ·  {self._local_clip_label(config)}", font=ctk.CTkFont(size=11), text_color=TEXT_MUTED, anchor="w")
        meta_lbl.pack(anchor="w", pady=(2, 0))

        right = ctk.CTkFrame(card, fg_color="transparent")
        right.pack(side="right", padx=12)

        status_lbl = ctk.CTkLabel(right, text="Pending", fg_color=BG_ELEVATED, text_color=TEXT_MUTED, corner_radius=999, padx=10, pady=3, font=ctk.CTkFont(size=11, weight="bold"))
        status_lbl.pack(side="left", padx=(0, 8))

        ctk.CTkButton(right, text="Options", width=72, height=28, fg_color=BG_ELEVATED, hover_color=ACCENT_BLUE, command=lambda k=key: self.edit_local_options(k)).pack(side="left", padx=(0, 6))
        ctk.CTkButton(right, text="Preview", width=72, height=28, fg_color=BG_ELEVATED, hover_color=ACCENT_BLUE, command=lambda p=path: self._preview_path(str(p))).pack(side="left", padx=(0, 6))
        ctk.CTkButton(right, text="✕", width=30, height=28, fg_color="transparent", hover_color="#3B181E", text_color=TEXT_MUTED, command=lambda k=key: self._remove_local_row(k)).pack(side="left")

        self.local_row_widgets[key] = {"card": card, "title": title_lbl, "meta": meta_lbl, "status": status_lbl}

    def _remove_local_row(self, key: str):
        if key in self.local_active_paths:
            return
        if key in self.local_row_widgets:
            self.local_row_widgets[key]["card"].destroy()
            del self.local_row_widgets[key]
        self.local_jobs.pop(key, None)
        if not self.local_jobs and not self.local_empty_box.winfo_ismapped():
            self.local_empty_box.pack(expand=True, pady=120)

    def clear_local(self):
        if self.local_active_paths:
            messagebox.showinfo("Conversion Running", "Wait for active conversions to finish before clearing.")
            return
        for key in list(self.local_row_widgets.keys()):
            self.local_row_widgets[key]["card"].destroy()
        self.local_row_widgets.clear()
        self.local_jobs.clear()
        self.local_files.clear()
        if not self.local_empty_box.winfo_ismapped():
            self.local_empty_box.pack(expand=True, pady=120)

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

    def edit_local_options(self, key: str):
        if key in self.local_active_paths or key not in self.local_jobs:
            return
        current = dict(self.local_jobs[key])
        path = Path(current["source"])

        dlg = ctk.CTkToplevel(self.root)
        dlg.title("Video Options")
        dlg.geometry("500x540")
        dlg.configure(fg_color=BG_WINDOW)
        dlg.transient(self.root)
        dlg.grab_set()

        frame = ctk.CTkFrame(dlg, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=20, pady=18)

        ctk.CTkLabel(frame, text=path.name, font=ctk.CTkFont(size=15, weight="bold"), text_color=TEXT_PRIMARY, wraplength=440).pack(anchor="w", pady=(0, 12))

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

        ctk.CTkLabel(frame, text="Output Name (without extension)", font=ctk.CTkFont(size=12, weight="bold"), text_color=TEXT_MUTED).pack(anchor="w")
        ctk.CTkEntry(frame, textvariable=name_var, fg_color=BG_CARD, border_color=BORDER_SUBTLE).pack(fill="x", pady=(4, 12))

        grid = ctk.CTkFrame(frame, fg_color=BG_CARD, corner_radius=10)
        grid.pack(fill="x", pady=(0, 12))

        for r, (lbl, var, vals) in enumerate([
            ("Format", format_var, PRESETS),
            ("YP3 Detail", detail_var, ["Standard", "Enhanced Detail"]),
            ("Frame Rate", fps_var, FPS_OPTIONS),
            ("Audio Bitrate", bitrate_var, BITRATES),
        ]):
            ctk.CTkLabel(grid, text=lbl, text_color=TEXT_MUTED).grid(row=r, column=0, sticky="w", padx=12, pady=6)
            ctk.CTkOptionMenu(grid, values=vals, variable=var, fg_color=BG_ELEVATED, button_color=ACCENT_BLUE, width=220).grid(row=r, column=1, sticky="ew", padx=12, pady=6)
        grid.columnconfigure(1, weight=1)

        trim_box = ctk.CTkFrame(frame, fg_color=BG_CARD, corner_radius=10)
        trim_box.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(trim_box, text="Clip Range", font=ctk.CTkFont(size=12, weight="bold"), text_color=TEXT_MUTED).pack(anchor="w", padx=12, pady=(8, 4))
        ctk.CTkOptionMenu(trim_box, values=TRIM_MODES, variable=mode_var, fg_color=BG_ELEVATED, button_color=ACCENT_BLUE, width=220).pack(anchor="w", padx=12, pady=(0, 8))

        trow = ctk.CTkFrame(trim_box, fg_color="transparent")
        trow.pack(anchor="w", padx=12, pady=(0, 10))
        ctk.CTkLabel(trow, text="From:").pack(side="left", padx=(0, 4))
        ctk.CTkEntry(trow, textvariable=start_min_var, width=46).pack(side="left")
        ctk.CTkLabel(trow, text="m :").pack(side="left", padx=2)
        ctk.CTkEntry(trow, textvariable=start_sec_var, width=46).pack(side="left")
        ctk.CTkLabel(trow, text="s   To:").pack(side="left", padx=(4, 4))
        ctk.CTkEntry(trow, textvariable=end_min_var, width=46).pack(side="left")
        ctk.CTkLabel(trow, text="m :").pack(side="left", padx=2)
        ctk.CTkEntry(trow, textvariable=end_sec_var, width=46).pack(side="left")
        ctk.CTkLabel(trow, text="s").pack(side="left", padx=(2, 0))

        def save_options():
            def read_time(m_raw: str, s_raw: str, label: str) -> float:
                try:
                    m_val, s_val = int(m_raw), int(s_raw)
                except ValueError as exc:
                    raise ValueError(f"Enter {label} as minutes and seconds.") from exc
                if m_val < 0 or not 0 <= s_val < 60:
                    raise ValueError("Minutes must be >= 0 and seconds between 0 and 59.")
                return float(m_val * 60 + s_val)

            mode = mode_var.get()
            try:
                if mode == TRIM_MODES[0]:
                    ts, te = None, None
                elif mode == TRIM_MODES[1]:
                    ts = read_time(start_min_var.get(), start_sec_var.get(), "start")
                    te = read_time(end_min_var.get(), end_sec_var.get(), "end")
                    if te <= ts:
                        raise ValueError("End time must be after start time.")
                elif mode == TRIM_MODES[2]:
                    ts, te = read_time(start_min_var.get(), start_sec_var.get(), "start"), None
                else:
                    ts, te = 0.0, read_time(end_min_var.get(), end_sec_var.get(), "end")
                    if te <= 0:
                        raise ValueError("End time must be > 0.")
            except ValueError as exc:
                messagebox.showerror("Check Clip Range", str(exc), parent=dlg)
                return

            self.local_jobs[key].update({
                "output_name": sanitize_filename(name_var.get().strip(), path.stem),
                "preset": format_var.get(),
                "bitrate": bitrate_var.get(),
                "fps": fps_var.get(),
                "yp3_detail": detail_var.get(),
                "trim_mode": mode,
                "trim_start": ts,
                "trim_end": te,
            })
            cfg = self.local_jobs[key]
            w = self.local_row_widgets[key]
            w["title"].configure(text=f"{path.name}  →  {self._local_output_name(path, cfg)}")
            w["meta"].configure(text=f"{cfg['preset']}  ·  {self._local_clip_label(cfg)}")
            dlg.destroy()

        btns = ctk.CTkFrame(frame, fg_color="transparent")
        btns.pack(fill="x", side="bottom", pady=(8, 0))
        ctk.CTkButton(btns, text="Cancel", command=dlg.destroy, fg_color=BG_CARD, hover_color=BG_ELEVATED, width=90).pack(side="right")
        ctk.CTkButton(btns, text="Save Options", command=save_options, fg_color=ACCENT_BLUE, hover_color=ACCENT_BLUE_HOVER, width=120).pack(side="right", padx=(0, 8))

    def _preview_path(self, path_or_url: str):
        if self.ffplay_bin:
            subprocess.Popen(
                [self.ffplay_bin, "-window_title", "PocketMedia Preview", "-autoexit", path_or_url],
                env=subprocess_env(self.ffmpeg_bin),
                creationflags=subprocess_flags(),
            )
        elif os.name == "nt" and Path(path_or_url).exists():
            os.startfile(path_or_url)
        else:
            messagebox.showinfo("Preview", "ffplay was not found to stream this preview.")

    def convert_local_all(self):
        if not self.ffmpeg_bin:
            messagebox.showerror("FFmpeg Missing", "FFmpeg was not found.")
            return
        out_dir = Path(self.output_dir_var.get())
        out_dir.mkdir(parents=True, exist_ok=True)
        pending = [k for k in list(self.local_jobs.keys()) if k not in self.local_active_paths]
        if not pending:
            return
        self.convert_local_btn.configure(state="disabled")

        for key in pending:
            config = dict(self.local_jobs[key])
            path = Path(config["source"])
            out_path = out_dir / self._local_output_name(path, config)
            self.local_active_paths.add(key)
            if key in self.local_row_widgets:
                self.local_row_widgets[key]["status"].configure(text="Converting…", text_color=ACCENT_BLUE)

            def worker(src=path, dst=out_path, opt=config, row_key=key):
                args = build_ffmpeg_args(
                    self.ffmpeg_bin, str(src), str(dst), opt["preset"], opt["bitrate"],
                    opt["fps"], opt.get("trim_start"), opt.get("trim_end"), opt["yp3_detail"]
                )
                try:
                    proc = subprocess.run(args, capture_output=True, creationflags=subprocess_flags())
                    ok = proc.returncode == 0
                except Exception:
                    ok = False

                def finish():
                    if row_key in self.local_row_widgets:
                        self.local_row_widgets[row_key]["status"].configure(
                            text="Done" if ok else "Failed",
                            text_color=ACCENT_GREEN if ok else ACCENT_RED,
                        )
                    self.local_active_paths.discard(row_key)
                    if not self.local_active_paths:
                        self.convert_local_btn.configure(state="normal")

                self.root.after(0, finish)

            self.local_executor.submit(worker)

    # MARK: - YouTube & Spotify Pages

    def _build_online_page(self, parent: ctk.CTkFrame, platform: str) -> dict:
        top = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER_SUBTLE)
        top.pack(fill="x", pady=(0, 10))

        row = ctk.CTkFrame(top, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=10)

        q_var = self.yt_query_var if platform == "youtube" else self.sp_query_var
        if platform == "youtube":
            ctk.CTkOptionMenu(row, values=FILTER_OPTIONS, variable=self.yt_filter_var, width=105, fg_color=BG_ELEVATED, button_color=ACCENT_BLUE).pack(side="left", padx=(0, 8))
            placeholder = "Search YouTube videos, artists, playlists, or paste a playlist URL…"
            btn_text = "Search"
        else:
            placeholder = "Paste a public Spotify playlist link (https://open.spotify.com/playlist/…)…"
            btn_text = "Load Playlist"

        entry = ctk.CTkEntry(row, textvariable=q_var, placeholder_text=placeholder, fg_color=BG_WINDOW, border_color=BORDER_SUBTLE)
        entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        entry.bind("<Return>", lambda _e: self.perform_search(platform))

        ctk.CTkButton(row, text=btn_text, command=lambda: self.perform_search(platform), fg_color=ACCENT_BLUE, hover_color=ACCENT_BLUE_HOVER, width=116).pack(side="left", padx=(0, 8))

        zip_btn = ctk.CTkButton(row, text="Download All as ZIP", command=lambda: self.download_playlist_zip(platform), fg_color=ACCENT_GREEN, hover_color="#16A34A", text_color="#06210E", font=ctk.CTkFont(size=12, weight="bold"), state="disabled", width=155)
        zip_btn.pack(side="left")

        scroll = ctk.CTkScrollableFrame(parent, fg_color=BG_WINDOW, corner_radius=12, border_width=1, border_color=BORDER_SUBTLE)
        scroll.pack(fill="both", expand=True)

        empty_msg = (
            "Search YouTube above (100+ results with Load More), preview at full quality, or paste a YouTube playlist URL."
            if platform == "youtube"
            else "1. Open Spotify → Share → Copy link to playlist.\n2. Paste the link above and click Load Playlist.\n3. Click 'Download All as ZIP' to save tracks in order."
        )
        empty_lbl = ctk.CTkLabel(scroll, text=empty_msg, font=ctk.CTkFont(size=13), text_color=TEXT_MUTED, justify="center")
        empty_lbl.pack(pady=110)

        bottom = ctk.CTkFrame(parent, fg_color="transparent")
        bottom.pack(fill="x", pady=(8, 0))
        count_lbl = ctk.CTkLabel(bottom, text="0 results", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED)
        count_lbl.pack(side="left")
        load_more_btn = ctk.CTkButton(
            bottom,
            text="Load More (+100)",
            command=lambda: self.load_more(platform),
            fg_color=BG_CARD,
            hover_color=BG_ELEVATED,
            border_width=1,
            border_color=BORDER_SUBTLE,
            state="disabled",
            width=140,
        )
        if platform == "youtube":
            load_more_btn.pack(side="right")

        return {"scroll": scroll, "empty": empty_lbl, "zip_btn": zip_btn, "load_more": load_more_btn, "count_lbl": count_lbl}

    def perform_search(self, platform: str):
        query = (self.yt_query_var if platform == "youtube" else self.sp_query_var).get().strip()
        if not query:
            return
        flt = self.yt_filter_var.get() if platform == "youtube" else "All"
        w = self.yt_widgets if platform == "youtube" else self.sp_widgets

        for child in list(w["scroll"].winfo_children()):
            if child != w["empty"]:
                child.destroy()
        if w["empty"].winfo_ismapped():
            w["empty"].pack_forget()

        if platform == "youtube":
            self.yt_results.clear()
            self.yt_playlist_title = None
            self.yt_end = 100
        else:
            self.sp_results.clear()
            self.sp_playlist_title = None

        w["zip_btn"].configure(state="disabled")
        w["load_more"].configure(state="disabled")
        w["count_lbl"].configure(text="Searching…")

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
                err = str(exc)
                self.root.after(0, lambda: (w["count_lbl"].configure(text="Search failed"), messagebox.showerror("Search Error", err)))

        threading.Thread(target=task, daemon=True).start()

    def load_more(self, platform: str):
        query = self.yt_query_var.get().strip()
        if not query or platform != "youtube":
            return
        flt = self.yt_filter_var.get()
        start = self.yt_end + 1
        end = start + 99
        self.yt_end = end

        def task():
            try:
                _, items = self._ytdlp_search_page(query, flt, start, end)
                self.root.after(0, lambda: self._populate_results(platform, None, items, append=True))
            except Exception:
                pass

        threading.Thread(target=task, daemon=True).start()

    def _populate_results(self, platform: str, playlist_title: str | None, items: list[dict], append: bool):
        w = self.yt_widgets if platform == "youtube" else self.sp_widgets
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

            card = ctk.CTkFrame(w["scroll"], fg_color=BG_CARD, corner_radius=10, border_width=1, border_color=BORDER_SUBTLE)
            card.pack(fill="x", padx=6, pady=4)

            thumb_lbl = ctk.CTkLabel(card, text="▶", width=112, height=63, fg_color=BG_ELEVATED, corner_radius=8)
            thumb_lbl.pack(side="left", padx=10, pady=8)

            info = ctk.CTkFrame(card, fg_color="transparent")
            info.pack(side="left", fill="both", expand=True, padx=(4, 8), pady=8)

            prefix = f"{idx + 1:02d}. " if platform == "spotify" else ""
            ctk.CTkLabel(info, text=f"{prefix}{item['title']}", font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT_PRIMARY, anchor="w", wraplength=420, justify="left").pack(anchor="w")
            dur = "PLAYLIST" if item.get("is_playlist") else item.get("duration_str", "--:--")
            ctk.CTkLabel(info, text=f"{item['channel']}  ·  {dur}", font=ctk.CTkFont(size=11), text_color=TEXT_MUTED, anchor="w").pack(anchor="w", pady=(3, 0))

            btns = ctk.CTkFrame(card, fg_color="transparent")
            btns.pack(side="right", padx=10)
            if item.get("is_playlist"):
                ctk.CTkButton(btns, text="Open Playlist", width=115, fg_color=ACCENT_BLUE, hover_color=ACCENT_BLUE_HOVER, command=lambda it=item: self._open_playlist_item(platform, it)).pack(side="left")
            else:
                ctk.CTkButton(btns, text="Preview", width=78, fg_color=BG_ELEVATED, hover_color=ACCENT_BLUE, command=lambda it=item: self._preview_online_item(it)).pack(side="left", padx=(0, 6))
                ctk.CTkButton(btns, text="Download", width=92, fg_color=ACCENT_BLUE, hover_color=ACCENT_BLUE_HOVER, command=lambda it=item: self._prompt_download_item(it)).pack(side="left")

            if HAS_PIL and item.get("thumb"):
                threading.Thread(target=self._load_thumb, args=(thumb_lbl, f"{platform}_{idx}", item["thumb"]), daemon=True).start()

        pl_active = self.yt_playlist_title if platform == "youtube" else self.sp_playlist_title
        if pl_active and store:
            w["zip_btn"].configure(state="normal")
        if platform == "youtube":
            w["load_more"].configure(state="normal" if (store and not playlist_title) else "disabled")
        w["count_lbl"].configure(text=f"{len(store)} results")

    def _load_thumb(self, label: ctk.CTkLabel, key: str, url: str):
        try:
            data = urllib.request.urlopen(url, timeout=8).read()
            img = Image.open(io.BytesIO(data)).convert("RGB")
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(112, 63))
            self.root.after(0, lambda: self._attach_thumb(label, key, ctk_img))
        except Exception:
            pass

    def _attach_thumb(self, label: ctk.CTkLabel, key: str, ctk_img: ctk.CTkImage):
        if label.winfo_exists():
            self.thumb_cache[key] = ctk_img
            label.configure(image=ctk_img, text="")

    def _open_playlist_item(self, platform: str, item: dict):
        (self.yt_query_var if platform == "youtube" else self.sp_query_var).set(item["url"])
        self.perform_search(platform)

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
        if not self._ytdlp_ready():
            raise RuntimeError("yt-dlp is missing.")
        args = [target, "--proxy", "", "--dump-json", "--flat-playlist", "--no-warnings", "--ignore-errors"]
        if start is not None:
            args += ["--playlist-start", str(start)]
        if end is not None:
            args += ["--playlist-end", str(end)]

        proc = subprocess.run(
            self._ytdlp_cmd(args),
            capture_output=True,
            text=True,
            env=subprocess_env(self.ffmpeg_bin),
            creationflags=subprocess_flags(),
        )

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
                raise RuntimeError("Paste a valid Spotify playlist link (open.spotify.com/playlist/…).")
            pid = match.group(1)
        req = urllib.request.Request(f"https://open.spotify.com/embed/playlist/{pid}", headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", errors="ignore")
        match = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html)
        if not match:
            raise RuntimeError("Could not load this Spotify playlist. Make sure it is public and your network allows Spotify.")
        entity = json.loads(match.group(1))["props"]["pageProps"]["state"]["data"]["entity"]
        title = entity.get("name") or entity.get("title") or "Spotify Playlist"
        cover_sources = (entity.get("coverArt") or {}).get("sources") or []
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

    def _preview_online_item(self, item: dict):
        if not self._ytdlp_ready() or not self.ffplay_bin:
            messagebox.showinfo("Preview Unavailable", "ffplay or yt-dlp is required to stream previews.")
            return

        def task():
            target = item["url"]
            if item.get("fallback_query"):
                _, found = self._ytdlp_dump(f"ytsearch1:{item['fallback_query']}")
                if found:
                    target = found[0]["url"]
            proc = subprocess.run(
                self._ytdlp_cmd(["--proxy", "", "--no-warnings", "-f", "b[ext=mp4]/18/22/b", "-g", target]),
                capture_output=True,
                text=True,
                env=subprocess_env(self.ffmpeg_bin),
                creationflags=subprocess_flags(),
            )
            stream_url = proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else None
            if stream_url:
                self.root.after(0, lambda u=stream_url: self._preview_path(u))

        threading.Thread(target=task, daemon=True).start()

    def _prompt_download_item(self, item: dict):
        dlg = ctk.CTkToplevel(self.root)
        dlg.title("Download Options")
        dlg.geometry("420x280")
        dlg.configure(fg_color=BG_WINDOW)
        dlg.transient(self.root)
        dlg.grab_set()

        frame = ctk.CTkFrame(dlg, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=20, pady=18)

        p_var = tk.StringVar(value=self.preset_var.get())
        f_var = tk.StringVar(value=self.fps_var.get())
        b_var = tk.StringVar(value=self.bitrate_var.get())

        ctk.CTkLabel(frame, text=item["title"], font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT_PRIMARY, wraplength=370).pack(anchor="w", pady=(0, 14))

        grid = ctk.CTkFrame(frame, fg_color=BG_CARD, corner_radius=10)
        grid.pack(fill="x")
        for r, (lbl, var, vals) in enumerate([("Format", p_var, PRESETS), ("FPS", f_var, FPS_OPTIONS), ("Audio Bitrate", b_var, BITRATES)]):
            ctk.CTkLabel(grid, text=lbl, text_color=TEXT_MUTED).grid(row=r, column=0, sticky="w", padx=12, pady=7)
            ctk.CTkOptionMenu(grid, values=vals, variable=var, fg_color=BG_ELEVATED, button_color=ACCENT_BLUE, width=210).grid(row=r, column=1, sticky="ew", padx=12, pady=7)
        grid.columnconfigure(1, weight=1)

        def confirm():
            self.preset_var.set(p_var.get())
            self.fps_var.set(f_var.get())
            self.bitrate_var.set(b_var.get())
            qid = f"q_{item['id']}"
            self._upsert_queue_card(qid, item["title"], "Queued", 0.0)
            self.download_executor.submit(self._download_and_convert_item, qid, item, None, "", p_var.get(), b_var.get(), f_var.get())
            dlg.destroy()

        btns = ctk.CTkFrame(frame, fg_color="transparent")
        btns.pack(fill="x", side="bottom", pady=(14, 0))
        ctk.CTkButton(btns, text="Cancel", command=dlg.destroy, fg_color=BG_CARD, hover_color=BG_ELEVATED, width=90).pack(side="right")
        ctk.CTkButton(btns, text="Start Download", command=confirm, fg_color=ACCENT_BLUE, hover_color=ACCENT_BLUE_HOVER, width=130).pack(side="right", padx=(0, 8))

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
        if not self._ytdlp_ready() or not self.ffmpeg_bin:
            self.root.after(0, lambda: self._upsert_queue_card(qid, item["title"], "Missing tools"))
            return
        self.root.after(0, lambda: self._upsert_queue_card(qid, item["title"], "Downloading…", 0.25))
        tmp_dir = Path(tempfile.mkdtemp(prefix="pms_"))
        try:
            target = item["url"]
            if item.get("fallback_query"):
                _, found = self._ytdlp_dump(f"ytsearch1:{item['fallback_query']}")
                if not found:
                    raise RuntimeError("No audio match found")
                target = found[0]["url"]
            out_tmpl = str(tmp_dir / "raw.%(ext)s")
            dl_args = [
                "--proxy", "", "--no-warnings",
                "-f", "bv*[vcodec^=avc1][ext=mp4]+ba[ext=m4a]/bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b",
                "--merge-output-format", "mp4",
                "--ffmpeg-location", str(Path(self.ffmpeg_bin).resolve().parent),
                "-o", out_tmpl, target,
            ]
            dl = subprocess.run(
                self._ytdlp_cmd(dl_args),
                capture_output=True,
                env=subprocess_env(self.ffmpeg_bin),
                creationflags=subprocess_flags(),
            )
            raw_files = list(tmp_dir.glob("raw.*"))
            if dl.returncode != 0 or not raw_files:
                raise RuntimeError("Download failed")

            self.root.after(0, lambda: self._upsert_queue_card(qid, item["title"], "Converting…", 0.7))
            out_dir = dest_folder or Path(self.output_dir_var.get())
            out_dir.mkdir(parents=True, exist_ok=True)
            chosen_preset = preset or self.preset_var.get()
            chosen_bitrate = bitrate or self.bitrate_var.get()
            chosen_fps = fps or self.fps_var.get()
            suffix, ext = preset_suffix_and_ext(chosen_preset)
            out_name = f"{prefix}{sanitize_filename(item['title'])}{suffix}.{ext}"
            conv = subprocess.run(
                build_ffmpeg_args(self.ffmpeg_bin, str(raw_files[0]), str(out_dir / out_name), chosen_preset, chosen_bitrate, chosen_fps),
                capture_output=True,
                creationflags=subprocess_flags(),
            )
            state = "Done" if conv.returncode == 0 else "Failed"
            self.root.after(0, lambda s=state: self._upsert_queue_card(qid, item["title"], s, 1.0 if s == "Done" else None))
        except Exception:
            self.root.after(0, lambda: self._upsert_queue_card(qid, item["title"], "Failed"))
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
        preset, bitrate, fps = self.preset_var.get(), self.bitrate_var.get(), self.fps_var.get()

        def task():
            staging = Path(tempfile.mkdtemp(prefix="pms_zip_"))
            pl_folder = staging / playlist_name
            pl_folder.mkdir(parents=True, exist_ok=True)
            for idx, item in enumerate(items):
                qid = f"zip_{idx}_{item['id']}"
                self.root.after(0, lambda q=qid, t=item["title"]: self._upsert_queue_card(q, t, "Queued", 0.0))
                self._download_and_convert_item(qid, item, dest_folder=pl_folder, prefix=f"{idx + 1:02d} - ", preset=preset, bitrate=bitrate, fps=fps)

            zip_path = out_dir / f"{playlist_name}.zip"
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for file in sorted(pl_folder.iterdir()):
                    zf.write(file, arcname=f"{playlist_name}/{file.name}")
            shutil.rmtree(staging, ignore_errors=True)
            self.root.after(0, lambda: messagebox.showinfo("Playlist Ready", f"Saved: {zip_path}"))

        threading.Thread(target=task, daemon=True).start()

    # MARK: - Tools Page (MP4 Repair + MP3 Name Fixer)

    def _build_tools_page(self, parent: ctk.CTkFrame):
        card = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER_SUBTLE)
        card.pack(fill="x", pady=(0, 14))

        ctk.CTkLabel(card, text="MP4 Repair & Remux", font=ctk.CTkFont(size=16, weight="bold"), text_color=TEXT_PRIMARY).pack(anchor="w", padx=16, pady=(14, 2))
        ctk.CTkLabel(card, text="Repackage MKV or mislabeled videos as MP4 without losing quality.", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED).pack(anchor="w", padx=16, pady=(0, 12))

        self.remux_in_var = tk.StringVar()
        self.remux_out_var = tk.StringVar()
        self.remux_status_var = tk.StringVar(value="Select an input video and output MP4 path.")

        r1 = ctk.CTkFrame(card, fg_color="transparent")
        r1.pack(fill="x", padx=16, pady=4)
        ctk.CTkEntry(r1, textvariable=self.remux_in_var, placeholder_text="Input video…", fg_color=BG_WINDOW).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(r1, text="Choose Video…", command=self._choose_remux_input, width=120, fg_color=BG_ELEVATED).pack(side="right")

        r2 = ctk.CTkFrame(card, fg_color="transparent")
        r2.pack(fill="x", padx=16, pady=4)
        ctk.CTkEntry(r2, textvariable=self.remux_out_var, placeholder_text="Output MP4 path…", fg_color=BG_WINDOW).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(r2, text="Output…", command=self._choose_remux_output, width=120, fg_color=BG_ELEVATED).pack(side="right")

        ctk.CTkLabel(card, textvariable=self.remux_status_var, text_color=ACCENT_BLUE, font=ctk.CTkFont(size=12)).pack(anchor="w", padx=16, pady=(8, 10))
        ctk.CTkButton(card, text="Create MP4 · Copy Streams", command=self._run_remux, fg_color=ACCENT_BLUE, hover_color=ACCENT_BLUE_HOVER, width=190).pack(anchor="w", padx=16, pady=(0, 16))

        # MP3 Name Fixer card
        fixer_card = ctk.CTkFrame(parent, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER_SUBTLE)
        fixer_card.pack(fill="x")
        ctk.CTkLabel(fixer_card, text="MP3 Name Fixer", font=ctk.CTkFont(size=16, weight="bold"), text_color=TEXT_PRIMARY).pack(anchor="w", padx=16, pady=(14, 2))
        ctk.CTkLabel(fixer_card, text="Scan any folder or MP3 player SD card, remove downloader tags, and preview Song - Singer renames.", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED, wraplength=740, justify="left").pack(anchor="w", padx=16, pady=(0, 12))
        ctk.CTkButton(fixer_card, text="Open MP3 Name Fixer…", command=self._launch_mp3_fixer, fg_color=ACCENT_BLUE, hover_color=ACCENT_BLUE_HOVER, width=180).pack(anchor="w", padx=16, pady=(0, 16))

    def _choose_remux_input(self):
        path = filedialog.askopenfilename(title="Choose video to remux", filetypes=[("Video files", "*.mkv *.mp4 *.mov *.avi *.webm *.m4v"), ("All files", "*.*")])
        if path:
            self.remux_in_var.set(path)
            self.remux_out_var.set(str(Path(path).with_name(Path(path).stem + "_Fixed.mp4")))

    def _choose_remux_output(self):
        path = filedialog.asksaveasfilename(title="Save MP4 as", defaultextension=".mp4", filetypes=[("MP4 Video", "*.mp4")])
        if path:
            self.remux_out_var.set(path)

    def _run_remux(self):
        source, output = self.remux_in_var.get().strip(), self.remux_out_var.get().strip()
        if not self.ffmpeg_bin or not Path(source).is_file() or not output:
            messagebox.showerror("Choose Files", "Select a valid input video and output MP4 first.")
            return
        self.remux_status_var.set("Remuxing streams without re-encoding…")

        def worker():
            args = [self.ffmpeg_bin, "-y", "-i", source, "-map", "0:v:0", "-map", "0:a?", "-c", "copy", "-movflags", "+faststart", output]
            res = subprocess.run(args, capture_output=True, text=True, creationflags=subprocess_flags())
            if res.returncode == 0:
                self.root.after(0, lambda: self.remux_status_var.set(f"MP4 saved: {output}"))
            else:
                self.root.after(0, lambda: (self.remux_status_var.set("Stream copy failed. Use From Computer → MP4 format."), messagebox.showerror("Remux Failed", (res.stderr or "Error")[-1200:])))

        threading.Thread(target=worker, daemon=True).start()

    def _launch_mp3_fixer(self):
        script = resource_path("MP3-Name-Fixer") / "web_ui.py"
        if not script.exists():
            messagebox.showerror("Missing Tool", "MP3-Name-Fixer files are not present in this bundle.")
            return
        try:
            if getattr(sys, "frozen", False):
                subprocess.Popen([sys.executable, "--mp3-fixer"], creationflags=subprocess_flags())
            else:
                subprocess.Popen([sys.executable, "-u", str(script)], cwd=str(script.parent), creationflags=subprocess_flags())
        except Exception as exc:
            messagebox.showerror("Launch Error", str(exc))


if __name__ == "__main__":
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    app_root = ctk.CTk()
    app = PocketMediaStudioApp(app_root)
    app_root.mainloop()
