#!/usr/bin/env python3
"""Dump HoneyCome list/h ExcelData tables, focusing on the template pose ID."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from unity_io import excel_tables  # noqa: E402


def find_rows(table: list[list[str]], needles: list[str]) -> list[list[str]]:
    """Match whole cells only. Avoid sou_00 also hitting sou_000 / sou_01."""
    want = set(needles)
    hits = []
    for i, row in enumerate(table):
        if i == 0:
            continue
        if any(cell in want for cell in row):
            hits.append(row)
    return hits


def main() -> None:
    paths = json.loads((ROOT / "notes" / "paths.json").read_text(encoding="utf-8"))
    pose = json.loads((ROOT / "notes" / "first_pose.json").read_text(encoding="utf-8"))
    cell_needles = list(pose["template_needles"])
    name_needles = set(pose.get("table_name_needles") or [])
    excel_dir = Path(paths["hc_list_h"])
    out_dir = ROOT / "excel"
    out_dir.mkdir(parents=True, exist_ok=True)

    report: dict = {}
    for unity3d in sorted(excel_dir.rglob("*.unity3d")):
        rel = unity3d.relative_to(excel_dir).as_posix()
        try:
            tables = excel_tables(unity3d)
        except Exception as e:
            report[rel] = {"error": str(e)}
            continue
        for tname, rows in tables.items():
            hits = find_rows(rows, cell_needles)
            if tname in name_needles:
                hits = rows[1:] if len(rows) > 1 else rows
            key = f"{rel}::{tname}"
            report[key] = {
                "rows": max(0, len(rows) - 1),
                "hits": len(hits),
                "header": rows[0] if rows else [],
                "matched": hits,
            }
            if hits:
                print(f"{key}: rows={len(rows)-1} hits={len(hits)}")

    (out_dir / "template_scan.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # readable markdown for the main table
    main = report.get("animationinfo/000_01.unity3d::sonyu_000_01")
    if main and main["matched"]:
        header = main["header"]
        md = ["# template sou_00 (正常位)", "", "| field | value |", "|---|---|"]
        for k, v in zip(header, main["matched"][0]):
            md.append(f"| {k.replace(chr(10), ' ')} | `{v}` |")
        (out_dir / "template_sou_00.md").write_text("\n".join(md) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
