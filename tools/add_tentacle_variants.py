#!/usr/bin/env python3
"""Extra tentacle variants, added without building a single new bundle.

Two kinds, both pure Excel-row work:

  * 特殊 list — reuse an existing trial's female bundle and swap only the item row, so
    the same pose can be compared side by side with tentacle C / D / E. The row keeps
    pointing at the other trial's `tokushu_NNN.unity3d`, so no animation is copied.

  * 奉仕 list — clone an official oral pose row and hand it tentacle B's items. B is the
    only variant whose item animator covers the oral state set (its 63 states contain
    all 45 of `hou_f_*`), and its strands attach to head / upper arms / thigh, which is
    what an oral scene needs.

IDs must be free in *every* mode table: HC_KKHPose's shells.json is keyed by bare pose
ID, so an ID that also exists in another mode would drag that pose's voice/face along.

  python3 tools/add_tentacle_variants.py --dry-run
  python3 tools/add_tentacle_variants.py
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

import UnityPy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from add_tentacle_samples import PLUGIN_SHELLS, SHELLS, backup  # noqa: E402
from item_fk import strand_gaps  # noqa: E402

GAME = ROOT.parent / "HoneyCome"
ANIM_000 = GAME / "abdata/list/h/animationinfo/000_01.unity3d"
ANIM_010 = GAME / "abdata/list/h/animationinfo/010_01.unity3d"
HITEM_000 = GAME / "abdata/list/h/hitemobj/000_01.unity3d"
HITEM_010 = GAME / "abdata/list/h/hitemobj/010_01.unity3d"

# 特殊 list: same female pose as trial 192, different tentacle
TOKUSHU_VARIANTS = (
    {"id": 201, "label": "触手试作・C上腕缠", "item_from": 26, "female_from": 192, "shell": 24},
    {"id": 202, "label": "触手试作・D長触手", "item_from": 27, "female_from": 192, "shell": 24},
    {"id": 203, "label": "触手试作・E長触手", "item_from": 28, "female_from": 192, "shell": 24},
    # D/E 的股按悬吊姿势编的，配站姿看是否比地板姿势稳。女方都用 195（站立正对），
    # 这样和 202/203（同样的 D/E 配地板 192）构成 2×2 对照。
    {"id": 206, "label": "触手试作・D立ち", "item_from": 27, "female_from": 195, "shell": 24},
    {"id": 207, "label": "触手试作・E立ち", "item_from": 28, "female_from": 195, "shell": 24},
)

# 换绑测试：女方姿势和道具都固定（195 站立正对 + 触手 A），只改每股挂到哪根骨头。
# A 的股贴合度最好（手 0.07m、腿 0.085m），所以挂到任何骨头都能缠住；不确定的是股的
# 走向——它是烘死的，会朝目标骨头局部坐标系的那个方向甩出去。
REBIND_VARIANTS = (
    {
        "id": 208,
        "label": "触手试作・缠胸",
        "item_from": 24,
        "female_from": 195,
        "shell": 24,
        "rebind": {"n_joint_handL": "cf_j_bust01_L", "n_joint_handR": "cf_j_bust01_R"},
    },
    {
        "id": 209,
        "label": "触手试作・捆手腕",
        "item_from": 24,
        "female_from": 195,
        "shell": 24,
        "rebind": {"n_joint_legL": "cf_j_hand_L", "n_joint_legR": "cf_j_hand_R"},
    },
    {
        "id": 210,
        "label": "触手试作・缠颈腰",
        "item_from": 24,
        "female_from": 195,
        "shell": 24,
        "rebind": {"n_joint_handL": "cf_j_neck", "n_joint_handR": "cf_j_waist01"},
    },
    # 纯脖子：两股都挂在颈部的两根骨头上，方便单独判断颈部的走向好不好看。
    # 两股的走向是左右镜像的，所以会像颈圈上伸出两条。
    {
        "id": 211,
        "label": "触手试作・缠颈",
        "item_from": 24,
        "female_from": 195,
        "shell": 24,
        "rebind": {"n_joint_handL": "cf_j_neck", "n_joint_handR": "cf_s_neck"},
    },
)

# 奉仕 list: official oral pose + tentacle B. drop_male empties the male asset fields the
# way the official item-only poses (特殊 ディルドオナニー) do — untested in 奉仕 mode, so
# one of the two keeps the male as a safe baseline.
ORAL_VARIANTS = (
    {"id": 204, "label": "触手侍奉・フェラ", "oral_from": 0, "drop_male": False},
    {"id": 205, "label": "触手侍奉・ノーハンドフェラ", "oral_from": 13, "drop_male": True},
)
TENTACLE_B = 25

# 每股的近端偏移是烘死在 clip 里的（`item_fk.py --gaps`）。四肢股偏得远就会悬在空中，
# 实机确认 D 的腿股 0.37m 明显不接触，而胯/后穴股即便 0.3m 也没问题——它们本来就从
# 体内出来。所以只对四肢股设阈值；口股一律不绑，除非体位本身有口部适配。
LIMB_JOINTS = ("n_joint_handL", "n_joint_handR", "n_joint_legL", "n_joint_legR")
NEVER_BIND = ("n_joint_mouth",)
LIMB_GAP_MAX = 0.15
# hitemobj 的 オブジェクト 列 -> (道具动画, 预制)，用来量那一行的各股偏移
ITEM_ANIMATORS = {
    "p_item_shokushu2": "p_item_shokushu2",
    "p_item_shokushu": "p_item_shokushu",
}
# 奉仕表只有 5 个绑定槽而触手 B 用了 6 个：口部那条最重要，右腿那条最先牺牲。
ORAL_BINDING_PRIORITY = (
    "n_joint_kokan",
    "n_joint_handL",
    "n_joint_handR",
    "n_joint_legL",
    "n_joint_legR",
)


def table(env, name):
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        data = obj.read()
        if getattr(data, "m_Name", "") == name:
            return data
    raise SystemExit(f"table {name} missing")


def rows_of(data):
    return [r for r in data.list if len(list(r.List)) > 1]


def header(data):
    return list(rows_of(data)[0].List)


def find_row(data, col: int, value: str):
    for r in rows_of(data)[1:]:
        cells = list(r.List)
        if cells[col] == value:
            return r
    return None


def add_animinfo_row(path: Path, name: str, src_id: int, new_id: int, edits: dict[str, str], dry: bool) -> bool:
    env = UnityPy.load(str(path))
    data = table(env, name)
    head = header(data)
    if find_row(data, 1, str(new_id)) is not None:
        print(f"  {name}: ID {new_id} 已存在，跳过")
        return False
    src = find_row(data, 1, str(src_id))
    if src is None:
        raise SystemExit(f"{name}: 找不到源行 ID {src_id}")
    cells = list(src.List)
    for key, value in edits.items():
        if key not in head:
            raise SystemExit(f"{name}: 没有列 {key}")
        cells[head.index(key)] = value
    cells[1] = str(new_id)
    print(f"  {name}: + ID {new_id}  {cells[0]}  (克隆 {src_id})")
    for key in ("assetpath［女］", "アニメーション名［女］", "アニメーション名［男］", "場所", "アイテムがいるか"):
        if key in head:
            print(f"       {key} = {cells[head.index(key)]!r}")
    if dry:
        return True
    neu = copy.copy(src)
    neu.List = cells
    data.list.append(neu)
    data.save()
    backup(path)
    env.save(pack="none", out_path=str(path.parent))
    return True


def add_item_rows(
    src_path: Path,
    src_table: str,
    src_motion: int,
    dst_path: Path,
    dst_table: str,
    new_motion: int,
    dry: bool,
    keep: tuple[str, ...] = (),
    rebind: dict[str, str] | None = None,
) -> bool:
    """Copy a motion's item rows into another table.

    `keep` orders the item joints by importance, for when the destination table has
    fewer binding slots than the source row uses (奉仕 has 5, 特殊 has 8): the whole-object
    binding is always kept, then these in order, and the rest are dropped.
    """
    src_env = UnityPy.load(str(src_path))

    src_data = table(src_env, src_table)
    src_head = header(src_data)
    mi, ii = src_head.index("モーションリストid"), src_head.index("id")
    src_rows = [list(r.List) for r in rows_of(src_data)[1:] if list(r.List)[mi] == str(src_motion)]
    if not src_rows:
        raise SystemExit(f"{src_table}: 没有 motion {src_motion} 的道具行")

    same_file = src_path == dst_path
    dst_env = src_env if same_file else UnityPy.load(str(dst_path))
    dst_data = src_data if src_table == dst_table and same_file else table(dst_env, dst_table)
    dst_head = header(dst_data)
    d_mi, d_ii = dst_head.index("モーションリストid"), dst_head.index("id")
    if any(list(r.List)[d_mi] == str(new_motion) for r in rows_of(dst_data)[1:]):
        print(f"  {dst_table}: motion {new_motion} 已存在，跳过")
        return False

    used = {list(r.List)[d_ii] for r in rows_of(dst_data)[1:]}
    next_id = max((int(v) for v in used if v.isdigit()), default=0) + 1
    width = len(dst_head)
    proto = list(rows_of(dst_data)[1].List)
    groups_fit = (width - 10) // 5

    for src_cells in src_rows:
        cells = list(proto)
        # 前 10 列（特殊名/motion/id/manifest/asset/オブジェクト/ベース…）逐列照抄
        for c in range(min(10, width)):
            cells[c] = src_cells[c]
        # 绑定组：每组 5 列。奉仕表只有 5 组，触手 B 有 6 组，多的那组按 keep 的优先级丢。
        src_groups = [src_cells[10 + g * 5 : 15 + g * 5] for g in range((len(src_cells) - 10) // 5)]
        src_groups = [g for g in src_groups if any(x.strip() for x in g)]
        gaps = {}
        prefab = ITEM_ANIMATORS.get(src_cells[5])
        if prefab:
            try:
                gaps = strand_gaps(src_cells[9], prefab)
            except Exception as ex:
                print(f"       量偏移失败（{src_cells[9]}）: {ex}")
        usable = []
        for group in src_groups:
            joint = group[3].strip()
            gap = gaps.get(joint)
            if joint in NEVER_BIND:
                print(f"       不绑 {joint}：需要体位有口部适配")
                continue
            if joint in LIMB_JOINTS and gap is not None and gap > LIMB_GAP_MAX:
                print(f"       不绑 {joint}：动画里离骨头 {gap:.3f}m，会悬空")
                continue
            usable.append(group)
        src_groups = usable
        if keep and len(src_groups) > groups_fit:
            def rank(group: list[str]) -> int:
                joint = group[3].strip()
                if not joint:
                    return -1  # 整体绑定，必须留
                return keep.index(joint) if joint in keep else len(keep)

            src_groups = sorted(src_groups, key=rank)
        dropped = src_groups[groups_fit:]

        for g in range(groups_fit):
            block = src_groups[g] if g < len(src_groups) else ["", "", "", "", ""]
            cells[10 + g * 5 : 15 + g * 5] = block
        if rebind:
            for g in range(groups_fit):
                joint = cells[13 + g * 5].strip()
                target = rebind.get(joint)
                if target and cells[12 + g * 5] != target:
                    print(f"       换绑 {joint}: {cells[12 + g * 5]} -> {target}")
                    cells[12 + g * 5] = target
        cells[d_mi] = str(new_motion)
        cells[d_ii] = str(next_id)
        obj_name = cells[5] if len(cells) > 5 else "?"
        bound = [
            f"{cells[13 + g * 5] or '(整体)'}→{cells[12 + g * 5]}"
            for g in range(groups_fit)
            if cells[12 + g * 5].strip()
        ]
        print(f"  {dst_table}: + motion {new_motion} id {next_id}  {obj_name}")
        print(f"       绑定 {bound}")
        if dropped:
            lost = [f"{g[3] or '(整体)'}→{g[2]}" for g in dropped if g[2].strip()]
            if lost:
                print(f"       放不下（本表只有 {groups_fit} 个绑定槽）: {lost}")
        next_id += 1
        if dry:
            continue
        neu = copy.copy(rows_of(dst_data)[1])
        neu.List = cells
        dst_data.list.append(neu)

    if dry:
        return True
    dst_data.save()
    backup(dst_path)
    dst_env.save(pack="none", out_path=str(dst_path.parent))
    return True


def write_shells(mapping: dict[int, int], dry: bool) -> None:
    for path in (SHELLS, PLUGIN_SHELLS):
        data = json.loads(path.read_text(encoding="utf-8"))
        changed = {k: v for k, v in mapping.items() if data.get(str(k)) != v}
        if not changed:
            print(f"  shells {path.name}: 无变化")
            continue
        print(f"  shells {path.parent.name}/{path.name}: + {changed}")
        if dry:
            continue
        data.update({str(k): v for k, v in mapping.items()})
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    dry = args.dry_run
    shells: dict[int, int] = {}

    print("=== 特殊列表：复用试作 192 的女方姿势，只换触手 ===")
    for v in TOKUSHU_VARIANTS:
        src = UnityPy.load(str(ANIM_010))
        head = header(table(src, "tokushu_010_01"))
        female_row = find_row(table(src, "tokushu_010_01"), 1, str(v["female_from"]))
        female_cells = list(female_row.List)
        add_animinfo_row(
            ANIM_010,
            "tokushu_010_01",
            v["female_from"],
            v["id"],
            {
                "特殊": v["label"],
                # 女方资源保持指向 192 的包：同一份动画，不复制
                "assetpath［女］": female_cells[head.index("assetpath［女］")],
                "アニメーション名［女］": female_cells[head.index("アニメーション名［女］")],
            },
            dry,
        )
        add_item_rows(HITEM_010, "tokushu_010_01", v["item_from"], HITEM_010, "tokushu_010_01", v["id"], dry)
        shells[v["id"]] = v["shell"]

    print("\n=== 换绑测试：195 的姿势 + 触手 A，只改挂到哪根骨头 ===")
    for v in REBIND_VARIANTS:
        src = UnityPy.load(str(ANIM_010))
        head = header(table(src, "tokushu_010_01"))
        female_cells = list(find_row(table(src, "tokushu_010_01"), 1, str(v["female_from"])).List)
        add_animinfo_row(
            ANIM_010,
            "tokushu_010_01",
            v["female_from"],
            v["id"],
            {
                "特殊": v["label"],
                "assetpath［女］": female_cells[head.index("assetpath［女］")],
                "アニメーション名［女］": female_cells[head.index("アニメーション名［女］")],
            },
            dry,
        )
        add_item_rows(
            HITEM_010,
            "tokushu_010_01",
            v["item_from"],
            HITEM_010,
            "tokushu_010_01",
            v["id"],
            dry,
            rebind=v["rebind"],
        )
        shells[v["id"]] = v["shell"]

    print("\n=== 奉仕列表：官方口交体位 + 触手 B ===")
    for v in ORAL_VARIANTS:
        edits = {"奉仕": v["label"], "アイテムがいるか": "1"}
        if v["drop_male"]:
            edits.update(
                {
                    "ベースassetpath［男］": "",
                    "ベース[男]": "",
                    "assetpath［男］": "",
                    "アニメーション名［男］": "",
                    "男の男根の表示": "0",
                }
            )
        add_animinfo_row(ANIM_000, "houshi_000_01", v["oral_from"], v["id"], edits, dry)
        add_item_rows(
            HITEM_010,
            "tokushu_010_01",
            TENTACLE_B,
            HITEM_000,
            "houshi_000_01",
            v["id"],
            dry,
            keep=ORAL_BINDING_PRIORITY,
        )
        shells[v["id"]] = v["oral_from"]


    print("\n=== shells.json ===")
    write_shells(shells, dry)
    print("\n" + ("dry-run，什么都没写" if dry else "done"))


if __name__ == "__main__":
    main()
