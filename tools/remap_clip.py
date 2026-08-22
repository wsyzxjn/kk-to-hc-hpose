#!/usr/bin/env python3
"""Remap KK clip JSON tracks onto HC bone paths and write Unity YAML .anim."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ATTR_NAME = {1: "m_LocalPosition", 2: "m_LocalRotation", 3: "m_LocalScale", 4: "m_LocalEulerAngles"}
COMP = {0: "x", 1: "y", 2: "z", 3: "w"}


def yaml_escape(s: str) -> str:
    return s.replace("\\", "\\\\")


def write_anim(data: dict, dest: Path) -> None:
    """Unity 2021 generic AnimationClip YAML (uncompressed curves)."""
    pos, rot, scale, euler, floats = [], [], [], [], []
    for track in data["tracks"]:
        attr = track["attribute"]
        path = track["path"]
        comps = track["components"]
        if attr in (1, 3, 4):
            # vec3
            times = sorted({k["t"] for c in comps.values() for k in c})
            keys = []
            for t in times:
                val = {}
                slope_in = {}
                slope_out = {}
                for i, axis in enumerate("xyz"):
                    series = comps.get(i, [])
                    hit = next((k for k in series if abs(k["t"] - t) < 1e-5), None)
                    if hit is None:
                        # hold last
                        prev = [k for k in series if k["t"] <= t]
                        hit = prev[-1] if prev else {"v": 0.0, "in": 0.0, "out": 0.0}
                    val[axis] = hit["v"]
                    slope_in[axis] = 0.0 if hit.get("in") is None else hit["in"]
                    slope_out[axis] = hit.get("out") or 0.0
                keys.append((t, val, slope_in, slope_out))
            bucket = {1: pos, 3: scale, 4: euler}[attr]
            bucket.append((path, keys))
        elif attr == 2:
            times = sorted({k["t"] for c in comps.values() for k in c})
            keys = []
            for t in times:
                val = {}
                slope_in = {}
                slope_out = {}
                for i, axis in enumerate("xyzw"):
                    series = comps.get(i, [])
                    hit = next((k for k in series if abs(k["t"] - t) < 1e-5), None)
                    if hit is None:
                        prev = [k for k in series if k["t"] <= t]
                        hit = prev[-1] if prev else {"v": 0.0 if axis != "w" else 1.0, "in": 0.0, "out": 0.0}
                    val[axis] = hit["v"]
                    slope_in[axis] = 0.0 if hit.get("in") is None else hit["in"]
                    slope_out[axis] = hit.get("out") or 0.0
                keys.append((t, val, slope_in, slope_out))
            rot.append((path, keys))
        else:
            series = comps.get(0, [])
            floats.append((path, attr, series))

    lines = [
        "%YAML 1.1",
        "%TAG !u! tag:unity3d.com,2011:",
        "--- !u!74 &7400000",
        "AnimationClip:",
        "  m_ObjectHideFlags: 0",
        "  m_CorrespondingSourceObject: {fileID: 0}",
        "  m_PrefabInstance: {fileID: 0}",
        "  m_PrefabAsset: {fileID: 0}",
        f"  m_Name: {data['name']}",
        "  serializedVersion: 6",
        "  m_Legacy: 0",
        "  m_Compressed: 0",
        "  m_UseHighQualityCurve: 1",
        "  m_RotationCurves:",
    ]

    def emit_vec(entries, indent="  "):
        if not entries:
            lines.append(f"{indent}[]")
            return
        for path, keys in entries:
            lines.append(f"{indent}- curve:")
            lines.append(f"{indent}    serializedVersion: 2")
            lines.append(f"{indent}    m_Curve:")
            for t, val, inn, out in keys:
                axes = "".join(f"{a}: {val[a]}" for a in val)
                # proper yaml
                vstr = ", ".join(f"{a}: {val[a]}" for a in val)
                istr = ", ".join(f"{a}: {inn[a]}" for a in val)
                ostr = ", ".join(f"{a}: {out[a]}" for a in val)
                wstr = ", ".join(f"{a}: 0.33333334" for a in val)
                lines.append(f"{indent}    - serializedVersion: 3")
                lines.append(f"{indent}      time: {t}")
                lines.append(f"{indent}      value: {{{vstr}}}")
                lines.append(f"{indent}      inSlope: {{{istr}}}")
                lines.append(f"{indent}      outSlope: {{{ostr}}}")
                lines.append(f"{indent}      tangentMode: 0")
                lines.append(f"{indent}      weightedMode: 0")
                lines.append(f"{indent}      inWeight: {{{wstr}}}")
                lines.append(f"{indent}      outWeight: {{{wstr}}}")
            lines.append(f"{indent}    m_PreInfinity: 2")
            lines.append(f"{indent}    m_PostInfinity: 2")
            lines.append(f"{indent}    m_RotationOrder: 4")
            lines.append(f"{indent}  path: {yaml_escape(path)}")

    emit_vec(rot)
    lines.append("  m_CompressedRotationCurves: []")
    lines.append("  m_EulerCurves:")
    emit_vec(euler)
    lines.append("  m_PositionCurves:")
    emit_vec(pos)
    lines.append("  m_ScaleCurves:")
    emit_vec(scale)
    lines.append("  m_FloatCurves:")
    if not floats:
        lines.append("    []")
    else:
        for path, attr, series in floats:
            lines.append("  - curve:")
            lines.append("      serializedVersion: 2")
            lines.append("      m_Curve:")
            for k in series:
                inn = 0.0 if k.get("in") is None else k["in"]
                lines.append("      - serializedVersion: 3")
                lines.append(f"        time: {k['t']}")
                lines.append(f"        value: {k['v']}")
                lines.append(f"        inSlope: {inn}")
                lines.append(f"        outSlope: {k.get('out') or 0.0}")
                lines.append("        tangentMode: 0")
                lines.append("        weightedMode: 0")
                lines.append("        inWeight: 0.33333334")
                lines.append("        outWeight: 0.33333334")
            lines.append("      m_PreInfinity: 2")
            lines.append("      m_PostInfinity: 2")
            lines.append("      m_RotationOrder: 4")
            lines.append(f"    attribute: {attr}")
            lines.append(f"    path: {yaml_escape(path)}")
            lines.append("    classID: 95")
            lines.append("    script: {fileID: 0}")
    lines += [
        "  m_PPtrCurves: []",
        f"  m_SampleRate: {data['sample_rate']}",
        "  m_WrapMode: 0",
        "  m_Bounds:",
        "    m_Center: {x: 0, y: 0, z: 0}",
        "    m_Extent: {x: 0, y: 0, z: 0}",
        "  m_ClipBindingConstant:",
        "    genericBindings: []",
        "    pptrCurveMapping: []",
        "  m_AnimationClipSettings:",
        "    serializedVersion: 2",
        "    m_AdditiveReferencePoseClip: {fileID: 0}",
        "    m_AdditiveReferencePoseTime: 0",
        f"    m_StartTime: {data['start']}",
        f"    m_StopTime: {data['stop']}",
        "    m_OrientationOffsetY: 0",
        "    m_Level: 0",
        "    m_CycleOffset: 0",
        "    m_HasAdditiveReferencePose: 0",
        f"    m_LoopTime: {1 if data['loop'] else 0}",
        "    m_LoopBlend: 0",
        "    m_LoopBlendOrientation: 0",
        "    m_LoopBlendPositionY: 0",
        "    m_LoopBlendPositionXZ: 0",
        "    m_KeepOriginalOrientation: 0",
        "    m_KeepOriginalPositionY: 1",
        "    m_KeepOriginalPositionXZ: 0",
        "    m_HeightFromFeet: 0",
        "    m_Mirror: 0",
        "  m_EditorCurves: []",
        "  m_EulerEditorCurves: []",
        "  m_HasGenericRootTransform: 1",
        "  m_HasMotionFloatCurves: 0",
        "  m_Events: []",
        "",
    ]
    dest.write_text("\n".join(lines), encoding="utf-8")


def remap_tracks(data: dict, bone_map: dict) -> tuple[dict, dict]:
    leaf_map = bone_map["map"]
    kept, dropped = [], []
    for track in data["tracks"]:
        leaf = track["path"].split("/")[-1] if not track["path"].startswith("hash_") else None
        if leaf and leaf in leaf_map:
            new = dict(track)
            new["path"] = leaf_map[leaf]["hc_path"]
            new["path_hash"] = leaf_map[leaf]["hc_hash"]
            new["kk_path"] = track["path"]
            kept.append(new)
        else:
            dropped.append(track["path"])
    out = dict(data)
    out["tracks"] = kept
    stats = {
        "kept": len(kept),
        "dropped": len(dropped),
        "dropped_paths": dropped,
    }
    return out, stats


def apply_state_name(data: dict, new_name: str) -> dict:
    out = dict(data)
    out["name"] = new_name
    out["source_name"] = data.get("source_name", data["name"])
    return out


def main() -> None:
    pose = json.loads((ROOT / "notes" / "first_pose.json").read_text(encoding="utf-8"))
    state_map = json.loads((ROOT / "notes" / "state_map.json").read_text(encoding="utf-8"))
    heights = pose.get("heights", ["M"])
    src_root = ROOT / "extract" / "kk" / pose["kk_id"]
    dst_root = ROOT / "retarget" / pose["hc_new_id"]

    summary = {}
    for side, map_name in (("female", "map_f.json"), ("male", "map_m.json")):
        bone_map = json.loads((ROOT / "bones" / map_name).read_text(encoding="utf-8"))
        side_stats = {}
        for height in heights:
            for kk_state, hc_states in state_map["map"].items():
                src = src_root / side / f"{height}_{kk_state}.json"
                if not src.exists():
                    side_stats[f"{height}_{kk_state}"] = "missing"
                    continue
                data = json.loads(src.read_text(encoding="utf-8"))
                remapped, stats = remap_tracks(data, bone_map)
                for hc_state in hc_states:
                    named = apply_state_name(remapped, f"{height}_{hc_state}")
                    dest_dir = dst_root / side
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    stem = f"{height}_{hc_state}"
                    (dest_dir / f"{stem}.json").write_text(
                        json.dumps(named, ensure_ascii=False) + "\n", encoding="utf-8"
                    )
                    write_anim(named, dest_dir / f"{stem}.anim")
                side_stats[f"{height}_{kk_state}"] = stats
        summary[side] = side_stats
        print(side, "clips", sum(1 for v in side_stats.values() if isinstance(v, dict)))

    (dst_root / "remap_stats.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
