#!/usr/bin/env python3
"""Dump Avatar TOS bone paths from KK / HC oo_base."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from unity_io import avatar_tos, load  # noqa: E402


def write_tos(path: Path, tos: dict[int, str]) -> None:
    lines = [f"{h:10d}\t{p}" for h, p in sorted(tos.items(), key=lambda kv: kv[1])]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    paths = json.loads((ROOT / "notes" / "paths.json").read_text(encoding="utf-8"))
    kk = avatar_tos(load(paths["kk_oo_base"]))
    hc = avatar_tos(load(paths["hc_oo_base"]))

    bones = ROOT / "bones"
    bones.mkdir(parents=True, exist_ok=True)

    mapping = {
        "kk_female": kk.get("cf_body_00Avatar") or next(iter(kk.values())),
        "kk_male": kk.get("cf_body_00Avatar") or next(iter(kk.values())),
        "hc_female": hc.get("cf_jm_body_bone_00Avatar") or hc.get("cf_jm_body_00Avatar"),
        "hc_male": hc.get("cm_jm_body_00Avatar") or hc.get("cf_jm_body_bone_00Avatar"),
    }
    extra = {
        "hc_female_cf01": hc.get("cf_jm_body_00Avatar"),
        "hc_female_head": hc.get("cf_jm_head_00Avatar"),
    }

    for name, tos in mapping.items():
        write_tos(bones / f"{name}.txt", tos)
        print(f"{name}: {len(tos)} paths")
    for name, tos in extra.items():
        if tos:
            write_tos(bones / f"{name}.txt", tos)
            print(f"{name}: {len(tos)} paths")

    (bones / "avatars_index.json").write_text(
        json.dumps(
            {
                "kk": {k: len(v) for k, v in kk.items()},
                "hc": {k: len(v) for k, v in hc.items()},
                "used": {k: True for k in mapping},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
