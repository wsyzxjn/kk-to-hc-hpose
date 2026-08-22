#!/usr/bin/env python3
"""Clone official neck/face ExcelData tables for KK pose IDs.

HScene looks up 目開き/口開き/眉 by neck_<animName> (neck_sou_f_90).
Cloned animation rows still point at neck_sou_f_00, but the runtime often
builds the name from sou_f_90 and finds nothing — dead face until an
official pose loads its table.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import UnityPy
from UnityPy.classes.generated import AssetInfo
from UnityPy.classes.PPtr import PPtr
from UnityPy.files.ObjectReader import ObjectReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from unity_io import excel_tables  # noqa: E402

GAME = ROOT.parent / "HoneyCome"
SRC = GAME / "abdata/list/h/neckcontrol/000_01.unity3d"
BACKUP = ROOT / "backup" / "neckcontrol_000_01.unity3d"
LIST = GAME / "abdata/list/h/animationinfo/000_01.unity3d"


def _new_path_id(sf) -> int:
    n = 1
    while n in sf.objects:
        n += 1
    return n


def clone_table(env, src_name: str, dst_name: str) -> bool:
    src_reader = None
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        data = obj.read()
        if getattr(data, "m_Name", "") == dst_name:
            print("exists", dst_name)
            return False
        if getattr(data, "m_Name", "") == src_name:
            src_reader = obj
    if src_reader is None:
        print("missing source", src_name)
        return False

    sf = src_reader.assets_file
    tree = src_reader.read_typetree()
    tree["m_Name"] = dst_name
    new_pid = _new_path_id(sf)
    nr = ObjectReader(
        assets_file=sf,
        reader=src_reader.reader,
        path_id=new_pid,
        type_id=src_reader.type_id,
        serialized_type=src_reader.serialized_type,
        class_id=src_reader.class_id,
        type=src_reader.type,
        byte_start=src_reader.byte_start,
        byte_size=src_reader.byte_size,
        is_destroyed=src_reader.is_destroyed,
        is_stripped=src_reader.is_stripped,
        data=src_reader.data,
    )
    nr.save_typetree(tree)
    sf.objects[new_pid] = nr

    script_ptr = None
    src_key = None
    ab_reader = None
    for obj in env.objects:
        if obj.type.name != "AssetBundle":
            continue
        ab_reader = obj
        ab = obj.read()
        for key, info in ab.m_Container:
            if src_name + ".asset" in str(key) or str(key).endswith("/" + src_name + ".asset"):
                src_key = str(key)
                pre = ab.m_PreloadTable[info.preloadIndex : info.preloadIndex + info.preloadSize]
                for ptr in pre:
                    o = sf.objects.get(ptr.m_PathID)
                    if o is not None and o.type.name == "MonoScript":
                        script_ptr = ptr
                break
        break
    if ab_reader is None:
        raise SystemExit("AssetBundle missing")

    ab = ab_reader.read()
    new_key = (src_key or f"assets/illgames/assetbundle/h/list/neckcontrol/000_01/sonyu/x/{src_name}.asset").replace(
        src_name, dst_name
    )
    new_ptr = PPtr(m_FileID=0, m_PathID=new_pid, assetsfile=sf)
    if script_ptr is None:
        script_ptr = PPtr(m_FileID=0, m_PathID=new_pid, assetsfile=sf)
    ab.m_PreloadTable = list(ab.m_PreloadTable) + [script_ptr, new_ptr]
    ab.m_Container = list(ab.m_Container) + [
        (
            new_key,
            AssetInfo(asset=new_ptr, preloadIndex=len(ab.m_PreloadTable) - 2, preloadSize=2),
        )
    ]
    ab.save()
    sf.mark_changed()
    print("clone", src_name, "->", dst_name, "pid", new_pid)
    return True


def pairs_from_excel() -> list[tuple[str, str]]:
    rows = excel_tables(LIST)["sonyu_000_01"]
    h = rows[0]
    idx = {n: i for i, n in enumerate(h)}
    out = []
    seen = set()
    for r in rows[1:]:
        if not str(r[1]).isdigit() or int(r[1]) < 90:
            continue
        for side_anim, side_neck in (
            ("アニメーション名［女］", "モーション首制御［女］"),
            ("アニメーション名［男］", "モーション首制御［男］"),
        ):
            anim = r[idx[side_anim]]
            neck = r[idx[side_neck]]
            if not anim or not neck:
                continue
            dst = "neck_" + anim
            if dst in seen or dst == neck:
                continue
            seen.add(dst)
            out.append((neck, dst))
    return out


def main() -> None:
    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    if not BACKUP.exists():
        shutil.copy2(SRC, BACKUP)
        print("backup", BACKUP)
    pairs = pairs_from_excel()
    print("to clone", len(pairs))
    env = UnityPy.load(str(SRC))
    n = 0
    for src, dst in pairs:
        if clone_table(env, src, dst):
            n += 1
    added = sync_container(env)
    env.save(pack="none", out_path=str(SRC.parent))
    print("wrote", SRC, SRC.stat().st_size, "new", n, "container+", added)
    _point_excel_at_cloned()


def sync_container(env) -> int:
    """Register every neck_sou_* MonoBehaviour on the AssetBundle.

    clone_table() used a stale AssetBundle read, so female clones (and most
    males) lived in the file but were invisible to LoadAsset — no face until
    an official pose loaded a real table. Voice init rides the same path.
    """
    necks: dict[str, object] = {}
    ab_reader = None
    official_f = official_m = None
    for obj in env.objects:
        if obj.type.name == "AssetBundle":
            ab_reader = obj
            continue
        if obj.type.name != "MonoBehaviour":
            continue
        name = str(getattr(obj.read(), "m_Name", ""))
        if name.startswith("neck_sou_"):
            necks[name] = obj
        if name == "neck_sou_f_00":
            official_f = obj
        if name == "neck_sou_m_00":
            official_m = obj
    if ab_reader is None:
        raise SystemExit("AssetBundle missing")

    ab = ab_reader.read()
    sf = ab_reader.assets_file
    have = {str(k) for k, _ in ab.m_Container}

    def key_for(name: str) -> str:
        if "_f_" in name:
            tmpl = next((str(k) for k, _ in ab.m_Container if str(k).endswith("/neck_sou_f_00.asset")), "")
            if tmpl:
                return tmpl.replace("neck_sou_f_00", name)
            return f"assets/illgames/assetbundle/h/list/neckcontrol/000_01/sonyu/f/{name}.asset"
        tmpl = next((str(k) for k, _ in ab.m_Container if str(k).endswith("/neck_sou_m_00.asset")), "")
        if tmpl:
            return tmpl.replace("neck_sou_m_00", name)
        return f"assets/illgames/assetbundle/h/list/neckcontrol/000_01/sonyu/m/{name}.asset"

    script_ptr = None
    for key, info in ab.m_Container:
        if str(key).endswith("/neck_sou_f_00.asset") or str(key).endswith("/neck_sou_m_00.asset"):
            pre = ab.m_PreloadTable[info.preloadIndex : info.preloadIndex + info.preloadSize]
            for ptr in pre:
                o = sf.objects.get(ptr.m_PathID)
                if o is not None and o.type.name == "MonoScript":
                    script_ptr = ptr
                    break
        if script_ptr is not None:
            break
    if script_ptr is None:
        script_ptr = PPtr(m_FileID=0, m_PathID=0, assetsfile=sf)

    added = 0
    container = list(ab.m_Container)
    preload = list(ab.m_PreloadTable)
    for name, obj in sorted(necks.items()):
        new_key = key_for(name)
        if any(name + ".asset" in str(k) for k, _ in container):
            continue
        pid = obj.path_id
        new_ptr = PPtr(m_FileID=0, m_PathID=pid, assetsfile=sf)
        preload.extend([script_ptr, new_ptr])
        container.append(
            (
                new_key,
                AssetInfo(asset=new_ptr, preloadIndex=len(preload) - 2, preloadSize=2),
            )
        )
        added += 1
        print("container+", new_key.split("/")[-1], "pid", pid)
    if added:
        ab.m_PreloadTable = preload
        ab.m_Container = container
        ab.save()
        sf.mark_changed()
    print("container added", added, "total", len(container))
    return added


def repair() -> None:
    """Re-register existing clones and retarget excel. Safe to re-run."""
    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    if not BACKUP.exists():
        shutil.copy2(SRC, BACKUP)
        print("backup", BACKUP)
    env = UnityPy.load(str(SRC))
    pairs = pairs_from_excel()
    n = 0
    for src_n, dst_n in pairs:
        if clone_table(env, src_n, dst_n):
            n += 1
    added = sync_container(env)
    env.save(pack="none", out_path=str(SRC.parent))
    print("wrote", SRC, SRC.stat().st_size, "cloned", n, "container+", added)
    _point_excel_at_cloned()


def _point_excel_at_cloned() -> None:
    """Also set モーション首制御 to neck_<anim> so excel lookup matches."""
    from inject_pose_excel import SRC as LIST_SRC
    import copy

    env = UnityPy.load(str(LIST_SRC))
    n = 0
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        data = obj.read()
        if getattr(data, "m_Name", "") != "sonyu_000_01":
            continue
        header = list(data.list[0].List)
        idx = {name: i for i, name in enumerate(header)}
        for row in data.list[1:]:
            cells = list(row.List)
            if not str(cells[idx["ID"]]).isdigit() or int(cells[idx["ID"]]) < 90:
                continue
            changed = False
            for anim_k, neck_k in (
                ("アニメーション名［女］", "モーション首制御［女］"),
                ("アニメーション名［男］", "モーション首制御［男］"),
            ):
                dst = "neck_" + cells[idx[anim_k]]
                if cells[idx[neck_k]] != dst:
                    cells[idx[neck_k]] = dst
                    changed = True
            if changed:
                row.List = cells
                n += 1
        data.save()
        break
    env.save(pack="none", out_path=str(LIST_SRC.parent))
    print("excel neck fields updated", n)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--repair":
        repair()
    else:
        main()
