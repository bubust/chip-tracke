"""B253／B254／B258 台指期六種單，只記錄、不當進場單（規則和判定方式寫死在 PLAN-B253.md、PLAN-B254.md、PLAN-B258.md，上線後不改；B258 三種在 futlog3.py）

move 白天單（當沖、不留倉，B254）：10:30～12:30 離昨收第一次超過平常同一時間的 1.5 倍 → 下一根順著做，停利四分之一天份（200～500 點）、停損半天份（100～1,000 點），13:40 前出。
night 晚上單（當沖、不留倉）：星期一～四、一天份 ≥ 800 點 → 15:00 做多，停利半天份（夾 200～500 點）、停損兩倍，凌晨 5 點前出。
fear 恐慌單（最多抱 3 個交易日）：前一天恐慌分數前 20% → 08:45 做多，停利一樣、停損一天份。
恐慌分數＝期貨比現貨便宜多少、賣權比買權貴多少、賣權未平倉比，跟過去 250 天比的排名（研究：research/b250/rules50.py score、research/b249/opt49.py）。
點數一律是「38,306 點時」的比例。日 K、一天份、結算日沿用 bigday.py。"""
from __future__ import annotations

import json
import logging
import math
import threading
import time
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from . import data as D, futdata as FD
from .bigday import _at, _need_ref, _rows, atr_after, daily, fill, is_settle, near, prev_close, third_wed

log = logging.getLogger(__name__)
START = "2026-12-28"                       # 這天起的都算上線後的成績；之前的是回算
NOW, COST = 38306.0, .0002
LO, HI, BIG = 200 / NOW, 500 / NOW, 800 / NOW
CUT = .8                                   # 恐慌分數前 20%
BACK = 40
SLOTS = range(105, 230, 5)                 # 白天單看的時間：10:30～12:30 每根 5 分 K（離 08:45 幾分鐘）
MOVE, USUAL, ENOUGH = 1.5, 14, 12          # 超過平常幾倍、平常＝過去幾天、至少要有幾天的資料
HERE = Path(__file__).parent
DDL = ("CREATE TABLE IF NOT EXISTS futlog_rec (kind TEXT, date TEXT, side INTEGER, note TEXT, atr REAL, score REAL, e REAL, tp REAL, sl REAL, t0 INTEGER, end_ts INTEGER, "
       "x REAL, r REAL, why INTEGER, xt INTEGER, created TEXT, PRIMARY KEY (kind, date))",
       "CREATE TABLE IF NOT EXISTS fear_in (date TEXT PRIMARY KEY, fut REAL, tw REAL, settle INTEGER, skew REAL, pcr REAL)")
_lock = threading.Lock()
_cache: dict = {"t": 0.0, "data": None}


@lru_cache(maxsize=1)
def stats() -> dict:
    try:
        return json.loads((HERE / "futlog_bt.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ── 恐慌分數（純函式，跟研究同一套算法）──────────────────────────────────────
def _iv(p: float, F: float, K: float, T: float, cp: int) -> float:
    """Black-76、利率當 0，二分法"""
    N = lambda x: .5 * (1 + math.erf(x / 2 ** .5))                             # noqa: E731
    lo, hi = .01, 3.
    if p <= max(cp * (F - K), 0) + 1e-6 or T <= 0:
        return math.nan
    for _ in range(50):
        m = (lo + hi) / 2
        d1 = (math.log(F / K) + m * m * T / 2) / (m * T ** .5)
        v = cp * (F * N(cp * d1) - K * N(cp * (d1 - m * T ** .5)))
        lo, hi = (m, hi) if v < p else (lo, m)
    return (lo + hi) / 2


def option_day(df: pd.DataFrame, day: str) -> Optional[dict]:
    """FinMind TaiwanOptionDaily 一天 → {skew 賣權比買權貴多少, pcr 賣權未平倉÷買權未平倉}；資料不夠回 None"""
    if df is None or df.empty:
        return None
    q = df[(df["date"].astype(str).str[:10] == day) & (df["trading_session"] == "position")]
    if q.empty:
        return None
    s = pd.to_numeric(q["settlement_price"], errors="coerce").fillna(0)
    g = pd.DataFrame({"con": q["contract_date"].astype(str), "k": q["strike_price"].astype(float), "cp": np.where(q["call_put"] == "call", 1, -1),
                      "p": np.where(s > 0, s, pd.to_numeric(q["close"], errors="coerce")), "v": q["volume"].astype(float), "oi": q["open_interest"].astype(float)})
    g = g[(g.oi > 0) | (g.v > 0)].drop_duplicates(["con", "k", "cp"])
    if g.oi[g.cp > 0].sum() <= 0:                                              # 未平倉還沒公布
        return None
    d, res = date.fromisoformat(day), []
    for con, z in g[g.con.str.fullmatch(r"\d{6}")].groupby("con"):
        T = (date.fromisoformat(third_wed(f"{con[:4]}-{con[4:]}-01")) - d).days
        if not 7 <= T <= 75:
            continue
        C, P = z[z.cp > 0].set_index("k").p, z[z.cp < 0].set_index("k").p
        ks = C.index.intersection(P.index)
        if len(ks) < 4:
            continue
        x = C.loc[ks] - P.loc[ks]
        k0 = x.abs().idxmin()
        F, t = k0 + x.loc[k0], T / 365
        s0 = np.nanmean([_iv(C[k0], F, k0, t, 1), _iv(P[k0], F, k0, t, -1)])
        if not s0 > 0:
            continue
        w = s0 * t ** .5
        kp, kc = min(P.index, key=lambda k: abs(k - F * math.exp(-w))), min(C.index, key=lambda k: abs(k - F * math.exp(w)))
        res.append((T, (_iv(P[kp], F, kp, t, -1) - _iv(C[kc], F, kc, t, 1)) / s0))
    if not res:
        return None
    return {"skew": float(min(res)[1]), "pcr": float(g.oi[g.cp < 0].sum() / g.oi[g.cp > 0].sum())}


def scores(rows: list) -> dict:
    """fear_in 的列（舊→新）→ {日期: 0～1 或 None（結算日、資料不夠）}"""
    if not rows:
        return {}
    F = pd.DataFrame(rows).set_index("date").astype(float)
    rk = lambda x: x.rolling(250, min_periods=150).rank(pct=True)              # noqa: E731
    b = (F.fut / F.tw - 1).where(F.settle == 0)
    r = b - b.rolling(20, min_periods=10).median().shift()
    z = rk(((1 - rk(r)) + (rk(F["skew"]) + rk(F.pcr)) / 2) / 2)
    return {d: None if pd.isna(v) else float(v) for d, v in z.items()}


# ── 進出場（純函式）──────────────────────────────────────────────────────────
def goal(a: float) -> float:
    return min(max(.5 * a, LO), HI)


def walk(bars: list, e: float, tp: float, sl: float, closed: bool, side: int = 1) -> Optional[tuple]:
    """→ (出場價, 0 時間到／1 停損／2 停利, 出場那根的時間)；還沒結束回 None"""
    st, tg = e * (1 - side * sl), e * (1 + side * tp)
    for ts, o, h, l, *_ in bars:
        if (l <= st) if side > 0 else (h >= st):
            return (min if side > 0 else max)(st, o), 1, ts
        if (h >= tg) if side > 0 else (l <= tg):
            return (max if side > 0 else min)(tg, o), 2, ts
    return (bars[-1][4], 0, bars[-1][0]) if closed and bars else None


def _day(bars: list, d: str) -> list:
    return [b for b in bars if _at(d, 8, 45) <= b[0] < _at(d, 13, 45)]


def roll_factor(days: list, k: int, bars: list) -> Optional[float]:
    """days[k]＝結算日 → 新月份價 ÷ 舊月份價；新月份的資料還沒到回 None。舊月份 13:30 結算，之後還有 K 棒＝已經換成新月份（研究用的 5 分 K 就是這樣）"""
    p = days[k]
    q, y = ([b for b in _day(bars, p["date"]) if (b[0] < _at(p["date"], 13, 30)) == w] for w in (True, False))
    if q and len(y) >= 2:
        return y[0][1] / q[-1][4]
    nx = days[k + 1] if k + 1 < len(days) else None
    if not q or not nx:
        return None
    nm = near(nx["date"], [x["date"] for x in days[max(0, k - 25):k + 1]])
    v = p["c"] if p["con"] == nm else nx["ref"] if nx["con"] == nm else None
    return v / q[-1][4] if v else None


def fear_exit(rec: dict, days: list, bars: list, today: str, now_ts: float) -> Optional[dict]:
    """恐慌單走到哪裡了：→ 要更新的欄位（空的＝還沒結束）"""
    ds = [x["date"] for x in days]
    if rec["date"] in ds:
        ds = ds[ds.index(rec["date"]):]
    else:
        ds = [rec["date"]]
    if today > ds[-1] and _day(bars, today):
        ds.append(today)
    d3 = ds[2] if len(ds) >= 3 else None
    td = [x["date"] for x in days]
    st = next((d for d in ds[:3] if is_settle(d, [x for x in td if x < d][-25:])), None)       # 三天裡最多一個結算日
    end = _at(d3, 13, 30 if st == d3 else 45) if d3 else 10 ** 12
    q, g, cut, full = [b for b in bars if rec["t0"] <= b[0] < end], 1., None, True
    if st and st != d3 and any(b[0] >= _at(st, 13, 30) for b in q):            # 抱過結算日：之後的價除回舊月份
        cut = _at(st, 13, 30)
        g = roll_factor(days, td.index(st), bars) if st in td else None
        if not g:
            q, full = [b for b in q if b[0] < cut], False
        else:
            q = [(b[0], *(v / g for v in b[1:5])) if b[0] >= cut else b for b in q]
    closed = bool(d3) and full and now_ts > end + 60 and len(_day(bars, d3)) >= 40
    w = walk(q, rec["e"], rec["tp"], rec["sl"], closed)
    if not w:
        return {}
    ro = bool(cut) and full and w[2] >= cut
    return {"x": w[0] * (g if ro else 1.), "why": w[1], "xt": w[2], "r": w[0] / rec["e"] - 1 - COST * (1 + ro)}


def solid(days: list, k: int) -> bool:
    """算一天份的那 15 天中間沒有缺一大段（缺了就先不記，等資料補齊）；過年最長隔 12 天"""
    v = [date.fromisoformat(x["date"]) for x in days[max(0, k - 14):k + 1]]
    return all((b - a).days <= 12 for a, b in zip(v, v[1:]))


# ── 白天單 ───────────────────────────────────────────────────────────────────
def by_day(bars: list) -> dict:
    """日盤的 5 分 K 照日期分好：{日期: {離 08:45 幾分鐘: 那一根}}"""
    out: dict = {}
    for b in bars:
        n, s = divmod(b[0] + 28800, 86400)
        if 0 <= s // 60 - 525 < 300:
            out.setdefault(n, {})[s // 60 - 525] = b
    return {date.fromordinal(719163 + n).isoformat(): v for n, v in out.items()}


def base_close(days: list, k: int, d: str, B: dict, today: Optional[dict] = None, live_ref=None) -> Optional[float]:
    """第 k 天（d 的前一個交易日）日盤收盤，跟 d 同一個月份；昨天是結算日、新月份的價還沒到回 None"""
    p = days[k]
    tds = [x["date"] for x in days[max(0, k - 25):k + 1]]
    if is_settle(p["date"], tds[:-1]):
        nm = near(d, tds)
        if p["con"] != nm and not (today and today["ref"] and today["con"] == nm) and not (live_ref and abs(live_ref / p["c"] - 1) < .05):
            return None
    return prev_close(days, k, d, list(B.get(p["date"], {}).values()), today, live_ref)


def usual(days: list, k: int, B: dict) -> Optional[dict]:
    """到第 k 天為止 14 天，每個時間離昨收平均多遠 {時間: 比例}；資料不夠回 None"""
    if k < USUAL:
        return None
    rows = []
    for j in range(k - USUAL + 1, k + 1):
        g = B.get(days[j]["date"], {})
        pc = base_close(days, j - 1, days[j]["date"], B, days[j]) if 0 in g and len(g) > 48 else None
        if pc:
            rows.append([abs(g[max(m for m in g if m <= s)][4] / pc - 1) for s in SLOTS])
    return {s: sum(r[i] for r in rows) / len(rows) for i, s in enumerate(SLOTS)} if len(rows) >= ENOUGH else None


def signal(g: dict, u: dict, pc: float) -> Optional[tuple]:
    """g＝那天已經收完的 K 棒 → (哪一根, 方向, 是平常的幾倍)；還沒有回 None"""
    for s in SLOTS:
        m = g[s][4] / pc - 1 if s in g else 0.
        if abs(m) > MOVE * u[s]:
            return s, 1 if m > 0 else -1, abs(m) / u[s]
    return None


# ── 記錄 ─────────────────────────────────────────────────────────────────────
def init():
    with D.db() as c:
        for s in DDL:
            c.execute(s)


def update_inputs(now: Optional[datetime] = None, get=None) -> int:
    """恐慌分數要的每天資料：第一次用起始檔，之後每天補（選擇權用 FinMind）。回新增幾天"""
    now = now or D.tw_now()
    get = get or D._finmind
    init()
    if not _rows("SELECT 1 FROM fear_in LIMIT 1"):
        seed = json.loads((HERE / "fear_seed.json").read_text(encoding="utf-8"))
        with D.db() as c:
            c.executemany("INSERT OR IGNORE INTO fear_in VALUES(?,?,?,?,?,?)", seed)
    last = _rows("SELECT MAX(date) d FROM fear_in")[0]["d"]
    fut = {r["date"]: r["c"] for r in _rows("SELECT date,c FROM fut_daily WHERE sess='day' AND c>0 AND date>? ORDER BY date", ((date.fromisoformat(last) - timedelta(days=60)).isoformat(),))}
    tw = {r["date"]: r["c"] for r in _rows("SELECT date,c FROM idx_daily WHERE sym='TWII' AND date>?", (last,))}
    n = 0
    for d in sorted(x for x in fut if x > last)[:12]:
        if d not in tw:
            break                                                             # 一定要照順序補，不能跳過
        try:
            o = option_day(get("TaiwanOptionDaily", d, data_id="TXO", end_date=d), d)
        except Exception as e:     # noqa: BLE001
            D.mark("finmind_txo_daily", False, repr(e))
            break
        if not o:
            break
        D.mark("finmind_txo_daily", True)
        with D.db() as c:
            c.execute("INSERT OR IGNORE INTO fear_in VALUES(?,?,?,?,?,?)", (d, fut[d], tw[d], int(is_settle(d, [x for x in fut if x < d])), o["skew"], o["pcr"]))
        n += 1
    return n


def _add(kind: str, d: str, now: datetime, side: int, note: str = "", **k):
    k = {"kind": kind, "date": d, "side": side, "note": note, "created": now.strftime("%Y-%m-%d %H:%M:%S"), **k}
    with D.db() as c:
        c.execute(f"INSERT OR IGNORE INTO futlog_rec({','.join(k)}) VALUES({','.join('?' * len(k))})", tuple(k.values()))


def _put(kind: str, d: str, got: dict):
    if got:
        with D.db() as c:
            c.execute(f"UPDATE futlog_rec SET {','.join(k + '=?' for k in got)} WHERE kind=? AND date=? AND x IS NULL", (*got.values(), kind, d))


def _days(now: datetime, back: int) -> list:
    return daily(_rows("SELECT date,sess,contract,h,l,c,ref_close FROM fut_daily WHERE date>=? AND date<=? ORDER BY date", ((now - timedelta(days=back)).strftime("%Y-%m-%d"), now.strftime("%Y-%m-%d"))))


def lock_move(now: Optional[datetime] = None, live: Optional[list] = None, live_ref=None) -> int:
    """白天單：還沒記的補進去、還沒結束的補上出場。live_ref＝報價帶的昨日結算價（昨天是結算日才用）"""
    now = now or D.tw_now()
    ts, today = now.timestamp(), now.strftime("%Y-%m-%d")
    init()
    days = _days(now, 130)
    if len(days) < 16:
        return 0
    have = {r["date"] for r in _rows("SELECT date FROM futlog_rec WHERE kind='move'")}
    since = max((now - timedelta(days=16 if have else 75)).strftime("%Y-%m-%d"), days[14]["date"])
    bars = [b for b in FD.load_bars5("TX", _at(since, 0) - 45 * 86400) if b[4] is not None]    # 前面多拿 45 天算「平常」
    if not bars:
        return 0
    full = {b[0]: b for b in live or []}
    full.update((b[0], b) for b in bars)
    days = fill(days, bars, ts)
    B, A = by_day(bars), by_day([full[k] for k in sorted(full)])                                # 收完的；再加上還沒收完的那根
    ds = [x["date"] for x in days]
    if today > ds[-1] and now.weekday() < 5 and today in A:
        ds.append(today)
    n = 0
    for i in range(max(15, len(ds) - BACK), len(ds)):
        d, g = ds[i], B.get(ds[i], {})
        if d in have or d < max(since, min(have, default="")) or not solid(days, i - 1) or (date.fromisoformat(d) - date.fromisoformat(ds[i - 1])).days > 12:
            continue
        a, u = atr_after(days, i - 1), usual(days, i - 1, B)
        pc = base_close(days, i - 1, d, B, days[i] if i < len(days) else None, live_ref if d == today else None)
        if not (a and u and pc):
            continue
        q = signal(g, u, pc)
        if not q and max(g, default=0) < SLOTS[-1] or sum(s not in g for s in SLOTS if s <= (q[0] if q else SLOTS[-1])) > 2:
            continue                                                                            # 12:35 還沒到，或中間缺了好幾根：先不判斷
        if not q:
            _add("move", d, now, 0, "走得不夠大", atr=a)
            n += 1
            continue
        b = next((A[d][m] for m in sorted(A[d]) if q[0] < m <= q[0] + 15), None)
        if not b:
            continue
        st = is_settle(d, [x for x in ds[:i]][-25:])
        _add("move", d, now, q[1], atr=a, score=q[2], e=b[1], tp=min(max(.25 * a, LO), HI), sl=min(max(.5 * a, 100 / NOW), 1000 / NOW), t0=b[0], end_ts=_at(d, 13, 30 if st else 40))
        n += 1
    for r in _rows("SELECT * FROM futlog_rec WHERE kind='move' AND side<>0 AND x IS NULL"):
        if (now.date() - date.fromisoformat(r["date"])).days <= 40 and FD.day_gap(r["date"]):      # 中間有漏的 K 棒：等期交所逐筆檔補齊再定結果
            continue
        q = [b for b in bars if r["t0"] <= b[0] < r["end_ts"]]
        w = walk(q, r["e"], r["tp"], r["sl"], ts > r["end_ts"] + 60 and bool(q) and q[-1][0] >= r["end_ts"] - 900, r["side"])
        if w:
            _put("move", r["date"], {"x": w[0], "why": w[1], "xt": w[2], "r": r["side"] * (w[0] / r["e"] - 1) - COST})
    return n


def lock(now: Optional[datetime] = None, live: Optional[list] = None) -> int:
    """晚上單、恐慌單：還沒記的補進去、還沒結束的補上出場。live＝盤中抓到的 5 分 K（還沒收完的那根只拿開盤價）"""
    now = now or D.tw_now()
    ts, today = now.timestamp(), now.strftime("%Y-%m-%d")
    init()
    days = _days(now, 130)
    if len(days) < 16:
        return 0
    have = {(r["kind"], r["date"]) for r in _rows("SELECT kind,date FROM futlog_rec WHERE kind IN ('night','fear')")}
    since = max((now - timedelta(days=16 if have else 75)).strftime("%Y-%m-%d"), days[14]["date"])
    bars = [b for b in FD.load_bars5("TX", _at(since, 0)) if b[4] is not None]
    if not bars:
        return 0
    since = max(since, FD.tw_dt(bars[0][0]).strftime("%Y-%m-%d"))
    full = {b[0]: b for b in bars}
    for b in live or []:
        full.setdefault(b[0], b)
    allb = [full[k] for k in sorted(full)]
    days = fill(days, bars, ts)
    first = {k: min((d for kk, d in have if kk == k), default="") for k in ("night", "fear")}
    n = 0
    for i, x in list(enumerate(days))[-BACK:]:                                 # ① 晚上單
        d = x["date"]
        if ("night", d) in have or d < max(since, first["night"]) or date.fromisoformat(d).weekday() > 3:
            continue
        t0, a = _at(d, 15), atr_after(days, i)
        b = [b for b in allb if t0 <= b[0] <= t0 + 900]
        if not a or not b or not solid(days, i):
            continue
        g = goal(a)
        _add("night", d, now, int(a >= BIG), "" if a >= BIG else "波動太小", atr=a, e=b[0][1], tp=g, sl=2 * g, t0=b[0][0], end_ts=t0 + 14 * 3600)
        n += 1
    for r in _rows("SELECT * FROM futlog_rec WHERE kind='night' AND side=1 AND x IS NULL"):
        q = [b for b in bars if r["t0"] <= b[0] < r["end_ts"]]
        w = walk(q, r["e"], r["tp"], r["sl"], ts > r["end_ts"] + 60 and len(q) >= 134)
        if w:
            _put("night", r["date"], {"x": w[0], "why": w[1], "xt": w[2], "r": w[0] / r["e"] - 1 - COST})
    open_ = lambda: _rows("SELECT * FROM futlog_rec WHERE kind='fear' AND side=1 AND x IS NULL ORDER BY date")   # noqa: E731
    for r in open_():                                                          # ② 恐慌單：照日期順序，上一筆還抱著就不開新的
        _put("fear", r["date"], fear_exit(r, days, bars, today, ts))
    S = scores(_rows("SELECT * FROM fear_in ORDER BY date"))
    ds = [x["date"] for x in days]
    if today > ds[-1] and now.weekday() < 5 and _day(allb, today):
        ds.append(today)
    for i in range(max(15, len(ds) - BACK), len(ds)):
        d, p = ds[i], ds[i - 1]
        if ("fear", d) in have or d < max(since, first["fear"]):
            continue
        t0 = _at(d, 8, 45)
        b, a = [b for b in allb if t0 <= b[0] <= t0 + 900], atr_after(days, i - 1)
        if p not in S:
            if (now.date() - date.fromisoformat(d)).days <= 12:
                break                                                         # 前一天的分數還沒到，後面的也先不判斷
            _add("fear", d, now, 0, "缺資料")
            continue
        if not b or not a or not solid(days, i - 1):
            continue
        v, hold = S[p], _rows("SELECT 1 FROM futlog_rec WHERE kind='fear' AND side=1 AND (x IS NULL OR xt>=?) AND date<?", (t0, d))
        sig = v is not None and v > CUT
        g = goal(a)
        _add("fear", d, now, int(sig and not hold), "抱著上一筆" if sig and hold else "", atr=a, score=v, e=b[0][1], tp=g, sl=a, t0=b[0][0])
        n += 1
        for r in open_():
            _put("fear", r["date"], fear_exit(r, days, bars, today, ts))
    return n


def _live(now: datetime) -> tuple:
    """→ (盤中最新 5 分 K, 昨日結算價；昨天是結算日、而且正在看白天單的時間才問)"""
    if not FD.in_session("TX", now):
        return [], None
    try:
        ref = (FD.fresh_quote("TX") or {}).get("ref") if (10, 30) <= (now.hour, now.minute) <= (13, 50) and _need_ref(now) else None
    except Exception as e:     # noqa: BLE001
        log.info(f"[futlog] 換月基準：{e}")
        ref = None
    return FD.live_bars("TX"), ref


def tick(now: Optional[datetime] = None, inputs: bool = False) -> int:
    """排程用：開盤中先抓最新 5 分 K 再記；inputs＝順便補恐慌分數的資料"""
    now = now or D.tw_now()
    live, ref = _live(now)
    with _lock:
        init()
        if inputs or not _rows("SELECT 1 FROM fear_in LIMIT 1"):
            update_inputs(now)
        n = lock(now, live) + lock_move(now, live, ref)
        try:                                                                  # B258 三種單出錯不能拖累原本的
            from . import futlog3
            n += futlog3.lock(now, live)
            from . import futpair                                             # B273 用戶的兩張單：用上面剛記好的三種，所以排在後面
            n += futpair.lock(now, live)
        except Exception as e:     # noqa: BLE001
            log.warning(f"[futlog] 三種新單、兩張單：{e!r}")
    _cache["t"] = 0.0
    return n


def watch(now: Optional[datetime] = None) -> int:
    """10:36～12:41 每 5 分鐘：今天的白天單記過了就不再抓報價"""
    now = now or D.tw_now()
    init()
    if _rows("SELECT 1 FROM futlog_rec WHERE kind='move' AND date=?", (now.strftime("%Y-%m-%d"),)):
        return 0
    live, ref = _live(now)
    with _lock:
        n = lock_move(now, live, ref)
    if n:
        _cache["t"] = 0.0
    return n


# ── 給網頁 ───────────────────────────────────────────────────────────────────
def _trade(r: dict, px: Optional[float] = None) -> dict:
    s = r["side"]
    v = r["r"] if r["r"] is not None else None if px is None else s * (px / r["e"] - 1) - COST
    st = f"{r['date']} 08:59" if r["kind"] == "fear" else f"{r['date']} 15:30" if r["kind"] == "night" else FD.tw_dt(r["t0"] + (10800 if r["kind"] == "triple" else 1800)).strftime("%Y-%m-%d %H:%M")
    return {"date": r["date"], "side": s, "at": FD.tw_dt(r["t0"]).strftime("%H:%M"), "e": round(r["e"]), "stop": round(r["e"] * (1 - s * r["sl"])), "target": round(r["e"] * (1 + s * r["tp"])), "x": None if r["x"] is None else round(r["x"]), "why": r["why"],
            "t": None if r["xt"] is None else FD.tw_dt(r["xt"] + 300).strftime("%m/%d %H:%M"), "pts": None if v is None else round(v * r["e"]),
            "live": r["date"] >= START, "late": r["date"] >= START and r["created"][:16] > st}


def record(rows: list) -> dict:
    v = [_trade(r) for r in rows if r["date"] >= START and r["side"] and r["x"] is not None]
    return {"n": len(v), **({"win": round(sum(x["pts"] > 0 for x in v) / len(v), 3), "pts": round(sum(x["pts"] for x in v) / len(v)), "sum": sum(x["pts"] for x in v)} if v else {})}


def block(now: Optional[datetime] = None) -> dict:
    from . import futlog3, futpair
    now = now or D.tw_now()
    ts, today = now.timestamp(), now.strftime("%Y-%m-%d")
    init()
    rows = _rows("SELECT * FROM futlog_rec ORDER BY date DESC")
    if not rows:
        return {"ok": False, "note": "還沒有記錄（台指期資料下載完就開始）"}
    bars = FD.load_bars5("TX", int(ts) - 8 * 86400)
    px = bars[-1][4] if bars else None
    days = fill(_days(now, 60), bars, ts)
    out = {"ok": True, "start": START, "today": today, "bt": stats(), "pair": futpair.block(now, px)}
    for k in ("move", "night", "fear", *futlog3.KINDS):
        v = [r for r in rows if r["kind"] == k]
        s = [r for r in v if r["side"]]
        act = next((r for r in s if r["x"] is None and (k in ("night", "fear") or ts <= r["end_ts"] + 900)), None)      # 白天單收盤 15 分鐘後還沒結果＝在等漏的 K 棒，不算進行中
        done = [_trade(r) for r in s if r["x"] is not None]
        out[k] = {"now": _trade(act, px) if act else None, "last": done[0] if done else None, "log": done[:12], "rec": record(v)}
    out["move"]["wait"] = sum(r["kind"] == "move" and r["side"] != 0 and r["x"] is None and ts > r["end_ts"] + 900 for r in rows)
    out["move"]["today"] = next((r["side"] for r in rows if r["kind"] == "move" and r["date"] == today), None)
    mx = {k: max((r["date"] for r in rows if r["kind"] == k), default="") for k in futlog3.KINDS}
    for k, v in futlog3.ahead(now, days, bars, mx).items():
        out[k]["next"] = v
    a = atr_after(days, len(days) - 1) if days else None
    if a:                                                                      # 下一次（停利停損先用到目前為止的一天份估）
        c0, g = days[-1]["c"], goal(a)
        d = now.date() if now.hour < 15 else now.date() + timedelta(days=1)
        while d.weekday() > 3:
            d += timedelta(days=1)
        out["night"]["next"] = {"date": d.isoformat(), "go": a >= BIG, "one": round(a * NOW), "tp": round(c0 * g), "sl": round(c0 * g * 2)}
        d = now.date() + timedelta(days=int(out["move"]["today"] is not None or days[-1]["date"] >= today or (now.hour, now.minute) >= (12, 42)))
        while d.weekday() > 4:
            d += timedelta(days=1)
        u = usual(days, len(days) - 1, by_day(FD.load_bars5("TX", int(ts) - 45 * 86400)))
        out["move"]["next"] = {"date": d.isoformat(), "lo": round(c0 * MOVE * min(u.values())) if u else None, "hi": round(c0 * MOVE * max(u.values())) if u else None,
                               "tp": round(c0 * min(max(.25 * a, LO), HI)), "sl": round(c0 * min(max(.5 * a, 100 / NOW), 1000 / NOW))}
        S = scores(_rows("SELECT * FROM fear_in ORDER BY date"))
        if S:
            m = max(S)
            out["fear"]["next"] = {"from": m, "ready": m >= days[-1]["date"], "score": None if S[m] is None else round(S[m] * 100), "go": bool(S[m] and S[m] > CUT), "tp": round(c0 * g), "sl": round(c0 * a)}
    return out


def cached(ttl: float = 110) -> dict:
    """網頁用：約兩分鐘最多算一次；開盤中順便更新"""
    if _cache["data"] is not None and time.time() - _cache["t"] < ttl:
        return _cache["data"]
    now = D.tw_now()
    try:
        if FD.in_session("TX", now):
            tick(now)
        d = block(now)
        if not d["ok"] or not _rows("SELECT 1 FROM futlog_rec WHERE kind='triple' LIMIT 1") or not _rows("SELECT 1 FROM futpair_rec LIMIT 1"):      # 第一次上線：先把最近幾十天補算進來
            tick(now)
            d = block(now)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[futlog] {e}")
        return _cache["data"] or {"ok": False, "note": "記錄暫時讀不到"}
    _cache.update(t=time.time(), data=d)
    return d
