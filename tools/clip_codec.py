"""Decompress Unity generic AnimationClip muscle data (AssetStudio layout)."""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Iterable


ATTR_POS = 1
ATTR_ROT = 2
ATTR_SCALE = 3
ATTR_EULER = 4

ATTR_DIM = {
    ATTR_POS: 3,
    ATTR_ROT: 4,
    ATTR_SCALE: 3,
    ATTR_EULER: 3,
}


@dataclass
class Key:
    time: float
    value: float
    in_slope: float = 0.0
    out_slope: float = 0.0


@dataclass
class Curve:
    path: str
    path_hash: int
    attribute: int
    type_id: int
    component: int  # 0=x, 1=y, 2=z, 3=w
    keys: list[Key] = field(default_factory=list)


def _binding_dim(binding) -> int:
    if getattr(binding, "typeID", 4) == 4:
        return ATTR_DIM.get(int(binding.attribute), 1)
    return 1


def _u32_to_bytes(data: Iterable[int]) -> bytes:
    return b"".join(struct.pack("<I", int(x) & 0xFFFFFFFF) for x in data)


def _read_streamed_frames(data: list[int]) -> list[tuple[float, list[tuple[int, float, float, float]]]]:
    raw = _u32_to_bytes(data)
    frames: list[tuple[float, list[tuple[int, list[float]]]]] = []
    off = 0
    end = len(raw)
    while off + 8 <= end:
        time = struct.unpack_from("<f", raw, off)[0]
        off += 4
        nkeys = struct.unpack_from("<i", raw, off)[0]
        off += 4
        if nkeys < 0 or off + nkeys * 20 > end:
            break
        keys = []
        for _ in range(nkeys):
            index = struct.unpack_from("<i", raw, off)[0]
            coeff = list(struct.unpack_from("<4f", raw, off + 4))
            off += 20
            keys.append((index, coeff))
        frames.append((time, keys))

    # inSlope comes from the previous key of the same curve
    last: dict[int, tuple[float, list[float]]] = {}
    out: list[tuple[float, list[tuple[int, float, float, float]]]] = []
    for time, keys in frames:
        parsed: list[tuple[int, float, float, float]] = []
        for index, coeff in keys:
            out_slope = coeff[2]
            value = coeff[3]
            in_slope = 0.0
            prev = last.get(index)
            if prev is not None:
                prev_t, prev_c = prev
                if prev_c[0] == 0.0 and prev_c[1] == 0.0 and prev_c[2] == 0.0:
                    in_slope = float("inf")
                else:
                    dx = max(time - prev_t, 1e-4)
                    dy = value - prev_c[3]
                    length = 1.0 / (dx * dx)
                    d1 = prev_c[2] * dx
                    d2 = dy + dy + dy - d1 - d1 - prev_c[1] / length
                    in_slope = d2 / dx
            parsed.append((index, value, in_slope, out_slope))
            last[index] = (time, coeff)
        out.append((time, parsed))
    return out


def decompress_clip(clip, hash_to_path: dict[int, str] | None = None) -> dict:
    hash_to_path = hash_to_path or {}
    sample_rate = float(getattr(clip, "m_SampleRate", 30.0) or 30.0)
    muscle = clip.m_MuscleClip
    inner = muscle.m_Clip.data
    bindings = list(clip.m_ClipBindingConstant.genericBindings)

    curve_meta: list[tuple[object, int]] = []
    for b in bindings:
        dim = _binding_dim(b)
        for comp in range(dim):
            curve_meta.append((b, comp))

    streamed = inner.m_StreamedClip
    dense = inner.m_DenseClip
    constant = inner.m_ConstantClip

    n_streamed = int(streamed.curveCount)
    n_dense = int(dense.m_CurveCount)
    const_data = list(constant.data) if constant is not None else []
    n_const = len(const_data)
    total = n_streamed + n_dense + n_const
    if total != len(curve_meta):
        # still try; extra animator bindings or version drift
        pass

    curves: list[Curve] = []
    for i, (b, comp) in enumerate(curve_meta):
        path_hash = int(b.path) & 0xFFFFFFFF
        path = hash_to_path.get(path_hash, f"hash_{path_hash}")
        curves.append(
            Curve(
                path=path,
                path_hash=path_hash,
                attribute=int(b.attribute),
                type_id=int(getattr(b, "typeID", 4)),
                component=comp,
            )
        )

    # streamed keys
    if n_streamed and streamed.data:
        for time, keys in _read_streamed_frames(list(streamed.data)):
            if time < 0:
                continue
            for index, value, in_s, out_s in keys:
                if 0 <= index < n_streamed:
                    curves[index].keys.append(Key(time, value, in_s, out_s))

    # dense uniform samples
    if n_dense and dense.m_SampleArray:
        samples = list(dense.m_SampleArray)
        frames = int(dense.m_FrameCount)
        begin = float(dense.m_BeginTime)
        rate = float(dense.m_SampleRate) or sample_rate
        dt = 1.0 / rate if rate else (1.0 / 30.0)
        for f in range(frames):
            t = begin + f * dt
            base = f * n_dense
            for c in range(n_dense):
                idx = n_streamed + c
                if idx >= len(curves) or base + c >= len(samples):
                    continue
                curves[idx].keys.append(Key(t, float(samples[base + c])))

    # constants: one value at t=0
    for c in range(n_const):
        idx = n_streamed + n_dense + c
        if idx >= len(curves):
            break
        curves[idx].keys.append(Key(0.0, float(const_data[c])))

    grouped: dict[tuple[str, int, int], dict] = {}
    for curve in curves:
        key = (curve.path, curve.attribute, curve.type_id)
        slot = grouped.setdefault(
            key,
            {
                "path": curve.path,
                "path_hash": curve.path_hash,
                "attribute": curve.attribute,
                "type_id": curve.type_id,
                "components": {},
            },
        )
        slot["components"][curve.component] = [
            {
                "t": k.time,
                "v": k.value,
                "in": k.in_slope if k.in_slope != float("inf") else None,
                "out": k.out_slope,
            }
            for k in curve.keys
        ]

    return {
        "name": clip.m_Name,
        "sample_rate": sample_rate,
        "start": float(muscle.m_StartTime),
        "stop": float(muscle.m_StopTime),
        "loop": bool(muscle.m_LoopTime),
        "keep_ori": bool(muscle.m_KeepOriginalOrientation),
        "keep_y": bool(muscle.m_KeepOriginalPositionY),
        "keep_xz": bool(muscle.m_KeepOriginalPositionXZ),
        "binding_count": len(bindings),
        "curve_count": {
            "streamed": n_streamed,
            "dense": n_dense,
            "constant": n_const,
            "expected": len(curve_meta),
        },
        "tracks": list(grouped.values()),
    }


def eval_keys(keys: list[dict], time: float, fallback: float = 0.0) -> float:
    if not keys:
        return fallback
    if time <= keys[0]["t"]:
        return float(keys[0]["v"])
    if time >= keys[-1]["t"]:
        return float(keys[-1]["v"])
    for i in range(1, len(keys)):
        if keys[i]["t"] >= time:
            a, b = keys[i - 1], keys[i]
            dt = b["t"] - a["t"]
            u = 0.0 if dt <= 1e-8 else (time - a["t"]) / dt
            return float(a["v"]) + (float(b["v"]) - float(a["v"])) * u
    return float(keys[-1]["v"])


def _quat_mul(a: tuple[float, float, float, float], b: tuple[float, float, float, float]):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def _quat_norm(q: tuple[float, float, float, float]):
    x, y, z, w = q
    n = (x * x + y * y + z * z + w * w) ** 0.5
    if n <= 1e-8:
        return (0.0, 0.0, 0.0, 1.0)
    return (x / n, y / n, z / n, w / n)


def _quat_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3]


def slerp(a, b, t: float):
    a = _quat_norm(a)
    b = _quat_norm(b)
    dot = _quat_dot(a, b)
    if dot < 0.0:
        b = (-b[0], -b[1], -b[2], -b[3])
        dot = -dot
    if dot > 0.9995:
        return _quat_norm((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, a[3] + (b[3] - a[3]) * t))
    import math

    theta = math.acos(min(1.0, dot))
    s = math.sin(theta)
    w1 = math.sin((1.0 - t) * theta) / s
    w2 = math.sin(t * theta) / s
    return (a[0] * w1 + b[0] * w2, a[1] * w1 + b[1] * w2, a[2] * w1 + b[2] * w2, a[3] * w1 + b[3] * w2)


def eval_quat(track: dict, time: float):
    comps = track["components"]
    keys = [comps.get(i) or comps.get(str(i)) or [] for i in range(4)]
    times = sorted({k["t"] for series in keys for k in series})
    if not times:
        return (0.0, 0.0, 0.0, 1.0)
    if time <= times[0] or time >= times[-1] or len(times) == 1:
        t0 = times[0] if time <= times[0] else times[-1]
        return _quat_norm(tuple(eval_keys(keys[i], t0, 1.0 if i == 3 else 0.0) for i in range(4)))
    lo, hi = times[0], times[-1]
    for t in times:
        if t <= time:
            lo = t
        if t >= time and hi == times[-1] and t != lo:
            hi = t
            break
    qa = tuple(eval_keys(keys[i], lo, 1.0 if i == 3 else 0.0) for i in range(4))
    qb = tuple(eval_keys(keys[i], hi, 1.0 if i == 3 else 0.0) for i in range(4))
    u = 0.0 if hi - lo <= 1e-8 else (time - lo) / (hi - lo)
    return slerp(qa, qb, u)


def eval_vec(track: dict, time: float, dim: int = 3):
    comps = track["components"]
    return tuple(eval_keys(comps.get(i) or comps.get(str(i)) or [], time, 0.0) for i in range(dim))


def curve_layout(clip, hash_to_path: dict[int, str] | None = None):
    hash_to_path = hash_to_path or {}
    binds = list(clip.m_ClipBindingConstant.genericBindings)
    inner = clip.m_MuscleClip.m_Clip.data
    n_s = int(inner.m_StreamedClip.curveCount)
    n_d = int(inner.m_DenseClip.m_CurveCount)
    rows = []
    idx = 0
    for b in binds:
        dim = _binding_dim(b)
        path_hash = int(b.path) & 0xFFFFFFFF
        path = hash_to_path.get(path_hash, f"hash_{path_hash}")
        for comp in range(dim):
            if idx < n_s:
                kind = "streamed"
            elif idx < n_s + n_d:
                kind = "dense"
            else:
                kind = "const"
            rows.append(
                {
                    "index": idx,
                    "kind": kind,
                    "path": path,
                    "leaf": path.split("/")[-1],
                    "attr": int(b.attribute),
                    "comp": comp,
                    "path_hash": path_hash,
                }
            )
            idx += 1
    return rows, n_s, n_d


def patch_streamed(
    data_u32: list[int],
    replacements: dict[int, dict[float, float]],
    tol: float = 1e-4,
    min_abs_slope: float = 0.0,
) -> list[int]:
    """Write new values into StreamedClip keys. Linear out-slopes so Mecanim
    does not treat (0,0,0) coeffs as stepped keys (that is the idle jitter).
    min_abs_slope keeps flattened constants from becoming stepped keys."""
    raw = bytearray(_u32_to_bytes(data_u32))
    # first pass: locate keys
    hits: dict[int, list[tuple[int, float]]] = {}
    off = 0
    end = len(raw)
    frames: list[tuple[int, float, int]] = []  # off_nkeys, time, nkeys
    while off + 8 <= end:
        time = struct.unpack_from("<f", raw, off)[0]
        nkeys = struct.unpack_from("<i", raw, off + 4)[0]
        key_off = off + 8
        if nkeys < 0 or key_off + nkeys * 20 > end:
            break
        frames.append((off, time, nkeys))
        for i in range(nkeys):
            koff = key_off + i * 20
            index = struct.unpack_from("<i", raw, koff)[0]
            hits.setdefault(index, []).append((koff, time))
        off = key_off + nkeys * 20

    slopes: dict[int, list[float]] = {}
    for index, keys in hits.items():
        table = replacements.get(index)
        if not table:
            continue
        vals = []
        for _, time in keys:
            chosen = None
            best = 1e9
            for t, v in table.items():
                d = abs(t - time)
                if d < best:
                    best = d
                    chosen = v
            vals.append(float(chosen) if chosen is not None and best <= max(tol, 1.0 / 30.0) else None)
        out = []
        for i, val in enumerate(vals):
            if val is None:
                out.append(None)
                continue
            j = i + 1
            while j < len(vals) and vals[j] is None:
                j += 1
            if j < len(vals):
                dt = keys[j][1] - keys[i][1]
                out.append((vals[j] - val) / dt if abs(dt) > 1e-6 else 0.0)
            else:
                out.append(0.0)
        slopes[index] = out

    for index, keys in hits.items():
        table = replacements.get(index)
        if not table:
            continue
        for i, (koff, time) in enumerate(keys):
            chosen = None
            best = 1e9
            for t, v in table.items():
                d = abs(t - time)
                if d < best:
                    best = d
                    chosen = v
            if chosen is None or best > max(tol, 1.0 / 30.0):
                continue
            slope = slopes[index][i] or 0.0
            if min_abs_slope and abs(slope) < min_abs_slope:
                slope = min_abs_slope if slope >= 0.0 else -min_abs_slope
            struct.pack_into("<fff", raw, koff + 4, 0.0, 0.0, float(slope))
            struct.pack_into("<f", raw, koff + 16, float(chosen))
    return list(struct.unpack(f"<{len(raw) // 4}I", bytes(raw)))
