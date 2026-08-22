#!/usr/bin/env python3
"""Forward-kinematics an h_item prefab so its authored shape can be measured without
the game.

The item's own root carries no animation: it is parented to the female's `cf_j_root`,
which sits on the floor (y=0) in every tentacle pose. So FK from the prefab root gives
positions in her floor-level space, directly comparable to her bone heights.

  python3 tools/item_fk.py                       # every tentacle variant, M_Idle
  python3 tools/item_fk.py --clip M_OLoop
  python3 tools/item_fk.py --ctrl tok_i_27_shokushu --dump-tips
"""

from __future__ import annotations

import argparse
import sys
import zlib
from pathlib import Path

import numpy as np
import UnityPy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from clip_codec import decompress_clip  # noqa: E402
from unity_io import controller_clips, find_controller, load  # noqa: E402

GAME = ROOT.parent / "HoneyCome"
PREFABS = GAME / "abdata/h/h_item/010_01.unity3d"
ANIM = GAME / "abdata/animator/h/h_item/010_01/tokushu.unity3d"

# item animator -> prefab it drives (from the hitemobj rows)
VARIANTS = (
    ("tok_i_24_shokushu", "p_item_shokushu2", "A 24 地板"),
    ("tok_i_25_shokushu", "p_item_shokushu2", "B 25 奉仕"),
    ("tok_i_26_shokushu", "p_item_shokushu2", "C 26 地板"),
    ("tok_i_27_shokushu", "p_item_shokushu", "D 27 吊"),
    ("tok_i_28_shokushu", "p_item_shokushu", "E 28 吊"),
)
TIPS = ("n_joint_handL", "n_joint_handR", "n_joint_legL", "n_joint_legR", "n_joint_kokan", "n_joint_mouth")


def quat_mul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    x1, y1, z1, w1 = a
    x2, y2, z2, w2 = b
    return np.array(
        [
            w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
            w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
            w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
            w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
        ]
    )


def quat_rot(q: np.ndarray, v: np.ndarray) -> np.ndarray:
    x, y, z, w = q
    u = np.array([x, y, z])
    return v + 2.0 * np.cross(u, np.cross(u, v) + w * v)


def hierarchy(root_name: str) -> tuple[dict[str, dict], list[str]]:
    """path -> {parent, name, pos, rot}. Paths are relative to the prefab root, which is
    how AnimationClip binding paths are expressed."""
    env = UnityPy.load(str(PREFABS))
    transforms = {}
    root_tr = None
    for obj in env.objects:
        if obj.type.name != "Transform":
            continue
        tr = obj.read()
        transforms[tr.object_reader.path_id] = tr
        try:
            if tr.m_GameObject.read().m_Name == root_name and root_tr is None:
                root_tr = tr
        except Exception:
            continue
    if root_tr is None:
        raise SystemExit(f"prefab {root_name} not found in {PREFABS.name}")

    nodes: dict[str, dict] = {}
    order: list[str] = []

    def name_of(tr) -> str:
        return tr.m_GameObject.read().m_Name

    def walk(tr, prefix: str, parent: str | None) -> None:
        for child_ptr in tr.m_Children:
            child = child_ptr.read()
            nm = name_of(child)
            path = f"{prefix}/{nm}" if prefix else nm
            p = child.m_LocalPosition
            r = child.m_LocalRotation
            nodes[path] = {
                "parent": parent,
                "name": nm,
                "pos": np.array([p.x, p.y, p.z], dtype=float),
                "rot": np.array([r.x, r.y, r.z, r.w], dtype=float),
            }
            order.append(path)
            walk(child, path, path)

    walk(root_tr, "", None)
    return nodes, order


def frame0(ctrl_name: str, clip_name: str, tos: dict[int, str]) -> dict[tuple[str, int], list[float]]:
    env = load(str(ANIM))
    clips = controller_clips(find_controller(env, ctrl_name))
    clip = clips.get(clip_name)
    if clip is None:
        raise SystemExit(f"{ctrl_name} has no clip {clip_name}; has {sorted(clips)[:6]}…")
    data = decompress_clip(clip, tos)
    out: dict[tuple[str, int], list[float]] = {}
    for track in data["tracks"]:
        vals = []
        for axis in sorted(track["components"]):
            keys = track["components"][axis]
            vals.append(keys[0]["v"] if keys else 0.0)
        out[(track["path"], track["attribute"])] = vals
    return out


def build_tos(paths: list[str], root_name: str) -> dict[int, str]:
    """Generic bindings key a transform by CRC32 of its path. Try both the
    root-relative and root-prefixed spellings and keep whichever the clip uses."""
    tos: dict[int, str] = {}
    for path in paths:
        tos[zlib.crc32(path.encode("utf8")) & 0xFFFFFFFF] = path
        tos[zlib.crc32(f"{root_name}/{path}".encode("utf8")) & 0xFFFFFFFF] = path
    return tos


def solve(ctrl_name: str, prefab: str, clip_name: str) -> tuple[dict[str, np.ndarray], int, int]:
    nodes, order = hierarchy(prefab)
    anim = frame0(ctrl_name, clip_name, build_tos(order, prefab))

    world: dict[str | None, tuple[np.ndarray, np.ndarray]] = {
        None: (np.zeros(3), np.array([0.0, 0.0, 0.0, 1.0]))
    }
    hit = 0
    for path in order:
        node = nodes[path]
        pos, rot = node["pos"], node["rot"]
        a_pos = anim.get((path, 1))
        a_rot = anim.get((path, 2))
        if a_pos and len(a_pos) >= 3:
            pos = np.array(a_pos[:3], dtype=float)
            hit += 1
        if a_rot and len(a_rot) >= 4:
            rot = np.array(a_rot[:4], dtype=float)
        p_pos, p_rot = world[node["parent"]]
        world[path] = (p_pos + quat_rot(p_rot, pos), quat_mul(p_rot, rot))
    return {k: v[0] for k, v in world.items() if k is not None}, hit, len(order)


def strand_gaps(ctrl_name: str, prefab: str, clip_name: str = "M_Idle") -> dict[str, float]:
    """joint name -> how far that strand's first joint starts from its attach marker.

    The marker is what gets parented onto a bone, so this distance is exactly the gap
    between the bone and where the strand's geometry begins. A's and E's strands stay
    within 0.09m and read as wrapped; D's leg strands start 0.376m out and hang in the air
    in every pose. The offset is baked into the clip, so a strand over the threshold is
    better left unbound (HC_KKHPose then hides it) than bound to some other bone.
    """
    pos, _, _ = solve(ctrl_name, prefab, clip_name)
    gaps: dict[str, float] = {}
    for path, world in pos.items():
        leaf = path.rsplit("/", 1)[-1]
        if not leaf.endswith("_00") or not leaf.startswith("j_S_"):
            continue
        joint = None
        for part in path.split("/"):
            if part.startswith("n_joint_"):
                joint = part
                break
        if joint is None:
            continue
        d = float(np.linalg.norm(world))
        if joint not in gaps or d < gaps[joint]:
            gaps[joint] = d
    return gaps


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", default="M_Idle")
    ap.add_argument("--ctrl", help="only this animator")
    ap.add_argument("--dump-tips", action="store_true")
    ap.add_argument("--gaps", action="store_true", help="每股近端离挂点多远（决定该不该绑）")
    args = ap.parse_args()

    if args.gaps:
        for ctrl, prefab, label in VARIANTS:
            if args.ctrl and args.ctrl != ctrl:
                continue
            gaps = strand_gaps(ctrl, prefab, args.clip)
            print(f"=== {label}  {ctrl}")
            for joint, d in sorted(gaps.items(), key=lambda kv: kv[1]):
                flag = "绑" if d <= 0.15 else "太远，别绑"
                print(f"    {joint:<18} {d:5.3f}m   {flag}")
        return

    for ctrl, prefab, label in VARIANTS:
        if args.ctrl and args.ctrl != ctrl:
            continue
        pos, hit, total = solve(ctrl, prefab, args.clip)
        ys = np.array([p[1] for p in pos.values()])
        zs = np.array([p[2] for p in pos.values()])
        xs = np.array([p[0] for p in pos.values()])
        print(f"=== {label}  {ctrl} / {prefab}  clip={args.clip}")
        print(f"    节点 {total}（动画覆盖 {hit}）")
        print(f"    y {ys.min():+.2f} … {ys.max():+.2f}   x {xs.min():+.2f} … {xs.max():+.2f}   z {zs.min():+.2f} … {zs.max():+.2f}")
        tips = {p.rsplit("/", 1)[-1]: v for p, v in pos.items() if p.rsplit("/", 1)[-1] in TIPS}
        for name in TIPS:
            v = tips.get(name)
            if v is not None:
                print(f"    {name:<16} ({v[0]:+.3f}, {v[1]:+.3f}, {v[2]:+.3f})")
        if args.dump_tips:
            high = sorted(pos.items(), key=lambda kv: -kv[1][1])[:5]
            print("    最高的 5 个节点:")
            for p, v in high:
                print(f"      y={v[1]:+.2f}  {p.rsplit('/',1)[-1]}")


if __name__ == "__main__":
    main()
