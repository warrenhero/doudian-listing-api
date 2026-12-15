"""断点续跑：由当前状态推出下一步（纯函数，同一状态恒得同一步）。

2026-12-04 起取消独立的「待补录」阶段：缺项也直接进 wait_confirm，
运营在同一个确认视图里一次看完所有字段（缺失项就是状态=缺失的行）。
"""
from __future__ import annotations

STEPS = ("validate_folder", "run_vision", "mark_collected", "wait_confirm", "done")

# (步骤, 该商品是否仍停在此步)
_CHECKS = (
    # 看图只在"类目已定且有字段规则文件"时才需要（vision_required，缺省按需要）；做不了就当不适用
    ("run_vision", lambda p: p.get("vision_required", True) and not p.get("vision_done")),
    ("mark_collected", lambda p: not p.get("collected")),
    ("wait_confirm", lambda p: not p.get("confirmed")),
)


def next_step(products: list[dict]) -> str:
    """products 每项含 vision_required/vision_done/collected/gaps/confirmed；为空表示文件夹还没处理过。"""
    if not products:
        return "validate_folder"
    for step, pending in _CHECKS:
        if any(pending(p) for p in products):
            return step
    return "done"
