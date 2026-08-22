#!/usr/bin/env python3
"""Clone official sou_00 as sou_90 and transplant KK muscle clips.

Shared library despite the sou90 name: add_kk_pose / patch_sou90_from_kk /
add_tentacle_* import the path constants (KK, KK_PACK, OFFICIAL, DEST) and
muscle helpers from here. DEST's 090_01 is the path template other tools
rebase per pose.

Previous build only copied streamed/dense/const + bindings, then forced
m_MuscleClipSize to the Unity 5 KK value. HoneyCome is Unity 2021: the
typetree still had official IndexArray/ValueArrayDelta, so the written
muscle blob length != m_MuscleClipSize and Mecanim discarded the clip
(T-pose, two standing overlapping models).

This rewrite:
  * copies the whole ClipMuscleConstant (index/value arrays, xforms, flags)
  * remaps KK path hashes onto the HC avatar TOS
  * maps HC Orgasm/D_* state names back to KK clip names
  * recomputes m_MuscleClipSize from the 2021 typetree
"""

from __future__ import annotations

import copy
import json
import shutil
import sys
from pathlib import Path

import UnityPy
from UnityPy.helpers.TypeTreeHelper import write_typetree
from UnityPy.streams.EndianBinaryWriter import EndianBinaryWriter

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT.parent / "HoneyCome"
PATHS = json.loads((ROOT / "notes/paths.json").read_text())
KK = Path(PATHS["kk_root"]) / "abdata/h/anim"

OFFICIAL = {
    "female": GAME / "abdata/animator/h/female/000_01/sonyu.unity3d",
    "male": GAME / "abdata/animator/h/male/000_01/sonyu.unity3d",
}
DEST = {
    "female": GAME / "abdata/animator/h/female/090_01/sonyu.unity3d",
    "male": GAME / "abdata/animator/h/male/090_01/sonyu.unity3d",
}
KK_PACK = {
    "female": KK / "female/02_00_00.unity3d",
    "male": KK / "male/02_00_00.unity3d",
}
KK_CTRL = {"female": "khs_f_00", "male": "khs_m_00"}
OLD = {"female": "sou_f_00", "male": "sou_m_00"}
NEW = {"female": "sou_f_90", "male": "sou_m_90"}
MAP = {"female": ROOT / "bones/map_f.json", "male": ROOT / "bones/map_m.json"}
TOS = {
    "female": (ROOT / "bones/kk_female.txt", ROOT / "bones/hc_female.txt"),
    "male": (ROOT / "bones/kk_male.txt", ROOT / "bones/hc_male.txt"),
}

HEIGHTS = ("S_", "M_", "L_")

# HC suffix -> KK suffix (first match wins when inverting state_map.json)
_STATE_RAW = json.loads((ROOT / "notes/state_map.json").read_text())["map"]
HC_TO_KK: dict[str, str] = {}
for kk_suffix, hc_list in _STATE_RAW.items():
    HC_TO_KK.setdefault(kk_suffix, kk_suffix)
    for hc_suffix in hc_list:
        HC_TO_KK.setdefault(hc_suffix, kk_suffix)
HC_TO_KK.setdefault("D_Insert", "Insert")


def load_tos(path: Path) -> dict[int, str]:
    out: dict[int, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        h, p = line.split("\t", 1)
        out[int(h) & 0xFFFFFFFF] = p
    return out


def build_hash_map(side: str) -> dict[int, int]:
    stored = {int(k) & 0xFFFFFFFF: int(v) & 0xFFFFFFFF for k, v in json.loads(MAP[side].read_text())["hash_map"].items()}
    kk_tos = load_tos(TOS[side][0])
    hc_tos = load_tos(TOS[side][1])
    hc_by_path = {p: h for h, p in hc_tos.items()}
    hc_by_leaf: dict[str, list[tuple[int, str]]] = {}
    for h, p in hc_tos.items():
        hc_by_leaf.setdefault(p.split("/")[-1], []).append((h, p))

    hash_map = dict(stored)
    for kk_h, kk_p in kk_tos.items():
        if kk_p in hc_by_path:
            hash_map[kk_h] = hc_by_path[kk_p]
            continue
        leaf = kk_p.split("/")[-1]
        hits = hc_by_leaf.get(leaf)
        if not hits:
            continue
        # prefer shortest path with the same leaf
        hc_h, _ = min(hits, key=lambda e: (len(e[1]), e[1]))
        hash_map[kk_h] = hc_h
    return hash_map


def controller_clips(ctrl) -> dict:
    out = {}
    for ptr in ctrl.m_AnimationClips:
        clip = ptr.read()
        out[clip.m_Name] = clip
    return out


def find_controller(env, name: str):
    for obj in env.objects:
        if obj.type.name != "AnimatorController":
            continue
        data = obj.read()
        if data.m_Name == name:
            return data
    raise KeyError(name)


def pick_kk(kk_clips: dict, hc_name: str):
    if hc_name in kk_clips:
        return kk_clips[hc_name]
    prefix, suffix = "", hc_name
    for h in HEIGHTS:
        if hc_name.startswith(h):
            prefix, suffix = h, hc_name[len(h) :]
            break
    kk_suffix = HC_TO_KK.get(suffix)
    if kk_suffix:
        cand = prefix + kk_suffix
        if cand in kk_clips:
            return kk_clips[cand]
    if suffix.startswith("D_"):
        cand = prefix + suffix[2:]
        if cand in kk_clips:
            return kk_clips[cand]
    return None


def remap_bindings(kk_clip, hash_map: dict[int, int]):
    binds = [copy.copy(b) for b in kk_clip.m_ClipBindingConstant.genericBindings]
    hit = miss = 0
    for b in binds:
        old = int(b.path) & 0xFFFFFFFF
        if old in hash_map:
            b.path = hash_map[old]
            hit += 1
        else:
            miss += 1
    return binds, hit, miss


def _copy_attr(dst, src, name: str) -> None:
    if hasattr(src, name) and hasattr(dst, name):
        setattr(dst, name, getattr(src, name))


def copy_muscle(hc_clip, kk_clip) -> None:
    hc_clip.m_PositionCurves = []
    hc_clip.m_RotationCurves = []
    hc_clip.m_ScaleCurves = []
    hc_clip.m_EulerCurves = []
    hc_clip.m_FloatCurves = []
    hc_clip.m_PPtrCurves = []
    hc_clip.m_CompressedRotationCurves = []
    hc_clip.m_Compressed = False
    hc_clip.m_Legacy = False
    hc_clip.m_SampleRate = kk_clip.m_SampleRate
    hc_clip.m_UseHighQualityCurve = False
    hc_clip.m_WrapMode = kk_clip.m_WrapMode

    hc_mc = hc_clip.m_MuscleClip
    kk_mc = kk_clip.m_MuscleClip

    for name in (
        "m_StartTime",
        "m_StopTime",
        "m_OrientationOffsetY",
        "m_Level",
        "m_CycleOffset",
        "m_AverageAngularSpeed",
        "m_AverageSpeed",
        "m_DeltaPose",
        "m_StartX",
        "m_StopX",
        "m_LeftFootStartX",
        "m_RightFootStartX",
        "m_Mirror",
        "m_LoopTime",
        "m_LoopBlend",
        "m_LoopBlendOrientation",
        "m_LoopBlendPositionY",
        "m_LoopBlendPositionXZ",
        "m_StartAtOrigin",
        "m_KeepOriginalOrientation",
        "m_KeepOriginalPositionY",
        "m_KeepOriginalPositionXZ",
        "m_HeightFromFeet",
        "m_IndexArray",
        "m_ValueArrayDelta",
        "m_ValueArrayReferencePose",
        "m_AdditionalCurveIndexArray",
        "m_MotionStartX",
        "m_MotionStopX",
    ):
        _copy_attr(hc_mc, kk_mc, name)

    # Unity 2021 humanoid expects IndexArray length 200. KK is 161 x -1.
    # Pad with -1 so we do not keep official mappings into missing curves.
    idx = list(hc_mc.m_IndexArray)
    if len(idx) < 200:
        idx = idx + [-1] * (200 - len(idx))
    elif len(idx) > 200:
        idx = idx[:200]
    hc_mc.m_IndexArray = idx

    hc_in = hc_mc.m_Clip.data
    kk_in = kk_mc.m_Clip.data
    hc_in.m_StreamedClip.curveCount = kk_in.m_StreamedClip.curveCount
    hc_in.m_StreamedClip.data = list(kk_in.m_StreamedClip.data)
    hc_in.m_DenseClip.m_FrameCount = kk_in.m_DenseClip.m_FrameCount
    hc_in.m_DenseClip.m_CurveCount = kk_in.m_DenseClip.m_CurveCount
    hc_in.m_DenseClip.m_SampleRate = kk_in.m_DenseClip.m_SampleRate
    hc_in.m_DenseClip.m_BeginTime = kk_in.m_DenseClip.m_BeginTime
    hc_in.m_DenseClip.m_SampleArray = list(kk_in.m_DenseClip.m_SampleArray)
    hc_in.m_ConstantClip.data = list(kk_in.m_ConstantClip.data)

    # bindings assigned by caller after remap so a reused KK clip is not mutated


def muscle_blob_size(clip) -> int:
    reader = clip.object_reader
    node = reader._get_typetree_node()
    muscle_node = next(c for c in node.m_Children if c.m_Name == "m_MuscleClip")
    writer = EndianBinaryWriter(endian=reader.reader.endian)
    write_typetree(clip.m_MuscleClip, muscle_node, writer, reader.assets_file)
    return len(writer.bytes)


def build_side(side: str) -> None:
    src = OFFICIAL[side]
    dest = DEST[side]
    dest.parent.mkdir(parents=True, exist_ok=True)
    work = ROOT / "bundles" / f"{side}_sonyu_90.unity3d"
    print(f"copy {src} -> {work}")
    shutil.copy2(src, work)

    hash_map = build_hash_map(side)
    print(f"hash_map {len(hash_map)}")

    kk_env = UnityPy.load(str(KK_PACK[side]))
    kk_clips = controller_clips(find_controller(kk_env, KK_CTRL[side]))
    print("kk clips", len(kk_clips))

    env = UnityPy.load(str(work))
    old, new = OLD[side], NEW[side]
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
                ab.m_Container[i] = (str(key).replace(old, new).replace("000_01", "090_01"), info)
                print("container", key, "->", ab.m_Container[i][0])
        ab.save()

    patched, missing = 0, []
    for ptr in ctrl.m_AnimationClips:
        hc_clip = ptr.read()
        kk_clip = pick_kk(kk_clips, hc_clip.m_Name)
        if kk_clip is None:
            missing.append(hc_clip.m_Name)
            continue
        binds, hit, miss = remap_bindings(kk_clip, hash_map)
        copy_muscle(hc_clip, kk_clip)
        hc_clip.m_ClipBindingConstant.genericBindings = binds
        size = muscle_blob_size(hc_clip)
        hc_clip.m_MuscleClipSize = size
        hc_clip.save()
        patched += 1
        print(
            f"  {hc_clip.m_Name} muscle={size} "
            f"binds={len(hc_clip.m_ClipBindingConstant.genericBindings)} "
            f"idx={len(hc_clip.m_MuscleClip.m_IndexArray)} "
            f"delta={len(hc_clip.m_MuscleClip.m_ValueArrayDelta)} "
            f"hash {hit}/{hit + miss}"
        )

    print(f"patched {patched} missing {missing}")
    env.save(pack="none", out_path=str(dest.parent))
    dumped = dest.parent / work.name
    if dumped.exists() and dumped != dest:
        dumped.replace(dest)
    print("wrote", dest, dest.stat().st_size)


def main() -> None:
    sides = sys.argv[1:] or ["female", "male"]
    for side in sides:
        build_side(side)


if __name__ == "__main__":
    main()
