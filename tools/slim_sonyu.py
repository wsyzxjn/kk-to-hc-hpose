#!/usr/bin/env python3
"""Strip unused official controllers from already-packed 09x sonyu bundles."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from patch_sou90_from_kk import slim_sonyu_env  # noqa: E402
from unity_io import load  # noqa: E402

GAME = ROOT.parent / "HoneyCome"


def slim_pack(path: Path, ctrl_name: str) -> None:
    env = load(path)
    slim_sonyu_env(env, ctrl_name)
    env.save(pack="none", out_path=str(path.parent))
    dumped = path.parent / path.name
    print("wrote", dumped, dumped.stat().st_size)


def main() -> None:
    ids = list(range(90, 118))
    if len(sys.argv) > 1:
        ids = [int(x) for x in sys.argv[1:]]
    for numeric in ids:
        for side, letter in (("female", "f"), ("male", "m")):
            dest = GAME / f"abdata/animator/h/{side}/{numeric:03d}_01/sonyu.unity3d"
            if not dest.exists():
                print("skip missing", dest)
                continue
            before = dest.stat().st_size
            print(f"==== {side} {numeric} {before} ====")
            slim_pack(dest, f"sou_{letter}_{numeric}")
            after = dest.stat().st_size
            print(f"  {before} -> {after} ({after / before:.3f})")


if __name__ == "__main__":
    main()
