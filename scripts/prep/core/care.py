"""主材质判定与养护图选取。"""
from core.ocr_adapter import keyword_in

_EXCLUDED = ("罗纹", "RIB", "里料", "LINING")
_SHELL = ("面料", "SHELL")


def _has(name: str, keys) -> bool:
    return any(keyword_in(name or "", k) for k in keys)


def main_material(sections: list) -> str | None:
    """面料段中占比最高的成分名；无命名面料段时取第一个未排除的段。"""
    valid = [s for s in sections or [] if not _has(s.get("section", ""), _EXCLUDED)]
    shell = [s for s in valid if _has(s.get("section", ""), _SHELL)]
    chosen = shell or valid[:1]
    best = None
    for sec in chosen[:1] if not shell else chosen:
        for c in sec.get("components", []):
            if best is None or c["percent"] > best["percent"]:
                best = c
    return best["name"] if best else None


def pick_care_images(material: str | None, care_map: dict) -> list[str]:
    if not material:
        return []
    for rule in care_map["rules"]:
        if any(k in material for k in rule["match"]):
            return [care_map["cover"], rule["image"]]
    return []
