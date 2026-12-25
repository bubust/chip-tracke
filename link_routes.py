"""
link_routes.py — 🔗 連動／處置股 API（PLAN-LINK）
- GET  /api/link/stock/{sid}：這檔的連動股（相關係數、同產業、股價比值、偏差率、誰領先、今天漲跌）
- GET  /api/link/movers：今天各產業「先發動」＋跟進候選（10 分鐘快取）
- GET  /api/disposal/today：處置中／今天出關／快被處置＋雙刀買點、回測成績（30 分鐘快取）
- GET  /api/link/research：研究結論（research/link/results/*_summary.json 的重點）
- POST /api/link/refresh：重算連動股（每天 18:00 掃描後排程也會跑）
研究（research/link）結論：跟進第二名、處置雙刀都沒有通過有效標準 → 依計畫不推 Telegram，只在網頁上顯示並標「回測沒有優勢」。
"""
from __future__ import annotations

import json
import os
import threading
import time

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

import disposal
import linkage

router = APIRouter()
HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "research", "link", "results")
_MOVERS = {"t": 0.0, "data": None}          # 舊名稱保留（相容）；實際快取在 _movers_swr()
_LOCK = threading.Lock()
_MSWR = None


def _movers_swr():
    """今天的連動領頭股：10 分鐘內有效，過期先回舊資料背景更新、存檔（PLAN-B77 E6：冷快取要 2～3 秒）"""
    global _MSWR
    if _MSWR is None:
        from pathlib import Path as _P
        from swr import SWR
        _MSWR = SWR("link_movers", 600, linkage.movers, persist=_P(HERE) / "chip_data" / "link_movers.json")
    return _MSWR                  # 重算連動股同時只跑一個（排程＋手動＋查不到時背景補算）


def _clean(o):
    from server import _sanitize_for_json   # server 啟動後才會呼叫
    return _sanitize_for_json(o)


def refresh_all():
    if not _LOCK.acquire(blocking=False):
        return {"busy": True}
    try:
        r = linkage.compute_all()
        _MOVERS["t"] = 0.0
        try:
            _movers_swr().refresh()          # 連動重算完，領頭股跟著重算（不留給下一個打開的人等）
        except Exception:
            pass
        try:
            disposal.today(force=True)
        except Exception:
            pass
        return r
    finally:
        _LOCK.release()


@router.get("/api/link/stock/{sid}")
def api_link_stock(sid: str):
    if not (sid.isdigit() and len(sid) == 4):
        raise HTTPException(400, "股票代號要 4 碼數字")
    p = linkage.peers_of(sid)
    if p is None:
        if not _LOCK.locked():
            threading.Thread(target=refresh_all, daemon=True).start()
        return {"stock_id": sid, "peers": [], "note": "連動資料計算中或這檔不在股票池（20 日均量 ≥ 500 張、股價 ≥ 10 元），稍後再試"}
    return JSONResponse(content=_clean({"stock_id": sid, **p}))


@router.get("/api/link/movers")
def api_link_movers():
    data = _movers_swr().get()
    return JSONResponse(content=_clean({"movers": data, "research": _research().get("follow")}))


@router.get("/api/disposal/today")
def api_disposal_today(force: int = 0):
    d = disposal.today(force=bool(force))
    days = (_research().get("disposal") or {}).get("relative_days")
    return JSONResponse(content=_clean({**d, "days": days, "record": _knife_record()}))


def _knife_record() -> dict:
    """處置股三把刀的回測成績（research/b247）：C 雙刀、B 多刀、A1／A2 空刀；now＝2021～現在、old＝2012～2020"""
    out = {}
    for k, f in (("now", "result.json"), ("old", "result_old.json")):
        try:
            with open(os.path.join(HERE, "research", "b247", "results", f), encoding="utf-8") as fh:
                q = json.load(fh)["rules"]
            out[k] = {x: {i: q[x].get(i) for i in ("n", "win", "avg", "worst", "hold", "ctl", "tag")} for x in ("C", "B", "A1", "A2")}
        except Exception:
            out[k] = {}
    return out


def _load(name):
    try:
        with open(os.path.join(RES, name), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _research() -> dict:
    """網站用的研究結論（research/link/results/link_conclusions.json；report_link.py 產生）"""
    return _load("link_conclusions.json") or {}


@router.get("/api/link/research")
def api_link_research():
    return JSONResponse(content=_clean(_research()))


@router.post("/api/link/refresh")
def api_link_refresh():
    threading.Thread(target=refresh_all, daemon=True).start()
    return {"started": True}
