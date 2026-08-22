#!/usr/bin/env python3
"""Patch existing pose / item rows in place.

Adding rows is `add_tentacle_variants.py`; this is for fixing ones already there —
clearing the male out of a pose, or dropping one of an item's bone bindings — without
rebuilding anything.

  python3 tools/patch_pose_rows.py --dry-run
  python3 tools/patch_pose_rows.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import UnityPy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from add_tentacle_samples import backup  # noqa: E402

GAME = ROOT.parent / "HoneyCome"
ANIM_000 = GAME / "abdata/list/h/animationinfo/000_01.unity3d"
HITEM_000 = GAME / "abdata/list/h/hitemobj/000_01.unity3d"
HITEM_010 = GAME / "abdata/list/h/hitemobj/010_01.unity3d"

MALE_OFF = {
    "ベースassetpath［男］": "",
    "ベース[男]": "",
    "assetpath［男］": "",
    "アニメーション名［男］": "",
    "男の男根の表示": "0",
}

# 实机反馈：204 里男角色还在（当时故意保留作基准），205 清空后没问题，所以 204 也清掉。
CELL_EDITS = (
    {"path": ANIM_000, "table": "houshi_000_01", "id": 204, "set": MALE_OFF},
)

# 实机反馈：D/E 的口部触手接到她头上，但这条体位没有口部适配，位置和口型都对不上 → 去掉口股。
# 挂点被去掉后那股触手留在她根骨处（脚边），比错位地咬着嘴要好。
BINDING_DROPS = (
    {"path": HITEM_010, "table": "tokushu_010_01", "motion": 202, "joint": "n_joint_mouth"},
    {"path": HITEM_010, "table": "tokushu_010_01", "motion": 203, "joint": "n_joint_mouth"},
    # 206/207 是 202/203 的站姿对照。207 曾保留口股试站姿下口部是否对得上，
    # 实机结果是仍然对不上（她的口型没有适配），所以也去掉。
    {"path": HITEM_010, "table": "tokushu_010_01", "motion": 206, "joint": "n_joint_mouth"},
    {"path": HITEM_010, "table": "tokushu_010_01", "motion": 207, "joint": "n_joint_mouth"},
    # D（27）的腿股离大腿骨 0.37m。0.5.6 试过运行时吸附，实机仍然对不上，所以回到不绑：
    # 插件会把没绑定的股隐藏。四肢股必须贴身，参考 item_fk.py --gaps。
    {"path": HITEM_010, "table": "tokushu_010_01", "motion": 202, "joint": "n_joint_legL"},
    {"path": HITEM_010, "table": "tokushu_010_01", "motion": 202, "joint": "n_joint_legR"},
    {"path": HITEM_010, "table": "tokushu_010_01", "motion": 206, "joint": "n_joint_legL"},
    {"path": HITEM_010, "table": "tokushu_010_01", "motion": 206, "joint": "n_joint_legR"},
)

# 重新加回绑定：一组 5 列，(直接親子付け, 誰に親子付, 親子付先, くっつけるもの, 親スケール)
RESTORES = ()


# 实机反馈：侍奉里有"不参与也没缠上却还在"的模型 —— 是触手 B 的第二件道具「肉柱」。
# 它只有整体绑定（官方就这样），所以不算未绑定、插件不会隐藏；而它那两根柱子按 B 原本的
# 跪姿摆在她左右各 0.3m、地面高度，借到别的口交体位上就是两根立在旁边的多余物。
ROW_DELETES = (
    {"path": HITEM_000, "table": "houshi_000_01", "motion": 204, "object": "p_item_nikuhashira"},
    {"path": HITEM_000, "table": "houshi_000_01", "motion": 205, "object": "p_item_nikuhashira"},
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


def apply_cell_edits(dry: bool) -> set[Path]:
    touched: set[Path] = set()
    for job in CELL_EDITS:
        env = UnityPy.load(str(job["path"]))
        data = table(env, job["table"])
        head = list(rows_of(data)[0].List)
        row = next((r for r in rows_of(data)[1:] if list(r.List)[1] == str(job["id"])), None)
        if row is None:
            raise SystemExit(f"{job['table']}: 没有 ID {job['id']}")
        cells = list(row.List)
        changes = []
        for key, value in job["set"].items():
            i = head.index(key)
            if cells[i] != value:
                changes.append(f"{key}: {cells[i]!r} -> {value!r}")
                cells[i] = value
        print(f"  {job['table']} ID {job['id']} ({cells[0]}): {len(changes)} 处改动")
        for c in changes:
            print(f"     {c}")
        if changes and not dry:
            row.List = cells
            data.save()
            backup(job["path"])
            env.save(pack="none", out_path=str(job["path"].parent))
            touched.add(job["path"])
    return touched


def apply_binding_drops(dry: bool) -> None:
    for job in BINDING_DROPS:
        env = UnityPy.load(str(job["path"]))
        data = table(env, job["table"])
        head = list(rows_of(data)[0].List)
        mi = head.index("モーションリストid")
        groups = (len(head) - 10) // 5
        hit = False
        for row in rows_of(data)[1:]:
            cells = list(row.List)
            if cells[mi] != str(job["motion"]):
                continue
            kept = []
            for g in range(groups):
                block = cells[10 + g * 5 : 15 + g * 5]
                if block[3].strip() == job["joint"]:
                    print(f"  {job['table']} motion {job['motion']}: 去掉 {block[3]} -> {block[2]}")
                    hit = True
                    continue
                if any(x.strip() for x in block):
                    kept.append(block)
            for g in range(groups):
                cells[10 + g * 5 : 15 + g * 5] = kept[g] if g < len(kept) else ["", "", "", "", ""]
            if hit and not dry:
                row.List = cells
        if not hit:
            print(f"  {job['table']} motion {job['motion']}: 没有 {job['joint']} 绑定，跳过")
            continue
        if dry:
            continue
        data.save()
        backup(job["path"])
        env.save(pack="none", out_path=str(job["path"].parent))


def apply_row_deletes(dry: bool) -> None:
    for job in ROW_DELETES:
        env = UnityPy.load(str(job["path"]))
        data = table(env, job["table"])
        head = list(rows_of(data)[0].List)
        mi = head.index("モーションリストid")
        victims = [
            r
            for r in rows_of(data)[1:]
            if list(r.List)[mi] == str(job["motion"]) and list(r.List)[5] == job["object"]
        ]
        if not victims:
            print(f"  {job['table']} motion {job['motion']}: 没有 {job['object']} 行，跳过")
            continue
        print(f"  {job['table']} motion {job['motion']}: 删掉 {len(victims)} 行 {job['object']}")
        if dry:
            continue
        for row in victims:
            data.list.remove(row)
        data.save()
        backup(job["path"])
        env.save(pack="none", out_path=str(job["path"].parent))


def apply_restores(dry: bool) -> None:
    for job in RESTORES:
        env = UnityPy.load(str(job["path"]))
        data = table(env, job["table"])
        head = list(rows_of(data)[0].List)
        mi = head.index("モーションリストid")
        slots = (len(head) - 10) // 5
        changed = False
        for row in rows_of(data)[1:]:
            cells = list(row.List)
            if cells[mi] != str(job["motion"]):
                continue
            have = {cells[13 + g * 5] for g in range(slots) if cells[13 + g * 5].strip()}
            free = [g for g in range(slots) if not any(x.strip() for x in cells[10 + g * 5 : 15 + g * 5])]
            for group in job["groups"]:
                if group[3] in have:
                    print(f"  {job['table']} motion {job['motion']}: {group[3]} 已绑，跳过")
                    continue
                if not free:
                    print(f"  {job['table']} motion {job['motion']}: 没有空绑定槽，{group[3]} 放不下")
                    continue
                g = free.pop(0)
                cells[10 + g * 5 : 15 + g * 5] = list(group)
                print(f"  {job['table']} motion {job['motion']}: 加回 {group[3]} -> {group[2]}（槽 {g}）")
                changed = True
            if changed and not dry:
                row.List = cells
        if changed and not dry:
            data.save()
            backup(job["path"])
            env.save(pack="none", out_path=str(job["path"].parent))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    print("=== 清空男方字段 ===")
    apply_cell_edits(args.dry_run)
    print("\n=== 去掉道具绑定 ===")
    apply_binding_drops(args.dry_run)
    print("\n=== 删掉整行道具 ===")
    apply_row_deletes(args.dry_run)
    print("\n=== 加回绑定 ===")
    apply_restores(args.dry_run)
    print("\n" + ("dry-run，什么都没写" if args.dry_run else "done"))


if __name__ == "__main__":
    main()
