#!/usr/bin/env python3
"""Static check of the tentacle trial poses against official 触手A (shell 24).

A trial pose owns nothing but its clips: voice / breath / face / collision come
from the shell at runtime through HC_KKHPose's shells.json, and item / camera /
offset come from the shell's own files named in the Excel row. So a trial is
correct when (a) it maps to shell 24, (b) its rows differ from the shell's rows
in exactly the intended cells, and (c) its clips carry the transplanted 恋活
pose instead of the official tentacle pose.

  python3 tools/check_tentacle_samples.py           # rows + tables + shells
  python3 tools/check_tentacle_samples.py --clips   # also parse every bundle
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from array import array
from pathlib import Path

import UnityPy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from add_tentacle_samples import (  # noqa: E402
    ANIMINFO,
    COLLISION,
    GAME,
    HITEM,
    HITOBJ,
    OFFICIAL_F,
    PLUGIN_SHELLS,
    SAMPLES,
    SHELLS,
    TENTACLE_SHELL,
    ctrl_name,
)
from unity_io import controller_clips, find_controller  # noqa: E402

SHELL_CTRL = ctrl_name(TENTACLE_SHELL).replace(str(TENTACLE_SHELL), f"{TENTACLE_SHELL:02d}")
ROW_CELLS = ("特殊", "ID", "assetpath［女］", "アニメーション名［女］", "場所")

# id 31 came from add_tentacle_trial.py, 192+ from add_tentacle_samples.py, and the
# two name their bundle and CAB differently. Both are fine as long as the Excel row,
# the file on disk and the controller inside it agree, so the row is the source of
# truth here instead of either script's naming.
rows: dict[int, dict[str, str]] = {}
fails: list[str] = []



def bad(msg: str) -> None:
    fails.append(msg)
    print("  FAIL", msg)


def tables(path: Path) -> dict[str, list[list[str]]]:
    env = UnityPy.load(str(path))
    out = {}
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        data = obj.read()
        name = getattr(data, "m_Name", "")
        if name and hasattr(data, "list"):
            out[name] = [list(r.List) for r in data.list if len(list(r.List)) > 1]
    return out


def check_shells() -> None:
    print("== shells.json ==")
    for path in (SHELLS, PLUGIN_SHELLS):
        data = json.loads(path.read_text(encoding="utf-8"))
        for s in SAMPLES:
            got = data.get(str(s["id"]))
            if got != TENTACLE_SHELL:
                bad(f"{path.name}: {s['id']} -> {got}, want {TENTACLE_SHELL}")
        print(f"  {path.parent.name}/{path.name}: {len(data)} ids")


def check_animinfo() -> None:
    print("== animationinfo/010_01 tokushu_010_01 ==")
    table = tables(ANIMINFO)["tokushu_010_01"]
    header, by = table[0], {r[1]: r for r in table[1:]}
    base = by[str(TENTACLE_SHELL)]
    for s in SAMPLES:
        nid = s["id"]
        row = by.get(str(nid))
        if row is None:
            bad(f"animationinfo: no row for {nid}")
            continue
        cell = {col: row[header.index(col)] for col in ROW_CELLS}
        rows[nid] = {
            "assetpath": cell["assetpath［女］"],
            "anim": cell["アニメーション名［女］"],
        }
        for col, value in (("特殊", s["label"]), ("ID", str(nid)), ("場所", s["place"])):
            if cell[col] != value:
                bad(f"animationinfo {nid}: {col}={cell[col]!r}, want {value!r}")
        if cell["アニメーション名［女］"] != ctrl_name(nid):
            bad(f"animationinfo {nid}: animation {cell['アニメーション名［女］']!r}, want {ctrl_name(nid)!r}")
        if f"/{nid:03d}_01/" not in cell["assetpath［女］"]:
            bad(f"animationinfo {nid}: assetpath {cell['assetpath［女］']!r} not under {nid:03d}_01")
        extra = [
            header[c]
            for c in range(len(header))
            if base[c] != row[c] and header[c] not in ROW_CELLS
        ]
        if extra:
            bad(f"animationinfo {nid}: unexpected drift from shell in {extra}")
    print(f"  {len(SAMPLES)} rows compared against shell row {TENTACLE_SHELL}")



def check_hitem() -> None:
    print("== hitemobj/010_01 tokushu_010_01 ==")
    table = tables(HITEM)["tokushu_010_01"]
    header = table[0]
    mi, ii = header.index("モーションリストid"), header.index("id")
    base = next(r for r in table[1:] if r[mi] == str(TENTACLE_SHELL))
    seen: dict[str, int] = {}
    for r in table[1:]:
        seen[r[ii]] = seen.get(r[ii], 0) + 1
    for s in SAMPLES:
        nid = s["id"]
        mine = [r for r in table[1:] if r[mi] == str(nid)]

        if len(mine) != 1:
            bad(f"hitemobj {nid}: {len(mine)} rows, want 1")
            continue
        row = mine[0]
        if row[ii] != str(nid):
            bad(f"hitemobj {nid}: id={row[ii]!r}, want {nid}")
        if seen.get(row[ii], 0) > 1:
            bad(f"hitemobj {nid}: id {row[ii]} used by another row")
        drift = [header[c] for c in range(len(header)) if base[c] != row[c] and c not in (mi, ii)]
        if drift:
            bad(f"hitemobj {nid}: unexpected drift from shell in {drift}")
    print(f"  {len(SAMPLES)} item rows, ids unique")


def check_hit_tables() -> None:
    for path in (COLLISION, HITOBJ):
        print(f"== {path.parent.name}/{path.name} ==")
        t = tables(path)
        base = t.get(SHELL_CTRL)
        if base is None:
            bad(f"{path.name}: shell table {SHELL_CTRL} missing")
            continue
        for s in SAMPLES:
            key = ctrl_name(s["id"])
            if key not in t:
                bad(f"{path.name}: {key} missing")
            elif t[key] != base:
                bad(f"{path.name}: {key} differs from {SHELL_CTRL}")
        print(f"  {SHELL_CTRL}: {len(base)} rows, {len(SAMPLES)} clones identical")


def fingerprints(path: Path, ctrl: str) -> dict[str, str]:
    env = UnityPy.load(str(path))
    out = {}
    for name, clip in controller_clips(find_controller(env, ctrl)).items():
        mc = clip.m_MuscleClip
        inner = mc.m_Clip.data
        h = hashlib.blake2b(digest_size=16)
        for vals in (
            inner.m_StreamedClip.data,
            inner.m_DenseClip.m_SampleArray,
            inner.m_ConstantClip.data,
            mc.m_IndexArray,
        ):
            try:
                h.update(array("d", (float(v) for v in vals)).tobytes())
            except (TypeError, ValueError):
                h.update(repr(list(vals)).encode())
        out[name] = h.hexdigest()
    return out


def pack_of(nid: int) -> Path | None:
    row = rows.get(nid)
    if row is None:
        return None
    return GAME / "abdata" / row["assetpath"]


def bundle_facts(nid: int) -> tuple[set[str], str]:
    """(cab names, assetbundle name) plus the container-key / controller checks."""
    path = pack_of(nid)
    env = UnityPy.load(str(path))
    cabs = set(env.file.files)
    ab_name = ""
    for obj in env.objects:
        if obj.type.name != "AssetBundle":
            continue
        ab = obj.read()
        ab_name = ab.m_AssetBundleName
        keys = [k for k, _ in ab.m_Container]
        if not any(ctrl_name(nid) in k for k in keys):
            bad(f"{nid}: container keys do not name {ctrl_name(nid)}: {keys}")
    if find_controller(env, ctrl_name(nid)) is None:
        bad(f"{nid}: controller {ctrl_name(nid)} not in bundle")
    return cabs, ab_name


def check_bundles(with_clips: bool) -> None:
    print("== bundles (paths taken from the Excel rows) ==")
    all_cabs = {cab: "official tokushu" for cab in UnityPy.load(str(OFFICIAL_F)).file.files}
    for s in SAMPLES:
        nid = s["id"]
        path = pack_of(nid)
        if path is None:
            continue
        if not path.exists():
            bad(f"{nid}: row points at {path}, which does not exist")
            continue
        cabs, ab_name = bundle_facts(nid)
        for cab in cabs:
            if cab in all_cabs:
                bad(f"{nid}: CAB {cab} already used by {all_cabs[cab]}")
            all_cabs[cab] = str(nid)
        if ab_name != rows[nid]["assetpath"]:
            bad(f"{nid}: assetbundle name {ab_name!r}, row says {rows[nid]['assetpath']!r}")
        print(f"  {nid}: {path.name} {path.stat().st_size / 1e6:.1f}MB  cab unique  ab name matches row")

    if not with_clips:
        return

    print("== clips (official shell vs transplanted 恋活 pose) ==")
    shell_fp = fingerprints(OFFICIAL_F, SHELL_CTRL)
    print(f"  shell {SHELL_CTRL}: {len(shell_fp)} clips")
    for s in SAMPLES:
        nid, female = s["id"], s["female"]
        path = pack_of(nid)
        if path is None or not path.exists():
            continue
        mine = fingerprints(path, ctrl_name(nid))
        if set(mine) != set(shell_fp):
            only = sorted(set(mine) ^ set(shell_fp))[:6]
            bad(f"{nid}: clip name set differs from shell, e.g. {only}")
        src_path = GAME / f"abdata/animator/h/female/{female:03d}_01/sonyu.unity3d"
        src = fingerprints(src_path, f"sou_f_{female}") if src_path.exists() else {}
        if not src:
            bad(f"{nid}: source pose {female} bundle unreadable ({src_path})")
            continue
        shared = [n for n in mine if n in src]
        from_kk = sum(1 for n in shared if mine[n] == src[n])
        still_shell = sum(1 for n in mine if n in shell_fp and mine[n] == shell_fp[n])
        print(
            f"  {nid}: {len(mine)} clips, {len(shared)} named in pose {female}, "
            f"{from_kk} match it, {still_shell} still official"
        )
        if from_kk == 0:
            bad(f"{nid}: no clip carries pose {female} — transplant did not apply")



def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", action="store_true", help="parse bundles and compare clip data")
    args = ap.parse_args()

    check_shells()
    check_animinfo()
    check_hitem()
    check_hit_tables()
    check_bundles(args.clips)

    print()
    if fails:
        print(f"{len(fails)} problem(s):")
        for f in fails:
            print(" -", f)
        raise SystemExit(1)
    print(f"all {len(SAMPLES)} tentacle trials consistent with shell {TENTACLE_SHELL}")


if __name__ == "__main__":
    main()
