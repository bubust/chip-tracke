"""B285 跑圖練習：成績存檔（chip_data/practice.db）＋給存檔（regime-frontend/practice_bars/，到 2026-12-22 白天）以後的 5 分 K＋成交量（bars5）和日 K。
題目、成交、成績都在前端算（regime-frontend/practice-core.js），規則寫死在 PLAN-B285.md；這裡只存、只給資料"""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Optional

from . import data as D, futdata as FD, watch as WT
from .bigday import _at

DB_PATH = D.DB_PATH.parent / "practice.db"
KEEP, MAX_JSON, MAX_DAYS, MAX_TRADES = 3000, 250_000, 20, 600            # B292 一題最多 20 天，單比較多，放寬一點
FIRST = "2026-09-01"                                   # bars5 有成交量的開始
_ID = re.compile(r"^[a-z0-9-]{6,40}$")
_DAY = re.compile(r"^\d{4}-\d\d-\d\d$")
_vol: dict = {}


@contextmanager
def db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB_PATH), timeout=10)
    c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("CREATE TABLE IF NOT EXISTS run (id TEXT PRIMARY KEY, at TEXT, d0 TEXT, n INTEGER, j TEXT)")
        yield c
        c.commit()
    finally:
        c.close()


def runs(limit: int = KEEP) -> list:
    """每一題一筆，新的在前"""
    with db() as c:
        return [{"id": r["id"], "at": r["at"], "d0": r["d0"], "n": r["n"], **json.loads(r["j"])}
                for r in c.execute("SELECT * FROM run ORDER BY at DESC, id DESC LIMIT ?", (int(limit),))]


def save(run: dict, now: Optional[datetime] = None) -> dict:
    """存一題；同一個 id 再送一次＝蓋掉（手機沒網路時會重送）。格式不對 → ValueError"""
    rid, d0, n, tr = str(run.get("id") or ""), str(run.get("d0") or ""), run.get("n"), run.get("trades")
    if not _ID.match(rid) or not _DAY.match(d0) or type(n) is not int or not 1 <= n <= MAX_DAYS or not isinstance(tr, list) or len(tr) > MAX_TRADES or not all(isinstance(t, dict) and isinstance(t.get("pts"), (int, float)) for t in tr):
        raise ValueError("這一題的格式不對")
    j = json.dumps({k: run[k] for k in ("k", "rnd", "seen", "opt", "trades") if k in run}, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(j) > MAX_JSON:
        raise ValueError("這一題太大了")
    at = str(run.get("at") or "")
    if not re.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d$", at):
        at = (now or D.tw_now()).strftime("%Y-%m-%d %H:%M")
    with db() as c:
        c.execute("INSERT INTO run(id,at,d0,n,j) VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET at=excluded.at,d0=excluded.d0,n=excluded.n,j=excluded.j", (rid, at, d0, int(n), j))
        c.execute("DELETE FROM run WHERE id NOT IN (SELECT id FROM run ORDER BY at DESC, id DESC LIMIT ?)", (KEEP,))
    return {"ok": True, "id": rid}


def remove(rid: str) -> dict:
    with db() as c:
        return {"ok": c.execute("DELETE FROM run WHERE id=?", (str(rid),)).rowcount > 0}


def _pack(rows: list, t0: int, size: int, night: int) -> Optional[tuple]:
    """一盤 → ([晚上?, 第一根時間, 第一根開盤, 差值], [量])；中間漏的補上一根收盤、量 0"""
    s = WT.pack(rows, t0, size, night)
    if not s:
        return None
    q = {(r[0] - t0) // 300: r[5] for r in rows if t0 <= r[0] < t0 + size * 300}
    return s, [int(q.get(i) or 0) for i in range(len(s[3]) // 4)]


def month(m: str, now: Optional[datetime] = None) -> dict:
    """某個月已經收完盤的日子（白天＋當天晚上）→ {days: {日期: {s, v}}}；格式跟 watch_bt/ 一樣，多了成交量 v"""
    now = now or D.tw_now()
    return WT._keep(("practice", m), 600, lambda: {"ok": True, "m": m, "days": _month(m, now)})


def _month(m: str, now: datetime) -> dict:
    a = datetime.strptime(m + "-01", "%Y-%m-%d")
    z = (a + timedelta(days=32)).replace(day=1)
    t0, t1 = _at(a.strftime("%Y-%m-%d"), 8, 45), _at(z.strftime("%Y-%m-%d"), 8, 45)
    rows = [r for r in FD.load_bars5("TX", t0) if r[0] < t1 and r[4] is not None]
    out, d = {}, a
    while d < z:
        k = d.strftime("%Y-%m-%d")
        p = []
        for n, (hm, size, need) in enumerate((((8, 45), 60, 55), ((15, 0), 168, 150))):
            s0 = _at(k, *hm)
            if s0 + size * 300 > now.timestamp():
                continue
            q = _pack([r for r in rows if s0 <= r[0] < s0 + size * 300], s0, size, n)
            if q and len(q[1]) >= need and sum(1 for v in q[1] if v) >= need * 0.9:
                p.append(q)
        if p and not p[0][0][0]:                    # 白天那一盤要完整才收
            out[k] = {"s": [x[0] for x in p], "v": [x[1] for x in p]}
        d += timedelta(days=1)
    return out


def _bar(s: list, v: list) -> list:
    """一盤 → [開, 高, 低, 收, 量]"""
    px, f, hi, lo = s[2], s[3], -1e9, 1e9
    op = px + f[0]
    for i in range(0, len(f), 4):
        o = px + f[i]
        px = o + f[i + 3]
        hi, lo = max(hi, max(o, px) + f[i + 1]), min(lo, min(o, px) - f[i + 2])
    return [op, hi, lo, px, sum(v)]


def _join(night: Optional[list], day: list) -> list:
    """前一晚＋白天 → 日 K 的 [開, 高, 低, 收, 量]"""
    if not night:
        return day
    v = None if night[4] is None or day[4] is None else night[4] + day[4]
    return [night[0], max(night[1], day[1]), min(night[2], day[2]), day[3], v]


def _sum(m: str, now: datetime) -> dict:
    """這個月每天的 [白天, 當天晚上（沒有＝None）]；過完的月份只算一次，這個月和上個月 10 分鐘一次（月底那晚要到隔月才收盤）"""
    q = _vol.get(m)
    if q is None:
        q = WT._keep(("practice-sum", m), 600, lambda: {d: [_bar(e["s"][0], e["v"][0]), _bar(e["s"][1], e["v"][1]) if len(e["s"]) == 2 else None] for d, e in _month(m, now).items()})
        if (now - timedelta(days=40)).strftime("%Y-%m") >= m:
            _vol[m] = q
    return q


def index(now: Optional[datetime] = None) -> dict:
    """成績＋哪些日子有成交量（白天和前一晚都要有）＋存檔（practice-daily.json）以後的日 K：
    5 分 K 合得出來就用合的，前一晚或白天不完整的用期交所日 K（fut_daily）補，日 K 才不會斷"""
    now = now or D.tw_now()
    vol, daily, last = [], [], WT.bt_last()
    try:
        m, end, q = FIRST[:7], now.strftime("%Y-%m"), {}
        while m <= end:
            q.update(_sum(m, now))
            m = (datetime.strptime(m + "-01", "%Y-%m-%d") + timedelta(days=32)).strftime("%Y-%m")
        fd: dict = {}
        with D.db() as c:
            for r in c.execute("SELECT date,sess,o,h,l,c,v FROM fut_daily WHERE date>? ORDER BY date", (last,)):
                if r["c"]:
                    fd.setdefault(str(r["date"])[:10], {})[r["sess"]] = [round(r[k]) if r[k] else None for k in "ohlcv"]
        ks = sorted(set(q) | {x for x, e in fd.items() if "day" in e})      # 有開盤的日子：5 分 K 不完整被丟掉的（例如整天鎖死）也要算，隔天才不會接到更早那晚
        pre = dict(zip(ks[1:], ks))
        vol = [d for d in ks[1:] if d in q and pre[d] in q and q[pre[d]][1]]
        full = set(vol)
        for d in (x for x in ks if x > last):
            if d in full:
                daily.append([d, *_join(q[pre[d]][1], q[d][0])])
            elif len(fd.get(d, {})) == 2 or (d in fd and d not in q):
                daily.append([d, *_join(fd[d].get("night"), fd[d]["day"])])
            else:
                daily.append([d, *q[d][0]])
    except Exception as e:     # noqa: BLE001
        FD.log.warning(f"[practice] 有成交量的日子讀不到：{e}")
    return {"ok": True, "runs": runs(), "vol": vol, "last": last, "daily": daily}
