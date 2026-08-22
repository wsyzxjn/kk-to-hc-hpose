"""Shared UnityPy helpers for KK / HoneyCome bundles."""

from __future__ import annotations

from pathlib import Path

import UnityPy


def load(path: str | Path):
    return UnityPy.load(str(path))


def avatar_tos(env) -> dict[str, dict[int, str]]:
    out: dict[str, dict[int, str]] = {}
    for obj in env.objects:
        if obj.type.name != "Avatar":
            continue
        data = obj.read()
        tos = data.m_TOS
        items = tos.items() if hasattr(tos, "items") else tos
        mapping: dict[int, str] = {}
        for item in items:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                h, p = item
            else:
                continue
            mapping[int(h) & 0xFFFFFFFF] = p
        out[data.m_Name] = mapping
    return out


def invert_tos(tos: dict[int, str]) -> dict[str, int]:
    inv: dict[str, int] = {}
    for h, p in tos.items():
        inv[p] = h
        leaf = p.split("/")[-1]
        inv.setdefault(leaf, h)
    return inv


def find_controller(env, name: str):
    for obj in env.objects:
        if obj.type.name != "AnimatorController":
            continue
        data = obj.read()
        if data.m_Name == name:
            return data
    raise KeyError(name)


def controller_clips(ctrl) -> dict[str, object]:
    clips = {}
    for ptr in ctrl.m_AnimationClips:
        clip = ptr.read()
        clips[clip.m_Name] = clip
    return clips


def excel_tables(path: str | Path) -> dict[str, list[list[str]]]:
    env = load(path)
    tables: dict[str, list[list[str]]] = {}
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        data = obj.read()
        if not hasattr(data, "list") or data.list is None:
            continue
        tables[data.m_Name] = [list(row.List) for row in data.list]
    return tables
