"""B258 台指期試單記錄的三種當沖單，只記錄、不當進場單（規則和判定方式寫死在 PLAN-B258.md，上線後不改）

tense  緊張的晚上做多：前一個美股收盤 VIX ≥ 20 而且標普 < 5 日平均線 → 15:05 做多，05:00 前出，星期五不做。
triple 小三重底做多：晚上三次低點差不多，5 分 K 收盤第一次站上前一個高點 → 下一根做多，05:00 前出，一晚一次。
shadow 長下影做空：前一晚整段當一根 K，下影 ≥ 實體 2 倍而且 ≥ 整根一半 → 08:50 做空，13:40 前出。
停利四分之一天份（200～500 點）、停損半天份（100～1,000 點）。研究：分支 b252-daytrade 的 research/b257（exam57.py、pat57.py、base56.py zz）。"""
from __future__ import annotations

import logging
import math
import time
from bisect import bisect_right
from datetime import date, datetime, timedelta
from typing import Optional

from . import data as D, futdata as FD
from .bigday import _at, _rows, atr_after, fill, is_settle

log = logging.getLogger(__name__)
KINDS = ("tense", "triple", "shadow")
VIX, SMALL = 20., .1                       # 恐慌指數門檻；小三重底的轉折＝回頭幾天份
NIGHT, FULL = 168, 134                     # 夜盤幾根 5 分 K；八成以上才算完整


# ── 純函式 ───────────────────────────────────────────────────────────────────
def legs(bars: list, th: list) -> list:
    """連續 5 分 K 的轉折：收盤從最高／最低回頭超過 th 才確認。每根收完後 → (正在漲 1／跌 −1, 往回數五個轉折價, 這一段從第幾根開始)；跟研究 base56.zz 同一套"""
    out = []
    if not bars:
        return out
    nan = math.nan
    d, x, xj, y, yj, p, leg = 1, bars[0][2], 0, bars[0][3], 0, (nan,) * 5, -1
    for t, (b, k) in enumerate(zip(bars, th)):
        _, _, h, l, c = b[:5]
        if d == 1:
            if h >= x:
                x, xj, y, yj = h, t, c, t
            elif l < y:
                y, yj = l, t
            if k and c <= x * (1 - k):
                p, leg = (x, *p[:4]), xj
                d, x, xj = -1, min(y, l), yj if y <= l else t
                y, yj = c, t
        else:
            if l <= x:
                x, xj, y, yj = l, t, c, t
            elif h > y:
                y, yj = h, t
            if k and c >= x * (1 + k):
                p, leg = (x, *p[:4]), xj
                d, x, xj = 1, max(y, h), yj if y >= h else t
                y, yj = c, t
        out.append((d, p, leg))
    return out


def is_triple(p: tuple) -> bool:
    """p＝往回數：低、高、低、高、低。三個低點差不多、兩個高點差不多"""
    if any(v != v for v in p):
        return False
    a, b, c, d, e = p
    h = max(b, d) - min(a, c, e)
    return abs(a - c) <= .25 * h and abs(c - e) <= .25 * h and abs(b - d) <= .35 * h


def breaks(bars: list, th: list) -> list:
    """小三重底突破的那幾根（每一段只看第一次收盤站上前一個高點）→ 第幾根"""
    out, seen = [], None
    for t, (d, p, leg) in enumerate(legs(bars, th)):
        if d == 1 and p[1] == p[1] and bars[t][4] > p[1] and leg != seen:
            seen = leg
            if is_triple(p):
                out.append(t)
    return out


def long_shadow(q: list) -> tuple:
    """一整晚的 5 分 K → (是不是長下影, 下影占整根多少)"""
    o, c, h, l = q[0][1], q[-1][4], max(b[2] for b in q), min(b[3] for b in q)
    g, s = h - l, min(o, c) - l
    return (g > 0 and s >= 2 * abs(c - o) and s >= .5 * g), (s / g if g > 0 else 0.)


def stops(a: float) -> tuple:
    from .futlog import HI, LO, NOW
    return min(max(.25 * a, LO), HI), min(max(.5 * a, 100 / NOW), 1000 / NOW)


# ── 美股收盤 ─────────────────────────────────────────────────────────────────
def us_state(d: str) -> Optional[dict]:
    """台灣 d 這天下午已經知道的最後一個美股收盤 → {date, vix, spx, ma5, go, ready}；ready＝確定沒有更新的（不是資料還沒抓到）"""
    s = _rows("SELECT date,c FROM idx_daily WHERE sym='GSPC' AND date<? AND c>0 ORDER BY date DESC LIMIT 5", (d,))
    v = _rows("SELECT date,c FROM idx_daily WHERE sym='VIX' AND date<? AND c>0 ORDER BY date DESC LIMIT 1", (d,))
    if len(s) < 5 or not v or v[0]["date"] < s[0]["date"]:                     # 美國休市那天 VIX 有時還是有一筆：照用最近一次的，不能一直等（B273 修）
        return None
    p = date.fromisoformat(d) - timedelta(days=1)
    while p.weekday() > 4:
        p -= timedelta(days=1)
    ok = {r["src"]: r["last_ok"] or "" for r in _rows("SELECT src,last_ok FROM src_status WHERE src IN ('yahoo_GSPC','yahoo_VIX')")}
    seen = min(ok.get("yahoo_GSPC", ""), ok.get("yahoo_VIX", ""))
    m = sum(r["c"] for r in s) / 5
    return {"date": s[0]["date"], "vix": v[0]["c"], "spx": s[0]["c"], "ma5": m, "go": v[0]["c"] >= VIX and s[0]["c"] < m,
            "ready": s[0]["date"] >= p.isoformat() or seen >= f"{d} 06:00"}       # 美國休市：今天早上抓過、真的沒有更新的


def update_us(get=None) -> bool:
    """只補標普和 VIX（08:20 那次沒抓到時用）"""
    ok = True
    for s in ("GSPC", "VIX"):
        try:
            D.save_idx(s, D.fetch_yahoo(s, int(time.time()) - 25 * 86400, get), "YAHOO")
            D.mark(f"yahoo_{s}", True)
        except Exception as e:     # noqa: BLE001
            D.mark(f"yahoo_{s}", False, repr(e))
            ok = False
    return ok


# ── 記錄 ─────────────────────────────────────────────────────────────────────
def lock(now: Optional[datetime] = None, live: Optional[list] = None, get=None) -> int:
    """三種單：還沒記的補進去、還沒結束的補上出場。live＝盤中抓到的 5 分 K（還沒收完的那根只拿開盤價）"""
    from . import futlog as F
    now = now or D.tw_now()
    ts, today = now.timestamp(), now.strftime("%Y-%m-%d")
    F.init()
    days = F._days(now, 190)
    if len(days) < 16:
        return 0
    have = {(r["kind"], r["date"]) for r in _rows(f"SELECT kind,date FROM futlog_rec WHERE kind IN {KINDS}")}
    first = {k: min((d for kk, d in have if kk == k), default="") for k in KINDS}
    since = max((now - timedelta(days=16 if all(first.values()) else 75)).strftime("%Y-%m-%d"), days[14]["date"])
    bars = [b for b in FD.load_bars5("TX", _at(since, 0) - 45 * 86400) if b[4] is not None]      # 前面多拿 45 天，轉折才會跟研究一樣
    if not bars:
        return 0
    since = max(since, FD.tw_dt(bars[0][0]).strftime("%Y-%m-%d"))
    full = {b[0]: b for b in live or []}
    full.update((b[0], b) for b in bars)
    allb = [full[k] for k in sorted(full)]
    days = fill(days, bars, ts)
    ds = [x["date"] for x in days]
    if today > ds[-1] and now.weekday() < 5 and any(_at(today, 8, 45) <= b[0] < _at(today, 13, 45) for b in allb):
        ds.append(today)                                                       # 今天日盤還沒收完
    at_all = [b[0] for b in allb]
    span = lambda src, t, a, z: src[bisect_right(t, a - 1):bisect_right(t, z - 1)]   # noqa: E731  a ≤ 時間 < z
    tb = [b[0] for b in bars]
    near = lambda t0: next(iter(span(allb, at_all, t0, t0 + 901)), None)       # noqa: E731  那根（最多晚 15 分鐘）
    fresh = lambda k, i: i >= 15 and (k, ds[i]) not in have and ds[i] >= max(since, first[k])   # noqa: E731
    I, n = range(max(15, len(ds) - F.BACK), len(ds)), 0

    for i in I:                                                                # ① 緊張的晚上做多
        d = ds[i]
        if i >= len(days) or not fresh("tense", i) or date.fromisoformat(d).weekday() > 3 or not F.solid(days, i):
            continue
        b, a = near(_at(d, 15, 5)), atr_after(days, i)
        if not a or not b:
            continue
        u = us_state(d)
        if d == today and not (u and u["ready"]):                              # 美股還沒更新：現在補抓一次
            update_us(get)
            u = us_state(d)
        if not u or not u["ready"] and d == today:
            continue
        tp, sl = stops(a)
        F._add("tense", d, now, int(u["go"]), "" if u["go"] else "市場不緊張", atr=a, score=u["vix"], e=b[1], tp=tp, sl=sl, t0=b[0], end_ts=_at(d, 15) + 14 * 3600)
        n += 1

    if any(fresh("triple", i) for i in I if i < len(days)):                    # ② 小三重底做多
        base = [_at(x, 8, 45) for x in ds]
        A = [(atr_after(days, i - 1) if i else None, atr_after(days, i) if i < len(days) else None) for i in range(len(ds))]
        th = []
        for t in tb:
            i = bisect_right(base, t) - 1
            a = A[i][t - base[i] >= 22500] if i >= 0 else None                 # 15:00 以後用晚上的一天份
            th.append(SMALL * a if a else None)
        sig: dict = {}
        for t in breaks(true_close(bars, tb, days), th):
            i = bisect_right(base, tb[t]) - 1
            j = (tb[t] - base[i] - 22500) // 300 + 1 if i >= 0 else -1         # 下一根是夜盤第幾根
            if 6 <= j < NIGHT - 12:
                sig.setdefault(ds[i], (tb[t], j))
        for i in I:
            d = ds[i]
            if i >= len(days) or not fresh("triple", i) or not F.solid(days, i) or not A[i][1]:
                continue
            t0 = _at(d, 15)
            if d in sig:
                b = near(sig[d][0] + 300)
                if not b or len(span(bars, tb, t0, sig[d][0] + 300)) < sig[d][1] - 2:
                    continue                                                   # 中間漏了好幾根：等補齊再判斷
                tp, sl = stops(A[i][1])
                F._add("triple", d, now, 1, atr=A[i][1], e=b[1], tp=tp, sl=sl, t0=b[0], end_ts=t0 + 14 * 3600)
                n += 1
            elif ts > t0 + 14 * 3600 + 60 and len(span(bars, tb, t0, t0 + 14 * 3600)) >= FULL:
                F._add("triple", d, now, 0, "沒有出現", atr=A[i][1])
                n += 1

    for i in I:                                                                # ③ 長下影，隔天白天做空
        d = ds[i]
        if not fresh("shadow", i) or not F.solid(days, i - 1) or (date.fromisoformat(d) - date.fromisoformat(ds[i - 1])).days > 12:
            continue
        b, a, q = near(_at(d, 8, 50)), atr_after(days, i - 1), night_of(ds[i - 1], bars, tb)
        if not a or not b or not q:
            continue
        go, s = long_shadow(q)
        tp, sl = stops(a)
        F._add("shadow", d, now, -int(go), "" if go else "沒有長下影", atr=a, score=s, e=b[1], tp=tp, sl=sl, t0=b[0], end_ts=_at(d, 13, 30 if is_settle(d, ds[max(0, i - 25):i]) else 40))
        n += 1

    for r in _rows(f"SELECT * FROM futlog_rec WHERE kind IN {KINDS} AND side<>0 AND x IS NULL"):
        if r["kind"] == "shadow" and (now.date() - date.fromisoformat(r["date"])).days <= 40 and FD.day_gap(r["date"]):
            continue                                                           # 白天中間有漏的 K 棒：等期交所逐筆檔補齊再定結果
        q = span(bars, tb, r["t0"], r["end_ts"])
        w = F.walk(q, r["e"], r["tp"], r["sl"], ts > r["end_ts"] + 60 and bool(q) and q[-1][0] >= r["end_ts"] - 900 and len(q) >= .8 * (r["end_ts"] - r["t0"]) / 300, r["side"])
        if w:
            F._put(r["kind"], r["date"], {"x": w[0], "why": w[1], "xt": w[2], "r": r["side"] * (w[0] / r["e"] - 1) - F.COST})
    return n


def true_close(bars: list, tb: list, days: list) -> list:
    """盤中抓的 13:40 那根少了收盤撮合（常差幾十點），換成期交所的收盤價，低點高點才會跟研究一樣；結算日那根已經是新月份，不換"""
    out, ds = list(bars), [x["date"] for x in days]
    for i, x in enumerate(days):
        t = _at(x["date"], 13, 40)
        k = bisect_right(tb, t) - 1
        if x["con"] and k >= 0 and tb[k] == t and abs(x["c"] / bars[k][4] - 1) < .02 and not is_settle(x["date"], ds[max(0, i - 25):i]):
            b = bars[k]
            out[k] = (t, b[1], max(b[2], x["c"]), min(b[3], x["c"]), x["c"], *b[5:])
    return out


def night_of(d: str, bars: list, tb: Optional[list] = None) -> Optional[list]:
    """d 那天 15:00 到隔天 05:00 的 5 分 K；頭尾都要在、漏的不能太多，不然回 None"""
    tb = tb or [b[0] for b in bars]
    a, z = _at(d, 15), _at(d, 15) + 14 * 3600
    q = bars[bisect_right(tb, a - 1):bisect_right(tb, z - 1)]
    return q if len(q) >= FULL and q[0][0] == a and q[-1][0] >= z - 900 else None


# ── 給網頁 ───────────────────────────────────────────────────────────────────
def _weekday(d: date, last: int) -> date:
    while d.weekday() > last:
        d += timedelta(days=1)
    return d


def ahead(now: datetime, days: list, bars: list, done: dict) -> dict:
    """下一次：停利停損先用到目前為止的一天份估。done＝{種類: 已經記過的最後一天}"""
    if not days:
        return {}
    a, today = atr_after(days, len(days) - 1), now.strftime("%Y-%m-%d")
    if not a:
        return {}
    tp, sl = (round(days[-1]["c"] * v) for v in stops(a))
    p = {"tp": tp, "sl": sl}
    d = _weekday(now.date() + timedelta(days=int(done.get("tense", "") >= today or (now.hour, now.minute) >= (15, 30))), 3).isoformat()
    u = us_state(d)
    out = {"tense": {**p, "date": d, **({"vix": round(u["vix"], 1), "low": u["spx"] < u["ma5"], "go": u["go"], "asof": u["date"], "ready": u["ready"]} if u else {"ready": False, "go": False})},
           "triple": {**p}}
    n = days[-1]["date"]                                                       # 最近一個走完日盤的日子 → 它的晚上走完了沒
    e = _weekday(date.fromisoformat(n) + timedelta(days=1), 4)
    q = night_of(n, bars) if now.timestamp() > _at(n, 15) + 14 * 3600 else None
    if done.get("shadow", "") >= e.isoformat() or now.timestamp() > _at(e.isoformat(), 9, 10):
        e, q = _weekday(max(e, now.date()) + timedelta(days=1), 4), None
    out["shadow"] = {**p, "date": e.isoformat(), "go": long_shadow(q)[0] if q else None}
    return out
