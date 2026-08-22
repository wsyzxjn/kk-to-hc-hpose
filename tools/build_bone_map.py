#!/usr/bin/env python3
"""Build one-to-one KK leaf → HC leaf bone maps from Avatar TOS."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from unity_io import avatar_tos, load  # noqa: E402

# extra bones we do not force onto the first pose
DROP_PREFIXES = (
    "cf_j_sk_",
    "cf_d_sk_",
    "cf_s_sk_",
    "cf_j_backsk_",
    "cf_d_backsk_",
    "cf_j_spinesk_",
    "cf_j_armsk_",
    "cf_j_handsk_",
    "cf_hit_",
    "cf_pv_",
    "cf_ik_",
    "cf_t_",
    "cf_O_",
    "o_",
    "n_",
)


def leaf_index(tos: dict[int, str]) -> dict[str, list[tuple[int, str]]]:
    idx: dict[str, list[tuple[int, str]]] = {}
    for h, p in tos.items():
        leaf = p.split("/")[-1]
        idx.setdefault(leaf, []).append((h, p))
    return idx


def prefer_path(entries: list[tuple[int, str]], want_prefix: str | None) -> tuple[int, str]:
    if want_prefix:
        for h, p in entries:
            if p == want_prefix or p.startswith(want_prefix + "/"):
                return h, p
        # still prefer paths that do not start with cf_01 when mapping to bone avatar
    shortest = min(entries, key=lambda e: (len(e[1]), e[1]))
    return shortest


def build_map(kk_tos: dict[int, str], hc_tos: dict[int, str], side: str) -> dict:
    kk_idx = leaf_index(kk_tos)
    hc_idx = leaf_index(hc_tos)
    mapped = {}
    unmapped_kk = []
    comment_unmapped = []
    hash_map = {}

    for leaf, kk_entries in sorted(kk_idx.items()):
        kk_h, kk_p = prefer_path(kk_entries, None)
        if leaf.startswith(DROP_PREFIXES) or "/cf_j_sk_" in kk_p:
            comment_unmapped.append(f"{leaf} extra/phys, first pose drop")
            unmapped_kk.append({"leaf": leaf, "path": kk_p, "reason": "drop"})
            continue
        if leaf not in hc_idx:
            unmapped_kk.append({"leaf": leaf, "path": kk_p, "reason": "no hc leaf"})
            continue
        hc_h, hc_p = prefer_path(hc_idx[leaf], None)
        mapped[leaf] = {
            "kk_path": kk_p,
            "hc_path": hc_p,
            "kk_hash": kk_h,
            "hc_hash": hc_h,
        }
        hash_map[str(kk_h)] = hc_h

    hc_only = sorted(set(hc_idx) - set(mapped) - set(kk_idx))
    main_missing = []
    for need in (
        "cf_j_hips",
        "cf_j_spine01",
        "cf_j_spine02",
        "cf_j_spine03",
        "cf_j_neck",
        "cf_j_head",
        "cf_j_waist01",
        "cf_j_thigh00_L",
        "cf_j_thigh00_R",
        "cf_j_leg01_L",
        "cf_j_leg01_R",
        "cf_j_foot_L",
        "cf_j_foot_R",
        "cf_j_shoulder_L",
        "cf_j_shoulder_R",
        "cf_j_arm00_L",
        "cf_j_arm00_R",
        "cf_j_forearm01_L",
        "cf_j_forearm01_R",
        "cf_j_hand_L",
        "cf_j_hand_R",
    ):
        if need not in mapped:
            main_missing.append(need)

    same_hash = sum(1 for v in mapped.values() if v["kk_hash"] == v["hc_hash"])
    return {
        "side": side,
        "root": {
            "kk": mapped.get("cf_j_root", {}).get("kk_path", "cf_j_root"),
            "hc": mapped.get("cf_j_root", {}).get("hc_path", "cf_j_root"),
            "include_position": True,
        },
        "stats": {
            "mapped": len(mapped),
            "same_path_hash": same_hash,
            "unmapped_kk": len(unmapped_kk),
            "hc_only": len(hc_only),
            "main_missing": main_missing,
        },
        "map": mapped,
        "unmapped_kk": unmapped_kk,
        "comment_unmapped": comment_unmapped,
        "hc_only_leaves": hc_only,
        "hash_map": hash_map,
    }


def main() -> None:
    paths = json.loads((ROOT / "notes" / "paths.json").read_text(encoding="utf-8"))
    kk = avatar_tos(load(paths["kk_oo_base"]))
    hc = avatar_tos(load(paths["hc_oo_base"]))
    kk_body = kk["cf_body_00Avatar"]
    maps = {
        "map_f.json": build_map(kk_body, hc["cf_jm_body_bone_00Avatar"], "female"),
        "map_m.json": build_map(kk_body, hc["cm_jm_body_00Avatar"], "male"),
    }
    out = ROOT / "bones"
    out.mkdir(parents=True, exist_ok=True)
    for name, data in maps.items():
        (out / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(name, data["stats"])


if __name__ == "__main__":
    main()
