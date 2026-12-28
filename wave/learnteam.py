"""B263 團隊上場：以前考過的做法變成選手，跟學習程式一起盯盤（規則和判定寫死在 PLAN-B263.md）。只記錄、不通知。
前半是純函式（研究 research/b263 和網站同一支）：C＝連續 5 分 K（learn.series 或 research 的 bars，欄位見 learncore.py），一個時段一個時段算「到現在為止每個人會做哪幾筆」，只看收完的 K 棒。
後半接網站：記單寫進 learn_rec（who＝這裡的代號），對答案沿用 learn.settle。"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import numpy as np

from . import learncore as LC

log = logging.getLogger(__name__)
START = "2026-12-29"                                                           # 這天起才算上線後的成績
CREW = ("both", "dusk", "tight", "fake", "vote")
LIMIT = {"both": 2, "dusk": 2, "tight": 2, "fake": 1, "vote": 1}               # 一個時段最多幾筆
VOTERS = ("tree", "line", "fake", "night", "tense", "triple", "shadow", "move", "bigday")
NAME = {"tree": "是非題法", "line": "加分法", "fake": "假跌破站回", "night": "晚上單", "tense": "緊張的晚上", "triple": "小三重底", "shadow": "長下影", "move": "順著大動", "bigday": "大漲大跌日"}
NOW = LC.NOW
BIG, MOVE, SMALL, VIX = 800 / NOW, 1.5, .1, 20.
SLOTS = np.arange(21, 46)                                                      # 白天 10:30～12:30 每根
CTL = Path(__file__).parent / "team_ctl.json"


# ── 純函式 ───────────────────────────────────────────────────────────────────
def clip(a: float, p: float, q: float) -> tuple:
    """幾天份 → (停利, 停損)，停利夾 200～500 點、停損夾 100～1,000 點"""
    return min(max(p * a, 200 / NOW), 500 / NOW), min(max(q * a, 100 / NOW), 1000 / NOW)


def end_of(q: list, k: int, side: int, tp: float, sl: float, last: int) -> int:
    """第 k 根開盤進 → 第幾根出場；到現在還沒出回很大的數。q＝這個時段收完的 [o, h, l, c]"""
    o, h, l, _ = q
    if k >= len(o):
        return 10 ** 6
    e = o[k]
    a, b = h[k:last + 1] / e - 1, 1 - l[k:last + 1] / e
    f, g = (a, b) if side > 0 else (b, a)
    hit = np.nonzero((g >= sl) | (f >= tp))[0]
    return k + int(hit[0]) if len(hit) else last if len(o) > last else 10 ** 6


def fake_break(l, c, lv: float, first: int = 6, n: int = 12) -> Optional[int]:
    """晚上跌破 lv、n 根內收盤站回 → 下一根是第幾根（只看第一次能進場的）"""
    b = -1
    for t in range(len(l)):
        if b < 0 and l[t] < lv:
            b = t
        if b >= 0:
            if c[t] > lv:
                b = -1
                if t + 1 >= first:
                    return t + 1
            elif t - b + 1 >= n:
                b = -1
    return None


def long_shadow(o, h, l, c) -> bool:
    g, s = h.max() - l.min(), min(o[0], c[-1]) - l.min()
    return bool(g > 0 and s >= 2 * abs(c[-1] - o[0]) and s >= .5 * g)


def is_triple(p) -> bool:
    if np.isnan(p[:5]).any():
        return False
    a, b, c, d, e = p[:5]
    h = max(b, d) - min(a, c, e)
    return abs(a - c) <= .25 * h and abs(c - e) <= .25 * h and abs(b - d) <= .35 * h


def triples(C: dict) -> dict:
    """晚上小三重底：{第幾個時段: 進場第幾根}（一晚第一次）。每一段上漲只看第一次收盤站上前一個高點"""
    d, P = LC.zz(C["h"], C["l"], C["c"], SMALL * C["A"])
    up = (d == 1) & (C["c"] > P[:, 1])
    leg = np.cumsum(np.r_[True, (d[1:] != d[:-1]) | (P[1:, 0] != P[:-1, 0]) & ~(np.isnan(P[1:, 0]) & np.isnan(P[:-1, 0]))])
    out, seen = {}, -1
    for t in np.nonzero(up)[0]:
        if leg[t] == seen:
            continue
        seen = leg[t]
        s, j = int(C["sid"][t]), int(C["k"][t]) + 1
        if C["night"][t] and 6 <= j < 156 and s not in out and is_triple(P[t]):
            out[s] = j
    return out


class Rules:
    """規則型的做法：一次把整段 C 準備好，之後 at(s) 問第 s 個時段。ctx＝每個時段早上就知道的 {vix, spx5, dow}（陣列，照 C['days'] 的順序）"""
    def __init__(self, C: dict, ctx: dict):
        self.C, self.ctx, sid = C, ctx, C["sid"].astype(int)
        n = len(C["days"])
        self.a, self.b = np.searchsorted(sid, np.arange(n)), np.searchsorted(sid, np.arange(n), side="right")
        self.tri = triples(C)
        self.day = [i for i in range(n) if not C["days"][i][1]]                # 白天的時段
        self.far = {}
        for i in self.day:                                                     # 每個時間離昨收多遠
            a, m = self.a[i], self.b[i] - self.a[i]
            if m > 48:
                self.far[i] = np.abs(C["c"][a + SLOTS] / C["pc"][a] - 1)

    def q(self, s: int, upto: Optional[int] = None) -> list:
        a, b = self.a[s], self.b[s]
        b = b if upto is None else min(b, a + upto)
        return [self.C[v][a:b] for v in "ohlc"]

    def prev(self, s: int, night: int) -> Optional[int]:
        """前面最近一個白天／晚上（隔太久＝中間缺資料，不用）"""
        for i in range(s - 1, max(-1, s - 4), -1):
            if self.C["days"][i][1] == night:
                return i if (date.fromisoformat(self.C["days"][s][0]) - date.fromisoformat(self.C["days"][i][0])).days <= 12 else None
        return None

    def at(self, s: int) -> list:
        """→ [(代號, 進場第幾根, 方向, 停利, 停損, 最後一根)]，到現在為止看得到的（進場那根可以是還沒收完的）"""
        C, (d, night), a = self.C, self.C["days"][s], self.a[s]
        o, h, l, c = self.q(s)
        A, pc, m, out = float(C["A"][a]), float(C["pc"][a]), len(o), []
        end = LC.LAST[night]
        p4, p2 = clip(A, .25, .5), clip(A, .5, 1.)
        if night:
            w = self.ctx["dow"][s]
            if w <= 3 and A >= BIG:
                out.append(("night", 0, 1, p2[0], 2 * p2[0], end))
            if w <= 3 and self.ctx["vix"][s] >= VIX and self.ctx["spx5"][s] < 0 and m >= 1:
                out.append(("tense", 1, 1, *p4, end))
            if s in self.tri:
                out.append(("triple", self.tri[s], 1, *p4, end))
            y = self.prev(s, 0)
            if y is not None and C["days"][y][0] == d:
                k = fake_break(l, c, float(self.q(y)[2].min()))
                if k is not None and k < LC.LAST[1] + 1:
                    out.append(("fake", k, 1, *p4, end))
            return out
        y = self.prev(s, 1)
        if y is not None and self.b[y] - self.a[y] >= 134 and m >= 1 and long_shadow(*self.q(y)):
            out.append(("shadow", 1, -1, *p4, end))
        back = [self.far[i] for i in self.day if i < s and i in self.far][-14:]
        if len(back) >= 12:
            u = np.mean(back, 0)
            for i, k in enumerate(SLOTS):
                if k >= m:
                    break
                mv = c[k] / pc - 1
                if abs(mv) > MOVE * u[i]:
                    out.append(("move", int(k) + 1, 1 if mv > 0 else -1, *p4, end))
                    break
        if m >= 24:
            mv = (c[23] / pc - 1) / A
            lock = abs(c[23] / pc - 1) >= .09 and h[23] == l[23]
            if abs(mv) >= 1 and not lock:
                out.append(("bigday", 24, 1 if mv > 0 else -1, .25 * A, .5 * A, 59))
        return out


def crew(R: Rules, s: int, looks: dict) -> list:
    """第 s 個時段，五個新選手到現在為止會做的單 → [{who, k, side, tp, sl, ex, why}]。
    looks＝{第幾根: (是非題法方向, 出場, 加分法方向)}，方向 0＝不夠好；照看盤時間排"""
    C, (_, night) = R.C, R.C["days"][s]
    q = R.q(s)
    A, m, last = float(C["A"][R.a[s]]), len(q[0]), LC.LAST[night]
    out, free, cnt = [], dict.fromkeys(("tree", "line", *CREW), -1), dict.fromkeys(("tree", "line", *CREW), 0)
    held = [(w, k, g, end_of(q, k, g, tp, sl, z)) for w, k, g, tp, sl, z in R.at(s)]            # 規則型：進場、出場在第幾根

    def go(who, k, g, tp, sl, ex=-1, why=""):
        if k <= free[who] or cnt[who] >= LIMIT.get(who, 2):
            return
        x = end_of(q, k, g, tp, sl, last)
        free[who] = x
        cnt[who] += 1
        if who in CREW:
            out.append({"who": who, "k": k, "side": g, "tp": tp, "sl": sl, "ex": ex, "why": why})
        if who in ("tree", "line"):
            held.append((who, k, g, x))
    f = next((x for x in R.at(s) if x[0] == "fake"), None)
    if f:
        go("fake", f[1], 1, f[3], f[4], why="跌破白天最低後，收盤又站回來")
    for k in sorted(looks):
        if k > m:
            break
        g, ex, y = looks[k]
        voted = [h for h in held if h[1] < k <= h[3]]                          # 上一根以前進場、現在還抱著的
        if g:
            tp, sl = (float(v) for v in LC.tpsl(A, ex))
            if g == y:
                go("both", k, g, tp, sl, ex, "兩個腦袋都說做" + ("多" if g > 0 else "空"))
            if night and k <= 25:
                go("dusk", k, g, tp, sl, ex, "傍晚，是非題法說做" + ("多" if g > 0 else "空"))
            if k >= 3 and np.sign((q[3][k - 3:k] - q[0][k - 3:k]).sum()) == g:
                go("tight", k, g, *clip(A, .35, .4), why="是非題法說做" + ("多，前 15 分鐘也在漲" if g > 0 else "空，前 15 分鐘也在跌"))
        sides = {h[2] for h in voted}
        if len(voted) >= 2 and len(sides) == 1:
            v = sides.pop()
            go("vote", k, v, *clip(A, .25, .5), 0, "、".join(NAME[h[0]] for h in voted) + "都在做" + ("多" if v > 0 else "空"))
        if g:
            go("tree", k, g, tp, sl)
        if y:
            go("line", k, y, *(float(v) for v in LC.tpsl(A, 0)))
    return out


# ── 接網站 ───────────────────────────────────────────────────────────────────
DDL = "CREATE TABLE IF NOT EXISTS learn_look (day TEXT, night INTEGER, k INTEGER, tree INTEGER, tree_go INTEGER, tree_ex INTEGER, line INTEGER, line_go INTEGER, created TEXT, PRIMARY KEY (day, night, k))"
_ctl: Optional[dict] = None


def usual(who: str, night: int, k: int, side: int) -> tuple:
    """小停損、假跌破的對照（寫死的表）→ (勝率, 平均報酬)；沒有那一格就用同時段最近的一格"""
    global _ctl
    if _ctl is None:
        _ctl = json.loads(CTL.read_text(encoding="utf-8"))
    t = _ctl[who][f"{night}{'多' if side > 0 else '空'}"]
    v = t[min(t, key=lambda x: abs(int(x) - k))]
    return float(v[0]), float(v[1])


def due(now: datetime) -> bool:
    """晚上每 5 分鐘看一眼：是不是剛跌破白天最低又站回來（今晚記過就不用）。只比價位、很輕，真的站回才讓 learn.tick 整套算一次"""
    from . import futdata as FD, learn as L
    from .bigday import _at
    s = L.session(now)
    if not s or not s[1] or not 6 <= s[2] < 160 or L._rows("SELECT 1 FROM learn_rec WHERE who='fake' AND day=? LIMIT 1", (s[0],)):
        return False
    d, ts, t0 = s[0], int(now.timestamp()), _at(s[0], 15)
    if FD.in_session("TX", now):
        FD.live_bars("TX")                                                     # 收完的順便存檔，下面直接讀
    q = [b for b in FD.load_bars5("TX", _at(d, 8, 45)) if b[4] is not None and b[0] + 300 <= ts]
    day, night = [b[3] for b in q if b[0] < t0 - 3600], [b for b in q if b[0] >= t0]
    if not day or not night:
        return False
    if L.is_settle(d, [r["date"] for r in L._rows("SELECT DISTINCT date FROM fut_daily WHERE sess='day' AND date<? ORDER BY date DESC LIMIT 25", (d,))][::-1]):
        return True                                                            # 結算日晚上換了月份，白天最低要換算，交給整套算
    k = fake_break(np.array([b[3] for b in night]), np.array([b[4] for b in night]), min(day))
    return k is not None and k >= len(night) - 1                               # 剛站回（多留一根的時間補抓）


def save_looks(d: str, night: int, brains: list, now: datetime) -> dict:
    """這個時段每次看盤，兩個腦袋各說什麼（存下來給圖用）→ crew 要的 looks"""
    from . import data as D, learn as L
    out = {}
    have = {r["k"]: r for r in L._rows("SELECT * FROM learn_look WHERE day=? AND night=?", (d, night))}
    B = dict(brains)
    for r in L._rows("SELECT k,x,a FROM learn_pt WHERE day=? AND night=? ORDER BY k", (d, night)):
        h = have.get(r["k"])
        if not h:
            x = {"X": np.frombuffer(r["x"], np.float32)[None], "night": np.array([night], np.int8), "k": np.array([r["k"]], np.int16), "A": np.array([r["a"]], np.float32)}
            v = {"day": d, "night": night, "k": r["k"], "created": now.strftime("%Y-%m-%d %H:%M:%S")}
            for w in ("tree", "line"):
                p = B[w].L.scores(x)[0]
                v[w], v[w + "_go"] = 1 if p[0] >= p[1] else -1, int(p.max() > 0)
            v["tree_ex"] = int(np.asarray(B["tree"].act({**x, "cols": B["tree"].cols})[1])[0])
            with D.db() as c:
                c.execute(f"INSERT OR IGNORE INTO learn_look({','.join(v)}) VALUES({','.join('?' * len(v))})", tuple(v.values()))
            h = v
        out[r["k"]] = (h["tree"] * h["tree_go"], h["tree_ex"], h["line"] * h["line_go"])
    return out


def step(now: datetime, C: dict, full: dict, brains: list) -> int:
    """跟著 learn.tick 走：現在這個時段，五個新選手有新的單就記下來。full＝{時間: 5 分 K，含還沒收完的那根}"""
    from . import data as D, learn as L
    if not C["days"] or C["done"][-1]:
        return 0
    with D.db() as c:
        c.execute(DDL)
    s, (d, night) = len(C["days"]) - 1, C["days"][-1]
    looks = save_looks(d, night, brains, now)
    u = sorted({x for x, _ in C["days"]})
    cx = L.us_ctx(u)
    R = Rules(C, {k: np.array([cx[k][u.index(x)] for x, _ in C["days"]]) for k in ("vix", "spx5", "dow")})
    t0, A = int(C["ts"][R.a[s]]), float(C["A"][R.a[s]])
    size = 57 if L.is_settle(d, [x for x, n in C["days"][:s] if not n]) and not night else L.SIZE[night]
    n = 0
    for x in crew(R, s, looks):
        t = t0 + x["k"] * 300
        if x["k"] + 8 >= size or now.timestamp() - t > 2100:                   # 太晚，或網站停掉漏掉的：不補記
            continue
        old = L._rows("SELECT k,x FROM learn_rec WHERE who=? AND day=? AND night=?", (x["who"], d, night))
        b = full.get(t)
        if len(old) >= LIMIT[x["who"]] or any(r["x"] is None or r["k"] == x["k"] for r in old) or not b:
            continue
        g = x["side"]
        cw, ca = usual(x["who"], night, x["k"], g) if x["who"] in ("tight", "fake") else dict(brains)["tree"].usual(night, x["k"], 0 if g > 0 else 1, x["ex"])
        rec = dict(who=x["who"], day=d, night=night, k=x["k"], side=g, ex=x["ex"], a=A, why0=x["why"], cw=cw, ca=ca, e=float(b[1]), tp=x["tp"], sl=x["sl"], t0=t, end_ts=t0 + (min(size - 1, LC.LAST[night]) + 1) * 300, created=now.strftime("%Y-%m-%d %H:%M:%S"))
        with D.db() as c:
            n += c.execute(f"INSERT OR IGNORE INTO learn_rec({','.join(rec)}) VALUES({','.join('?' * len(rec))})", tuple(rec.values())).rowcount
    return n
