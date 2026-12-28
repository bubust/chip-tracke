"""B265 FANNY 的單：她貼文寫的進場、停損、停利，照貼文時間之後的 5 分 K 算（規則寫死在 PLAN-B265.md）。只記錄，不是進場單。
單子在 fanny.json：old＝以前整理的舊單（只畫圖），new＝2026-12-29 起看到貼文就記的（算成績）。
new 一筆＝{"id", "post": "2026-12-29 09:12"（她貼文的時間）, "log"（我們記的時間）, "side": 1 多／-1 空, "how": now／touch／close, "e": 價位（now 可以不寫）, "sl", "tp", "y": 為什麼, "upd": [{"post", "sl", "tp", "out": true}]}"""
from __future__ import annotations

import json
from bisect import bisect_left
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

from . import futdata as FD, learncore as LC
from .bigday import _at, is_settle

FILE = Path(__file__).resolve().parent / "fanny.json"
START, NEED, DAYS, BACK, Z = "2026-12-29", 30, 3, 40, 2.4
NOW, COST = LC.NOW, LC.COST
_done: dict = {}                                                               # 已經出場的不用一直重算


def book() -> dict:
    try:
        b = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        b = {}
    return {"old": b.get("old", []), "new": b.get("new", [])}


def _ts(s: str) -> int:
    d, t = s.split(" ")
    return _at(d, *map(int, t.split(":")))


@lru_cache(4000)
def _d(n: int) -> str:
    return FD.tw_dt(n * 86400).strftime("%Y-%m-%d")


def day_of(ts: int) -> str:
    """這根 K 棒算哪個交易日（晚上算白天那天）＝台灣時間往前推 8 小時的日期"""
    return _d(int(ts) // 86400)


class Bars:
    """一段連續的 5 分 K：(時間, 開, 高, 低, 收, …)，知道每根是哪個交易日"""

    def __init__(self, rows: list):
        self.b = [r for r in rows if r[4] is not None]
        self.t = [r[0] for r in self.b]
        self.d = [day_of(t) for t in self.t]
        self.days = sorted(set(self.d))
        self.first = {}
        for i, d in enumerate(self.d):
            self.first.setdefault(d, i)

    def last_ts(self, ts: int, keep: int) -> int:
        """ts 進場、抱 keep 個交易日，最晚出到哪個時間（不含）；結算日 13:30 以後是新月份，要先出。後面的交易日還沒到就先給很遠"""
        i = self.days.index(day_of(ts))
        for j in range(i, min(i + keep, len(self.days))):
            z = _at(self.days[j], 13, 30)
            if ts < z and is_settle(self.days[j], self.days[max(0, j - 25):j]):
                return z
        return _at(self.days[i + keep - 1], 8, 45) + 86400 - 3 * 3600 if i + keep <= len(self.days) else 1 << 40

    def half_day(self, d: str) -> float:
        """前 14 個交易日平均高低差的一半（佔價格），夾 100～1,000 點"""
        v = []
        for x in [x for x in self.days if x < d][-14:]:
            q = self.b[self.first[x]:bisect_left(self.d, x + "~")]
            v.append((max(r[2] for r in q) - min(r[3] for r in q)) / q[-1][4])
        return min(1000 / NOW, max(100 / NOW, .5 * sum(v) / len(v))) if v else 500 / NOW


def enter(B: Bars, tr: dict, now: float) -> Optional[tuple]:
    """→ (第幾根, 進場價, 這根是碰價進的嗎)；還沒成交、當天沒成交都回 None"""
    i, s, e = bisect_left(B.t, _ts(tr["post"])), tr["side"], tr.get("e")
    if i >= len(B.b):
        return None
    if tr["how"] == "now":
        return i, B.b[i][1], False
    d = B.d[i]
    end = min([B.last_ts(B.t[i], 1)] + [_ts(u["post"]) for u in tr.get("upd", ()) if u.get("out")])      # 還沒成交她就說不做＝取消
    while i < len(B.b) and B.d[i] == d and B.t[i] < end:
        t, o, h, l, c = B.b[i][:5]
        if tr["how"] == "touch" and (l <= e if s > 0 else h >= e):
            return (i, o, False) if (o <= e if s > 0 else o >= e) else (i, e, True)
        if tr["how"] == "close" and t + 300 <= now and (c > e if s > 0 else c < e):
            return (i + 1, B.b[i + 1][1], False) if i + 1 < len(B.b) and B.d[i + 1] == d and B.t[i + 1] < end else None
        i += 1
    return None


def walk(B: Bars, i: int, e: float, touched: bool, s: int, sl: float, tp: Optional[float], end: int, now: float, upd=()) -> tuple:
    """從第 i 根走到出場 → (第幾根, 出場價, 0 時間到／1 停損／2 停利／3 她說出場)；還抱著回 (None,)*3"""
    todo = sorted((_ts(u["post"]), n, u) for n, u in enumerate(upd))
    for j in range(i, len(B.b)):
        t, o, h, l, c = B.b[j][:5]
        if t >= end:
            return (j - 1, B.b[j - 1][4], 0) if j > i else (j, o, 0)
        while todo and todo[0][0] <= t:
            u = todo.pop(0)[2]
            sl, tp = u.get("sl") or sl, u.get("tp") or tp
            if u.get("out"):
                return j, o, 3
        if l <= sl if s > 0 else h >= sl:
            return j, (sl if j == i else min(o, sl) if s > 0 else max(o, sl)), 1
        if tp and not (touched and j == i) and (h >= tp if s > 0 else l <= tp):
            return j, tp, 2
    return (len(B.b) - 1, B.b[-1][4], 0) if now >= end and len(B.b) > i else (None,) * 3


def run(tr: dict, B: Bars, now: float) -> Optional[dict]:
    """一筆貼文 → 進場、照她抱的結果、當沖版的結果、對照；還沒成交回 None"""
    a = enter(B, tr, now)
    if not a:
        return None
    i, e, touched = a
    d, s = B.d[i], tr["side"]
    own = bool(tr.get("sl")) and s * (e - tr["sl"]) > 0                        # 進場時價位已經過了她的停損＝這個停損不能用
    sl = tr["sl"] if own else e * (1 - s * B.half_day(d))
    tp = tr["tp"] if tr.get("tp") and s * (tr["tp"] - e) > 0 else None
    out = {"day": d, "i": i, "t": B.t[i], "e": e, "sl": sl, "tp": tp, "own": own}
    for k, keep in (("her", DAYS), ("dt", 1)):
        j, x, why = walk(B, i, e, touched, s, sl, tp, B.last_ts(B.t[i], keep), now, tr.get("upd", ()))
        out[k] = {"xt": None if j is None else B.t[j], "x": x, "why": why, "r": None if x is None else s * (x / e - 1) - COST}
    if out["her"]["r"] is not None:
        off, v = B.t[i] - _at(d, 8, 45), []
        for x in B.days[max(0, B.days.index(d) - BACK):B.days.index(d)]:
            j = bisect_left(B.t, _at(x, 8, 45) + off)
            if j >= len(B.b) or B.d[j] != x or B.t[j] > _at(x, 8, 45) + off + 900:
                continue
            p = B.b[j][1]
            z = walk(B, j, p, False, s, p * sl / e, tp and p * tp / e, B.last_ts(B.t[j], DAYS), now)
            if z[1] is not None:
                v.append(s * (z[1] / p - 1) - COST)
        out["cw"], out["ca"] = (sum(q > 0 for q in v) / len(v), sum(v) / len(v)) if v else (.5, 0.)
    return out


def results(now: datetime) -> list:
    """每筆新單 → (單, 結果)；結果 None＝還沒成交或當天沒成交"""
    new, ts, out = book()["new"], now.timestamp(), []
    for tr in new:
        key = json.dumps(tr, sort_keys=True)
        if key not in _done:
            a = _ts(tr["post"])
            q = run(tr, Bars([r for r in FD.load_bars5("TX", a - (BACK + 20) * 7 // 5 * 86400) if r[0] < a + 16 * 86400]), ts)
            if q and q["her"]["r"] is not None and ts > q["her"]["xt"] + 2 * 86400:        # 過兩天期交所資料補齊了才定案
                _done[key] = q
        else:
            q = _done[key]
        out.append((tr, q))
    return out


def _k(ts: int, d: str) -> tuple:
    n = int(ts >= _at(d, 15))
    return n, (ts - _at(d, *((15, 0) if n else (8, 45)))) // 300


def _new(tr: dict, q: dict, px: Optional[float]) -> list:
    h, s, e = q["her"], tr["side"], q["e"]
    n, k = _k(q["t"], q["day"])
    same = h["xt"] is not None and day_of(h["xt"]) == q["day"]
    xn, j = _k(h["xt"], q["day"]) if same else (n, None)
    r = h["r"] if h["r"] is not None else None if px is None else s * (px / e - 1) - COST
    tag = [f"{tr['post'][5:].replace('-', '/')} 貼文"] + ([] if q["own"] else ["停損是補的"]) + ([] if h["xt"] is None or same else ["抱到 " + FD.tw_dt(h["xt"] + 300).strftime("%m/%d %H:%M")])
    return ["fanny", n, k, s, round(e), q["tp"] and round(q["tp"]), round(q["sl"]), j, None if h["x"] is None else round(h["x"]), h["why"], None if r is None else round(r * e), tr.get("y", ""), "、".join(tag), xn, 0]


def _old(o: dict) -> list:
    x = o.get("x")
    return ["fanny", o["night"], o["k"], o["side"], o["e"], o.get("tp"), o.get("sl"), o.get("j"), x, None if x is None else 3, None if x is None else round(o["side"] * (x - o["e"])), o.get("y", ""), "舊單，" + ("進場前貼的" if o["ahead"] else "事後才貼") + ("" if x is not None else "，她沒說在哪出"), o.get("xn", o["night"]), 1]


def on(d: str, now: datetime, px: Optional[float] = None) -> list:
    """那天進場的單，格式跟看盤圖其他人一樣，後面多兩格：出場在晚上嗎、是舊單嗎"""
    return [_old(o) for o in book()["old"] if o["day"] == d] + [_new(tr, q, px) for tr, q in results(now) if q and q["day"] == d]


def grade(v: list) -> str:
    """v＝[(每筆報酬, 對照報酬)]，照時間排；只在滿 30、60、90 筆的時候看"""
    s = "trial"
    for n in (NEED, 2 * NEED, 3 * NEED):
        if len(v) < n:
            break
        r, d = [a * NOW for a, _ in v[:n]], [(a - c) * NOW for a, c in v[:n]]
        m = sum(d) / n
        se = (sum((x - m) ** 2 for x in d) / (n - 1) / n) ** .5
        s = "bad" if sum(r) <= 0 else "good" if m - Z * se > 0 else "trial"
        if s != "trial":
            break
    return s


def summary(now: datetime) -> tuple:
    """→ (成績, 每筆的清單 [日, 晚上?, 第幾根, 方向, 點數], {舊單那天: 單子})"""
    b, res = book(), [(tr, q) for tr, q in results(now) if q]
    v = sorted((q["t"], tr, q) for tr, q in res if tr["post"][:10] >= START and q["her"]["r"] is not None)
    v = [q for _, _, q in v]
    out = {"start": START, "need": NEED, "n": len(v), "left": max(0, NEED - len(v)), "s": grade([(q["her"]["r"], q["ca"]) for q in v]), "wait": len(book()["new"]) - len(res)}
    avg = lambda x: round(sum(x) / len(x))                                                       # noqa: E731
    if v:
        out.update(win=round(sum(q["her"]["r"] > 0 for q in v) / len(v), 3), cw=round(sum(q["cw"] for q in v) / len(v), 3), pts=avg([q["her"]["r"] * q["e"] for q in v]), ca=avg([q["ca"] * q["e"] for q in v]), sum=round(sum(q["her"]["r"] * q["e"] for q in v)))
        out["dt"] = {"win": round(sum((q["dt"]["r"] or 0) > 0 for q in v) / len(v), 3), "pts": avg([(q["dt"]["r"] or 0) * q["e"] for q in v])}
    p = [o["side"] * (o["x"] - o["e"]) for o in b["old"] if o.get("x") is not None]
    out["old"] = {"n": len(b["old"]), "out": len(p), "win": sum(x > 0 for x in p), "flat": sum(x == 0 for x in p), "pts": avg(p) if p else 0}
    old: dict = {}
    for o in b["old"]:
        old.setdefault(o["day"], []).append(_old(o))
    lg = [[d, t[1], t[2], t[3], t[10]] for d, w in sorted(old.items()) for t in w]
    for tr, q in res:
        t = _new(tr, q, None)
        lg.append([q["day"], *t[1:4], t[10]])
    return out, lg, old
