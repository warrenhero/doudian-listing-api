"""图片顺序编排（2026-12-03 口径）。

商详固定 8 步：尺码图 → 主图（多色组合图 + 每色主图）→ 提示图 每款 →
细节图 → 售后图（B 段按「包邮」字段选图）→ 售前须知 → 洗护方式 → 养护图。
白底图单独 1 张。主图轮播口径不变。主图 3:4 取 `03_成图/主图3x4/` 的成品，
缺图记跳过并回写缺口（不再由平台「从1:1主图智能裁剪」生成）；成品只有 1 张时，
再从 `细节图3x4/`、`模特尺码图3x4/` 各取 1 张补进去，把页面 3:4 槽位填满。
通用图只记路径，不复制进款目录；售后图与养护图由 B 段按款属性解析。
"""
from pathlib import Path
import re

MAIN_LIMIT = 5
_COLOR_SEP = re.compile(r"[/／\\\-_+＋、\s]+")


def _color_key(name):
    return _COLOR_SEP.sub("", name)


def _combo_hit(path, color):
    """双色拼接颜色名含 /，文件名/目录名不能带 /：按去掉分隔符后的名字比较。"""
    key = _color_key(color)
    p = Path(path)
    if _color_key(p.stem) == key:
        return True
    return any(_color_key(part) == key for part in p.parts[:-1])


def _folder(paths):
    return [{"src": "folder", "path": p} for p in paths or []]


def _shared(path):
    if path and Path(path).is_file():
        return {"src": "shared", "path": str(path)}
    return None


def match_spec_by_color(files, colors):
    """每色一张规格图：文件名等于颜色名，或以颜色名开头；0 张或多张都算缺口，不猜。

    不用子串匹配：「米白色-正面.jpg」不能当「白色」的规格图。
    """
    mapping, gaps = {}, []
    for color in colors or []:
        files = files or []
        if "/" in color:
            hits = [p for p in files if _combo_hit(p, color)]
            if len(hits) == 1:
                mapping[color] = hits[0]
            else:
                gaps.append(color)
            continue
        exact = [p for p in files if Path(p).stem == color]
        if len(exact) == 1:
            mapping[color] = exact[0]
            continue
        hits = [p for p in files if Path(p).stem.startswith(color)]
        if len(hits) == 1:
            mapping[color] = hits[0]
        else:
            gaps.append(color)
    return mapping, gaps


def plan_media(images, care, shared, *, care_root=None, care_roots=None, colors=None):
    """images: folder.py 的 images（相对款目录的路径）；shared: 通用图绝对路径；
    care: care-map 命中的文件名列表（首页 + 材质图）；care_root/care_roots: 养护图候选目录（按顺序回退）；
    colors: 本款颜色，用于把 规格图/ 映射到每个颜色。
    """
    skipped = []
    spec_by_color, spec_gaps = match_spec_by_color(images.get("规格图"), colors)
    skipped += [f"规格图:{c}" for c in spec_gaps]
    logo = _folder(images.get("主图"))
    model = _folder(images.get("模特尺码图"))
    details = _folder(images.get("细节图"))
    white = _folder(images.get("白底图"))[:1]
    main_3_4 = _folder(images.get("主图3x4"))
    if len(main_3_4) == 1:  # 只有 1 张成品时补细节图3x4 / 模特尺码图3x4 各 1 张，填满 3:4 槽位
        main_3_4 += _folder(images.get("细节图3x4"))[:1]
        main_3_4 += _folder(images.get("模特尺码图3x4"))[:1]

    if not model:
        skipped.append("模特尺码图")
    if not details:
        skipped.append("细节图")
    if not white:
        skipped.append("白底图")
    if not main_3_4:
        skipped.append("主图3:4")

    # 主图轮播：沿用 v0.2
    main = (logo + details[:1] + model)[:MAIN_LIMIT]

    # 商详 8 步
    detail = list(model)  # 1 尺码图
    detail += logo        # 2 主图（组合图 + 每色主图）

    hint = _shared(shared.get("提示图"))  # 3 提示图 每款
    if hint:
        detail.append(hint)
    else:
        skipped.append("提示图")

    detail += details     # 4 细节图

    # 5 售后图：不在 A 段选图；B 段读款字段表「包邮」：包邮→有运费险，不包邮→无运费险
    detail.append({"src": "b_stage", "role": "售后图", "by_field": "包邮",
                   "map": {"包邮": "有运费险.jpg", "不包邮": "无运费险.jpg"}})

    for key in ("售前须知", "洗护方式"):  # 6、7
        item = _shared(shared.get(key))
        if item:
            detail.append(item)
        else:
            skipped.append(key)

    # 8 养护图：材质命中时首页 + 材质图，按候选目录顺序取（_通用图/养护图 → resources/shared/养护图）
    if care_roots is None:
        roots = [care_root] if care_root else []
    elif isinstance(care_roots, (str, Path)):
        roots = [care_roots]
    else:
        roots = list(care_roots)
    roots = [Path(r) for r in roots if r]
    care_items = []
    for name in care or []:
        hit = next((root / name for root in roots if (root / name).is_file()), None)
        if hit:
            care_items.append({"src": "shared", "path": str(hit)})
        else:
            skipped.append(f"养护图:{name}")

    return {
        "main": main,
        "main_3_4": main_3_4,
        "detail": detail,
        "white_bg": white,
        "spec_by_color": spec_by_color,
        "care": care_items,
        "skipped": skipped,
    }
