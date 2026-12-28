"""B263 團隊看盤圖：把盯盤時每個人記下的單，連同那天的 5 分 K 一起給網頁畫（規則見 PLAN-B263.md）。只讀，不記單。
回測（2024-01～2026-12-22）是靜態檔 regime-frontend/watch_bt/（research/b263/pack63.py 做的）；這裡只管之後的日子，一天的格式跟靜態檔一樣：
{"s": [[晚上?, 第一根時間, 第一根開盤, [開−前收, 高−max(開,收), min(開,收)−低, 收−開, …]]], "t": [[誰, 晚上?, 第幾根進, 方向, 進場價, 停利價, 停損價, 第幾根出, 出場價, 0 時間到／1 停損／2 停利, 點數, 理由, 註記]], "k": [[晚上?, 第幾根, 是非題法, 加分法]]}
看盤那兩個數字：正＝偏多、負＝偏空；2＝夠好、1＝還不夠好"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import numpy as np

from . import bigday as BD, data as D, fanny as FN, futdata as FD, futlog as FL, learn as L, learncore as LC, learnteam as TM
from .bigday import _at, _rows

log = logging.getLogger(__name__)
BT = Path(__file__).resolve().parent.parent / "regime-frontend" / "watch_bt" / "index.json"
NOTE = {"move": "一早就走得比平常大，順著做", "night": "最近一天的波動超過 800 點", "tense": "美國恐慌指數在 20 以上、美股又跌破 5 天平均", "triple": "三個差不多高的低點，收盤站上前一個高點", "shadow": "昨晚留很長的下影線", "fear": "前一天恐慌分數超過 80", "bigday": "10:45 已經走超過一天份"}
_lock, _mem, _live = threading.Lock(), {}, {"t": 0.0, "rows": []}


def bt_last() -> str:
    try:
        return json.loads(BT.read_text(encoding="utf-8"))["days"][-1]
    except (OSError, ValueError, KeyError, IndexError):
        return "2026-12-22"


def _keep(key, ttl: float, make):
    """同一份東西 ttl 秒內只算一次；最多留 40 份"""
    v = _mem.get(key)
    if v and time.time() - v[0] < ttl:
        return v[1]
    with _lock:
        v = _mem.get(key)
        if v and time.time() - v[0] < ttl:
            return v[1]
        d = make()
        if len(_mem) >= 40:
            _mem.pop(min(_mem, key=lambda k: _mem[k][0]))
        _mem[key] = (time.time(), d)
        return d


def _bars(d: str, now: datetime) -> list:
    """那天 08:45 起到隔天 05:00 的 5 分 K；盤中再加上剛抓到的（含還沒收完那根），一分鐘最多抓一次"""
    a, z = _at(d, 8, 45), _at(d, 8, 45) + 86400 - 3 * 3600
    q = {b[0]: b for b in FD.load_bars5("TX", a) if b[0] < z and b[4] is not None}
    if now.timestamp() < z and FD.in_session("TX", now):
        if time.time() - _live["t"] > 55:
            _live.update(t=time.time(), rows=FD.live_bars("TX"))
        q.update({b[0]: b for b in _live["rows"] if a <= b[0] < z and b[4] is not None})
    return [q[t] for t in sorted(q)]


def pack(bars: list, t0: int, n: int, night: int) -> Optional[list]:
    """一個時段 → [晚上?, 第一根時間, 第一根開盤, 差值]；中間漏的用前一根收盤補"""
    q = {(b[0] - t0) // 300: b for b in bars if t0 <= b[0] < t0 + n * 300}
    if not q:
        return None
    c = o0 = round(q[min(q)][1])
    v = []
    for i in range(max(q) + 1):
        o, h, l, x = (round(q[i][j]) for j in (1, 2, 3, 4)) if i in q else (c,) * 4
        v += [o - c, max(h, o, x) - max(o, x), min(o, x) - min(l, o, x), x - o]
        c = x
    return [night, t0, o0, v]


def _ng(t0: int) -> int:
    """這個時間是晚上的時段嗎（15:00～隔天 05:00）"""
    h = FD.tw_dt(t0).hour
    return int(h >= 15 or h < 8)


def _one(who: str, d: str, night: int, r: dict, tp: float, sl: float, t0: int, why: str, tag: str, px: Optional[float]) -> list:
    a, s, e = _at(d, *L.T0[night]), r["side"], r["e"]
    x, xt = r["x"], r["xt"]
    v = None if x is None and px is None else s * ((px if x is None else x) / e - 1) - LC.COST
    j = None if xt is None else (int(xt) - a) // 300
    if x is not None and xt is not None and xt >= _at(d, 8, 45) + 86400 - 3 * 3600:
        tag = "、".join(q for q in (tag, "抱到 " + FD.tw_dt(xt + 300).strftime("%m/%d %H:%M")) if q)
    return [who, night, (int(t0) - a) // 300, s, round(e), round(e * (1 + s * tp)), round(e * (1 - s * sl)), j if j is not None and j < 400 else None, None if x is None else round(x), r["why"] if x is not None else None, None if v is None else round(v * e), why, tag]


def trades(d: str, now: datetime, px: Optional[float] = None) -> list:
    """那天每個人記下的單（還沒出場的用 px 算現在賺賠）"""
    L.init(), FL.init()
    ts, out = now.timestamp(), []
    for r in _rows("SELECT * FROM learn_rec WHERE day=?", (d,)):
        late = r["created"][:16] > FD.tw_dt(r["t0"] + 2100).strftime("%Y-%m-%d %H:%M")
        out.append(_one(r["who"], d, r["night"], r, r["tp"], r["sl"], r["t0"], r["why0"], "補記" if late else "", px if ts < r["end_ts"] + 900 else None))
    for r in _rows("SELECT * FROM futlog_rec WHERE date=? AND side<>0", (d,)):
        q = FL._trade(r)
        out.append(_one(r["kind"], d, _ng(r["t0"]), r, r["tp"], r["sl"], r["t0"], NOTE.get(r["kind"], ""), "回頭算的" if not q["live"] else "補記" if q["late"] else "", px if r["kind"] == "fear" or not r["end_ts"] or ts < r["end_ts"] + 900 else None))
    with D.db() as c:
        c.execute(BD.DDL)
    for r in _rows("SELECT * FROM bigday_rec WHERE date=? AND side<>0 AND lk=0", (d,)):
        q = BD._trade(r)
        out.append(_one("bigday", d, 0, r, BD.TP * r["atr"], BD.SL * r["atr"], _at(d, 10, 45), NOTE["bigday"], "回頭算的" if not q["live"] else "補記" if q["late"] else "", px if ts < r["end_ts"] + 900 else None))
    try:                                                                      # B265 FANNY 的單算錯不能拖累別人的
        out += FN.on(d, now, px)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[watch] FANNY {d}：{e!r}")
    return sorted(out, key=lambda t: (t[1], t[2], t[0]))


def day(d: str, now: Optional[datetime] = None) -> dict:
    now = now or D.tw_now()

    def make():
        bars = _bars(d, now)
        s = [p for p in (pack(bars, _at(d, *L.T0[n]), L.SIZE[n], n) for n in (0, 1)) if p]
        with D.db() as c:
            c.execute(TM.DDL)
        k = [[r["night"], r["k"], r["tree"] * (1 + r["tree_go"]), r["line"] * (1 + r["line_go"])] for r in _rows("SELECT * FROM learn_look WHERE day=? ORDER BY night,k", (d,))]
        return {"ok": True, "day": d, "s": s, "t": trades(d, now, bars[-1][4] if bars else None), "k": k, "at": now.strftime("%H:%M"), "open": bool(FD.in_session("TX", now) and now.timestamp() < _at(d, 8, 45) + 86400 - 3 * 3600)}
    try:
        return _keep(d, 50, make)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[watch] {d}：{e}")
        return {"ok": False, "day": d, "s": [], "t": [], "k": [], "note": "這天的資料暫時讀不到"}


NEED = {"night": 200, "fear": 60, "tense": 50, "triple": 110, "shadow": 60, "move": 160, "bigday": 60}      # 各自當初寫死的判定筆數（PLAN-B253、B258、B254、B248）；學習程式和團隊都是 L.NMIN


def _score(rows: list, k: Optional[int], need: int = L.NMIN) -> dict:
    """上線後的成績。k＝一起比的人數（有對照的才判定）；need＝滿幾筆才判定"""
    v = [r for r in rows if r["r"] is not None]
    if not v:
        return {"n": 0, "left": need, "need": need}
    p = [r["r"] * r["e"] for r in v]
    out = {"n": len(v), "win": round(sum(x > 0 for x in p) / len(p), 3), "pts": round(sum(p) / len(p)), "sum": round(sum(p)), "left": max(0, need - len(v)), "need": need}
    if k:
        g = L.grade([(r["r"] > 0) - r["cw"] for r in v], [(r["r"] - r["ca"]) * L.NOW / 1000 for r in v], k)
        out.update(cw=round(sum(r["cw"] for r in v) / len(v), 3), ca=round(sum(r["ca"] * r["e"] for r in v) / len(v)), s=g["s"])
    return out


def index(now: Optional[datetime] = None) -> dict:
    now = now or D.tw_now()

    def make():
        L.init(), FL.init()
        with D.db() as c:
            c.execute(BD.DDL)
        last = bt_last()
        since = _at((datetime.fromisoformat(last) + timedelta(days=1)).strftime("%Y-%m-%d"), 8, 45)
        days = sorted({FD.tw_dt(r["ts"] - 8 * 3600).strftime("%Y-%m-%d") for r in _rows("SELECT ts FROM bars5 WHERE sym='TX' AND ts>=? AND c IS NOT NULL", (since,))})
        today = now.strftime("%Y-%m-%d")
        if now.weekday() < 5 and today not in days and FD.in_session("TX", now) and now.timestamp() >= _at(today, 8, 45):
            days.append(today)
        who, lg = {}, {}
        for w in (*L.WHO, *TM.CREW):
            start = TM.START if w in TM.CREW else L.START
            rows = _rows("SELECT * FROM learn_rec WHERE who=? AND day>? ORDER BY t0", (w, last))
            who[w] = {"start": start, **_score([r for r in rows if r["day"] >= start], len(TM.CREW) if w in TM.CREW else len(L.WHO))}
            lg[w] = [[r["day"], r["night"], r["k"], r["side"], None if r["r"] is None else round(r["r"] * r["e"])] for r in rows]
        for w in ("night", "tense", "triple", "shadow", "move", "fear"):
            rows = _rows("SELECT * FROM futlog_rec WHERE kind=? AND side<>0 AND date>? ORDER BY t0", (w, last))
            who[w] = {"start": FL.START, **_score([r for r in rows if r["date"] >= FL.START], None, NEED[w])}
            lg[w] = [[r["date"], _ng(r["t0"]), (int(r["t0"]) - _at(r["date"], *L.T0[_ng(r["t0"])])) // 300, r["side"], None if r["r"] is None else round(r["r"] * r["e"])] for r in rows]
        rows = _rows("SELECT *,CASE WHEN x IS NULL THEN NULL ELSE side*(x/e-1)-? END r FROM bigday_rec WHERE side<>0 AND lk=0 AND date>? ORDER BY date", (LC.COST, last))
        who["bigday"] = {"start": BD.START, **_score([r for r in rows if r["date"] >= BD.START], None, NEED["bigday"])}
        lg["bigday"] = [[r["date"], 0, 24, r["side"], None if r["r"] is None else round(r["r"] * r["e"])] for r in rows]
        old = {}
        try:
            who["fanny"], lg["fanny"], old = FN.summary(now)
        except Exception as e:     # noqa: BLE001
            log.warning(f"[watch] FANNY：{e!r}")
        return {"ok": True, "days": days, "today": today, "start": L.START, "team": TM.START, "who": who, "log": lg, "old": {d: v for d, v in old.items() if d <= last}, "next": L.next_look(now)}
    try:
        return _keep("index", 100, make)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[watch] {e}")
        return {"ok": False, "days": [], "who": {}, "log": {}, "note": "記錄暫時讀不到"}
