#!/usr/bin/env python3
"""Draft cloned ExcelData rows: template ID → new ID. Does not write game files."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


REPLACEMENTS = [
    ("sou_m_00", "sou_m_90"),
    ("sou_f_00", "sou_f_90"),
    ("neck_sou_m_00", "neck_sou_m_90"),
    ("neck_sou_f_00", "neck_sou_f_90"),
    ("cam_sou_00", "cam_sou_90"),
    ("sou_00", "sou_90"),
]


def rewrite_cell(cell: str) -> str:
    out = cell
    for a, b in REPLACEMENTS:
        out = out.replace(a, b)
    # bare template pose id in the ID column only handled by caller
    return out


def main() -> None:
    pose = json.loads((ROOT / "notes" / "first_pose.json").read_text(encoding="utf-8"))
    scan = json.loads((ROOT / "excel" / "template_scan.json").read_text(encoding="utf-8"))
    drafts = {}
    must = []
    skip = []
    for key, info in scan.items():
        if "error" in info:
            continue
        if not info.get("hits"):
            skip.append(key)
            continue
        rows = []
        for row in info["matched"]:
            new_row = [rewrite_cell(c) for c in row]
            header = info.get("header") or []
            if header and "ID" in header:
                idx = header.index("ID")
                if idx < len(new_row) and new_row[idx] in {"0", "00"}:
                    new_row[idx] = str(pose["new_numeric_id"])
            rows.append(new_row)
        drafts[key] = {"header": info.get("header"), "rows": rows}
        must.append(key)

    out = {
        "new_id": pose["hc_new_id"],
        "numeric": pose["new_numeric_id"],
        "cloned_tables": must,
        "no_template_row": skip,
        "drafts": drafts,
    }
    dest = ROOT / "excel" / "draft_sou_90.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    md = [
        "# draft sou_90",
        "",
        f"- new id: `{pose['hc_new_id']}` / numeric `{pose['new_numeric_id']}`",
        f"- cloned tables: {len(must)}",
        f"- tables without template row: {len(skip)}",
        "",
        "## cloned",
        "",
    ]
    for key in must:
        md.append(f"- `{key}` ×{len(drafts[key]['rows'])}")
    md += ["", "## not present on template (first pose can skip)", ""]
    for key in skip:
        md.append(f"- `{key}`")
    (ROOT / "excel" / "draft_sou_90.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("cloned", len(must), "skipped", len(skip))


if __name__ == "__main__":
    main()
