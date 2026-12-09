#!/usr/bin/env python3
"""Unit and integration tests for MP3 Name Fixer."""
from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest

from mp3_fixer import FixOptions, apply_plan, build_plan, scan_drive


def make_id3v23(artist: str, title: str) -> bytes:
    """Build a minimal valid ID3v2.3 header with TPE1 and TIT2 UTF-8/UTF-16 frames."""
    frames = b""
    for fid, text in ((b"TPE1", artist), (b"TIT2", title)):
        if not text:
            continue
        payload = b"\x03" + text.encode("utf-8")
        frames += fid + struct.pack(">I", len(payload)) + b"\x00\x00" + payload
    size = len(frames)
    synchsafe = bytes(
        [
            (size >> 21) & 0x7F,
            (size >> 14) & 0x7F,
            (size >> 7) & 0x7F,
            size & 0x7F,
        ]
    )
    return b"ID3\x03\x00\x00" + synchsafe + frames + b"\xff\xfb\x90\x00"


class TestMp3Fixer(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write_mp3(self, rel_folder: str, name: str, artist: str = "", title: str = "") -> str:
        folder = os.path.join(self.root, rel_folder) if rel_folder != "." else self.root
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "wb") as fp:
            fp.write(make_id3v23(artist, title))
        return path

    def test_scan_plan_and_apply_all_rules(self) -> None:
        # 1. Singer - Song (should swap)
        self._write_mp3("English songs", "Billie Eilish - BIRDS OF A FEATHER.mp3", "Billie Eilish", "BIRDS OF A FEATHER")
        # 2. Multi-dash Singer - Song - Subtitle (should swap on first dash)
        self._write_mp3("English songs", "Matthew Ifield - I Think They Call This Love - Cover.mp3", "Matthew Ifield", "I Think They Call This Love - Cover")
        # 3. Prefix + Song - Singer (strip prefix, keep Song - Singer)
        self._write_mp3("Mine Mp3", "SpotiDown.App - At Peace - Karan Aujla.mp3", "Karan Aujla", "At Peace")
        self._write_mp3("Mine Mp3", "spotifydown.com - Middle Finger - Khasa Aala Chahar.mp3", "Khasa Aala Chahar", "Middle Finger")
        self._write_mp3("Mine Mp3", "[SPOTDOWNLOADER.COM] Bateu - Copy (2).mp3", "Masoom Sharma", "Bateu")
        # 4. Suffix + Song - Singer - Copy (2)
        self._write_mp3("Mine Mp3", "Bandook - Karan Aujla - Spotimate.app - Copy (2).mp3", "Karan Aujla", "Bandook")
        # 5. Singer - Song + (SPOTISAVER) (strip + swap)
        self._write_mp3("fav", "Ishu Music - Shubh X Noor Mahal (SPOTISAVER).mp3", "Ishu Music", "Shubh X Noor Mahal")
        # 6. _spotdown.org and _spotdown.org_boosted
        self._write_mp3("Songs", "Sawaal - Acoustic_spotdown.org.mp3", "Abhijeet", "Sawaal - Acoustic")
        self._write_mp3("phonk", "LUNA BALA - Slowed_spotdown.org_boosted.mp3")
        # 7. _SpotiDost
        self._write_mp3("tc", "001_Dhurandhar_The_Revenge_-_Aari_Aari_SpotiDost.mp3")
        # 8. Unknown dash without ID3
        self._write_mp3("fav", "Gravero - Arcade X Mann mera(lyrics).mp3")
        # 9. AppleDouble should be ignored
        self._write_mp3("English songs", "._Billie Eilish - BIRDS OF A FEATHER.mp3")

        scan = scan_drive(self.root, read_id3=True)
        self.assertEqual(scan["total_mp3s"], 11)

        plan = build_plan(
            scan,
            FixOptions(
                remove_prefixes=True,
                remove_suffixes=True,
                swap_singer_song=True,
                swap_unknown_dash=False,
            ),
        )
        self.assertEqual(plan["collision_count"], 0)
        mapping = {(c["folder"], c["old_name"]): c["new_name"] for c in plan["changes"]}
        self.assertEqual(
            mapping[("English songs", "Billie Eilish - BIRDS OF A FEATHER.mp3")],
            "BIRDS OF A FEATHER - Billie Eilish.mp3",
        )
        self.assertEqual(
            mapping[("English songs", "Matthew Ifield - I Think They Call This Love - Cover.mp3")],
            "I Think They Call This Love - Cover - Matthew Ifield.mp3",
        )
        self.assertEqual(
            mapping[("Mine Mp3", "SpotiDown.App - At Peace - Karan Aujla.mp3")],
            "At Peace - Karan Aujla.mp3",
        )
        self.assertEqual(
            mapping[("Mine Mp3", "spotifydown.com - Middle Finger - Khasa Aala Chahar.mp3")],
            "Middle Finger - Khasa Aala Chahar.mp3",
        )
        self.assertEqual(
            mapping[("Mine Mp3", "[SPOTDOWNLOADER.COM] Bateu - Copy (2).mp3")],
            "Bateu - Copy (2).mp3",
        )
        self.assertEqual(
            mapping[("Mine Mp3", "Bandook - Karan Aujla - Spotimate.app - Copy (2).mp3")],
            "Bandook - Karan Aujla - Copy (2).mp3",
        )
        self.assertEqual(
            mapping[("fav", "Ishu Music - Shubh X Noor Mahal (SPOTISAVER).mp3")],
            "Shubh X Noor Mahal - Ishu Music.mp3",
        )
        self.assertEqual(
            mapping[("Songs", "Sawaal - Acoustic_spotdown.org.mp3")],
            "Sawaal - Acoustic.mp3",
        )
        self.assertEqual(
            mapping[("phonk", "LUNA BALA - Slowed_spotdown.org_boosted.mp3")],
            "LUNA BALA - Slowed_boosted.mp3",
        )
        self.assertEqual(
            mapping[("tc", "001_Dhurandhar_The_Revenge_-_Aari_Aari_SpotiDost.mp3")],
            "001_Dhurandhar_The_Revenge_-_Aari_Aari.mp3",
        )
        # Unknown dash was NOT swapped when swap_unknown_dash=False
        self.assertNotIn(("fav", "Gravero - Arcade X Mann mera(lyrics).mp3"), mapping)

        res = apply_plan(plan)
        self.assertEqual(res["renamed_count"], 10)
        self.assertEqual(res["error_count"], 0)
        self.assertTrue(os.path.exists(os.path.join(self.root, "English songs", "BIRDS OF A FEATHER - Billie Eilish.mp3")))

    def test_collision_detection(self) -> None:
        self._write_mp3("Songs", "Love Dose.mp3")
        self._write_mp3("Songs", "spotifydown.com - Love Dose.mp3")
        scan = scan_drive(self.root, read_id3=False)
        plan = build_plan(scan, FixOptions())
        self.assertGreater(plan["collision_count"], 0)
        res = apply_plan(plan, skip_collisions=True)
        self.assertEqual(res["renamed_count"], 0)
        self.assertEqual(res["skipped_count"], 1)

    def test_cli_json_integration(self) -> None:
        self._write_mp3("tc", "Arijit Singh - Tum Hi Ho.mp3", "Arijit Singh", "Tum Hi Ho")
        cli_path = os.path.join(os.path.dirname(__file__), "cli.py")
        proc = subprocess.run(
            [sys.executable, cli_path, "--drive", self.root, "--apply", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual(data["result"]["renamed_count"], 1)
        self.assertTrue(os.path.exists(os.path.join(self.root, "tc", "Tum Hi Ho - Arijit Singh.mp3")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
