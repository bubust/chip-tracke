"""B261 台指期學習程式：盯盤 → 當場記下要不要做 → 收盤對答案 → 題目加進考題庫 → 重學（規則和判定方式寫死在 PLAN-B261.md）。只記錄、不通知。
眼睛＝learncore.py（特徵，研究和網站同一支）；腦袋＝learnbrain.py（學習法）；考題庫＝learn_seed.npz（2020-06 起）＋資料表 learn_pt（上線後每天自己加）。
白天每 15 分鐘（08:50～12:35）、晚上每 30 分鐘（15:05～01:35）看一次；一次只抱一筆、一個時段最多兩筆、不留倉。"""
from __future__ import annotations

import json
import logging
import threading
import time
from bisect import bisect_right
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

import numpy as np

from . import data as D, futdata as FD, learncore as LC
from .bigday import _at, _need_ref, _rows, atr_after, fill, is_settle
from .futlog import NOW, _days, base_close, by_day, roll_factor, solid
from .futlog3 import true_close
from .learnsay import say

log = logging.getLogger(__name__)
START = "2026-12-28"                       # 這天起才算上線後的成績
MULTI = 2                                  # 一個時段最多幾筆
SEED = Path(__file__).parent / "learn_seed.npz"
T0, SIZE = ((8, 45), (15, 0)), (60, 168)
DDL = ("CREATE TABLE IF NOT EXISTS learn_pt (day TEXT, night INTEGER, k INTEGER, a REAL, x BLOB, r BLOB, b BLOB, created TEXT, PRIMARY KEY (day, night, k))",
       "CREATE TABLE IF NOT EXISTS learn_rec (who TEXT, day TEXT, night INTEGER, k INTEGER, side INTEGER, ex INTEGER, a REAL, why0 TEXT, cw REAL, ca REAL, e REAL, tp REAL, sl REAL, t0 INTEGER, end_ts INTEGER, "
       "x REAL, r REAL, why INTEGER, xt INTEGER, created TEXT, PRIMARY KEY (who, day, night, k))",
       "CREATE TABLE IF NOT EXISTS learn_state (who TEXT PRIMARY KEY, upto TEXT, made TEXT, blob BLOB)",
       "CREATE TABLE IF NOT EXISTS learn_note (who TEXT, upto TEXT, made TEXT, n INTEGER, top TEXT, PRIMARY KEY (who, upto))")
_lock = threading.Lock()


def init():
    with D.db() as c:
        for s in DDL:
            c.execute(s)


# ── 連續 5 分 K：一個時段一個時段接起來（漏的那根用前一根收盤補，跟研究同一套）──────────────
def grid(bars: list, tb: list, t0: int, n: int) -> Optional[tuple]:
    """t0 起 n 根 → (o, h, l, c 各 n 個, 真的有幾根, 有資料的最後一根)；第一根不在回 None"""
    q = bars[bisect_right(tb, t0 - 1):bisect_right(tb, t0 + n * 300 - 1)]
    if not q or q[0][0] != t0:
        return None
    M, last, j = np.empty((n, 4)), q[0], 0
    for b in q:
        i = (b[0] - t0) // 300
        M[j:i] = last[4]
        M[i], last, j = b[1:5], b, i + 1
    M[j:] = last[4]
    return M, len(q), j - 1


def series(now: datetime, bars: list, days: list, back: int = 16, live_ref=None) -> dict:
    """→ learncore 要的 C（ts o h l c A pc sid k night）＋ days（每個時段的日期）、done（每個時段走完沒）、gap（漏幾根）。bars＝已經收完的 5 分 K；days＝補好的日資料"""
    ts, today = int(now.timestamp()), now.strftime("%Y-%m-%d")
    tb = [b[0] for b in bars]
    ds, B = [x["date"] for x in days], by_day(bars)
    by = {d: list(v.values()) for d, v in B.items()}
    if today > ds[-1] and today in B:
        ds.append(today)                                                       # 今天日盤還沒收完
    bars = true_close(bars, tb, days)
    C: dict = {k: [] for k in ("ts", "o", "h", "l", "c", "A", "pc", "sid", "k", "night")}
    out, done, gap = [], [], []
    for i in range(max(15, len(ds) - back), len(ds)):
        d, st = ds[i], is_settle(ds[i], ds[max(0, i - 25):i])
        for night in (0, 1):
            if night and i >= len(days):
                continue
            a = atr_after(days, i if night else i - 1) if solid(days, i if night else i - 1) else None
            pc = (B[d][295][4] if st and 295 in B.get(d, {}) else days[i]["c"]) if night else base_close(days, i - 1, d, B, days[i] if i < len(days) else None, live_ref if d == today else None)
            t0 = _at(d, *T0[night])
            g = grid(bars, tb, t0, SIZE[night]) if a and pc else None
            if not g:
                continue
            m = 57 if st and not night else SIZE[night]                        # 結算日白天做到 13:25 那根
            end = ts >= t0 + m * 300 + 60
            n = m if end else min(m, (ts - t0) // 300, g[2] + 1)               # 還在走：只到最後一根收完的
            if n < 1 or end and g[1] <= .8 * SIZE[night]:
                continue
            for q, v in zip("ohlc", g[0][:n].T):
                C[q].append(v)
            for q, v in (("ts", t0 + np.arange(n) * 300), ("A", np.full(n, a)), ("pc", np.full(n, float(pc))), ("sid", np.full(n, len(out))), ("k", np.arange(n)), ("night", np.full(n, night))):
                C[q].append(v)
            out.append((d, night))
            done.append(bool(end))
            gap.append(int(max(0, g[2] + 1 - g[1])))
        f = roll_factor(days, i, by[d]) if st and i < len(days) else None      # 結算日 13:30 換成新月份：之前的價一起乘上去接平（研究的 K 棒就是這樣）
        if f:
            for q in ("o", "h", "l", "c", "pc"):
                C[q] = [v if (out[int(s[0])][0], out[int(s[0])][1]) == (d, 1) else v * f for v, s in zip(C[q], C["sid"])]
    return {**{k: np.concatenate(v) if v else np.zeros(0) for k, v in C.items()}, "days": out, "done": done, "gap": gap}


def us_ctx(days: list) -> dict:
    """每個日期早上就知道的美股：嚴格早於那天的最後一個收盤（跟研究 bank61.us 同一套）"""
    y = {}
    for s in ("VIX", "GSPC", "SOX", "IXIC"):
        r = _rows("SELECT date,c FROM idx_daily WHERE sym=? AND c>0 ORDER BY date DESC LIMIT 120", (s,))[::-1]
        y[s] = ([x["date"] for x in r], [x["c"] for x in r])

    def at(s, d, f):
        ds, c = y[s]
        i = bisect_right(ds, (date.fromisoformat(d) - timedelta(days=1)).isoformat())
        return f(c[:i]) if i >= 6 else float("nan")
    chg = lambda c: c[-1] / c[-2] - 1                                         # noqa: E731
    Q = {"vix": ("VIX", lambda c: c[-1]), "vixd": ("VIX", chg), "spx5": ("GSPC", lambda c: c[-1] / (sum(c[-5:]) / 5) - 1), "spxd": ("GSPC", chg), "spx5d": ("GSPC", lambda c: c[-1] / c[-6] - 1), "soxd": ("SOX", chg), "ndxd": ("IXIC", chg)}
    out = {k: np.array([at(s, d, f) for d in days]) for k, (s, f) in Q.items()}
    out["dow"] = np.array([date.fromisoformat(d).weekday() for d in days], float)
    return out


# ── 考題庫 ───────────────────────────────────────────────────────────────────
def points(C: dict, sids=None) -> np.ndarray:
    """C 裡每個「要看一次盤」的位置（剛收完那根）；進場＝下一根"""
    k, ng = C["k"].astype(int) + 1, C["night"].astype(int)
    m = np.where(ng == 1, np.isin(k, LC.KN), np.isin(k, LC.KD))
    return np.where(m & (np.isin(C["sid"].astype(int), sids) if sids is not None else True))[0]


def look(C: dict, t: np.ndarray) -> np.ndarray:
    """→ 特徵表（列＝t，欄順序＝brain().cols）"""
    d = [C["days"][int(s)][0] for s in C["sid"][t]]
    u = sorted(set(d))
    cx = us_ctx(u)
    ix = [u.index(x) for x in d]
    F = LC.features(C, t, {k: v[ix] for k, v in cx.items()})
    return np.column_stack([np.asarray(v, float) for v in F.values()]).astype(np.float32)


def names() -> list:
    n = 2
    z = {k: np.zeros(n) for k in ("sid", "k", "night")}
    z["k"] = np.arange(n)
    return list(LC.features({**z, **{q: np.ones(n) for q in ("o", "h", "l", "c", "A", "pc")}}, np.array([0]), {q: np.zeros(1) for q in ("vix", "vixd", "spx5", "spxd", "spx5d", "soxd", "ndxd", "dow")}))


def answers(C: dict, t: np.ndarray) -> tuple:
    """每個進場點 × 多空 × 四種出場的結果 → R、B（做法跟研究 bank61.sim 一樣）"""
    sid = C["sid"].astype(int)
    R, B = np.empty((len(t), 2, len(LC.EXITS)), np.float32), np.empty((len(t), 2, len(LC.EXITS)), np.int16)
    for z, i in enumerate(t):
        end = min(int(i - C["k"][i]) + LC.LAST[int(C["night"][i])], int(np.searchsorted(sid, sid[i], side="right")) - 1)
        q = [C[v][i + 1:end + 1] for v in "ohlc"]
        for s in (0, 1):
            for e in range(len(LC.EXITS)):
                R[z, s, e], B[z, s, e], _ = LC.outcome(*q, len(q[0]) - 1, 1 - 2 * s, float(C["A"][i]), e)
    return R, B


def file_away(C: dict, now: datetime) -> int:
    """走完的時段：補上每個進場點的答案（漏 K 棒的白天先等期交所逐筆檔補齊）"""
    have = {(r["day"], r["night"]) for r in _rows("SELECT day,night,MIN(r IS NOT NULL) ok FROM learn_pt GROUP BY day,night HAVING ok=1")}
    lo, n = seed_last(), 0
    for s, (d, night) in enumerate(C["days"]):
        if not C["done"][s] or (d, night) in have or (d, night) <= lo or s < 6:   # 前面幾個時段拿來暖身，特徵還不準
            continue
        if not night and C["gap"][s] and (now.date() - date.fromisoformat(d)).days <= 10 and FD.day_gap(d):
            continue
        t = points(C, [s])
        t = t[C["k"][t] + 9 <= C["k"][np.searchsorted(C["sid"], s, side="right") - 1]]
        X, (R, B) = look(C, t), answers(C, t)
        with D.db() as c:
            c.executemany("INSERT INTO learn_pt(day,night,k,a,x,r,b,created) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(day,night,k) DO UPDATE SET r=excluded.r,b=excluded.b",
                          [(d, night, int(C["k"][i]) + 1, float(C["A"][i]), X[z].tobytes(), R[z].tobytes(), B[z].tobytes(), now.strftime("%Y-%m-%d %H:%M:%S")) for z, i in enumerate(t)])
        n += 1
    return n


def seed() -> dict:
    with np.load(SEED, allow_pickle=False) as z:
        return {k: z[k] for k in z.files}


def seed_last() -> tuple:
    global _SEED_LAST
    if _SEED_LAST is None:
        try:
            with np.load(SEED, allow_pickle=False) as z:
                d, n = z["day"], z["night"]
                v = str(int(d[-1]))
                _SEED_LAST = (f"{v[:4]}-{v[4:6]}-{v[6:]}", int(n[-1]))
        except OSError:
            _SEED_LAST = ("", 0)
    return _SEED_LAST


_SEED_LAST = None


def bank() -> dict:
    """起始考題庫＋上線後自己加的"""
    T = seed()
    T["X"] = T["X"].astype(np.float32)
    f, e = T["X"].shape[1], len(LC.EXITS)
    rows = [r for r in _rows("SELECT * FROM learn_pt WHERE r IS NOT NULL ORDER BY day,night,k") if (r["day"], r["night"]) > seed_last() and len(r["x"]) == 4 * f]
    if not rows:
        return T
    ss, sid = {}, []
    for r in rows:
        sid.append(ss.setdefault((r["day"], r["night"]), int(T["sid"][-1]) + 1 + len(ss)))
    new = {"X": np.stack([np.frombuffer(r["x"], np.float32) for r in rows]), "R": np.stack([np.frombuffer(r["r"], np.float32).reshape(2, e) for r in rows]), "B": np.stack([np.frombuffer(r["b"], np.int16).reshape(2, e) for r in rows]),
           "sid": np.array(sid, np.int32), "day": np.array([int(r["day"].replace("-", "")) for r in rows]), "night": np.array([r["night"] for r in rows], np.int8), "k": np.array([r["k"] for r in rows], np.int16), "A": np.array([r["a"] for r in rows], np.float32)}
    return {**{k: np.concatenate([T[k], v]) for k, v in new.items()}, "cols": T["cols"]}


# ── 盯盤 ─────────────────────────────────────────────────────────────────────
def session(now: datetime) -> Optional[tuple]:
    """現在是哪個時段 → (日期, 0 白天／1 晚上, 開盤後第幾根正在走)；沒開盤回 None"""
    for d, n in ((now.date(), 0), (now.date(), 1), (now.date() - timedelta(days=1), 1)):
        k = (int(now.timestamp()) - _at(d.isoformat(), *T0[n])) // 300
        if d.weekday() < 5 and 0 <= k < SIZE[n]:
            return d.isoformat(), n, int(k)
    return None


def due(now: datetime) -> bool:
    """這一刻有沒有事要做：有新的看盤點，或手上有單"""
    s = session(now)
    if not s:
        return False
    d, n, k = s
    if any(j <= k for j in (LC.KN if n else LC.KD)):
        m = _rows("SELECT MAX(k) m FROM learn_pt WHERE day=? AND night=?", (d, n))[0]["m"] or 0
        if any(m < j <= k for j in (LC.KN if n else LC.KD)):
            return True
    return bool(_rows("SELECT 1 FROM learn_rec WHERE x IS NULL LIMIT 1"))


def settle(C: dict, upto: Optional[int] = None):
    """手上的單走到哪了。upto＝只看到這個時段的第幾根（補記的時候一根一根走）"""
    at = {v: s for s, v in enumerate(C["days"])}
    sid = C["sid"].astype(int)
    for r in _rows("SELECT * FROM learn_rec WHERE x IS NULL"):
        s = at.get((r["day"], r["night"]))
        if s is None:
            continue
        a = int(np.searchsorted(sid, s))
        n = int(np.searchsorted(sid, s, side="right")) - a
        last = min(n - 1, LC.LAST[r["night"]])
        end = C["done"][s]
        if not end and upto is not None:
            last = min(last, upto)
        if last < r["k"] or not r["night"] and C["gap"][s] and FD.day_gap(r["day"]):      # 白天中間漏了 K 棒：等補齊再定結果
            continue
        q = [C[v][a + r["k"]:a + last + 1] for v in "ohlc"]
        got = walk(q, r["side"], r["e"], r["tp"], r["sl"], end or last == LC.LAST[r["night"]])
        if got:
            x, why, j = got
            with D.db() as c:
                c.execute("UPDATE learn_rec SET x=?,why=?,xt=?,r=? WHERE who=? AND day=? AND night=? AND k=? AND x IS NULL",
                          (x, why, int(C["ts"][a + r["k"] + j]), r["side"] * (x / r["e"] - 1) - LC.COST, r["who"], r["day"], r["night"], r["k"]))


def walk(q: list, side: int, e: float, tp: float, sl: float, closed: bool) -> Optional[tuple]:
    """→ (出場價, 0 時間到／1 停損／2 停利, 第幾根)；還沒結束回 None"""
    st, tg = e * (1 - side * sl), e * (1 + side * tp)
    for j, (o, h, l, _) in enumerate(zip(*q)):
        if (l <= st) if side > 0 else (h >= st):
            return (min if side > 0 else max)(st, float(o)) if j else st, 1, j
        if (h >= tg) if side > 0 else (l <= tg):
            return tg, 2, j
    return (float(q[3][-1]), 0, len(q[3]) - 1) if closed and len(q[3]) else None


def spot(now: datetime, C: dict, full: dict, brains: list) -> int:
    """這個時段還沒看過的點：算特徵、問每個學習法、要做就記一筆。full＝{時間: 5 分 K，含還沒收完的那根}"""
    if not C["days"] or C["done"][-1]:
        return 0
    s, (d, night) = len(C["days"]) - 1, C["days"][-1]
    sid = C["sid"].astype(int)
    a = int(np.searchsorted(sid, s))
    m = len(sid) - a                                                           # 收完幾根
    seen = {r["k"] for r in _rows("SELECT k FROM learn_pt WHERE day=? AND night=?", (d, night))}
    st = is_settle(d, [x for x, n in C["days"][:s] if not n])
    size = 57 if st and not night else SIZE[night]
    todo = [k for k in (LC.KN if night else LC.KD) if k <= m and k not in seen and k + 8 < size]
    if not todo:
        return 0
    A = float(C["A"][a])
    X = look(C, np.array([a + k - 1 for k in todo]))
    n = 0
    for z, k in enumerate(todo):
        b = full.get(int(C["ts"][a]) + k * 300)
        if not b and k >= m:                                                   # 這一根還沒有第一筆成交：下一分鐘再看
            break
        e = float(b[1]) if b else float(C["c"][a + k - 1])
        settle(C, k - 1)
        x = {"X": X[z:z + 1], "sid": np.array([s]), "day": np.array([int(d.replace("-", ""))]), "night": np.array([night], np.int8), "k": np.array([k], np.int16), "A": np.array([A], np.float32)}
        for who, L in brains:
            old = _rows("SELECT k,x FROM learn_rec WHERE who=? AND day=? AND night=?", (who, d, night))
            if len(old) >= MULTI or any(r["x"] is None for r in old):
                continue
            g, ex = L.act({**x, "cols": L.cols})
            g, ex = int(np.asarray(g)[0]), int(np.broadcast_to(np.asarray(ex), 1)[0])
            if not g:
                continue
            tp, sl = (float(v) for v in LC.tpsl(A, ex))
            cw, ca = L.usual(night, k, 0 if g > 0 else 1, ex)
            rec = dict(who=who, day=d, night=night, k=k, side=g, ex=ex, a=A, why0="、".join(say(q, v) for q, v in L.reasons(x)), cw=cw, ca=ca, e=e, tp=tp, sl=sl, t0=int(C["ts"][a]) + k * 300, end_ts=int(C["ts"][a]) + (min(size - 1, LC.LAST[night]) + 1) * 300, created=now.strftime("%Y-%m-%d %H:%M:%S"))
            with D.db() as c:
                n += c.execute(f"INSERT OR IGNORE INTO learn_rec({','.join(rec)}) VALUES({','.join('?' * len(rec))})", tuple(rec.values())).rowcount
        with D.db() as c:
            c.execute("INSERT OR IGNORE INTO learn_pt(day,night,k,a,x,created) VALUES(?,?,?,?,?,?)", (d, night, k, A, X[z].tobytes(), now.strftime("%Y-%m-%d %H:%M:%S")))
    return n


def roll_ref(now: datetime) -> Optional[float]:
    """昨天結算、今天換新月份：白天要用報價帶的新月份昨日結算價當「昨收」，沒有就整個白天都看不了盤（B263 補；別的日子不問）"""
    try:
        return (FD.fresh_quote("TX") or {}).get("ref") if (8, 45) <= (now.hour, now.minute) <= (13, 50) and _need_ref(now) else None
    except Exception as e:     # noqa: BLE001
        log.info(f"[learn] 換月基準：{e}")
        return None


def tick(now: Optional[datetime] = None, live: Optional[list] = None, force: bool = False) -> int:
    """排程用：開盤中每 5 分鐘。沒有新的看盤點、手上也沒單就直接回去，不抓報價"""
    now = now or D.tw_now()
    init()
    from . import learnteam as TM                                              # B263 團隊的其他選手（規則寫死在 PLAN-B263.md），不影響這兩個
    from . import learncoach as CO                                             # B282 教練：聽大家喊單，決定要不要跟（只記錄）
    if not force and (not (due(now) or TM.due(now) or CO.due()) or len(_rows("SELECT who FROM learn_state")) < len(WHO)):      # 剛上線還沒學過：等開機後那次重工作學完
        return 0
    brains = load(now)
    if live is None:
        live = FD.live_bars("TX") if FD.in_session("TX", now) else []
    with _lock:
        bars = [b for b in FD.load_bars5("TX", int(now.timestamp()) - 45 * 86400) if b[4] is not None and b[0] + 300 <= now.timestamp()]
        days = _days(now, 130)
        if len(days) < 16 or not bars:
            return 0
        full = {b[0]: b for b in live}
        full.update((b[0], b) for b in bars)
        C = series(now, bars, fill(days, bars, now.timestamp()), live_ref=roll_ref(now))
        n = spot(now, C, full, brains) if session(now) else 0
        settle(C)
        if session(now):
            try:
                n += TM.step(now, C, full, brains)
            except Exception as e:     # noqa: BLE001 — 團隊那幾個出錯不能拖累原本兩個
                log.warning(f"[learn] 團隊盯盤：{e}")
        try:
            n += CO.step(now, C, full)
        except Exception as e:     # noqa: BLE001 — 教練出錯不能拖累其他人
            log.warning(f"[learn] 教練：{e}")
        file_away(C, now)
    return n


# ── 學習 ─────────────────────────────────────────────────────────────────────
WHO = ("tree", "line")                                                         # 上場的選手（2024～2026 考得好的排前面）
_mem: dict = {}


def load(now: Optional[datetime] = None) -> list:
    """→ [(名字, Brain)]；還沒學過的先學"""
    from .learnbrain import Brain
    rows = {r["who"]: r["made"] for r in _rows("SELECT who,made FROM learn_state")}
    new = [w for w in WHO if w not in rows]
    if new:
        study(now, new)
        rows = {r["who"]: r["made"] for r in _rows("SELECT who,made FROM learn_state")}
    for w in WHO:
        if _mem.get(w, (None,))[0] != rows[w]:
            _mem[w] = (rows[w], Brain(w).restore(_rows("SELECT blob FROM learn_state WHERE who=?", (w,))[0]["blob"]))
    return [(w, _mem[w][1]) for w in WHO]


def begin(now: datetime, every: str) -> str:
    """這一輪從哪一天算起：每週學的＝星期一、每月學的＝1 號（星期六 05:30 以後就看下星期一，那時可以先重學）"""
    d = (now + timedelta(days=7 - now.weekday()) if now.weekday() == 6 or now.weekday() == 5 and (now.hour, now.minute) >= (5, 30) else now).date()
    return (d.replace(day=1) if every == "M" else d - timedelta(days=d.weekday())).isoformat()


def stale(now: datetime) -> list:
    """誰該重學了：考題庫裡有這一輪以前、他還沒學過的時段"""
    from .learnbrain import KINDS
    init()
    up, out = {r["who"]: r["upto"] for r in _rows("SELECT who,upto FROM learn_state")}, []
    for w in WHO:
        m = _rows("SELECT MAX(day) d FROM learn_pt WHERE r IS NOT NULL AND day<?", (begin(now, KINDS[w].every),))[0]["d"]
        if w not in up or m and m > up[w]:
            out.append(w)
    return out


def study(now: Optional[datetime] = None, who=None) -> dict:
    """重學一次：只用這一輪以前走完的時段，這樣中途重開機學到的東西也一樣"""
    from .learnbrain import Brain, KINDS
    now = now or D.tw_now()
    init()
    t0, out = time.time(), {}
    B = bank()
    for w in who if who is not None else stale(now):
        m = int(np.searchsorted(B["day"], int(begin(now, KINDS[w].every).replace("-", ""))))
        T = {k: (v if k == "cols" else v[:m]) for k, v in B.items()}
        b = Brain(w).learn(T)
        u = str(b.upto)
        u, made = f"{u[:4]}-{u[4:6]}-{u[6:]}", now.strftime("%Y-%m-%d %H:%M:%S.%f")
        with D.db() as c:
            c.execute("INSERT OR REPLACE INTO learn_state(who,upto,made,blob) VALUES(?,?,?,?)", (w, u, made, b.dump()))
            c.execute("INSERT OR REPLACE INTO learn_note(who,upto,made,n,top) VALUES(?,?,?,?,?)", (w, u, made, m, json.dumps(likes(b), ensure_ascii=False)))
        out[w] = {"n": m, "upto": u}
    return {**out, "sec": round(time.time() - t0, 1)}


def likes(b, n: int = 3) -> dict:
    """它現在最看重什麼：哪些線索會讓它偏多（反過來就偏空）→ {白天: [...], 晚上: [...]}（白話）"""
    P, c, out = b.L.pull(), [str(x) for x in b.cols], {}
    for u, t in ((0, "白天"), (1, "晚上")):
        q = [int(i) for i in np.argsort(-np.abs(P[u])) if P[u][i] and c[i] not in ("晚上", "幾點")]
        out[t] = [say(c[i], P[u][i]) for i in q[:n]]
    return out


# ── 成績單：每天看都不會騙自己的檢定（審查定的，模擬在 research/b261/rv_gate.py）─────────
LAMS, NMIN = (.1, .25, .5), 150


def grade(xw: list, xp: list, K: int = 1) -> dict:
    """xw＝每筆「贏不贏 − 同時間隨便做的勝率」、xp＝每筆多賺的點數 ÷ 1000（夾在 ±1）。
    升級＝勝率、點數兩個證據都 ≥ 20K 倍而且滿 150 筆；該停＝任何一個反過來的證據 ≥ 20K 倍；升降以後從頭累積。沒用的時候一輩子誤升的機會 ≤ 1/(20K)"""
    lam, thr = np.array(LAMS), np.log(20 * K)
    L, n, s = np.zeros((4, 3)), 0, "trial"
    ev = lambda: np.logaddexp.reduce(L, 1) - np.log(len(lam))                  # noqa: E731
    for w, p in zip(xw, xp):
        v = np.array([w, min(1., max(-1., p)), -w, -min(1., max(-1., p))])
        L += np.log1p(lam * v[:, None])
        n += 1
        e = ev()
        if e[2:].max() >= thr and s != "bad":
            L, n, s = np.zeros((4, 3)), 0, "bad"
        elif e[:2].min() >= thr and n >= NMIN and s != "good":
            L, n, s = np.zeros((4, 3)), 0, "good"
    return {"s": s, "left": max(0, NMIN - n) if s != "good" else 0}


# ── 給網頁 ───────────────────────────────────────────────────────────────────
def _trade(r: dict, px: Optional[float] = None) -> dict:
    s, v = r["side"], r["r"]
    if v is None and px is not None:
        v = s * (px / r["e"] - 1) - LC.COST
    t = FD.tw_dt(r["t0"])
    return {"date": r["day"], "at": t.strftime("%m/%d %H:%M"), "side": s, "e": round(r["e"]), "stop": round(r["e"] * (1 - s * r["sl"])), "target": round(r["e"] * (1 + s * r["tp"])), "x": None if r["x"] is None else round(r["x"]), "why": r["why"],
            "t": None if r["xt"] is None else FD.tw_dt(r["xt"] + 300).strftime("%m/%d %H:%M"), "end": FD.tw_dt(r["end_ts"]).strftime("%H:%M"), "pts": None if v is None else round(v * r["e"]), "because": r["why0"],
            "late": r["created"][:16] > FD.tw_dt(r["t0"] + 1800).strftime("%Y-%m-%d %H:%M")}


def record(rows: list) -> dict:
    v = [r for r in rows if r["day"] >= START and r["r"] is not None]
    if not v:
        return {"n": 0}
    p = [r["r"] * r["e"] for r in v]
    return {"n": len(v), "win": round(sum(x > 0 for x in p) / len(v), 3), "cw": round(sum(r["cw"] for r in v) / len(v), 3), "pts": round(sum(p) / len(v)), "ca": round(sum(r["ca"] * r["e"] for r in v) / len(v)), "sum": round(sum(p))}


def next_look(now: datetime) -> str:
    """下一次看盤的時間（不管國定假日）"""
    for i in range(-1, 5):
        d = now.date() + timedelta(days=i)
        if d.weekday() < 5:
            for n in (0, 1):
                for k in (LC.KN if n else LC.KD):
                    t = _at(d.isoformat(), *T0[n]) + int(k) * 300
                    if t > now.timestamp():
                        return FD.tw_dt(t).strftime("%Y-%m-%d %H:%M")
    return ""


def last_look(brains: list) -> Optional[dict]:
    """最近一次看盤：什麼時候、每個選手偏多還偏空、夠不夠好"""
    r = _rows("SELECT * FROM learn_pt ORDER BY day DESC,night DESC,k DESC LIMIT 1")
    if not r or r[0]["day"] < START:
        return None
    r, out = r[0], {}
    x = {"X": np.frombuffer(r["x"], np.float32)[None], "night": np.array([r["night"]], np.int8), "k": np.array([r["k"]], np.int16)}
    for w, b in brains:
        p = b.L.scores(x)[0]
        out[w] = {"side": 1 if p[0] >= p[1] else -1, "go": bool(p.max() > 0)}
    return {"at": FD.tw_dt(_at(r["day"], *T0[r["night"]]) + r["k"] * 300).strftime("%Y-%m-%d %H:%M"), "by": out}


def block(now: Optional[datetime] = None) -> dict:
    from .learnbrain import KINDS
    now = now or D.tw_now()
    init()
    if any(w not in {r["who"] for r in _rows("SELECT who FROM learn_state")} for w in WHO):
        return {"ok": False, "note": "還在讀過去的考題，等一下再來看"}
    brains = load(now)
    bars = FD.load_bars5("TX", int(now.timestamp()) - 5 * 86400)
    px = bars[-1][4] if bars else None
    try:
        bt = json.loads((Path(__file__).parent / "learn_bt.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        bt = {}
    seen = _rows("SELECT COUNT(*) n, COUNT(DISTINCT day||night) s FROM learn_pt WHERE day>=?", (START,))[0]
    out = {"ok": True, "start": START, "today": now.strftime("%Y-%m-%d"), "bt": bt, "next": next_look(now), "look": last_look(brains), "seen": seen["n"], "who": []}
    for w, _ in brains:
        rows = _rows("SELECT * FROM learn_rec WHERE who=? AND day>=? ORDER BY t0 DESC", (w, START))
        done = [r for r in rows if r["r"] is not None]
        act = next((r for r in rows if r["r"] is None and now.timestamp() <= r["end_ts"] + 900), None)
        note = _rows("SELECT upto,made,n,top FROM learn_note WHERE who=? ORDER BY upto DESC LIMIT 2", (w,))
        v = done[::-1]
        out["who"].append({"key": w, "name": KINDS[w].name, "every": KINDS[w].every, "now": _trade(act, px) if act else None, "log": [_trade(r) for r in done[:12]], "wait": sum(r["r"] is None and r is not act for r in rows), "rec": record(rows),
                           "grade": grade([(r["r"] > 0) - r["cw"] for r in v], [(r["r"] - r["ca"]) * NOW / 1000 for r in v], len(WHO)), "learn": [{"upto": r["upto"], "made": r["made"][:16], "n": r["n"], "top": json.loads(r["top"])} for r in note]})
    try:
        from . import learncoach as CO                                         # B282 教練
        out["coach"] = CO.block(now, px)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[learn] 教練：{e}")
    from . import futlog as FL                                                 # 跟現有的六種單排在一起比（只看上線後）
    FL.init()
    fl = _rows("SELECT * FROM futlog_rec WHERE date>=?", (FL.START,))
    out["board"] = [{"key": k, **FL.record([r for r in fl if r["kind"] == k])} for k in sorted({r["kind"] for r in fl})]
    return out


_cache = {"t": 0.0, "data": None}


def cached(ttl: float = 110) -> dict:
    """網頁用：約兩分鐘最多算一次；只讀，盯盤和學習都在排程裡做"""
    if _cache["data"] is not None and time.time() - _cache["t"] < ttl:
        return _cache["data"]
    try:
        d = block()
    except Exception as e:     # noqa: BLE001
        log.warning(f"[learn] {e}")
        return _cache["data"] or {"ok": False, "note": "記錄暫時讀不到"}
    _cache.update(t=time.time(), data=d)
    return d
