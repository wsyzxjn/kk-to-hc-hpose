#!/usr/bin/env python3
"""Append a sonyu list row for a KK pose ID. Does not remove existing 90/91 rows."""

from __future__ import annotations

import argparse
import copy
import shutil
from pathlib import Path

import UnityPy

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT.parent / "HoneyCome"
SRC = GAME / "abdata/list/h/animationinfo/000_01.unity3d"
BACKUP = ROOT / "backup" / "animationinfo_000_01.unity3d"


def clone_cells(
    header: list[str],
    src: list[str],
    *,
    numeric: int,
    label: str,
    place: str | None = None,
) -> list[str]:
    row = list(src)
    idx = {name: i for i, name in enumerate(header)}

    def put(key: str, value: str) -> None:
        i = idx.get(key)
        if i is not None and i < len(row):
            row[i] = value

    folder = f"{numeric:03d}_01"
    put("挿入", label)
    put("ID", str(numeric))
    put("assetpath［男］", f"animator/h/male/{folder}/sonyu.unity3d")
    put("アニメーション名［男］", f"sou_m_{numeric}")
    put("assetpath［女］", f"animator/h/female/{folder}/sonyu.unity3d")
    put("アニメーション名［女］", f"sou_f_{numeric}")
    if place is not None:
        put("場所", place)
    # neck / cam / SE stay on the cloned official type
    return row


def inject_row(*, numeric: int, label: str, clone_id: str | int, place: str | None = None) -> None:
    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    if not BACKUP.exists():
        shutil.copy2(SRC, BACKUP)
        print("backup", BACKUP)

    env = UnityPy.load(str(SRC))
    found = False
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        data = obj.read()
        if getattr(data, "m_Name", "") != "sonyu_000_01":
            continue
        header = list(data.list[0].List)
        ids = [list(r.List)[1] for r in data.list[1:]]
        if str(numeric) in ids:
            print(f"ID {numeric} already in table")
            found = True
            break
        src_row = next(r for r in data.list[1:] if list(r.List)[1] == str(clone_id))
        neu = copy.copy(src_row)
        neu.List = clone_cells(
            header, list(src_row.List), numeric=numeric, label=label, place=place
        )
        data.list.append(neu)
        data.save()
        found = True
        place_now = place if place is not None else list(src_row.List)[header.index("場所")] if "場所" in header else ""
        print(f"appended {label} / {numeric} place={place_now}, rows", len(data.list) - 1)
        break
    if not found:
        raise SystemExit("sonyu_000_01 not found")
    env.save(pack="none", out_path=str(SRC.parent))
    print("wrote", SRC, SRC.stat().st_size)


def rename_labels(mapping: dict[int, str]) -> None:
    """Rewrite 挿入 names for existing numeric IDs."""
    env = UnityPy.load(str(SRC))
    found = False
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        data = obj.read()
        if getattr(data, "m_Name", "") != "sonyu_000_01":
            continue
        header = list(data.list[0].List)
        name_i = header.index("挿入")
        id_i = header.index("ID")
        n = 0
        for row in data.list[1:]:
            cells = list(row.List)
            if not cells[id_i].isdigit():
                continue
            nid = int(cells[id_i])
            if nid not in mapping:
                continue
            neu = mapping[nid]
            if cells[name_i] == neu:
                continue
            print(f"  {nid} {cells[name_i]} -> {neu}")
            cells[name_i] = neu
            row.List = cells
            n += 1
        data.save()
        found = True
        print("renamed", n, "rows")
        break
    if not found:
        raise SystemExit("sonyu_000_01 not found")
    env.save(pack="none", out_path=str(SRC.parent))
    print("wrote", SRC, SRC.stat().st_size)


def patch_places(mapping: dict[int, str]) -> None:
    """Rewrite 場所 on existing rows."""
    env = UnityPy.load(str(SRC))
    found = False
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        data = obj.read()
        if getattr(data, "m_Name", "") != "sonyu_000_01":
            continue
        header = list(data.list[0].List)
        id_i = header.index("ID")
        loc_i = header.index("場所")
        n = 0
        for row in data.list[1:]:
            cells = list(row.List)
            if not str(cells[id_i]).isdigit():
                continue
            nid = int(cells[id_i])
            if nid not in mapping:
                continue
            neu = mapping[nid]
            if cells[loc_i] == neu:
                continue
            print(f"  {nid} {cells[0]} 場所 {cells[loc_i]} -> {neu}")
            cells[loc_i] = neu
            row.List = cells
            n += 1
        data.save()
        found = True
        print("patched place on", n, "rows")
        break
    if not found:
        raise SystemExit("sonyu_000_01 not found")
    env.save(pack="none", out_path=str(SRC.parent))
    print("wrote", SRC, SRC.stat().st_size)


def next_free_id(start: int = 90) -> int:
    from unity_io import excel_tables

    tables = excel_tables(SRC)
    used = {int(r[1]) for r in tables["sonyu_000_01"][1:] if str(r[1]).isdigit()}
    n = start
    while n in used:
        n += 1
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", type=int)
    ap.add_argument("--label")
    ap.add_argument("--clone-id", default="0", help="official row ID to copy flags from")
    ap.add_argument("--place", help="override 場所 (e.g. 4 for desk)")
    ap.add_argument("--zh", action="store_true", help="rewrite IDs 90+ to Chinese labels")
    ap.add_argument("--install", action="store_true")
    args = ap.parse_args()

    if args.zh:
        from kk_labels import ID_TO_KK, default_label

        rename_labels({i: default_label(n) for i, n in ID_TO_KK.items()})
        return
    if args.id is None or not args.label:
        raise SystemExit("need --id and --label, or --zh")

    inject_row(numeric=args.id, label=args.label, clone_id=args.clone_id, place=args.place)


if __name__ == "__main__":
    main()
