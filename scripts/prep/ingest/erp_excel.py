"""聚水潭 ERP 商品资料 Excel 解析：按款归并 SKU 行，提取款级属性与图片锚点。"""
import re
import warnings
from collections import defaultdict

try:
    import openpyxl
except ImportError as exc:  # 不静默安装依赖
    raise ImportError("缺少依赖 openpyxl，请先手动执行: pip install openpyxl") from exc


class ErpFormatError(ValueError):
    """ERP 表格缺少必需列或格式不符。"""


MAX_ROWS = 50000
MAX_COLUMNS = 200


def _clean(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _merchant_code(cell):
    v = cell.value
    if v is None:
        return None
    if isinstance(v, str):
        return v if v.strip() else None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, int):
        fmt = cell.number_format or ""
        if re.fullmatch(r"0+", fmt):
            return str(v).zfill(len(fmt))
    return str(v)


def _header_index(ws):
    """表头名 -> 列号（重名取第一个）。"""
    index = {}
    for cell in ws[1]:
        name = _clean(cell.value)
        if isinstance(name, str) and name not in index:
            index[name] = cell.column
    return index


def _require(index, name, role):
    if name not in index:
        raise ErpFormatError(f"缺少必需列「{name}」（{role}）")
    return index[name]


def _required_headers(mapping):
    return (mapping["style_code_column"], mapping["sku"]["merchant_code"])


def _has_headers(ws, required):
    index = _header_index(ws)
    return all(name in index for name in required)


def _pick_sheet(wb, mapping):
    """优先 active；active 缺必需列时，仅采用唯一包含全部必需列的其他工作表。"""
    active = wb.active
    required = _required_headers(mapping)
    if _has_headers(active, required):
        return active
    candidates = [ws for ws in wb.worksheets
                  if ws is not active and _has_headers(ws, required)]
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        names = "、".join(f"「{ws.title}」" for ws in candidates)
        raise ErpFormatError(f"多个工作表都包含必需列，无法自动选择：{names}；"
                             f"请确保包含这些表头的商品资料表唯一")
    return active


def _check_limits(ws):
    if ws.max_row > MAX_ROWS or ws.max_column > MAX_COLUMNS:
        raise ErpFormatError(
            f"工作表「{ws.title}」过大（{ws.max_row} 行 × {ws.max_column} 列），"
            f"超过上限 {MAX_ROWS} 行 × {MAX_COLUMNS} 列；请确认是商品资料表或拆分后重试")


def parse_erp_workbook(path: str, mapping: dict) -> list:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(path)
    ws = _pick_sheet(wb, mapping)
    _check_limits(ws)
    index = _header_index(ws)
    sku_map = mapping["sku"]
    style_col = _require(index, mapping["style_code_column"], "款式编码")
    code_col = _require(index, sku_map["merchant_code"], "商家编码")
    color_col = index.get(sku_map.get("color"))
    size_col = index.get(sku_map.get("size"))
    combo_col = index.get(sku_map.get("color_size_combined"))
    field_cols = {k: index[h] for k, h in mapping["fields"].items() if h in index}

    images_by_row = defaultdict(list)
    for img in getattr(ws, "_images", []):
        images_by_row[img.anchor._from.row + 1].append(img)

    styles, by_code = [], {}
    current = None
    for row in range(2, ws.max_row + 1):
        code = _merchant_code(ws.cell(row, code_col))
        style_code = _clean(ws.cell(row, style_col).value)
        if style_code is None and code is None:
            continue  # 空行/分隔行
        if style_code is not None:
            style_code = str(style_code)
            current = by_code.get(style_code)
            if current is None:
                current = {"style_code": style_code, "fields": {}, "skus": [], "image_refs": []}
                by_code[style_code] = current
                styles.append(current)
        elif current is None:
            raise ErpFormatError(f"第 {row} 行缺少款式编码且无可继承的上一款")
        for key, col in field_cols.items():
            val = _clean(ws.cell(row, col).value)
            if val is not None and key not in current["fields"]:
                current["fields"][key] = val  # 款首行取值，后续空白为继承
        if code is not None:
            color = _clean(ws.cell(row, color_col).value) if color_col else None
            size = _clean(ws.cell(row, size_col).value) if size_col else None
            combo = _clean(ws.cell(row, combo_col).value) if combo_col else None
            if (color is None or size is None) and isinstance(combo, str):
                c, _, s = combo.partition(";")
                color = color or c.strip() or None
                size = size or s.strip() or None
            current["skus"].append({
                "merchant_code": code,
                "color": str(color) if color is not None else "",
                "size": str(size) if size is not None else "",
            })
        for k in range(1, len(images_by_row.get(row, [])) + 1):
            current["image_refs"].append(f"row{row}:image{k}")
    return styles


_SECTION_SPLIT = re.compile(r"[:：]")
_COMPONENT = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*([^\d%\s]+)")
_NUMBER_PREFIX = re.compile(r"^\s*(\d+)\s*[.、．]\s*(?!\d{1,2}(?:\.\d+)?%)")  # 编号 1. / 2.；避开 44.6% 这类小数
_ACCESSORY_LABELS = ("辅料", "袋里", "袋布", "配料")


def _components(body: str) -> list[dict]:
    comps = [{"name": n, "percent": float(p)} for p, n in _COMPONENT.findall(body)]
    if comps:
        return comps
    name = re.sub(r"[\s、,，;；]+", "", body)  # 只写名称时按 100% 处理，如「羊皮革」→ 羊皮革 100%
    return [{"name": name, "percent": 100.0}] if name else []


def _split_at_hundred(comps: list[dict]) -> tuple[list[dict], list[dict]]:
    """未标注面料/里料的混合串：累计到 100% 的前几个部件是面料，剩下的是里料。"""
    total = 0.0
    for i, comp in enumerate(comps):
        total += comp["percent"]
        if abs(total - 100) < 1e-6 and i + 1 < len(comps):
            return comps[:i + 1], comps[i + 1:]
    return comps, []


def parse_fabric_text(text: str) -> list:
    sections: list[dict] = []
    has_lining = False
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        numbered = _NUMBER_PREFIX.match(line)
        if numbered:
            line = line[numbered.end():]
        parts = _SECTION_SPLIT.split(line, maxsplit=1)
        label, body = (parts[0].strip(), parts[1]) if len(parts) == 2 else (None, line)
        if label and any(k in label for k in _ACCESSORY_LABELS):
            continue  # 辅料/袋里走 parse_accessory_text，不算面料里料
        comps = _components(body)
        if not comps:
            continue
        if numbered:
            index = int(numbered.group(1))
            name = {1: "面料", 2: "里料"}.get(index, f"部件{index}")
        elif label:
            name = label
        else:
            name = "里料" if sections and not has_lining else "面料"
        if name == "里料":
            has_lining = True
        fabric, lining = _split_at_hundred(comps) if name == "面料" else (comps, [])
        sections.append({"section": name, "components": fabric})
        if lining:
            sections.append({"section": "里料", "components": lining})
            has_lining = True
    return sections


def parse_accessory_text(text: str) -> str:
    """辅料/袋里只取名称（去重），如「牛皮、涤纶、棉」；比例留在证据里。"""
    names: list[str] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        line = _NUMBER_PREFIX.sub("", line)
        parts = _SECTION_SPLIT.split(line, maxsplit=1)
        if len(parts) != 2 or not any(k in parts[0] for k in _ACCESSORY_LABELS):
            continue
        body = parts[1]
        found = [n for _, n in _COMPONENT.findall(body)]
        if not found:
            plain = re.sub(r"[\s、,，;；]+", "", body)
            found = [plain] if plain else []
        for name in found:
            if name not in names:
                names.append(name)
    return "、".join(names)
