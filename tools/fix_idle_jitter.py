#!/usr/bin/env python3
"""Flatten Idle RootT/Q + hips on live KK/kPlug sonyu packs.

Idle jitter is RootT still sampling official breathing while hips were
frozen to the first KK frame. Mecanim then fights the two. Idle clips
only: hold RootT, RootQ and hips (pos+rot) at the first key.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from clip_codec import _read_streamed_frames, curve_layout, patch_streamed  # noqa: E402
from unity_io import controller_clips, find_controller, load  # noqa: E402

GAME = ROOT.parent / "HoneyCome"
BONES = ROOT / "bones"
HIPS = "cf_j_hips"
ROOT_TQ = {7, 8, 9, 10, 11, 12, 13}


def load_tos(path: Path) -> dict[int, str]:
    out: dict[int, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        h, p = line.split("\t", 1)
        out[int(h) & 0xFFFFFFFF] = p
    return out


TOS = {
    "female": load_tos(BONES / "hc_female.txt"),
    "male": load_tos(BONES / "hc_male.txt"),
}


def is_idle(name: str) -> bool:
    return "Idle" in name


def should_hold(row: dict) -> bool:
    if row["path_hash"] == 0 and row["attr"] in ROOT_TQ:
        return True
    return row["leaf"] == HIPS and row["attr"] in (1, 2)


def first_streamed(data_u32: list[int], wanted: set[int]) -> dict[int, float]:
    first: dict[int, float] = {}
    if not data_u32 or not wanted:
        return first
    for time, keys in _read_streamed_frames(data_u32):
        if time < 0:
            continue
        for index, value, *_ in keys:
            if index in wanted and index not in first:
                first[index] = float(value)
        if len(first) == len(wanted):
            break
    return first


def flatten_clip(clip) -> int:
    rows, n_s, n_d = curve_layout(clip, TOS_SIDE)
    hold = [row for row in rows if should_hold(row)]
    if not hold:
        return 0
    inner = clip.m_MuscleClip.m_Clip.data
    changed = 0

    streamed_idx = {row["index"] for row in hold if row["kind"] == "streamed"}
    if streamed_idx and inner.m_StreamedClip.data:
        data = list(inner.m_StreamedClip.data)
        first = first_streamed(data, streamed_idx)
        concrete: dict[int, dict[float, float]] = {}
        for time, keys in _read_streamed_frames(data):
            if time < 0:
                continue
            for index, *_ in keys:
                if index in first:
                    concrete.setdefault(index, {})[time] = first[index]
        if concrete:
            inner.m_StreamedClip.data = patch_streamed(data, concrete, min_abs_slope=1e-5)
            changed += len(concrete)

    samples = list(inner.m_DenseClip.m_SampleArray)
    n_dense = int(inner.m_DenseClip.m_CurveCount)
    frames_n = int(inner.m_DenseClip.m_FrameCount)
    if samples and n_dense and frames_n:
        for row in hold:
            if row["kind"] != "dense":
                continue
            local = row["index"] - n_s
            if local < 0 or local >= n_dense:
                continue
            hold_v = float(samples[local])
            for fi in range(frames_n):
                samples[fi * n_dense + local] = hold_v
            changed += 1
        inner.m_DenseClip.m_SampleArray = samples

    return changed


def iter_packs():
    root = GAME / "abdata/animator/h"
    for side, prefix in (("female", "sou_f_"), ("male", "sou_m_")):
        for folder in sorted((root / side).iterdir()):
            if not folder.is_dir():
                continue
            name = folder.name
            if not name.endswith("_01"):
                continue
            try:
                pid = int(name.split("_")[0])
            except ValueError:
                continue
            if pid < 90:
                continue
            pack = folder / "sonyu.unity3d"
            if pack.is_file():
                yield side, pid, prefix, pack


TOS_SIDE: dict[int, str] = {}


def process(side: str, pid: int, prefix: str, pack: Path) -> tuple[int, int]:
    global TOS_SIDE
    TOS_SIDE = TOS[side]
    env = load(pack)
    ctrl = find_controller(env, f"{prefix}{pid}")
    clips = controller_clips(ctrl)
    n_clips = 0
    n_curves = 0
    for name, clip in clips.items():
        if not is_idle(name):
            continue
        n = flatten_clip(clip)
        if n:
            clip.save()
            n_clips += 1
            n_curves += n
    if n_clips:
        ctrl.save()
        env.save(pack="none", out_path=str(pack.parent))
    return n_clips, n_curves


def main() -> int:
    want = {int(x) for x in sys.argv[1:]} if len(sys.argv) > 1 else None
    packs = list(iter_packs())
    if want:
        packs = [p for p in packs if p[1] in want]
    print(f"packs {len(packs)}", flush=True)
    total_clips = 0
    total_curves = 0
    failed = 0
    for i, (side, pid, prefix, pack) in enumerate(packs, 1):
        try:
            n_clips, n_curves = process(side, pid, prefix, pack)
        except Exception as ex:
            failed += 1
            print(f"FAIL {side} {pid}: {ex}", flush=True)
            continue
        total_clips += n_clips
        total_curves += n_curves
        if i % 10 == 0 or n_clips:
            print(f"[{i}/{len(packs)}] {side} {pid} idle={n_clips} curves={n_curves}", flush=True)
    print(f"done clips={total_clips} curves={total_curves} fail={failed}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
