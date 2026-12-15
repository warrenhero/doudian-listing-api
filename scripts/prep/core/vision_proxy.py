"""看图/OCR 用的上传副本：相机原片（6000×4000、10MB 级）直传多模态会超时，改传适度缩小的副本。

只读原件，副本写到调用方给的目录；原片仍用于 Base 附件与交付。
尺寸只在原片超过目标长边时缩小，不放大；体积超上限先降质量，不降尺寸。
"""
from __future__ import annotations

import hashlib
import os

# 用途 -> (长边px, 起始质量, 体积上限字节)。材质图/水洗标要看织纹与小字，给得更宽。
SPECS = {
    "主图": (1600, 85, 900_000),
    "细节图": (1600, 85, 900_000),
    "材质图": (2048, 88, 1_400_000),
    "水洗标": (2560, 90, 1_800_000),
}
LIMITS = {"主图": 2, "细节图": 2, "材质图": 2, "水洗标": 3}
VISION_MAX = 5
# 失败降档：长边乘系数；0 为默认
TIERS = (1.0, 0.75, 0.5)
MIN_QUALITY = 75
PASSTHROUGH_BYTES = 400_000  # 原片本身已很小且不超长边：不重编码，直接用原片


def select_inputs(images: dict[str, list[str]]) -> dict[str, list[str]]:
    """按用途取前 N 张（相对路径，保持文件夹内自然排序）：类目=主图首张，看图≤5。"""
    pick = {d: list(images.get(d) or [])[:n] for d, n in LIMITS.items()}
    if len(pick["主图"]) + len(pick["细节图"]) + len(pick["材质图"]) > VISION_MAX:
        pick["细节图"] = pick["细节图"][:1]  # 厚度靠材质图，先让出细节图名额
    vision = pick["主图"] + pick["细节图"] + pick["材质图"]
    return {"category": pick["主图"][:1], "washlabel": pick["水洗标"], "vision": vision}


def _sha12(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def _encode(img, quality: int, cap: int, dst: str) -> int:
    q = quality
    while True:
        img.save(dst, "JPEG", quality=q, optimize=True)
        size = os.path.getsize(dst)
        if size <= cap or q <= MIN_QUALITY:
            return size
        q = max(MIN_QUALITY, q - 5)


def build_proxy(src: str, out_dir: str, usage: str, tier: int = 0) -> dict:
    """生成一张副本。返回 {src, proxy, bytes, size:[w,h], cached, passthrough}。缺 Pillow 抛 ImportError。"""
    from PIL import Image, ImageOps

    edge, quality, cap = SPECS[usage]
    edge = int(edge * TIERS[tier])
    digest = _sha12(src)
    stem = os.path.splitext(os.path.basename(src))[0]
    dst = os.path.join(out_dir, f"{usage}_{stem}_{digest}_{edge}.jpg")

    if os.path.isfile(dst):
        with Image.open(dst) as im:
            return {"src": src, "proxy": dst, "bytes": os.path.getsize(dst),
                    "size": list(im.size), "cached": True, "passthrough": False}

    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)  # 先转正再量边，竖拍水洗标不会被错判
        if max(im.size) <= edge and os.path.getsize(src) <= PASSTHROUGH_BYTES \
                and src.lower().endswith((".jpg", ".jpeg")) and tier == 0:
            return {"src": src, "proxy": src, "bytes": os.path.getsize(src),
                    "size": list(im.size), "cached": False, "passthrough": True}
        if im.mode in ("RGBA", "LA", "P"):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            im = bg
        elif im.mode != "RGB":
            im = im.convert("RGB")
        if max(im.size) > edge:
            im.thumbnail((edge, edge), Image.LANCZOS)
        os.makedirs(out_dir, exist_ok=True)
        size = _encode(im, quality, cap, dst)  # 不写 EXIF，副本不带拍摄信息
        return {"src": src, "proxy": dst, "bytes": size, "size": list(im.size),
                "cached": False, "passthrough": False}
