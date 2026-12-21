"""项目文件夹开跑前校验（设计 §3）：只读目录与 ERP，不做半截处理。

支持两种结构：

- 新结构（`商品素材库/<商品编码>/`）：ERP 与全部原图平铺在 `01_原始资料/`；
  商品图优先取 `03_成图/<用途>/`，缺的用途按 `02_图片处理/01_识别/识别清单*.json`
  或文件名关键词回退到 `01_原始资料/`；水洗标、材质图始终取原始资料。
- 旧结构（根目录下 `主图/`、`白底图/` 等）：`01_原始资料/` 不存在时沿用。
"""
import glob
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from core.raw_classify import parse_identify
from ingest.erp_excel import parse_erp_workbook

IMAGE_EXTS = {".jpg", ".jpeg", ".png"}
SILENT_NAMES = {"thumbs.db", ".ds_store"}
# 生图 skill 在 01_原始资料 下建的缓存目录，不是用户资料，静默忽略
SILENT_DIRS = {"review_cache"}
DEFAULT_MAPPING = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "resources", "config", "erp-mapping.json")

RAW_DIR = "01_原始资料"
WORK_DIR = "02_图片处理"
ERP_DIR = f"{WORK_DIR}/00_表格"
IDENTIFY_DIR = f"{WORK_DIR}/01_识别"
CLASSIFIED_DIR = f"{WORK_DIR}/02_已分类"
CANDIDATE_DIR = f"{WORK_DIR}/03_待审核"
INTERMEDIATE_DIR = f"{WORK_DIR}/04_加工中间"
ADAPTED_DIR = f"{INTERMEDIATE_DIR}/适配"
REVIEW_DIR = f"{WORK_DIR}/05_审核记录"
FINAL_DIR = "03_成图"
ARCHIVE_DIR = "04_存档"
LOG_DIR = "05_日志"
COMMON_DIR = "_通用图"

# 只从原始资料取的用途：材质图供看图，不进成图
RAW_ONLY = ("材质图",)
# 优先取成图、缺了回退原始资料的用途（水洗标成品优先，缺了回退原图供 OCR）
FINAL_USES = ("主图", "主图3x4", "白底图", "细节图", "细节图3x4",
              "模特尺码图", "模特尺码图3x4", "规格图", "水洗标")
# 派生用途：由 1:1 成品裁切/复制而来，不从原图直接标注，也不回退原始资料
DERIVED = ("主图3x4", "细节图3x4", "模特尺码图3x4")
IMAGE_DIRS = FINAL_USES + RAW_ONLY
IDENTIFY_USES = tuple(u for u in IMAGE_DIRS if u not in DERIVED)
# 旧结构目录名
LEGACY_DIRS = ("主图", "模特尺码图", "细节图", "材质图", "水洗标", "白底图")

# 成图目录以款目录自带的 00_说明/整理规则.json 为准（与生图 skill 共用同一份模板），
# 这里只是缺文件/缺项时的内置回退。
RULES_FILE = "00_说明/整理规则.json"
TARGET_USES = {
    "main": "主图",
    "main_3_4": "主图3x4",
    "white_bg": "白底图",
    "detail_shots": "细节图",
    "detail_3_4": "细节图3x4",
    "model_size": "模特尺码图",
    "model_size_3_4": "模特尺码图3x4",
    "color_spec": "规格图",
    "wash_label": "水洗标",
}

# 平铺文件名的回退分类：按顺序匹配，先中先得；都不中归主图候选
NAME_HINTS = (
    ("白底图", ("白底", "white")),
    ("模特尺码图", ("尺码", "模特", "size", "model")),
    ("规格图", ("规格", "spec")),
    ("水洗标", ("水洗", "洗标", "label", "care")),
    ("材质图", ("材质", "面料", "fabric", "material")),
    ("细节图", ("细节", "detail")),
)
FALLBACK_USE = "主图"


@dataclass
class FolderReport:
    ok: bool
    style_code: str | None
    blocks: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    images: dict[str, list[str]] = field(default_factory=dict)
    erp_path: str | None = None


def _natural_key(name):
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.lower()) for t in re.split(r"(\d+)", name)]


def _scan_dir(root, dirname, warnings, allow_subdir=False):
    """扫一层目录，返回相对 root 的路径（用 / 分隔）。allow_subdir 时允许一层子目录（规格图按颜色目录）。"""
    folder = os.path.join(root, dirname)
    if not os.path.isdir(folder):
        return []
    found = []
    for name in sorted(os.listdir(folder), key=_natural_key):
        if name.lower() in SILENT_NAMES or name.startswith("."):
            continue
        rel = f"{dirname}/{name}".replace(os.sep, "/")
        full = os.path.join(folder, name)
        if os.path.isdir(full):
            if not allow_subdir:
                warnings.append(f"忽略子文件夹（只读一层）: {rel}")
                continue
            for sub in sorted(os.listdir(full), key=_natural_key):
                if sub.lower() in SILENT_NAMES or sub.startswith("."):
                    continue
                subrel = f"{rel}/{sub}"
                if os.path.isdir(os.path.join(full, sub)):
                    warnings.append(f"忽略子文件夹（只读两层）: {subrel}")
                elif os.path.splitext(sub)[1].lower() in IMAGE_EXTS:
                    found.append(subrel)
                else:
                    warnings.append(f"忽略非 jpg/jpeg/png 文件: {subrel}")
        elif os.path.splitext(name)[1].lower() in IMAGE_EXTS:
            found.append(rel)
        else:
            warnings.append(f"忽略非 jpg/jpeg/png 文件: {rel}")
    return found


def _scan_flat(root, subdir, warnings):
    """扫平铺目录，返回相对 root 的路径。"""
    folder = os.path.join(root, subdir)
    if not os.path.isdir(folder):
        return []
    found = []
    for name in sorted(os.listdir(folder), key=_natural_key):
        if name.lower() in SILENT_NAMES or name.startswith("."):
            continue
        rel = f"{subdir}/{name}".replace(os.sep, "/")
        if os.path.isdir(os.path.join(folder, name)):
            if name not in SILENT_DIRS:
                warnings.append(f"{subdir}/ 下不应有子文件夹，已忽略: {rel}")
        elif os.path.splitext(name)[1].lower() in IMAGE_EXTS:
            found.append(rel)
        elif not name.lower().endswith((".xlsx", ".txt", ".md", ".json")):
            warnings.append(f"忽略非图片文件: {rel}")
    return found


def _classify(name):
    low = name.lower()
    for use, keys in NAME_HINTS:
        if any(k in low for k in keys):
            return use
    return None


def latest_identify_path(root):
    """自然序最新的 02_图片处理/01_识别/识别清单*.json；没有返回 None。"""
    folder = os.path.join(root, IDENTIFY_DIR)
    files = sorted(glob.glob(os.path.join(folder, "识别清单*.json")),
                   key=lambda p: _natural_key(os.path.basename(p)))
    return files[-1] if files else None


def read_identify(root, warnings=None):
    """读最新识别清单：返回 (路径, parse_identify 结果)；没有返回 (None, 空结构)。"""
    path = latest_identify_path(root)
    empty = {"format": None, "purposes": {}, "spec_colors": {}, "errors": []}
    if not path:
        return None, empty
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        if warnings is not None:
            warnings.append(f"识别清单解析失败，改用文件名回退: {exc}")
        return path, {"format": None, "purposes": {}, "spec_colors": {}, "errors": [str(exc)]}
    parsed = parse_identify(data)
    if parsed["errors"] and warnings is not None:
        warnings.append(f"识别清单有无法识别的用途，已忽略: {'；'.join(parsed['errors'][:3])}")
    return path, parsed


def _load_identify(root, warnings):
    """读 02_图片处理/01_识别/识别清单*.json 的 {文件名: 用途}；没有或坏了返回 {}。"""
    return read_identify(root, warnings)[1]["purposes"]


def list_raw_images(root, warnings=None):
    """01_原始资料 平铺图片的 basename 列表（自然序）。"""
    found = _scan_flat(root, RAW_DIR, warnings if warnings is not None else [])
    return [os.path.basename(rel) for rel in found]


def raw_image_purposes(root, warnings=None):
    """01_原始资料 每张图的用途：识别清单优先，其次文件名关键词，最后回退「主图」；
    识别清单明确标为未识别的值保留为空串。"""
    identify = read_identify(root, warnings)[1]["purposes"]
    out = {}
    for name in list_raw_images(root, warnings):
        if name in identify:
            out[name] = identify[name]
        else:
            out[name] = _classify(name) or FALLBACK_USE
    return out


def _load_mapping():
    with open(DEFAULT_MAPPING, encoding="utf-8") as f:
        return json.load(f)


def _safe_final_dir(root_real: Path, final_dir) -> str | None:
    """final_dir 必须是款目录内的相对路径（拒绝绝对路径、`..` 与符号链接越界）。"""
    if not isinstance(final_dir, str) or not final_dir.strip():
        return None
    if os.path.isabs(final_dir):
        return None
    try:
        target = (root_real / final_dir).resolve()
        target.relative_to(root_real)
    except (OSError, ValueError):
        return None
    return final_dir.replace("\\", "/")


def _final_dirs(root, warnings):
    """成图目录映射 {用途: 相对目录}：读款目录 00_说明/整理规则.json 的 targets[].final_dir，
    缺文件或某项缺 final_dir 时回退内置 `03_成图/<用途>`。"""
    dirs = {use: f"{FINAL_DIR}/{use}" for use in FINAL_USES}
    path = os.path.join(root, RULES_FILE)
    if not os.path.isfile(path):
        return dirs
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        warnings.append(f"{RULES_FILE} 解析失败，按内置目录读取: {exc}")
        return dirs
    root_real = Path(root).resolve()
    for item in data.get("targets") or []:
        if not isinstance(item, dict):
            continue
        use, final_dir = TARGET_USES.get(item.get("id")), item.get("final_dir")
        if not use or not final_dir:
            continue
        safe = _safe_final_dir(root_real, final_dir)
        if safe is None:
            warnings.append(f"{RULES_FILE} 中 {item.get('id')} 的 final_dir「{final_dir}」越界或不在款目录内，"
                            f"改用默认目录 {dirs[use]}")
            continue
        dirs[use] = safe
    return dirs


def _collect_new_layout(root, warnings):
    """新结构：成图优先，缺的用途回退 01_原始资料 平铺。返回 {用途: [相对路径]}。"""
    images = {d: [] for d in IMAGE_DIRS}
    for use, dirname in _final_dirs(root, warnings).items():
        images[use] = _scan_dir(root, dirname, warnings, allow_subdir=(use == "规格图"))

    adapted_used = []
    for use in FINAL_USES:
        if images[use]:
            continue
        found = _scan_dir(root, f"{ADAPTED_DIR}/{use}", [], allow_subdir=False)
        if found:
            images[use] = found
            adapted_used.append(use)
    if adapted_used:
        warnings.append(f"03_成图 为空，使用原图分类与适配副本: {'、'.join(adapted_used)}")

    flat = _scan_flat(root, RAW_DIR, warnings)
    identify = _load_identify(root, warnings)
    # 成图/适配层已有的用途不再用原始图补；缺的用途把原始资料里同用途的图全部收进来
    final_have = {u for u in FINAL_USES if images[u]}
    fallback = []
    kept = 0
    unknown_ignored = 0
    for rel in flat:
        name = os.path.basename(rel)
        if name in identify:
            use = identify[name]
            if use == "":
                unknown_ignored += 1
                continue
        else:
            use = _classify(name)
        if use is None:
            fallback.append(rel)
            use = FALLBACK_USE
        # 派生用途只从成图取，不拿原始资料回退
        if use in RAW_ONLY or (use not in final_have and use not in DERIVED):
            images[use].append(rel)
            if use == FALLBACK_USE:
                kept += 1
    if unknown_ignored:
        warnings.append(f"有 {unknown_ignored} 张原图识别为未识别，已跳过")
    if fallback:
        if kept:
            warnings.append(f"有 {len(fallback)} 张原图未识别用途，已按「{FALLBACK_USE}」处理 {kept} 张；"
                            f"建议先跑图片处理 skill 生成识别清单")
        else:
            warnings.append(f"有 {len(fallback)} 张原图未识别用途，成图已覆盖「{FALLBACK_USE}」，已跳过")
    return images


def _collect_legacy(root, warnings):
    """旧结构：根目录下按用途分文件夹。"""
    images = {d: [] for d in IMAGE_DIRS}
    for d in LEGACY_DIRS:
        images[d] = _scan_dir(root, d, warnings)
    return images


def _find_erp(root, raw_root, warnings=None):
    """ERP 表格：先找 `02_图片处理/00_表格/`，那里没有唯一一份再看 `01_原始资料/`。
    两处都拿不到恰好 1 个 xlsx 才 block。返回 (路径, block)。"""
    problems = []
    for rel in (ERP_DIR, os.path.relpath(raw_root, root).replace(os.sep, "/")):
        folder = os.path.join(root, rel)
        if not os.path.isdir(folder):
            continue
        xlsx = sorted(n for n in os.listdir(folder)
                      if n.lower().endswith(".xlsx") and not n.startswith("~$")
                      and os.path.isfile(os.path.join(folder, n)))
        if len(xlsx) == 1:
            if problems and warnings is not None:
                warnings.append(f"{problems[-1]}，已改用 {rel} 的 ERP 表格")
            return os.path.join(folder, xlsx[0]), None
        if xlsx:
            problems.append(f"{rel} 有 {len(xlsx)} 个 xlsx（{', '.join(xlsx)}），须恰好 1 个")
    detail = "；".join(problems)
    return None, f"缺少 ERP 商品资料 xlsx（{ERP_DIR} 或 {RAW_DIR}）" + (f"：{detail}" if detail else "")


def erp_styles(root: str, erp_parse=parse_erp_workbook, mapping: dict | None = None):
    """解析款目录的 ERP 表格，返回款式列表；找不到表或解析失败返回 None。"""
    raw_root = os.path.join(root, RAW_DIR)
    erp_path, erp_block = _find_erp(root, raw_root)
    if erp_block or not erp_path:
        return None
    try:
        styles = erp_parse(erp_path, mapping if mapping is not None else _load_mapping())
    except Exception:
        return None
    return styles or None


def has_final_images(root: str) -> bool:
    """03_成图（或整理规则里的成图目录）任一用途有图片即 True。"""
    for use, dirname in _final_dirs(root, []).items():
        if _scan_dir(root, dirname, [], allow_subdir=(use == "规格图")):
            return True
    return False


def erp_style_code(root: str, erp_parse=parse_erp_workbook, mapping: dict | None = None) -> str | None:
    """只读取款目录的 ERP 款式编码，用于目录名与改款编码不一致时定位该款。

    不做阻塞判断：找不到表、解析失败、或不是恰好 1 个款式时返回 None，由调用方退回目录名。
    """
    styles = erp_styles(root, erp_parse, mapping)
    if not styles or len(styles) != 1:
        return None
    return styles[0]["style_code"]


def validate_folder(root: str, erp_parse=parse_erp_workbook, mapping: dict | None = None) -> FolderReport:
    blocks, warnings = [], []
    raw_root = os.path.join(root, RAW_DIR)
    new_layout = os.path.isdir(raw_root) or os.path.isdir(os.path.join(root, FINAL_DIR))
    if not new_layout:
        raw_root = root
        warnings.append(f"未发现 {RAW_DIR}/，按旧结构（根目录按用途分文件夹）读取")
        images = _collect_legacy(root, warnings)
    else:
        images = _collect_new_layout(root, warnings)

    erp_path, erp_block = _find_erp(root, raw_root, warnings)
    if erp_block:
        blocks.append(erp_block)

    style = None
    if erp_path:
        try:
            styles = erp_parse(erp_path, mapping if mapping is not None else _load_mapping())
        except Exception as exc:
            blocks.append(f"ERP 文件解析失败: {exc}")
            styles = None
        if styles is not None:
            if len(styles) != 1:
                codes = "、".join(s["style_code"] for s in styles) or "无"
                blocks.append(f"ERP 须恰好含 1 个款式编码，实际 {len(styles)} 个（{codes}），请拆开")
            else:
                style = styles[0]

    style_code = style["style_code"] if style else None
    if style:
        folder = os.path.basename(os.path.normpath(root))
        if folder != style_code:
            warnings.append(f"文件夹名「{folder}」与 ERP 款式编码「{style_code}」不一致，以 ERP 为准")
        sizes = [str(s["size"]).strip().upper() for s in style["skus"] if str(s["size"]).strip()]
        if not sizes:
            blocks.append("ERP 未解析到售卖尺码，无法生成 SKU")
        else:
            seen, dups = set(), []
            for sku in style["skus"]:
                size = str(sku["size"]).strip().upper()
                if not size:
                    continue
                key = (str(sku.get("color") or "").strip(), size)
                if key in seen:
                    dups.append(size)
                seen.add(key)
            if dups:
                warnings.append(f"ERP 尺码有重复项（同色重复：{','.join(dups)}），以 SKU 行商品编码为准")
        if not images["主图"]:
            if style["image_refs"]:
                warnings.append("主图无图，使用 ERP 图片")
            else:
                blocks.append("主图无图且 ERP 无图片，主图必填")
        if not images["水洗标"]:
            if style["fields"].get("面料成分"):
                warnings.append("水洗标无图，材质仅来自 ERP 面料成分")
            else:
                blocks.append("水洗标无图且 ERP 无面料成分，无法确定材质")

    if not images["细节图"]:
        warnings.append("细节图无图，跳过细节图并回写缺口")
    if not images["模特尺码图"]:
        warnings.append("模特尺码图无图，跳过并回写缺口")
    if not images["白底图"]:
        warnings.append("白底图无图，白底图待补（1 张纯白底、无商标无 logo）")

    return FolderReport(ok=not blocks, style_code=style_code, blocks=blocks,
                        warnings=warnings, images=images, erp_path=erp_path)
