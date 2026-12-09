#!/usr/bin/env python3
"""Core library for scanning a drive/folder of MP3 files, detecting Spotify
downloader clutter and <Singer> - <Song> filenames (using ID3 tags to avoid
flipping <Song> - <Singer> files), previewing fixes, checking collisions, and
applying renames safely.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import os
import re
import struct
import unicodedata
from typing import Any, Callable

try:
    from mutagen.easyid3 import EasyID3  # type: ignore
except Exception:
    EasyID3 = None

SKIP_DIRS = {
    ".spotlight-v100",
    ".trashes",
    ".fseventsd",
    ".temporaryitems",
    "system volume information",
    "$recycle.bin",
}

PREFIX_RE = re.compile(
    r"^(?:"
    r"spotifydown\.com\s*-\s*"
    r"|spotidown\.app\s*-\s*"
    r"|spotidownloader\.com\s*-\s*"
    r"|\[spotdownloader\.com\]\s*"
    r")",
    re.IGNORECASE,
)

COPY_SUFFIX_RE = re.compile(r"(\s*-\s*Copy(?:\s*\(\d+\))?)$", re.IGNORECASE)
BOOSTED_SUFFIX_RE = re.compile(r"(_boosted)$", re.IGNORECASE)

# Version/subtitle patterns on the RIGHT side that belong to the song, not a singer
NON_SINGER_RIGHT_RE = re.compile(
    r"^(?:slowed(?:\s*\+\s*reverb)?|reverb|acoustic|cover|remix|live|lofi|"
    r"instrumental|radio edit|title track|original(?: version)?|duet|"
    r"female version|male version|from\s+[\"_\u201c].*|copy\s*\(\d+\))$",
    re.IGNORECASE,
)


@dataclass
class FixOptions:
    remove_prefixes: bool = True
    remove_suffixes: bool = True
    swap_singer_song: bool = True
    swap_unknown_dash: bool = False
    folders: list[str] | None = None


@dataclass
class ScannedFile:
    path: str
    folder: str
    filename: str
    artist: str = ""
    title: str = ""
    has_prefix: bool = False
    has_suffix: bool = False
    dash_order: str = "no_dash"  # singer_first | song_first | unknown | no_dash
    confidence: str = "none"  # id3 | heuristic | none


@dataclass
class PlanItem:
    path: str
    folder: str
    old_name: str
    new_name: str
    actions: list[str] = field(default_factory=list)
    dash_order: str = "no_dash"
    confidence: str = "none"
    artist: str = ""
    title: str = ""
    collision: bool = False
    collision_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def list_drives(volumes_root: str = "/Volumes") -> list[dict[str, str]]:
    """Return available mounted drives under /Volumes (and Home/Desktop shortcuts)."""
    drives: list[dict[str, str]] = []
    if os.name == "nt":
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            full = f"{letter}:\\"
            if os.path.isdir(full):
                drives.append({"name": f"{letter}: drive", "path": full})
        return drives
    if os.path.isdir(volumes_root):
        for name in sorted(os.listdir(volumes_root)):
            full = os.path.join(volumes_root, name)
            if name.startswith(".") or not os.path.isdir(full):
                continue
            drives.append({"name": name, "path": full})
    return drives


def _decode_id3_text(payload: bytes) -> str:
    if len(payload) <= 1:
        return ""
    enc = payload[0]
    raw = payload[1:]
    try:
        if enc == 0:
            txt = raw.decode("latin1", errors="ignore")
        elif enc == 1:
            txt = raw.decode("utf-16", errors="ignore")
        elif enc == 2:
            txt = raw.decode("utf-16-be", errors="ignore")
        else:
            txt = raw.decode("utf-8", errors="ignore")
    except Exception:
        return ""
    return txt.replace("\x00", "").strip()


def read_id3_tags(path: str) -> tuple[str, str]:
    """Read (artist, title) from an MP3 file cleanly and quickly.
    Tries a fast ID3v2 header read first, then falls back to mutagen EasyID3.
    """
    artist = ""
    title = ""
    try:
        with open(path, "rb") as fp:
            hdr = fp.read(10)
            if len(hdr) == 10 and hdr[:3] == b"ID3":
                ver = hdr[3]
                tag_size = (
                    ((hdr[6] & 0x7F) << 21)
                    | ((hdr[7] & 0x7F) << 14)
                    | ((hdr[8] & 0x7F) << 7)
                    | (hdr[9] & 0x7F)
                )
                data = fp.read(min(tag_size, 16384))
                pos = 0
                while pos + 10 <= len(data):
                    fid = data[pos : pos + 4]
                    if not fid.isalnum():
                        break
                    if ver == 4:
                        fsize = (
                            ((data[pos + 4] & 0x7F) << 21)
                            | ((data[pos + 5] & 0x7F) << 14)
                            | ((data[pos + 6] & 0x7F) << 7)
                            | (data[pos + 7] & 0x7F)
                        )
                    else:
                        fsize = struct.unpack(">I", data[pos + 4 : pos + 8])[0]
                    if fsize <= 0 or pos + 10 + fsize > len(data):
                        break
                    payload = data[pos + 10 : pos + 10 + fsize]
                    if fid == b"TPE1" and not artist:
                        artist = _decode_id3_text(payload)
                    elif fid == b"TIT2" and not title:
                        title = _decode_id3_text(payload)
                    pos += 10 + fsize
                    if artist and title:
                        return artist, title
    except OSError:
        return "", ""

    if EasyID3 is not None and (not artist or not title):
        try:
            tags = EasyID3(path)
            artist = artist or (tags.get("artist", [""])[0].strip())
            title = title or (tags.get("title", [""])[0].strip())
        except Exception:
            pass

    return artist, title


def strip_downloader_prefix(stem: str) -> str:
    return PREFIX_RE.sub("", stem).strip()


def strip_downloader_suffix(stem: str) -> str:
    s = stem
    s = re.sub(r"_spotdown\.org(?=(?:_boosted)?$)", "", s, flags=re.IGNORECASE)
    s = re.sub(r"_SpotiDost$", "", s, flags=re.IGNORECASE)
    s = re.sub(
        r"\s*-\s*Spotimate\.app(?=\s*(?:-\s*Copy\s*\(\d+\))?$)",
        "",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\s*\(SPOTISAVER\)$", "", s, flags=re.IGNORECASE)
    return s.strip()


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).casefold()
    # Strip downloader website noise inside title tags if any
    text = re.sub(r"\((?:pagalall\.com|spotisaver)\)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"[^\w\s]", " ", text)
    text = text.replace("_", " ")
    return " ".join(text.split())


def _token_match(segment: str, tag_value: str) -> bool:
    seg_n = _normalize(segment)
    tag_n = _normalize(tag_value)
    if not seg_n or not tag_n:
        return False
    if seg_n == tag_n:
        return True
    if len(seg_n) >= 3 and (seg_n in tag_n or tag_n in seg_n):
        return True
    seg_words = set(seg_n.split())
    tag_words = set(tag_n.split())
    overlap = seg_words & tag_words
    return len(overlap) >= min(2, len(seg_words)) and (
        len(overlap) / max(1, len(seg_words)) >= 0.6
    )


def _split_core_and_trailing_markers(stem: str) -> tuple[str, str]:
    """Separate trailing '- Copy (2)' or '_boosted' markers so they don't
    confuse '<Singer> - <Song>' splitting.
    """
    trailing = ""
    core = stem
    m_copy = COPY_SUFFIX_RE.search(core)
    if m_copy:
        trailing = m_copy.group(1) + trailing
        core = core[: m_copy.start()]
    m_boost = BOOSTED_SUFFIX_RE.search(core)
    if m_boost:
        trailing = m_boost.group(1) + trailing
        core = core[: m_boost.start()]
    return core.strip(), trailing


def classify_dash_order(cleaned_stem: str, artist: str, title: str) -> tuple[str, str]:
    """Classify whether '<Left> - <Right>' is singer_first, song_first, or unknown."""
    core, _ = _split_core_and_trailing_markers(cleaned_stem)
    if core.startswith("- "):
        return "song_first", "heuristic"
    if " - " not in core:
        return "no_dash", "none"

    left, right = core.split(" - ", 1)
    left = left.strip()
    right = right.strip()
    if not left or not right:
        return "unknown", "none"

    if NON_SINGER_RIGHT_RE.match(right):
        # e.g., "Sawaal - Acoustic" or "LUNA BALA - Slowed"
        return "song_first", "heuristic"

    if artist or title:
        left_is_artist = bool(artist and _token_match(left, artist))
        left_is_title = bool(title and _token_match(left, title))
        right_is_artist = bool(artist and _token_match(right, artist))
        right_is_title = bool(title and _token_match(right, title))

        if left_is_artist and not left_is_title:
            return "singer_first", "id3"
        if left_is_title and not left_is_artist:
            return "song_first", "id3"
        if right_is_title and not right_is_artist:
            return "singer_first", "id3"
        if right_is_artist and not right_is_title:
            return "song_first", "id3"
        if left_is_artist and right_is_title:
            return "singer_first", "id3"
        if left_is_title and right_is_artist:
            return "song_first", "id3"

    return "unknown", "none"


def scan_drive(
    root: str,
    read_id3: bool = True,
    on_progress: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """Recursively scan `root` for .mp3 files and return scan metadata."""
    if not os.path.isdir(root):
        raise FileNotFoundError(f"Directory does not exist: {root}")

    items: list[ScannedFile] = []
    non_mp3_by_folder: dict[str, list[str]] = {}
    count = 0

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d
            for d in sorted(dirnames)
            if not d.startswith(".") and d.lower() not in SKIP_DIRS
        ]
        folder = os.path.relpath(dirpath, root)
        for fname in sorted(filenames):
            if fname.startswith("._"):
                continue
            if not fname.lower().endswith(".mp3"):
                non_mp3_by_folder.setdefault(folder, []).append(fname)
                continue

            full_path = os.path.join(dirpath, fname)
            stem, _ = os.path.splitext(fname)
            no_prefix = strip_downloader_prefix(stem)
            no_suffix = strip_downloader_suffix(no_prefix)

            has_prefix = no_prefix != stem
            has_suffix = no_suffix != no_prefix

            artist, title = ("", "")
            if read_id3 and " - " in no_suffix:
                artist, title = read_id3_tags(full_path)

            dash_order, confidence = classify_dash_order(no_suffix, artist, title)
            items.append(
                ScannedFile(
                    path=full_path,
                    folder=folder,
                    filename=fname,
                    artist=artist,
                    title=title,
                    has_prefix=has_prefix,
                    has_suffix=has_suffix,
                    dash_order=dash_order,
                    confidence=confidence,
                )
            )
            count += 1
            if on_progress is not None:
                on_progress(count, full_path)

    folder_summary: dict[str, dict[str, int]] = {}
    for it in items:
        s = folder_summary.setdefault(
            it.folder,
            {
                "total": 0,
                "has_prefix": 0,
                "has_suffix": 0,
                "singer_first": 0,
                "song_first": 0,
                "unknown_dash": 0,
                "no_dash": 0,
            },
        )
        s["total"] += 1
        if it.has_prefix:
            s["has_prefix"] += 1
        if it.has_suffix:
            s["has_suffix"] += 1
        if it.dash_order == "singer_first":
            s["singer_first"] += 1
        elif it.dash_order == "song_first":
            s["song_first"] += 1
        elif it.dash_order == "unknown":
            s["unknown_dash"] += 1
        else:
            s["no_dash"] += 1

    return {
        "root": root,
        "total_mp3s": len(items),
        "folders": folder_summary,
        "items": [asdict(it) for it in items],
        "non_mp3_by_folder": non_mp3_by_folder,
    }


def build_plan(
    scan_result: dict[str, Any],
    options: FixOptions,
    selected_paths: set[str] | None = None,
) -> dict[str, Any]:
    """Compute a rename plan with case-insensitive collision checks."""
    items = scan_result["items"]
    non_mp3_by_folder = scan_result.get("non_mp3_by_folder", {})
    allowed_folders = set(options.folders) if options.folders else None

    planned: list[PlanItem] = []
    # Track target filenames per folder (case-insensitive for FAT32/exFAT safety)
    target_names_by_folder: dict[str, dict[str, list[PlanItem]]] = {}

    for raw in items:
        folder = raw["folder"]
        fname = raw["filename"]
        full_path = raw["path"]
        stem, ext = os.path.splitext(fname)

        in_scope = (allowed_folders is None or folder in allowed_folders) and (
            selected_paths is None or full_path in selected_paths
        )

        actions: list[str] = []
        working = stem

        if in_scope:
            if options.remove_prefixes:
                after = strip_downloader_prefix(working)
                if after != working:
                    working = after
                    actions.append("strip_prefix")

            if options.remove_suffixes:
                after = strip_downloader_suffix(working)
                if after != working:
                    working = after
                    actions.append("strip_suffix")

            dash_order = raw["dash_order"]
            do_swap = (
                options.swap_singer_song and dash_order == "singer_first"
            ) or (options.swap_unknown_dash and dash_order == "unknown")

            if do_swap:
                core, trailing = _split_core_and_trailing_markers(working)
                if " - " in core:
                    left, right = core.split(" - ", 1)
                    working = f"{right.strip()} - {left.strip()}{trailing}"
                    actions.append("swap_singer_song")

        new_name = f"{working.strip()}{ext}"
        if not working.strip():
            new_name = fname
            actions = []

        pitem = PlanItem(
            path=full_path,
            folder=folder,
            old_name=fname,
            new_name=new_name,
            actions=actions,
            dash_order=raw["dash_order"],
            confidence=raw["confidence"],
            artist=raw["artist"],
            title=raw["title"],
        )
        planned.append(pitem)
        target_names_by_folder.setdefault(folder, {}).setdefault(
            new_name.casefold(), []
        ).append(pitem)

    # Detect collisions (case-insensitive)
    collision_count = 0
    for folder, name_map in target_names_by_folder.items():
        non_mp3_lower = {n.casefold() for n in non_mp3_by_folder.get(folder, [])}
        for lower_name, group in name_map.items():
            if lower_name in non_mp3_lower:
                for p in group:
                    if p.old_name != p.new_name:
                        p.collision = True
                        p.collision_reason = "Collides with existing non-MP3 file"
                        collision_count += 1
            elif len(group) > 1:
                for p in group:
                    if p.old_name != p.new_name:
                        p.collision = True
                        p.collision_reason = (
                            f"Collides with another file targeting '{p.new_name}'"
                        )
                        collision_count += 1

    changes = [p for p in planned if p.old_name != p.new_name]
    return {
        "root": scan_result["root"],
        "total_mp3s": len(planned),
        "total_changes": len(changes),
        "collision_count": collision_count,
        "changes": [p.to_dict() for p in changes],
    }


def apply_plan(plan: dict[str, Any], skip_collisions: bool = True) -> dict[str, Any]:
    """Execute renames from a plan generated by `build_plan`."""
    renamed: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    errors: list[dict[str, str]] = []

    for ch in plan["changes"]:
        src = ch["path"]
        dst = os.path.join(os.path.dirname(src), ch["new_name"])

        if ch.get("collision") and skip_collisions:
            skipped.append(
                {
                    "path": src,
                    "new_name": ch["new_name"],
                    "reason": ch.get("collision_reason", "Collision"),
                }
            )
            continue

        if not os.path.exists(src):
            errors.append({"path": src, "error": "Source file not found"})
            continue

        if os.path.exists(dst) and ch["old_name"].casefold() != ch["new_name"].casefold():
            skipped.append(
                {
                    "path": src,
                    "new_name": ch["new_name"],
                    "reason": "Destination already exists on disk",
                }
            )
            continue

        try:
            # Handle case-only renames safely on case-insensitive filesystems (FAT32/exFAT/APFS)
            if ch["old_name"].casefold() == ch["new_name"].casefold() and src != dst:
                tmp = src + ".__tmp_rename__"
                os.rename(src, tmp)
                os.rename(tmp, dst)
            else:
                os.rename(src, dst)
            renamed.append({"old_path": src, "new_path": dst})
        except OSError as exc:
            errors.append({"path": src, "error": str(exc)})

    return {
        "renamed_count": len(renamed),
        "skipped_count": len(skipped),
        "error_count": len(errors),
        "renamed": renamed,
        "skipped": skipped,
        "errors": errors,
    }
