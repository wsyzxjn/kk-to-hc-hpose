#!/usr/bin/env python3
"""Decode HVoicePattern_* / HBreathPattern_* MemoryPack blobs from list/h/sound.

Layout (from the interop metadata):
  HVoicePtnData   { List<HVoicePtnParam> Param }
  HVoicePtnParam  { int ID; int Kind; int HowTalk; bool LookFlag; string Anim; int ParamPtn;
                    List<HVoicePtnDetail> Details }
  HVoicePtnDetail { int ID; List<int> MotionIDs; List<int> Conditions; int Kind; int Sheet;
                    List<int> VoiceIDs }

MemoryPack: object = 1 byte member count (0xFF = null); collection = int32 count (-1 = null);
int32 = 4 bytes LE; bool = 1 byte; string = int32 ~utf8ByteCount, int32 utf16Length, utf8 bytes.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path


class Reader:
    def __init__(self, data: bytes):
        self.d = data
        self.i = 0

    def u8(self) -> int:
        v = self.d[self.i]
        self.i += 1
        return v

    def i32(self) -> int:
        v = struct.unpack_from("<i", self.d, self.i)[0]
        self.i += 4
        return v

    def obj(self) -> int:
        """Member count, or -1 for null."""
        n = self.u8()
        return -1 if n == 0xFF else n

    def string(self):
        n = self.i32()
        if n == -1:
            return None
        if n >= 0:                     # utf16: n chars follow
            raw = self.d[self.i:self.i + n * 2]
            self.i += n * 2
            return raw.decode("utf-16-le")
        count = ~n                     # utf8 byte count
        self.i32()                     # utf16 length, unused
        raw = self.d[self.i:self.i + count]
        self.i += count
        return raw.decode("utf-8")

    def int_list(self):
        n = self.i32()
        if n == -1:
            return None
        out = list(struct.unpack_from("<" + "i" * n, self.d, self.i))
        self.i += 4 * n
        return out


def read_detail(r: Reader) -> dict:
    n = r.obj()
    assert n == 6, f"detail members={n} at {r.i}"
    return {
        "ID": r.i32(),
        "MotionIDs": r.int_list(),
        "Conditions": r.int_list(),
        "Kind": r.i32(),
        "Sheet": r.i32(),
        "VoiceIDs": r.int_list(),
    }


def read_param(r: Reader) -> dict:
    n = r.obj()
    assert n == 7, f"param members={n} at {r.i}"
    p = {
        "ID": r.i32(),
        "Kind": r.i32(),
        "HowTalk": r.i32(),
        "LookFlag": bool(r.u8()),
        "Anim": r.string(),
        "ParamPtn": r.i32(),
    }
    count = r.i32()
    p["Details"] = [read_detail(r) for _ in range(count)] if count >= 0 else []
    return p


def read_file(path: Path) -> list[dict]:
    r = Reader(path.read_bytes())
    n = r.obj()
    assert n == 1, f"root members={n}"
    count = r.i32()
    rows = [read_param(r) for _ in range(count)]
    assert r.i == len(r.d), f"{path.name}: {len(r.d) - r.i} bytes left"
    return rows


def main() -> None:
    paths = [Path(a) for a in sys.argv[1:]]
    for path in paths:
        rows = read_file(path)
        print(f"== {path.name}: {len(rows)} rows")
        for row in rows[:3]:
            print("   ", {k: v for k, v in row.items() if k != "Details"},
                  "details", len(row["Details"]), row["Details"][:1])


if __name__ == "__main__":
    main()
