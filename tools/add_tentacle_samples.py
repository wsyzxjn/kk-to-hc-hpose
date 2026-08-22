#!/usr/bin/env python3
"""One tentacle-A sample per pose family.

Female clips come from an existing 恋活 sonyu pack. Item / binds / camera
stay on official 触手A (id 24). Each pack gets its own CAB so Unity can
load it next to 010_01/tokushu.unity3d.
"""

from __future__ import annotations

import copy
import json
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
ANIMINFO = GAME / "abdata/list/h/animationinfo/010_01.unity3d"
HITEM = GAME / "abdata/list/h/hitemobj/010_01.unity3d"
COLLISION = GAME / "abdata/list/h/hit/collision/010_01.unity3d"
HITOBJ = GAME / "abdata/list/h/hit/hitobject/010_01.unity3d"
SHELLS = ROOT.parent / "hc-plugins/HC_KKHPose/shells.json"
PLUGIN_SHELLS = GAME / "BepInEx/plugins/HC_KKHPose/shells.json"
TENTACLE_SHELL = 24

# one sample per family; 31 already built from 90
SAMPLES = [
    {"id": 31, "female": 90, "label": "触手试作・恋活正常位", "place": "0", "skip_build": True},
    {"id": 192, "female": 98, "label": "触手试作・小狗后背位", "place": "0"},
    {"id": 193, "female": 100, "label": "触手试作・侧面位", "place": "0"},
    {"id": 194, "female": 99, "label": "触手试作・骑乘位", "place": "0"},
    {"id": 195, "female": 101, "label": "触手试作・站立正对", "place": "1"},
    {"id": 196, "female": 148, "label": "触手试作・站立后背", "place": "1"},
    {"id": 197, "female": 97, "label": "触手试作・抱起", "place": "1"},
    {"id": 198, "female": 95, "label": "触手试作・墙壁后背", "place": "2"},
    {"id": 199, "female": 94, "label": "触手试作・椅子面对面", "place": "3,10"},
    {"id": 200, "female": 105, "label": "触手试作・桌躺位", "place": "4"},
]


def dest_pack(nid: int) -> Path:
    return GAME / f"abdata/animator/h/female/{nid:03d}_01/tokushu_{nid}.unity3d"


def bundle_name(nid: int) -> str:
    return f"animator/h/female/{nid:03d}_01/tokushu_{nid}.unity3d"


def cab_name(nid: int) -> str:
    return f"CAB-{nid:08x}a31031f24c10e0d1a1000000"


def ctrl_name(nid: int) -> str:
    return f"tok_f_{nid}"


def backup(src: Path) -> None:
    BACKUP.mkdir(parents=True, exist_ok=True)
    dst = BACKUP / src.name.replace(".unity3d", f"_{src.parent.name}_{src.name}")
    if not dst.exists():
        shutil.copy2(src, dst)
        print("backup", dst)


def uniquify_cab(env, cab: str) -> None:
    files = env.file.files
    old = next(iter(files))
    if old == cab:
        return
    sf = files.pop(old)
    sf.name = cab
    files[cab] = sf
    if getattr(env, "cabs", None):
        env.cabs.pop(old.lower(), None)
        env.cabs[cab.lower()] = sf
    env.file.mark_changed()
    print("  CAB", old, "->", cab)


def slim_keep_ctrl(env, ctrl, nid: int) -> None:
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
    key = f"assets/illgames/assetbundle/h/animator/h/female/{nid:03d}_01/tokushu_{nid}/{ctrl_name(nid)}.controller"
    bname = bundle_name(nid)
    ab.m_PreloadTable = [ctrl_ptr] + list(clip_ptrs)
    ab.m_Container = [
        (key, AssetInfo(asset=ctrl_ptr, preloadIndex=0, preloadSize=1 + len(clip_ptrs)))
    ]
    ab.m_Name = bname
    ab.m_AssetBundleName = bname
    ab.save()
    sf.mark_changed()
    print(f"  slim {ctrl.m_Name}: keep {len(keep)} drop {dropped} clips {len(clip_ptrs)}")


def transplant_female(nid: int, female_id: int) -> None:
    dest = dest_pack(nid)
    dest.parent.mkdir(parents=True, exist_ok=True)
    src_f = GAME / f"abdata/animator/h/female/{female_id:03d}_01/sonyu.unity3d"
    if not src_f.exists():
        raise SystemExit(f"missing female source {src_f}")
    work = ROOT / "bundles" / f"female_tok_{nid}.unity3d"
    work.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(OFFICIAL_F, work)
    print("copy official tokushu ->", work.name)

    src_env = load(src_f)
    src_clips = controller_clips(find_controller(src_env, f"sou_f_{female_id}"))
    env = UnityPy.load(str(work))
    old = "tok_f_24"
    new = ctrl_name(nid)
    ctrl = find_controller(env, old)
    ctrl.m_Name = new
    ctrl.save()
    print("renamed", old, "->", new)

    bname = bundle_name(nid)
    for obj in env.objects:
        if obj.type.name != "AssetBundle":
            continue
        ab = obj.read()
        ab.m_Name = bname
        ab.m_AssetBundleName = bname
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
    print("patched", patched, "missing", missing)

    slim_keep_ctrl(env, ctrl, nid)
    uniquify_cab(env, cab_name(nid))
    env.save(pack="none", out_path=str(dest.parent))
    dumped = dest.parent / work.name
    if dumped.exists() and dumped != dest:
        dumped.replace(dest)
    if work.exists() and work != dest:
        work.unlink()
    print("wrote", dest, dest.stat().st_size)


def append_animinfo(nid: int, label: str, place: str) -> None:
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
        idx = {n: i for i, n in enumerate(header)}
        if str(nid) in ids:
            print("animationinfo already has", nid)
            return
        src_row = next(r for r in data.list[1:] if list(r.List)[1] == "24")
        cells = list(src_row.List)

        def put(key: str, value: str) -> None:
            i = idx.get(key)
            if i is not None and i < len(cells):
                cells[i] = value

        put("特殊", label)
        put("ID", str(nid))
        put("ベースassetpath［女］", "animator/h/female/010_01/tokushu.unity3d")
        put("ベース[女]", "tok_f_base_05")
        put("assetpath［女］", bundle_name(nid))
        put("アニメーション名［女］", ctrl_name(nid))
        put("モーション首制御［女］", "neck_tok_f_24")
        put("カメラファイル名", "cam_tok_24")
        put("オフセットファイル名", "move_tok_24")
        put("アイテムがいるか", "1")
        put("場所", place)
        put("assetpath［男］", "")
        put("アニメーション名［男］", "")
        neu = copy.copy(src_row)
        neu.List = cells
        data.list.append(neu)
        data.save()
        print("animationinfo", nid, label, "place", place)
        break
    else:
        raise SystemExit("tokushu_010_01 missing")
    env.save(pack="none", out_path=str(ANIMINFO.parent))


def append_hitem(nid: int) -> None:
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
            if list(r.List)[motion_i] == str(nid):
                print("hitemobj already has motion", nid)
                return
        src_row = next(r for r in data.list[1:] if list(r.List)[motion_i] == "24")
        cells = list(src_row.List)
        cells[motion_i] = str(nid)
        cells[id_i] = str(nid)
        neu = copy.copy(src_row)
        neu.List = cells
        data.list.append(neu)
        data.save()
        print("hitemobj motion", nid)
        break
    else:
        raise SystemExit("hitemobj tokushu_010_01 missing")
    env.save(pack="none", out_path=str(HITEM.parent))


def clone_named_table(path: Path, src_name: str, dst_name: str) -> None:
    backup(path)
    env = UnityPy.load(str(path))
    if clone_table(env, src_name, dst_name):
        env.save(pack="none", out_path=str(path.parent))
        print("clone", src_name, "->", dst_name, "in", path.name)
    else:
        print("skip clone", dst_name)


def write_shells() -> None:
    data = json.loads(SHELLS.read_text(encoding="utf-8"))
    for s in SAMPLES:
        data[str(s["id"])] = TENTACLE_SHELL
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    SHELLS.write_text(text, encoding="utf-8")
    PLUGIN_SHELLS.parent.mkdir(parents=True, exist_ok=True)
    PLUGIN_SHELLS.write_text(text, encoding="utf-8")
    print("shells tentacle ids", [s["id"] for s in SAMPLES], "->", TENTACLE_SHELL)


def main() -> None:
    write_shells()
    for s in SAMPLES:
        nid = s["id"]
        print(f"\n======== {nid} {s['label']} female={s['female']} ========")
        if s.get("skip_build"):
            print("skip build (already installed)")
        else:
            transplant_female(nid, s["female"])
        append_animinfo(nid, s["label"], s["place"])
        append_hitem(nid)
        clone_named_table(COLLISION, "tok_f_24", ctrl_name(nid))
        clone_named_table(HITOBJ, "tok_f_24", ctrl_name(nid))
    print("\ndone. 特殊 list should show", len(SAMPLES), "触手试作 entries")


if __name__ == "__main__":
    main()
