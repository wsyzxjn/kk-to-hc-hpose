#!/usr/bin/env python3
"""Run the first-pose pipeline: bones → map → extract → remap → excel draft."""

from __future__ import annotations

import runpy
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
STEPS = [
    "dump_bones.py",
    "build_bone_map.py",
    "dump_states.py",
    "extract_pose.py",
    "remap_clip.py",
    "dump_excel.py",
    "clone_excel_row.py",
]


def main() -> None:
    for step in STEPS:
        print(f"\n======== {step} ========")
        runpy.run_path(str(TOOLS / step), run_name="__main__")


if __name__ == "__main__":
    main()
