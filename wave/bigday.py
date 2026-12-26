"""B248 台指期「大漲大跌日順著做」：只記錄、不當進場單（規則和判定方式寫死在 PLAN-B248.md，上線後不改）

10:45 時離昨天日盤收盤已經走超過一天份（日 K 含夜盤、最近 14 天平均高低差，只用到昨天）→ 順著做到日盤收盤，停損半天份、停利四分之一天份。
每個交易日都存一列（沒訊號也存）和 10:45 以後的走勢 → 「隨便進場」的對照＝同方向、同樣停損停利套到同期每一天（跟考試同一種算法）。
純函式：daily、fill、day_info、walk；lock() 寫進 bigday_rec（進場資料記了就不改，出場補上後也不改）。跟研究逐筆比對：research/b248/check.py"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional

from . import data as D, futdata as FD

log = logging.getLogger(__name__)
START = "2026-12-28"          # 這天起的都算上線後的成績；之前的是回算
N_ATR, SL, TP, COST = 14, .5, .25, .0002
LOCK = .09                    # 離昨收 9% 以上而且 5 分鐘都不動＝鎖住
BACK = 40                     # 第一次上線往回算幾個交易日
DDL = ("CREATE TABLE IF NOT EXISTS bigday_rec (date TEXT PRIMARY KEY, atr REAL, pc REAL, px REAL, mv REAL, lk INTEGER, side INTEGER, e REAL, end_ts INTEGER, "
       "x REAL, why INTEGER, xt INTEGER, path TEXT, done INTEGER DEFAULT 0, created TEXT)")
_lock = threading.Lock()
_cache: dict = {"t": 0.0, "data": None}


@lru_cache(maxsize=1)
def stats() -> dict:
    try:
        return json.loads((Path(__file__).parent / "bigday_bt.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ── 純函式 ───────────────────────────────────────────────────────────────────
def _at(d: str, h: int, m: int = 0) -> int:
    return int(datetime.strptime(d[:10], "%Y-%m-%d").replace(hour=h, minute=m, tzinfo=D.TW).timestamp())


def third_wed(d: str) -> str:
    f = date(int(d[:4]), int(d[5:7]), 1)
    return (f + timedelta(days=(2 - f.weekday()) % 7 + 14)).isoformat()


def is_settle(d: str, days) -> bool:
    """結算日＝第三個星期三，遇休市順延；days＝已知的交易日（要包含 d 以前的）"""
    w = third_wed(d)
    return d >= w and not any(w <= x < d for x in days)


def near(d: str, days) -> str:
    """那天日盤的近月（YYYYMM）"""
    y, m = int(d[:4]), int(d[5:7])
    if d > third_wed(d) and not is_settle(d, days):
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return f"{y}{m:02d}"


def daily(rows) -> list:
    """fut_daily 的列（日盤＋夜盤）→ 一天一列 {date, h, l, c, con, ref}；ref＝同一個月份前一天的日盤收盤（換月不會有假跳空）"""
    g: dict = {}
    for r in rows:
        g.setdefault(str(r["date"])[:10], {})[r["sess"]] = r
    out = []
    for d in sorted(g):
        y, n = g[d].get("day"), g[d].get("night")
        if not y or not y["c"]:
            continue
        s = [y] + ([n] if n and n["c"] else [])
        out.append({"date": d, "h": max(x["h"] for x in s), "l": min(x["l"] for x in s), "c": y["c"], "con": y["contract"] or "", "ref": (n or {})["ref_close"] if n else None})
    return out


def fill(days: list, bars: list, now_ts: float) -> list:
    """日資料還沒進來、日盤已經收完的那幾天，用 5 分 K 拼"""
    out, last = list(days), days[-1]["date"] if days else ""
    ds = sorted({FD.tw_dt(b[0]).strftime("%Y-%m-%d") for b in bars})
    for d in ds:
        a, z = _at(d, 8, 45), _at(d, 13, 45)
        if d <= last or z + 60 > now_ts:
            continue
        if sum(1 for b in bars if a <= b[0] < z) < 40:                         # 整天鎖漲跌停的日子只有 40 幾根
            continue
        p = _at(out[-1]["date"], 15) if out else a
        q = [b for b in bars if p <= b[0] < z]
        out.append({"date": d, "h": max(b[2] for b in q), "l": min(b[3] for b in q), "c": [b for b in q if b[0] < z][-1][4], "con": "", "ref": None})
    return out


def atr_after(days: list, k: int) -> Optional[float]:
    """到第 k 天收盤為止 14 天的平均高低差（佔收盤的比例，含跳空）"""
    if k < N_ATR:
        return None
    t = 0.
    for i in range(k - N_ATR + 1, k + 1):
        x = days[i]
        p = x["ref"] or days[i - 1]["c"]
        t += (max(x["h"], p) - min(x["l"], p)) / x["c"]
    return t / N_ATR


def prev_close(days: list, k: int, d: str, bars: list, today: Optional[dict] = None, live_ref=None) -> float:
    """第 k 天（d 的前一個交易日）日盤收盤，跟 d 同一個月份的價。用期交所的收盤（B254：盤中抓的 5 分 K 最後一根常差幾十點）；前一天是結算日才要換月份"""
    p = days[k]
    tds = [x["date"] for x in days[max(0, k - 25):k + 1]]
    if not is_settle(p["date"], tds[:-1]):
        if p["con"] in ("", near(d, tds)):
            return p["c"]
        a, z = _at(p["date"], 8, 45), _at(p["date"], 13, 45)
        q = [b[4] for b in bars if a <= b[0] < z]
        return q[-1] if len(q) >= 50 else p["c"]
    nm = near(d, tds)
    if p["con"] == nm:
        return p["c"]
    if today and today["ref"] and today["con"] == nm:
        return today["ref"]
    return float(live_ref) if live_ref and abs(live_ref / p["c"] - 1) < .05 else p["c"]


def day_info(d: str, days: list, k: int, bars: list, today: Optional[dict] = None, live_ref=None) -> Optional[dict]:
    """d 這天 10:45 的樣子（只用當時看得到的）；days[k]＝前一個交易日。資料不夠回 None"""
    a = atr_after(days, k)
    t = _at(d, 10, 45)
    b0 = [b for b in bars if t - 900 <= b[0] < t]
    b1 = [b for b in bars if t <= b[0] <= t + 900]
    if not a or not b0 or not b1:
        return None
    p = days[k]["date"]                                                        # 中間少了交易日 → 昨收會拿錯天（B246 踩過），先不記，等資料補齊
    if (date.fromisoformat(d) - date.fromisoformat(p)).days > 12 or sum(1 for b in bars if _at(p, 23, 59) <= b[0] < _at(d, 0) and 525 <= (b[0] + 28800) % 86400 // 60 < 825) >= 40:
        return None
    pc, px = prev_close(days, k, d, bars, today, live_ref), b0[-1][4]
    mv = (px / pc - 1) / a
    st = is_settle(d, [x["date"] for x in days[max(0, k - 25):k + 1]])
    y = b0[-1]
    lk = int(abs(px / pc - 1) >= LOCK and y[2] == y[3] == b1[0][1])           # 鎖在漲停／跌停：追不到，不記
    return {"date": d, "atr": a, "pc": pc, "px": px, "mv": mv, "lk": lk, "side": 0 if abs(mv) < 1 or lk else 1 if mv > 0 else -1, "e": b1[0][1], "t0": b1[0][0], "end_ts": _at(d, 13, 25 if st else 45)}


def walk(bars: list, side: int, atr: float, t0: int, end_ts: int, e: float, closed: bool) -> Optional[tuple]:
    """→ (出場價, 0 收盤／1 停損／2 停利, 出場那根的時間)；還沒結束回 None"""
    st, tg = e * (1 - side * SL * atr), e * (1 + side * TP * atr)
    q = [b for b in bars if t0 <= b[0] < end_ts]
    for ts, o, h, l, c in (b[:5] for b in q):
        if (l <= st) if side > 0 else (h >= st):
            return (min(st, o) if side > 0 else max(st, o)), 1, ts
        if (h >= tg) if side > 0 else (l <= tg):
            return (max(tg, o) if side > 0 else min(tg, o)), 2, ts
    return (q[-1][4], 0, q[-1][0]) if closed and q and q[-1][0] >= end_ts - 900 else None


def ret(side: int, e: float, x: float) -> float:
    return side * (x / e - 1) - COST


# ── 記錄 ─────────────────────────────────────────────────────────────────────
def _rows(sql: str, a=()) -> list:
    with D.db() as c:
        return [dict(r) for r in c.execute(sql, a).fetchall()]


def lock(now: Optional[datetime] = None, live: Optional[list] = None, live_ref=None) -> int:
    """把還沒記的交易日記進去、還沒結束的補上出場。live＝盤中抓到的 5 分 K（含還沒收完的那根，只用來拿 10:45 的開盤價）"""
    now = now or D.tw_now()
    ts, today = now.timestamp(), now.strftime("%Y-%m-%d")
    with D.db() as c:
        c.execute(DDL)
    have = {r["date"]: r["done"] for r in _rows("SELECT date,done FROM bigday_rec")}
    days = daily(_rows("SELECT date,sess,contract,h,l,c,ref_close FROM fut_daily WHERE date>=? AND date<=? ORDER BY date", ((now - timedelta(days=130)).strftime("%Y-%m-%d"), today)))
    if len(days) < N_ATR + 2:
        return 0
    since = max(now - timedelta(days=12 if have else 75), datetime.fromtimestamp(_at(days[N_ATR]["date"], 0), D.TW))
    bars = [b for b in FD.load_bars5("TX", int(since.timestamp())) if b[4] is not None]
    full = {b[0]: b for b in bars}
    for b in live or []:                                                       # 還沒收完的那根：只拿開盤價用
        full.setdefault(b[0], b)
    allb = [full[k] for k in sorted(full)]
    days = fill(days, bars, ts)
    by = {x["date"]: i for i, x in enumerate(days)}
    cand = [x["date"] for x in days if x["date"] >= since.strftime("%Y-%m-%d")][-BACK:]
    if today not in by and now.weekday() < 5 and ts >= _at(today, 10, 45) and any(b[0] >= _at(today, 8, 45) for b in allb):
        cand.append(today)
    n = 0
    for d in cand:
        if d in have or d < min(have, default=d):
            continue
        k = by[d] - 1 if d in by else len(days) - 1
        if k < N_ATR:
            continue
        x = day_info(d, days, k, allb, days[by[d]] if d in by else None, live_ref)
        if not x:
            continue
        with D.db() as c:
            c.execute("INSERT OR IGNORE INTO bigday_rec(date,atr,pc,px,mv,lk,side,e,end_ts,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (d, x["atr"], x["pc"], x["px"], x["mv"], x["lk"], x["side"], x["e"], x["end_ts"], now.strftime("%Y-%m-%d %H:%M:%S")))
        n += 1
    for r in _rows("SELECT * FROM bigday_rec WHERE done=0"):
        t0, got = _at(r["date"], 10, 45), {}
        q = [b for b in bars if t0 <= b[0] < r["end_ts"]]
        closed = ts > r["end_ts"] + 60 and bool(q) and q[-1][0] >= r["end_ts"] - 900
        if r["side"] and r["x"] is None:
            w = walk(q, r["side"], r["atr"], t0, r["end_ts"], r["e"], closed)
            if w:
                got.update(x=w[0], why=w[1], xt=w[2])
        if closed and (len(q) >= 28 or r["lk"]):                                # 收盤後把 10:45 以後的走勢存起來（當「隨便進場」的對照）
            got.update(path=json.dumps([[round(b[k] / r["e"], 6) for b in q] for k in (2, 3, 4)]), done=1)
        if got:
            with D.db() as c:
                c.execute(f"UPDATE bigday_rec SET {','.join(k + '=?' for k in got)} WHERE date=?", (*got.values(), r["date"]))
    return n


def _need_ref(now: datetime) -> bool:
    """今天是結算日的隔天（換月份）→ 要用報價帶的新月份昨日結算價"""
    ds = [r["date"] for r in _rows("SELECT DISTINCT date FROM fut_daily WHERE sess='day' AND date<? ORDER BY date DESC LIMIT 25", (now.strftime("%Y-%m-%d"),))]
    return bool(ds) and is_settle(ds[0], ds[1:])


def tick(now: Optional[datetime] = None) -> int:
    """排程用：盤中先抓最新 5 分 K 再記（10:45 以後、還沒收盤）；其他時間只用存下來的"""
    now = now or D.tw_now()
    hm = (now.hour, now.minute)
    live, ref = [], None
    if now.weekday() < 5 and (10, 45) <= hm <= (13, 50):
        live = FD.live_bars("TX")
        try:
            ref = (FD.fresh_quote("TX") or {}).get("ref") if _need_ref(now) else None
        except Exception as e:     # noqa: BLE001
            log.info(f"[bigday] 換月基準：{e}")
    with _lock:
        n = lock(now, live, ref)
    _cache["t"] = 0.0
    return n


# ── 給網頁 ───────────────────────────────────────────────────────────────────
def _trade(r: dict, px: Optional[float] = None) -> dict:
    x = r["x"]
    v = x if x is not None else px
    return {"date": r["date"], "side": r["side"], "mv": round(r["mv"], 2), "e": round(r["e"]), "stop": round(r["e"] * (1 - r["side"] * SL * r["atr"])), "target": round(r["e"] * (1 + r["side"] * TP * r["atr"])),
            "x": None if x is None else round(x), "why": r["why"], "t": None if x is None else FD.tw_dt(r["xt"] + 300).strftime("%H:%M"),
            "pts": None if v is None else round(ret(r["side"], r["e"], v) * r["e"]), "pct": None if v is None else round(ret(r["side"], r["e"], v) * 100, 2),
            "live": r["date"] >= START, "late": r["date"] >= START and r["created"][:16] > f"{r['date']} 11:30"}


def _wins(path: list, side: int, atr: float) -> bool:
    """那天 10:45 同方向進、停損停利用 atr 算，扣成本有沒有賺（同一根兩邊都碰到算停損）"""
    h, l, c = path
    for a, b in zip(h, l):
        if (b <= 1 - SL * atr) if side > 0 else (a >= 1 + SL * atr):
            return False
        if (a >= 1 + TP * atr) if side > 0 else (b <= 1 - TP * atr):
            return True
    return side * (c[-1] - 1) - COST > 0


def record(rows: list) -> dict:
    """上線後的成績＋同期每一天同方向、同樣停損停利照做的勝率"""
    v = [r for r in rows if r["date"] >= START and r["done"] and not r["lk"]]
    s = [(r, _trade(r)) for r in v if r["side"]]
    if not s:
        return {"n": 0, "days": len(v)}
    P = [json.loads(r["path"]) for r in v]
    n = len(s)
    return {"n": n, "days": len(v), "win": round(sum(x["pct"] > 0 for _, x in s) / n, 3), "ctl": round(sum(_wins(p, r["side"], r["atr"]) for r, _ in s for p in P) / n / len(P), 3),
            "pct": round(sum(x["pct"] for _, x in s) / n, 2), "pts": round(sum(x["pts"] for _, x in s) / n), "sum": sum(x["pts"] for _, x in s)}


def block(now: Optional[datetime] = None) -> dict:
    now = now or D.tw_now()
    today = now.strftime("%Y-%m-%d")
    with D.db() as c:
        c.execute(DDL)
    rows = _rows("SELECT * FROM bigday_rec ORDER BY date DESC")
    if not rows:
        return {"ok": False, "note": "還沒有記錄（台指期資料下載完、下一個交易日 10:46 開始記）"}
    last = rows[0]
    bars = FD.load_bars5("TX", _at(last["date"], 8, 45))
    px = bars[-1][4] if bars and last["date"] == today and now.timestamp() < last["end_ts"] else None
    out = {"ok": True, "start": START, "today": today, "asof": last["date"], "mv": round(last["mv"], 2), "lk": last["lk"], "side": last["side"], "last": _trade(last, px) if last["side"] else None,
           "log": [_trade(r) for r in rows if r["side"] and r["done"]][:12], "rec": record(rows), "bt": stats()}
    days = fill(daily(_rows("SELECT date,sess,contract,h,l,c,ref_close FROM fut_daily WHERE date>=? ORDER BY date", ((now - timedelta(days=60)).strftime("%Y-%m-%d"),))),
                FD.load_bars5("TX", int(now.timestamp()) - 6 * 86400), now.timestamp())
    days = [x for x in days if x["date"] < today or now.timestamp() > _at(x["date"], 13, 46)]
    a = atr_after(days, len(days) - 1) if days else None
    if a:                                                                      # 下一次要走到哪裡才會記
        c0 = prev_close(days, len(days) - 1, today if today > days[-1]["date"] else (now + timedelta(days=1)).strftime("%Y-%m-%d"), FD.load_bars5("TX", _at(days[-1]["date"], 8, 45)))
        out["next"] = {"base": round(c0), "one": round(c0 * a), "up": round(c0 * (1 + a)), "dn": round(c0 * (1 - a)), "stop": round(c0 * a * SL), "target": round(c0 * a * TP), "from": days[-1]["date"]}
    return out


def cached(ttl: float = 110) -> dict:
    """網頁用：約兩分鐘最多算一次；10:45 過了還沒記到今天的，或這筆還在進行中 → 順便補記"""
    if _cache["data"] is not None and time.time() - _cache["t"] < ttl:
        return _cache["data"]
    now = D.tw_now()
    try:
        if FD.in_session("TX", now) and (10, 45) <= (now.hour, now.minute) <= (13, 50):
            tick(now)
        d = block(now)
        if not d["ok"]:                                                        # 第一次上線：先把最近幾十天補算進來
            tick(now)
            d = block(now)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[bigday] {e}")
        return _cache["data"] or {"ok": False, "note": "記錄暫時讀不到"}
    _cache.update(t=time.time(), data=d)
    return d
