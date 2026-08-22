#!/usr/bin/env python3
"""Extract one KK pose controller's clips as decompressed JSON."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from clip_codec import decompress_clip  # noqa: E402
from unity_io import avatar_tos, controller_clips, find_controller, load  # noqa: E402


def extract_side(bundle: str, controller: str, tos: dict[int, str], dest: Path) -> list[str]:
    env = load(bundle)
    clips = controller_clips(find_controller(env, controller))
    dest.mkdir(parents=True, exist_ok=True)
    names = []
    for name, clip in sorted(clips.items()):
        data = decompress_clip(clip, tos)
        (dest / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        names.append(name)
        print(f"  {controller} {name}: tracks={len(data['tracks'])} stop={data['stop']:.3f}")
    (dest / "_clips.txt").write_text("\n".join(names) + "\n", encoding="utf-8")
    return names


def main() -> None:
    paths = json.loads((ROOT / "notes" / "paths.json").read_text(encoding="utf-8"))
    pose = json.loads((ROOT / "notes" / "first_pose.json").read_text(encoding="utf-8"))
    kk_avatars = avatar_tos(load(paths["kk_oo_base"]))
    female_tos = kk_avatars["cf_body_00Avatar"]
    male_tos = kk_avatars.get("cf_body_00Avatar", female_tos)

    base = ROOT / "extract" / "kk" / pose["kk_id"]
    print("female")
    extract_side(paths["kk_female_anim"], pose["kk_female_controller"], female_tos, base / "female")
    print("male")
    extract_side(paths["kk_male_anim"], pose["kk_male_controller"], male_tos, base / "male")


if __name__ == "__main__":
    main()
