#!/usr/bin/env python3
"""Interactive CLI and JSON API wrapper for MP3 Name Fixer.

Interactive usage:
    python3 cli.py

App / script integration usage (JSON output):
    python3 cli.py --list-drives --json
    python3 cli.py --drive "/Volumes/NO NAME" --scan --json
    python3 cli.py --drive "/Volumes/NO NAME" --apply --json
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from mp3_fixer import FixOptions, apply_plan, build_plan, list_drives, scan_drive


def _prompt_yes_no(prompt: str, default: bool = True) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    while True:
        ans = input(f"{prompt} {suffix}: ").strip().lower()
        if not ans:
            return default
        if ans in ("y", "yes"):
            return True
        if ans in ("n", "no"):
            return False


def _choose_drive_interactive() -> str:
    drives = list_drives()
    print("\nAvailable drives under /Volumes:")
    for idx, d in enumerate(drives, start=1):
        print(f"  {idx}. {d['name']} ({d['path']})")
    print(f"  {len(drives) + 1}. Enter a custom folder path")

    while True:
        choice = input("\nSelect drive/option number: ").strip()
        if choice.isdigit():
            num = int(choice)
            if 1 <= num <= len(drives):
                return drives[num - 1]["path"]
            if num == len(drives) + 1:
                custom = input("Enter folder/drive path: ").strip().strip("'\"")
                if os.path.isdir(custom):
                    return custom
                print(f"Path not found: {custom}")
                continue
        elif os.path.isdir(choice):
            return choice
        print("Invalid selection, please try again.")


def run_interactive() -> int:
    print("=== MP3 Name Fixer ===")
    drive_path = _choose_drive_interactive()
    print(f"\nScanning {drive_path} (reading filenames and ID3 tags)...")

    def on_prog(count: int, _path: str) -> None:
        if count % 25 == 0:
            print(f"  Scanned {count} MP3 files...", end="\r", flush=True)

    scan = scan_drive(drive_path, read_id3=True, on_progress=on_prog)
    print(f"  Scanned {scan['total_mp3s']} MP3 files total.       ")

    if scan["total_mp3s"] == 0:
        print("No MP3 files found.")
        return 0

    print("\nFolder summary:")
    folder_names = sorted(scan["folders"].keys())
    for idx, fname in enumerate(folder_names, start=1):
        st = scan["folders"][fname]
        print(
            f"  [{idx}] {fname}: {st['total']} MP3s | "
            f"prefixes={st['has_prefix']}, suffixes={st['has_suffix']}, "
            f"singer-first={st['singer_first']}, song-first={st['song_first']}, "
            f"unknown-dash={st['unknown_dash']}"
        )

    print("\nChoose fix options:")
    rm_prefixes = _prompt_yes_no(
        "1) Remove Spotify downloader prefixes (spotifydown.com, SpotiDown.App, spotidownloader.com, [SPOTDOWNLOADER.COM])?",
        default=True,
    )
    rm_suffixes = _prompt_yes_no(
        "2) Remove Spotify downloader suffixes (_spotdown.org, _SpotiDost, - Spotimate.app, (SPOTISAVER))?",
        default=True,
    )
    swap_ss = _prompt_yes_no(
        "3) Swap '<Singer> - <Song>' to '<Song> - <Singer>' (detected via ID3 tags)?",
        default=True,
    )

    total_unknown = sum(st["unknown_dash"] for st in scan["folders"].values())
    swap_unknown = False
    if swap_ss and total_unknown > 0:
        swap_unknown = _prompt_yes_no(
            f"4) Also swap {total_unknown} files with ' - ' that have NO matching ID3 tags?",
            default=False,
        )

    raw_folders = input(
        "5) Enter folder numbers to limit (comma-separated), or press Enter for ALL folders: "
    ).strip()
    selected_folders: list[str] | None = None
    if raw_folders:
        chosen = []
        for tok in raw_folders.split(","):
            tok = tok.strip()
            if tok.isdigit() and 1 <= int(tok) <= len(folder_names):
                chosen.append(folder_names[int(tok) - 1])
        if chosen:
            selected_folders = chosen

    opts = FixOptions(
        remove_prefixes=rm_prefixes,
        remove_suffixes=rm_suffixes,
        swap_singer_song=swap_ss,
        swap_unknown_dash=swap_unknown,
        folders=selected_folders,
    )
    plan = build_plan(scan, opts)

    print(
        f"\nPreview: {plan['total_changes']} file(s) will be renamed "
        f"(collisions: {plan['collision_count']})."
    )
    for ch in plan["changes"][:30]:
        tag = "COLLISION!" if ch["collision"] else ",".join(ch["actions"])
        print(f"  [{ch['folder']}] ({tag}) {ch['old_name']} -> {ch['new_name']}")
    if plan["total_changes"] > 30:
        print(f"  ... and {plan['total_changes'] - 30} more.")

    if plan["total_changes"] == 0:
        print("Nothing to rename.")
        return 0

    if not _prompt_yes_no("\nApply these renames now?", default=False):
        print("Cancelled. No files were modified.")
        return 0

    result = apply_plan(plan, skip_collisions=True)
    print(
        f"\nDone! Renamed: {result['renamed_count']}, "
        f"Skipped: {result['skipped_count']}, Errors: {result['error_count']}."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="MP3 Name Fixer CLI")
    parser.add_argument("--list-drives", action="store_true", help="List mounted drives")
    parser.add_argument("--drive", type=str, help="Drive or folder path to scan")
    parser.add_argument("--scan", action="store_true", help="Scan and output plan/summary")
    parser.add_argument("--apply", action="store_true", help="Apply fixes on disk")
    parser.add_argument("--json", action="store_true", help="Emit JSON output for app integration")
    parser.add_argument("--no-id3", action="store_true", help="Skip reading ID3 tags (faster)")
    parser.add_argument("--no-prefixes", action="store_true", help="Keep downloader prefixes")
    parser.add_argument("--no-suffixes", action="store_true", help="Keep downloader suffixes")
    parser.add_argument("--no-swap", action="store_true", help="Do not swap <Singer> - <Song>")
    parser.add_argument(
        "--swap-unknown",
        action="store_true",
        help="Also swap ' - ' files that have no matching ID3 tags",
    )
    parser.add_argument(
        "--folders",
        nargs="*",
        default=None,
        help="Optional relative folder names to restrict fixes to",
    )
    args = parser.parse_args()

    if len(sys.argv) == 1:
        return run_interactive()

    if args.list_drives:
        drives = list_drives()
        if args.json:
            print(json.dumps({"drives": drives}, indent=2))
        else:
            for d in drives:
                print(f"{d['name']}: {d['path']}")
        return 0

    if not args.drive:
        parser.error("--drive PATH is required unless using --list-drives or interactive mode")

    scan = scan_drive(args.drive, read_id3=not args.no_id3)
    opts = FixOptions(
        remove_prefixes=not args.no_prefixes,
        remove_suffixes=not args.no_suffixes,
        swap_singer_song=not args.no_swap,
        swap_unknown_dash=args.swap_unknown,
        folders=args.folders,
    )
    plan = build_plan(scan, opts)

    if args.apply:
        res = apply_plan(plan, skip_collisions=True)
        out = {"scan_folders": scan["folders"], "plan": plan, "result": res}
    else:
        out = {"scan_folders": scan["folders"], "plan": plan}

    if args.json:
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(f"Total MP3s: {scan['total_mp3s']}, Planned renames: {plan['total_changes']}")
        if args.apply:
            r = out["result"]
            print(f"Renamed: {r['renamed_count']}, Skipped: {r['skipped_count']}, Errors: {r['error_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
