"""B273 用戶的兩張單（12/29「一張預計賺個1~200點 先走 另一張守成本……出現空方訊號出場 停損會守再k棒低點」），只記錄、不當進場單。
規則和判定方式寫死在 PLAN-B273.md，上線後不改。研究：分支 b252-daytrade 的 research/b272（two72.py、one72.py），逐筆對答案 check_live.py。

進場四種：緊張的晚上做多、小三重底做多、長下影做空（這三種直接用 futlog3 記的），加上假跌破站回做多（這裡算）；一個時段只做最先出現的。
出場：第一張賺 200 點走；之後第二張守成本，5 分 K 收盤跌破最近一個低點就下一根出；都沒有就時間到出。停損兩種一起記：k＝60 分 K 低點、w＝半天份。"""
from __future__ import annotations

import json
import logging
import math
import time
from bisect import bisect_right
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional

import httpx

from . import data as D, futdata as FD
from .bigday import _at, _rows, atr_after, fill

log = logging.getLogger(__name__)
NOW, COST = 38306.0, .0002
START = _at("2026-12-29", 15)              # 這個時間以後進場的才算上線後的成績
TP, GAP, LO, HI = (v / NOW for v in (200, 10, 50, 400))
SMALL, BIG, NQ = .1, .8, -.2               # 小轉折、大級（幾天份）；那斯達克從 15:00 起最多跌幾 %
BACK, FULL, WARM = 30, 134, 30 * 86400    # 最多往回補幾天；整晚至少幾根；大級轉折要先看多久的 K 棒才會跟研究一樣
STOPS = ("k", "w")
DDL = ("CREATE TABLE IF NOT EXISTS futpair_rec (date TEXT, ses TEXT, stop TEXT, kind TEXT, side INTEGER, atr REAL, e REAL, sl REAL, t0 INTEGER, end_ts INTEGER, "
       "x1 REAL, why1 INTEGER, t1 INTEGER, x2 REAL, why2 INTEGER, t2 INTEGER, r REAL, created TEXT, PRIMARY KEY (date, ses, stop))")


@lru_cache(maxsize=1)
def stats() -> dict:
    try:
        return json.loads((Path(__file__).parent / "futpair_bt.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ── 純函式 ───────────────────────────────────────────────────────────────────
def swing(bars: list, th: list) -> list:
    """每根收完後 → (正在漲 1／跌 −1, 最近兩個已確認的轉折價, 在第幾根, 正在走那段的極值, 第幾根)；跟 futlog3.legs、研究 base56.zz 同一套"""
    out: list = []
    if not bars:
        return out
    d, x, xj, y, yj = 1, bars[0][2], 0, bars[0][3], 0
    p0 = p1 = math.nan
    j0 = j1 = -1
    for t, (b, k) in enumerate(zip(bars, th)):
        h, l, c = b[2:5]
        if d == 1:
            if h >= x:
                x, xj, y, yj = h, t, c, t
            elif l < y:
                y, yj = l, t
            if k and c <= x * (1 - k):
                p0, p1, j0, j1 = x, p0, xj, j0
                d, x, xj = -1, min(y, l), yj if y <= l else t
                y, yj = c, t
        else:
            if l <= x:
                x, xj, y, yj = l, t, c, t
            elif h > y:
                y, yj = h, t
            if k and c >= x * (1 + k):
                p0, p1, j0, j1 = x, p0, xj, j0
                d, x, xj = 1, max(y, h), yj if y >= h else t
                y, yj = c, t
        out.append((d, p0, p1, j0, j1, x, xj))
    return out


def broke(s: tuple, c: float, side: int) -> bool:
    """收盤跌破最近一個已確認的低點（做空：漲破最近一個高點）；還沒有轉折＝沒有"""
    p = s[1] if (s[0] == 1) == (side > 0) else s[2]
    return side * (c - p) < 0


def up_force(s: tuple) -> tuple:
    """大級 → (力道向上, 速度向上)：漲那段比跌那段大 1.1 倍、快 1.1 倍"""
    d, p0, p1, j0, j1, x, xj = s
    a, b = abs(x - p0), abs(p0 - p1)
    if not (a == a and b == b) or not b:
        return False, False
    na, nb = max(xj - j0, 1), max(j0 - j1, 1)
    f = a / b > 1.1 if d == 1 else a / b < .9
    va, vb = a / na, b / nb
    up, dn = (va, vb) if d == 1 else (vb, va)
    return f, bool(dn and up / dn > 1.1)


def fakes(q: list, lv: float, t0: int) -> list:
    """晚上的 5 分 K、白天最低 → 每次「30 分 K 跌破又在兩根內收盤站回」那根的最後一根 5 分 K 時間；只看收完的 30 分 K"""
    box: dict = {}
    for b in q:
        box.setdefault((b[0] - t0) // 1800, []).append(b)
    out, at = [], None
    ks = sorted(box)
    for i, k in enumerate(ks):
        v = box[k]
        if i == len(ks) - 1 and v[-1][0] < t0 + k * 1800 + 1500:
            break                                                              # 這根 30 分 K 還沒收完
        if at is None and min(b[3] for b in v) < lv:
            at = i
        if at is not None:
            if v[-1][4] > lv:
                out.append(v[-1][0])
                at = None
            elif i - at >= 1:
                at = None
    return out


def near_stop(before: list, e: float, side: int) -> float:
    """進場前 12 根 5 分 K 的低點（做空看高點）再讓 10 點，夾 50～400 點 → 離進場價的比例"""
    v = min(b[3] for b in before[-12:]) if side > 0 else max(b[2] for b in before[-12:])
    return min(max(side * (1 - v / e) + GAP, LO), HI)


def pair(bars: list, sig: list, e: float, side: int, sl: float, closed: bool) -> dict:
    """進場那根起的 5 分 K、每根收完有沒有反方訊號 → 已經知道的出場 {x1, why1, t1, x2, why2, t2}。
    why：0 時間到、1 停損、2 賺 200 點、3 打平、4 反方訊號"""
    st, tg, o1 = e * (1 - side * sl), e * (1 + side * TP), None
    worse, better = (min, max) if side > 0 else (max, min)
    for i, (ts, o, h, l, c, *_) in enumerate(bars):
        bad, good = (l, h) if side > 0 else (h, l)
        if o1 is None:
            if side * bad <= side * st:
                x = worse(st, o)
                return {"x1": x, "why1": 1, "t1": ts, "x2": x, "why2": 1, "t2": ts}
            if side * good >= side * tg:
                o1 = {"x1": better(tg, o), "why1": 2, "t1": ts}
                if side * c <= side * e:
                    return {**o1, "x2": e, "why2": 3, "t2": ts}
            continue
        if sig[i - 1]:
            return {**o1, "x2": o, "why2": 4, "t2": ts}
        if side * bad <= side * e:
            return {**o1, "x2": worse(e, o), "why2": 3, "t2": ts}
    if closed and bars:
        z = {"why": 0, "x": bars[-1][4], "t": bars[-1][0]}
        o1 = o1 or {"x1": z["x"], "why1": 0, "t1": z["t"]}
        return {**o1, "x2": z["x"], "why2": 0, "t2": z["t"]}
    return o1 or {}


# ── 那斯達克期貨（每小時）────────────────────────────────────────────────────
def fetch_nq(since: int, get=None) -> dict:
    """Yahoo NQ=F 60 分 K → {那根開始的時間: 收盤}"""
    get = get or (lambda url, params: httpx.get(url, params=params, headers=D.UA, timeout=30, follow_redirects=True))
    err = ""
    for host in ("query1", "query2"):
        try:
            r = get(f"https://{host}.finance.yahoo.com/v8/finance/chart/NQ=F", {"interval": "60m", "period1": since, "period2": int(time.time()) + 3600}).json()["chart"]["result"][0]
            v = {t: c for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c and t % 3600 == 0}
            if v:
                return v
            err = "空資料"
        except Exception as e:     # noqa: BLE001
            err = repr(e)[:150]
    raise RuntimeError(f"Yahoo NQ=F: {err}")


def nq_move(nq: dict, t0: int, t: int, now_ts: float) -> Optional[float]:
    """t 那根 5 分 K 收完時，那斯達克比 15:00 漲跌 %（用上一個整點）；還沒到、還沒定案回 None"""
    h = max((t + 300) // 3600, t0 // 3600) * 3600
    a, b = nq.get(t0 - 3600), nq.get(h - 3600)
    return None if now_ts < h + 1200 or not a or not b else (b / a - 1) * 100   # Yahoo 期貨慢十幾分鐘


# ── 記錄 ─────────────────────────────────────────────────────────────────────
def init():
    with D.db() as c:
        c.execute(DDL)


def _save(d: str, ses: str, now: datetime, cand: Optional[tuple], sl: Optional[dict] = None):
    made = now.strftime("%Y-%m-%d %H:%M:%S")
    with D.db() as c:
        for s in STOPS:
            v = (d, ses, s, *((cand[2], cand[3], cand[5], cand[4], sl[s], cand[0], cand[6]) if cand else ("", 0, None, None, None, None, None)), made)
            c.execute("INSERT OR IGNORE INTO futpair_rec(date,ses,stop,kind,side,atr,e,sl,t0,end_ts,created) VALUES(?,?,?,?,?,?,?,?,?,?,?)", v)


def lock(now: Optional[datetime] = None, live: Optional[list] = None, get=None) -> int:
    """一定要排在 futlog3.lock 後面（直接用它記的三種）。live＝盤中抓到的 5 分 K（還沒收完的那根只拿開盤價）"""
    from . import futlog as F, futlog3 as T
    now = now or D.tw_now()
    ts = now.timestamp()
    init()
    days = F._days(now, 190)
    if len(days) < 16:
        return 0
    bars = [b for b in FD.load_bars5("TX", int(ts) - 100 * 86400) if b[4] is not None]
    if not bars:
        return 0
    allb = {b[0]: b for b in live or []}
    allb.update((b[0], b) for b in bars)
    allb = [allb[k] for k in sorted(allb)]
    days = fill(days, bars, ts)
    ds, tb, at_all = [x["date"] for x in days], [b[0] for b in bars], [b[0] for b in allb]
    span = lambda src, t, a, z: src[bisect_right(t, a - 1):bisect_right(t, z - 1)]   # noqa: E731  a ≤ 時間 < z
    near = lambda t0: next(iter(span(allb, at_all, t0, t0 + 901)), None)       # noqa: E731
    base = [_at(x, 8, 45) for x in ds]
    A = [(atr_after(days, i - 1) if i else None, atr_after(days, i)) for i in range(len(ds))]
    day_of = lambda t: bisect_right(base, t) - 1                               # noqa: E731
    size = lambda t: (lambda i: A[i][t - base[i] >= 22500] if i >= 0 else None)(day_of(t))   # noqa: E731
    a_of, tc = [size(t) for t in tb], T.true_close(bars, tb, days)
    small, big = (swing(tc, [k * a if a else None for a in a_of]) for k in (SMALL, BIG))
    since = max(ds[max(15, len(ds) - BACK)], (now - timedelta(days=45)).strftime("%Y-%m-%d"), FD.tw_dt(tb[0] + WARM).strftime("%Y-%m-%d"))
    rec = {(r["kind"], r["date"]): r for r in _rows("SELECT * FROM futlog_rec WHERE kind IN ('tense','triple','shadow') AND date>=?", (since,))}
    have = {(r["date"], r["ses"]) for r in _rows("SELECT date,ses FROM futpair_rec WHERE stop='k'")}
    nq: Optional[dict] = None
    n = 0

    def put(d, ses, cand):
        i = bisect_right(tb, cand[0] - 1)
        _save(d, ses, now, cand, {"k": near_stop(tc[max(0, i - 12):i], cand[4], cand[3]), "w": T.stops(cand[5])[1]})

    for r in [r for (k, _), r in rec.items() if k == "shadow"]:                # 白天：只有長下影
        if (r["date"], "day") not in have:
            put(r["date"], "day", (r["t0"], 0, "shadow", -1, r["e"], r["atr"], r["end_ts"])) if r["side"] else _save(r["date"], "day", now, None)
            n += 1

    for i, d in enumerate(ds):                                                 # 晚上：三種搶先
        t0 = _at(d, 15)
        if d < since or (d, "night") in have or ts < t0 + 300 or i >= len(days) or not A[i][1] or not F.solid(days, i):
            continue
        z, over = t0 + 14 * 3600, ts > t0 + 14 * 3600 + 60
        c, wait = [], []                                                       # 已經成立的；還不知道有沒有成立的（時間）
        v, w = rec.get(("tense", d)), rec.get(("triple", d))
        if v and v["side"]:
            c.append((v["t0"], 0, "tense", 1, v["e"], v["atr"], z))
        elif not v and date.fromisoformat(d).weekday() <= 3:
            wait.append(t0 + 300)
        if w and w["side"]:
            c.append((w["t0"], 1, "triple", 1, w["e"], w["atr"], z))
        q, m = span(tc, tb, t0, z), span(tc, tb, _at(d, 8, 45), _at(d, 13, 45))
        if len(m) >= 48:
            for t in fakes(q, min(b[3] for b in m), t0):
                j = (t - t0) // 300 + 1
                if not 6 <= j < T.NIGHT - 3:
                    continue
                k = sum(up_force(big[bisect_right(tb, t) - 1]))
                if k == 1:                                                     # 差一個條件才要問那斯達克
                    if nq is None:
                        try:
                            nq = fetch_nq(_at(since, 0) - 86400, get)
                            D.mark("yahoo_NQ", True)
                        except Exception as e:     # noqa: BLE001
                            D.mark("yahoo_NQ", False, repr(e))
                            nq = {}
                    u = nq_move(nq, t0, t, ts)
                    if u is None:
                        wait.append(t + 300)
                        break
                    k += u > NQ
                if k >= 2:
                    b = near(t + 300)
                    if b:
                        c.append((b[0], 2, "fake", 1, b[1], A[i][1], z))
                    else:
                        wait.append(t + 300)
                    break
        elif not over or ts < z + 5 * 86400:
            wait.append(t0 + 1800)                                             # 白天的 K 棒還沒補齊，不知道最低在哪
        c.sort()
        if c:
            j = (c[0][0] - t0) // 300
            if wait and min(wait) <= c[0][0] or c[0][1] and len(span(bars, tb, t0, c[0][0])) < j - 2:
                continue                                                       # 前面可能還有更早的，或中間漏了 K 棒：等補齊
            put(d, "night", c[0])
            n += 1
        elif over and not wait and w and len(q) >= FULL:
            _save(d, "night", now, None)
            n += 1

    for r in _rows("SELECT * FROM futpair_rec WHERE side<>0 AND x2 IS NULL"):
        if r["ses"] == "day" and (now.date() - date.fromisoformat(r["date"])).days <= 40 and FD.day_gap(r["date"]):
            continue
        i, k = bisect_right(tb, r["t0"] - 1), bisect_right(tb, r["end_ts"] - 1)
        q = tc[i:k]
        got = pair(q, [broke(small[u], tc[u][4], r["side"]) for u in range(i, k)], r["e"], r["side"], r["sl"],
                   ts > r["end_ts"] + 60 and bool(q) and q[-1][0] >= r["end_ts"] - 900 and len(q) >= .8 * (r["end_ts"] - r["t0"]) / 300)
        if "x2" in got:
            got["r"] = r["side"] * ((got["x1"] + got["x2"]) / r["e"] - 2) - 2 * COST
        if got and (r["x1"] is None or "x2" in got):
            with D.db() as c:
                c.execute(f"UPDATE futpair_rec SET {','.join(x + '=?' for x in got)} WHERE date=? AND ses=? AND stop=? AND x2 IS NULL", (*got.values(), r["date"], r["ses"], r["stop"]))
    return n


# ── 給網頁 ───────────────────────────────────────────────────────────────────
def _trade(r: dict, px: Optional[float] = None) -> dict:
    s, e = r["side"], r["e"]
    p = lambda x: None if x is None else round(s * (x - e) - COST * e)         # noqa: E731
    x1, x2 = (r[k] if r[k] is not None else px for k in ("x1", "x2"))
    t = lambda v: None if v is None else FD.tw_dt(v + 300).strftime("%m/%d %H:%M")   # noqa: E731
    made = FD.tw_dt(r["t0"] + (1800 if r["kind"] in ("tense", "shadow") else 10800)).strftime("%Y-%m-%d %H:%M")
    return {"date": r["date"], "ses": r["ses"], "kind": r["kind"], "side": s, "at": FD.tw_dt(r["t0"]).strftime("%H:%M"), "e": round(e), "stop": round(e * (1 - s * r["sl"])), "goal": round(e * (1 + s * TP)),
            "x": [None if r[k] is None else round(r[k]) for k in ("x1", "x2")], "why": [r["why1"], r["why2"]], "t": [t(r["t1"]), t(r["t2"])], "each": [p(x1), p(x2)],
            "pts": None if x1 is None or x2 is None else p(x1) + p(x2), "live": r["t0"] >= START, "late": r["t0"] >= START and r["created"][:16] > made}


def block(now: datetime, px: Optional[float] = None) -> dict:
    init()
    rows = _rows("SELECT * FROM futpair_rec WHERE side<>0 ORDER BY t0 DESC")
    out: dict = {"start": FD.tw_dt(START).strftime("%Y-%m-%d"), "bt": stats()}
    for s in STOPS:
        v = [r for r in rows if r["stop"] == s]
        act = next((r for r in v if r["x2"] is None and now.timestamp() <= r["end_ts"] + 900), None)
        done = [_trade(r) for r in v if r["x2"] is not None]
        L = [t for t in done if t["live"]]
        out[s] = {"now": _trade(act, px) if act else None, "log": done[:12], "wait": sum(r["x2"] is None and r is not act for r in v),
                  "rec": {"n": len(L), **({"win": round(sum(t["pts"] > 0 for t in L) / len(L), 3), "pts": round(sum(t["pts"] for t in L) / len(L)), "sum": sum(t["pts"] for t in L)} if L else {})}}
    return out
