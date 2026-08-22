#!/usr/bin/env python3
"""Trial: special ID 31 = 触手A item + 恋活正常位 female clips.

Does not touch official tok_f_24 / item packs. New female controller lives at
animator/h/female/031_01/tokushu_031.unity3d (unique bundle name so it can
load while 010_01/tokushu.unity3d is already in memory). Camera, move, neck,
and tentacle item animator stay on 触手A.
"""

from __future__ import annotations

import copy
import shutil
import sys
from pathlib import Path

import UnityPy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_sou90_bundle import copy_muscle, muscle_blob_size  # noqa: E402
from clone_neck_for_kk import clone_table  # noqa: E402
from unity_io import controller_clips, find_controller, load  # noqa: E402

GAME = ROOT.parent / "HoneyCome"
BACKUP = ROOT / "backup"
OFFICIAL_F = GAME / "abdata/animator/h/female/010_01/tokushu.unity3d"
SRC_F90 = GAME / "abdata/animator/h/female/090_01/sonyu.unity3d"
DEST_F = GAME / "abdata/animator/h/female/031_01/tokushu_031.unity3d"
BUNDLE_NAME = "animator/h/female/031_01/tokushu_031.unity3d"
CAB_NAME = "CAB-a31031f24c10e0d1a100000000000001"
ANIMINFO = GAME / "abdata/list/h/animationinfo/010_01.unity3d"
HITEM = GAME / "abdata/list/h/hitemobj/010_01.unity3d"
COLLISION = GAME / "abdata/list/h/hit/collision/010_01.unity3d"
HITOBJ = GAME / "abdata/list/h/hit/hitobject/010_01.unity3d"

NEW_ID = 31
SRC_ID = 24
LABEL = "触手试作・恋活正常位"
CTRL_OLD = "tok_f_24"
CTRL_NEW = "tok_f_31"


def slim_keep_ctrl(env, ctrl) -> None:
    from UnityPy.classes.generated import AssetInfo
    from UnityPy.classes.PPtr import PPtr

    sf = ctrl.object_reader.assets_file
    keep = {ctrl.object_reader.path_id}
    clip_ptrs = []
    for ptr in ctrl.m_AnimationClips:
        clip = ptr.read()
        keep.add(clip.object_reader.path_id)
        clip_ptrs.append(ptr)
    ab_reader = None
    for obj in list(sf.objects.values()):
        if obj.type.name == "AssetBundle":
            ab_reader = obj
            keep.add(obj.path_id)
            break
    if ab_reader is None:
        raise SystemExit("AssetBundle missing")
    dropped = 0
    for pid in list(sf.objects.keys()):
        if pid not in keep:
            del sf.objects[pid]
            dropped += 1
    ctrl_ptr = PPtr(m_FileID=0, m_PathID=ctrl.object_reader.path_id, assetsfile=sf)
    ab = ab_reader.read()
    key = f"assets/illgames/assetbundle/h/animator/h/female/031_01/tokushu_031/{CTRL_NEW}.controller"
    ab.m_PreloadTable = [ctrl_ptr] + list(clip_ptrs)
    ab.m_Container = [
        (key, AssetInfo(asset=ctrl_ptr, preloadIndex=0, preloadSize=1 + len(clip_ptrs)))
    ]
    ab.m_Name = BUNDLE_NAME
    ab.m_AssetBundleName = BUNDLE_NAME
    ab.save()
    sf.mark_changed()
    print(f"  slim {ctrl.m_Name}: keep {len(keep)} drop {dropped} clips {len(clip_ptrs)}")


def backup(src: Path) -> None:
    BACKUP.mkdir(parents=True, exist_ok=True)
    dst = BACKUP / src.name.replace(".unity3d", f"_{src.parent.name}_{src.name}")
    if not dst.exists():
        shutil.copy2(src, dst)
        print("backup", dst)


def transplant_female() -> None:
    DEST_F.parent.mkdir(parents=True, exist_ok=True)
    work = ROOT / "bundles" / "female_tok_31.unity3d"
    work.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(OFFICIAL_F, work)
    print("copy", OFFICIAL_F, "->", work)

    src_env = load(SRC_F90)
    src_clips = controller_clips(find_controller(src_env, "sou_f_90"))
    env = UnityPy.load(str(work))
    ctrl = find_controller(env, CTRL_OLD)
    ctrl.m_Name = CTRL_NEW
    ctrl.save()
    print("renamed", CTRL_OLD, "->", CTRL_NEW)

    for obj in env.objects:
        if obj.type.name != "AssetBundle":
            continue
        ab = obj.read()
        for i, (key, info) in enumerate(ab.m_Container):
            k = str(key)
            if CTRL_OLD in k or CTRL_NEW in k:
                nxt = (
                    k.replace(CTRL_OLD, CTRL_NEW)
                    .replace("010_01", "031_01")
                    .replace("/tokushu/", "/tokushu_031/")
                )
                ab.m_Container[i] = (nxt, info)
                print("container", k, "->", nxt)
        ab.m_Name = BUNDLE_NAME
        ab.m_AssetBundleName = BUNDLE_NAME
        ab.save()

    missing = []
    patched = 0
    for ptr in ctrl.m_AnimationClips:
        dst = ptr.read()
        src = src_clips.get(dst.m_Name)
        if src is None:
            missing.append(dst.m_Name)
            continue
        copy_muscle(dst, src)
        dst.m_ClipBindingConstant.genericBindings = [
            copy.copy(b) for b in src.m_ClipBindingConstant.genericBindings
        ]
        dst.m_MuscleClipSize = muscle_blob_size(dst)
        dst.save()
        patched += 1
        print(f"  {dst.m_Name} muscle={dst.m_MuscleClipSize}")
    print("patched", patched, "missing", missing)

    slim_keep_ctrl(env, ctrl)
    uniquify_cab(env)
    env.save(pack="none", out_path=str(DEST_F.parent))
    dumped = DEST_F.parent / work.name
    if dumped.exists() and dumped != DEST_F:
        dumped.replace(DEST_F)
    if work.exists() and work != DEST_F:
        work.unlink()
    print("wrote", DEST_F, DEST_F.stat().st_size)


def append_animinfo() -> None:
    backup(ANIMINFO)
    env = UnityPy.load(str(ANIMINFO))
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        data = obj.read()
        if getattr(data, "m_Name", "") != "tokushu_010_01":
            continue
        header = list(data.list[0].List)
        ids = [list(r.List)[1] for r in data.list[1:] if len(r.List) > 1]
        if str(NEW_ID) in ids:
            path_i = header.index("assetpath［女］")
            for r in data.list[1:]:
                cells = list(r.List)
                if len(cells) > path_i and cells[1] == str(NEW_ID):
                    cells[path_i] = BUNDLE_NAME
                    r.List = cells
                    data.save()
                    print("animationinfo path updated", BUNDLE_NAME)
                    break
            env.save(pack="none", out_path=str(ANIMINFO.parent))
            return
        src_row = next(r for r in data.list[1:] if list(r.List)[1] == str(SRC_ID))
        cells = list(src_row.List)
        idx = {n: i for i, n in enumerate(header)}

        def put(key: str, value: str) -> None:
            i = idx.get(key)
            if i is not None and i < len(cells):
                cells[i] = value

        put("特殊", LABEL)
        put("ID", str(NEW_ID))
        put("ベースassetpath［女］", "animator/h/female/010_01/tokushu.unity3d")
        put("ベース[女]", "tok_f_base_05")
        put("assetpath［女］", BUNDLE_NAME)
        put("アニメーション名［女］", CTRL_NEW)
        put("モーション首制御［女］", "neck_tok_f_24")
        put("カメラファイル名", "cam_tok_24")
        put("オフセットファイル名", "move_tok_24")
        put("アイテムがいるか", "1")
        put("場所", "0")
        put("assetpath［男］", "")
        put("アニメーション名［男］", "")
        neu = copy.copy(src_row)
        neu.List = cells
        data.list.append(neu)
        data.save()
        print("animationinfo appended", LABEL, NEW_ID)
        break
    else:
        raise SystemExit("tokushu_010_01 missing")
    env.save(pack="none", out_path=str(ANIMINFO.parent))
    print("wrote", ANIMINFO, ANIMINFO.stat().st_size)


def append_hitem() -> None:
    backup(HITEM)
    env = UnityPy.load(str(HITEM))
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour":
            continue
        data = obj.read()
        if getattr(data, "m_Name", "") != "tokushu_010_01":
            continue
        header = list(data.list[0].List)
        motion_i = header.index("モーションリストid")
        id_i = header.index("id")
        for r in data.list[1:]:
            cells = list(r.List)
            if cells[motion_i] == str(NEW_ID):
                print("hitemobj already has motion", NEW_ID)
                return
        src_row = next(r for r in data.list[1:] if list(r.List)[motion_i] == str(SRC_ID))
        cells = list(src_row.List)
        cells[motion_i] = str(NEW_ID)
        cells[id_i] = str(NEW_ID)
        # keep official tentacle prefab + tok_i_24_shokushu
        neu = copy.copy(src_row)
        neu.List = cells
        data.list.append(neu)
        data.save()
        print("hitemobj cloned motion", SRC_ID, "->", NEW_ID, "item id", NEW_ID)
        break
    else:
        raise SystemExit("hitemobj tokushu_010_01 missing")
    env.save(pack="none", out_path=str(HITEM.parent))
    print("wrote", HITEM, HITEM.stat().st_size)


def clone_named_table(path: Path, src_name: str, dst_name: str) -> None:
    backup(path)
    env = UnityPy.load(str(path))
    if clone_table(env, src_name, dst_name):
        env.save(pack="none", out_path=str(path.parent))
        print("wrote", path, path.stat().st_size)
    else:
        print("skip clone", src_name, "->", dst_name)


def verify() -> None:
    env = load(DEST_F)
    ctrl = find_controller(env, CTRL_NEW)
    clips = controller_clips(ctrl)
    print("verify", DEST_F.name, "ctrl", ctrl.m_Name, "clips", len(clips))
    for name in ("M_Idle", "M_WLoop1", "M_D_Idle", "L_Insert"):
        print(" ", name, "ok" if name in clips else "MISSING")


def uniquify_cab(env) -> None:
    """Cloned packs keep the official CAB id; Unity then refuses to load both."""
    files = env.file.files
    old = next(iter(files))
    if old == CAB_NAME:
        return
    sf = files.pop(old)
    sf.name = CAB_NAME
    files[CAB_NAME] = sf
    if getattr(env, "cabs", None):
        env.cabs.pop(old.lower(), None)
        env.cabs[CAB_NAME.lower()] = sf
    env.file.mark_changed()
    print("CAB", old, "->", CAB_NAME)


def retarget_bundle_name(src: Path, dest: Path) -> None:
    """Give an already-built pack a unique AssetBundle name, CAB id, and filename."""
    env = UnityPy.load(str(src))
    uniquify_cab(env)
    for obj in env.objects:
        if obj.type.name != "AssetBundle":
            continue
        ab = obj.read()
        ab.m_Name = BUNDLE_NAME
        ab.m_AssetBundleName = BUNDLE_NAME
        ab.save()
        print("bundle name", BUNDLE_NAME)
        break
    dest.parent.mkdir(parents=True, exist_ok=True)
    env.save(pack="none", out_path=str(dest.parent))
    dumped = dest.parent / src.name
    if dumped.exists() and dumped != dest:
        dumped.replace(dest)
    if src.exists() and src.resolve() != dest.resolve():
        src.unlink()
    print("wrote", dest, dest.stat().st_size)


def main() -> None:
    old = DEST_F.parent / "tokushu.unity3d"
    if DEST_F.exists() or old.exists():
        retarget_bundle_name(DEST_F if DEST_F.exists() else old, DEST_F)
    else:
        transplant_female()
    append_animinfo()
    append_hitem()
    clone_named_table(COLLISION, "tok_f_24", "tok_f_31")
    clone_named_table(HITOBJ, "tok_f_24", "tok_f_31")
    verify()
    print("done. pick 特殊 / 触手试作・恋活正常位 (id 31) in free H")


if __name__ == "__main__":
    main()
