"""等运营在 Base 确认：python scripts/prep/cli/wait_confirm.py --batch-no <款式编码> [--timeout 540] [--interval 15] [--auto-confirm-after 10]

A 段最后一步：资料状态置「待确认」后轮询，直到运营在确认视图点「已确认」（next_step=done）。
--auto-confirm-after N：N 秒内没人处理就由本脚本把该批次的商品置「已确认」，直接进入 B 段（只建草稿，不发布）。
单次调用有时限（默认 9 分钟），超时返回 timeout，宿主再调一次即可。
返回 {next_step, waited_seconds, timeout, auto_confirmed, gaps}。
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cli._common import make_store, run  # noqa: E402
from cli.batch_status import status as batch_status  # noqa: E402


def auto_confirm(args, exec, products: list[dict]) -> None:
    store = make_store(args.base_token, exec)
    for p in products:
        if not p.get("confirmed"):
            store.set_product_flag(p["record_id"], "已确认", True)


def wait(args, exec) -> dict:
    started = time.time()
    inner = SimpleNamespace(base_token=args.base_token, batch_no=args.batch_no, mark_collected=False)

    def result(res, waited, timeout=False, auto_confirmed=False):
        return {"next_step": res["next_step"], "waited_seconds": waited, "timeout": timeout,
                "auto_confirmed": auto_confirmed, "gaps": res["gaps"]}

    while True:
        res = batch_status(inner, exec)
        waited = round(time.time() - started, 1)
        if res["next_step"] != "wait_confirm":
            return result(res, waited)
        if args.auto_confirm_after is not None and waited >= args.auto_confirm_after:
            auto_confirm(args, exec, res["products"])
            return result(batch_status(inner, exec), waited, auto_confirmed=True)
        if waited >= args.timeout:
            return result(res, waited, timeout=True)
        delay = args.interval
        if args.auto_confirm_after is not None:
            delay = min(delay, max(0.1, args.auto_confirm_after - waited))
        time.sleep(delay)


def main(argv: list[str] | None = None, exec=None) -> int:
    p = argparse.ArgumentParser(description="等待 Base 确认")
    p.add_argument("--base-token", help="可省：默认用 bootstrap 记下的 Base")
    p.add_argument("--batch-no", required=True, help="批次号 = 款式编码")
    p.add_argument("--timeout", type=int, default=540, help="单次最长等待秒数")
    p.add_argument("--interval", type=int, default=15, help="轮询间隔秒数")
    p.add_argument("--auto-confirm-after", type=int, default=None,
                   help="N 秒无操作后自动置已确认并进入 B 段；不传则一直等人工")
    args = p.parse_args(argv)
    return run(lambda: wait(args, exec))


if __name__ == "__main__":
    sys.exit(main())
