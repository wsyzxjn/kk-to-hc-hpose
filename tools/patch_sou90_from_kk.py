#!/usr/bin/env python3
"""Rebuild sou_90 by writing KK cf_j_* rotations into official HC clips.

Shared library despite the sou90 name: add_kk_pose imports build_side /
first_vec / union_tos, slim_sonyu imports slim_sonyu_env.

Copying the whole KK muscle (positions + scales + helper bones) made the
characters explode: KK cf_s_elboback sits 0.8 m out, cf_s_leg scales to 2.6,
and the extra cf_d_shoulder parent makes arm locals look like a second
skeleton. Official clips stay structurally valid; we only overwrite
rotation samples (plus hips translation) for matching cf_j_* leaves.
"""

from __future__ import annotations

import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

import UnityPy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_sou90_bundle import (  # noqa: E402
    DEST,
    GAME,
    KK_CTRL,
    KK_PACK,
    NEW,
    OFFICIAL,
    OLD,
    controller_clips,
    find_controller,
    pick_kk,
)
from clip_codec import (  # noqa: E402
    curve_layout,
    decompress_clip,
    eval_quat,
    eval_vec,
    patch_streamed,
)
from unity_io import avatar_tos, load  # noqa: E402

PATHS = json.loads((ROOT / "notes/paths.json").read_text())
APPLY_LEAVES_PREFIX = "cf_j_"
HIPS = "cf_j_hips"
# Finger locals are rest-pose incompatible; applying KK finger rots twists the mesh.
SKIP_ROT_PREFIXES = (
    "cf_j_index",
    "cf_j_thumb",
    "cf_j_middle",
    "cf_j_ring",
    "cf_j_little",
)
HAND_POS_LEAVES = ("cf_j_hand_L", "cf_j_hand_R", "cf_d_wrist_L", "cf_d_wrist_R")
# Humanoid root mirrors hips. Official 正常位 pairs RootT/Q with hips.
# Patching hips without RootQ makes the two fight → idle jitter + pair drift.
ROOT_Q = {10: 0, 11: 1, 12: 2, 13: 3}
ROOT_T = {7: 0, 8: 1, 9: 2}


def union_tos(oo_base: str) -> dict[int, str]:
    out: dict[int, str] = {}
    for tos in avatar_tos(load(oo_base)).values():
        out.update(tos)
    return out


def slim_sonyu_env(env, keep_ctrl_name: str) -> int:
    """Drop every controller/clip except keep_ctrl_name and its clips."""
    from UnityPy.classes.generated import AssetInfo
    from UnityPy.classes.PPtr import PPtr

    ctrl = None
    for obj in env.objects:
        if obj.type.name != "AnimatorController":
            continue
        data = obj.read()
        if data.m_Name == keep_ctrl_name:
            ctrl = data
            break
    if ctrl is None:
        raise KeyError(keep_ctrl_name)

    sf = ctrl.object_reader.assets_file
    keep = {ctrl.object_reader.path_id}
    clip_ptrs = []
    for ptr in ctrl.m_AnimationClips:
        clip = ptr.read()
        keep.add(clip.object_reader.path_id)
        clip_ptrs.append(ptr)

    ab_reader = None
    for obj in list(sf.objects.values()):
        if obj.type.name == "AssetBundle":
            ab_reader = obj
            keep.add(obj.path_id)
            break
    if ab_reader is None:
        raise SystemExit("AssetBundle missing")

    dropped = 0
    for pid in list(sf.objects.keys()):
        if pid not in keep:
            del sf.objects[pid]
            dropped += 1

    ctrl_ptr = PPtr(m_FileID=0, m_PathID=ctrl.object_reader.path_id, assetsfile=sf)
    ab = ab_reader.read()
    old_key = None
    for key, info in ab.m_Container:
        if getattr(info.asset, "m_PathID", None) == ctrl.object_reader.path_id:
            old_key = key
            break
        if keep_ctrl_name in str(key):
            old_key = key
            break
    if old_key is None:
        old_key = f"assets/illgames/assetbundle/h/animator/h/unknown/sonyu/{keep_ctrl_name}.controller"

    ab.m_PreloadTable = [ctrl_ptr] + list(clip_ptrs)
    ab.m_Container = [
        (
            old_key,
            AssetInfo(asset=ctrl_ptr, preloadIndex=0, preloadSize=1 + len(clip_ptrs)),
        )
    ]
    ab.save()
    sf.mark_changed()
    print(f"  slim {keep_ctrl_name}: keep {len(keep)} drop {dropped} clips {len(clip_ptrs)}")
    return dropped


def _skip_rot(leaf: str) -> bool:
    return any(leaf.startswith(p) for p in SKIP_ROT_PREFIXES)


def height_prefix(name: str) -> str:
    if len(name) >= 2 and name[1] == "_" and name[0] in "SML":
        return name[:2]
    return "M_"


def first_vec(data: dict, leaf: str, attr: int, dim: int = 3):
    track = tracks_by_leaf(data).get((leaf, attr))
    if track is None:
        return None
    return eval_vec(track, 0.0, dim)


def first_roott(clip, tos: dict[int, str]):
    rows, _, _ = curve_layout(clip, tos)
    data = decompress_clip(clip, tos)
    # RootT is path="" attrs 7,8,9 — not a leaf. Read from layout + constant/streamed via decompress tracks with empty path.
    out = [0.0, 0.0, 0.0]
    for t in data["tracks"]:
        if t["attribute"] in ROOT_T and (t["path"] == "" or t["path"].endswith("/")):
            keys = t["components"].get(0) or t["components"].get("0") or []
            if keys:
                out[ROOT_T[t["attribute"]]] = float(keys[0]["v"])
    return tuple(out)


def tracks_by_leaf(data: dict) -> dict[tuple[str, int], dict]:
    out = {}
    for track in data["tracks"]:
        leaf = (track["path"] or "").split("/")[-1]
        if not leaf or leaf.startswith("hash_"):
            continue
        out[(leaf, int(track["attribute"]))] = track
    return out


def dense_times(clip) -> list[float]:
    dense = clip.m_MuscleClip.m_Clip.data.m_DenseClip
    frames = int(dense.m_FrameCount)
    begin = float(dense.m_BeginTime)
    rate = float(dense.m_SampleRate) or 30.0
    dt = 1.0 / rate
    return [begin + i * dt for i in range(frames)]


def _flip_seq(quats: list[tuple[float, float, float, float]]):
    out = []
    prev = None
    for q in quats:
        if prev is not None and (prev[0] * q[0] + prev[1] * q[1] + prev[2] * q[2] + prev[3] * q[3]) < 0:
            q = (-q[0], -q[1], -q[2], -q[3])
        out.append(q)
        prev = q
    return out


def patch_clip(
    hc_clip,
    kk_clip,
    hc_tos: dict[int, str],
    kk_tos: dict[int, str],
    *,
    kk_idle_hips=None,
    official_idle_hips=None,
    official_idle_roott=None,
    apply_hand_pos: bool = False,
    pair_scale: float = 1.0,
) -> dict:
    kk_data = decompress_clip(kk_clip, kk_tos)
    kk_tracks = tracks_by_leaf(kk_data)
    rows, n_s, n_d = curve_layout(hc_clip, hc_tos)
    inner = hc_clip.m_MuscleClip.m_Clip.data
    d_times = dense_times(hc_clip)

    rot_slots: dict[str, list[dict]] = defaultdict(list)
    root_q_slots: dict[int, dict] = {}
    root_t_slots: dict[int, dict] = {}
    hip_pos_slots: list[dict] = []
    patched_indices: set[int] = set()
    row_by_index = {row["index"]: row for row in rows}
    for row in rows:
        if row["attr"] == 2 and row["leaf"].startswith(APPLY_LEAVES_PREFIX) and not _skip_rot(row["leaf"]):
            rot_slots[row["leaf"]].append(row)
        if row["attr"] in ROOT_Q and row["path_hash"] == 0:
            root_q_slots[row["attr"]] = row
        if row["attr"] in ROOT_T and row["path_hash"] == 0:
            root_t_slots[row["attr"]] = row
        if row["attr"] == 1 and row["leaf"] == HIPS:
            hip_pos_slots.append(row)

    streamed_meta: dict[int, tuple[str, int]] = {}  # index -> (leaf, comp)
    dense_repl: dict[int, list[tuple[int, float]]] = defaultdict(list)
    const_repl: dict[int, float] = {}
    used = 0

    def write_quat(slots: list[dict], src: dict, leaf: str) -> None:
        cache: dict[float, tuple[float, float, float, float]] = {}

        def q_at(t: float):
            key = round(t, 5)
            if key not in cache:
                cache[key] = eval_quat(src, t)
            return cache[key]

        # pre-walk dense times with sign continuity
        if any(r["kind"] == "dense" for r in slots) and d_times:
            seq = _flip_seq([q_at(t) for t in d_times])
            for fi, q in enumerate(seq):
                cache[round(d_times[fi], 5)] = q

        for row in slots:
            patched_indices.add(row["index"])
            if row["kind"] == "streamed":
                streamed_meta[row["index"]] = (leaf, row["comp"])
            elif row["kind"] == "dense":
                for fi, t in enumerate(d_times):
                    dense_repl[row["index"]].append((fi, q_at(t)[row["comp"]]))
            else:
                const_repl[row["index"]] = q_at(0.0)[row["comp"]]

    for leaf, slots in rot_slots.items():
        src = kk_tracks.get((leaf, 2))
        if src is None:
            continue
        used += 1
        write_quat(slots, src, leaf)
        if leaf == HIPS:
            hips_src = src
            extra = []
            for attr, comp in ROOT_Q.items():
                row = root_q_slots.get(attr)
                if row is None:
                    continue
                extra.append({**row, "comp": comp, "leaf": HIPS})
            if extra:
                write_quat(extra, hips_src, HIPS)

    pos_streamed: dict[int, tuple[str, int]] = {}
    kk_hips_track = kk_tracks.get((HIPS, 1))
    stage_pos = (
        kk_idle_hips is not None
        and official_idle_hips is not None
        and kk_hips_track is not None
    )

    def hips_at(t: float):
        cur = eval_vec(kk_hips_track, t)
        return tuple(official_idle_hips[i] + pair_scale * (cur[i] - kk_idle_hips[i]) for i in range(3))

    def roott_at(t: float):
        cur = eval_vec(kk_hips_track, t)
        out = []
        for i in range(3):
            delta = pair_scale * (cur[i] - kk_idle_hips[i])
            hip = official_idle_hips[i]
            root = official_idle_roott[i]
            scale = (root / hip) if abs(hip) > 1e-5 else 1.0
            out.append(root + scale * delta)
        return tuple(out)

    if stage_pos:
        for row in hip_pos_slots:
            patched_indices.add(row["index"])
            axis = row["comp"]
            if row["kind"] == "streamed":
                pos_streamed[row["index"]] = ("hips", axis)
            elif row["kind"] == "dense":
                for fi, t in enumerate(d_times):
                    dense_repl[row["index"]].append((fi, hips_at(t)[axis]))
            else:
                const_repl[row["index"]] = hips_at(0.0)[axis]
        if official_idle_roott is not None:
            for attr, axis in ROOT_T.items():
                row = root_t_slots.get(attr)
                if row is None:
                    continue
                patched_indices.add(row["index"])
                if row["kind"] == "streamed":
                    pos_streamed[row["index"]] = ("roott", axis)
                elif row["kind"] == "dense":
                    for fi, t in enumerate(d_times):
                        dense_repl[row["index"]].append((fi, roott_at(t)[axis]))
                else:
                    const_repl[row["index"]] = roott_at(0.0)[axis]

    if apply_hand_pos:
        for leaf in HAND_POS_LEAVES:
            src = kk_tracks.get((leaf, 1))
            if src is None:
                continue
            slots = [r for r in rows if r["attr"] == 1 and r["leaf"] == leaf]
            for row in slots:
                patched_indices.add(row["index"])
                if row["kind"] == "streamed":
                    pos_streamed[row["index"]] = (f"hand:{leaf}", row["comp"])
                elif row["kind"] == "dense":
                    for fi, t in enumerate(d_times):
                        dense_repl[row["index"]].append((fi, eval_vec(src, t)[row["comp"]]))
                else:
                    const_repl[row["index"]] = eval_vec(src, 0.0)[row["comp"]]

    concrete: dict[int, dict[float, float]] = defaultdict(dict)
    if streamed_meta:
        from clip_codec import _read_streamed_frames

        frames = _read_streamed_frames(list(inner.m_StreamedClip.data))
        times_by_leaf: dict[str, list[float]] = defaultdict(list)
        for time, keys in frames:
            if time < 0:
                continue
            for index, *_ in keys:
                if index in streamed_meta:
                    leaf, _ = streamed_meta[index]
                    times_by_leaf[leaf].append(time)
        qcache: dict[tuple[str, float], tuple[float, float, float, float]] = {}
        for leaf, times in times_by_leaf.items():
            src = kk_tracks.get((leaf, 2))
            if src is None:
                continue
            ordered = sorted(set(times))
            seq = _flip_seq([eval_quat(src, t) for t in ordered])
            for t, q in zip(ordered, seq):
                qcache[(leaf, round(t, 5))] = q
        for time, keys in frames:
            if time < 0:
                continue
            for index, *_ in keys:
                if index not in streamed_meta:
                    continue
                leaf, comp = streamed_meta[index]
                q = qcache.get((leaf, round(time, 5)))
                if q is None:
                    continue
                concrete[index][time] = q[comp]

    if pos_streamed:
        from clip_codec import _read_streamed_frames

        frames = _read_streamed_frames(list(inner.m_StreamedClip.data))
        for time, keys in frames:
            if time < 0:
                continue
            for index, *_ in keys:
                spec = pos_streamed.get(index)
                if spec is None:
                    continue
                kind, axis = spec
                if kind == "hips":
                    concrete[index][time] = hips_at(time)[axis]
                elif kind == "roott":
                    concrete[index][time] = roott_at(time)[axis]
                elif kind.startswith("hand:"):
                    leaf = kind.split(":", 1)[1]
                    src = kk_tracks.get((leaf, 1))
                    if src is not None:
                        concrete[index][time] = eval_vec(src, time)[axis]

    # freeze leftover helper motion so official idle does not fight KK joints
    frozen = 0
    if inner.m_StreamedClip.data:
        from clip_codec import _read_streamed_frames

        first_val: dict[int, float] = {}
        frames = _read_streamed_frames(list(inner.m_StreamedClip.data))
        for time, keys in frames:
            if time < 0:
                continue
            for index, value, *_ in keys:
                if index in patched_indices or index in first_val:
                    continue
                # skip hips translation / RootT (keep official pair placement)
                row = row_by_index.get(index)
                if row is None:
                    continue
                if row["attr"] == 1 and row["leaf"] == HIPS:
                    continue
                if row["attr"] in (7, 8, 9) and row["path_hash"] == 0:
                    continue
                first_val[index] = value
        for index, value in first_val.items():
            # stamp every existing key of this curve to the first value
            for time, keys in frames:
                if time < 0:
                    continue
                if any(i == index for i, *_ in keys):
                    concrete[index][time] = value
                    frozen += 1

    if concrete:
        inner.m_StreamedClip.data = patch_streamed(list(inner.m_StreamedClip.data), concrete)

    if dense_repl or True:
        samples = list(inner.m_DenseClip.m_SampleArray)
        n_dense = int(inner.m_DenseClip.m_CurveCount)
        frames_n = int(inner.m_DenseClip.m_FrameCount)
        if samples and n_dense and frames_n:
            for local in range(n_dense):
                index = n_s + local
                if index in patched_indices:
                    continue
                row = row_by_index.get(index)
                if row is None:
                    continue
                if row["attr"] == 1 and row["leaf"] == HIPS:
                    continue
                if row["attr"] in (7, 8, 9) and row["path_hash"] == 0:
                    continue
                hold = samples[local]
                for fi in range(frames_n):
                    samples[fi * n_dense + local] = hold
                    frozen += 1
        for index, items in dense_repl.items():
            local = index - n_s
            if local < 0 or local >= n_dense:
                continue
            for fi, value in items:
                off = fi * n_dense + local
                if 0 <= off < len(samples):
                    samples[off] = float(value)
        inner.m_DenseClip.m_SampleArray = samples

    if const_repl:
        const = list(inner.m_ConstantClip.data)
        base = n_s + n_d
        for index, value in const_repl.items():
            local = index - base
            if 0 <= local < len(const):
                const[local] = float(value)
        inner.m_ConstantClip.data = const

    return {
        "patched_groups": used,
        "streamed": len(streamed_meta),
        "dense": len(dense_repl),
        "const": len(const_repl),
        "frozen": frozen,
    }


def official_shell_pack(side: str, template: int) -> Path:
    """Slim official sonyu down to one shell and cache it (~15MB vs ~900MB)."""
    cache = ROOT / "bundles" / "shells" / side / f"sou_{template:02d}.unity3d"
    if cache.exists() and cache.stat().st_size > 1_000_000:
        return cache
    cache.parent.mkdir(parents=True, exist_ok=True)
    work = cache.with_name(f"sou_{template:02d}.work.unity3d")
    print(f"bake shell {side} sou_{template:02d}")
    shutil.copy2(OFFICIAL[side], work)
    env = UnityPy.load(str(work))
    letter = "f" if side == "female" else "m"
    slim_sonyu_env(env, f"sou_{letter}_{template:02d}")
    env.save(pack="none", out_path=str(cache.parent))
    dumped = cache.parent / work.name
    if dumped.exists() and dumped != cache:
        dumped.replace(cache)
    if work.exists() and work != cache:
        work.unlink()
    print(f"  cached {cache} {cache.stat().st_size}")
    return cache


def build_side(
    side: str,
    *,
    numeric: int = 90,
    kk_ctrl: str | None = None,
    template: int = 0,
    pair: str = "official",
    apply_hand_pos: bool = False,
    kk_f_ctrl: str | None = None,
    pair_scale: float = 1.0,
    kk_pack: Path | None = None,
    kk_f_pack: Path | None = None,
) -> None:
    src = official_shell_pack(side, template)
    dest = GAME / f"abdata/animator/h/{side}/{numeric:03d}_01/sonyu.unity3d"
    dest.parent.mkdir(parents=True, exist_ok=True)
    work = ROOT / "bundles" / f"{side}_sonyu_{numeric}.unity3d"
    print(f"copy {src} -> {work}")
    shutil.copy2(src, work)

    kk_oo = PATHS["kk_oo_base"]
    hc_oo = PATHS["hc_oo_base"]
    kk_tos = union_tos(kk_oo)
    hc_tos = union_tos(hc_oo)

    kk_name = kk_ctrl or KK_CTRL[side]
    kk_env = UnityPy.load(str(kk_pack or KK_PACK[side]))
    kk_clips = controller_clips(find_controller(kk_env, kk_name))
    env = UnityPy.load(str(work))
    letter = "f" if side == "female" else "m"
    old = f"sou_{letter}_{template:02d}"
    new = f"sou_{letter}_{numeric}"
    ctrl = find_controller(env, old)
    ctrl.m_Name = new
    ctrl.save()
    print("renamed", old, "->", new)

    for obj in env.objects:
        if obj.type.name != "AssetBundle":
            continue
        ab = obj.read()
        for i, (key, info) in enumerate(ab.m_Container):
            if old in str(key):
                ab.m_Container[i] = (
                    str(key).replace(old, new).replace("000_01", f"{numeric:03d}_01"),
                    info,
                )
                print("container", key, "->", ab.m_Container[i][0])
        ab.save()

    official_clips = {ptr.read().m_Name: ptr.read() for ptr in ctrl.m_AnimationClips}
    # optional female refs for KK pair layout (male placed relative to female)
    kk_f_idles = {}
    hc_f_idles = {}
    if pair == "kk" and side == "male":
        kk_f_env = UnityPy.load(str(kk_f_pack or KK_PACK["female"]))
        kk_f_clips = controller_clips(find_controller(kk_f_env, kk_f_ctrl or "khs_f_00"))
        hc_f_env = UnityPy.load(str(OFFICIAL["female"]))
        hc_f_ctrl = find_controller(hc_f_env, f"sou_f_{template:02d}")
        hc_f_clips = {ptr.read().m_Name: ptr.read() for ptr in hc_f_ctrl.m_AnimationClips}
        for prefix in ("S_", "M_", "L_"):
            idle_name = prefix + "Idle"
            if idle_name in kk_f_clips:
                kk_f_idles[prefix] = first_vec(decompress_clip(kk_f_clips[idle_name], kk_tos), HIPS, 1)
            if idle_name in hc_f_clips:
                hc_f_idles[prefix] = first_vec(decompress_clip(hc_f_clips[idle_name], hc_tos), HIPS, 1)

    anchors = {}
    for prefix in ("S_", "M_", "L_"):
        idle_name = prefix + "Idle"
        kk_idle = kk_clips.get(idle_name)
        hc_idle = official_clips.get(idle_name)
        if kk_idle is None or hc_idle is None:
            continue
        kk_idle_data = decompress_clip(kk_idle, kk_tos)
        hc_idle_data = decompress_clip(hc_idle, hc_tos)
        kh = first_vec(kk_idle_data, HIPS, 1)
        oh = first_vec(hc_idle_data, HIPS, 1)
        ot = first_roott(hc_idle, hc_tos)
        if pair == "kk" and side == "male" and prefix in kk_f_idles and prefix in hc_f_idles:
            # male = official female origin + KK (male - female)
            kh = kk_f_idles[prefix]
            oh = hc_f_idles[prefix]
            # RootT stays on the male clip but must track the new origin.
            # Keep official male RootT sign, shift by (new_idle_hips - old_male_idle).
            old_m = first_vec(hc_idle_data, HIPS, 1)
            new_m_idle = tuple(oh[i] + pair_scale * (first_vec(kk_idle_data, HIPS, 1)[i] - kh[i]) for i in range(3))
            shift = tuple(new_m_idle[i] - old_m[i] for i in range(3))
            ot = tuple(
                ot[i] + ((ot[i] / old_m[i]) if abs(old_m[i]) > 1e-5 else 1.0) * shift[i]
                for i in range(3)
            )
            print(f"  pair-kk {idle_name} origin_f={oh} kk_f={kh} male_idle→{new_m_idle}")
        if kh and oh:
            anchors[prefix] = (kh, oh, ot)
            print(f"  anchor {idle_name} kk={kh} off={oh} roott={ot}")

    missing = []
    for ptr in ctrl.m_AnimationClips:
        hc_clip = ptr.read()
        kk_clip = pick_kk(kk_clips, hc_clip.m_Name)
        if kk_clip is None:
            missing.append(hc_clip.m_Name)
            continue
        prefix = height_prefix(hc_clip.m_Name)
        kh, oh, ot = anchors.get(prefix, (None, None, None))
        stats = patch_clip(
            hc_clip,
            kk_clip,
            hc_tos,
            kk_tos,
            kk_idle_hips=kh,
            official_idle_hips=oh,
            official_idle_roott=ot,
            apply_hand_pos=apply_hand_pos,
            pair_scale=pair_scale,
        )
        hc_clip.save()
        print(f"  {hc_clip.m_Name} {stats}")

    print("missing", missing)
    try:
        slim_sonyu_env(env, new)
    except KeyError:
        # Shell cache is already slim; UnityPy may still report the old name.
        print("slim already done; ensure name", old, "->", new)
        found = False
        for obj in env.objects:
            if obj.type.name != "AnimatorController":
                continue
            data = obj.read()
            if data.m_Name in (old, new):
                if data.m_Name != new:
                    data.m_Name = new
                    data.save()
                found = True
                break
        if not found:
            raise
    env.save(pack="none", out_path=str(dest.parent))
    dumped = dest.parent / work.name
    if dumped.exists() and dumped != dest:
        dumped.replace(dest)
    if work.exists() and work != dest:
        work.unlink()
    print("wrote", dest, dest.stat().st_size)


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("sides", nargs="*", default=["female", "male"])
    ap.add_argument("--id", type=int, default=90)
    ap.add_argument("--kk-f", default="khs_f_00")
    ap.add_argument("--kk-m", default="khs_m_00")
    ap.add_argument("--template", type=int, default=0, help="official sou_XX to clone")
    ap.add_argument("--pair", choices=("official", "kk"), default="official")
    ap.add_argument("--pair-scale", type=float, default=1.0)
    ap.add_argument("--hand-pos", action="store_true")
    args = ap.parse_args()
    ctrls = {"female": args.kk_f, "male": args.kk_m}
    for side in args.sides:
        build_side(
            side,
            numeric=args.id,
            kk_ctrl=ctrls[side],
            template=args.template,
            pair=args.pair,
            apply_hand_pos=args.hand_pos,
            kk_f_ctrl=args.kk_f,
            pair_scale=args.pair_scale,
        )


if __name__ == "__main__":
    main()
