#!/usr/bin/env python3
"""Dump AnimatorController clip lists for KK source and HC template."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from unity_io import controller_clips, find_controller, load  # noqa: E402


def dump(bundle: str, name: str) -> list[str]:
    clips = controller_clips(find_controller(load(bundle), name))
    return sorted(clips)


def main() -> None:
    paths = json.loads((ROOT / "notes" / "paths.json").read_text(encoding="utf-8"))
    pose = json.loads((ROOT / "notes" / "first_pose.json").read_text(encoding="utf-8"))
    data = {
        "kk_female": dump(paths["kk_female_anim"], pose["kk_female_controller"]),
        "kk_male": dump(paths["kk_male_anim"], pose["kk_male_controller"]),
        "hc_female": dump(paths["hc_female_sonyu"], pose["hc_female_controller"]),
        "hc_male": dump(paths["hc_male_sonyu"], pose["hc_male_controller"]),
    }
    out = ROOT / "extract" / "hc_template"
    out.mkdir(parents=True, exist_ok=True)
    (out / "controller_clips.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for k, v in data.items():
        print(k, len(v))


if __name__ == "__main__":
    main()
