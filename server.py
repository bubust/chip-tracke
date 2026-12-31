"""
server.py — FastAPI 後端
資料來源：Yahoo Finance（同 tw-macd-scan，不受 TWSE 封鎖）
功能：觀察清單 / 策略篩選（全市場）/ 個股資料 / Telegram 推播
"""

import asyncio
import json
import os
import sqlite3
from dotenv import load_dotenv
load_dotenv()  # 本機從 .env 載入；Render 用 dashboard 環境變數
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional
import logging

log = logging.getLogger(__name__)   # B208 程式檢討：_deep_news 等幾處用到 log 卻沒定義（Google 新聞失敗時會整個出錯、不會換鉅亨）

import httpx
import uvicorn
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from warrant.router import router as warrant_router, init_warrant, start_warrant_scheduler, stop_warrant_scheduler
from regime.router import router as regime_router
from regime.db import init_db as regime_init_db
from regime.fetcher import fetch_all as regime_fetch_all, fetch_twse_margin, fetch_twse_foreign_spot, fetch_twse_market_breadth, fetch_taifex_foreign_futures, fetch_mi5mins, fill_mi5mins
from regime.factor import calculate_factors as regime_calc_factors, backfill_factors as regime_backfill_factors
from sector.router import router as sector_router
from sector.db import init_db as sector_init_db
from sector.universe import fetch_and_build_mapping as sector_build_mapping, is_initialized as sector_is_initialized
from positioning.router import router as positioning_router, _run_refresh as positioning_run_refresh
from positioning.db import init_db as init_positioning_db
from relationship.router import router as relationship_router
from relationship.db import init_db as init_relationship_db
from treasury.router import router as treasury_router
from treasury.db import init_db as init_treasury_db
from mna.router import router as mna_router
from discuss.router import router as discuss_router
from mna.db import init_db as init_mna_db
from cb.router import router as cb_router
from cb.db import init_db as init_cb_db

from chip_tracker_v2 import (
    DATA_DIR, DB_PATH,
    get_conn, init_db,
    load_stock_history, update_stocks,
    DEFAULT_WEIGHTS, DEFAULT_THRESHOLDS,
    get_weights, get_thresholds, save_params,
)
from scanner import STRATEGY_PARAMS_SCHEMA
import supabase_store as sb

BASE_DIR = Path(__file__).parent

import time as _time

_FINMIND_TOKEN = os.getenv("FINMIND_TOKEN", "").strip()  # 沒設＝用 FinMind 免費額度（較少）

def _safe_num(v):
    """將 NaN/Inf 轉 None，確保 JSON 序列化安全。"""
    try:
        import math as _m
        f = float(v)
        return None if (not _m.isfinite(f)) else round(f, 6)
    except Exception:
        return None


def _sanitize_for_json(obj):
    """遞迴清除所有不可 JSON 序列化的值，確保 JSONResponse 不會拋出。"""
    import math as _m
    if obj is None or isinstance(obj, bool):
        return obj
    if isinstance(obj, float):
        return None if not _m.isfinite(obj) else obj
    if isinstance(obj, int):
        return obj
    if isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        return {str(k): _sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_for_json(v) for v in obj]
    # numpy scalars、BaseException 等非標準型別：嘗試數值轉換，否則轉 None
    try:
        f = float(obj)
        return None if not _m.isfinite(f) else f
    except Exception:
        pass
    try:
        return int(obj)
    except Exception:
        pass
    return None  # 無法序列化 → 丟棄

async def _fetch_finmind_prices(stock_ids: list) -> dict:
    """FinMind TaiwanStockPrice 最終兜底，每次只查一支但並發。"""
    from datetime import date, timedelta
    start = (date.today() - timedelta(days=5)).strftime("%Y-%m-%d")
    result: dict = {}
    sem = asyncio.Semaphore(8)

    async def _one(sid):
        async with sem:
            try:
                async with httpx.AsyncClient(timeout=10, verify=False) as client:
                    r = await client.get(
                        "https://api.finmindtrade.com/api/v4/data",
                        params={"dataset": "TaiwanStockPrice", "data_id": sid,
                                "start_date": start, "token": _FINMIND_TOKEN},
                    )
                    rows = r.json().get("data", [])
                    if not rows:
                        return
                    rows.sort(key=lambda x: x.get("date", ""))
                    latest = rows[-1]
                    close = float(latest.get("close") or 0)
                    if close <= 0:
                        return
                    pct = None
                    if len(rows) >= 2:
                        prev = float(rows[-2].get("close") or 0)
                        pct = round((close - prev) / prev * 100, 2) if prev > 0 else None
                    result[sid] = {"close": round(close, 2), "change_pct": pct}
            except Exception:
                pass

    await asyncio.gather(*[_one(sid) for sid in stock_ids])
    return result

# ── 觀察清單即時現價快取（MIS）───────────────────────────────────────────────
# MIS z 欄位：每次成交後更新，無新成交時回傳 "-"
# _STOCK_PRICE_CACHE：記住每支股票上次查到的真實 z 值，避免 z="-" 時 fallback 到昨收(y)
_PRICE_ALL: dict = {}           # 相容舊呼叫點用（實際未使用）
_PRICE_ALL_TS: float = 0.0
_PRICE_ALL_TTL: float = 20.0
_STOCK_PRICE_CACHE: dict = {}   # {stock_id: {"close": float, "change_pct": float}}

def _sf_price(s) -> "float | None":
    try:
        v = str(s).replace(",", "").strip()
        return float(v) if v and v not in ("-", "--", "N/A", "+", "-", "除", "X", "") else None
    except Exception:
        return None


_RT_HDRS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"}
_CNYES_URL = "https://ws.api.cnyes.com/ws/api/v1/quote/quotes/"


def _tw_date_of(ts) -> "str | None":
    """epoch 秒或 ISO 時間 → 台灣日期 YYYYMMDD"""
    try:
        if isinstance(ts, (int, float)):
            dt = datetime.fromtimestamp(float(ts), timezone(timedelta(hours=8)))
        else:
            dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=8)))
        return dt.strftime("%Y%m%d")
    except Exception:
        return None


def _rt_entry(price, prev, pct=None, **bar) -> "dict | None":
    """一筆即時報價 → {close, change_pct, date, open, high, low, volume}（開高低量只有鉅亨有）"""
    price, prev = _sf_price(price), _sf_price(prev)
    if price is None or price <= 0:
        return None
    if pct is None and prev:
        pct = (price - prev) / prev * 100
    out = {"close": round(price, 2), "change_pct": round(float(pct), 2) if pct is not None else None}
    for k, v in bar.items():
        out[k] = v if k == "date" else _sf_price(v)
    return out


def _parse_cnyes(x: dict):
    """鉅亨一筆：6 成交價、21 昨收、56 漲跌幅 %、19 開、12 高、13 低、200013 成交量（張）、200007 時間、200010 代號"""
    key = str(x.get("0") or "").split(":")          # "TWS:2449:STOCK"
    sid = str(x.get("200010") or (key[1] if len(key) >= 2 else ""))
    return sid, _rt_entry(x.get("6"), x.get("21"), _sf_price(x.get("56")), date=_tw_date_of(x.get("200007")),
                          open=x.get("19"), high=x.get("12"), low=x.get("13"), volume=x.get("200013"))


_RT_ONE: dict = {}    # {sid: (時間, 報價)}：K 線、關鍵價位、深度分析同一檔幾秒內只問一次


def _rt_quote_sync(sid: str) -> "dict | None":
    """單一檔即時報價（K 線圖、關鍵價位補今天那根用），快取 5 秒"""
    import time as _t
    hit = _RT_ONE.get(sid)
    if hit and _t.time() - hit[0] < 5:
        return hit[1]
    q = _rt_quote_fetch(sid)
    if q:
        _RT_ONE[sid] = (_t.time(), q)
    return q


def _rt_quote_fetch(sid: str) -> "dict | None":
    try:
        r = httpx.get(_CNYES_URL + f"TWS:{sid}:STOCK", headers=_RT_HDRS, timeout=6)
        for x in (r.json().get("data") or []):
            got, q = _parse_cnyes(x)
            if got == sid:
                return q
    except Exception as e:
        print(f"[RT] 鉅亨 {sid} 失敗: {e}")
    return None


async def _fetch_rt_quotes(stock_ids: list, mkt_map: dict) -> dict:
    """觀察清單現價（跟看盤軟體一樣的最後成交價）：鉅亨 → Yahoo奇摩股市 補缺的。
    MIS 的 z（成交價）現在幾乎都是 "-"，舊做法只能拿幾分鐘前的快取；Yahoo Finance 又常回昨收（2026-10-08 實測）。
    兩個來源從 Fly 東京都抓得到。回傳 {sid: {"close", "change_pct", "date", ...}}，抓不到的不放（呼叫端走舊的備援）"""
    out: dict = {}
    if not stock_ids:
        return out
    async with httpx.AsyncClient(timeout=8, headers=_RT_HDRS, follow_redirects=True) as c:
        # ── 1. 鉅亨：一次一批 ──
        for i in range(0, len(stock_ids), 40):
            chunk = stock_ids[i:i + 40]
            try:
                r = await c.get(_CNYES_URL + ",".join(f"TWS:{s}:STOCK" for s in chunk))
                for x in (r.json().get("data") or []):
                    sid, q = _parse_cnyes(x)
                    if sid in chunk and q:
                        out[sid] = q
            except Exception as e:
                print(f"[RT] 鉅亨失敗: {e}")
        # ── 2. Yahoo奇摩股市：鉅亨沒給的 ──
        miss = [s for s in stock_ids if s not in out]
        for i in range(0, len(miss), 20):
            chunk = miss[i:i + 20]
            syms = ",".join(f"{s}.{'TWO' if mkt_map.get(s) == 'tpex' else 'TW'}" for s in chunk)
            try:
                r = await c.get(f"https://tw.stock.yahoo.com/_td-stock/api/resource/StockServices.stockList;fields=avgPrice;symbols={syms}")
                for x in (r.json() or []):
                    if not isinstance(x, dict):
                        continue
                    sid = str(x.get("symbol", "")).split(".")[0]      # 上市上櫃後綴給錯它也會自己更正
                    price = _sf_price((x.get("price") or {}).get("raw"))
                    chg = _sf_price((x.get("change") or {}).get("raw"))
                    if sid in chunk and price is not None:
                        q = _rt_entry(price, price - chg if chg is not None else None,
                                      _sf_price(str(x.get("changePercent") or "").rstrip("%")),
                                      date=_tw_date_of(x.get("regularMarketTime")))
                        if q:
                            out[sid] = q
            except Exception as e:
                print(f"[RT] Yahoo奇摩失敗: {e}")
    return out


_BB_BASE: dict = {}   # {sid: (讀取時間, 報價日, 報價日之前最後 19 根收盤)}


def _bb_live(sid: str, price, qdate: "str | None") -> "float | None":
    """BB 位置（上軌 +10／中軌 0／下軌 −10；20 日、2 倍標準差）＝K 線圖同一份日 K（price_daily）報價日之前 19 根＋現價。
    觀察清單 BB 位置、股價欄、K 線圖今天那根用同一個價格，才不會清單說超上軌、圖上卻貼著上軌"""
    import time as _t
    price = _sf_price(price)
    if price is None or not qdate:
        return None
    hit = _BB_BASE.get(sid)
    if not hit or hit[1] != qdate or _t.time() - hit[0] > 600:
        try:
            from price_cache import get_stock_ohlcv
            df = get_stock_ohlcv(sid, days=80)
            closes = [float(c) for d, c in zip(df["date"], df["close"]) if str(d) < qdate and c == c][-50:]   # 月斜率走勢要 50 根
        except Exception:
            closes = []
        hit = (_t.time(), qdate, closes)
        _BB_BASE[sid] = hit
    if len(hit[2]) < 19:
        return None
    arr = hit[2][-19:] + [price]
    m = sum(arr) / 20
    sd = (sum((v - m) ** 2 for v in arr) / 20) ** 0.5
    return round((price - m) / (2 * sd) * 10, 1) if sd > 0 else None


def _mslope_live(sid: str, price, qdate: "str | None") -> "dict | None":
    """月線斜率（B71）：報價日前 50 根＋現價 → deep_patterns.mslope_info（今天斜率、分級、連續天數、近 30 天月線）
    今天月線＝前 19 根＋現價、昨天月線＝前 20 根（跟 _bb_live 共用快取）"""
    from deep_patterns import mslope_info
    price = _sf_price(price)
    if price is None or not qdate:
        return None
    _bb_live(sid, price, qdate)                  # 確保 _BB_BASE 有這檔、這個報價日
    hit = _BB_BASE.get(sid)
    if not hit or hit[1] != qdate or len(hit[2]) < 20:
        return None
    return mslope_info(hit[2] + [price])


def _append_live_bar(sid: str, df):
    """日 K 補上今天這根：盤中、收盤後到晚上掃描前 price_daily 都還沒有今天 → 圖上看不到今天（看盤軟體看得到）"""
    import pandas as pd
    if df is None or df.empty:
        return df
    q = _rt_quote_sync(sid)
    if not q or not q.get("date") or None in (q.get("open"), q.get("high"), q.get("low")):
        return df
    if q["date"] <= str(df.iloc[-1]["date"]):
        return df
    row = {"date": q["date"], "open": q["open"], "high": q["high"], "low": q["low"],
           "close": q["close"], "volume": q.get("volume") or 0}
    return pd.concat([df, pd.DataFrame([row])], ignore_index=True)


async def _fetch_mis_prices(stock_ids: list, mkt_map: dict) -> dict:
    """
    TWSE MIS 即時報價（盤中每筆成交更新）。
    先 GET index.jsp 建立 session cookie，再查 getStockInfo.jsp → z 欄位才會有真實成交價。
    TSE → tse_XXXX.tw；OTC → otc_XXXX.tw
    z（成交價）有值 → 顯示真實漲跌；z="-" → 顯示昨收 y + change_pct=None（前端顯示 --）
    """
    if not stock_ids:
        return {}
    parts = []
    for sid in stock_ids:
        prefix = "otc" if mkt_map.get(sid) == "tpex" else "tse"
        parts.append(f"{prefix}_{sid}.tw")

    MIS_BASE = "https://mis.twse.com.tw"
    UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"

    # 一批最多 30 支，單一 client 先建立 session 再查詢
    BATCH = 30
    batches = [parts[i:i+BATCH] for i in range(0, len(parts), BATCH)]
    all_items = []

    async with httpx.AsyncClient(
        timeout=15, follow_redirects=True, verify=False,
        headers={
            "User-Agent": UA,
            "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    ) as client:
        # ── Step 1: 建立 session（取得 JSESSIONID cookie）────────────────
        try:
            await client.get(f"{MIS_BASE}/stock/index.jsp", timeout=10)
        except Exception as e:
            print(f"[MIS] index.jsp session 建立失敗（繼續嘗試）: {e}")

        # ── Step 2: 批次查詢 ─────────────────────────────────────────────
        for batch in batches:
            try:
                r = await client.get(
                    f"{MIS_BASE}/stock/api/getStockInfo.jsp",
                    headers={
                        "Accept":           "application/json, text/javascript, */*; q=0.01",
                        "Referer":          f"{MIS_BASE}/stock/index.jsp",
                        "X-Requested-With": "XMLHttpRequest",
                    },
                    params={
                        "ex_ch": "|".join(batch),
                        "json":  "1",
                        "delay": "0",
                        "_":     str(int(_time.time() * 1000)),
                    },
                )
                r.raise_for_status()
                all_items.extend(r.json().get("msgArray", []))
            except Exception as e:
                print(f"[MIS] batch 查詢失敗: {e}")
    items = all_items
    print(f"[MIS] 回傳 {len(items)} 筆")

    result = {}
    z_ok = 0
    for item in items:
        sid = item.get("c", "")
        if not sid:
            continue
        z = _sf_price(item.get("z"))
        y = _sf_price(item.get("y"))
        if z is not None and y and y > 0:
            # z 有真實成交價：更新 cache 並回傳
            pct = round((z - y) / y * 100, 2)
            entry = {"close": round(z, 2), "change_pct": pct}
            _STOCK_PRICE_CACHE[sid] = entry
            result[sid] = entry
            z_ok += 1
        elif sid in _STOCK_PRICE_CACHE:
            # z="-"（本次無新成交）：用上次 cache 的真實成交價
            result[sid] = _STOCK_PRICE_CACHE[sid]
        elif y is not None:
            # 從未抓到成交價：顯示昨收，change_pct=None（前端顯示 --）
            result[sid] = {"close": round(y, 2), "change_pct": None}
    print(f"[MIS] parsed={len(result)} 支，即時z={z_ok} 支，cache命中={len(result)-z_ok} 支")
    return result


async def _fetch_all_prices() -> dict:
    """為相容其他呼叫點保留，實際上回傳空 dict（watchlist 端點改用 _fetch_mis_prices）"""
    return _PRICE_ALL


def _is_tw_trading_hours() -> bool:
    """台股交易時間判斷：週一到五 09:00~13:35（台灣時間 UTC+8）"""
    tw_tz = timezone(timedelta(hours=8))
    now = datetime.now(tw_tz)
    if now.weekday() >= 5:  # 週六日
        return False
    mins = now.hour * 60 + now.minute
    return 540 <= mins <= 815  # 09:00 ~ 13:35


# ════════════════════════════════════════════════════════════════════════════
# 18:00 全市場掃描＋全系統更新、重開機補跑、預熱（PLAN-B77 B2／E5）
# ════════════════════════════════════════════════════════════════════════════
CATCHUP_FILE = DATA_DIR / "catchup.json"
CATCHUP_MAX = 2            # 每個掃描日最多補 2 次（防重開迴圈）


def need_scan_catchup(now: datetime, finished_at, attempts: int = 0):
    """重開機後要不要補 18:00 掃描 → (要不要, 應有掃描日 'YYYY-MM-DD' 或 None)
    平日 18:00 之後 → 今天；隔天 08:00 前 → 前一個平日；其他時間不補。
    掃描完成時間早於「應有掃描日 17:30」＝那天晚上的掃描沒跑完。"""
    d = now.date()
    if d.weekday() < 5 and now.hour >= 18:
        day = d
    elif now.hour < 8:
        day = d - timedelta(days=1)
        while day.weekday() >= 5:
            day -= timedelta(days=1)
    else:
        return False, None
    key = day.isoformat()
    if attempts >= CATCHUP_MAX:
        return False, key
    try:
        fin = datetime.fromisoformat(str(finished_at)) if finished_at else None
        if fin is not None and fin.tzinfo is not None:
            fin = fin.replace(tzinfo=None)
    except ValueError:
        fin = None
    if fin is not None and fin >= datetime(day.year, day.month, day.day, 17, 30):
        return False, key
    return True, key


def _scan_step1():
    """18:00 Step 1：全市場策略掃描（等待完成）＋研究候選／連動／大跌／講義推播"""
    import asyncio as _aio, logging as _lg
    from yahoo_price import get_scan_status, run_market_scan
    lg = _lg.getLogger(__name__)
    try:
        if not get_scan_status()["running"]:
            params = _load_strategy_params()
            lg.info("[scan_scheduler] Step 1: 全市場策略掃描啟動")
            async def _update_then_scan():
                # 先寫入今日官方收盤（rwd/TPEX），掃描可直接命中快取，少打 Yahoo
                try:
                    from price_cache import update_price_cache, init_price_db
                    init_price_db()
                    await update_price_cache(local_mode=False)
                except Exception as _pu_e:
                    lg.warning(f"[scan_scheduler] price update 失敗（繼續掃描）: {_pu_e}")
                await run_market_scan(strategy_params=params)
            _aio.run(_update_then_scan())
            lg.info("[scan_scheduler] Step 1 完成")
            # 全市場排行（PLAN-B82 A1）：再補一次最近 3 天三大法人（掃描裡籌碼步驟抓過的日期會跳過，幾秒）
            try:
                import chip_course as _cc
                _ri = _cc.refresh_inst(3)
                lg.info(f"[scan_scheduler] 三大法人 {_ri.get('fetched', '')} {'；'.join(_ri.get('messages') or [])}")
            except Exception as _ie:
                lg.warning(f"[scan_scheduler] 三大法人補抓失敗: {_ie}")
            # 🔬 研究候選（PLAN-BEST）：今天的訊號、持有中的出場（同一天只推一次）
            try:
                from best_routes import push_best_signals, push_best_exits
                lg.info(f"[best] 訊號推播 {push_best_signals()}；出場推播 {len(push_best_exits())} 則")
            except Exception as _be:
                lg.warning(f"[best] 推播失敗: {_be}")
            # 🔗 連動股重算＋處置股清單更新（PLAN-LINK）
            try:
                from link_routes import refresh_all as _link_refresh
                lg.info(f"[link] 連動股 {_link_refresh()}")
            except Exception as _le:
                lg.warning(f"[link] 更新失敗: {_le}")
            # 📉 大跌買點：深跌條件第一次成立 → Telegram（同一波只推一次）
            try:
                from crash_routes import push_crash
                lg.info(f"[crash] {push_crash()}")
            except Exception as _ce:
                lg.warning(f"[crash] 推播失敗: {_ce}")
            # 📋 講義訊號（PLAN-COURSE）：出貨日、族群大跌、當沖名單、漲停候選、大盤出貨日
            try:
                import course_live as _cl
                lg.info(f"[course] {_cl.nightly()}")
            except Exception as _cle:
                lg.warning(f"[course] 失敗: {_cle}")
        else:
            lg.info("[scan_scheduler] 掃描進行中，跳過 Step 1")
    except Exception as _e1:
        lg.error(f"[scan_scheduler] Step 1 例外（繼續執行 Step 2）: {_e1}")


def _scan_daily_sync(resume_refresh: bool = False):
    """18:00 那一套：Step 1 掃描＋推播 → Step 2 全系統更新 → 預熱；整套在 jobs.heavy 裡（同一時間只跑一個重工作）"""
    import logging as _lg
    import jobs as _jobs
    lg = _lg.getLogger(__name__)
    try:
        with _jobs.heavy("scan_1800"):
            _scan_step1()
            _jobs.release_memory()
            # Step 2: 全系統更新（watchlist/regime/tdcc/positioning/sector/warrant/各分頁）
            try:
                if not _refresh_all_status["running"]:
                    lg.info("[scan_scheduler] Step 2: 全系統更新啟動" + ("（接著上次中斷的）" if resume_refresh else ""))
                    _do_system_refresh(resume=resume_refresh)
                    lg.info("[scan_scheduler] Step 2 完成")
                else:
                    lg.info("[scan_scheduler] 全系統更新進行中，跳過 Step 2")
            except Exception as _e2:
                lg.error(f"[scan_scheduler] Step 2 例外: {_e2}")
    except _jobs.QueueTimeout:
        lg.warning("[scan_scheduler] 排隊超過 60 分鐘，這次沒跑")
        return
    _prewarm()


def _startup_catchup():
    """重開機補跑（PLAN-B77 B1／B2，同一條執行緒，審查 Gemini F1）：
    要補 18:00 掃描 → 等 180 秒（第 2 次 600 秒）跑掃描＋全系統更新（6 小時內中斷就接著跑）；
    不用補掃描、只有全系統更新中斷 → 等 120 秒接著跑；最後預熱。"""
    import logging as _lg, time as _t
    import jobs as _jobs
    from yahoo_price import get_scan_status
    lg = _lg.getLogger(__name__)
    try:
        cu = _jobs.read_json(CATCHUP_FILE, {})
        if not isinstance(cu, dict):
            cu = {}
        now = datetime.now()
        _, key = need_scan_catchup(now, None, 0)
        attempts = int(cu.get(key, 0)) if key else 0
        need, key = need_scan_catchup(now, get_scan_status().get("finished_at"), attempts)
        resume = _refresh_recent_interrupted(now)
        if need:
            delay = 180 if attempts == 0 else 600
            if resume:
                _refresh_all_status["resume_at"] = (now + timedelta(seconds=delay)).isoformat(timespec="seconds")
            lg.info(f"[catchup] {key} 晚上的掃描沒跑完，{delay} 秒後補跑（第 {attempts + 1} 次）")
            _t.sleep(delay)
            need2, _ = need_scan_catchup(datetime.now(), get_scan_status().get("finished_at"), attempts)
            if need2 and not get_scan_status().get("running"):
                cu = {k: v for k, v in cu.items() if k >= (now.date() - timedelta(days=10)).isoformat()}
                cu[key] = attempts + 1
                _jobs.write_json_atomic(CATCHUP_FILE, cu)
                _jobs.event("catchup", what="scan_1800", day=key, attempt=attempts + 1)
                _refresh_all_status["catchup"] = "scan_1800"      # 網頁顯示「先補今天的掃描，跑完接著跑」（不是倒數 0 秒）
                try:
                    _scan_daily_sync(resume_refresh=_refresh_recent_interrupted())
                finally:
                    _refresh_all_status["catchup"] = None
                return
        if _refresh_recent_interrupted() and not _refresh_all_status["running"]:
            _refresh_all_status["resume_at"] = (datetime.now() + timedelta(seconds=120)).isoformat(timespec="seconds")
            _save_refresh_status()
            lg.info("[catchup] 全系統更新上次跑到一半，120 秒後接著跑")
            _t.sleep(120)
            if _refresh_recent_interrupted() and not _refresh_all_status["running"]:
                _jobs.event("catchup", what="refresh_all")
                _do_system_refresh(resume=True)
        else:
            _t.sleep(60)
        _prewarm()
    except Exception as e:      # noqa: BLE001
        lg.warning(f"[catchup] 失敗：{e}")
    finally:
        _refresh_all_status["resume_at"] = None


def _sched_heavy(name: str, fn, *a, skip_if_recent: bool = False, **kw):
    """排程版重工作：排隊（jobs.heavy）；skip_if_recent＝全系統更新 90 分鐘內剛成功做過同一項就跳過（PLAN-B77 A4）"""
    import logging as _lg
    import jobs as _jobs
    if skip_if_recent and _jobs.recently_ok(name):
        _jobs.event("skip", name=name, reason="全系統更新 90 分鐘內剛做過")
        return None
    try:
        return _jobs.run_heavy(name, fn, *a, **kw)
    except Exception as e:      # noqa: BLE001
        _lg.getLogger(__name__).warning(f"[sched] {name} 失敗：{e}")
        return None


def _prewarm():
    """預熱（PLAN-B77 E5）：重開 60 秒後、18:00 那套跑完後，依序（不並行）把常用的慢頁算好"""
    import logging as _lg, asyncio as _aio
    lg = _lg.getLogger(__name__)
    def _ind():
        # 自己的 event loop：不能碰 _IDX_LOCK（asyncio.Lock 會綁到第一個用到它的 loop，之後網站的 loop 用就出錯）
        import time as _t
        d = _aio.run(_indices_fetch())
        if any((v or {}).get("price") is not None for v in d.values()):
            _IDX.update(t=_t.time(), data=d)
    def _disp():
        import disposal
        disposal.today()
    def _cb():
        from cb.router import _rebuild_cache
        _rebuild_cache()
    def _movers():
        from link_routes import _movers_swr
        _movers_swr().get()
    def _wave(sym):
        from wave import service as _ws
        _ws.snapshot(sym=sym)
    def _opt():
        import opt_flags                       # PLAN-B82：重開機後記憶體裡的掃描結果補上 ⭐ 優化研究條件（不重掃）
        lg.info(f"[prewarm] 優化研究標註 {opt_flags.annotate_current()}")
    def _near():
        import quality                         # B243：剛上線時舊的掃描結果沒有「離一年高點」→ 補上，新選股法不用等下一次掃描
        lg.info(f"[prewarm] 離一年高點 {quality.fill_near_high()}")
    for name, fn in (("優化研究標註", _opt), ("離一年高點", _near), ("指數", _ind), ("處置股", _disp), ("可轉債清單", _cb), ("連動", _movers),
                     ("大盤解析加權", lambda: _wave("TWII")), ("大盤解析台指期", lambda: _wave("TX"))):
        try:
            fn()
        except Exception as e:      # noqa: BLE001
            lg.warning(f"[prewarm] {name}：{e}")


# ── price_cache warmup 狀態（供前端顯示） ────────────────────────────────────
# phase: "init" | "supabase" | "finmind" | "ready"
_warmup_status: dict = {"phase": "init", "days": 0}


# ════════════════════════════════════════════════════════════════════════════
# App 初始化
# ════════════════════════════════════════════════════════════════════════════

_scan_sched = None   # B208 程式檢討：原本只在 lifespan 裡面，/api/scheduler/status 永遠讀不到


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _scan_sched
    try:
        import jobs as _jobs_boot
        _boot = _jobs_boot.on_boot()       # PLAN-B77 D3：開機紀錄、清 chip_data/tmp、找出上次跑到一半的工作
        if _boot.get("interrupted"):
            print(f"[startup] 上次重開時正在跑：{_boot['interrupted']}")
    except Exception as _jb_e:
        print(f"[startup] 開機紀錄失敗：{_jb_e}")
    init_db()
    init_warrant()
    regime_init_db()
    sector_init_db()
    init_positioning_db()
    init_relationship_db()
    init_treasury_db()
    init_mna_db()
    init_cb_db()
    try:
        wave_startup()     # 🌊 大盤解析（PLAN-B74）：建表＋沒有歷史就背景回補
    except Exception as _we:
        print(f"[startup] 大盤解析初始化失敗：{_we}")
    start_warrant_scheduler()
    # 從 Supabase 恢復 watchlist 到本地 SQLite（Render 重啟後 SQLite 為空）
    try:
        _sb_wl = sb.wl_list()
        if _sb_wl:
            _wl_conn = get_conn()
            for _r in _sb_wl:
                _wl_conn.execute(
                    "INSERT OR IGNORE INTO watchlist (stock_id, name, added_at, note) VALUES (?,?,?,?)",
                    (_r["stock_id"], _r.get("name",""), _r.get("added_at",""), _r.get("note",""))
                )
            _wl_conn.commit()
            _wl_conn.close()
            print(f"[startup] 從 Supabase 恢復 {len(_sb_wl)} 筆觀察清單")
    except Exception as _wl_e:
        print(f"[startup] 觀察清單恢復失敗：{_wl_e}")
    # 從 Supabase 載入最新掃描結果（若本地 JSON 為空）
    try:
        from yahoo_price import _scan_status, _load_scan_cache
        if not _scan_status.get("results"):
            import supabase_store as _sb2
            import json as _json2
            _sb_raw = _sb2.kv_get("scan_latest")
            if _sb_raw:
                _sb_data = _json2.loads(_sb_raw)
                _scan_status["results"] = _sb_data.get("results", {})
                _scan_status["finished_at"] = _sb_data.get("scanned_at")
                print(f"[startup] 從 Supabase 載入掃描結果，scanned_at={_sb_data.get('scanned_at')}")
    except Exception as _e:
        print(f"[startup] 載入 Supabase 掃描結果失敗：{_e}")
    # 若 regime.db 無資料，背景啟動初始更新
    import threading
    from regime.db import db as _rdb
    with _rdb() as _c:
        _cnt = _c.execute("SELECT COUNT(*) FROM market_daily").fetchone()[0]
    if _cnt == 0:
        def _regime_init():
            try:
                regime_fetch_all(days=90)
                fetch_twse_margin()
                fetch_twse_foreign_spot()
                fetch_twse_market_breadth(lookback=90)
                fetch_taifex_foreign_futures()
                fetch_mi5mins()
                regime_calc_factors()
                regime_backfill_factors(days=120)
            except Exception as _e:
                import logging; logging.getLogger(__name__).error(f"[regime_init] {_e}")
        threading.Thread(target=_regime_init, daemon=True).start()
    else:
        # 已有資料：補算缺失系列後再補算歷史因子
        def _regime_backfill():
            try:
                import logging as _log
                _lg = _log.getLogger(__name__)
                with _rdb() as _c2:
                    has_breadth  = _c2.execute(
                        "SELECT 1 FROM market_daily WHERE series='BREADTH_50MA' LIMIT 1"
                    ).fetchone()
                    has_futures  = _c2.execute(
                        "SELECT 1 FROM market_daily WHERE series='FOREIGN_FUTURES_NET' LIMIT 1"
                    ).fetchone()
                    has_oh       = _c2.execute(
                        "SELECT 1 FROM market_daily WHERE series='OVERHEATING_INDEX' LIMIT 1"
                    ).fetchone()
                if not has_breadth:
                    _lg.info("[regime_backfill] BREADTH_50MA 缺失，重新抓取廣度資料")
                    fetch_twse_market_breadth(lookback=90)
                if not has_futures:
                    _lg.info("[regime_backfill] FOREIGN_FUTURES_NET 缺失，重新抓取期貨資料")
                    fetch_taifex_foreign_futures()
                # B140：過熱／恐慌刪掉週末標錯的、補缺的日子、重抓跟前一天一模一樣的（近 60 天）
                _lg.info(f"[regime_backfill] 過熱／恐慌：{fill_mi5mins(days=60)}")
                # 融資餘額 < 20 天（Leverage 算不出來）、上櫃指數 < 20 天（舊版 Yahoo 代號錯）→ 回補
                with _rdb() as _c3:
                    _n_margin = _c3.execute("SELECT COUNT(*) FROM market_daily WHERE series='MARGIN_BALANCE'").fetchone()[0]
                    _n_otc = _c3.execute("SELECT COUNT(*) FROM market_daily WHERE series='OTC'").fetchone()[0]
                if _n_otc < 20:
                    _lg.info(f"[regime_backfill] OTC 只有 {_n_otc} 天，重抓指數")
                    regime_fetch_all(days=90)
                if _n_margin < 20:
                    from regime.fetcher import fetch_twse_margin_history
                    _lg.info(f"[regime_backfill] 融資餘額只有 {_n_margin} 天，回補歷史")
                    fetch_twse_margin_history(days=60)
                regime_backfill_factors(days=120)
                # 每次啟動重算近 60 天（很輕）：公式更新或資料補齊後，舊的 Leverage=50 / Divergence=0 佔位值會被覆蓋
                from regime.factor import recalc_recent_factors
                recalc_recent_factors(days=60)
            except Exception as _e:
                import logging; logging.getLogger(__name__).error(f"[regime_backfill] {_e}")
        threading.Thread(target=_regime_backfill, daemon=True).start()
    # 若 sector_master 為空，背景初始化產業對照表
    if not sector_is_initialized():
        def _sector_init():
            try:
                sector_build_mapping()
            except Exception as _e:
                import logging; logging.getLogger(__name__).error(f"[sector_init] {_e}")
        threading.Thread(target=_sector_init, daemon=True).start()
    else:
        # sector_master 已有資料，但若 sector_daily 是空的 → 自動觸發計算
        def _sector_auto_calc():
            try:
                from sector.db import db as _sdb
                with _sdb() as _sc:
                    cnt = _sc.execute("SELECT COUNT(*) FROM sector_daily").fetchone()[0]
                if cnt == 0:
                    import logging; logging.getLogger(__name__).info("[sector] sector_daily 空，自動觸發計算...")
                    from sector.prices import backfill, update_prices
                    from sector.engine import run_sector_engine
                    update_prices()
                    backfill(days=130)
                    run_sector_engine(days_back=60)
            except Exception as _e:
                import logging; logging.getLogger(__name__).error(f"[sector_auto_calc] {_e}")
        threading.Thread(target=_sector_auto_calc, daemon=True).start()
    # 若 relationship.db 無資料、資料過時、或 events=0，背景啟動初始更新
    try:
        from relationship.db import get_conn as _rel_conn
        _rel_c = _rel_conn()
        _rel_row = _rel_c.execute("SELECT COUNT(*) as cnt, MAX(observation_date) as latest FROM market_daily").fetchone()
        _rel_cnt = _rel_row["cnt"] if _rel_row else 0
        _rel_latest = _rel_row["latest"] if _rel_row else None
        _rel_events = _rel_c.execute("SELECT COUNT(*) FROM market_events").fetchone()[0]
        _rel_c.close()
        from datetime import date as _date_cls, timedelta as _td_cls
        _rel_stale = (_rel_latest is None) or (str(_rel_latest) < str((_date_cls.today() - _td_cls(days=2)).isoformat()))
        if _rel_cnt == 0 or _rel_stale or _rel_events == 0:
            def _relationship_init():
                try:
                    from relationship.router import _run_refresh as _rel_refresh
                    import logging; logging.getLogger(__name__).info(f"[relationship] 觸發更新（rows={_rel_cnt}, stale={_rel_stale}, events={_rel_events}）")
                    _rel_refresh(days=400)
                except Exception as _e:
                    import logging; logging.getLogger(__name__).error(f"[relationship_init] {_e}")
            threading.Thread(target=_relationship_init, daemon=True).start()
    except Exception as _rel_e:
        import logging; logging.getLogger(__name__).warning(f"[relationship_check] {_rel_e}")
    # 啟動 relationship 排程（每個交易日 17:00 自動更新，days=30 確保近期事件都產生）
    try:
        from apscheduler.schedulers.background import BackgroundScheduler as _RelSched
        import pytz as _pytz
        _rel_scheduler = _RelSched(timezone=_pytz.timezone("Asia/Taipei"))
        _rel_scheduler.add_job(
            lambda: _sched_heavy("relationship", __import__('relationship.router', fromlist=['_run_refresh'])._run_refresh, days=30, skip_if_recent=True),
            "cron", day_of_week="mon-fri", hour=17, minute=0,
            id="relationship_daily", replace_existing=True,
        )
        _rel_scheduler.start()
    except Exception as _rel_sch_e:
        import logging; logging.getLogger(__name__).warning(f"[relationship_scheduler] {_rel_sch_e}")
    # 庫藏股：資料表空的話先回補 3 年；之後每個交易日 18:40 從 MOPS 更新近 180 天（含期滿後申報的執行結果）
    try:
        from treasury.router import run_refresh as _tb_refresh
        from treasury.db import get_status as _tb_status
        if not _tb_status().get("rows"):
            threading.Thread(target=_tb_refresh, kwargs={"days": 1095}, daemon=True,
                             name="treasury-init").start()
        from apscheduler.schedulers.background import BackgroundScheduler as _TbSched
        from zoneinfo import ZoneInfo as _TbZone
        _tb_scheduler = _TbSched(timezone=_TbZone("Asia/Taipei"))
        _tb_scheduler.add_job(lambda: _sched_heavy("treasury", _tb_refresh, days=180, skip_if_recent=True), "cron", day_of_week="mon-fri",
                              hour=18, minute=40, id="treasury_daily", replace_existing=True)
        _tb_scheduler.start()
    except Exception as _tb_e:
        import logging; logging.getLogger(__name__).warning(f"[treasury_scheduler] {_tb_e}")
    # 收購併購：資料表空的話回補近 30 個交易日重大訊息；之後每個交易日 18:50 更新近 5 天
    try:
        from mna.router import run_refresh as _mna_refresh
        from mna.db import get_status as _mna_status
        if not _mna_status().get("rows"):
            threading.Thread(target=_mna_refresh, kwargs={"days": 30}, daemon=True, name="mna-init").start()
        from apscheduler.schedulers.background import BackgroundScheduler as _MnaSched
        from zoneinfo import ZoneInfo as _MnaZone
        _mna_scheduler = _MnaSched(timezone=_MnaZone("Asia/Taipei"))
        _mna_scheduler.add_job(lambda: _sched_heavy("mna", _mna_refresh, days=5, skip_if_recent=True), "cron", day_of_week="mon-fri",
                               hour=18, minute=50, id="mna_daily", replace_existing=True)
        _mna_scheduler.start()
    except Exception as _mna_e:
        import logging; logging.getLogger(__name__).warning(f"[mna_scheduler] {_mna_e}")
    # 可轉債：沒資料就回補（延後 3 分鐘，避開收購併購同時打 MOPS）；之後每個交易日 19:05 更新
    try:
        from cb.router import run_refresh as _cb_refresh
        from cb.db import get_status as _cb_status
        if not _cb_status().get("bonds"):
            _cb_t = threading.Timer(180, _cb_refresh)
            _cb_t.daemon = True
            _cb_t.start()
        from apscheduler.schedulers.background import BackgroundScheduler as _CbSched
        from zoneinfo import ZoneInfo as _CbZone
        _cb_scheduler = _CbSched(timezone=_CbZone("Asia/Taipei"))
        _cb_scheduler.add_job(lambda: _sched_heavy("cb", _cb_refresh, skip_if_recent=True), "cron", day_of_week="mon-fri",
                              hour=19, minute=5, id="cb_daily", replace_existing=True)
        _cb_scheduler.start()
    except Exception as _cb_e:
        import logging; logging.getLogger(__name__).warning(f"[cb_scheduler] {_cb_e}")
    # 啟動 positioning 排程（每個交易日 16:45 自動更新）
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        import pytz
        _pos_scheduler = BackgroundScheduler(timezone=pytz.timezone("Asia/Taipei"))
        _pos_scheduler.add_job(
            lambda: _sched_heavy("positioning", positioning_run_refresh),
            "cron",
            day_of_week="mon-fri",
            hour=16,
            minute=45,
            id="positioning_daily",
            replace_existing=True,
        )
        _pos_scheduler.start()
    except Exception as _e:
        import logging; logging.getLogger(__name__).warning(f"[positioning_scheduler] {_e}")
    # 若 positioning_daily 無資料，背景啟動歷史回填（30個交易日）
    try:
        from positioning.db import get_conn as _pos_conn
        _pos_cnt = _pos_conn().execute("SELECT COUNT(*) FROM positioning_daily").fetchone()[0]
        if _pos_cnt == 0:
            def _positioning_init():
                try:
                    import asyncio
                    from datetime import date, timedelta, datetime, timezone
                    import logging as _log
                    _log.getLogger(__name__).info("[positioning] DB 空，啟動歷史回填（30 交易日）...")
                    from positioning.fetcher import fetch_all
                    from positioning.calculator import compute_positioning
                    tw_now = datetime.now(timezone(timedelta(hours=8)))
                    td = tw_now.date()
                    if tw_now.hour < 16:
                        td -= timedelta(days=1)
                    count = 0
                    for i in range(60):  # iterate extra to skip weekends
                        d = td - timedelta(days=i)
                        if d.weekday() >= 5:
                            continue
                        if count >= 30:
                            break
                        try:
                            raw = asyncio.run(fetch_all(d))
                            compute_positioning(raw, target_date=raw.get("observation_date"))
                            count += 1
                        except Exception as _day_e:
                            _log.getLogger(__name__).warning(f"[positioning_init] {d}: {_day_e}")
                    _log.getLogger(__name__).info(f"[positioning] 回填完成，共 {count} 筆")
                except Exception as _e:
                    import logging; logging.getLogger(__name__).error(f"[positioning_init] {_e}")
            threading.Thread(target=_positioning_init, daemon=True).start()
    except Exception as _pos_e:
        import logging; logging.getLogger(__name__).warning(f"[positioning_init_check] {_pos_e}")
    # 啟動觀察清單籌碼定期自動更新
    # - 盤中每小時更新（09:00~13:00），確保開盤隨時可看到最新價格
    # - 收盤後 15:00 再更新一次（完整資料）
    try:
        from apscheduler.schedulers.background import BackgroundScheduler as _ChipSched
        import pytz as _cpytz
        _chip_scheduler = _ChipSched(timezone=_cpytz.timezone("Asia/Taipei"))
        async def _auto_chip_refresh():
            import logging as _lg
            try:
                _lg.getLogger(__name__).info("[auto_chip] 自動更新觀察清單籌碼...")
                import supabase_store as _sb
                _sids = _sb.wl_get_ids()
                if not _sids:
                    _conn = get_conn()
                    _rows = _conn.execute("SELECT stock_id FROM watchlist").fetchall()
                    _conn.close()
                    _sids = [r["stock_id"] for r in _rows]
                if _sids:
                    await update_stocks(_sids, days=30)
                    settings_set("last_refresh", datetime.now().isoformat())
                    _lg.getLogger(__name__).info(f"[auto_chip] 完成 {len(_sids)} 檔")
            except Exception as _ace:
                _lg.getLogger(__name__).error(f"[auto_chip] {_ace}")
        def _auto_chip_sync():
            import asyncio as _aio
            _aio.run(_auto_chip_refresh())
        # 盤中每小時（09~13點整）
        _chip_scheduler.add_job(
            _auto_chip_sync, "cron",
            day_of_week="mon-fri", hour="9-13", minute=0,
            id="chip_intraday", replace_existing=True,
        )
        # 盤後 15:00 補完整日資料
        _chip_scheduler.add_job(
            _auto_chip_sync, "cron",
            day_of_week="mon-fri", hour=15, minute=0,
            id="chip_daily", replace_existing=True,
        )
        _chip_scheduler.start()
    except Exception as _cp_e:
        import logging; logging.getLogger(__name__).warning(f"[chip_scheduler] {_cp_e}")
    # price_daily TWSE 快取：每日 14:00 抓最新一天（供 Yahoo 限流時 fallback 使用）
    try:
        from apscheduler.schedulers.background import BackgroundScheduler as _PriceSched
        import pytz as _ppytz
        _price_sched = _PriceSched(timezone=_ppytz.timezone("Asia/Taipei"))
        def _price_cache_sync():
            import asyncio as _aio
            async def _inner():
                from price_cache import update_price_cache, init_price_db
                init_price_db()
                await update_price_cache(local_mode=False)
            _aio.run(_inner())
        _price_sched.add_job(
            _price_cache_sync, "cron",
            day_of_week="mon-fri", hour=14, minute=30,
            id="price_cache_daily", replace_existing=True,
        )
        _price_sched.start()
    except Exception as _pce:
        import logging; logging.getLogger(__name__).warning(f"[price_cache_scheduler] {_pce}")
    # 持股盯盤（PLAN-POSITIONS.md）：盤中 9～13 點每小時第 5 分、收盤後 14:40（price_cache 14:30 之後）
    try:
        from apscheduler.schedulers.background import BackgroundScheduler as _PosSched
        import pytz as _pospytz
        _pos_watch = _PosSched(timezone=_pospytz.timezone("Asia/Taipei"))
        def _pos_job(phase):
            import logging as _lg
            try:
                items = check_positions(phase)
                _lg.getLogger(__name__).info(f"[positions] {phase} 檢查完成，通知 {len(items)} 則")
            except Exception as _pe:
                _lg.getLogger(__name__).error(f"[positions] {phase}: {_pe}")
        _pos_watch.add_job(lambda: _pos_job("intraday"), "cron", day_of_week="mon-fri", hour="9-13", minute=5,
                           id="positions_intraday", replace_existing=True)
        _pos_watch.add_job(lambda: _pos_job("close"), "cron", day_of_week="mon-fri", hour=14, minute=40,
                           id="positions_close", replace_existing=True)
        # 📋 講義訊號（PLAN-COURSE）：盤中每分鐘看漲停候選有沒有爆量打開；08:30 推當沖名單
        def _course_tick():
            try:
                import course_live as _cl
                _cl.limit_tick()
            except Exception as _ce:
                import logging as _lg2
                _lg2.getLogger(__name__).warning(f"[course] limit_tick: {_ce}")
        def _course_pre():
            try:
                import course_live as _cl
                _cl.push_premarket()
            except Exception as _ce:
                import logging as _lg2
                _lg2.getLogger(__name__).warning(f"[course] premarket: {_ce}")
        _pos_watch.add_job(_course_tick, "cron", day_of_week="mon-fri", hour="9-13", minute="*",
                           id="course_limit_tick", replace_existing=True, max_instances=1, coalesce=True)
        _pos_watch.add_job(_course_pre, "cron", day_of_week="mon-fri", hour=8, minute=30,
                           id="course_premarket", replace_existing=True)
        # 🪤 盤中假跌破（PLAN-B72 D）：＋假突破（B287）：全市場即時價，每分鐘更新清單、09:10 起每 5 分鐘通知、13:15 收盤前清單（時間判斷在 fbd_live.tick）
        def _fbd_tick():
            try:
                import fbd_live as _fl
                _fl.tick()
            except Exception as _fe:
                import logging as _lg3
                _lg3.getLogger(__name__).warning(f"[fbd-live] {_fe}")
        _pos_watch.add_job(_fbd_tick, "cron", day_of_week="mon-fri", hour="9-13", minute="*", second="8",
                           id="fbd_live_tick", replace_existing=True, max_instances=1, coalesce=True)
        # 📈 盤中站上均線（B218／B224）：S5 同一份函式，08:55 準備、09:01～13:30 每 20 秒（整分鐘看全部、其他只看快到了的）
        def _s5_tick():
            try:
                import s5_live as _s5
                _s5.tick()
            except Exception as _se:
                import logging as _lg6
                _lg6.getLogger(__name__).warning(f"[s5-live] {_se}")
        _pos_watch.add_job(_s5_tick, "cron", day_of_week="mon-fri", hour="8-13", second="3-59/20",
                           id="s5_live_tick", replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=10)
        # 🔥 盤中掛單（PLAN-B146）：前一天成交金額前 100 檔，09:00～13:25 每 6 秒抓 MIS 五檔＋成交 → 1 分 K（外盤／內盤／大單），每分鐘判四個條件（△ 還沒回測）
        def _tape_tick():
            try:
                import tape_live as _tl
                _tl.tick()
            except Exception as _te:
                import logging as _lg4
                _lg4.getLogger(__name__).warning(f"[tape] {_te}")
        import logging as _lg5
        _lg5.getLogger("apscheduler.executors.default").setLevel(_lg5.WARNING)   # 每 6 秒一次，不要每次都記
        _lg5.getLogger("apscheduler.scheduler").setLevel(_lg5.ERROR)             # 上一次還沒跑完被跳過也不用記
        _pos_watch.add_job(_tape_tick, "cron", day_of_week="mon-fri", hour="9-13", second="*/6",
                           id="tape_live_tick", replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=5)
        # B189 永豐暖機：08:10 登入（每天換新商品資料）、08:28／08:55 先訂閱前 100 檔逐筆
        def _sj_warm(sub):
            try:
                import tape_live as _tl
                _tl.sj_warmup(sub)
            except Exception as _swe:
                import logging as _lg7
                _lg7.getLogger(__name__).warning(f"[sj] 暖機：{_swe}")
        _pos_watch.add_job(lambda: _sj_warm(False), "cron", day_of_week="mon-fri", hour=8, minute=10,
                           id="sj_warm_login", replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=300)
        for _swm in (28, 55):
            _pos_watch.add_job(lambda: _sj_warm(True), "cron", day_of_week="mon-fri", hour=8, minute=_swm,
                               id=f"sj_warm_sub{_swm}", replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=120)
        # 🌅 盤前試撮（PLAN-B152）：08:30～08:59:50 每 10 秒抓 MIS 試撮價、09:00:20～09:01:50 記開盤價，13:36 記收盤（輕量，不用 jobs.heavy）
        def _preopen_tick():
            try:
                import preopen_live as _pl
                _pl.tick()
            except Exception as _pe:
                import logging as _lg6
                _lg6.getLogger(__name__).warning(f"[preopen] {_pe}")
        _pos_watch.add_job(_preopen_tick, "cron", day_of_week="mon-fri", hour=8, minute="30-59", second="*/10",
                           id="preopen_tick", replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=5)
        _pos_watch.add_job(_preopen_tick, "cron", day_of_week="mon-fri", hour=9, minute="0-1", second="*/10",
                           id="preopen_tick_open", replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=5)
        _pos_watch.add_job(_preopen_tick, "cron", day_of_week="mon-fri", hour=13, minute=36, second=0,
                           id="preopen_close", replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=60)
        # 🌊 大盤解析（PLAN-B74 §3）：08:20 國外指數、13:45 加權收盤、16:30 籌碼＋AI 圓桌、21:40 融資
        def _wave_job(kind):
            try:
                from wave.router import scheduled as _ws
                _ws(kind)
            except Exception as _wve:
                import logging as _lg4
                _lg4.getLogger(__name__).warning(f"[wave] {kind}: {_wve}")
        for _wk, _wh, _wm in (("premarket", 8, 20), ("close", 13, 45), ("intraday_close", 13, 50), ("chips", 16, 30), ("margin", 21, 40)):
            _pos_watch.add_job(lambda _k=_wk: _wave_job(_k), "cron", day_of_week="mon-fri", hour=_wh, minute=_wm,
                               id=f"wave_{_wk}", replace_existing=True, max_instances=1, coalesce=True)
        # B248 台指期大漲大跌日記錄：10:45 那根開盤後記（抓不到就再試兩次，記過就不會重複）
        for _bh, _bm in ((10, 46), (10, 52), (11, 5)):
            _pos_watch.add_job(lambda: _wave_job("bigday"), "cron", day_of_week="mon-fri", hour=_bh, minute=_bm,
                               id=f"wave_bigday_{_bh}{_bm:02d}", replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=300)
        # B253／B258 台指期試單記錄：08:45 恐慌單、08:50 長下影、15:00 晚上單、15:05 緊張的晚上（各多試一次，記過就不會重複）；晚上每兩小時看小三重底
        for _fh, _fm in ((8, 46), (8, 52), (8, 57), (15, 1), (15, 7), (15, 12), (17, 10), (19, 10), (21, 10)):
            _pos_watch.add_job(lambda: _wave_job("futlog"), "cron", day_of_week="mon-fri", hour=_fh, minute=_fm,
                               id=f"wave_futlog_{_fh}{_fm:02d}", replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=300)
        # B254 白天順著大動做：10:30～12:30 每根 5 分 K 收完看一次（今天記過就不再抓報價）
        for _mh, _mm in ((10, "36-59/5"), (11, "1-59/5"), (12, "1-41/5")):
            _pos_watch.add_job(lambda: _wave_job("futmove"), "cron", day_of_week="mon-fri", hour=_mh, minute=_mm,
                               id=f"wave_futmove_{_mh}", replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=120)
        # B261 台指期學習程式：開盤中每根 5 分 K 收完盯一次（白天 08:51～13:46、晚上 15:06～隔天 04:56）；星期二～六 06:05 看要不要重學；開機 3 分鐘後補一次（第一次上線要先讀完考題）
        for _li, _ld, _lh in (("day", "mon-fri", "8-13"), ("eve", "mon-fri", "15-23"), ("night", "tue-sat", "0-4")):
            _pos_watch.add_job(lambda: _wave_job("learn"), "cron", day_of_week=_ld, hour=_lh, minute="1-59/5", second=15,
                               id=f"wave_learn_{_li}", replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=120)
        _pos_watch.add_job(lambda: _wave_job("study"), "cron", day_of_week="tue-sat", hour=6, minute=5, id="wave_study", replace_existing=True, max_instances=1, coalesce=True, misfire_grace_time=3600)
        _pos_watch.add_job(lambda: _wave_job("study"), "date", run_date=datetime.now() + timedelta(minutes=3), id="wave_study_boot", replace_existing=True, misfire_grace_time=600)
        # B140：過熱／恐慌收盤後固定抓（以前只在全系統更新時抓，常常漏掉、箭頭比錯天）
        for _oh_h, _oh_m in ((13, 45), (14, 30)):
            _pos_watch.add_job(lambda: fill_mi5mins(days=7), "cron", day_of_week="mon-fri", hour=_oh_h, minute=_oh_m,
                               id=f"mi5mins_{_oh_h}{_oh_m:02d}", replace_existing=True, max_instances=1, coalesce=True)
        # B75：台指期夜盤 05:00 收 → 05:10 存夜盤分 K（週二～六）；B83：05:40 再存一次（10/28 05:10 鉅亨回 0 根，夜盤整段沒存到）
        for _nid, _nm in (("wave_night_close", 10), ("wave_night_close2", 40)):
            _pos_watch.add_job(lambda: _wave_job("night_close"), "cron", day_of_week="tue-sat", hour=5, minute=_nm,
                               id=_nid, replace_existing=True, max_instances=1, coalesce=True)
        # B83：夜盤中每小時存一次分 K（22:40、23:40 週一～五；00:40～04:40 週二～六）
        _pos_watch.add_job(lambda: _wave_job("night_save"), "cron", day_of_week="mon-fri", hour="22-23", minute=40,
                           id="wave_night_save1", replace_existing=True, max_instances=1, coalesce=True)
        _pos_watch.add_job(lambda: _wave_job("night_save"), "cron", day_of_week="tue-sat", hour="0-4", minute=40,
                           id="wave_night_save2", replace_existing=True, max_instances=1, coalesce=True)
        # 🩸 融資（B91，用戶 11-03：「融資加 21:30 更新排程」）：交易所約 21:00 後公布當天融資，18:00 掃描抓不到 →
        # 21:30 抓今天的、重算融資維持率＋「融資維持率偏低」清單；21:50、22:20 再試（已經抓到＝什麼都不做）
        def _margin_evening():
            import logging as _lg5
            try:
                import margin_maint as _mm2
                r = _sched_heavy("margin_evening", _mm2.evening_update, _load_strategy_params().get("S_MAINT_LOW") or {})
                _lg5.getLogger(__name__).info(f"[margin_evening] {r}")
            except Exception as _mee:
                _lg5.getLogger(__name__).warning(f"[margin_evening] {_mee}")
        for _mh, _mmi in ((21, 30), (21, 50), (22, 20)):
            _pos_watch.add_job(_margin_evening, "cron", day_of_week="mon-fri", hour=_mh, minute=_mmi,
                               id=f"margin_evening_{_mh}{_mmi:02d}", replace_existing=True, max_instances=1, coalesce=True)
        _pos_watch.start()
        global _POS_SCHED
        _POS_SCHED = _pos_watch
    except Exception as _pwe:
        import logging; logging.getLogger(__name__).warning(f"[positions_scheduler] {_pwe}")
    # 🩸 個股融資維持率（margin_maint.py）：重開 3 分鐘後補齊一年的融資流量（第一次約 10～15 分鐘，之後幾秒；B91 從半年改一年），
    # 補完馬上算「融資維持率偏低」清單放進策略篩選（不用等 18:00 掃描）
    try:
        def _maint_init():
            import time as _t, logging as _lg
            _t.sleep(180)
            import margin_maint as _mm
            r = _sched_heavy("margin_maint", _mm.backfill_and_publish, _load_strategy_params().get("S_MAINT_LOW") or {})
            _lg.getLogger(__name__).info(f"[margin_maint] {r}")
        threading.Thread(target=_maint_init, daemon=True).start()
    except Exception as _mme:
        import logging; logging.getLogger(__name__).warning(f"[margin_maint_init] {_mme}")
    # ── 全市場掃描排程：每個交易日 18:00 自動執行（備援：GitHub Actions）──
    try:
        from apscheduler.schedulers.background import BackgroundScheduler as _ScanSched
        import pytz as _spytz
        _scan_sched = _ScanSched(timezone=_spytz.timezone("Asia/Taipei"))
        _scan_sched.add_job(
            _scan_daily_sync, "cron",
            day_of_week="mon-fri", hour=18, minute=0,
            id="scan_daily_1800", replace_existing=True,
        )
        _scan_sched.start()
    except Exception as _sse:
        import logging; logging.getLogger(__name__).warning(f"[scan_scheduler] {_sse}")
    # 啟動時初始化 price_daily 表，抓今日 TWSE 全市場收盤（輕量，~1MB，無 OOM 風險）
    try:
        from price_cache import init_price_db
        init_price_db()
        def _price_init_today():
            import asyncio as _aio
            async def _inner():
                import logging as _lg
                _lg.getLogger(__name__).info("[price_cache] 抓今日 TWSE 收盤資料...")
                from price_cache import update_price_cache
                result = await update_price_cache(local_mode=False)
                _lg.getLogger(__name__).info(f"[price_cache] 完成：{result}")
            _aio.run(_inner())
        threading.Thread(target=_price_init_today, daemon=True).start()
    except Exception as _pcbe:
        import logging; logging.getLogger(__name__).warning(f"[price_cache_init] {_pcbe}")
    # 冷啟動偵測：若歷史快取 < 60 天，先試 Supabase 恢復（快），不夠再用 FinMind 回填
    # 有了歷史，掃描就能直接讀 cache，不必打 Yahoo，消除 IP 限流問題
    try:
        import os as _os
        def _price_backfill_cold():
            import asyncio as _aio, time as _t, logging as _lg
            _t.sleep(15)   # 等 update_price_cache 先跑完
            async def _inner():
                from price_cache import (get_cached_dates, get_price_cache_status,
                                         get_stocks_with_history, update_price_cache)
                n = len(get_cached_dates())
                st = get_price_cache_status()
                stock_cnt = st.get("stocks", 0)
                # 用「有 100 天歷史的股票數」判斷，避免 TPEX 只有 1 天被誤判為就緒
                warm_stocks = get_stocks_with_history(min_days=100)
                # 熱股票數夠（涵蓋上市+上櫃 2119 支中的多數）才算真的就緒
                if warm_stocks >= 1500:
                    _lg.getLogger(__name__).info(
                        f"[price_cache] 快取已有 {n} 天 / {warm_stocks} 支（100天+），跳過回填")
                    _warmup_status["phase"] = "ready"
                    _warmup_status["days"]  = n
                    return
                _lg.getLogger(__name__).info(
                    f"[price_cache] 冷啟動（{n} 天 / {warm_stocks} 支有歷史），開始補全流程...")
                # ── step0：強制抓 TWSE（上市）+TPEX（上櫃）全市場，確保股票清單完整 ──
                # 注意：不能用 update_price_cache，它遇到 dt_str 已快取就提前返回，
                # 導致只有 37 支舊資料的日期被跳過，FinMind 只回填那 37 支。
                # 這裡直接呼叫 openapi 並強制 save，覆蓋不完整的資料。
                _warmup_status["phase"] = "supabase"
                _warmup_status["days"]  = n
                try:
                    import httpx as _httpx, asyncio as _aio2
                    from price_cache import fetch_price_latest_openapi, fetch_price_latest_tpex, save_price_day
                    async with _httpx.AsyncClient() as _hc:
                        (_dt_str, _records), (_tpex_dt, _tpex_rec) = await _aio2.gather(
                            fetch_price_latest_openapi(_hc),
                            fetch_price_latest_tpex(_hc),
                        )
                    # 合併上市 + 上櫃
                    _final_dt = _dt_str or _tpex_dt
                    if _tpex_rec and _tpex_dt == _final_dt:
                        _existing = {r["stock_id"] for r in _records}
                        _records = _records + [r for r in _tpex_rec if r["stock_id"] not in _existing]
                    if _records:
                        save_price_day(_final_dt, _records)
                        _lg.getLogger(__name__).info(
                            f"[price_cache] OpenAPI 強制更新 {_final_dt}：{len(_records)} 支（含上櫃）")
                    else:
                        _lg.getLogger(__name__).warning("[price_cache] OpenAPI 回傳空資料")
                except Exception as _ue:
                    _lg.getLogger(__name__).warning(f"[price_cache] OpenAPI 強制更新失敗：{_ue}")
                # ── step1：Supabase 恢復（若歷史天數不足）────────────────
                if len(get_cached_dates()) < 60:
                    try:
                        from price_cache import restore_from_supabase
                        restored = await restore_from_supabase()
                        _lg.getLogger(__name__).info(f"[price_cache] Supabase 恢復：{restored} 筆")
                    except Exception as _se:
                        _lg.getLogger(__name__).warning(f"[price_cache] Supabase 恢復失敗：{_se}")
                # ── step2：FinMind 回填（若超額則改用 TWSE rwd 備援）───────
                _warmup_status["phase"] = "finmind"
                n2 = len(get_cached_dates())
                _warmup_status["days"] = n2
                fm_ok = False
                if _os.environ.get("FINMIND_TOKEN"):
                    _lg.getLogger(__name__).info(f"[price_cache] FinMind 回填（{n2} 天）...")
                    from price_cache import backfill_from_finmind
                    result = await backfill_from_finmind(days=260)
                    _warmup_status["days"] = len(get_cached_dates())
                    _lg.getLogger(__name__).info(f"[price_cache] FinMind 回填完成：{result}")
                    fm_ok = result.get("new_rows", 0) > 0
                # ── step3：TWSE rwd 備援（FinMind 失敗/超額時）──────────────
                st2 = get_price_cache_status()
                if not fm_ok and st2.get("stocks", 0) < 1000:
                    _warmup_status["phase"] = "twse_rwd"
                    _lg.getLogger(__name__).info("[price_cache] FinMind 無效，改用 TWSE rwd 回填 260 天...")
                    try:
                        from price_cache import update_price_cache
                        rwd_result = await update_price_cache(days=260, local_mode=True)
                        _warmup_status["days"] = len(get_cached_dates())
                        _lg.getLogger(__name__).info(f"[price_cache] TWSE rwd 回填完成：{rwd_result}")
                    except Exception as _re:
                        _lg.getLogger(__name__).warning(f"[price_cache] TWSE rwd 回填失敗：{_re}")
                # 只有真的足夠才算 ready
                final_n   = len(get_cached_dates())
                final_st  = get_price_cache_status()
                final_cnt = final_st.get("stocks", 0)
                _warmup_status["days"]  = final_n
                if final_n >= 60 and final_cnt >= 1000:
                    _warmup_status["phase"] = "ready"
                elif final_n >= 60:
                    _warmup_status["phase"] = "insufficient"
                else:
                    _warmup_status["phase"] = "insufficient"
            _aio.run(_inner())
        threading.Thread(target=_price_backfill_cold, daemon=True).start()
    except Exception as _bfe:
        import logging; logging.getLogger(__name__).warning(f"[price_cache_backfill] {_bfe}")
    # 價格改回不還原（跟看盤軟體一樣，B52）：price_daily 裡 Yahoo 還原過的舊價格修回實際成交價，只跑一次
    try:
        import unadjust_fix
        unadjust_fix.start_if_needed(delay=120)
    except Exception as _ua_e:
        import logging; logging.getLogger(__name__).warning(f"[unadjust_fix] {_ua_e}")
    # PLAN-B77 B1／B2／E5：重開機補跑 18:00 掃描、接著跑中斷的全系統更新、預熱慢頁（同一條執行緒）
    try:
        threading.Thread(target=_startup_catchup, daemon=True, name="startup-catchup").start()
    except Exception as _cu_e:
        import logging; logging.getLogger(__name__).warning(f"[catchup] {_cu_e}")
    try:                                                              # B189：永豐連線（背景登入，失敗就走原本的來源）
        import sj_client as _sj
        _sj.start()
    except Exception as _sj_e:
        import logging; logging.getLogger(__name__).warning(f"[sj] {_sj_e}")
    # B224 凍住自動重開：只在正式站（Fly）開，本機除錯停在中斷點不會被砍
    _wd = None
    if os.environ.get("FLY_APP_NAME"):
        import watchdog
        _wd = asyncio.create_task(watchdog.beat())
    yield
    if _wd:
        _wd.cancel()
    try:
        import sj_client as _sj
        if _sj._ST.get("api") is not None:
            _sj._ST["api"].logout()
    except Exception:
        pass
    stop_warrant_scheduler()
    if _scan_sched:
        try:
            _scan_sched.shutdown(wait=False)
        except Exception:
            pass

app = FastAPI(title="籌碼追蹤系統", lifespan=lifespan)

# ── 寫入保護：設定 ADMIN_PASSWORD 後，所有 POST/PUT/PATCH/DELETE 都要帶有效的 X-Auth-Token ──
_AUTH_EXEMPT = {"/api/auth/login", "/api/smart/analyze"}   # B171 智慧看盤只算、不改資料
# 讀取也要登入的診斷端點（會露出觀察清單、推播紀錄、資料源原始回應）
_AUTH_READ_PREFIXES = ("/api/debug", "/api/watchlist/debug", "/api/ingest/debug", "/api/ingest/log",
                       "/warrant/api/ingest/debug", "/warrant/api/ingest/log", "/api/push-log", "/api/positions")


@app.middleware("http")
async def _auth_guard(request: Request, call_next):
    import auth as _auth
    path = request.url.path
    needs = (request.method in ("POST", "PUT", "PATCH", "DELETE") and path not in _AUTH_EXEMPT) \
        or path.startswith(_AUTH_READ_PREFIXES)
    if (needs and _auth.password_configured()
            and not _auth.check_token(request.headers.get("x-auth-token", ""))):
        return JSONResponse({"detail": "需要登入才能修改資料", "auth_required": True}, status_code=401)
    return await call_next(request)


@app.middleware("http")
async def _no_stale_frontend(request: Request, call_next):
    """HTML／JS／CSS 要求瀏覽器每次回來確認（檔案沒變只回 304）：部署後不會卡在快取的舊版 JS"""
    resp = await call_next(request)
    ct = resp.headers.get("content-type", "")
    if "cache-control" not in resp.headers and any(t in ct for t in ("text/html", "javascript", "text/css")):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


class _LoginBody(BaseModel):
    password: str = ""


@app.post("/api/auth/login")
def api_auth_login(body: _LoginBody, request: Request):
    import auth as _auth
    if not _auth.password_configured():
        return {"ok": True, "token": "", "protected": False,
                "message": "尚未設定 ADMIN_PASSWORD，目前不需要登入"}
    if not _auth.allow_attempt(_auth.client_ip(request)):
        raise HTTPException(status_code=429, detail="嘗試太多次，請 10 分鐘後再試")
    if not _auth.check_password(body.password):
        raise HTTPException(status_code=401, detail="密碼錯誤")
    return {"ok": True, "token": _auth.make_token(), "days": _auth.TOKEN_DAYS, "protected": True}


@app.get("/api/auth/status")
def api_auth_status(request: Request):
    import auth as _auth
    protected = _auth.password_configured()
    return {"protected": protected,
            "logged_in": (not protected) or _auth.check_token(request.headers.get("x-auth-token", ""))}


@app.get("/auth-shim.js", include_in_schema=False)
def auth_shim_js():
    return FileResponse(str(BASE_DIR / "auth-shim.js"), media_type="application/javascript")


# 掛載 warrant 路由（prefix=/warrant）
app.include_router(warrant_router, prefix="/warrant")

# 掛載 regime 路由
app.include_router(regime_router, prefix="/regime")

# 掛載 sector 路由
app.include_router(sector_router, prefix="/sector")

# 掛載 warrant 前端靜態檔
WARRANT_FRONTEND = BASE_DIR / "warrant-frontend"
app.mount("/warrant/static", StaticFiles(directory=str(WARRANT_FRONTEND)), name="warrant_static")

# 掛載 regime 前端靜態檔
REGIME_FRONTEND = BASE_DIR / "regime-frontend"
app.mount("/regime/static", StaticFiles(directory=str(REGIME_FRONTEND)), name="regime_static")


@app.get("/theme.css", include_in_schema=False)
def theme_css():
    """內嵌頁面（總經、產業輪動、市場關聯、權證）共用主題，跟主網站同一種風格（B57）"""
    from fastapi.responses import FileResponse
    return FileResponse(str(BASE_DIR / "theme.css"), media_type="text/css")


@app.get("/theme.js", include_in_schema=False)
def theme_js():
    """B208 主題切換（白底／黑底）＋ K 線圖、canvas 吃 CSS 變數；每一頁 <head> 最前面載入"""
    from fastapi.responses import FileResponse
    return FileResponse(str(BASE_DIR / "theme.js"), media_type="application/javascript")


@app.get("/regime/", include_in_schema=False)
def regime_index():
    from fastapi.responses import FileResponse
    return FileResponse(str(REGIME_FRONTEND / "index.html"))


# 掛載 sector 前端靜態檔
SECTOR_FRONTEND = BASE_DIR / "sector-frontend"
app.mount("/sector/static", StaticFiles(directory=str(SECTOR_FRONTEND)), name="sector_static")


@app.get("/sector/", include_in_schema=False)
def sector_index():
    return FileResponse(str(SECTOR_FRONTEND / "index.html"))

# 掛載 positioning 路由與前端靜態檔
app.include_router(positioning_router)
POSITIONING_FRONTEND = BASE_DIR / "positioning-frontend"
app.mount("/positioning/static", StaticFiles(directory=str(POSITIONING_FRONTEND)), name="positioning_static")

@app.get("/positioning/", include_in_schema=False)
def positioning_index():
    return FileResponse(str(POSITIONING_FRONTEND / "index.html"))

# 掛載 relationship 路由與前端靜態檔
app.include_router(relationship_router)
RELATIONSHIP_FRONTEND = BASE_DIR / "relationship-frontend"
app.mount("/relationship/static", StaticFiles(directory=str(RELATIONSHIP_FRONTEND)), name="relationship_static")

@app.get("/relationship/", include_in_schema=False)
def relationship_index():
    return FileResponse(str(BASE_DIR / "relationship-frontend" / "index.html"))

# 掛載庫藏股路由與前端 JS（分頁直接在 dashboard 內，才能開 K 線、加觀察清單）
app.include_router(treasury_router)
app.mount("/treasury/static", StaticFiles(directory=str(BASE_DIR / "treasury-frontend")), name="treasury_static")
app.include_router(mna_router)
app.mount("/mna/static", StaticFiles(directory=str(BASE_DIR / "mna-frontend")), name="mna_static")
app.include_router(cb_router)
app.mount("/cb/static", StaticFiles(directory=str(BASE_DIR / "cb-frontend")), name="cb_static")
app.mount("/deep/static", StaticFiles(directory=str(BASE_DIR / "deep-frontend")), name="deep_static")
app.mount("/tail/static", StaticFiles(directory=str(BASE_DIR / "tail-frontend")), name="tail_static")
app.mount("/notes/static", StaticFiles(directory=str(BASE_DIR / "notes-frontend")), name="notes_static")
app.mount("/today/static", StaticFiles(directory=str(BASE_DIR / "today-frontend")), name="today_static")
app.include_router(discuss_router)
from best_routes import router as best_router  # noqa: E402  🏆 研究最佳（PLAN-BEST）
app.include_router(best_router)
from link_routes import router as link_router  # noqa: E402  🔗 連動／處置股（PLAN-LINK）
app.include_router(link_router)
from tail_track import router as tail_router, init_db as _tail_init_db  # noqa: E402  🎯 尾盤追蹤（13:10 假跌破清單之後的走勢）
app.include_router(tail_router)
try:
    _tail_init_db()
except Exception as _tte:
    print(f"[tail_track] init 失敗：{_tte}")
from crash_routes import router as crash_router  # noqa: E402  📉 大跌買點＋策略回測建議（PLAN-BEST2）
app.include_router(crash_router)
from wave.router import router as wave_router, startup as wave_startup  # noqa: E402  🌊 大盤解析（PLAN-B74）
app.include_router(wave_router)
from course_routes import router as course_router  # noqa: E402  📋 講義訊號（PLAN-COURSE）
app.include_router(course_router)
app.mount("/discuss/static", StaticFiles(directory=str(BASE_DIR / "discuss-frontend")), name="discuss_static")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
# B170 用戶 12/10「效能提升」：之前完全沒壓縮——首頁 609 KB、大盤解析 wave.js 172 KB、快照幾百 KB 每次照原樣傳；
# 1 KB 以上的回應用 gzip（瀏覽器說可以才壓），手機網路下開頁快很多
from starlette.middleware.gzip import GZipMiddleware  # noqa: E402
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)


# ════════════════════════════════════════════════════════════════════════════
# Pydantic 模型
# ════════════════════════════════════════════════════════════════════════════

class WatchlistItem(BaseModel):
    stock_id: str
    name: Optional[str] = ""
    note: Optional[str] = ""   # 來源策略標注，例如 "S10 漲停"

class RefreshBody(BaseModel):
    date: Optional[str] = None
    backfill: Optional[int] = 30
    extra_stocks: Optional[list[str]] = []

class TelegramSettings(BaseModel):
    token: str
    chat_id: str

class CustomMessage(BaseModel):
    text: str

class ParamsBody(BaseModel):
    weights: dict
    thresholds: dict


# ════════════════════════════════════════════════════════════════════════════
# 設定 helpers
# ════════════════════════════════════════════════════════════════════════════

def settings_get(key: str) -> Optional[str]:
    conn = get_conn()
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    conn.close()
    return row["value"] if row else None

def settings_set(key: str, value: str):
    conn = get_conn()
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (key, value))
    conn.commit()
    conn.close()


# ════════════════════════════════════════════════════════════════════════════
# Telegram helpers
# ════════════════════════════════════════════════════════════════════════════

def tg_creds() -> tuple[str, str]:
    """設定分頁有填就用設定的，沒填改用 Fly secrets（TELEGRAM_TOKEN / TELEGRAM_CHAT_ID）"""
    token   = settings_get("telegram_token") or os.getenv("TELEGRAM_TOKEN", "")
    chat_id = settings_get("telegram_chat_id") or os.getenv("TELEGRAM_CHAT_ID", "")
    return token.strip(), chat_id.strip()

async def tg_send(text: str) -> bool:
    token, chat_id = tg_creds()
    if not token or not chat_id:
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(url, json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"})
            return r.status_code == 200
    except Exception:
        return False

def log_push(stock_id: str, emoji: str, title: str, ok: bool):
    conn = get_conn()
    conn.execute(
        "INSERT INTO push_log (stock_id, signal_emoji, signal_title, pushed_at, ok) VALUES (?,?,?,?,?)",
        (stock_id, emoji, title, datetime.now().isoformat(), 1 if ok else 0)
    )
    conn.commit()
    conn.close()

def format_stock_message(stock_id: str, records: list[dict]) -> str:
    if not records:
        return f"<b>{stock_id}</b>\n無資料"
    latest = records[-1]
    recent = records[-7:] if len(records) >= 7 else records
    cum7 = sum(r.get("whale_flow_lots", 0) for r in recent)
    sig_emoji = latest.get("signal_emoji", "⚪")
    sig_title = latest.get("signal_title", "盤整")
    lines = [
        f"<b>{sig_emoji} {stock_id} — {sig_title}</b>",
        f"日期：{latest.get('date', '?')}",
        f"大戶流向：{latest.get('whale_flow_lots', 0):+,} 張",
        f"散戶流向：{latest.get('retail_flow_lots', 0):+,} 張",
        f"集中度：{latest.get('concentration_index', 0):.3f}",
        f"7日累計：{cum7:+,} 張",
    ]
    return "\n".join(lines)


# ════════════════════════════════════════════════════════════════════════════
# Watchlist API
# ════════════════════════════════════════════════════════════════════════════

@app.get("/api/watchlist")
def api_get_watchlist():
    rows = sb.wl_list()
    if rows is not None:
        return rows
    conn = get_conn()
    rows = conn.execute("SELECT stock_id, name, added_at FROM watchlist ORDER BY added_at").fetchall()
    conn.close()
    return [dict(r) for r in rows]

import re as _re_wl
_SID_OK = _re_wl.compile(r"^[0-9A-Za-z]{2,10}$")


def _check_sid(sid: str) -> str:
    """股票代號只能是英數字（避免被塞進畫面變成程式碼）"""
    sid = (sid or "").strip()
    if not _SID_OK.match(sid):
        raise HTTPException(status_code=400, detail="股票代號格式不正確")
    return sid


def _clean_text(v, limit: int) -> str:
    """去掉控制字元、限制長度（前端也會跳脫，這裡再擋一層）"""
    v = "".join(ch for ch in str(v or "") if ch >= " " or ch == "\t").strip()
    return v[:limit]


@app.get("/api/watchlist/order")
def api_get_watchlist_order():
    """B116 觀察清單的排列順序（以前只存在各裝置的瀏覽器 → 手機、電腦順序不一樣）"""
    try:
        v = json.loads(settings_get("wl_order") or "[]")
    except Exception:     # noqa: BLE001
        v = []
    # B120：改存 {order, ts}（ts＝最後改的時間，各裝置用來判斷要不要重排）；舊格式是單純清單
    order, ts = (v.get("order") or [], v.get("ts") or 0) if isinstance(v, dict) else (v, 0)
    if not isinstance(order, list):
        order = []
    return {"order": [x for x in order if isinstance(x, str) and _SID_OK.match(x)], "ts": ts}


@app.post("/api/watchlist/order")
async def api_set_watchlist_order(request: Request):
    try:
        body = await request.json()
    except Exception:     # noqa: BLE001
        body = None
    order = body.get("order") if isinstance(body, dict) else None
    if not isinstance(order, list) or len(order) > 500:
        raise HTTPException(status_code=400, detail="順序格式不正確")
    clean = []
    for x in order:
        x = str(x or "").strip()
        if _SID_OK.match(x) and x not in clean:
            clean.append(x)
    ts = round(_time.time(), 3)
    settings_set("wl_order", json.dumps({"order": clean, "ts": ts}))
    return {"ok": True, "n": len(clean), "ts": ts}


@app.post("/api/watchlist")
def api_add_watchlist(item: WatchlistItem):
    sid  = _check_sid(item.stock_id)
    name = _clean_text(item.name, 40)
    note = _clean_text(item.note, 60)
    now  = datetime.now().isoformat()
    # Supabase 是觀察清單的唯一來源：寫不進去就回錯誤（不然下次重新整理會被同步掉，看起來像「加了又不見」）
    if sb._enabled() and not sb.wl_add(sid, name, now, note):
        raise HTTPException(status_code=502, detail="雲端清單（Supabase）寫入失敗，請稍後再試")
    conn = get_conn()
    existing = conn.execute("SELECT note FROM watchlist WHERE stock_id=?", (sid,)).fetchone()
    if existing is None:
        # 新股票：直接插入
        conn.execute(
            "INSERT INTO watchlist (stock_id, name, added_at, note) VALUES (?,?,?,?)",
            (sid, name, now, note)
        )
    elif note:
        # 已存在 + 帶有策略來源：更新 note（Supabase 也同步）
        conn.execute("UPDATE watchlist SET note=? WHERE stock_id=?", (note, sid))
        sb.wl_update_note(sid, note)
    conn.commit()
    conn.close()
    return {"ok": True}

@app.delete("/api/watchlist/{stock_id}")
def api_del_watchlist(stock_id: str):
    stock_id = _check_sid(stock_id)
    if sb._enabled() and not sb.wl_delete(stock_id):
        raise HTTPException(status_code=502, detail="雲端清單（Supabase）刪除失敗，請稍後再試")
    sb.cd_delete_stock(stock_id)
    conn = get_conn()
    conn.execute("DELETE FROM watchlist WHERE stock_id=?", (stock_id,))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.put("/api/watchlist/{stock_id}")
def api_update_watchlist(stock_id: str, item: WatchlistItem):
    stock_id = _check_sid(stock_id)
    name = _clean_text(item.name, 40)
    sb.wl_update_name(stock_id, name)
    conn = get_conn()
    conn.execute("UPDATE watchlist SET name=? WHERE stock_id=?", (name, stock_id))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/api/watchlist/{stock_id}/memo")
async def api_update_memo(stock_id: str, request: Request):
    """更新個人備註（不影響策略 note 欄位）"""
    stock_id = _check_sid(stock_id)
    body = await request.json()
    memo = _clean_text(body.get("memo", ""), 200)
    conn = get_conn()
    conn.execute("UPDATE watchlist SET memo=? WHERE stock_id=?", (memo, stock_id))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/api/watchlist/{stock_id}/group")
async def api_set_wl_group(stock_id: str, request: Request):
    """B225 觀察清單分組：long＝長線關注、next＝隔日操作（只存本機資料庫，跟備註一樣）"""
    stock_id = _check_sid(stock_id)
    body = await request.json()
    grp = "next" if (body or {}).get("grp") == "next" else "long"
    conn = get_conn()
    cur = conn.execute("UPDATE watchlist SET grp=? WHERE stock_id=?", (grp, stock_id))
    conn.commit()
    conn.close()
    if not cur.rowcount:
        raise HTTPException(status_code=404, detail="清單裡沒有這檔")
    return {"ok": True, "grp": grp}

@app.post("/api/watchlist/{stock_id}/note")
async def api_update_note(stock_id: str, request: Request):
    """更新來源標籤"""
    stock_id = _check_sid(stock_id)
    body = await request.json()
    note = _clean_text(body.get("note", ""), 60)
    sb.wl_update_note(stock_id, note)
    conn = get_conn()
    conn.execute("UPDATE watchlist SET note=? WHERE stock_id=?", (note, stock_id))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/api/watchlist/sync_to_supabase")
def api_sync_watchlist_to_supabase():
    """將本地 SQLite watchlist 全部補推到 Supabase（修復清單遺失用）"""
    if not sb._enabled():
        return {"ok": False, "msg": "Supabase 未設定"}
    sb_rows = sb.wl_list() or []
    sb_ids = {r["stock_id"] for r in sb_rows}
    conn = get_conn()
    all_local = conn.execute("SELECT stock_id, name, added_at, note FROM watchlist").fetchall()
    conn.close()
    pushed = []
    for r in all_local:
        if r["stock_id"] not in sb_ids:
            ok = sb.wl_add(r["stock_id"], r["name"] or "", r["added_at"] or "", r["note"] or "")
            if ok:
                pushed.append(r["stock_id"])
    return {"ok": True, "pushed": pushed, "total_local": len(all_local), "already_in_sb": len(sb_ids)}

@app.get("/api/watchlist/debug")
def api_watchlist_debug():
    """診斷：列出本地 SQLite 全部觀察清單 + Supabase 清單 + price_daily 有快取的股票"""
    conn = get_conn()
    local_rows = conn.execute("SELECT stock_id, name, added_at, note FROM watchlist ORDER BY added_at").fetchall()
    # price_daily 裡有快取的股票（可能曾被觀察）
    cached_stocks = conn.execute(
        "SELECT stock_id, COUNT(*) as days, MAX(date) as last_date FROM price_daily GROUP BY stock_id ORDER BY last_date DESC"
    ).fetchall()
    conn.close()
    sb_rows = sb.wl_list() or []
    return {
        "local_sqlite": [dict(r) for r in local_rows],
        "supabase": sb_rows,
        "price_daily_cached": [dict(r) for r in cached_stocks[:50]],
    }

@app.get("/api/sj/status")
def sj_status(days: int = 0):
    """B189 永豐連線狀態：有沒有登入、今天流量、每個功能這次用哪個來源（不含金鑰）；days＝附最近幾天的流量紀錄（B289）"""
    import sj_client as _sj
    return _sj.status(min(max(days, 0), 14))


@app.get("/api/server/time")
def api_server_time():
    """回傳伺服器當前時間（UTC 與台灣時間）"""
    from datetime import datetime, timezone, timedelta
    tw_tz = timezone(timedelta(hours=8))
    now_utc = datetime.now(timezone.utc)
    now_tw = datetime.now(tw_tz)
    return {
        "utc": now_utc.strftime("%Y-%m-%d %H:%M:%S"),
        "taiwan": now_tw.strftime("%Y-%m-%d %H:%M:%S"),
        "is_trading_hours": _is_tw_trading_hours(),
    }

async def _indices_fetch() -> dict:
    """市場指數列：加權指數、上櫃指數、台指近、金融近、電子近（實際去外面抓；加權／上櫃 與 期貨 兩組並行，PLAN-B77 C1）"""
    result = {
        "taiex": {"name": "加權指數", "price": None, "change_pct": None},
        "otc":   {"name": "上櫃指數",  "price": None, "change_pct": None},
        "tx":    {"name": "台指近",    "price": None, "change_pct": None},
        "tf":    {"name": "金融近",    "price": None, "change_pct": None},
        "te":    {"name": "電子近",    "price": None, "change_pct": None},
    }
    UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"

    async def _grp_index():      # 加權、上櫃（MIS → 櫃買 MIS → 櫃買 OpenAPI → Yahoo）
        # ── 1. TWSE MIS 加權 + 上櫃 ──
        MIS_BASE = "https://mis.twse.com.tw"
        try:
            async with httpx.AsyncClient(
                timeout=12, follow_redirects=True, verify=False,
                headers={"User-Agent": UA, "Accept-Language": "zh-TW,zh;q=0.9"},
            ) as client:
                try:
                    await client.get(f"{MIS_BASE}/stock/index.jsp", timeout=8)
                except Exception:
                    pass
                r = await client.get(
                    f"{MIS_BASE}/stock/api/getStockInfo.jsp",
                    headers={
                        "Accept": "application/json, text/javascript, */*; q=0.01",
                        "Referer": f"{MIS_BASE}/stock/index.jsp",
                        "X-Requested-With": "XMLHttpRequest",
                    },
                    params={
                        "ex_ch": "tse_t00.tw|otc_o00.tw",
                        "json": "1", "delay": "0",
                        "_": str(int(_time.time() * 1000)),
                    },
                )
                for item in r.json().get("msgArray", []):
                    code = item.get("c", "")
                    z = _sf_price(item.get("z"))
                    y = _sf_price(item.get("y"))
                    if y and y > 0:
                        price = z if z else y
                        pct = round((z - y) / y * 100, 2) if z else None
                        key = "taiex" if code == "t00" else ("otc" if code == "o00" else None)
                        if key:
                            result[key].update({"price": round(price, 2), "change_pct": pct})
        except Exception as e:
            print(f"[indices] TWSE MIS 失敗: {e}")

        # ── 1.5. TPEX MIS 上櫃指數（TWSE MIS 雲端 IP 常被擋時備援）──
        if result["otc"]["price"] is None:
            try:
                async with httpx.AsyncClient(
                    timeout=8, follow_redirects=True, verify=False,
                    headers={"User-Agent": UA},
                ) as tpex_mis:
                    try:
                        await tpex_mis.get("https://mis.tpex.org.tw/", timeout=5)
                    except Exception:
                        pass
                    r_tpex = await tpex_mis.get(
                        "https://mis.tpex.org.tw/api/getStockInfo.php",
                        params={
                            "ex_ch": "otc_o00.tw",
                            "json": "1", "delay": "0",
                            "_": str(int(_time.time() * 1000)),
                        },
                        headers={"Referer": "https://mis.tpex.org.tw/"},
                    )
                    for item in r_tpex.json().get("msgArray", []):
                        z = _sf_price(item.get("z"))
                        y = _sf_price(item.get("y"))
                        if y and y > 0:
                            price = z if z else y
                            pct = round((z - y) / y * 100, 2) if z else None
                            result["otc"].update({"price": round(price, 2), "change_pct": pct})
            except Exception as _tpex_mis_e:
                print(f"[indices] TPEX MIS 失敗: {_tpex_mis_e}")

        # ── 4. TPEX OpenAPI 備援：上櫃加權指數（TPEX_Indexes，盤後更新）──
        try:
            if result["otc"]["price"] is None:
                async with httpx.AsyncClient(timeout=10, verify=False, follow_redirects=True,
                    headers={"User-Agent": UA}) as tpex_c:
                    _tpex_r = await tpex_c.get(
                        "https://www.tpex.org.tw/openapi/v1/TPEX_Indexes",
                        timeout=8,
                    )
                    if _tpex_r.status_code == 200:
                        _tpex_rows = _tpex_r.json() or []
                        # 取最近 2 筆（rows 已按日期排序，取最後 2 筆）
                        _recent = _tpex_rows[-2:] if len(_tpex_rows) >= 2 else _tpex_rows
                        def _parse_tpex_idx_val(row):
                            for _k in ["CloseIndex", "WeightedIndex", "上市(OTC)加權指數",
                                       "OtcWeightedIndex", "Index", "Close"]:
                                _raw = str(row.get(_k, "")).replace(",", "").strip()
                                if _raw and _raw not in ("", "-", "--"):
                                    try:
                                        _v = float(_raw)
                                        if _v > 0:
                                            return _v
                                    except Exception:
                                        pass
                            return None
                        if _recent:
                            _price_otc = _parse_tpex_idx_val(_recent[-1])
                            _pct_otc   = None
                            if len(_recent) >= 2 and _price_otc:
                                _prev_otc = _parse_tpex_idx_val(_recent[-2])
                                if _prev_otc and _prev_otc > 0:
                                    _pct_otc = round((_price_otc - _prev_otc) / _prev_otc * 100, 2)
                            if _price_otc:
                                result["otc"].update({"price": round(_price_otc, 2), "change_pct": _pct_otc, "name": "上櫃指數(收盤)"})
        except Exception as _tpex_e:
            print(f"[indices] TPEX openapi 失敗: {_tpex_e}")

        # ── 5. Yahoo Finance 備援：OTC 上櫃指數（多 ticker 輪試，注意不要預編碼 ^ 符號）──
        _OTC_TICKERS = ["^TWOII", "^TWOTC", "^TWO"]  # 不預編碼，httpx 自動處理
        try:
            if result["otc"]["price"] is None:
                async with httpx.AsyncClient(timeout=10, verify=False, follow_redirects=True,
                    headers={"User-Agent": UA, "Accept": "application/json"}) as yc_otc:
                    for _ticker in _OTC_TICKERS:
                        try:
                            yr_otc = await yc_otc.get(
                                "https://query1.finance.yahoo.com/v8/finance/chart/" + _ticker.replace("^", "%5E"),
                                params={"interval": "1d", "range": "5d"},
                            )
                            if yr_otc.status_code != 200:
                                continue
                            res_otc = (yr_otc.json().get("chart", {}).get("result") or [])
                            if not res_otc:
                                continue
                            closes_otc = res_otc[0]["indicators"]["quote"][0].get("close", [])
                            closes_otc = [c for c in closes_otc if c]
                            if len(closes_otc) >= 2:
                                price_otc = round(float(closes_otc[-1]), 2)
                                prev_otc  = round(float(closes_otc[-2]), 2)
                                pct_otc   = round((price_otc - prev_otc) / prev_otc * 100, 2) if prev_otc else None
                                result["otc"].update({"price": price_otc, "change_pct": pct_otc, "name": "上櫃指數(延遲)"})
                                break  # 成功拿到，停止輪試
                        except Exception:
                            continue
        except Exception:
            pass


    async def _grp_futures():    # 台指近、金融近、電子近（期交所 MIS → Yahoo 近似 → FinMind）
        # ── 2. TAIFEX MIS 台指近 / 金融近 / 電子近 ──
        try:
            async with httpx.AsyncClient(
                timeout=10, follow_redirects=True,
                headers={
                    "User-Agent": UA,
                    "Referer": "https://mis.taifex.com.tw/",
                    "Accept": "application/json, */*",
                },
            ) as client:
                quotes = []
                for market_type in ["0", "1"]:   # 0=日盤, 1=夜盤
                    try:
                        r = await client.get(
                            "https://mis.taifex.com.tw/futures/api/getQuoteList",
                            params={"MarketType": market_type},
                        )
                        if r.status_code == 200:
                            ql = r.json().get("RtData", {}).get("QuoteList", [])
                            if ql:
                                quotes = ql
                                break
                    except Exception:
                        pass

                # 找各商品的近月合約（最早到期 = CID 字典序最小）
                _near: dict[str, dict] = {}
                for q in quotes:
                    cid = q.get("CID", "")
                    for prod, key in [("TX", "tx"), ("TF", "tf"), ("TE", "te")]:
                        if cid.startswith(prod) and len(cid) > len(prod):
                            rest = cid[len(prod):]
                            # skip 選擇權 (O...) and 永續 (AM...)
                            if rest.startswith("O") or rest.startswith("AM"):
                                continue
                            if key not in _near or cid < _near[key].get("CID", "zzzz"):
                                _near[key] = q
                            break
                for key, q in _near.items():
                    try:
                        # 優先取成交價, 依序 fallback 到 SettlementPrice / ReferencePrice (昨結)
                        price_s = (q.get("LastPrice") or q.get("MatchPrice") or
                                   q.get("ClosingPrice") or q.get("SettlementPrice") or "")
                        price_s = price_s.strip() if isinstance(price_s, str) else ""
                        ref_s   = (q.get("ReferencePrice") or "").strip()
                        price = float(price_s.replace(",", "")) if price_s and price_s != "-" else None
                        ref   = float(ref_s.replace(",", ""))   if ref_s   and ref_s   != "-" else None
                        if price and ref and ref > 0:
                            pct = round((price - ref) / ref * 100, 2)
                            result[key].update({"price": price, "change_pct": pct})
                        elif price:
                            result[key].update({"price": price, "change_pct": None})
                    except Exception:
                        pass
        except Exception as e:
            print(f"[indices] TAIFEX MIS 失敗: {e}")

        # B174 用戶 12/10 截圖：上面那個 GET 從雲端常常失敗，以前就拿「加權指數」冒充台指近（38,880 跟加權一模一樣）→
        # 改用大盤解析在用的期交所 MIS（POST，台指 TXF／金融 TFF／電子 TEF）；台指還抓不到就用大盤解析的最新價；都沒有就顯示「—」，不再用加權冒充
        try:
            from wave import futdata as _WFD
            for key, cid in (("tx", "TXF"), ("tf", "FXF"), ("te", "EXF")):
                if result[key]["price"] is not None:
                    continue
                try:
                    q = await asyncio.to_thread(_WFD.fetch_taifex_quote, None, None, cid)
                except Exception as _qe:      # noqa: BLE001
                    q = None
                    print(f"[indices] 期交所 MIS {cid} 失敗: {_qe}")
                if q and q.get("price"):
                    ref = q.get("ref")
                    result[key].update({"price": q["price"], "change_pct": round((q["price"] - ref) / ref * 100, 2) if ref else None})
            if result["tx"]["price"] is None:
                from wave import service as _WS
                sd = ((_WS._cache.get("TX") or {}).get("data")) or _WS.last_good("TX")
                if sd and sd.get("price"):
                    cur = (sd.get("sess") or {}).get("cur") or {}
                    result["tx"].update({"price": round(float(sd["price"])), "change_pct": cur.get("chg_pct", sd.get("chg_pct"))})
        except Exception as _fe:      # noqa: BLE001
            print(f"[indices] 期貨備援失敗: {_fe}")

        # ── 3. FinMind 備援：TF/TE 最近日收盤 ──
        import datetime as _dt_idx
        _FM_TOKEN_IDX = _FINMIND_TOKEN
        missing_fut = [k for k in ("tf", "te") if result[k]["price"] is None]
        if missing_fut:
            start_fm = (_dt_idx.datetime.now(_dt_idx.timezone(_dt_idx.timedelta(hours=8))).date() - _dt_idx.timedelta(days=10)).strftime("%Y-%m-%d")
            prod_map = {"tf": "TF", "te": "TE"}
            try:
                async with httpx.AsyncClient(timeout=12, verify=False, follow_redirects=True) as fm_c:
                    for key in missing_fut:
                        try:
                            fm_r = await fm_c.get(
                                "https://api.finmindtrade.com/api/v4/data",
                                params={"dataset": "TaiwanFuturesDaily",
                                        "data_id": prod_map[key],
                                        "start_date": start_fm,
                                        "token": _FM_TOKEN_IDX},
                            )
                            if fm_r.status_code == 429:
                                print(f"[indices] FinMind rate-limit for {key}")
                                continue
                            rows = fm_r.json().get("data", [])
                            if not rows:
                                continue
                            # 取最新日期的近月合約 (contract_date 最小即近月)
                            latest_date = max(r.get("date", "") for r in rows)
                            today_rows = [r for r in rows if r.get("date") == latest_date]
                            today_rows.sort(key=lambda r: r.get("contract_date", ""))
                            near = today_rows[0] if today_rows else rows[-1]
                            # 優先 close，備援 settlement_price
                            raw_price = near.get("close") or near.get("settlement_price")
                            try:
                                price = float(str(raw_price).replace(",", "")) if raw_price else None
                            except (ValueError, TypeError):
                                price = None
                            if not price:
                                continue
                            # 昨收：同合約前一日
                            cdate = near.get("contract_date")
                            prev_rows = [r for r in rows
                                         if r.get("contract_date") == cdate
                                         and r.get("date", "") < latest_date]
                            raw_prev = None
                            if prev_rows:
                                raw_prev = prev_rows[-1].get("close") or prev_rows[-1].get("settlement_price")
                            try:
                                prev_c = float(str(raw_prev).replace(",", "")) if raw_prev else None
                            except (ValueError, TypeError):
                                prev_c = None
                            pct = round((price - prev_c) / prev_c * 100, 2) if prev_c and prev_c > 0 else None
                            result[key].update({"price": price, "change_pct": pct})
                        except Exception as _fe:
                            print(f"[indices] FinMind {key} 備援失敗: {_fe}")
            except Exception as _e:
                print(f"[indices] FinMind 備援區塊失敗: {_e}")


    await asyncio.gather(_grp_index(), _grp_futures())
    return result


# ── 指數列伺服器快取（PLAN-B77 C1）：以前每個開著的分頁每 10 秒各打一次外部（MIS 暖機＋MIS＋期交所日盤／夜盤，1～1.7 秒）
_IDX = {"t": 0.0, "data": None}
_IDX_LOCK = None


def _idx_ttl(now=None) -> int:
    """交易時段（08:45～13:45 現貨、15:00～隔天 05:00 期貨夜盤）8 秒；其他 60 秒"""
    now = now or datetime.now(timezone(timedelta(hours=8)))
    m = now.hour * 60 + now.minute
    wd = now.weekday()
    day_session = wd < 5 and 525 <= m <= 825
    night = (wd < 5 and m >= 900) or (1 <= wd <= 5 and m <= 300)
    return 8 if (day_session or night) else 60


async def _indices_get(force: bool = False) -> dict:
    """單飛：同時很多請求只有一個去外面抓，其他等它；失敗回上一份並標 stale"""
    global _IDX_LOCK
    import time as _t
    if _IDX_LOCK is None:
        _IDX_LOCK = asyncio.Lock()
    if not force and _IDX["data"] is not None and _t.time() - _IDX["t"] < _idx_ttl():
        return _IDX["data"]
    t_call = _t.time()
    async with _IDX_LOCK:
        if not force and _IDX["data"] is not None and _IDX["t"] >= t_call:
            return _IDX["data"]                    # 等鎖時別人剛抓好
        try:
            data = await _indices_fetch()
            if any((v or {}).get("price") is not None for v in data.values()) or _IDX["data"] is None:
                _IDX.update(t=_t.time(), data=data)
            else:                                   # 全部抓不到 → 回上一份，標 stale
                _IDX["t"] = _t.time()
                _IDX["data"] = {**_IDX["data"], "_stale": True}
        except Exception as e:      # noqa: BLE001
            print(f"[indices] 失敗：{e}")
            if _IDX["data"] is None:
                raise
            _IDX["t"] = _t.time()
    return _IDX["data"]


@app.get("/api/indices")
async def api_indices():
    """市場指數列：加權指數、上櫃指數、台指近、金融近、電子近（伺服器快取，PLAN-B77 C1）"""
    d = await _indices_get()
    return {k: v for k, v in d.items() if not k.startswith("_")}


@app.get("/api/watchlist/prices")
async def api_watchlist_prices():
    """
    輕量端點，供自動刷新用。
    先用鉅亨／Yahoo奇摩股市（跟看盤軟體一樣的最後成交價，盤中盤後都適用）；抓不到的才走舊備援：
    盤中（09:00~13:35）→ TWSE MIS 即時報價
    盤後 / 假日       → Yahoo Finance 收盤價
    """
    from yahoo_price import get_stock_list
    conn = get_conn()
    rows = conn.execute("SELECT stock_id FROM watchlist").fetchall()
    conn.close()
    if not rows:
        return {}
    stocks_df = get_stock_list()
    mkt_map = dict(zip(stocks_df["stock_id"], stocks_df["type"]))
    stock_ids = [r["stock_id"] for r in rows]

    result = await _fetch_rt_quotes(stock_ids, mkt_map)
    for sid, q in result.items():
        bb = _bb_live(sid, q["close"], q.get("date"))
        if bb is not None:
            q["bb_score"] = bb
        ms = _mslope_live(sid, q["close"], q.get("date"))
        if ms is not None:
            q["mslope"], q["ms"] = ms["slope"], ms
    missing = [sid for sid in stock_ids if sid not in result]
    if missing:
        old = await _watchlist_prices_fallback(missing, mkt_map)
        result.update({k: v for k, v in old.items() if k in missing})
    return result


async def _watchlist_prices_fallback(stock_ids: list, mkt_map: dict) -> dict:
    """舊的現價來源（鉅亨／Yahoo奇摩都抓不到時才用）"""
    from yahoo_price import fetch_prices_for_stocks
    if _is_tw_trading_hours():
        mis_result = await _fetch_mis_prices(stock_ids, mkt_map)
        # MIS 抓不到 z（低量股 / 上櫃不穩定）→ Yahoo 補最後成交價（15分鐘延遲但是今天的價）
        missing = [sid for sid in stock_ids if mis_result.get(sid, {}).get("change_pct") is None]
        if missing:
            stock_list = [(sid, mkt_map.get(sid, "twse")) for sid in missing]
            yahoo_result = await fetch_prices_for_stocks(stock_list)
            mis_result.update(yahoo_result)
        return mis_result
    else:
        # 盤後：Yahoo → MIS 昨收 → FinMind 三層兜底
        stock_list = [(sid, mkt_map.get(sid, "twse")) for sid in stock_ids]
        yahoo_result = await fetch_prices_for_stocks(stock_list)
        missing_after = [sid for sid in stock_ids if sid not in yahoo_result]
        if missing_after:
            mis_fallback = await _fetch_mis_prices(missing_after, mkt_map)
            for sid, info in mis_fallback.items():
                if sid not in yahoo_result:
                    yahoo_result[sid] = info
        still_missing = [sid for sid in stock_ids if sid not in yahoo_result]
        if still_missing:
            fm_fallback = await _fetch_finmind_prices(still_missing)
            yahoo_result.update(fm_fallback)
        return yahoo_result

async def _deep_news(stock_id: str, name: str = "") -> dict:
    """新聞：Google News RSS → cnyes → Yahoo Finance 多重 fallback
    B70：用「股名 代號」查、Google 加 when:30d，只留 30 天內（沒有日期的放最後），新到舊"""
    import xml.etree.ElementTree as ET
    from datetime import datetime, timezone
    from email.utils import parsedate_to_datetime

    _hdrs = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}

    async with httpx.AsyncClient(timeout=12, headers=_hdrs, follow_redirects=True) as c:
        # ── Strategy 1: Google News RSS（最豐富，不需 API key）──
        try:
            q = f"{name} {stock_id}".strip() if name and name != stock_id else stock_id
            r = await c.get(
                "https://news.google.com/rss/search",
                params={"q": f"{q} when:30d", "hl": "zh-TW", "gl": "TW", "ceid": "TW:zh-Hant"},
            )
            if not (r.is_success and "<item>" in r.text):      # when: 沒效／沒結果 → 不限天數，下面用 pubDate 過濾
                r = await c.get("https://news.google.com/rss/search",
                                params={"q": q, "hl": "zh-TW", "gl": "TW", "ceid": "TW:zh-Hant"})
            if r.is_success and r.text.strip().startswith("<"):
                root = ET.fromstring(r.text)
                items = []
                _cut = (datetime.now(timezone(timedelta(hours=8))) - timedelta(days=30)).strftime("%Y-%m-%d")   # 台灣時間
                for item in root.findall(".//item")[:20]:
                    title = (item.findtext("title") or "").strip()
                    if not title or title.lower() == stock_id:
                        continue
                    link  = (item.findtext("link") or "").strip()
                    pub   = item.findtext("pubDate") or ""
                    src   = item.findtext("source") or "Google News"
                    date_str = ""
                    if pub:
                        try:
                            date_str = parsedate_to_datetime(pub).astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")     # 台灣時間（B238）
                        except Exception:
                            pass
                    if date_str and date_str < _cut:
                        continue
                    items.append({"title": title, "publisher": src, "link": link, "date": date_str})
                if items:
                    items.sort(key=lambda x: x.get("date") or "", reverse=True)
                    return {"items": items[:8]}
        except Exception as _e:
            log.warning(f"[deep_news] Google RSS {stock_id}: {_e}")

        # ── Strategy 2: 鉅亨網 cnyes API ──
        try:
            r = await c.get(
                "https://api.cnyes.com/media/api/v1/newslist/search",
                params={"term": name if name and name != stock_id else stock_id, "limit": "8"},
            )
            if r.is_success:
                body = r.json()
                news_data = body.get("items", {}).get("data", [])
                items = []
                for n in news_data[:6]:
                    title = n.get("title", "")
                    if not title:
                        continue
                    ts = n.get("publishAt", 0)
                    date_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d") if ts else ""
                    nid = n.get("newsId", "")
                    items.append({
                        "title": title,
                        "publisher": "鉅亨網",
                        "link": f"https://news.cnyes.com/news/id/{nid}" if nid else "",
                        "date": date_str,
                    })
                if items:
                    items.sort(key=lambda x: x.get("date") or "", reverse=True)
                    return {"items": items}
        except Exception as _e:
            log.warning(f"[deep_news] cnyes {stock_id}: {_e}")

        # ── Strategy 3: Yahoo Finance v1 search（原有，最後兜底）──
        for host, q in [("query1", f"{stock_id}.TW"), ("query2", f"{stock_id}.TW")]:
            try:
                r = await c.get(
                    f"https://{host}.finance.yahoo.com/v1/finance/search",
                    params={"q": q, "newsCount": "5", "quotesCount": "0"},
                )
                if not r.is_success:
                    continue
                items_raw = r.json().get("news", [])
                if not isinstance(items_raw, list):
                    continue
                items = []
                for n in items_raw[:5]:
                    title = n.get("title", "")
                    if not title:
                        continue
                    ts = n.get("providerPublishTime")
                    date_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d") if ts else ""
                    items.append({"title": title, "publisher": n.get("publisher", ""), "link": n.get("link", ""), "date": date_str})
                if items:
                    items.sort(key=lambda x: x.get("date") or "", reverse=True)
                    return {"items": items}
            except Exception:
                continue

    return {"items": []}


@app.get("/api/stock/{stock_id}/deep-analysis")
async def api_stock_deep_analysis(stock_id: str, fresh: int = 0):
    """
    股票深度分析（PLAN-DEEP2）：綜合評價＋關鍵價位＋技術／籌碼／基本／財務／新聞／產業
    資料：K 線同關鍵價位（_fetch_for_scan）；法人／融資券＝本機每日表（chip_course），不夠才 FinMind；
    估值／營收／損益／股本＝證交所・櫃買官方整包表（deep_data）；評價＝deep_verdict（技術已回測，其他參考）
    fresh=1：清掉這檔的 FinMind 與關鍵價位快取（官方整包表超過 30 分鐘才重抓）
    """
    sid = _check_sid(stock_id)
    try:
        data = await _api_stock_deep_analysis_impl(sid, bool(fresh))
        return JSONResponse(content=_sanitize_for_json(data))
    except HTTPException:
        raise
    except Exception as e:
        log.exception(f"[deep-analysis] {sid}: {repr(e)}")
        raise HTTPException(status_code=500, detail=repr(e))


@app.get("/api/stock/{stock_id}/deep-more")
def api_stock_deep_more(stock_id: str, part: str, fresh: int = 0):
    """深度分析「基本／財務／新聞／產業」的加強資料（B238，deep_more.py）：點到分頁才抓"""
    import deep_more
    sid = _check_sid(stock_id)
    if part not in ("fund", "fin", "news", "sec"):
        raise HTTPException(400, "part 只能是 fund／fin／news／sec")
    try:
        if part == "fin":
            return JSONResponse(content=_sanitize_for_json(deep_more.fin(sid, bool(fresh))))
        from yahoo_price import get_stock_list, stock_name_market
        st = get_stock_list()
        row = st[st["stock_id"] == sid]
        name, mkt = (str(row.iloc[0]["stock_name"]), str(row.iloc[0]["type"])) if len(row) else stock_name_market(sid)
        mkt = str(mkt or "twse")
        if part == "sec":
            return JSONResponse(content=_sanitize_for_json(deep_more.sec(sid, mkt, bool(fresh)) or {}))
        df = _fetch_kline(sid, mkt)
        days, closes = [], []
        if df is not None and len(df):
            for d, c in zip(df["date"].astype(str), df["close"]):
                d = d.replace("-", "")[:8]
                if c and c == c:
                    days.append(f"{d[:4]}-{d[4:6]}-{d[6:]}")
                    closes.append(float(c))
        if part == "fund":
            return JSONResponse(content=_sanitize_for_json(deep_more.fund(sid, closes[-1] if closes else None, dict(zip(days[-10:], closes[-10:])), bool(fresh))))
        return JSONResponse(content=_sanitize_for_json(deep_more.news(sid, name or sid, days[-70:], closes[-70:], bool(fresh))))
    except Exception as e:
        log.exception(f"[deep-more] {sid} {part}")
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}")


@app.get("/api/stock/{stock_id}/announce")
def api_stock_announce(stock_id: str, d: str, n: str, m: str):
    """重大訊息全文（公開資訊觀測站）；d＝enterDate（民國 7 碼）、n＝序號、m＝市場"""
    import deep_more
    sid = _check_sid(stock_id)
    if not (_re_wl.fullmatch(r"\d{7}", d) and _re_wl.fullmatch(r"\d{1,4}", n) and _re_wl.fullmatch(r"[a-z]{2,5}", m)):
        raise HTTPException(400, "參數不對")
    return {"text": deep_more.announce_text(sid, d, n, m)}


def _deep_sector(stock_id: str, last_price_date: str | None, dates: list) -> dict | None:
    """所屬產業與 20 日強度名次；sector_daily 最新日距今超過 5 個交易日 → stale（評分不計）"""
    try:
        from sector.db import db as sector_db
        with sector_db() as sconn:
            map_row = sconn.execute("SELECT sector_id FROM stock_sector_map WHERE stock_id=? "
                                    "ORDER BY effective_date DESC LIMIT 1", (stock_id,)).fetchone()
            if not map_row:
                return None
            sec = map_row["sector_id"]
            s_row = sconn.execute("SELECT sector_name FROM sector_master WHERE sector_id=?", (sec,)).fetchone()
            ld = (sconn.execute("SELECT MAX(observation_date) AS d FROM sector_daily").fetchone() or {"d": None})["d"]
            rank_row = sconn.execute("SELECT relative_rank_5d, relative_rank_20d FROM sector_daily "
                                     "WHERE sector_id=? AND observation_date=?", (sec, ld)).fetchone() if ld else None
            total = sconn.execute("SELECT COUNT(*) AS n FROM sector_daily WHERE observation_date=?", (ld,)).fetchone()["n"] if ld else 0
    except Exception:
        return None
    ldn = str(ld or "").replace("-", "")
    behind = sum(1 for d in dates if str(d) > ldn) if ldn else 99
    return {"sector_id": sec, "sector_name": s_row["sector_name"] if s_row else sec,
            "rank5d": rank_row["relative_rank_5d"] if rank_row else None,
            "rank20d": rank_row["relative_rank_20d"] if rank_row else None,
            "total": total, "date": ld, "stale": behind > 5}


def _deep_maint(sid: str, close):
    """🩸 個股融資維持率（估計，margin_maint.py）；沒有融資資料回 None"""
    import margin_maint as _mm
    return _mm.estimate_one(sid, close)


def _deep_market_regime() -> dict | None:
    """總經面板最新一天的大盤狀態（只顯示，不計分）"""
    try:
        from regime.db import DB_PATH as _RDB
        c = sqlite3.connect(str(_RDB), timeout=5.0)
        r = c.execute("SELECT date, regime_label FROM factors WHERE regime_label IS NOT NULL AND regime_label != '' "
                      "ORDER BY date DESC LIMIT 1").fetchone()
        c.close()
        from regime.factor import tw_label
        return {"date": r[0], "label": tw_label(r[1])} if r else None   # 燈號換台股慣例（多＝🔴、空＝🟢）
    except Exception:
        return None


def _deep_strategies_today(stock_id: str) -> dict:
    """最近一次全市場掃描命中的策略（key＋名稱）"""
    try:
        from yahoo_price import get_scan_results, get_scan_status
        from scanner import STRATEGIES
        hits = [k for k, rows in (get_scan_results() or {}).items()
                if any(str(r.get("stock_id")) == stock_id for r in rows or [])]
        return {"date": (get_scan_status() or {}).get("target_date"),
                "items": [{"key": k, "label": STRATEGIES.get(k, k)} for k in hits]}
    except Exception:
        return {"date": None, "items": []}


async def _api_stock_deep_analysis_impl(stock_id: str, fresh: bool = False, return_df: bool = False):
    """return_df=True → (資料, 日 K DataFrame)；AI 解盤要用同一份日 K 做近 30 日表"""
    import math
    import pandas as pd
    from scanner import calc_macd, calc_bb_score, calc_bb_bands, classify_stage, _change_pct
    from yahoo_price import get_stock_list
    import deep_data
    import deep_patterns
    import deep_verdict

    try:
        stocks_df = get_stock_list()
        name_map = dict(zip(stocks_df["stock_id"], stocks_df["stock_name"]))
        mkt_map = dict(zip(stocks_df["stock_id"], stocks_df["type"]))
    except Exception:
        name_map, mkt_map = {}, {}
    stock_name = name_map.get(stock_id)
    mkt = mkt_map.get(stock_id)
    if not stock_name:                        # ETF／新上市：stocks.csv 沒有 → 官方收盤表（B69）
        from yahoo_price import stock_name_market
        _n, _m = await asyncio.to_thread(stock_name_market, stock_id)
        stock_name, mkt = _n or stock_id, mkt or _m
    mkt = str(mkt or "twse")
    if fresh:
        _levels_cache.pop(stock_id, None)
        deep_data.clear_stock_cache(stock_id)

    # ── K 線：跟關鍵價位同一個來源（快取優先、落後目標日才打 Yahoo）──
    try:
        df = await asyncio.to_thread(_fetch_kline, stock_id, mkt)
    except Exception:
        df = None
    if df is None or len(df) < 10:
        err = {"error": "price_unavailable",
               "detail": f"{stock_id} 價格資料不足（建議先執行「全系統更新」補齊歷史資料）"}
        return (err, None) if return_df else err
    df = df.copy()
    df.columns = [c.lower() for c in df.columns]
    df = df.dropna(subset=["close"]).reset_index(drop=True)
    closes = df["close"].astype(float)
    volumes = deep_verdict.lots_volume(df["volume"].astype(float))     # 舊列可能存成「股」
    tc = float(closes.iloc[-1])
    dates = [str(x) for x in df["date"].tolist()] if "date" in df.columns else []

    # ── 技術指標（技術 tab 顯示用）──
    dif1, dea1, osc1 = calc_macd(closes, 12, 26, 9)
    dif_v, dea_v, osc_v = float(dif1.iloc[-1]), float(dea1.iloc[-1]), float(osc1.iloc[-1])
    macd_big = None
    if len(df) >= 235:
        dif2, dea2, osc2 = calc_macd(closes, 108, 216, 18)
        macd_big = {k: _safe_num(round(float(x.iloc[-1]), 4)) for k, x in (("dif", dif2), ("dea", dea2), ("osc", osc2))}
    macd_signal = ("多" if dif_v > 0 and dea_v > 0 and osc_v > 0 else "偏多" if dif_v > 0 and dea_v > 0 else
                   "空" if dif_v < 0 and dea_v < 0 and osc_v < 0 else "偏空" if dif_v < 0 and dea_v < 0 else "震盪")
    ma = {k: (float(closes.rolling(k).mean().iloc[-1]) if len(df) >= k else None) for k in (10, 20, 60)}
    vol_today = float(volumes.iloc[-1]) if len(volumes) and math.isfinite(float(volumes.iloc[-1])) else 0.0
    vol_prev = float(volumes.iloc[-2]) if len(volumes) > 1 else 0.0
    vol_5d = float(volumes.iloc[-5:].mean()) if len(volumes) >= 5 else vol_today
    ts = deep_verdict.tech_series(df)
    trow = ts.iloc[-1]
    raw, _ = deep_verdict.tech_raw(trow) if len(df) >= deep_verdict.MIN_BARS else (None, None)

    def _f(x, nd=4):
        try:
            x = float(x)
        except (TypeError, ValueError):
            return None
        return round(x, nd) if math.isfinite(x) else None

    # ── 其他資料並行抓（單一來源失敗不影響其他）──
    def _levels():
        return _levels_with_ref(stock_id, _watch_refs([stock_id]), fresh)

    def _kpct():
        from tdcc_chip import get_tdcc_data
        return (get_tdcc_data() or {}).get(stock_id)

    jobs = [asyncio.to_thread(_levels),
            asyncio.to_thread(deep_data.chip, stock_id, fresh),
            asyncio.to_thread(deep_data.valuation, stock_id, tc, mkt, fresh),
            asyncio.to_thread(deep_data.revenue, stock_id, mkt, fresh),
            asyncio.to_thread(deep_data.income, stock_id, mkt, fresh),
            asyncio.to_thread(deep_data.eps_history, stock_id, fresh),
            _deep_news(stock_id, stock_name),
            asyncio.to_thread(deep_data.revenue_history, stock_id, fresh),
            asyncio.to_thread(_deep_sector, stock_id, dates[-1] if dates else None, dates[-30:]),
            asyncio.to_thread(_kpct),
            asyncio.to_thread(_deep_strategies_today, stock_id),
            asyncio.to_thread(_deep_market_regime),
            asyncio.to_thread(_deep_maint, stock_id, tc)]
    res = await asyncio.gather(*jobs, return_exceptions=True)
    for i, r in enumerate(res):
        if isinstance(r, BaseException):
            log.warning(f"[deep-analysis] {stock_id} job {i}: {type(r).__name__} {r}")
    (levels, chip, val, rev, inc, eps_hist, news, rev_hist, sector, kp, strats, regime, maint) = (
        None if isinstance(r, BaseException) else r for r in res)
    if chip is None:
        chip = {"error": "籌碼資料讀取失敗"}
    if maint:
        chip["maint"] = maint                                   # 🩸 融資維持率（估計）＋近 60 天走勢
    kpct_change = (kp or {}).get("change")
    vol_sum = float(volumes.tail(int(chip.get("days") or 0)).sum()) if not chip.get("error") else None

    verdict = deep_verdict.verdict(trow, chip=chip, vol_sum=vol_sum, kpct_change=kpct_change, rev=rev, inc=inc,
                                   val=val, sector=sector, levels=levels)
    if isinstance(levels, dict) and levels.get("error"):
        levels = None
    if verdict.get("ok"):
        verdict["market"] = regime

    # ── 宏爺：K 線型態（近 3 根）＋MA20／MA100 格局，附回測（deep_patterns，B67）──
    kbars = deep_patterns.kbar_chain(df, 5)                      # B70：3 → 5 根
    weekly = deep_patterns.weekly_chain(df, 4)                   # B70：週 K 近 4 週（本週未走完標 partial）
    trend = deep_patterns.trend_info(df)
    if trend:
        trend["stat"] = deep_patterns.box_stat(trend["box"], (verdict.get("bucket") or {}).get("key"))
    full_w = [w for w in weekly if not w.get("partial")]
    kws = deep_patterns.kbar_w_stat(full_w[-1]["type"], trow["pos52"]) if full_w else None
    if kws:
        kws["type"] = full_w[-1]["type"]
    # ── B93 她 11/4 的方法：波段結構（大級＝日 K 中級、小級＝日 K 小級；大中小＋兩道關卡＋第二隻腳）──
    try:
        import stock_wave
        wave_struct = stock_wave.analyze_daily(df, tc)
    except Exception as _we:                                  # noqa: BLE001  算不出來不影響其他
        print(f"[deep] 波段結構 {stock_id}: {_we}")
        wave_struct = None
    patterns = {"kbars": kbars, "weekly": weekly, "kbar_w_stat": kws, "trend": trend, "period": deep_patterns.HONGYE_PERIOD,
                "box_all": {k: v[1] for k, v in deep_patterns.BOX_STATS.items()},
                "kbar_stat": deep_patterns.kbar_stat(kbars[-1]["type"], trow["pos52"]) if kbars else None}

    data = {
        "stock_id": stock_id,
        "name": stock_name,
        "market": mkt,
        "technical": {
            "date": dates[-1] if dates else None,
            "close": _safe_num(tc),
            "change_pct": _safe_num(_change_pct(df)),
            "volume": int(vol_today),
            "vol_ratio": _f(vol_today / vol_prev, 2) if vol_prev > 0 else None,
            "vol_vs_5d": _f(vol_today / vol_5d, 2) if vol_5d > 0 else None,
            "vol20": _f(trow["vol20"], 0),
            "bb_score": _safe_num(calc_bb_score(df)),
            "bb": calc_bb_bands(df),
            "stage": classify_stage(df),
            "macd": {"dif": _f(dif_v), "dea": _f(dea_v), "osc": _f(osc_v), "signal": macd_signal},
            "macd_big": macd_big,
            "ma": {"ma10": _f(ma[10], 2), "ma20": _f(ma[20], 2), "ma60": _f(ma[60], 2),
                   "above_ma10": bool(ma[10] and tc > ma[10]), "above_ma20": bool(ma[20] and tc > ma[20]),
                   "above_ma60": bool(ma[60] and tc > ma[60]),
                   "bull": bool(trow["bull"]), "ma60_up": bool(trow["ma60_up"])},
            "pos52": _f(trow["pos52"], 3),
            "w52_high": _f(df["high"].astype(float).tail(250).max(), 2),
            "w52_low": _f(df["low"].astype(float).tail(250).min(), 2),
            "ret": {k: _f(trow[f"r{k}"] * 100, 1) for k in (5, 20, 60, 120)},
            "tech_raw": raw,
            "data_days": len(df),
        },
        "levels": levels,
        "wave": wave_struct,
        "verdict": verdict,
        "chip": {**chip, "kpct": (kp or {}).get("current_pct"), "kpct_change": kpct_change,
                 "kpct_date": (kp or {}).get("date")},
        "valuation": val,
        "revenue": rev,
        "income": inc,
        "eps_history": eps_hist,
        "revenue_history": rev_hist,
        "patterns": patterns,
        "news": news or {"items": []},
        "sector": sector,
        "strategies_today": strats or {"date": None, "items": []},
    }
    return (data, df) if return_df else data


# ── 🤖 AI 解盤（deep_ai，B67；參考宏爺 AI 戰情室五章報告）─────────────────────

@app.get("/api/stock/{stock_id}/deep-ai")
async def api_stock_deep_ai_get(stock_id: str):
    """這檔最近一份 AI 解盤（沒有回 report=None）＋今天用量"""
    import deep_ai
    sid = _check_sid(stock_id)
    rep_ = await asyncio.to_thread(deep_ai.latest, sid)
    return JSONResponse(content={"report": rep_, "status": deep_ai.status()})


@app.post("/api/stock/{stock_id}/deep-ai")
async def api_stock_deep_ai_start(stock_id: str, force: int = 0):
    """產生 AI 解盤：同一根 K 棒已經有報告、又不是 force → 直接回舊的；不然開背景工作回 job_id"""
    import deep_ai
    sid = _check_sid(stock_id)
    if not deep_ai.status()["has_key"]:
        raise HTTPException(400, "還沒設定 Gemini 金鑰（Fly secret GEMINI_API_KEY）")
    data, df = await _api_stock_deep_analysis_impl(sid, False, return_df=True)
    if data.get("error"):
        raise HTTPException(400, data.get("detail") or data["error"])
    kdate = str((data.get("technical") or {}).get("date") or "")
    old = await asyncio.to_thread(deep_ai.latest, sid)
    if old and not force and old.get("kdate") == kdate:
        return JSONResponse(content={"report": old, "cached": True})
    rows = deep_ai.kline_rows(df, data.get("chip"), 30)
    try:
        jid = deep_ai.start_job(sid, kdate, _sanitize_for_json(data), rows)
    except OverflowError as e:
        raise HTTPException(429, str(e))
    return JSONResponse(content={"job_id": jid})


@app.get("/api/deep-ai/job/{jid}")
async def api_deep_ai_job(jid: str):
    import deep_ai
    j = deep_ai.job(jid)
    if not j:
        raise HTTPException(404, "找不到這個工作（伺服器可能重開了，請重新產生）")
    return JSONResponse(content=j)


def _added_prices(rows) -> dict:
    """{stock_id: (加入日收盤價, YYYYMMDD)}：加入當天（假日則前一個交易日）的收盤，來自 price_daily 快取"""
    out = {}
    try:
        from price_cache import init_price_db
        init_price_db()
        pconn = sqlite3.connect(str(DB_PATH), timeout=5.0)
        for r in rows:
            added = (r["added_at"] or "") if "added_at" in r.keys() else ""
            d = added[:10].replace("-", "").replace("/", "")
            if len(d) != 8 or not d.isdigit():
                continue
            row = pconn.execute(
                "SELECT close, date FROM price_daily WHERE stock_id=? AND date<=? AND close>0 "
                "ORDER BY date DESC LIMIT 1", (r["stock_id"], d)).fetchone()
            if row is None:   # 加入日早於快取 → 用快取最早一天，總比沒有好（前端會標示日期）
                row = pconn.execute(
                    "SELECT close, date FROM price_daily WHERE stock_id=? AND date>=? AND close>0 "
                    "ORDER BY date LIMIT 1", (r["stock_id"], d)).fetchone()
            if row:
                out[r["stock_id"]] = (round(float(row[0]), 2), str(row[1]))
        pconn.close()
    except Exception as e:
        print(f"[watchlist] 加入日股價查詢失敗: {e}")
    return out


_WL_YAHOO_CACHE: dict = {}   # {sid: (時間, Yahoo 日 K 算的收盤／布林／階段)}（B74：本機日 K 不夠的股票）
_WL_YAHOO_INFLIGHT: set = set()   # 背景重抓中的股票（同一檔同時只抓一次）


@app.get("/api/watchlist/summary")
async def api_watchlist_summary():
    from yahoo_price import get_stock_list

    # Supabase 是唯一來源（2026-10-04 修正「刪掉的股票重新整理又跑回來」）：
    # 以前是「雙向聯集」— 本地有、Supabase 沒有就推回 Supabase。刪除只會清掉處理那次請求的那台的本地資料，
    # 另一台（例如舊網址 chip-tracker-tw、或之後重建的機器）本地還留著，就會把刪掉的股票推回去。
    # 現在：Supabase 讀得到 → 本地完全照 Supabase（多的刪、少的補）；讀不到才用本地。
    _tm = {"t0": _time.time()}
    sb_rows = await asyncio.to_thread(sb.wl_list)
    _tm["sb"] = _time.time()
    if sb_rows is not None:
        conn = get_conn()
        sb_map = {r["stock_id"]: r for r in sb_rows if r.get("stock_id")}
        local_ids = {r["stock_id"] for r in conn.execute("SELECT stock_id FROM watchlist").fetchall()}
        for sid, r in sb_map.items():
            if sid not in local_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO watchlist (stock_id, name, added_at, note) VALUES (?,?,?,?)",
                    (sid, r.get("name", ""), r.get("added_at", ""), r.get("note", ""))
                )
        for sid in local_ids - set(sb_map):
            conn.execute("DELETE FROM watchlist WHERE stock_id=?", (sid,))
        conn.commit()
        conn.close()

    # stocks.csv → 備用股名 + 市場類型（OTC 補查 MIS 用）
    stocks_df  = get_stock_list()
    csv_names  = dict(zip(stocks_df["stock_id"], stocks_df["stock_name"]))
    mkt_map    = dict(zip(stocks_df["stock_id"], stocks_df["type"]))

    conn = get_conn()
    rows = conn.execute("SELECT stock_id, name, note, memo, added_at, cost, cost_at, grp FROM watchlist ORDER BY added_at").fetchall()
    conn.close()

    stock_ids = [r["stock_id"] for r in rows]

    # 補空白名稱：DB 有就用 DB，否則從 stocks.csv 補；ETF／新上市 stocks.csv 沒有 → 官方收盤表（B69）
    names: dict[str, str] = {}
    to_update: list[tuple[str, str]] = []
    official = {}
    if any(not (r["name"] or "").strip() and r["stock_id"] not in csv_names for r in rows):
        from yahoo_price import official_names
        official = await asyncio.to_thread(official_names)
    for r in rows:
        sid   = r["stock_id"]
        db_n  = (r["name"] or "").strip()
        csv_n = csv_names.get(sid, "") or (official.get(sid) or ("", None))[0]
        resolved = db_n or csv_n
        names[sid] = resolved
        if not db_n and csv_n:
            to_update.append((csv_n, sid))
        if sid not in mkt_map and official.get(sid):
            mkt_map[sid] = official[sid][1]

    # 把補到的名稱同步回 DB
    if to_update:
        conn = get_conn()
        conn.executemany("UPDATE watchlist SET name=? WHERE stock_id=?", to_update)
        conn.commit()
        conn.close()

    # 收盤／布林／階段：本機 price_daily（官方行情）優先；本機不夠 60 根的才打 Yahoo（B74：以前每檔都打 Yahoo，31 檔 10 秒）
    # 現價之後由 _fetch_rt_quotes（鉅亨／Yahoo奇摩）蓋上；全都沒有才 MIS 昨收 → FinMind
    from yahoo_price import fetch_prices_for_stocks, local_prices_for_stocks
    latest_prices = await asyncio.to_thread(local_prices_for_stocks, stock_ids)
    _tm["local"] = _time.time()
    need_yahoo = [sid for sid in stock_ids if sid not in latest_prices]
    # 本機日 K 不夠的（ETF、新上市）→ Yahoo 結果快取 10 分鐘（現價另外由即時報價蓋上；正式站一檔 Yahoo 要 2.5 秒）
    # PLAN-B77：過期（10 分鐘）的先用舊的、背景重抓（以前過期就讓打開的人等 Yahoo 3～4 秒；收盤／布林是日資料，現價另外蓋上）
    _now = _time.time()
    _stale = []
    for sid in need_yahoo:
        _c = _WL_YAHOO_CACHE.get(sid)
        if _c:
            latest_prices[sid] = _c[1]
            if _now - _c[0] >= 600 and sid not in _WL_YAHOO_INFLIGHT:
                _stale.append(sid)
    if _stale:
        _WL_YAHOO_INFLIGHT.update(_stale)

        async def _bg_yahoo(ids):
            try:
                _g = await fetch_prices_for_stocks([(x, mkt_map.get(x, "twse")) for x in ids])
                for x, info in _g.items():
                    _WL_YAHOO_CACHE[x] = (_time.time(), info)
            except Exception as _ye:      # noqa: BLE001
                print(f"[wl-summary] 背景 Yahoo 失敗：{_ye}")
            finally:
                _WL_YAHOO_INFLIGHT.difference_update(ids)
        asyncio.create_task(_bg_yahoo(list(_stale)))
    _ask = [sid for sid in need_yahoo if sid not in latest_prices]
    if _ask:
        _got = await fetch_prices_for_stocks([(sid, mkt_map.get(sid, "twse")) for sid in _ask])
        for sid, info in _got.items():
            _WL_YAHOO_CACHE[sid] = (_now, info)
        latest_prices.update(_got)
    _tm["yahoo"] = _time.time()
    missing_price = [sid for sid in stock_ids if sid not in latest_prices]
    if missing_price:
        mis_fb = await _fetch_mis_prices(missing_price, mkt_map)
        for sid, info in mis_fb.items():
            if sid not in latest_prices:
                latest_prices[sid] = info
    still_miss = [sid for sid in stock_ids if sid not in latest_prices]
    if still_miss:
        fm_fb = await _fetch_finmind_prices(still_miss)
        latest_prices.update(fm_fb)
    # 股價、漲跌改用跟看盤軟體一樣的最後成交價（布林位置、階段仍用上面日 K 算的）
    _rtq = await _fetch_rt_quotes(stock_ids, mkt_map)
    _tm["rt"] = _time.time()
    for sid, q in _rtq.items():
        latest_prices[sid] = {**(latest_prices.get(sid) or {}), **q}
        bb = _bb_live(sid, q["close"], q.get("date"))
        if bb is not None:
            latest_prices[sid]["bb_score"] = bb
        ms = _mslope_live(sid, q["close"], q.get("date"))
        if ms is not None:
            latest_prices[sid]["mslope"], latest_prices[sid]["ms"] = ms["slope"], ms

    added_px = await asyncio.to_thread(_added_prices, rows)

    # B240：籌碼歷史一檔要連一次 Supabase。以前一檔一檔等、而且等的時候整個網站停住（31 檔要好幾秒）→ 改成 6 檔同時在背景讀
    _lim = asyncio.Semaphore(6)

    async def _hist(sid):
        async with _lim:
            return await asyncio.to_thread(load_stock_history, sid)
    hist_map = dict(zip(stock_ids, await asyncio.gather(*[_hist(x) for x in stock_ids])))
    _tm["hist"] = _time.time()

    result = []
    for r in rows:
        sid  = r["stock_id"]
        name = names.get(sid, "")
        records = hist_map.get(sid) or []
        price_info = latest_prices.get(sid, {})
        item: dict = {
            "stock_id":   sid,
            "name":       name,
            "note":       (r["note"] or "").strip() if "note" in r.keys() else "",
            "memo":       (r["memo"] or "").strip() if "memo" in r.keys() else "",
            "grp":        "next" if (r["grp"] or "") == "next" else "long",
            "added_at":   (r["added_at"] or "") if "added_at" in r.keys() else "",
            "added_price":      (added_px.get(sid) or (None, None))[0],
            "added_price_date": (added_px.get(sid) or (None, None))[1],
            "cost":       r["cost"] if "cost" in r.keys() else None,
            "cost_at":    r["cost_at"] if "cost_at" in r.keys() else None,
            "close":      price_info.get("close"),
            "change_pct": price_info.get("change_pct"),
            "bb_score":   price_info.get("bb_score"),  # None → 前端顯示 "—"（MIS/FinMind fallback 無OHLCV無法計算BB）
            "mslope":     price_info.get("mslope"),    # 權證小哥月線斜率 %（B70）
            "ms":         price_info.get("ms"),        # 月線斜率全套：分級、連續天數、近 30 天月線（B71）
            "stage":      price_info.get("stage", {"code": "unknown", "label": "—", "color": "muted", "desc": "無法取得價格資料"}),
        }
        if records:
            latest = records[-1]
            last7  = records[-7:]
            cum7   = sum(r2.get("whale_flow_lots", 0) for r2 in last7)
            # 連續買超天數（從 CSV/Supabase 讀，若無則從 records 計算）
            consec_buy = int(latest.get("consecutive_buy", 0) or 0)
            # 連續賣超天數（whale < 0 的連續天數，即時計算）
            consec_sell = 0
            for r2 in reversed(records):
                if (r2.get("whale_flow_lots", 0) or 0) < 0:
                    consec_sell += 1
                else:
                    break
            item.update({
                "has_data":            True,
                "date":                latest.get("date", ""),
                "whale_flow_lots":     latest.get("whale_flow_lots", 0),
                "retail_flow_lots":    latest.get("retail_flow_lots", 0),
                "concentration_index": latest.get("concentration_index", 0),
                "cum7_whale":          cum7,
                "signal_emoji":        latest.get("signal_emoji", "⚪"),
                "signal_title":        latest.get("signal_title", "—"),
                "signal_level":        latest.get("signal_level", 0),
                "consecutive_buy":     consec_buy,
                "consecutive_sell":    consec_sell,
            })
        else:
            item["has_data"] = False
        result.append(item)

    # 注入 TDCC 千張大戶週資料（從 SQLite 快取讀取，不會發起網路請求）
    from tdcc_chip import get_tdcc_data
    tdcc_map = get_tdcc_data()
    for item in result:
        t = tdcc_map.get(item["stock_id"])
        if t:
            item["kpct"]        = t["current_pct"]
            item["kpct_prev"]   = t["prev_pct"]
            item["kpct_change"] = t["change"]
            item["kpct_date"]   = t["date"]
        else:
            item["kpct"]        = None
            item["kpct_prev"]   = None
            item["kpct_change"] = None
            item["kpct_date"]   = None
    # 🩸 融資維持率（估計，margin_maint.py）：現價 ÷（平均融資成本 × 成數）；沒有融資資料的（ETF 以外不能融資的）不放
    try:
        import margin_maint as _mm
        _mt = await asyncio.to_thread(_mm.estimate_many, stock_ids, {it["stock_id"]: it.get("close") for it in result})
        for item in result:
            item["maint"] = _mt.get(item["stock_id"])
    except Exception as _mte:      # noqa: BLE001
        print(f"[wl-summary] 融資維持率失敗：{_mte}")
    # ── 注入策略掃描訊號：優先補充 has_data=False 及 signal_title="—" 的股票 ──
    try:
        from yahoo_price import get_scan_results
        _scan_res = get_scan_results()
        _SIG_PRIORITY = {
            "S10":          (10, "🚀", "漲停",    3),
            "CHIP":         (9,  "💎", "主力籌碼", 3),
            "S1":           (8,  "📈", "雙MACD多", 2),
            "S2":           (7,  "📈", "W底再攻擊", 2),
            "S_XIANREN":    (7,  "🧙", "仙人指路", 2),
            "S5":           (6,  "📈", "站上均線", 2),
            "S1_SHORT":     (5,  "📉", "雙MACD空", 2),
            "S_FBD":        (3,  "🔻", "假跌破",  1),
            "S_KD":         (2,  "📊", "KD交叉",  1),
        }
        _all_scan: dict = {}  # sid -> {strategy_key: (priority, emoji, label, level)}
        for _sk, _sresults in _scan_res.items():
            if _sk not in _SIG_PRIORITY:
                continue
            _entry = _SIG_PRIORITY[_sk]
            for _sr in (_sresults or []):
                _sid = _sr.get("stock_id", "")
                if not _sid:
                    continue
                if _sid not in _all_scan:
                    _all_scan[_sid] = {}
                _all_scan[_sid][_sk] = _entry
        for _item in result:
            _sig_map = _all_scan.get(_item["stock_id"])
            if _sig_map:
                _sigs = sorted(_sig_map.values(), key=lambda x: x[0], reverse=True)
                _existing_title = _item.get("signal_title", "—")
                if not _item.get("has_data") or _existing_title == "—":
                    _item["signal_emoji"] = _sigs[0][1]
                    _item["signal_title"] = "·".join(s[2] for s in _sigs)
                    _item["signal_level"] = _sigs[0][3]
    except Exception:
        pass

    last_refresh = settings_get("last_refresh")
    _t_end = _time.time()
    print(f"[wl-summary] n={len(stock_ids)} sb={_tm['sb'] - _tm['t0']:.2f}s local={_tm['local'] - _tm['sb']:.2f}s "
          f"yahoo={_tm['yahoo'] - _tm['local']:.2f}s({len(_ask)}/{len(need_yahoo)}) rt={_tm['rt'] - _tm['yahoo']:.2f}s "
          f"hist={_tm['hist'] - _tm['rt']:.2f}s rest={_t_end - _tm['hist']:.2f}s total={_t_end - _tm['t0']:.2f}s")

    # ── 問題三：若有無籌碼資料的股票，且距上次更新超過 6 小時，自動背景更新 ──
    no_data_ids = [item["stock_id"] for item in result if not item.get("has_data")]
    if no_data_ids:
        _should_auto = False
        try:
            _last_auto = settings_get("last_auto_chip_trigger")
            if _last_auto is None:
                _should_auto = True
            else:
                _last_auto_dt = datetime.fromisoformat(_last_auto)
                _should_auto = (datetime.now() - _last_auto_dt).total_seconds() > 6 * 3600
        except Exception:
            _should_auto = True
        if _should_auto:
            import asyncio as _auto_asyncio
            import threading as _auto_threading
            settings_set("last_auto_chip_trigger", datetime.now().isoformat())
            def _auto_bg_refresh():
                try:
                    _auto_asyncio.run(update_stocks(no_data_ids, days=30))
                except Exception as _ae:
                    import logging; logging.getLogger(__name__).warning(f"[auto_chip_trigger] {_ae}")
            _auto_threading.Thread(target=_auto_bg_refresh, daemon=True).start()

    return {"items": result, "last_refresh": last_refresh}


# ════════════════════════════════════════════════════════════════════════════
# Refresh API（觀察清單個股籌碼更新）
# ════════════════════════════════════════════════════════════════════════════

@app.post("/api/refresh")
async def api_refresh(body: RefreshBody):
    sb_ids = sb.wl_get_ids()
    if sb_ids:  # 非空才採用 Supabase，空或 None 都 fallback 到 SQLite
        stock_ids = sb_ids
    else:
        conn = get_conn()
        rows = conn.execute("SELECT stock_id FROM watchlist").fetchall()
        conn.close()
        stock_ids = [r["stock_id"] for r in rows]
    if body.extra_stocks:
        for s in body.extra_stocks:
            s = s.strip()
            if s and s not in stock_ids:
                stock_ids.append(s)
    if not stock_ids:
        raise HTTPException(status_code=400, detail="觀察清單為空，請先新增股票")
    end_dt = None
    if body.date:
        try:
            end_dt = datetime.strptime(body.date, "%Y%m%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="date 格式錯誤，應為 YYYYMMDD")
    days = body.backfill or 30
    results = await update_stocks(stock_ids, days=days, end_date=end_dt)
    settings_set("last_refresh", datetime.now().isoformat())
    return {"ok": True, "updated": list(results.keys()), "days": days}


# ════════════════════════════════════════════════════════════════════════════
# 全系統更新 API（一鍵更新所有引擎）
# ════════════════════════════════════════════════════════════════════════════

_refresh_all_status: dict = {
    "running": False,
    "started_at": None,
    "steps": {
        "watchlist":   {"label": "觀察清單股票",    "status": "pending"},
        "regime":      {"label": "總經 Regime 引擎", "status": "pending"},
        "wave":        {"label": "大盤解析（波浪＋費波那契）", "status": "pending"},
        "tdcc":        {"label": "千張大戶 TDCC",    "status": "pending"},
        "positioning": {"label": "籌碼定位引擎",     "status": "pending"},
        "sector":      {"label": "產業輪動引擎",     "status": "pending"},
        "warrant":     {"label": "權證合約更新",     "status": "pending"},
        # 2026-10-18：各分頁的資料也一起更新（以前要自己點進分頁按更新）
        "relationship": {"label": "市場關聯",        "status": "pending"},
        "link":        {"label": "連動／處置股",     "status": "pending"},
        "treasury":    {"label": "庫藏股",          "status": "pending"},
        "mna":         {"label": "收購併購",        "status": "pending"},
        "cb":          {"label": "可轉債",          "status": "pending"},
    },
    "crash": {},          # PLAN-B77 B1：每步「跑到一半伺服器重開」的次數（同一步 2 次就略過）
    "resume_at": None,    # 重開後預定自動接著跑的時間（網頁顯示倒數）
    "queued": None,       # 排隊中：等哪個重工作跑完
    "catchup": None,      # 重開機補跑中（scan_1800＝先補 18:00 掃描，跑完接著跑全系統更新）
}
RESUME_WINDOW_H = 6       # 6 小時內中斷的才接著跑（再久就整個重跑）
STEP_SKIP_AFTER = 2       # 同一步中斷 2 次 → 略過

# 進度存檔（2026-10-18）：伺服器跑到一半重新啟動（例如記憶體不夠被 Fly 重開）時，
# 記憶體裡的進度會變回全部「等待中」、running=False，網頁就誤報「全系統更新完成」。
# 每一步都寫進 chip_data/refresh_all_status.json，重啟後讀回來把卡住的那步標成「中斷」。
_REFRESH_STATUS_FILE = DATA_DIR / "refresh_all_status.json"


def _save_refresh_status():
    try:
        import jobs as _jobs
        _jobs.write_json_atomic(_REFRESH_STATUS_FILE, _refresh_all_status)
    except Exception:
        pass


def _load_refresh_status():
    try:
        saved = json.loads(_REFRESH_STATUS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return
    for k, v in (saved.get("steps") or {}).items():
        if k in _refresh_all_status["steps"] and isinstance(v, dict):
            _refresh_all_status["steps"][k]["status"] = v.get("status", "pending")
            if v.get("sec") is not None:
                _refresh_all_status["steps"][k]["sec"] = v.get("sec")
    _refresh_all_status["started_at"] = saved.get("started_at")
    _refresh_all_status["finished_at"] = saved.get("finished_at")
    _refresh_all_status["crash"] = {k: int(v) for k, v in (saved.get("crash") or {}).items()
                                    if k in _refresh_all_status["steps"]}
    _refresh_all_status["resume_at"] = None
    _refresh_all_status["queued"] = None
    _refresh_all_status["catchup"] = None
    if saved.get("running") or saved.get("interrupted"):
        # 上次跑到一半伺服器就重開了：正在跑的那步＝中斷（記一次），後面的維持等待中
        for k, v in _refresh_all_status["steps"].items():
            if v["status"] == "running":
                v["status"] = "interrupted"
                _refresh_all_status["crash"][k] = _refresh_all_status["crash"].get(k, 0) + 1
        _refresh_all_status["interrupted"] = True
    _refresh_all_status["running"] = False
    if saved.get("running"):
        _save_refresh_status()          # 中斷次數要存回去，再重開一次才數得到


_load_refresh_status()


def _refresh_recent_interrupted(now=None) -> bool:
    """上次全系統更新是 6 小時內、跑到一半中斷的 → 可以接著跑（已完成的不重跑）"""
    from datetime import datetime as _dt, timedelta as _td
    if not _refresh_all_status.get("interrupted"):
        return False
    try:
        st = _dt.fromisoformat(str(_refresh_all_status.get("started_at")))
    except Exception:
        return False
    return (now or _dt.now()) - st < _td(hours=RESUME_WINDOW_H)


def _set_step(step: str, status: str, sec=None):
    _refresh_all_status["steps"][step]["status"] = status
    if sec is not None:
        _refresh_all_status["steps"][step]["sec"] = sec
    _save_refresh_status()

@app.get("/api/refresh_all/status")
def api_refresh_all_status():
    return _refresh_all_status


@app.get("/healthz")
def healthz():
    """Fly 健康檢查（PLAN-B77 A6）：只回 ok，不讀 DB、不回 534KB 首頁"""
    return PlainTextResponse("ok")


@app.get("/api/system/health")
def api_system_health():
    """🩺 系統健康（PLAN-B77 D3）：記憶體、最近重開、背景工作紀錄、各資料最新日期"""
    import health
    return JSONResponse(content=_sanitize_for_json(health.report(_refresh_all_status)))


@app.get("/api/tdcc/trends")
def api_tdcc_trends(ids: str = ""):
    """觀察清單千張大戶趨勢一次拿（PLAN-B77 E3：以前每檔 1 個請求、整串跑 2 次）；最多 150 檔"""
    from tdcc_chip import get_stock_tdcc_history
    out = {}
    for sid in [x.strip() for x in ids.split(",") if x.strip()][:150]:
        if not sid.replace("-", "").isalnum() or len(sid) > 10:
            continue
        try:
            out[sid] = get_stock_tdcc_history(sid, weeks=12)
        except Exception:
            out[sid] = []
    return {"trends": out}


def _refresh_steps():
    """全系統更新的每一步：(key, 函式)。函式回傳 dict 時：busy＝分頁自己在更新、error／ok=False＝失敗"""
    import logging as _log, asyncio as _asyncio
    lg = _log.getLogger(__name__)

    def _watchlist():
        sb_ids = sb.wl_get_ids()
        if sb_ids:
            stock_ids = sb_ids
        else:
            conn = get_conn()
            rows = conn.execute("SELECT stock_id FROM watchlist").fetchall()
            conn.close()
            stock_ids = [r["stock_id"] for r in rows]
        if stock_ids:
            try:
                _asyncio.run(update_stocks(stock_ids, days=30))
            except Exception as _we:
                lg.warning(f"[refresh_all] watchlist update_stocks: {_we}（保留舊資料）")

    def _regime():
        # 增加 breadth lookback 確保歷史夠長
        regime_fetch_all(days=5)
        fetch_twse_margin()
        try:
            from regime.fetcher import fetch_twse_margin_history, fetch_mis_index_today
            fetch_mis_index_today()
            fetch_twse_margin_history(days=60)   # 只補缺的日子（已有就跳過，很快）
        except Exception as _mh_e:
            lg.warning(f"[refresh_all] 融資歷史/MIS 指數: {_mh_e}")
        fetch_twse_foreign_spot()
        fetch_twse_market_breadth(lookback=90)
        fetch_taifex_foreign_futures()
        fill_mi5mins(days=7)
        regime_calc_factors()
        regime_backfill_factors(days=90)

    def _wave():
        # 🌊 大盤解析（PLAN-B74）：國外指數＋籌碼＋重算（不叫 AI）
        from wave.router import refresh_job as _wave_refresh
        _wave_refresh(chips=True)

    def _tdcc():
        from tdcc_chip import refresh_for_stocks
        _asyncio.run(refresh_for_stocks())

    def _positioning():
        positioning_run_refresh()      # 同步函數，內部自行處理 asyncio

    def _sector():
        # 先從價格快取同步（增量，PLAN-B77 A2），再執行引擎計算
        from sector.prices import update_prices, backfill
        from sector.engine import run_sector_engine
        from sector.db import db as _sdb, init_db as _sector_init_db
        _sector_init_db()
        update_prices()
        with _sdb() as _sc:
            _cnt = _sc.execute("SELECT COUNT(DISTINCT date) FROM sector_stock_daily").fetchone()[0]
        if _cnt < 60:
            lg.info(f"[sector] sector_stock_daily 只有 {_cnt} 天，開始補抓歷史...")
            backfill(days=130)
        run_sector_engine(days_back=5)

    def _warrant():
        # 權證合約更新（串流，PLAN-B77 A1）＋盤後掃描
        from warrant.ingester import ingest_contracts
        ingest_contracts()
        from warrant.router import run_scanner as _warrant_scan
        _warrant_scan()

    def _rel():
        from relationship.router import _run_refresh as _rel_refresh
        _rel_refresh(days=30)

    def _link():
        from link_routes import refresh_all as _link_refresh
        return _link_refresh()

    def _tb():
        from treasury.router import run_refresh as _tb_refresh
        return _tb_refresh(days=180)

    def _mna():
        from mna.router import run_refresh as _mna_refresh
        return _mna_refresh(days=5)

    def _cb():
        from cb.router import run_refresh as _cb_refresh
        return _cb_refresh()

    return [("watchlist", _watchlist), ("regime", _regime), ("wave", _wave), ("tdcc", _tdcc),
            ("positioning", _positioning), ("sector", _sector), ("warrant", _warrant),
            ("relationship", _rel), ("link", _link), ("treasury", _tb), ("mna", _mna), ("cb", _cb)]


def _do_system_refresh(resume: bool = False):
    """執行全系統更新（同步，可在任意 thread 直接呼叫；不能在 event loop 上呼叫）。
    包含：watchlist → regime → 大盤解析 → tdcc → positioning → sector → warrant → 市場關聯 → 連動 → 庫藏股 → 收購併購 → 可轉債
    resume=True（PLAN-B77 B1）：上次中斷的接著跑——已完成的跳過；同一步中斷 2 次標「略過」繼續後面的。
    同時更新 _refresh_all_status dict，供 /api/refresh_all/status 查詢。
    """
    import logging as _log, time as _time
    from datetime import datetime as _dt
    import jobs as _jobs
    lg = _log.getLogger(__name__)

    _refresh_all_status["running"] = True
    _refresh_all_status["resume_at"] = None
    _cur = _jobs.current().get("name")
    _refresh_all_status["queued"] = _cur          # 有別的重工作在跑 → 網頁顯示「排隊中」
    if not resume:
        _refresh_all_status["interrupted"] = False
        _refresh_all_status["started_at"] = _dt.now().isoformat()
        _refresh_all_status["crash"] = {}
        for k in _refresh_all_status["steps"]:
            _refresh_all_status["steps"][k]["status"] = "pending"
            _refresh_all_status["steps"][k].pop("sec", None)
    _refresh_all_status["finished_at"] = None
    _save_refresh_status()

    try:
        with _jobs.heavy("refresh_all"):
            _refresh_all_status["queued"] = None
            _refresh_all_status["interrupted"] = False
            for step, fn in _refresh_steps():
                st = _refresh_all_status["steps"][step]
                if resume and st["status"] in ("done", "busy"):
                    continue                                   # 上次已完成
                if resume and _refresh_all_status["crash"].get(step, 0) >= STEP_SKIP_AFTER:
                    st["reason"] = f"連續 {_refresh_all_status['crash'][step]} 次跑到一半伺服器重開（多半是記憶體不夠），先略過"
                    _set_step(step, "skipped")
                    lg.warning(f"[refresh_all] {step} 略過：{st['reason']}")
                    continue
                st.pop("reason", None)
                _set_step(step, "running")
                t0 = _time.time()
                try:
                    r = fn()
                    sec = round(_time.time() - t0, 1)
                    if isinstance(r, dict) and r.get("busy"):
                        _set_step(step, "busy", sec)               # 那個分頁自己正在更新（例如排程剛好在跑）
                    elif isinstance(r, dict) and r.get("error"):
                        _set_step(step, "error", sec)
                    elif isinstance(r, dict) and r.get("ok") is False:
                        _set_step(step, "busy" if "更新中" in str(r.get("message", "")) else "error", sec)
                    else:
                        _set_step(step, "done", sec)
                        _jobs.mark_ok(step)                       # 18:40 庫藏股等排程看到剛做過就跳過
                except Exception as e:
                    lg.error(f"[refresh_all] {step}: {e}")
                    _set_step(step, "error", round(_time.time() - t0, 1))
                finally:
                    _jobs.release_memory()                         # 每步做完把記憶體還給系統
            _refresh_all_status["crash"] = {}
    except _jobs.QueueTimeout:
        lg.warning("[refresh_all] 排隊超過 60 分鐘，這次沒跑")
        for v in _refresh_all_status["steps"].values():
            if v["status"] in ("pending", "running"):
                v["status"] = "error"
                v["reason"] = "排隊超過 60 分鐘（其他重工作還在跑）"
    finally:
        _refresh_all_status["running"] = False
        _refresh_all_status["queued"] = None
        _refresh_all_status["finished_at"] = _dt.now().isoformat()
        _save_refresh_status()


@app.post("/api/refresh_all")
async def api_refresh_all():
    """一鍵觸發所有引擎更新（背景執行）：千張大戶、Regime、Positioning、Sector、權證、市場關聯、連動、庫藏股、收購併購、可轉債
    6 小時內有中斷的 → 接著跑（已完成的不重跑，PLAN-B77 B1）"""
    import threading
    if _refresh_all_status["running"]:
        return {"ok": False, "message": "更新已在執行中，請稍候"}
    resume = _refresh_recent_interrupted()
    _refresh_all_status["running"] = True            # 先標起來，連按兩下不會開兩條
    threading.Thread(target=_do_system_refresh, kwargs={"resume": resume}, daemon=True).start()
    return {"ok": True, "resume": resume,
            "message": "接著上次中斷的地方繼續更新（已完成的不重跑）" if resume else "全系統更新已啟動（背景執行）"}


# ════════════════════════════════════════════════════════════════════════════
# 全市場大戶排行 API（TWSE T86 + STOCK_DAY_ALL，單日一次拿全部）
# ════════════════════════════════════════════════════════════════════════════

_UA_TWSE = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

_market_lock = asyncio.Lock()


@app.get("/api/market/scan")
async def api_market_scan(top: int = 50, refresh: int = 0, side: str = "buy", sort: str = "total",
                          market: str = "all", etf: int = 0):
    """法人買賣超排行（B70，market_rank.py）：上市＋上櫃、三大合計＝三者相加、外資／投信各自連買連賣、5 日合計、占量 %
    refresh=1（按「更新今日資料」）：先補最近 3 天三大法人（最多等 60 秒），當天股價還沒進 price_daily 就補一次（最多 40 秒）"""
    import market_rank
    from price_cache import DB_PATH as _PDB
    from yahoo_price import get_stock_list, official_names
    top = max(1, min(int(top or 50), 200))
    notes = []
    async with _market_lock:
        if refresh:
            import chip_course
            try:
                r = await asyncio.wait_for(asyncio.to_thread(chip_course.refresh_inst, 3), timeout=60)
                notes += r.get("messages") or []
            except asyncio.TimeoutError:
                notes.append("法人資料更新超過 60 秒，先用現有的")
            except Exception as e:      # noqa: BLE001
                notes.append(f"法人資料更新失敗：{type(e).__name__}")
        dates, by = await asyncio.to_thread(market_rank.load_inst, 25)
        if not dates:
            raise HTTPException(status_code=503, detail="還沒有三大法人資料（按「更新今日資料」或等 18:00 掃描）")
        rows = market_rank.build_rows(dates, by)
        has_px = await asyncio.to_thread(market_rank.attach_prices, rows, dates[0], _PDB)
        if refresh and not has_px:
            try:
                from price_cache import update_price_cache
                await asyncio.wait_for(update_price_cache(), timeout=40)
                has_px = await asyncio.to_thread(market_rank.attach_prices, rows, dates[0], _PDB)
            except Exception as e:      # noqa: BLE001
                notes.append(f"當天股價還沒進資料庫：{type(e).__name__}")

    # 股名、市場：stocks.csv → 官方收盤表（含 ETF）
    sdf = get_stock_list()
    csv_names, csv_mkt = dict(zip(sdf["stock_id"], sdf["stock_name"])), dict(zip(sdf["stock_id"], sdf["type"]))
    off = await asyncio.to_thread(official_names)
    for r in rows:
        sid = r["stock_id"]
        o = off.get(sid) or ("", None)
        r["name"] = csv_names.get(sid) or o[0]
        r["market"] = csv_mkt.get(sid) or o[1] or "twse"

    # 策略訊號（同舊版：最近一次掃描命中）＋法人買賣超基本訊號
    sig_map = {"S10": (10, "🚀", "漲停", 3), "S1": (8, "📈", "雙MACD多", 2), "S2": (7, "📈", "W底再攻擊", 2),
               "S_XIANREN": (7, "🧙", "仙人指路", 2), "S5": (6, "📈", "量增站均線", 2),
               "S1_SHORT": (5, "📉", "雙MACD空", 2)}
    all_sig: dict = {}
    try:
        from yahoo_price import get_scan_results
        for k, res in (get_scan_results() or {}).items():
            if k in sig_map:
                for x in res or []:
                    all_sig.setdefault(str(x.get("stock_id")), {})[k] = sig_map[k]
    except Exception:      # noqa: BLE001
        pass
    for r in rows:
        sigs = sorted((all_sig.get(r["stock_id"]) or {}).values(), key=lambda x: -x[0])
        if sigs:
            r.update(signal_emoji=sigs[0][1], signal_title="·".join(x[2] for x in sigs), signal_level=sigs[0][3])
            continue
        t, f = r["total_lots"], r["foreign_lots"]
        if t >= 2000 or f >= 1500:
            r.update(signal_emoji="📈", signal_title="強力買超", signal_level=1)
        elif t >= 500:
            r.update(signal_emoji="📈", signal_title="法人買超", signal_level=1)
        elif t <= -2000 or f <= -1500:
            r.update(signal_emoji="📉", signal_title="強力賣超", signal_level=1)
        elif t <= -500:
            r.update(signal_emoji="📉", signal_title="法人賣超", signal_level=1)
        else:
            r.update(signal_emoji="⚪", signal_title="—", signal_level=0)

    kw = dict(sort=sort, market=market if market in ("all", "twse", "tpex") else "all", etf=bool(etf), top=top)
    buyers = market_rank.filter_sort(rows, side="buy", **kw)
    sellers = market_rank.filter_sort(rows, side="sell", **kw)
    return {"date": dates[0].replace("-", ""), "server_now": _tw_now_iso(), "total": len(rows), "price_ok": has_px,
            "markets": {"twse": sum(1 for r in rows if r["market"] == "twse"), "tpex": sum(1 for r in rows if r["market"] == "tpex")},
            "top_buyers": buyers, "top_sellers": sellers, "notes": notes}


# ════════════════════════════════════════════════════════════════════════════
# Stock Query API
# ════════════════════════════════════════════════════════════════════════════

_INDEX_YAHOO_MAP = {
    "taiex": "^TWII",
    "otc":   "^TWOTC",
    "tx":    "TXF=F",
    "tf":    "TFF=F",
    "te":    "TEF=F",
}
_INDEX_NAMES = {
    "taiex": "加權指數",
    "otc":   "上櫃指數",
    "tx":    "台指近",
    "tf":    "金融近",
    "te":    "電子近",
}

_IDX_LIVE: dict = {}          # {sym: (時間, 即時那根)}


def _index_official(key: str, interval: str) -> list:
    """加權／櫃買官方日 K＋今天即時那根；還沒有資料 → []"""
    from wave import data as WD
    sym, rows = "TWII" if key == "taiex" else "TWOII", None
    try:
        now = WD.tw_now()
        last = WD.last_date(sym)
        if not last or (now.date() - datetime.strptime(last, "%Y-%m-%d").date()).days > 12:
            if sym == "TWOII":
                WD.ensure_history(background=True)
                return []
            rows = WD.fetch_yahoo(sym, int(_time.time()) - 1100 * 86400)            # 加權的資料庫太舊：先用 Yahoo，分週、分月的方法一樣
            last = rows[-1][0]
        live, today = None, now.strftime("%Y-%m-%d")
        if last < today and now.weekday() < 5 and now.hour >= 9:
            t, live = _IDX_LIVE.get(sym, (0, None))
            if _time.time() - t > 15:
                live = WD.live_index(sym)
                _IDX_LIVE[sym] = (_time.time(), live)
        return WD.index_bars(sym, interval, live, rows=rows)
    except Exception as e:
        log.warning(f"[index] {key} 官方日 K：{type(e).__name__} {e}")
        return []


@app.get("/api/index/{key}/ohlcv")
def api_index_ohlcv(key: str, interval: str = "1d"):
    """回傳指數/期貨近月 OHLCV 資料（供 K 線圖使用），支援多週期"""
    from yahoo_price import _parse_yahoo_json
    sym = _INDEX_YAHOO_MAP.get(key)
    if not sym:
        raise HTTPException(status_code=404, detail=f"Unknown index key: {key}")
    if key in ("taiex", "otc") and interval in ("1d", "3d", "1wk", "1mo"):      # B239：官方日 K（volume＝成交金額，億）
        rows = _index_official(key, interval)
        if rows:
            return rows
    if key == "otc":                                                         # Yahoo 已經沒有櫃買指數
        raise HTTPException(status_code=404, detail="上櫃指數資料準備中，約 1 分鐘後再試" if interval in ("1d", "3d", "1wk", "1mo") else "上櫃指數只有日、週、月 K")
    UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    now = int(_time.time())
    _ICFG = {
        "3m": ("3m", 5), "5m": ("5m", 59), "30m": ("30m", 59),
        "60m": ("60m", 59), "1d": ("1d", 730), "3d": ("1d", 730),
        "1wk": ("1wk", 1825), "1mo": ("1mo", 3650),
    }
    yf_iv, days_back = _ICFG.get(interval, ("1d", 730))
    params = {"interval": yf_iv, "period1": now - days_back * 86400, "period2": now}
    for host in ["query1", "query2"]:
        try:
            r = httpx.get(
                f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}",
                params=params,
                headers={"User-Agent": UA, "Accept": "application/json"},
                timeout=10.0, verify=False, follow_redirects=True,
            )
            r.raise_for_status()
            df = _parse_yahoo_json(r.json())
            if not df.empty and len(df) >= 5:
                return df.tail(500).fillna(0).to_dict(orient="records")
        except Exception:
            pass
    # Fallback for futures: use underlying index
    FALLBACKS = {"tx": "^TWII", "tf": "^TWII", "te": "^SOX"}
    fb_sym = FALLBACKS.get(key)
    if fb_sym:
        for host in ["query1", "query2"]:
            try:
                r = httpx.get(
                    f"https://{host}.finance.yahoo.com/v8/finance/chart/{fb_sym}",
                    params=params,
                    headers={"User-Agent": UA, "Accept": "application/json"},
                    timeout=10.0, verify=False, follow_redirects=True,
                )
                r.raise_for_status()
                df = _parse_yahoo_json(r.json())
                if not df.empty and len(df) >= 5:
                    # Mark as fallback index
                    return df.tail(500).fillna(0).to_dict(orient="records")
            except Exception:
                pass
    raise HTTPException(status_code=404, detail=f"{key} ({sym}) 無法取得 K 線資料")


@app.get("/api/backtest/strategies")
def api_backtest_strategies():
    """K 線回測可選的策略（與策略掃描同一份 PRICE_STRATEGY_FNS）"""
    from scanner import PRICE_STRATEGY_FNS, SHORT_STRATEGIES, STRATEGIES
    return [{"key": k, "name": STRATEGIES.get(k, k),
             "direction": "short" if k in SHORT_STRATEGIES else "long"}
            for k in PRICE_STRATEGY_FNS]


def _bt_exit_cfg(entry: str, stop: str, stop_atr: float, stop_pct: float,
                 trail: str, trail_atr: float, trail_pct: float, max_hold: int,
                 exit_ma: int, time_stop_days: int, time_stop_pct: float, take_profit: float,
                 trailing_low_days: int = 0, holding_days: Optional[int] = None,
                 stop_loss: Optional[float] = None):
    """回測出場設定（新參數 + 舊參數 holding_days / stop_loss / trailing_low_days 相容）"""
    from backtest_engine import ExitConfig
    if holding_days is not None:
        max_hold = holding_days
    if stop_loss is not None and stop_loss > 0:
        stop, stop_pct = "pct", stop_loss
    if entry not in ("next_open", "close"):
        raise HTTPException(status_code=400, detail=f"entry 只能是 next_open / close：{entry}")
    for nm, v in (("stop", stop), ("trail", trail)):
        if v not in ("atr", "pct", "none"):
            raise HTTPException(status_code=400, detail=f"{nm} 只能是 atr / pct / none：{v}")
    return ExitConfig(stop=stop, stop_atr=stop_atr, stop_pct=stop_pct,
                      trail=trail, trail_atr=trail_atr, trail_pct=trail_pct,
                      max_hold=max(0, max_hold), exit_ma=max(0, exit_ma),
                      trail_low_days=max(0, trailing_low_days),
                      time_stop_days=max(0, time_stop_days), time_stop_pct=time_stop_pct,
                      take_profit=max(0.0, take_profit), entry=entry)


@app.get("/api/backtest/fbd")
def api_backtest_fbd(stock_id: str, strategy: str = "", signal: str = "fbd",
                     entry: str = "next_open",
                     stop: str = "pct", stop_atr: float = 2.0, stop_pct: float = 8.0,
                     trail: str = "none", trail_atr: float = 2.5, trail_pct: float = 0.0,
                     max_hold: int = 0, exit_ma: int = 0,
                     time_stop_days: int = 0, time_stop_pct: float = 0.0,
                     take_profit: float = 25.0, cost: float = 0.585,
                     taiex_bull: int = 0, big_macd: int = 0,
                     trailing_low_days: int = 0,
                     holding_days: Optional[int] = None, stop_loss: Optional[float] = None,
                     vol_mult: float = 0.0):
    """
    單股回測（PLAN-BACKTEST §3.1）：
    - strategy：策略掃描的 key（S1、S5…）→ 逐日套用同一個 screen 函式＋同參數判斷進場；
      空字串 → MA10 假跌破（signal=fbd，看多）/ 假突破（signal=fbr，看空）
    - entry：next_open（訊號隔天開盤，預設）/ close（訊號日收盤，較樂觀）
    - 預設（B72，2026-10-14 用戶）：固定停損 8%、停利 25%、不設移動停損、不限天數
    - stop：pct（進場價 × (1 − stop_pct%)，預設 8）/ atr（進場價 − stop_atr×ATR14）/ none
    - trail：移動停損 none（預設）/ atr（持有期最高價 − trail_atr×ATR）/ pct，只往有利方向移
    - max_hold：最多持有天數（預設 0 = 不限）；exit_ma / trailing_low_days：收盤成立、隔天開盤出場
    - time_stop_days + time_stop_pct：N 天內沒賺到 X% 就出場；take_profit：停利 %（預設 25）
    - cost：來回成本 %（預設 0.585 = 手續費 0.1425%×2 + 證交稅 0.3%）
    - vol_mult：訊號當天成交量 ≥ 前一天 × vol_mult 才進場（0 = 不看量；B72 追加）
    - 一律用還原股價；出場以盤中高低價判定，跳空用開盤價；持倉中不重複進場
    """
    from backtest_engine import CostConfig
    from backtest_service import run_single
    strategy = (strategy or "").strip().upper()
    if strategy:
        from scanner import PRICE_STRATEGY_FNS
        if strategy not in PRICE_STRATEGY_FNS:
            raise HTTPException(status_code=400, detail=f"不支援的策略：{strategy}")
    if signal not in ("fbd", "fbr"):
        raise HTTPException(status_code=400, detail=f"signal 只能是 fbd / fbr：{signal}")
    ec = _bt_exit_cfg(entry, stop, stop_atr, stop_pct, trail, trail_atr, trail_pct, max_hold,
                      exit_ma, time_stop_days, time_stop_pct, take_profit,
                      trailing_low_days, holding_days, stop_loss)
    res = run_single(stock_id, strategy, signal, ec, CostConfig(max(0.0, cost) / 100.0),
                     _load_strategy_params() if strategy else {},
                     taiex_bull=taiex_bull, big_macd=big_macd, vol_mult=max(0.0, vol_mult))
    if res is None:
        raise HTTPException(status_code=404, detail=f"{stock_id} 無法取得歷史資料")
    res["taiex_bull"] = taiex_bull
    res["big_macd"] = big_macd
    return res


@app.get("/api/backtest/index")
def api_backtest_index(key: str, holding_days: int = 0,
                       trailing_low_days: int = 0,
                       exit_ma: int = 0,
                       stop_loss: float = 8.0, take_profit: float = 25.0,
                       taiex_bull: int = 0,
                       big_macd: int = 0):
    """指數 MA10 假跌破/假突破回測（同個股邏輯，但使用指數 OHLCV 資料）"""
    import pandas as pd
    from yahoo_price import _parse_yahoo_json
    sym = _INDEX_YAHOO_MAP.get(key)
    name = _INDEX_NAMES.get(key, key)
    if not sym:
        raise HTTPException(status_code=404, detail=f"Unknown index key: {key}")
    UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    now = int(_time.time())
    params = {"interval": "1d", "period1": now - 730 * 86400, "period2": now}

    df = None
    for host in ["query1", "query2"]:
        try:
            r = httpx.get(
                f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}",
                params=params,
                headers={"User-Agent": UA, "Accept": "application/json"},
                timeout=12.0, verify=False, follow_redirects=True,
            )
            r.raise_for_status()
            df = _parse_yahoo_json(r.json())
            if df is not None and not df.empty and len(df) >= 30:
                break
        except Exception:
            pass
    if df is None or df.empty or len(df) < 30:
        raise HTTPException(status_code=404, detail=f"{name} ({sym}) 無法取得歷史資料")

    closes = df["close"].values
    lows   = df["low"].values
    highs  = df["high"].values
    dates  = df["date"].values
    n = len(closes)
    ma10 = pd.Series(closes).rolling(10, min_periods=10).mean().values
    sl_frac = stop_loss / 100.0
    tp_frac = take_profit / 100.0

    # ── 大 MACD 週線篩選（指數本身）────────────────────────────────────────────
    big_macd_arr_idx: list = [True] * n
    if big_macd > 0:
        try:
            date_idx = pd.to_datetime(pd.Series(dates), format="%Y%m%d")
            close_s = pd.Series(closes, index=date_idx)
            weekly = close_s.resample("W-FRI").last().dropna()
            ema12w = weekly.ewm(span=12, adjust=False).mean()
            ema26w = weekly.ewm(span=26, adjust=False).mean()
            dif_w  = ema12w - ema26w
            dea_w  = dif_w.ewm(span=9, adjust=False).mean()
            hist_w = dif_w - dea_w
            dif_d  = dif_w.reindex(date_idx, method="ffill")
            dea_d  = dea_w.reindex(date_idx, method="ffill")
            hist_d = hist_w.reindex(date_idx, method="ffill")
            big_macd_arr_idx = (
                (dif_d > 0) & (dea_d > 0) & (hist_d > 0)
            ).fillna(False).tolist()
        except Exception:
            big_macd_arr_idx = [True] * n

    # ── 加權多頭排列篩選（指數模式：直接用本 df 的 MA） ──────────────────────
    taiex_bull_dates_idx: set = set()
    if taiex_bull > 0:
        try:
            _ma5  = pd.Series(closes).rolling(5).mean().values
            _ma10c = pd.Series(closes).rolling(10).mean().values
            _ma20c = pd.Series(closes).rolling(20).mean().values
            _ma60c = pd.Series(closes).rolling(60).mean().values
            for i_t, dt_t in enumerate(dates):
                m5, m10c, m20c, m60c = _ma5[i_t], _ma10c[i_t], _ma20c[i_t], _ma60c[i_t]
                if not any(pd.isna(x) for x in [m5, m10c, m20c, m60c]):
                    if m5 > m10c > m20c > m60c:
                        taiex_bull_dates_idx.add(dt_t)
        except Exception:
            pass

    # ── 出場均線陣列 ──────────────────────────────────────────────────────────
    exit_ma_arr = None
    if exit_ma > 0:
        exit_ma_arr = pd.Series(closes).rolling(exit_ma, min_periods=exit_ma).mean().values

    def run_backtest(signal_type: str):
        """signal_type: 'fbd' (看多/long) or 'fbr' (看空/short)"""
        is_short = (signal_type == "fbr")
        trades = []
        for i in range(10, n - 1):
            if pd.isna(ma10[i]) or pd.isna(ma10[i+1]):
                continue
            # ── 市場環境篩選 ──
            if taiex_bull > 0 and dates[i] not in taiex_bull_dates_idx:
                continue
            if big_macd > 0 and not big_macd_arr_idx[i]:
                continue
            # ── 訊號觸發 ──
            if signal_type == "fbd":
                triggered = (closes[i-1] < ma10[i-1]) and (closes[i] > ma10[i])
            else:
                triggered = (closes[i-1] > ma10[i-1]) and (closes[i] < ma10[i])
            if not triggered:
                continue

            entry_price = closes[i]
            # 停損/停利方向：做空時反轉
            if is_short:
                sl_price = round(entry_price * (1 + sl_frac), 2) if sl_frac > 0 else None
                tp_price = round(entry_price * (1 - tp_frac), 2) if tp_frac > 0 else None
            else:
                sl_price = round(entry_price * (1 - sl_frac), 2) if sl_frac > 0 else None
                tp_price = round(entry_price * (1 + tp_frac), 2) if tp_frac > 0 else None

            # 出場模擬
            exit_reason = ""
            max_j = (i + holding_days) if holding_days > 0 else (n - 1)
            exit_idx = min(max_j, n - 1)

            for j in range(i + 1, min(max_j + 1, n)):
                c = closes[j]
                if is_short:
                    # 做空停損：股價上漲超過 sl%
                    if sl_price is not None and c >= sl_price:
                        exit_idx = j; exit_reason = "停損"; break
                    # 做空停利：股價下跌超過 tp%
                    if tp_price is not None and c <= tp_price:
                        exit_idx = j; exit_reason = "停利"; break
                    # 做空均線出場：股價站回均線以上
                    if exit_ma_arr is not None:
                        ma_v = exit_ma_arr[j]
                        if not pd.isna(ma_v) and c > ma_v:
                            exit_idx = j; exit_reason = f"站上MA{exit_ma}"; break
                    # 做空追蹤高點出場：股價突破前N天高點
                    if trailing_low_days > 0:
                        lb_start = max(i, j - trailing_low_days)
                        if lb_start < j:
                            trail_high = float(max(highs[lb_start:j]))
                            if c > trail_high:
                                exit_idx = j; exit_reason = "突破高點"; break
                else:
                    # 做多停損：股價下跌超過 sl%
                    if sl_price is not None and c <= sl_price:
                        exit_idx = j; exit_reason = "停損"; break
                    # 做多停利：股價上漲超過 tp%
                    if tp_price is not None and c >= tp_price:
                        exit_idx = j; exit_reason = "停利"; break
                    # 做多均線出場：股價跌破均線
                    if exit_ma_arr is not None:
                        ma_v = exit_ma_arr[j]
                        if not pd.isna(ma_v) and c < ma_v:
                            exit_idx = j; exit_reason = f"破MA{exit_ma}"; break
                    # 做多追蹤低點出場
                    if trailing_low_days > 0:
                        lb_start = max(i, j - trailing_low_days)
                        if lb_start < j:
                            trail_low = float(min(lows[lb_start:j]))
                            if c < trail_low:
                                exit_idx = j; exit_reason = "跌破低點"; break

            if not exit_reason:
                exit_reason = "天數到期" if holding_days > 0 else "持至末端"

            # 追蹤參考價（出場時點的追蹤低/高點）
            trail_ref = None
            if trailing_low_days > 0 and exit_idx > i:
                lb_s = max(i, exit_idx - trailing_low_days)
                if lb_s < exit_idx:
                    trail_ref = round(float(
                        max(highs[lb_s:exit_idx]) if is_short else min(lows[lb_s:exit_idx])
                    ), 2)

            exit_price = closes[exit_idx]
            # 回報計算：做空時股價下跌才獲利
            if is_short:
                ret = (entry_price - exit_price) / entry_price
            else:
                ret = (exit_price - entry_price) / entry_price

            trades.append({
                "entry_date":  dates[i],
                "entry_price": float(entry_price),
                "exit_date":   dates[exit_idx],
                "exit_price":  float(exit_price),
                "return":      round(float(ret), 4),
                "exit_reason": exit_reason,
                "sl_price":    sl_price,
                "tp_price":    tp_price,
                "trail_ref":   trail_ref,
            })

        if not trades:
            return {"count": 0}
        rets = [t["return"] for t in trades]
        wins = [r for r in rets if r > 0]
        return {
            "count":         len(trades),
            "win_rate":      round(len(wins) / len(rets), 3),
            "avg_return":    round(sum(rets) / len(rets), 4),
            "median_return": round(sorted(rets)[len(rets)//2], 4),
            "max_win":       round(max(rets), 4),
            "max_loss":      round(min(rets), 4),
            "trades":        trades[-30:],
        }

    return {
        "key": key, "name": name, "holding_days": holding_days,
        "trailing_low_days": trailing_low_days,
        "exit_ma": exit_ma,
        "stop_loss": stop_loss, "take_profit": take_profit, "total_bars": n,
        "fbd": run_backtest("fbd"),
        "fbr": run_backtest("fbr"),
    }


@app.get("/api/backtest/strategy-batch")
def api_backtest_strategy_batch(
    strategy: str,
    max_stocks: int = 100,
    entry: str = "next_open",
    stop: str = "pct", stop_atr: float = 2.0, stop_pct: float = 8.0,
    trail: str = "none", trail_atr: float = 2.5, trail_pct: float = 0.0,
    max_hold: int = 0, exit_ma: int = 0,
    time_stop_days: int = 0, time_stop_pct: float = 0.0,
    take_profit: float = 25.0, cost: float = 0.585, vol_mult: float = 0.0,
):
    """
    批量回測此策略（PLAN-BACKTEST §3.4）：全市場近 20 日平均成交金額前 N 大（預設 100，上限 300），
    每支用該策略的進場訊號＋與單股相同的出場/成本/不疊單規則，所有交易合併統計。
    背景單一 worker 執行；前端重複呼叫同一個網址輪詢：
      status = started / running（progress/total）/ busy（另一個批量在跑）/ done（result）/ error
    同一天同設定（策略參數＋出場＋成本＋股數）直接回快取。
    """
    from backtest_engine import CostConfig
    from backtest_service import batch_request
    from scanner import PRICE_STRATEGY_FNS
    strategy = (strategy or "").strip().upper()
    if strategy not in PRICE_STRATEGY_FNS:
        raise HTTPException(status_code=400, detail=f"不支援的策略：{strategy}（批量只支援純價格策略）")
    max_stocks = max(10, min(300, int(max_stocks)))
    ec = _bt_exit_cfg(entry, stop, stop_atr, stop_pct, trail, trail_atr, trail_pct, max_hold,
                      exit_ma, time_stop_days, time_stop_pct, take_profit)
    return batch_request(strategy, ec, CostConfig(max(0.0, cost) / 100.0),
                         _load_strategy_params(), max_stocks, vol_mult=max(0.0, vol_mult))


@app.get("/api/stock/{stock_id}/ohlcv")
def api_stock_ohlcv(stock_id: str, interval: str = "1d"):
    """回傳個股 OHLCV 日線/週線/分線資料（供 K 線圖使用）"""
    import pandas as pd
    from yahoo_price import _parse_yahoo_json, get_stock_list
    stocks = get_stock_list()
    row = stocks[stocks["stock_id"] == stock_id]
    market = str(row.iloc[0]["type"]) if not row.empty else "twse"
    suffixes = [".TW"] if market == "twse" else [".TWO", ".TW"]

    # ── 優先：本地 price_daily 快取（日線/週線/月線，速度最快）──
    if interval in ("1d", "3d", "1wk", "1mo"):
        try:
            import datetime as _dt_ohlcv
            from price_cache import get_stock_ohlcv as _pc_ohlcv
            _cached = _pc_ohlcv(stock_id, days=730)
            if not _cached.empty and len(_cached) >= 20:
                _cached = _append_live_bar(stock_id, _cached)
                _today_m4 = (_dt_ohlcv.date.today() - _dt_ohlcv.timedelta(days=4)).strftime("%Y%m%d")
                _last_date = str(_cached.iloc[-1]["date"])
                if _last_date >= _today_m4:
                    # 快取夠新，直接用
                    if interval == "3d":
                        _cached["_dt"] = pd.to_datetime(_cached["date"], format="%Y%m%d")
                        _c3 = _cached.set_index("_dt").resample("3D").agg(
                            open=("open","first"), high=("high","max"),
                            low=("low","min"), close=("close","last"), volume=("volume","sum")
                        ).dropna(subset=["close"]).reset_index()
                        _c3["date"] = _c3["_dt"].dt.strftime("%Y%m%d")
                        return _c3.drop(columns=["_dt"]).tail(500).fillna(0).to_dict(orient="records")
                    elif interval == "1wk":
                        _cached["_dt"] = pd.to_datetime(_cached["date"], format="%Y%m%d")
                        _cw = _cached.set_index("_dt").resample("W").agg(
                            open=("open","first"), high=("high","max"),
                            low=("low","min"), close=("close","last"), volume=("volume","sum")
                        ).dropna(subset=["close"]).reset_index()
                        _cw["date"] = _cw["_dt"].dt.strftime("%Y%m%d")
                        return _cw.drop(columns=["_dt"]).tail(500).fillna(0).to_dict(orient="records")
                    elif interval == "1mo":
                        _cached["_dt"] = pd.to_datetime(_cached["date"], format="%Y%m%d")
                        _cm = _cached.set_index("_dt").resample("ME").agg(
                            open=("open","first"), high=("high","max"),
                            low=("low","min"), close=("close","last"), volume=("volume","sum")
                        ).dropna(subset=["close"]).reset_index()
                        _cm["date"] = _cm["_dt"].dt.strftime("%Y%m%d")
                        return _cm.drop(columns=["_dt"]).tail(500).fillna(0).to_dict(orient="records")
                    else:  # 1d
                        return _cached.tail(500).fillna(0).to_dict(orient="records")
        except Exception:
            pass  # 快取失敗靜默，繼續 Yahoo Finance

    # 映射 interval → (yf_interval, days_back, is_intraday)
    _ICFG = {
        "3m":  ("3m",  5,    True),
        "5m":  ("5m",  59,   True),
        "30m": ("30m", 59,   True),
        "60m": ("60m", 59,   True),
        "1d":  ("1d",  730,  False),
        "3d":  ("1d",  730,  False),
        "1wk": ("1wk", 1825, False),
        "1mo": ("1mo", 3650, False),
    }
    yf_iv, days, is_intraday = _ICFG.get(interval, ("1d", 730, False))
    UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    now = int(_time.time())
    p1 = now - days * 86400
    from yahoo_price import YF_EVENTS, split_factor_fn
    params = {"interval": yf_iv, "period1": p1, "period2": now, "events": YF_EVENTS}

    for host in ["query1", "query2"]:
        for suffix in suffixes:
            try:
                r = httpx.get(
                    f"https://{host}.finance.yahoo.com/v8/finance/chart/{stock_id}{suffix}",
                    params=params,
                    headers={"User-Agent": UA, "Accept": "application/json"},
                    timeout=12.0, verify=False, follow_redirects=True,
                )
                r.raise_for_status()
                raw = (r.json().get("chart", {}).get("result") or [])
                if not raw:
                    continue
                res = raw[0]
                timestamps = res.get("timestamp", [])
                quote = res.get("indicators", {}).get("quote", [{}])[0]
                opens  = quote.get("open",   [])
                highs  = quote.get("high",   [])
                lows   = quote.get("low",    [])
                closes = quote.get("close",  [])
                vols   = quote.get("volume", [])
                if not timestamps or not closes:
                    continue

                if is_intraday:
                    # 回傳含 Unix timestamp 的 records
                    # ts 加 8 小時偏移 (28800)，讓 LightweightCharts 顯示台灣時間
                    _TW_OFFSET = 8 * 3600
                    _sf = split_factor_fn(res) or (lambda _d: 1.0)     # 配股／減資還原價 → 實際成交價
                    records = []
                    for i, ts in enumerate(timestamps):
                        c = closes[i] if i < len(closes) else None
                        if c is None:
                            continue
                        _d = datetime.utcfromtimestamp(ts + _TW_OFFSET).strftime("%Y%m%d")
                        _k = _sf(_d)
                        _o = opens[i] if i < len(opens) and opens[i] is not None else c
                        _h = highs[i] if i < len(highs) and highs[i] is not None else c
                        _l = lows[i] if i < len(lows) and lows[i] is not None else c
                        records.append({
                            "ts":     int(ts) + _TW_OFFSET,
                            "date":   _d,
                            "open":   round(_o * _k, 2),
                            "high":   round(_h * _k, 2),
                            "low":    round(_l * _k, 2),
                            "close":  round(c * _k, 2),
                            "volume": int((vols[i] or 0) / _k) // 1000 if i < len(vols) else 0,  # 股 → 張
                        })
                    if records:
                        return records[-2000:]
                else:
                    df = _parse_yahoo_json(r.json())
                    if df is None or df.empty or len(df) < 5:
                        continue
                    if interval == "3d":
                        df["_dt"] = pd.to_datetime(df["date"], format="%Y%m%d")
                        df3 = df.set_index("_dt").resample("3D").agg(
                            open=("open","first"), high=("high","max"),
                            low=("low","min"),   close=("close","last"),
                            volume=("volume","sum")
                        ).dropna(subset=["close"]).reset_index()
                        df3["date"] = df3["_dt"].dt.strftime("%Y%m%d")
                        df = df3.drop(columns=["_dt"])
                    return df.tail(500).fillna(0).to_dict(orient="records")
            except Exception:
                pass
    # Yahoo Finance 全部失敗 → FinMind 備援（日線 / 週線 / 月線）
    if not is_intraday:
        try:
            _FM_TOKEN = _FINMIND_TOKEN
            import datetime as _dt2
            start_date = (_dt2.datetime.now(_dt2.timezone(_dt2.timedelta(hours=8))).date() - _dt2.timedelta(days=days)).strftime("%Y-%m-%d")
            fm_r = httpx.get(
                "https://api.finmindtrade.com/api/v4/data",
                params={"dataset": "TaiwanStockPrice", "data_id": stock_id,
                        "start_date": start_date, "token": _FM_TOKEN},
                timeout=20.0, verify=False, follow_redirects=True,
            )
            fm_r.raise_for_status()
            fm_rows = fm_r.json().get("data", [])
            if fm_rows:
                df_fm = pd.DataFrame(fm_rows)
                df_fm = df_fm.rename(columns={"max": "high", "min": "low",
                                               "Trading_Volume": "volume"})
                df_fm["date"] = df_fm["date"].str.replace("-", "")
                df_fm = df_fm[["date", "open", "high", "low", "close", "volume"]]
                df_fm = df_fm.dropna(subset=["close"]).astype(
                    {"open": float, "high": float, "low": float,
                     "close": float, "volume": float})
                df_fm["volume"] = (df_fm["volume"] / 1000).round().astype(int)  # 股 → 張
                if interval == "1wk":
                    df_fm["_dt"] = pd.to_datetime(df_fm["date"], format="%Y%m%d")
                    df_fm = df_fm.set_index("_dt").resample("W").agg(
                        open=("open","first"), high=("high","max"),
                        low=("low","min"),   close=("close","last"),
                        volume=("volume","sum")).dropna(subset=["close"]).reset_index()
                    df_fm["date"] = df_fm["_dt"].dt.strftime("%Y%m%d")
                    df_fm = df_fm.drop(columns=["_dt"])
                elif interval == "3d":
                    df_fm["_dt"] = pd.to_datetime(df_fm["date"], format="%Y%m%d")
                    df_fm = df_fm.set_index("_dt").resample("3D").agg(
                        open=("open","first"), high=("high","max"),
                        low=("low","min"),   close=("close","last"),
                        volume=("volume","sum")).dropna(subset=["close"]).reset_index()
                    df_fm["date"] = df_fm["_dt"].dt.strftime("%Y%m%d")
                    df_fm = df_fm.drop(columns=["_dt"])
                return df_fm.tail(500).fillna(0).to_dict(orient="records")
        except Exception:
            pass
    raise HTTPException(status_code=404, detail=f"{stock_id} 無法取得 {interval} 資料")

@app.get("/api/stock/{stock_id}")
async def api_stock(stock_id: str, days: int = 30):
    records = load_stock_history(stock_id)
    if not records:
        await update_stocks([stock_id], days=days)
        records = load_stock_history(stock_id)
    if not records:
        raise HTTPException(status_code=404, detail=f"{stock_id} 尚無資料")
    return {"stock_id": stock_id, "data": attach_sbl(stock_id, records[-days:])}


def attach_sbl(stock_id: str, records: list) -> list:
    """B141：每天附上借券賣出餘額增減／餘額（張，來自大盤解析存的逐檔借券、近 90 個交易日）。只給看，不算進訊號"""
    try:
        from wave import data as _wd
        m = _wd.sbl_by_stock(stock_id)
    except Exception:     # noqa: BLE001
        m = {}
    out = []
    for r in records:
        x = m.get(str(r.get("date", "")).replace("-", "")[:8])
        out.append({**r, "sbl_lots": round(x["chg"] / 1000) if x else None, "sbl_bal_lots": round(x["bal"] / 1000) if x else None})
    return out

@app.post("/api/stock/{stock_id}/refresh")
async def api_refresh_stock(stock_id: str, days: int = 30):
    await update_stocks([stock_id], days=days)
    records = load_stock_history(stock_id)
    return {"ok": True, "stock_id": stock_id, "records": len(records)}


# ════════════════════════════════════════════════════════════════════════════
# ════════════════════════════════════════════════════════════════════════════
# TDCC 千張大戶週資料
# ════════════════════════════════════════════════════════════════════════════

@app.post("/api/tdcc/refresh")
async def api_tdcc_refresh(background_tasks: BackgroundTasks):
    """觸發 TDCC 官方 OpenAPI 更新（全市場，無 IP 限制）"""
    from tdcc_chip import refresh_for_stocks
    background_tasks.add_task(refresh_for_stocks)
    return {"ok": True, "message": "已開始從 TDCC 官方 OpenAPI 下載全市場資料（~9.7MB）"}

@app.post("/api/chip/import")
async def api_chip_import(request: Request):
    """
    接收本機上傳的 TDCC 千張大戶週資料。
    Body: {"date": "20260904", "data": {"2330": 78.5, "2317": 45.2, ...}}
    """
    from tdcc_chip import _save
    body = await request.json()
    date_str = str(body.get("date", "")).strip()
    data     = body.get("data", {})
    if not date_str or not data:
        raise HTTPException(status_code=400, detail="缺少 date 或 data")
    if len(date_str) != 8 or not date_str.isdigit():
        raise HTTPException(status_code=400, detail="date 格式應為 YYYYMMDD")
    clean = {str(k): float(v) for k, v in data.items() if v is not None}
    _save(date_str, clean)
    return {"ok": True, "date": date_str, "count": len(clean)}

@app.get("/api/stock/{stock_id}/tdcc")
def api_stock_tdcc(stock_id: str):
    """回傳單支股票的千張大戶歷史（最近 12 週）"""
    from tdcc_chip import get_stock_tdcc_history
    history = get_stock_tdcc_history(stock_id, weeks=12)
    return {"stock_id": stock_id, "history": history}

@app.get("/api/stock/{stock_id}/norway")
async def api_stock_norway(stock_id: str):
    """回傳 norway.twsthr.info 千張大戶細分週資料（最近 20 週）"""
    from norway_holders import get_history
    history = await get_history(stock_id)
    return {"stock_id": stock_id, "history": history}

@app.post("/api/chip/refresh-watchlist")
async def api_chip_refresh_watchlist(background_tasks: BackgroundTasks):
    """用 FinMind 更新觀察清單股票的千張大戶資料（Plan C 手動觸發）"""
    from tdcc_chip import refresh_for_stocks
    sb_ids = sb.wl_get_ids()
    if sb_ids:  # 非空才採用 Supabase，空或 None 都 fallback 到 SQLite
        stock_ids = sb_ids
    else:
        conn = get_conn()
        rows = conn.execute("SELECT stock_id FROM watchlist").fetchall()
        conn.close()
        stock_ids = [r["stock_id"] for r in rows]
    if not stock_ids:
        return {"ok": False, "message": "觀察清單為空"}
    background_tasks.add_task(refresh_for_stocks, stock_ids)
    return {"ok": True, "count": len(stock_ids), "message": f"已開始更新 {len(stock_ids)} 支股票"}

@app.get("/api/tdcc/status")
def api_tdcc_status():
    """回傳 TDCC 快取狀態"""
    from tdcc_chip import get_tdcc_data, DB_PATH
    import sqlite3
    data = get_tdcc_data()
    # 取各日期的快取筆數
    date_counts = {}
    try:
        c = sqlite3.connect(DB_PATH)
        rows = c.execute("SELECT date, COUNT(*) FROM tdcc_holding GROUP BY date ORDER BY date DESC LIMIT 5").fetchall()
        date_counts = {r[0]: r[1] for r in rows}
        c.close()
    except Exception:
        pass
    if not data:
        return {"loaded": False, "count": 0, "date": None, "cache_by_date": date_counts}
    sample = next(iter(data.values()))
    return {"loaded": True, "count": len(data), "date": sample.get("date"), "cache_by_date": date_counts}

@app.get("/api/tdcc/test/{stock_id}")
async def api_tdcc_test(stock_id: str):
    """測試 TDCC 官方 OpenAPI（debug 用，無 IP 限制）"""
    from tdcc_chip import TDCC_OPENAPI, _parse_openapi_rows
    try:
        timeout = httpx.Timeout(30.0, connect=10.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.get(TDCC_OPENAPI)
            r.raise_for_status()
            rows = r.json()
        date_str, data = _parse_openapi_rows(rows)
        kpct = data.get(stock_id, 0.0)
        available_dates = []
        try:
            import sqlite3
            from tdcc_chip import DB_PATH
            c = sqlite3.connect(DB_PATH)
            available_dates = [r[0] for r in c.execute(
                "SELECT DISTINCT date FROM tdcc_holding ORDER BY date DESC LIMIT 3"
            ).fetchall()]
            c.close()
        except Exception:
            pass
        return {"ok": True, "stock_id": stock_id, "date": date_str, "kpct": kpct, "available_dates": available_dates}
    except Exception as e:
        return {"ok": False, "error": str(e)}

# 全市場策略掃描 API（Yahoo Finance）
# ════════════════════════════════════════════════════════════════════════════

def _load_strategy_params() -> dict:
    """從 DB 讀取所有策略參數設定，回傳 {strategy_key: {param_key: value}}"""
    conn = get_conn()
    rows = conn.execute("SELECT key, value FROM settings WHERE key LIKE 'sp_%'").fetchall()
    conn.close()
    result = {}
    for r in rows:
        sk = r['key'][3:]   # 去掉 'sp_' prefix
        try:
            result[sk] = json.loads(r['value'])
        except Exception:
            pass
    return result

@app.post("/api/price-cache/backfill")
async def api_price_cache_backfill(background_tasks: BackgroundTasks, days: int = 260):
    """手動觸發 FinMind 歷史回填（掃描前如快取是冷的，先跑這個）"""
    import os
    if not os.environ.get("FINMIND_TOKEN"):
        return {"ok": False, "message": "未設定 FINMIND_TOKEN 環境變數"}
    from price_cache import backfill_from_finmind
    background_tasks.add_task(backfill_from_finmind, days=days)
    return {"ok": True, "message": f"FinMind 回填已啟動（{days} 天），請稍候 5~10 分鐘後再掃描"}

@app.get("/api/price-cache/status")
def api_price_cache_status():
    """查看 price_cache 狀態（含 warmup 階段）"""
    from price_cache import get_price_cache_status
    s = get_price_cache_status()
    s["warmup_phase"] = _warmup_status["phase"]
    s["warmup_days"]  = _warmup_status["days"]
    # 日數夠 AND 最新日股票數 >= 1000，才算真的可掃描
    # （避免 Supabase 只有 2 支時 days_cached=243 就被誤判 ready）
    s["ready"] = s["days_cached"] >= 60 and s["stocks"] >= 1000
    return s

@app.post("/api/screen/run")
async def api_screen_run(background_tasks: BackgroundTasks):
    from yahoo_price import get_scan_status, run_market_scan
    status = get_scan_status()
    if status["running"]:
        return {"ok": False, "message": "掃描中，請稍候"}
    strategy_params = _load_strategy_params()

    async def _scan_with_price_update(params):
        """先更新今日收盤價快取，再啟動掃描，確保拿到最新資料"""
        try:
            from price_cache import update_price_cache, init_price_db
            init_price_db()
            await update_price_cache(local_mode=False)
        except Exception as _pu_e:
            import logging as _log
            _log.getLogger(__name__).warning(f"[scan] price update 失敗（繼續掃描）: {_pu_e}")
        # 目標日由 run_market_scan() 依台灣時鐘自行計算（不用 update_price_cache 的 latest，
        # TWSE openapi 會延遲到隔天，以它為準會整批停在前一交易日）
        await run_market_scan(strategy_params=params)

    background_tasks.add_task(_scan_with_price_update, strategy_params)
    return {"ok": True, "message": "全市場掃描已啟動（含今日報價更新）..."}

def _scan_data_date(results) -> str | None:
    """掃描結果裡最新的 last_date（YYYYMMDD）＝這次掃描用的是哪一天的收盤（PLAN-B82 A1）"""
    best = None
    for rows in (results or {}).values():
        for r in rows or []:
            d = str((r or {}).get("last_date") or "")
            if len(d) == 8 and d.isdigit() and (best is None or d > best):
                best = d
    return best


def _tw_now_iso() -> str:
    """伺服器台灣時間（沒有時區，跟 finished_at 同格式）：前端判斷「今天」「18:30 以後」只看這個，不看使用者電腦的時鐘"""
    return datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None).isoformat(timespec="seconds")


@app.get("/api/screen/status")
def api_screen_status():
    from yahoo_price import get_scan_status, get_scan_results
    st = dict(get_scan_status())
    st["data_date"] = None if st.get("running") else _scan_data_date(get_scan_results())
    st["server_now"] = _tw_now_iso()
    return st

_levels_cache: dict = {}
_levels_df: dict = {}      # {sid: 算關鍵價位用的那份日 K}：觀察清單滾動停損從進場日重播用（PLAN-STOP.md）


def _fetch_kline(sid: str, mkt: str):
    """關鍵價位、深度分析共用的日 K＝K 線圖同一份：price_daily（官方行情、不還原）＋今天的即時 K 棒（鉅亨）。
    price_daily 太舊或不夠才走 _fetch_for_scan（Yahoo）；Yahoo 限流（429）回空的時候再退回本機已存的日 K，
    不然盤中觀察清單一大半都會變成「抓不到 K 線資料」"""
    from yahoo_price import _fetch_for_scan
    try:
        from price_cache import get_stock_ohlcv
        cached = get_stock_ohlcv(sid, days=520)
        fresh = (datetime.now(timezone(timedelta(hours=8))) - timedelta(days=6)).strftime("%Y%m%d")
        if cached is not None and len(cached) >= 60 and str(cached.iloc[-1]["date"]) >= fresh:
            return _append_live_bar(sid, cached)
    except Exception:
        pass
    df = _fetch_for_scan(sid, mkt)
    if df is None or df.empty:
        try:
            from price_cache import get_stock_ohlcv
            df = get_stock_ohlcv(sid, days=520)
        except Exception:
            df = None
    return df


def _levels_for(sid: str, fresh: bool = False) -> dict:
    """單支股票關鍵價位（price_levels.compute_levels），10 分鐘快取；fresh=True 先丟掉快取（盯盤要用即時價）
    另外算「到前一根 K 棒為止」的停損／目標存在 prev：價位是用當下價格重算的（跌下去停損也跟著往下找），
    要判斷「今天跌破停損」必須跟昨天算出的那條線比（PLAN-POSITIONS.md 4.2）"""
    import time as _t
    from yahoo_price import get_stock_list
    from price_levels import compute_levels
    if fresh:
        _levels_cache.pop(sid, None)
        _levels_df.pop(sid, None)
    hit = _levels_cache.get(sid)
    if hit and _t.time() - hit[0] < (60 if hit[1].get("error") else 600):   # 抓失敗只記 1 分鐘
        return hit[1]
    stocks = get_stock_list()
    row = stocks[stocks["stock_id"] == sid]
    mkt = str(row.iloc[0]["type"]) if not row.empty else "twse"
    name = str(row.iloc[0]["stock_name"]) if not row.empty else ""
    df = _fetch_kline(sid, mkt)
    if df is None or df.empty:
        res = {"stock_id": sid, "name": name, "error": "抓不到 K 線資料"}
    else:
        tp = {}
        try:
            sp = _load_strategy_params().get("S_THUNDER") or {}
            tp = {"base_days": int(sp.get("base_days", 90)), "base_range": float(sp.get("base_range", 15)) / 100,
                  "vol_mult": float(sp.get("vol_mult", 2.5)), "max_retrace": float(sp.get("max_retrace", 0.618)),
                  "breakout_within": 120}   # 觀察清單：半年內的突破都算進來
        except Exception:
            pass
        res = {"stock_id": sid, "name": name, **compute_levels(df, tp)}
        if len(df) >= 31 and not res.get("error"):
            pv = compute_levels(df.iloc[:-1], tp, wave=False)
            if not pv.get("error"):
                res["prev"] = {"date": pv.get("date"), "stop": (pv.get("stop") or {}).get("price"), "target": pv.get("target")}
    _levels_cache[sid] = (_t.time(), res)
    if df is not None and not df.empty and not res.get("error"):
        _levels_df[sid] = df
        if len(_levels_df) > 120:              # 深度分析看過的股票也會進來：超過 120 檔就清掉 10 分鐘沒用到的
            for k in [k for k in _levels_df if k not in _levels_cache or _t.time() - _levels_cache[k][0] > 600]:
                _levels_df.pop(k, None)
    else:
        _levels_df.pop(sid, None)
    return res


def _watch_refs(sids) -> dict:
    """{sid: (參考價, kind, 進場日 YYYYMMDD)}：觀察清單裡有成本價 → ("cost"，填成本那天；沒有就加入日)；
    沒有 → 加入日收盤 ("added"，加入那天或前一個交易日)；不在清單 → 沒有"""
    sids = list(sids)
    if not sids:
        return {}
    conn = get_conn()
    q = ",".join("?" * len(sids))
    rows = conn.execute(f"SELECT stock_id, added_at, cost, cost_at FROM watchlist WHERE stock_id IN ({q})", sids).fetchall()
    conn.close()
    out, need_added = {}, []
    for r in rows:
        if r["cost"] is not None and float(r["cost"]) > 0:
            d = str(r["cost_at"] or r["added_at"] or "")[:10].replace("-", "").replace("/", "")
            out[r["stock_id"]] = (float(r["cost"]), "cost", d if len(d) == 8 and d.isdigit() else None)
        else:
            need_added.append(r)
    for sid, (px, d) in _added_prices(need_added).items():
        out[sid] = (px, "added", d)
    return out


def _apply_roll(lv: dict, df, entry_date: str, kind: str) -> dict:
    """觀察清單／持有：停損改成從進場日逐日重播的滾動停損（只上不下，PLAN-STOP.md）；原本「如果今天買」的放 stop_today。
    不改快取裡的 lv（回傳新的）"""
    import copy
    from price_levels import rolling_stop, roll_label
    dates = [str(x)[:10].replace("-", "") for x in df["date"]]
    idx = max((i for i, d in enumerate(dates) if d <= entry_date), default=0)   # 最後一根 ≤ 進場日；早於資料 → 第 0 根
    roll = rolling_stop(df, idx, kind)
    out = copy.deepcopy(lv)
    out["stop_today"] = out.get("stop")
    out["stop"] = {"price": roll["price"], "basis": "roll", "label": roll_label(roll, kind)}
    if roll["frozen"]:
        out["stop"]["breached"] = True
        out["stop"]["label"] = "已跌破！" + out["stop"]["label"]
    out["roll"] = {k: roll[k] for k in ("entry_date", "entry_stop", "entry_basis", "active_date", "active_stop",
                                         "history", "breached", "frozen")}
    out["prev"] = {**(out.get("prev") or {}), "stop": roll["prev"]}
    pr, sp, tgt = out.get("price"), roll["price"], out.get("target")
    if pr and sp is not None:
        out["downside_pct"] = round((sp / pr - 1) * 100, 1) if sp < pr else None
        out["rr"] = round((round(tgt, 2) - pr) / (pr - sp), 1) if (tgt and pr > sp) else None
    return out


def _levels_with_ref(sid: str, refs: dict, fresh: bool = False) -> dict:
    from price_levels import apply_entry_floor
    lv = _levels_for(sid, fresh)
    ref = refs.get(sid) or (None, "added", None)
    entry, kind = ref[0], ref[1]
    entry_date = ref[2] if len(ref) > 2 else None
    df = _levels_df.get(sid)
    roll = None
    if entry_date and df is not None and not lv.get("error"):
        try:
            lv = _apply_roll(lv, df, entry_date, kind)
            roll = lv.get("roll")
        except Exception as e:
            print(f"[levels] {sid} 滾動停損失敗，用今天的停損: {e}")
    out = apply_entry_floor(lv, entry, kind, lv.get("prev"))
    # 持有模式更早之前就跌破、停損停住：只在跌破那天提醒（盯盤推播），之後明細標「MM/DD 已跌破」，不要每天重發
    if roll and roll.get("frozen") and roll.get("breached") and roll["breached"]["date"] != out.get("date"):
        al = out.get("alerts") or {}
        al["stop_hit"] = False
        al["breached_on"] = roll["breached"]["date"]
        out["alerts"] = al
    return out


@app.get("/api/levels/{stock_id}")
def api_levels(stock_id: str):
    """關鍵價位：第一／第二壓力區、目標價、停損（爆量低點／波段低點／前低／上漲模式出場）"""
    sid = _check_sid(stock_id)
    return JSONResponse(content=_sanitize_for_json(_levels_with_ref(sid, _watch_refs([sid]))))


@app.get("/api/admin/unadjust/status")
def api_unadjust_status():
    """不還原修正的進度和結果（unadjust_fix.py）"""
    import unadjust_fix
    return JSONResponse(content=_sanitize_for_json(unadjust_fix.status()))


@app.post("/api/admin/unadjust/run")
def api_unadjust_run():
    """重跑一次不還原修正（背景）"""
    import threading
    import unadjust_fix
    threading.Thread(target=unadjust_fix.run, daemon=True, name="unadjust-fix").start()
    return {"started": True}


@app.get("/api/levels")
def api_levels_batch(ids: str = ""):
    """批次：ids=2330,2317（最多 40 支）"""
    from concurrent.futures import ThreadPoolExecutor
    sids = [x for x in (i.strip() for i in ids.split(",")) if _SID_OK.match(x)][:40]
    out = {}
    refs = _watch_refs(sids)
    with ThreadPoolExecutor(max_workers=4) as ex:
        for sid, res in zip(sids, ex.map(lambda x: _levels_with_ref(x, refs), sids)):
            out[sid] = res
    return JSONResponse(content=_sanitize_for_json(out))


# ── 持有模式：成本價＋盯盤推播（PLAN-POSITIONS.md）────────────────────────────
_TW_TZ = timezone(timedelta(hours=8))
_POS_SCHED = None          # 盯盤排程（啟動時建立），給 /api/positions/status 看下次執行時間
_POS_HEAD = {
    "stop_warn":  ("⚠️", "盤中跌破停損（收盤確認才算）"),
    "stop_close": ("🛑", "收盤跌破停損，依規則出場"),
    "stop_clear": ("✅", "收盤站回停損之上，盤中預警解除"),
    "target":     ("🎯", "碰到目標價"),
    "maint_low":  ("🩸", "融資維持率偏低（估計 ≤ 140%）：融資斷頭賣壓變大"),
    "maint_call": ("🩸", "融資維持率跌破 130%（估計）：融資戶追繳／斷頭中"),
}


@app.post("/api/watchlist/{stock_id}/cost")
async def api_update_cost(stock_id: str, request: Request):
    """設定／清除成本價：有成本＝持有模式（停損不低於成本 −10%、盯盤推播）；清除＝觀察模式"""
    stock_id = _check_sid(stock_id)
    body = await request.json()
    raw = body.get("cost")
    conn = get_conn()
    found = conn.execute("SELECT 1 FROM watchlist WHERE stock_id=?", (stock_id,)).fetchone()
    conn.close()
    if not found:
        raise HTTPException(status_code=404, detail="這檔不在觀察清單")
    if raw in (None, "", 0, "0"):
        conn = get_conn()
        conn.execute("UPDATE watchlist SET cost=NULL, cost_at=NULL WHERE stock_id=?", (stock_id,))
        conn.commit()
        conn.close()
        return {"ok": True, "cost": None, "cost_at": None}
    try:
        cost = float(raw)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="成本價要是數字")
    import math as _m
    if not _m.isfinite(cost) or not (0 < cost < 100000):
        raise HTTPException(status_code=400, detail="成本價不合理")
    try:
        price = (await asyncio.to_thread(_levels_for, stock_id)).get("price")
    except Exception:
        price = None
    if price and not (0.2 * price <= cost <= 5 * price):
        raise HTTPException(status_code=400, detail=f"成本價 {cost} 跟現價 {price} 差太多，請確認小數點")
    cost = round(cost, 2)
    cost_at = datetime.now(_TW_TZ).strftime("%Y-%m-%d %H:%M")
    conn = get_conn()
    conn.execute("UPDATE watchlist SET cost=?, cost_at=? WHERE stock_id=?", (cost, cost_at, stock_id))
    conn.commit()
    conn.close()
    return {"ok": True, "cost": cost, "cost_at": cost_at}


def _pos_sent(sid: str, key: str) -> bool:
    conn = get_conn()
    hit = conn.execute("SELECT 1 FROM push_log WHERE stock_id=? AND signal_title=? AND ok=1 LIMIT 1", (sid, key)).fetchone()
    conn.close()
    return hit is not None


def _pos_message(typ: str, sid: str, name: str, lv: dict, cost: float) -> str:
    import html as _h
    emoji, head = _POS_HEAD[typ]
    al, e, st = lv.get("alerts") or {}, lv.get("entry") or {}, lv.get("stop") or {}
    lines = [f"{emoji} <b>{_h.escape(sid)} {_h.escape(name or '')}</b>　{head}",
             f"現價 {lv.get('price')}（成本 {cost}，{(e.get('pnl_pct') or 0):+.1f}%）"]
    if typ.startswith("stop"):
        lines.append(f"昨天算出的停損線 {al.get('stop_ref')}（含成本 −10% 底線 {e.get('floor')}）")
    if typ == "target":
        lines.append(f"目標價 {al.get('target_ref')}，今天最高 {lv.get('high')}")
    mt = lv.get("_maint") or {}
    if typ.startswith("maint") and mt:
        lines.append(f"估計維持率 {mt['maint']}%：融資平均成本約 {mt['cost']}、追繳價 {mt['call_price']}"
                     + ("（已跌破）" if mt["to_call_pct"] >= 0 else f"（再跌 {-mt['to_call_pct']:.1f}%）")
                     + f"；融資 {mt['bal']:,} 張（5 日 {mt['chg5'] if mt['chg5'] is not None else '—'}）")
        lines.append("融資多又被套＝再跌會有追繳／斷頭賣壓，守好停損（維持率是估的，只提醒）")
    if st:
        lines.append(f"目前停損 {st.get('price')}：{_h.escape(st.get('label') or '')}")
    lines.append("— 牆泥袋溥的戰術中心")
    return "\n".join(lines)


def check_positions(phase: str, dry: bool = False) -> list:
    """持有股（有成本價）盯盤：phase＝intraday／close。只在「最新 K 棒是今天」時檢查（國定假日不會把上一個交易日的事件再發一次）；
    同股、同種通知、同一個交易日只發一次（push_log 有 ok=1 紀錄就不發；失敗下次排程自動重試）"""
    import logging as _lg
    log = _lg.getLogger(__name__)
    today = datetime.now(_TW_TZ).strftime("%Y%m%d")
    conn = get_conn()
    rows = conn.execute("SELECT stock_id, name, cost FROM watchlist WHERE cost IS NOT NULL AND cost > 0").fetchall()
    conn.close()
    token, chat = tg_creds()
    out = []
    for r in rows:
        sid, cost = r["stock_id"], float(r["cost"])
        try:
            lv = _levels_with_ref(sid, _watch_refs([sid]) or {sid: (cost, "cost", None)}, fresh=True)
        except Exception as ex:
            log.warning(f"[positions] {sid}: {ex}")
            continue
        if lv.get("error") or str(lv.get("date") or "").replace("-", "") != today:
            continue
        al = lv.get("alerts") or {}
        types = []
        if al.get("stop_hit"):
            types.append("stop_warn" if phase == "intraday" else "stop_close")
        elif phase == "close" and _pos_sent(sid, f"pos:stop_warn:{today}"):
            types.append("stop_clear")
        if al.get("target_hit"):
            types.append("target")
        keys = {}
        if phase == "close":                                 # 🩸 融資維持率（估計）≤140% 每週最多一次、跌破 130% 再一次
            try:
                import margin_maint as _mm
                mt = _mm.estimate_many([sid], {sid: lv.get("price")}).get(sid)
            except Exception:       # noqa: BLE001
                mt = None
            if mt and mt["level"] in ("call", "low"):
                lv["_maint"] = mt
                wk = datetime.now(_TW_TZ).strftime("%G-W%V")
                typ = "maint_call" if mt["level"] == "call" else "maint_low"
                if not _pos_sent(sid, f"pos:maint_call:{wk}") and not (typ == "maint_low" and _pos_sent(sid, f"pos:maint_low:{wk}")):
                    types.append(typ)
                    keys[typ] = f"pos:{typ}:{wk}"
        for typ in types:
            key = keys.get(typ) or f"pos:{typ}:{today}"
            if _pos_sent(sid, key):
                continue
            text = _pos_message(typ, sid, r["name"] or lv.get("name") or "", lv, cost)
            item = {"stock_id": sid, "type": typ, "key": key, "text": text, "sent": False}
            if not dry:
                if token and chat:
                    ok = asyncio.run(tg_send(text))
                    log_push(sid, _POS_HEAD[typ][0], key, ok)
                    item["sent"] = ok
                else:
                    log.info(f"[positions] Telegram 沒設定，略過 {sid} {typ}")
            out.append(item)
    if not dry:                      # 記下這次檢查（沒有持有股也記，才看得出排程有在跑）
        settings_set("positions_last", json.dumps({
            "phase": phase, "at": datetime.now(_TW_TZ).strftime("%Y-%m-%d %H:%M"), "held": len(rows),
            "notified": sum(1 for i in out if i.get("sent")), "pending": sum(1 for i in out if not i.get("sent")),
        }, ensure_ascii=False))
    return out


@app.get("/api/quality/research")
def api_quality_research():
    """⭐ 品質分研究結果（PLAN-B73，research/b73/quality_research.json）：條件說明、計分條件、各策略濾網與分組勝率"""
    import quality
    return quality.research()


_OPT_RES = {"mtime": None, "data": {}}


@app.get("/api/opt/research")
def api_opt_research():
    """⭐ 優化研究（PLAN-B82，research/b82/opt_research.json）：籌碼／月營收／進場時機／多策略共振，每個策略挑出的方法、樣本外結果、是否通過"""
    path = BASE_DIR / "research" / "b82" / "opt_research.json"
    try:
        mt = path.stat().st_mtime
        if _OPT_RES["mtime"] != mt:
            _OPT_RES.update(mtime=mt, data=json.loads(path.read_text(encoding="utf-8")))
        return _OPT_RES["data"]
    except Exception:      # noqa: BLE001  研究還沒跑完／檔案壞掉 → 網站當作沒有
        return {}


@app.get("/api/global-brief")
def api_global_brief(wave: int = 0):
    """08:30 盤前推播的國際盤區塊預覽（PLAN-B72 F；只抓不推）；wave=1 加上大盤解析那段（PLAN-B74 §9）"""
    import global_brief
    r = global_brief.brief()
    out = {"text": r["text"], "at": r["at"], "night": r["night"], "items": len(r["quotes"])}
    if wave:
        from wave.router import push_lines
        out["wave"] = chr(10).join(push_lines())
    return out


@app.get("/api/tape/status")
def api_tape_status():
    """🔥 盤中掛單（PLAN-B146）：今天盯幾檔、最後抓的時間、外盤／內盤分類比例、每檔四個條件、今天的訊號（△ 還沒回測）"""
    import tape_live
    out = tape_live.live_status()
    try:
        out["hist"] = tape_live.sig_hist()                            # B204 ④ 累積成績
    except Exception as e:     # noqa: BLE001
        out["hist"] = {"error": str(e)}
    return out


@app.get("/api/preopen/status")
def api_preopen_status():
    """🌅 盤前試撮（PLAN-B152）：強勢股 08:30～09:00 的試撮走勢、低開急拉／壓綠翻平標記、開盤後外盤比例（△ 還沒回測）"""
    import preopen_live
    return preopen_live.status()


@app.get("/api/preopen/days")
def api_preopen_days():
    """🌅 盤前試撮：每天的結果（pre_day 全部），給研究下載（B204 回測）"""
    import preopen_live
    return preopen_live.days_export()


@app.post("/api/tape/watch")
def api_tape_watch_add(body: dict):
    """🔥 盤中掛單：自己加要盯的股票（每天都盯；盤中加了馬上開始錄）"""
    import tape_live
    return tape_live.add_extra(str(body.get("sid", "")))


@app.delete("/api/tape/watch/{sid}")
def api_tape_watch_del(sid: str):
    import tape_live
    return tape_live.del_extra(sid)


@app.post("/api/smart/analyze")
def api_smart_analyze(body: dict):
    """B171 K 線智慧看盤：吃圖上那串 K 棒 [{o,h,l,c,v}]，回趨勢線、頸線、箱型、缺口、假突破／假跌破（還沒回測 △）"""
    import smartchart
    bars = (body or {}).get("bars") or []
    if not isinstance(bars, list) or len(bars) > 2000:
        raise HTTPException(status_code=400, detail="bars 要是 2,000 根以內的清單")
    return smartchart.analyze(bars, str((body or {}).get("interval") or "1d"))


@app.get("/api/stock/{stock_id}/depth")
def api_stock_depth(stock_id: str):
    """B224 K 線圖右邊：五檔掛單（證交所 MIS）＋最近成交明細（永豐逐筆，備用＝MIS 變化）"""
    import depth_live
    r = depth_live.depth(stock_id)
    if r is None:
        raise HTTPException(status_code=404, detail=f"找不到 {stock_id}（只有上市櫃股票有五檔）")
    return r


_QUOTES: dict = {}    # {sid: (時間, {close, change_pct, name} 或 None)}


@app.get("/api/quotes")
async def api_quotes(ids: str = ""):
    """B279 K 線圖右上的股票清單：一次拿整份清單的現價、漲跌％、股名（最多 240 檔；同一檔 20 秒內不重抓，抓不到的不回）"""
    import re
    from yahoo_price import get_stock_list
    sids = [s for s in dict.fromkeys(x.strip().upper() for x in ids.split(",")) if re.fullmatch(r"\d{4,6}[A-Z]?", s)][:240]
    now = _time.time()
    need = [s for s in sids if now - _QUOTES.get(s, (0, None))[0] > 20]
    if need:
        df = get_stock_list()
        mkt, nm = dict(zip(df["stock_id"], df["type"])), dict(zip(df["stock_id"], df["stock_name"]))
        got = await _fetch_rt_quotes(need, mkt)
        for s in need:
            q = got.get(s)
            if q:
                _QUOTES[s] = (now, {"close": q["close"], "change_pct": q["change_pct"], "name": nm.get(s) or ""})
            else:
                _QUOTES.pop(s, None)
    return {s: _QUOTES[s][1] for s in sids if s in _QUOTES}


@app.get("/api/tape/bars")
def api_tape_bars(day: str = ""):
    """🔥 盤中掛單：某一天全部 1 分 K（外盤量、內盤量、大單、五檔）＋訊號＋收盤，給研究下載（留 45 天）"""
    import tape_live
    return tape_live.bars_export(day or datetime.now(tape_live.TW).strftime("%Y%m%d"))


@app.get("/api/industry-map")
def api_industry_map():
    """選股結果的「產業」欄（B221）"""
    import deep_data
    return deep_data.industry_map()


@app.get("/api/s5-live/status")
def api_s5_live_status():
    """📈 盤中站上均線（B218）：今天最後檢查時間、候選數、目前成立清單"""
    import s5_live
    return s5_live.live_status()


@app.get("/api/fbd-live/status")
def api_fbd_live_status():
    """🪤 盤中假跌破（PLAN-B72 D）：今天最後檢查時間、候選數、成立清單、早上出現過的"""
    import fbd_live
    return fbd_live.live_status()


@app.get("/api/positions/status")
def api_positions_status():
    """盯盤狀態：上次檢查結果、下次排程時間（只回時間與數量，不含個股）"""
    try:
        last = json.loads(settings_get("positions_last") or "null")
    except Exception:
        last = None
    nxt = None
    try:
        times = [j.next_run_time for j in (_POS_SCHED.get_jobs() if _POS_SCHED else []) if j.next_run_time]
        nxt = min(times).astimezone(_TW_TZ).strftime("%Y-%m-%d %H:%M") if times else None
    except Exception:
        pass
    return {"running": _POS_SCHED is not None, "next": nxt, "last": last}


@app.get("/api/positions/check")
async def api_positions_check(phase: str = "close"):
    """只試算、不發送：回傳現在檢查會發哪些持股通知（驗證／除錯用）"""
    if phase not in ("intraday", "close"):
        raise HTTPException(status_code=400, detail="phase 只能是 intraday 或 close")
    items = await asyncio.to_thread(check_positions, phase, True)
    return JSONResponse(content=_sanitize_for_json({"phase": phase, "dry": True, "items": items}))


@app.get("/api/screen/warrant-top")
def api_screen_warrant_top():
    """認購前十大即時抓：盤中＝今天目前為止，週六日／收盤後＝最近交易日（週五）"""
    from yahoo_price import refresh_warrant_top
    return JSONResponse(content=_sanitize_for_json(refresh_warrant_top()))


@app.get("/api/screen/results")
def api_screen_results():
    from yahoo_price import get_scan_results
    from scanner import STRATEGIES
    raw = get_scan_results()   # {strategy_key: [result_dict, ...]}
    return JSONResponse(content=_sanitize_for_json({
        "finished_at": _scan_status_ts(),
        "data_date":   _scan_data_date(raw),
        "server_now":  _tw_now_iso(),
        "strategies":  STRATEGIES,
        "results":     raw,
    }))

@app.get("/api/margin/maint/{sid}")
def api_margin_maint(sid: str, close: float = None):
    """🩸 個股融資維持率（估計）＋近 60 天走勢（深度分析、K 線圖）"""
    import margin_maint as _mm
    r = _mm.estimate_one(sid.strip().upper(), close)
    return JSONResponse(content=_sanitize_for_json({"ok": bool(r), **(r or {"note": "沒有融資資料（不能融資、或還沒回補）"})}))


@app.get("/api/margin/market")
def api_margin_market():
    """大盤融資維持率（官方融資金額 ÷ 融資股票市值）"""
    import margin_maint as _mm
    return JSONResponse(content=_sanitize_for_json(_mm.market_maint()))


@app.get("/api/screen/strategy/{key}")
def api_screen_strategy(key: str):
    """單一策略目前的結果（🩸 融資維持率偏低：啟動回補完會單獨更新，不等整個掃描 → 點按鈕時抓這個）"""
    from yahoo_price import get_scan_results
    return JSONResponse(content=_sanitize_for_json({"key": key, "results": get_scan_results().get(key) or []}))

def _scan_status_ts():
    from yahoo_price import get_scan_status
    return get_scan_status()["finished_at"]

@app.post("/api/trigger-scan")
async def api_trigger_scan():
    """觸發 GitHub Actions 掃描 workflow"""
    import os, httpx
    token = os.getenv("GITHUB_PAT", "")
    if not token:
        raise HTTPException(status_code=500, detail="GITHUB_PAT 未設定")
    repo = os.getenv("GITHUB_REPO", "bubust/chip-tracke")
    workflow = "scan.yml"
    url = f"https://api.github.com/repos/{repo}/actions/workflows/{workflow}/dispatches"
    try:
        r = httpx.post(url, headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }, json={"ref": "main"}, timeout=15)
        if r.status_code == 204:
            return {"ok": True, "message": "GitHub Actions 掃描已觸發，約 5~10 分鐘後完成"}
        return {"ok": False, "message": f"GitHub API 回應 {r.status_code}: {r.text[:200]}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/scheduler/status")
def api_scheduler_status():
    """查看定時排程狀態（18:00 全市場掃描）"""
    try:
        jobs = [
            {"id": j.id, "next_run": str(j.next_run_time)}
            for j in _scan_sched.get_jobs()
        ]
        return {"running": _scan_sched.running, "jobs": jobs}
    except Exception as e:
        return {"running": False, "jobs": [], "error": str(e)}


@app.get("/api/scan-progress")
async def api_scan_progress():
    """讀取 GitHub Actions 掃描進度（從 GitHub repo scan_data/scan_progress.json）"""
    import supabase_store as sb
    raw = sb.kv_get("scan_progress")
    if not raw:
        return {"running": False, "progress": 0, "total": 0, "found": 0}
    try:
        import json
        return json.loads(raw)
    except Exception:
        return {"running": False, "progress": 0, "total": 0, "found": 0}


# ════════════════════════════════════════════════════════════════════════════
# 股票搜尋（從 stocks.csv）
# ════════════════════════════════════════════════════════════════════════════

@app.get("/api/stock-market/{stock_id}")
def api_stock_market(stock_id: str):
    """回傳單支股票的市場類型 twse/tpex"""
    try:
        from yahoo_price import get_stock_list
        stocks = get_stock_list()
        row = stocks[stocks["stock_id"] == stock_id]
        if row.empty:
            return {"market": "twse"}   # 預設上市
        return {"market": str(row.iloc[0]["type"])}
    except Exception:
        return {"market": "twse"}

@app.get("/api/search")
def api_search_stocks(q: str = ""):
    q = q.strip()
    if not q:
        return []
    try:
        from yahoo_price import get_stock_list
        stocks = get_stock_list()
        mask = (stocks["stock_id"].str.startswith(q) |
                stocks["stock_name"].str.contains(q, na=False))
        return stocks[mask].head(10)[["stock_id","stock_name","type"]].rename(
            columns={"stock_name": "name"}
        ).to_dict(orient="records")
    except Exception:
        return []


# ════════════════════════════════════════════════════════════════════════════
# Settings / Params API
# ════════════════════════════════════════════════════════════════════════════

@app.get("/api/params")
def api_get_params():
    return {
        "weights":    get_weights(),
        "thresholds": get_thresholds(),
        "defaults": {
            "weights":    DEFAULT_WEIGHTS,
            "thresholds": DEFAULT_THRESHOLDS,
        }
    }

@app.post("/api/params")
def api_save_params(body: ParamsBody):
    w = {k: float(v) for k, v in body.weights.items()    if k in DEFAULT_WEIGHTS}
    t = {k: float(v) for k, v in body.thresholds.items() if k in DEFAULT_THRESHOLDS}
    save_params(w, t)
    return {"ok": True, "saved_weights": len(w), "saved_thresholds": len(t)}

@app.post("/api/params/reset")
def api_reset_params():
    conn = get_conn()
    conn.execute("DELETE FROM settings WHERE key LIKE 'w_%' OR key LIKE 't_%'")
    conn.commit()
    conn.close()
    return {"ok": True}

@app.get("/api/params/strategies")
def get_strategy_params():
    conn = get_conn()
    rows = conn.execute("SELECT key, value FROM settings WHERE key LIKE 'sp_%'").fetchall()
    conn.close()
    saved = {}
    for r in rows:
        sk = r['key'][3:]   # 去掉 'sp_' prefix
        try:
            saved[sk] = json.loads(r['value'])
        except Exception:
            pass
    result = {}
    for skey, schema in STRATEGY_PARAMS_SCHEMA.items():
        saved_vals = saved.get(skey, {})
        params = {}
        for field in schema:
            params[field['key']] = saved_vals.get(field['key'], field['default'])
        result[skey] = {"schema": schema, "values": params, "testable": skey in _PRICE_FNS_KEYS()}
    return result


def _PRICE_FNS_KEYS():
    from scanner import PRICE_STRATEGY_FNS
    return set(PRICE_STRATEGY_FNS)

@app.post("/api/params/strategies/{strategy_key}/test")
async def post_strategy_test(strategy_key: str, request: Request):
    """B213 設定頁「🔍 掃描」：用畫面上的參數（不用先儲存）只跑這一個策略、全市場掃一次（只用價格快取）"""
    import strat_test
    body = await request.json()
    params = {k: v for k, v in (body or {}).items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    return strat_test.start(strategy_key.strip().upper(), params)


@app.get("/api/params/strategies/test/status")
def get_strategy_test_status():
    import strat_test
    st = strat_test.status()
    return JSONResponse(content=_sanitize_for_json(st))


@app.put("/api/params/strategies/{strategy_key}")
async def put_strategy_params(strategy_key: str, request: Request):
    body = await request.json()
    conn = get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
        (f"sp_{strategy_key}", json.dumps(body))
    )
    conn.commit()
    conn.close()
    return {"ok": True}

@app.get("/api/settings")
def api_get_settings():
    token, chat_id = tg_creds()
    masked  = (token[:10] + "...") if len(token) > 10 else token
    return {
        "telegram_token_masked": masked,
        "telegram_chat_id": chat_id,
        "has_token": bool(token),
    }

@app.post("/api/settings/telegram")
def api_save_telegram(body: TelegramSettings):
    settings_set("telegram_token",   body.token.strip())
    settings_set("telegram_chat_id", body.chat_id.strip())
    return {"ok": True}


# ════════════════════════════════════════════════════════════════════════════
# Telegram Push API
# ════════════════════════════════════════════════════════════════════════════

@app.post("/api/telegram/test")
async def api_tg_test():
    ok = await tg_send("✅ 籌碼追蹤系統測試訊息\n連線正常！")
    if not ok:
        raise HTTPException(status_code=400, detail="推播失敗，請確認 token 與 chat_id")
    return {"ok": True}

@app.post("/api/telegram/push/{stock_id}")
async def api_tg_push_stock(stock_id: str):
    records = load_stock_history(stock_id)
    if not records:
        raise HTTPException(status_code=404, detail=f"{stock_id} 尚無資料")
    msg = format_stock_message(stock_id, records)
    ok  = await tg_send(msg)
    latest = records[-1]
    log_push(stock_id, latest.get("signal_emoji","⚪"), latest.get("signal_title","?"), ok)
    if not ok:
        raise HTTPException(status_code=400, detail="Telegram 推播失敗")
    return {"ok": True}

@app.post("/api/telegram/push-custom")
async def api_tg_push_custom(body: CustomMessage):
    ok = await tg_send(body.text)
    if not ok:
        raise HTTPException(status_code=400, detail="Telegram 推播失敗")
    return {"ok": True}


# ════════════════════════════════════════════════════════════════════════════
# Status / Push Log
# ════════════════════════════════════════════════════════════════════════════

@app.get("/api/status")
def api_status():
    conn = get_conn()
    cache_count    = conn.execute("SELECT COUNT(*) FROM market_raw").fetchone()[0]
    watchlist_count = conn.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0]
    conn.close()
    last_refresh = settings_get("last_refresh")
    return {
        "cache_count":      cache_count,
        "watchlist_count":  watchlist_count,
        "last_refresh":     last_refresh,
        "db_path":          str(DB_PATH),
    }

@app.get("/api/push-log")
def api_push_log(limit: int = 20):
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM push_log ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]

@app.delete("/api/cache")
def api_clear_cache():
    from chip_tracker_v2 import clear_bad_cache
    deleted = clear_bad_cache()
    return {"ok": True, "deleted": deleted}


# ════════════════════════════════════════════════════════════════════════════
# 首頁
# ════════════════════════════════════════════════════════════════════════════

@app.get("/api/debug/yahoo/{stock_id}")
async def debug_yahoo(stock_id: str):
    """Debug: 查看 Yahoo 原始 meta + 解析後 DataFrame 的最後幾行，確認補丁是否正確觸發"""
    import asyncio, time as _time
    from yahoo_price import get_stock_list
    import httpx, datetime as _dt

    stocks = get_stock_list()
    row = stocks[stocks["stock_id"] == stock_id]
    market = "twse" if row.empty else str(row.iloc[0]["type"])
    suffixes = [".TW"] if market == "twse" else [".TWO", ".TW"]

    now = int(_time.time())
    p1  = now - 730 * 86400  # 2y
    params = {"interval": "1d", "period1": p1, "period2": now, "events": "split"}   # 配股／減資：解析時乘回實際成交價

    async with httpx.AsyncClient(verify=False, timeout=15,
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}) as client:
        for suffix in suffixes:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{stock_id}{suffix}"
            try:
                r = await client.get(url, params=params)
                raw = r.json()
                result = (raw.get("chart", {}).get("result") or [{}])[0]
                meta   = result.get("meta", {})
                from yahoo_price import _parse_yahoo_json
                df = _parse_yahoo_json(raw)
                if df.empty:
                    continue

                rmt = meta.get("regularMarketTime", 0)
                rmp = meta.get("regularMarketPrice")
                rmo = meta.get("regularMarketOpen")
                rmh = meta.get("regularMarketDayHigh")
                rml = meta.get("regularMarketDayLow")
                rmv = meta.get("regularMarketVolume")
                # regularMarketTime 轉台灣時間
                rmt_tw = (_dt.datetime.utcfromtimestamp(int(rmt)) + _dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M") if rmt else None

                last5 = df.tail(5)[["date","open","high","low","close","volume"]].to_dict("records")
                return {
                    "stock_id":   stock_id,
                    "suffix":     suffix,
                    "total_rows": len(df),
                    "last_date":  df.iloc[-1]["date"],
                    "meta": {
                        "regularMarketTime_tw": rmt_tw,
                        "regularMarketOpen":    rmo,
                        "regularMarketDayHigh": rmh,
                        "regularMarketDayLow":  rml,
                        "regularMarketPrice":   rmp,
                        "regularMarketVolume":  rmv,
                    },
                    "last5_rows": last5,
                    "last_is_red_k": bool(float(df.iloc[-1]["close"]) > float(df.iloc[-1]["open"])) if df.iloc[-1]["open"] else None,
                }
            except Exception as e:
                return {"error": str(e), "suffix": suffix}
    return {"error": "no data"}


@app.get("/api/debug/bb/{stock_id}")
async def debug_bb(stock_id: str):
    """Debug: 查看 Yahoo 抓到的原始資料及 BB 計算過程"""
    import asyncio, time
    from yahoo_price import _fetch_yahoo_async, get_stock_list
    from scanner import calc_bb_score
    import httpx

    stocks = get_stock_list()
    row = stocks[stocks["stock_id"] == stock_id]
    market = "twse" if row.empty else str(row.iloc[0]["type"])
    suffixes = [".TW"] if market == "twse" else [".TWO", ".TW"]

    sem = asyncio.Semaphore(5)
    now = int(time.time())
    p1 = now - 365 * 86400
    params = {"interval": "1d", "period1": p1, "period2": now, "events": "split"}   # 配股／減資：解析時乘回實際成交價
    async with httpx.AsyncClient(verify=False, timeout=15) as client:
        for suffix in suffixes:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{stock_id}{suffix}"
            try:
                r = await client.get(url, params=params)
                from yahoo_price import _parse_yahoo_json
                df = _parse_yahoo_json(r.json())
                if df.empty: continue
                closes = df["close"]
                ma20 = float(closes.rolling(20).mean().iloc[-1])
                std20 = float(closes.rolling(20).std(ddof=0).iloc[-1])
                last_close = float(df.iloc[-1]["close"])
                last_date = df.iloc[-1]["date"]
                raw_score = (last_close - ma20) / (2 * std20) * 10 if std20 > 0 else 0
                return {
                    "stock_id": stock_id, "suffix": suffix,
                    "total_rows": len(df),
                    "last_date": last_date,
                    "last_close": round(last_close, 2),
                    "ma20": round(ma20, 2),
                    "std20": round(std20, 4),
                    "upper_band": round(ma20 + 2*std20, 2),
                    "lower_band": round(ma20 - 2*std20, 2),
                    "raw_score": round(raw_score, 2),
                    "bb_score": calc_bb_score(df),
                    "last_10_closes": [round(float(x), 2) for x in closes.tail(10).tolist()],
                }
            except Exception as e:
                return {"error": str(e)}
    return {"error": "no data"}

@app.get("/api/debug/prices")
async def debug_prices():
    """Debug: 直接呼叫各現價來源，回傳原始結構與解析結果，方便確認 Render 上可連到哪些 API"""
    out = {}
    hdrs = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.twse.com.tw/",
    }
    async with httpx.AsyncClient(headers=hdrs, timeout=20, follow_redirects=True, verify=False) as client:
        def _inspect(label, r_status, jdata):
            """解析回傳的 JSON，找出所有可能藏資料的位置"""
            info = {"status": r_status, "top_keys": list(jdata.keys()),
                    "stat": jdata.get("stat"), "date": jdata.get("date")}
            # 檢查 tables 陣列
            tables = jdata.get("tables") or []
            info["tables_count"] = len(tables)
            info["tables_summary"] = []
            all_rows = []
            for i, tbl in enumerate(tables):
                if not isinstance(tbl, dict):
                    info["tables_summary"].append({"i": i, "type": str(type(tbl))})
                    continue
                tbl_data = tbl.get("data") or tbl.get("rows") or []
                info["tables_summary"].append({
                    "i": i,
                    "title": tbl.get("title", ""),
                    "keys": list(tbl.keys()),
                    "data_rows": len(tbl_data),
                    "fields": tbl.get("fields", [])[:5],
                    "sample": tbl_data[0] if tbl_data else None,
                })
                all_rows.extend(tbl_data)
            # 也檢查根層的 data/data8/aaData
            for k in ["data", "data8", "data9", "aaData"]:
                v = jdata.get(k) or []
                if v:
                    info[f"root_{k}_count"] = len(v)
                    info[f"root_{k}_sample"] = v[0] if v else None
            info["total_rows_found"] = len(all_rows)
            return info

        # MI_INDEX
        try:
            r = await client.get(
                "https://www.twse.com.tw/exchangeReport/MI_INDEX",
                params={"response": "json", "type": "ALLBUT0999"},
            )
            jdata = r.json() if r.status_code == 200 else {}
            out["mi_index"] = _inspect("mi_index", r.status_code, jdata)
        except Exception as e:
            out["mi_index"] = {"error": str(e)}

        # MIS — 嘗試多個 session 入口，看哪個能取得 cookie
        MIS_BASE = "https://mis.twse.com.tw"
        UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        mis_entries = [
            f"{MIS_BASE}/",
            f"{MIS_BASE}/stock/",
            f"{MIS_BASE}/stock/fibest.jsp",
            f"{MIS_BASE}/stock/fibest.jsp?lang=zh_TW",
        ]
        out["mis_session"] = {}
        for entry_url in mis_entries:
            try:
                async with httpx.AsyncClient(timeout=12, follow_redirects=True, verify=False,
                                             headers={"User-Agent": UA}) as mis_client:
                    sess_r = await mis_client.get(entry_url,
                        headers={"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})
                    cookies_got = dict(mis_client.cookies)
                    price_r = await mis_client.get(
                        f"{MIS_BASE}/stock/api/getStockInfo.jsp",
                        headers={"Accept": "application/json, text/javascript, */*; q=0.01",
                                 "Referer": entry_url,
                                 "X-Requested-With": "XMLHttpRequest"},
                        params={"ex_ch": "tse_2303.tw|tse_3481.tw|otc_5314.tw", "json": "1", "delay": "0",
                                "_": str(int(_time.time() * 1000))},
                    )
                    items = price_r.json().get("msgArray", []) if price_r.status_code == 200 else []
                    out["mis_session"][entry_url] = {
                        "session_status": sess_r.status_code,
                        "cookies": list(cookies_got.keys()),
                        "price_status": price_r.status_code,
                        "z_values": {i.get("c"): i.get("z") for i in items},
                    }
            except Exception as e:
                out["mis_session"][entry_url] = {"error": str(e)}

        # FinMind — 測試今日收盤 + 分鐘資料
        import datetime as _dt
        today_str = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=8))).date().strftime("%Y-%m-%d")
        FINMIND_TOKEN = _FINMIND_TOKEN
        for fm_dataset in ["TaiwanStockPrice", "TaiwanStockPriceMinute"]:
            try:
                fm_r = await client.get(
                    "https://api.finmindtrade.com/api/v4/data",
                    params={"dataset": fm_dataset, "stock_id": "2303",
                            "start_date": today_str, "token": FINMIND_TOKEN},
                )
                fm_data = fm_r.json() if fm_r.status_code == 200 else {}
                fm_rows = fm_data.get("data", [])
                out[f"finmind_{fm_dataset}"] = {
                    "status": fm_r.status_code,
                    "rows": len(fm_rows),
                    "latest": fm_rows[-1] if fm_rows else None,
                    "msg": fm_data.get("msg", ""),
                }
            except Exception as e:
                out[f"finmind_{fm_dataset}"] = {"error": str(e)}

        # Fugle — 台灣券商即時 API（demo key 有限制但免費）
        for fugle_url in [
            "https://api.fugle.tw/realtime/v0.3/intraday/quote?symbolId=2303&apiToken=demo",
            "https://api.fugle.tw/marketdata/v1.0/stock/intraday/quote/2303",
        ]:
            try:
                fg_r = await client.get(fugle_url, headers={"X-API-KEY": "demo"})
                fg_data = fg_r.json() if fg_r.status_code == 200 else {}
                out[f"fugle_{fugle_url.split('/')[-1].split('?')[0]}"] = {
                    "status": fg_r.status_code,
                    "keys": list(fg_data.keys())[:10],
                    "sample": str(fg_data)[:300],
                }
            except Exception as e:
                out[f"fugle_{fugle_url.split('/')[-1].split('?')[0]}"] = {"error": str(e)}

    # 也順帶重置快取，強制下次重新抓
    global _PRICE_ALL_TS
    _PRICE_ALL_TS = 0.0
    out["cache_reset"] = True
    return out


_BUILD_CACHE = {"mtime": None, "id": ""}


@app.get("/api/build")
def api_build():
    """網頁版本代碼（dashboard.html 內容雜湊）：手機分頁開很久沒重新整理時，網頁比對到不一樣就提示更新"""
    import hashlib
    html_path = BASE_DIR / "dashboard.html"
    try:
        mt = html_path.stat().st_mtime
        if _BUILD_CACHE["mtime"] != mt:
            _BUILD_CACHE.update(mtime=mt, id=hashlib.sha1(html_path.read_bytes()).hexdigest()[:12])
    except OSError:
        pass
    return JSONResponse({"build": _BUILD_CACHE["id"]}, headers={"Cache-Control": "no-store"})


@app.get("/")
def root():
    html_path = BASE_DIR / "dashboard.html"
    if html_path.exists():
        return FileResponse(html_path)
    return JSONResponse({"error": "dashboard.html not found"}, status_code=404)

@app.get("/warrant/")
def warrant_index():
    return FileResponse(str(WARRANT_FRONTEND / "index.html"))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("server:app", host="0.0.0.0", port=port)
