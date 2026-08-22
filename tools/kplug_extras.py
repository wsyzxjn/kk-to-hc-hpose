"""kPlug extra 1v1 insert poses (Piston tab, not official KK / not 3P).

Controller IDs come from kPlug AnimNameMapper_H:
khs_f_59..132 (skip 74) live in abdata/h/anim/{female,male}/02_40..02_76.unity3d.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KK = Path(json.loads((ROOT / "notes/paths.json").read_text())["kk_root"])
KPLUG_LANG = KK / "BepInEx/plugins/kPlug/Language"
KK_ANIM = KK / "abdata/h/anim"

# khs_f_N -> P_*  (AnimNameMapper_H extra block only)
CTRL_TO_KEY: dict[int, str] = {
    59: "P_Wall_Front_2",
    60: "P_Lay_revCowGirl_1",
    61: "P_Stand_Back_1",
    62: "P_Lay_Missionary_3",
    63: "P_Stand_BackLift_1",
    64: "P_Wall_FloorFront_1",
    65: "P_Lay_Spoon_1",
    66: "P_Stand_Back_2",
    67: "P_Lay_Missionary_4",
    68: "P_Lay_Piledriver_1",
    69: "P_Stand_Front_2",
    70: "P_Sit_Ride_Back_2",
    71: "P_Lay_revCowGirl_2",
    72: "P_Lay_CowGirl_2",
    73: "P_Lay_Piledriver_2",
    75: "P_Desk_Flexion",
    76: "P_Lay_CowGirl_3",
    77: "P_Lay_Doggy_3",
    78: "P_Sit_Flexion",
    79: "P_Lay_BckCuddle_1",
    80: "P_Lay_LotusStack_1",
    81: "P_Lay_BckSplits_1",
    82: "P_Desk_LotusStack_1",
    83: "P_Sit_Ride_Back_3",
    84: "P_Wall_Doggy_1",
    85: "P_Lay_Missionary_5",
    86: "P_Lay_revPiledriver_1",
    87: "P_Desk_Missionary_2",
    88: "P_Lay_Piledriver_3",
    89: "P_Wall_Splits_1",
    90: "P_Stand_Back_3",
    91: "P_Sit_Froggy_1",
    92: "P_Lay_CowGirl_4",
    93: "P_Lay_Doggy_4",
    94: "P_Lay_BckArmLock_1",
    95: "P_Lay_Missionary_6",
    96: "P_Sit_Ride_Front_2",
    97: "P_Lay_Nelson_1",
    98: "P_Stand_Nelson_1",
    99: "P_Lay_CowGirl_5",
    100: "P_Lay_Bridge_1",
    101: "P_Wall_Ride_1",
    102: "P_Lay_Missionary_7",
    103: "P_Desk_Doggy_3",
    104: "P_Lay_Doggy_5",
    105: "P_Lay_Straddle_1",
    106: "P_Lay_StraddleBck_1",
    107: "P_Lay_Flexion_1",
    108: "P_Lay_Back_2",
    109: "P_Stand_Bridge_1",
    110: "P_Lay_Front_1",
    111: "P_Lay_CowGirl_6",
    112: "P_Lay_revCowGirl_3",
    113: "P_Lay_revCowGirl_4",
    114: "P_Lay_Stack_1",
    115: "P_Stand_Back_4",
    116: "P_Lay_Missionary_8",
    117: "P_Lay_Flexion_2",
    118: "P_Lay_BckArmLock_2",
    119: "P_Lay_Spoon_2",
    120: "P_Lay_Missionary_2alt",
    121: "P_Desk_Front_1",
    122: "P_Desk_Front_2",
    123: "P_Lay_PrincessHug_1",
    124: "P_Stand_DoggyLifted_1",
    125: "P_Desk_Doggy_4",
    126: "P_Lay_CowgirlNipPlay_1",
    127: "P_Lay_Missionary_9",
    128: "P_Lay_Missionary_10",
    129: "P_Lay_SideRide_1",
    130: "P_Lay_Flexion_3",
    131: "P_Desk_Flexion_2",
    132: "P_Lay_StraddleBck_2",
}

# first matching substring of the P_* key wins
KEY_HINTS: tuple[tuple[str, int, str, str, str | None], ...] = (
    ("P_Desk_Doggy", 34, "机後背位", "desk_doggy", None),
    ("P_Desk_Side", 33, "机側位", "desk_side", None),
    ("P_Desk_Front", 32, "卓上正常位", "desk_lie", None),
    ("P_Desk_Missionary", 32, "卓上正常位", "desk_lie", None),
    ("P_Desk_Flexion", 32, "卓上正常位", "desk_lie", None),
    ("P_Desk_Lotus", 32, "卓上正常位", "desk_lie", None),
    ("P_Sit_Doggy", 29, "椅子背面座位", "chair_back", None),
    ("P_Sit_Froggy", 44, "椅子対面座位", "chair_face", None),
    ("P_Sit_Ride_Back", 29, "椅子背面座位", "chair_back", None),
    ("P_Sit_Ride_Front", 44, "椅子対面座位", "chair_face", None),
    ("P_Sit_Flexion", 44, "椅子対面座位", "chair_face", None),
    ("P_Sit_CowGirl", 39, "ソファー騎乗位", "sofa_sit", None),
    ("P_Wall_Doggy", 27, "壁立ちバック", "wall", None),
    ("P_Wall_Back", 27, "壁立ちバック", "wall", None),
    ("P_Wall_FloorFront", 0, "正常位", "lie", None),
    ("P_Wall_Front", 20, "立位", "wall", None),
    ("P_Wall_Splits", 20, "立位", "wall", None),
    ("P_Wall_Ride", 20, "立位", "wall", None),
    ("P_Stand_BackLift", 23, "駅弁", "carry", None),
    ("P_Stand_DoggyLifted", 23, "駅弁", "carry", None),
    ("P_Stand_Doggy", 21, "立ちバック", "stand_back", None),
    ("P_Stand_Back", 21, "立ちバック", "stand_back", None),
    ("P_Stand_Bridge", 20, "立位", "stand", None),
    ("P_Stand_Nelson", 20, "立位", "stand", None),
    ("P_Stand_Front", 20, "立位", "stand", None),
    ("P_Lay_Doggy", 2, "後背位", "doggy", None),
    ("P_Lay_revCow", 5, "騎乗位", "sit", None),
    ("P_Lay_CowGirl", 5, "騎乗位", "sit", None),
    ("P_Lay_Cowgirl", 5, "騎乗位", "sit", None),
    ("P_Lay_SideRide", 5, "騎乗位", "sit", None),
    ("P_Lay_Spoon", 4, "側位", "side", None),
    ("P_Lay_Side", 4, "側位", "side", None),
    ("P_Lay_BckSplits", 5, "騎乗位", "sit", None),
    ("P_Lay_BckArmLock", 2, "後背位", "doggy", None),
    ("P_Lay_BckCuddle", 2, "後背位", "doggy", None),
    ("P_Lay_Bck", 2, "後背位", "doggy", None),
    ("P_Lay_Back", 46, "寝バック", "doggy", None),
    ("P_Lay_Piledriver", 8, "マングリ正常位", "lie", None),
    ("P_Lay_revPiledriver", 8, "マングリ正常位", "lie", None),
    ("P_Lay_Press", 58, "種付けプレス", "lie", None),
    ("P_Lay_Bridge", 5, "騎乗位", "sit", None),
    ("P_Lay_Nelson", 8, "マングリ正常位", "lie", None),
    ("P_Lay_Stack", 49, "対面座位", "sit_face", None),
    ("P_Lay_Lotus", 49, "対面座位", "sit_face", None),
    ("P_Lay_StraddleBck", 43, "背面座位", "sit_back", None),
    ("P_Lay_Straddle", 49, "対面座位", "sit_face", None),
    ("P_Lay_Princess", 4, "側位", "side", None),
    ("P_Lay_Flexion", 0, "正常位", "lie", None),
    ("P_Lay_Front", 0, "正常位", "lie", None),
    ("P_Lay_Missionary", 0, "正常位", "lie", None),
)


def parse_mapper(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        m = re.search(r'mapper\["([^"]+)"\]\s*=\s*"([^"]*)"', line)
        if m:
            out[m.group(1)] = m.group(2).strip()
    return out


def _names() -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    zh = parse_mapper(KPLUG_LANG / "中文_poseNames.txt")
    jp = parse_mapper(KPLUG_LANG / "日本語_poseNames.txt")
    en = parse_mapper(KPLUG_LANG / "English_poseNames.txt")
    return zh, jp, en


def extra_pack_stem(ctrl_id: int) -> str:
    return f"02_{40 + (ctrl_id - 59) // 2}"


# CN poseNames is missing a few late extras; keep HC list unique.
LABEL_OVERRIDE = {
    "P_Lay_Flexion_3": "恋活交叉腿上肩",
    "P_Desk_Flexion_2": "恋活桌上交叉腿上肩",
    "P_Lay_StraddleBck_2": "恋活背身跨坐2",
    "P_Lay_SideRide_1": "恋活侧骑乘",
    "P_Wall_Ride_1": "恋活墙壁缠绕立位",
}


def extra_label(key: str) -> str:
    if key in LABEL_OVERRIDE:
        return LABEL_OVERRIDE[key]
    zh, jp, en = _names()
    base = zh.get(key) or jp.get(key) or en.get(key) or key
    return f"恋活{base}"


def extra_jp_name(key: str) -> str:
    zh, jp, en = _names()
    return jp.get(key) or zh.get(key) or en.get(key) or key


def classify_from_key(key: str) -> tuple[int, str, str, str | None] | None:
    for prefix, shell, shell_name, family, place in KEY_HINTS:
        if key.startswith(prefix):
            return shell, shell_name, family, place
    return None


def extra_catalog() -> list[dict]:
    zh, jp, en = _names()
    out = []
    for ctrl_id, key in CTRL_TO_KEY.items():
        stem = extra_pack_stem(ctrl_id)
        f_pack = KK_ANIM / "female" / f"{stem}.unity3d"
        m_pack = KK_ANIM / "male" / f"{stem}.unity3d"
        jp_name = jp.get(key) or zh.get(key) or en.get(key) or key
        cn_name = zh.get(key) or jp_name
        out.append(
            {
                "name": jp_name,
                "key": key,
                "kk_id": str(ctrl_id),
                "kk_f": f"khs_f_{ctrl_id}",
                "kk_m": f"khs_m_{ctrl_id}",
                "pack": f"{stem}.unity3d",
                "kk_f_pack": f_pack,
                "kk_m_pack": m_pack,
                "label": f"恋活{cn_name}",
                "source": "kplug",
            }
        )
    return out
