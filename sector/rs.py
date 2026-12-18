"""B211 用戶 12/18「右下角把類股的強弱列出來，用力道的邏輯，去跟大盤對比，分出稍強、稍弱。要分加權跟櫃買，然後點進去也要把個股分類」

- 大盤：上市跟加權指數（TWII）比、上櫃跟櫃買指數（TWOII）比；最近 4 段＝rs_scan.index_legs（跟選股「💪 比大盤稍強」同一套）。
- 類股：同一個產業、同一個市場的股票（至少 3 檔）收盤等權重拼一條指數，用 rs_scan.compare_arr／classify 判稍強／稍弱
  （類股指數沒有盤中高低點，高低都用收盤），近 60 天跟大盤的相關 ≥ 0.5 才算「很像大盤」。
- 個股：點進類股後，每一檔照選股同一套跟大盤比（用自己的最高最低），分稍強／稍弱／其他。
- 方法還沒回測類股這個用法（B186 回測個股 △），網站標 △。
"""
from __future__ import annotations

import logging
import sqlite3
import threading
import time
from typing import Optional

import numpy as np
import pandas as pd

import rs_scan as RS

log = logging.getLogger(__name__)
MKT = {"twse": ("TWII", "加權"), "tpex": ("TWOII", "櫃買")}
MIN_MEMBERS = 3
DAYS = 320                                                             # 4 段通常在半年內；多抓一點給相關係數
TTL = 900
_cache: dict = {"t": 0.0, "key": None, "data": None}
_lock = threading.Lock()


def _index(mkt: str) -> Optional[dict]:
    from wave import data as D
    df = D.load_idx(MKT[mkt][0])
    if df.empty or len(df) < 120:
        try:
            D.ensure_history(background=True)                         # 櫃買指數第一次：背景從 Yahoo 回補
        except Exception:      # noqa: BLE001
            pass
        return None
    return RS._prep(df)


def _prices(cut: str) -> dict:
    """price_daily（掃描用的價格快取）cut 之後的日 K → {sid: DataFrame}"""
    from chip_tracker_v2 import DB_PATH
    con = sqlite3.connect(str(DB_PATH))
    try:
        parts = list(pd.read_sql_query("SELECT date, stock_id, high, low, close, volume FROM price_daily WHERE date >= ? ORDER BY stock_id, date",
                                       con, params=(cut,), chunksize=50000))
    finally:
        con.close()
    if not parts:
        return {}
    df = pd.concat(parts, ignore_index=True)
    df["date"] = df["date"].astype(str).str.replace("-", "").str[:8]
    return {str(s): g.drop(columns=["stock_id"]).reset_index(drop=True) for s, g in df.groupby("stock_id") if len(g) >= 60}


def _members() -> dict:
    """{sector_id: [stock_id, ...]}、{stock_id: 'twse'|'tpex'}、{stock_id: 股名}、{sector_id: 名稱}"""
    from yahoo_price import get_stock_list
    from .db import db
    st = get_stock_list()
    mk = dict(zip(st["stock_id"], st["type"]))
    nm = dict(zip(st["stock_id"], st["stock_name"]))
    with db() as c:
        rows = c.execute("SELECT stock_id, sector_id FROM stock_sector_map").fetchall()
        names = {r["sector_id"]: r["sector_name"] or r["sector_id"] for r in c.execute("SELECT sector_id, sector_name FROM sector_master").fetchall()}
    sec: dict = {}
    for r in rows:
        sec.setdefault(r["sector_id"], []).append(str(r["stock_id"]))
    return sec, mk, nm, names


def ew_index(dfs: list) -> Optional[tuple]:
    """等權重：每天有資料的股票漲跌平均 → (日期陣列, 指數陣列)"""
    if not dfs:
        return None
    al = pd.concat([d.set_index("date")["close"].rename(i) for i, d in enumerate(dfs)], axis=1).sort_index()
    r = al.pct_change().mean(axis=1, skipna=True).fillna(0.0)
    lvl = (1 + r).cumprod() * 100
    return np.array(al.index, dtype=str), lvl.to_numpy(float)


def judge(ix: dict, ds, hi, lo, cl) -> dict:
    """力道：跟大盤最近 4 段比 → {cls: strong|weak|None, n_strong, n_weak, excess(%), corr, legs:[...]}"""
    legs = RS.index_legs(ix, str(ds[-1]))
    cmp = RS.compare_arr(ds, hi, lo, cl, legs)
    if not cmp:
        return {"cls": None, "why": "資料不夠 4 段"}
    cls = RS.classify(cmp)
    cr = RS.corr_arr(ix, ds, cl)
    why = None
    if cls and (cr is None or cr < RS.MIN_CORR):
        cls, why = None, f"走勢跟大盤不像（相關 {cr:.2f}）" if cr is not None else "走勢跟大盤不像"
    if cmp["split"]:
        why = "有單日漲跌超過 11%（分割、減資或飆股）"
    return {"cls": cls, "why": why, "excess": round(cmp["excess"] * 100, 2), "corr": None if cr is None else round(cr, 2),
            "n_strong": sum(r["strong"] == "ok" for r in cmp["legs"]), "n_weak": sum(r["weak"] == "ok" for r in cmp["legs"]),
            "legs": [{"from": r["d_from"], "to": r["d_to"], "d": r["d"], "idx": round(r["pct"] * 100, 2), "me": round(r["stk"] * 100, 2)}
                     for r in cmp["legs"]]}


def compute() -> dict:
    from datetime import datetime, timedelta
    cut = (datetime.now() - timedelta(days=DAYS)).strftime("%Y%m%d")
    px = _prices(cut)
    sec, mk, nm, secname = _members()
    out = {"ok": True, "markets": {}, "stocks": {}}
    for m, (sym, label) in MKT.items():
        ix = _index(m)
        if not ix:
            out["markets"][m] = {"label": label, "error": f"{label}指數還沒有資料（第一次要等背景回補）", "rows": []}
            continue
        rows, stocks = [], {}
        for sid_, ids in sec.items():
            mem = [s for s in ids if mk.get(s) == m and s in px and not s.startswith("00")]
            per = []
            for s in mem:
                d = px[s]
                ds = d["date"].to_numpy(str)
                r = judge(ix, ds, d["high"].to_numpy(float), d["low"].to_numpy(float), d["close"].to_numpy(float))
                c = d["close"].to_numpy(float)
                per.append({"stock_id": s, "name": nm.get(s, s), "close": round(float(c[-1]), 2),
                            "chg": round((c[-1] / c[-2] - 1) * 100, 2) if len(c) > 1 and c[-2] else None,
                            "vol": int(d["volume"].iloc[-1] or 0) if pd.notna(d["volume"].iloc[-1]) else None, **r})
            stocks[sid_] = per
            if len(mem) < MIN_MEMBERS:
                continue
            ew = ew_index([px[s] for s in mem])
            if not ew:
                continue
            ds, lvl = ew
            r = judge(ix, ds, lvl, lvl, lvl)
            rows.append({"sector_id": sid_, "name": secname.get(sid_, sid_), "n": len(mem),
                         "n_s": sum(p["cls"] == "strong" for p in per), "n_w": sum(p["cls"] == "weak" for p in per),
                         "ret5": round(float(lvl[-1] / lvl[-6] - 1) * 100, 2) if len(lvl) > 6 else None, **r})
        rows.sort(key=lambda x: -(x.get("excess") or -999))
        out["markets"][m] = {"label": label, "date": str(ix["dates"][-1]),
                             "legs": [{"from": g["d_from"], "to": g["d_to"], "d": g["d"], "pct": round(g["pct"] * 100, 2)}
                                      for g in RS.index_legs(ix, str(ix["dates"][-1]))], "rows": rows}
        out["stocks"][m] = stocks
    return out


def get(force: bool = False) -> dict:
    with _lock:
        if not force and _cache["data"] is not None and time.time() - _cache["t"] < TTL:
            return _cache["data"]
        try:
            d = compute()
        except Exception as e:      # noqa: BLE001
            log.exception("[sector rs] 算不出來")
            return {"ok": False, "error": f"算不出來：{e}"}
        if not any(m.get("error") for m in d["markets"].values()):     # 指數還沒回補好的不記，下次再算
            _cache.update(t=time.time(), data=d)
        return d
