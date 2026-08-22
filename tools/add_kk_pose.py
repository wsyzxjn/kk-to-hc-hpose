#!/usr/bin/env python3
"""Add a KK insert pose with auto shell / pair / spacing.

場所 is decided by pose family (see place_policy.py), never copied from the
cloned official shell. Floor/stand poses cannot warp to a wall H-point.

Usage:
  python3 tools/add_kk_pose.py --list
  python3 tools/add_kk_pose.py --plan
  python3 tools/add_kk_pose.py --check-place
  python3 tools/add_kk_pose.py --name 騎乗位
  python3 tools/add_kk_pose.py --name 開脚正常位 --dry-run
  python3 tools/add_kk_pose.py --kk-f khs_f_n04 --kk-m khs_m_n04
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from functools import lru_cache
from pathlib import Path

import UnityPy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_sou90_bundle import KK, KK_PACK, OFFICIAL  # noqa: E402
from clip_codec import decompress_clip  # noqa: E402
from inject_pose_excel import inject_row, next_free_id  # noqa: E402
from patch_sou90_from_kk import build_side, first_vec, union_tos  # noqa: E402
from place_policy import FAMILY_PLACE, resolve_place, warps  # noqa: E402
from unity_io import controller_clips, find_controller, load  # noqa: E402

PATHS = json.loads((ROOT / "notes/paths.json").read_text())
KK_LIST = Path(PATHS["kk_root"]) / "abdata/h/list"
HIPS = "cf_j_hips"

# HC_KKHPose reads this to redirect voice / breath / face / collision tables of a
# custom pose to the official shell it was cloned from. A pose missing here is
# silent and expressionless in game.
SHELL_JSON = (
    ROOT.parent / "hc-plugins/HC_KKHPose/shells.json",
    ROOT.parent / "HoneyCome/BepInEx/plugins/HC_KKHPose/shells.json",
)

# official sonyu shells we clone (id, jp name, family)
SHELLS = (
    (0, "正常位", "lie"),
    (2, "後背位", "doggy"),
    (4, "側位", "side"),
    (5, "騎乗位", "sit"),
    (8, "マングリ正常位", "lie"),
    (20, "立位", "stand"),
    (21, "立ちバック", "stand_back"),
    (23, "駅弁", "carry"),
    (27, "壁立ちバック", "wall"),
    (29, "椅子背面座位", "chair_back"),
    (32, "卓上正常位", "desk_lie"),
    (33, "机側位", "desk_side"),
    (34, "机後背位", "desk_doggy"),
    (38, "ソファー側位", "sofa_side"),
    (39, "ソファー騎乗位", "sofa_sit"),
    (43, "背面座位", "sit_back"),
    (44, "椅子対面座位", "chair_face"),
    (46, "寝バック", "doggy"),
    (49, "対面座位", "sit_face"),
    (56, "壁押し付けバック", "wall_push"),
    (57, "椅子側位", "chair_side"),
    (58, "種付けプレス", "lie"),
)

# first matching substring wins.
# place column is unused; 場所 comes from family via place_policy.
NAME_HINTS = (
    ("駅弁", 23, "駅弁", "carry", None),
    ("机寝", 32, "卓上正常位", "desk_lie", None),
    ("机側", 33, "机側位", "desk_side", None),
    ("机バック", 34, "机後背位", "desk_doggy", None),
    ("ソファ騎乗", 39, "ソファー騎乗位", "sofa_sit", None),
    ("ソファー騎乗", 39, "ソファー騎乗位", "sofa_sit", None),
    ("ソファ側", 38, "ソファー側位", "sofa_side", None),
    ("ソファー側", 38, "ソファー側位", "sofa_side", None),
    ("椅子対面", 44, "椅子対面座位", "chair_face", None),
    ("椅子背面", 29, "椅子背面座位", "chair_back", None),
    ("椅子側", 57, "椅子側位", "chair_side", None),
    ("椅子バック", 29, "椅子背面座位", "chair_doggy", None),
    ("壁対面", 20, "立位", "wall", None),
    ("押し付けバック", 56, "壁押し付けバック", "wall_push", None),
    ("フェンス後背", 27, "壁立ちバック", "wall", None),
    ("プールバック", 27, "壁立ちバック", "wall", None),
    ("壁バック", 27, "壁立ちバック", "wall", None),
    ("寝バック", 46, "寝バック", "doggy", None),
    ("背面座位", 43, "背面座位", "sit_back", None),
    ("対面座位", 49, "対面座位", "sit_face", None),
    ("バック", 2, "後背位", "doggy", None),
    ("後背", 2, "後背位", "doggy", None),
    ("側位", 4, "側位", "side", None),
    ("騎乗", 5, "騎乗位", "sit", None),
    ("立位", 20, "立位", "stand", None),
    ("対面", 20, "立位", "stand", None),
    ("座位", 49, "対面座位", "sit_face", None),
    ("マングリ", 8, "マングリ正常位", "lie", None),
    ("種付け", 58, "種付けプレス", "lie", None),
    ("正常位", 0, "正常位", "lie", None),
    ("寝位", 0, "正常位", "lie", None),
)


def _script(asset) -> str:
    raw = asset.m_Script if hasattr(asset, "m_Script") else asset.text
    if isinstance(raw, bytes):
        for enc in ("utf-8", "cp932", "utf-16"):
            try:
                return raw.decode(enc)
            except Exception:
                continue
        return raw.decode("utf-8", errors="replace")
    return raw or ""


def parse_kk_sonyu() -> list[dict]:
    """Parse tab-separated AnimationInfo rows that mention khs_f_ / khs_m_."""
    out = []
    for pack in sorted(KK_LIST.glob("*.unity3d")):
        env = UnityPy.load(str(pack))
        for obj in env.objects:
            if obj.type.name != "TextAsset":
                continue
            data = obj.read()
            if not str(data.m_Name).startswith("AnimationInfo"):
                continue
            text = _script(data)
            if "khs_f_" not in text:
                continue
            for line in text.splitlines():
                cols = line.split("\t")
                if not cols or not cols[0]:
                    continue
                fs = [c for c in cols if c.startswith("khs_f_") and c != "khs_f_base"]
                ms = [c for c in cols if c.startswith("khs_m_") and c != "khs_m_base"]
                if not fs or not ms:
                    continue
                out.append(
                    {
                        "name": cols[0],
                        "kk_id": cols[1] if len(cols) > 1 else "?",
                        "kk_f": fs[0],
                        "kk_m": ms[0],
                        "pack": pack.name,
                    }
                )
    seen = set()
    uniq = []
    for row in out:
        key = (row["kk_f"], row["kk_m"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(row)
    return uniq


def find_kk_pose(name: str | None, kk_f: str | None, kk_m: str | None) -> dict:
    catalog = parse_kk_sonyu()
    if name:
        hits = [r for r in catalog if r["name"] == name or name in r["name"]]
        if not hits:
            names = "、".join(r["name"] for r in catalog[:20])
            raise SystemExit(f"KK pose not found: {name}\nknown: {names}…")
        row = hits[0]
        if kk_f:
            row["kk_f"] = kk_f
        if kk_m:
            row["kk_m"] = kk_m
        return row
    if kk_f and kk_m:
        for r in catalog:
            if r["kk_f"] == kk_f and r["kk_m"] == kk_m:
                return r
        return {"name": kk_f, "kk_f": kk_f, "kk_m": kk_m, "kk_id": "?", "pack": "02_00_00.unity3d"}
    raise SystemExit("need --name or both --kk-f and --kk-m")


def kk_anim_pack(side: str, list_pack: str) -> Path:
    """Map AnimationInfo pack 00_00.unity3d → anim/02_00_00.unity3d."""
    stem = Path(list_pack).stem  # 00_00 / 06_00 / 12_00
    prefix = stem.split("_")[0]
    name = "02_00_00.unity3d" if prefix == "00" else f"02_{prefix}_00.unity3d"
    path = KK / side / name
    if not path.exists():
        path = KK_PACK[side]
    return path


@lru_cache(None)
def _tos(kind: str) -> dict:
    return union_tos(PATHS["kk_oo_base" if kind == "kk" else "hc_oo_base"])


@lru_cache(None)
def _env(path: str):
    return load(path)


def hips_of(bundle: Path, ctrl: str, tos: dict) -> tuple[tuple[float, float, float], tuple[float, float, float, float]]:
    clips = controller_clips(find_controller(_env(str(bundle)), ctrl))
    idle = clips.get("M_Idle") or next(iter(clips.values()))
    data = decompress_clip(idle, tos)
    pos = first_vec(data, HIPS, 1)
    rot = first_vec(data, HIPS, 2, 4)
    if pos is None:
        pos = (0.0, 0.0, 0.0)
    if rot is None:
        rot = (0.0, 0.0, 0.0, 1.0)
    return pos, rot


@lru_cache(None)
def official_place(shell: int) -> str:
    from unity_io import excel_tables

    tables = excel_tables(ROOT.parent / "HoneyCome/abdata/list/h/animationinfo/000_01.unity3d")
    rows = tables["sonyu_000_01"]
    header = rows[0]
    loc = header.index("場所")
    for r in rows[1:]:
        if r[1] == str(shell):
            return r[loc]
    return "0"


def classify_from_name(name: str) -> tuple[int, str, str, str | None] | None:
    for key, shell, shell_name, family, place in NAME_HINTS:
        if key in name:
            return shell, shell_name, family, place
    return None


def classify_from_hips(f_pos, f_rot, m_pos) -> tuple[int, str, str]:
    fy = f_pos[1]
    rot_y = abs(f_rot[1])
    rot_z = abs(f_rot[2])
    if fy < 0.22 and rot_z > 0.35 and rot_y > 0.30:
        return 4, "側位", "side"
    if fy < 0.18:
        return 0, "正常位", "lie"
    if fy < 0.58 and rot_y > 0.45:
        return 2, "後背位", "doggy"
    if fy < 0.55:
        return 5, "騎乗位", "sit"
    if 0.70 <= fy <= 0.90 and rot_y < 0.25:
        return 43, "背面座位", "sit_back"
    if 0.70 <= fy <= 0.90:
        return 49, "対面座位", "sit_face"
    if fy < 0.80:
        return 23, "駅弁", "carry"
    return 20, "立位", "stand"


def classify_shell(
    name: str, f_pos, f_rot, m_pos, key: str | None = None
) -> tuple[int, str, str, str, str]:
    if key:
        keyed = classify_from_key(key)
        if keyed:
            shell, shell_name, family, place = keyed
            return shell, shell_name, family, place, "key"
    hinted = classify_from_name(name)
    if hinted:
        shell, shell_name, family, place = hinted
        return shell, shell_name, family, place, "name"
    shell, shell_name, family = classify_from_hips(f_pos, f_rot, m_pos)
    return shell, shell_name, family, None, "hips"


def pick_pair(kk_f, kk_m, off_f, off_m) -> tuple[str, float]:
    kk_d = (kk_m[0] - kk_f[0], kk_m[1] - kk_f[1], kk_m[2] - kk_f[2])
    off_d = (off_m[0] - off_f[0], off_m[1] - off_f[1], off_m[2] - off_f[2])
    dz = abs(kk_d[2] - off_d[2])
    dy = abs(kk_d[1] - off_d[1])
    pair = "kk" if (dz > 0.12 or dy > 0.12) else "official"
    kk_span = math.hypot(kk_d[1], kk_d[2])
    scale = 1.0
    if pair == "kk" and kk_span > 0.42:
        scale = round(0.42 / kk_span, 3)
        scale = max(0.75, min(1.0, scale))
    return pair, scale


def decide(pose: dict) -> dict:
    kk_tos = _tos("kk")
    hc_tos = _tos("hc")
    if pose.get("kk_f_pack"):
        f_pack = Path(pose["kk_f_pack"])
        m_pack = Path(pose["kk_m_pack"])
    else:
        f_pack = kk_anim_pack("female", pose.get("pack", "00_00.unity3d"))
        m_pack = kk_anim_pack("male", pose.get("pack", "00_00.unity3d"))
    f_pos, f_rot = hips_of(f_pack, pose["kk_f"], kk_tos)
    m_pos, _ = hips_of(m_pack, pose["kk_m"], kk_tos)
    shell, shell_name, family, place, how = classify_shell(
        pose.get("name", ""), f_pos, f_rot, m_pos, pose.get("key")
    )
    off_f, _ = hips_of(OFFICIAL["female"], f"sou_f_{shell:02d}", hc_tos)
    off_m, _ = hips_of(OFFICIAL["male"], f"sou_m_{shell:02d}", hc_tos)
    pair, scale = pick_pair(f_pos, m_pos, off_f, off_m)
    family, place = resolve_place(
        family, place, key=pose.get("key") or "", name=pose.get("name") or ""
    )
    return {
        "shell": shell,
        "shell_name": shell_name,
        "family": family,
        "how": how,
        "place": place,
        "pair": pair,
        "pair_scale": scale,
        "kk_f_hips": f_pos,
        "kk_m_hips": m_pos,
        "off_f_hips": off_f,
        "off_m_hips": off_m,
        "kk_f_pack": f_pack,
        "kk_m_pack": m_pack,
    }


from kk_labels import all_known_labels, default_label  # noqa: E402
from kplug_extras import classify_from_key, extra_catalog  # noqa: E402


def live_labels() -> set[str]:
    from unity_io import excel_tables

    src = ROOT.parent / "HoneyCome/abdata/list/h/animationinfo/000_01.unity3d"
    rows = excel_tables(src)["sonyu_000_01"]
    return {r[0] for r in rows[1:]}


def write_shell(numeric: int, shell: int) -> None:
    for path in SHELL_JSON:
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            if data.get(str(numeric)) == shell:
                continue
            data[str(numeric)] = shell
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print("shells", numeric, "->", shell, path.name)
        except Exception as ex:
            print("shells skip", path, ex)


def add_one(
    pose: dict,
    *,
    numeric: int | None = None,
    label: str | None = None,
    template: int | None = None,
    pair: str | None = None,
    pair_scale: float | None = None,
    place: str | None = None,
    hand_pos: bool = False,
    dry_run: bool = False,
) -> dict:
    choice = decide(pose)
    if template is not None:
        shell = next((s for s in SHELLS if s[0] == template), None)
        if not shell:
            raise SystemExit(f"unknown --template {template}")
        choice["shell"], choice["shell_name"], choice["family"] = shell
        choice["how"] = "override"
        if place is None:
            choice["family"], choice["place"] = resolve_place(
                choice["family"],
                key=pose.get("key") or "",
                name=pose.get("name") or "",
            )
        off_f, _ = hips_of(OFFICIAL["female"], f"sou_f_{shell[0]:02d}", _tos("hc"))
        off_m, _ = hips_of(OFFICIAL["male"], f"sou_m_{shell[0]:02d}", _tos("hc"))
        choice["off_f_hips"] = off_f
        choice["off_m_hips"] = off_m
        if pair is None and pair_scale is None:
            p, s = pick_pair(choice["kk_f_hips"], choice["kk_m_hips"], off_f, off_m)
            choice["pair"], choice["pair_scale"] = p, s
    if pair:
        choice["pair"] = pair
    if pair_scale is not None:
        choice["pair_scale"] = pair_scale
    if place is not None:
        choice["family"], choice["place"] = resolve_place(
            choice["family"],
            place,
            key=pose.get("key") or "",
            name=pose.get("name") or "",
        )
    nid = numeric or next_free_id(90)
    lab = label or pose.get("label") or default_label(pose["name"], pose.get("key"))
    _print_choice(pose, choice, nid, lab)
    if dry_run:
        return choice
    for side, ctrl, pack in (
        ("female", pose["kk_f"], choice["kk_f_pack"]),
        ("male", pose["kk_m"], choice["kk_m_pack"]),
    ):
        build_side(
            side,
            numeric=nid,
            kk_ctrl=ctrl,
            template=choice["shell"],
            pair=choice["pair"],
            apply_hand_pos=hand_pos,
            kk_f_ctrl=pose["kk_f"],
            pair_scale=choice["pair_scale"],
            kk_pack=pack,
            kk_f_pack=choice["kk_f_pack"],
        )
    inject_row(numeric=nid, label=lab, clone_id=choice["shell"], place=choice["place"])
    write_shell(nid, choice["shell"])
    try:
        from clone_neck_for_kk import clone_table as _clone_neck
        import UnityPy as _U

        neck_src = ROOT.parent / "HoneyCome/abdata/list/h/neckcontrol/000_01.unity3d"
        env = _U.load(str(neck_src))
        letter = "f"
        src_n = f"neck_sou_{letter}_{choice['shell']:02d}"
        dst_n = f"neck_sou_{letter}_{nid}"
        # both sides
        for letter in "fm":
            _clone_neck(env, f"neck_sou_{letter}_{choice['shell']:02d}", f"neck_sou_{letter}_{nid}")
        from clone_neck_for_kk import sync_container as _sync_neck

        _sync_neck(env)
        env.save(pack="none", out_path=str(neck_src.parent))
        from clone_neck_for_kk import _point_excel_at_cloned as _point_neck

        _point_neck()
    except Exception as ex:
        print("neck clone skip", ex)
    print("done", lab, nid, "place", choice["place"])
    return choice


def kplug_ctrl_to_hc(ctrl: int) -> int:
    skipped = 1 if ctrl >= 74 else 0
    return 118 + (ctrl - 59) - skipped


def check_place() -> int:
    """Fail if a floor pose would (or does) warp to furniture."""
    from kplug_extras import CTRL_TO_KEY
    from kk_labels import ID_TO_KK

    bad: list[str] = []

    def consider(tag: str, family: str, explicit, key: str, name: str, live: str | None = None):
        fam, place = resolve_place(family, explicit, key=key, name=name)
        if warps(place) and not (
            key.startswith(("P_Wall_", "P_Desk_", "P_Sit_"))
            or any(m in f"{key} {name}" for m in ("壁", "墙", "机", "桌", "椅子", "椅", "ソファ", "沙发", "フェンス", "围栏", "プール", "泳池", "押し付け"))
        ):
            bad.append(f"{tag} family={fam} would warp to {place}")
        if live is not None and live != place:
            bad.append(f"{tag} live 場所={live} policy={place} ({fam})")

    for ctrl, key in CTRL_TO_KEY.items():
        hit = classify_from_key(key)
        if not hit:
            bad.append(f"{key} unclassified")
            continue
        consider(f"kplug {ctrl} {key}", hit[2], hit[3], key, key)

    for jp, shell, sname, family, explicit in NAME_HINTS:
        consider(f"name {jp}", family, explicit, "", jp)

    from unity_io import excel_tables

    rows = excel_tables(ROOT.parent / "HoneyCome/abdata/list/h/animationinfo/000_01.unity3d")["sonyu_000_01"]
    header = rows[0]
    id_i, loc_i, name_i = header.index("ID"), header.index("場所"), header.index("挿入")
    hc_from_ctrl = {kplug_ctrl_to_hc(c): (c, k) for c, k in CTRL_TO_KEY.items()}
    for r in rows[1:]:
        if not str(r[id_i]).isdigit():
            continue
        pid = int(r[id_i])
        if pid < 90:
            continue
        live = r[loc_i]
        if pid in ID_TO_KK:
            jp = ID_TO_KK[pid]
            hit = classify_from_name(jp)
            if not hit:
                bad.append(f"live {pid} {r[name_i]} no name class")
                continue
            consider(f"live {pid} {r[name_i]}", hit[2], hit[3], "", jp, live)
            continue
        if pid not in hc_from_ctrl:
            bad.append(f"live {pid} {r[name_i]} no catalog")
            continue
        ctrl, key = hc_from_ctrl[pid]
        hit = classify_from_key(key)
        consider(f"live {pid} {r[name_i]}", hit[2], hit[3], key, key, live)

    if bad:
        print("PLACE_FAIL", len(bad))
        for line in bad:
            print(" ", line)
        return 1
    print("PLACE_OK")
    return 0


def _print_choice(pose: dict, choice: dict, numeric: int, label: str) -> None:
    print("KK", pose["name"], pose["kk_f"], pose["kk_m"])
    print(
        "auto",
        f"shell=sou_{choice['shell']:02d}/{choice['shell_name']} ({choice['family']}/{choice['how']})",
        f"place={choice['place']}",
        f"pair={choice['pair']}",
        f"scale={choice['pair_scale']}",
        f"id={numeric}",
        f"label={label}",
    )
    print("  kk hips f", [round(x, 3) for x in choice["kk_f_hips"]], "m", [round(x, 3) for x in choice["kk_m_hips"]])
    print("  hc hips f", [round(x, 3) for x in choice["off_f_hips"]], "m", [round(x, 3) for x in choice["off_m_hips"]])


def main() -> None:
    ap = argparse.ArgumentParser(description="Add a KK sonyu pose with auto shell/pair/scale")
    ap.add_argument("--name", help="KK pose name from AnimationInfo (e.g. 騎乗位)")
    ap.add_argument("--kk-f")
    ap.add_argument("--kk-m")
    ap.add_argument("--id", type=int, help="HC numeric id, default next free >= 90")
    ap.add_argument("--label", help="list name; default 恋活+KK Japanese name")
    ap.add_argument("--template", type=int, help="override official shell id")
    ap.add_argument("--pair", choices=("official", "kk"), help="override pair mode")
    ap.add_argument("--pair-scale", type=float, help="override pair scale")
    ap.add_argument("--place", help="override 場所 (e.g. 4 / 3,10,16,19)")
    ap.add_argument("--hand-pos", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--list", action="store_true", help="print KK insert catalog and exit")
    ap.add_argument("--plan", action="store_true", help="classify every catalog pose and exit")
    ap.add_argument("--check-place", action="store_true", help="assert 場所 policy on catalog + live excel")
    ap.add_argument("--all", action="store_true", help="import every KK insert not already in the HC list")
    ap.add_argument("--kplug", action="store_true", help="use kPlug extra 1v1 piston catalog instead of official KK")
    args = ap.parse_args()

    if args.check_place:
        raise SystemExit(check_place())

    catalog = extra_catalog() if args.kplug else parse_kk_sonyu()

    if args.list:
        for row in catalog:
            extra = f" {row.get('key','')}" if row.get("key") else ""
            print(f"{row['name']:24} {row['kk_f']:12} {row['kk_m']:12} {row['pack']}{extra}")
        print("count", len(catalog))
        return

    if args.plan:
        nxt = next_free_id(90)
        for row in catalog:
            choice = decide(row)
            lab = row.get("label") or default_label(row["name"], row.get("key"))
            print(
                f"{row.get('key', row['name']):28} {row['kk_f']:12} "
                f"sou_{choice['shell']:02d}/{choice['shell_name']:8} "
                f"場所={choice['place']:12} {choice['how']:4} "
                f"pair={choice['pair']:8} scale={choice['pair_scale']:.2f} "
                f"{lab}"
            )
            nxt += 1
        print("count", len(catalog), "next_id", next_free_id(90))
        return

    if args.all or args.kplug and not (args.name or args.kk_f):
        existing = live_labels()
        todo = [
            r
            for r in catalog
            if all_known_labels(r["name"], r.get("key")).isdisjoint(existing)
        ]
        print(f"catalog {len(catalog)} already {len(catalog) - len(todo)} todo {len(todo)}")
        failed = []
        for row in todo:
            tag = row.get("key") or row["name"]
            print(f"======== {tag} ========")
            try:
                add_one(row, hand_pos=args.hand_pos, dry_run=args.dry_run)
            except Exception as ex:
                failed.append((tag, str(ex)))
                print("FAIL", tag, ex)
        if failed:
            print("failed", len(failed))
            for name, err in failed:
                print(" ", name, err)
            raise SystemExit(1)
        print("ALL_OK", len(todo))
        return

    pose = find_kk_pose(args.name, args.kk_f, args.kk_m)
    add_one(
        pose,
        numeric=args.id,
        label=args.label,
        template=args.template,
        pair=args.pair,
        pair_scale=args.pair_scale,
        place=args.place,
        hand_pos=args.hand_pos,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
