"""場所 is a warp-on-select H-point, not a clip offset.

Floor / stand animations must stay on 0 or 1. Copying 場所 from the cloned
official shell was the wall-clip bug: P_Stand_Back got shell 27 (壁立ちバック)
and therefore 場所=2, so the pair teleported into the wall.

Family decides place. A furniture family is only legal when the key/name
is actually tagged for that furniture.
"""

from __future__ import annotations

FAMILY_PLACE: dict[str, str] = {
    "lie": "0",
    "doggy": "0",
    "sit": "0",
    "side": "0",
    "sit_back": "0",
    "sit_face": "0",
    "stand": "1",
    "stand_back": "1",
    "carry": "1",
    "wall": "2",
    "wall_push": "2",
    "chair_back": "3,10,16,19",
    "chair_face": "3,10",
    "chair_side": "16",
    "chair_doggy": "3,10,16,19",
    "desk_lie": "4",
    "desk_side": "4",
    "desk_doggy": "4",
    "sofa_sit": "5",
    "sofa_side": "5",
}

# family -> tokens that must appear in key or original name
FAMILY_TAGS: dict[str, tuple[str, ...]] = {
    "wall": ("P_Wall_", "壁", "墙", "フェンス", "围栏", "プール", "泳池"),
    "wall_push": ("押し付け", "强制", "P_Wall_"),
    "desk_lie": ("P_Desk_", "机", "桌", "卓上"),
    "desk_side": ("P_Desk_", "机", "桌"),
    "desk_doggy": ("P_Desk_", "机", "桌"),
    "chair_back": ("P_Sit_", "椅子", "椅"),
    "chair_face": ("P_Sit_", "椅子", "椅"),
    "chair_side": ("P_Sit_", "椅子", "椅"),
    "chair_doggy": ("P_Sit_", "椅子", "椅"),
    "sofa_sit": ("ソファ", "沙發", "沙发", "P_Sit_Cow"),
    "sofa_side": ("ソファ", "沙發", "沙发"),
}

DEMOTE: dict[str, str] = {
    "wall": "stand_back",
    "wall_push": "doggy",
    "desk_lie": "lie",
    "desk_side": "side",
    "desk_doggy": "doggy",
    "chair_back": "sit_back",
    "chair_face": "sit_face",
    "chair_side": "side",
    "chair_doggy": "doggy",
    "sofa_sit": "sit",
    "sofa_side": "side",
}

# 場所 tokens that warp the pair to furniture / bind points
WARP_TOKENS = frozenset({"2", "3", "4", "5", "6", "8", "10", "13", "15", "16", "19"})


def _blob(key: str, name: str) -> str:
    return f"{key or ''} {name or ''}"


def tagged(family: str, key: str = "", name: str = "") -> bool:
    marks = FAMILY_TAGS.get(family)
    if not marks:
        return True
    text = _blob(key, name)
    return any(m in text for m in marks)


def sanitize_family(family: str, key: str = "", name: str = "") -> str:
    if family not in FAMILY_PLACE:
        raise ValueError(f"unknown family {family!r}")
    if tagged(family, key, name):
        return family
    return DEMOTE[family]


def resolve_place(
    family: str,
    explicit: str | None = None,
    *,
    key: str = "",
    name: str = "",
) -> tuple[str, str]:
    """Return (family, 場所). Family may be demoted if the location tag is missing.

    Floor families never inherit a furniture 場所 from the cloned shell.
    """
    family = sanitize_family(family, key, name)
    default = FAMILY_PLACE[family]
    if explicit is None or explicit == default:
        return family, default
    if warps(explicit) and family not in FAMILY_TAGS:
        return family, default
    return family, explicit


def place_tokens(place: str) -> set[str]:
    return {p.strip() for p in str(place).split(",") if p.strip()}


def warps(place: str) -> bool:
    return bool(place_tokens(place) & WARP_TOKENS)
