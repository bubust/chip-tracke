"""B224 凍住自動重開（2026-12-23 09:39 部署後整個程式凍住 20 分鐘以上，連 /healthz 都不回，盤中監測全停）

網站的 event loop 每 BEAT 秒報到一次；超過 LIMIT 秒沒報到（整個凍住、或 event loop 被卡死）
→ faulthandler 把每條執行緒卡在哪一行寫進 chip_data/freeze_trace.txt，然後結束程式，Fly 會自己重開。
faulthandler 的計時器是 C 執行緒，不用等 Python 的鎖，所以整個程式卡死也叫得動。"""
from __future__ import annotations

import asyncio
import faulthandler
import logging
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)
BEAT, LIMIT = 15, 240
TRACE = Path(__file__).parent / "chip_data" / "freeze_trace.txt"
_F = {"f": None}


def last_trace(path: Path = TRACE) -> str | None:
    """上次凍住的紀錄（時間＋前幾行）；沒有回 None"""
    try:
        t = path.read_text(encoding="utf-8", errors="replace").strip()
        return t[:4000] if "Timeout" in t else None
    except OSError:
        return None


def _arm(path: Path, limit: float) -> None:
    if _F["f"] is None:
        old = last_trace(path)
        if old:                                                       # 上次真的凍住過 → 留一份，不要被這次開機洗掉
            path.with_name("freeze_trace_last.txt").write_text(f"{datetime.fromtimestamp(path.stat().st_mtime):%Y-%m-%d %H:%M:%S}\n{old}", encoding="utf-8")
            log.warning("[watchdog] 上次是凍住後自動重開，紀錄在 freeze_trace_last.txt")
        _F["f"] = open(path, "w", encoding="utf-8")                  # noqa: SIM115  要一直開著給 faulthandler 寫
    faulthandler.dump_traceback_later(limit, exit=True, file=_F["f"])   # 重複呼叫＝重新計時


async def beat(path: Path = TRACE, every: float = BEAT, limit: float = LIMIT) -> None:
    try:
        while True:
            _arm(path, limit)
            await asyncio.sleep(every)
    finally:
        stop()


def stop() -> None:
    faulthandler.cancel_dump_traceback_later()
    if _F["f"]:
        _F["f"].close()
        _F["f"] = None
