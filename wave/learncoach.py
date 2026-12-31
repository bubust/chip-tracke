"""B282 教練（用戶 12/30「上面的做法要都放進去程式裡面學習跟測試」）：八種台指期做法＋兩個學習腦袋每次喊單，教練看以前誰在什麼情況喊得準，決定要不要跟。
只記錄、不通知。2021-07～2023 練習過關、2024～2026 考試沒過（每筆 +7 點，跟隨便做分不出來），規則寫死在 PLAN-B282.md。
前半是純函式（研究 research/b282/coach82.py 的 K4 同一套，check_coach.py 逐筆對過）；後半接網站，跟著 learn.tick 走，自己一張表，不動別人的紀錄。
C＝連續 5 分 K（learn.series），一個時段一個時段算「到現在為止」，只看收完的 K 棒。"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np

from . import learncore as LC, learnteam as TM

log = logging.getLogger(__name__)
START = "2027-01-01"                                                           # 這天起才算上線後的成績
WHO = ("night", "tense", "triple", "fake", "shadow", "move", "bigday", "fear", "tree", "line")
NAME = {**TM.NAME, "fear": "恐慌單"}
NOW, OPEN = LC.NOW, 10 ** 6
T1, SHRINK, RIDGE, MULTI = 200 / NOW, 50, 30., 2                               # 第一張 200 點走；成績往 0 縮（當作先有 50 筆 0 分）；一個時段最多 2 筆
SEED = Path(__file__).parent / "coach_seed.npz"
PLAYERS = 8                                                                    # 一起盯盤的選手數（升級的標準跟著提高）


# ── 純函式 ───────────────────────────────────────────────────────────────────
def turns(C: dict) -> tuple:
    """→ (每根收完後大級的方向, [跌破前一個小低點, 漲過前一個小高點])"""
    A = np.nan_to_num(C["A"], nan=.012)
    d, P = LC.zz(C["h"], C["l"], C["c"], .1 * A)
    lo, hi = np.where(d > 0, P[:, 0], P[:, 1]), np.where(d > 0, P[:, 1], P[:, 0])
    return LC.zz(C["h"], C["l"], C["c"], .4 * A)[0], np.column_stack([C["c"] < lo, C["c"] > hi])


def two(q: list, sig, k: int, g: int, sl: float, last: int, closed: bool) -> Optional[dict]:
    """第 k 根開盤進兩張：第一張 200 點走、第二張守成本，反向訊號的下一根開盤出。q＝這個時段收完的 [o, h, l, c]
    → {r 平均一張（扣成本）, r1, r2, j 第幾根全部出完, why}；還沒走完回 None。同一根都碰到算停損"""
    o, h, l, c = q
    n = min(len(o) - 1, last)
    if k > n:
        return None
    p, k1 = o[k], -1
    fav = lambda t: (h[t] / p - 1) if g > 0 else (1 - l[t] / p)               # noqa: E731
    bad = lambda t: (1 - l[t] / p) if g > 0 else (h[t] / p - 1)               # noqa: E731
    out = lambda a, b, j, w: {"r": float((a + b) / 2 - LC.COST), "r1": float(a), "r2": float(b), "j": int(j), "why": w}      # noqa: E731
    for t in range(k, n + 1):
        if bad(t) >= sl:
            return out(-sl, -sl, t, 1)
        if fav(t) >= T1:
            k1 = t
            break
    end = closed or n == last
    if k1 < 0:
        r = g * (c[n] / p - 1)
        return out(r, r, n, 0) if end else None
    if g * (c[k1] / p - 1) <= 0:
        return out(T1, 0., k1, 2)
    for t in range(k1 + 1, n + 1):
        if sig[t - 1, 0 if g > 0 else 1]:
            return out(T1, g * (o[t] / p - 1), t, 3)
        if bad(t) >= 0:
            return out(T1, min(0., g * (o[t] / p - 1)), t, 2)
    return out(T1, g * (c[n] / p - 1), n, 4) if end else None


def calls(R: TM.Rules, s: int, brains: list, fear: Optional[float]) -> list:
    """第 s 個時段到現在，誰在第幾根喊多還是喊空 → [(第幾根, 誰, 方向)]。brains＝兩個學習腦袋已經記下的單"""
    night = R.C["days"][s][1]
    out = [(int(k), w, int(g)) for w, k, g, *_ in R.at(s)] + [(int(k), w, int(g)) for k, w, g in brains]
    if not night and (fear or 0) > .8:
        out.append((1, "fear", 1))
    return sorted(x for x in out if x[0] <= LC.LAST[night])


def facts(R: TM.Rules, s: int, sg: list, big, now_o: Optional[float] = None) -> tuple:
    """每一筆喊單當下看得到的 18 個線索 → (表, 有開盤價的那幾筆)。now_o＝還沒收完那根的開盤價"""
    C, (_, night), a = R.C, R.C["days"][s], R.a[s]
    q, m, last = R.q(s), int(R.b[s] - R.a[s]), LC.LAST[night]
    A = float(C["A"][a])
    tp, sl = (float(v) for v in LC.tpsl(A, 0))
    done = bool(R.C.get("done", [True] * (s + 1))[s])
    hold = [TM.end_of(q, k, g, tp, sl, min(last, m - 1) if done else last) for k, _, g in sg]
    F, ok = [], []
    for z, (k, w, g) in enumerate(sg):
        e = float(q[0][k]) if k < m else now_o if k == m else None
        ok.append(e is not None)
        near = [sg[y][2] == g for y in range(len(sg)) if y != z and (sg[y][0] == k or sg[y][0] < k <= hold[y])]
        F.append([float(w == x) for x in WHO] + [sum(near), len(near) - sum(near), A * 100, R.ctx["vix"][s] / 10, R.ctx["spx5"][s] * 100 * g, float(night), float(big[a + k - 1]) * g if a + k else 0., ((e or q[0][0]) / q[0][0] - 1) / A * g])
    return np.nan_to_num(np.array(F, float).reshape(len(sg), len(WHO) + 8)), ok


def past(H: dict, upto: Optional[int] = None) -> dict:
    """每個人以前跟了平均賺幾天份（往 0 縮）；upto＝只看前幾列"""
    w, y = H["w"][:upto], H["y"][:upto]
    return {x: float(y[w == i].sum() / (SHRINK + (w == i).sum())) for i, x in enumerate(WHO)}


def learn(H: dict, month: int) -> dict:
    """用這個月以前走完的喊單學一條直線：在這種情況跟這個人，平均賺幾天份"""
    m = H["day"] // 100 < month
    Z, y = np.column_stack([H["F"][m], H["pm"][m], np.ones(int(m.sum()))]).astype(float), H["y"][m].astype(float)
    mu, sd = Z.mean(0), Z.std(0) + 1e-9
    mu[-1], sd[-1] = 0, 1
    Z = np.clip((Z - mu) / sd, -4, 4)
    L = RIDGE * np.eye(Z.shape[1])
    L[-1, -1] = 0
    return {"mu": mu, "sd": sd, "b": np.linalg.solve(Z.T @ Z + L, Z.T @ y), "n": int(m.sum()), "upto": int(H["day"][m].max())}


def guess(M: dict, F, pm) -> np.ndarray:
    Z = np.column_stack([F, pm, np.ones(len(F))])
    return np.clip((Z - M["mu"]) / M["sd"], -4, 4) @ M["b"]


def follow(R: TM.Rules, s: int, sg: list, p, ok, sig) -> list:
    """照時間排：猜會賺才跟，同一根挑猜最高的，手上有單不加，一個時段最多 2 筆 → [{k, side, who, p, sl, res}]"""
    C, (_, night), a = R.C, R.C["days"][s], R.a[s]
    q, m, sl = R.q(s), int(R.b[s] - R.a[s]), float(LC.tpsl(float(C["A"][a]), 0)[1])
    done, out, free = bool(C.get("done", [True] * (s + 1))[s]), [], -1
    last = min(LC.LAST[night], m - 1) if done else LC.LAST[night]
    for z in sorted(range(len(sg)), key=lambda z: (sg[z][0], -p[z])):
        k, w, g = sg[z]
        if not ok[z] or not p[z] > 0 or k <= free or len(out) >= MULTI:
            continue
        x = two(q, sig[a:R.b[s]], k, g, sl, last, done)
        free = x["j"] if x else OPEN
        same = [NAME[sg[y][1]] for y in range(len(sg)) if y != z and sg[y][0] <= k and sg[y][2] == g]
        out.append({"k": k, "side": g, "who": w, "p": float(p[z]), "sl": sl, "res": x, "with": same})
    return out


# ── 接網站 ───────────────────────────────────────────────────────────────────
DDL = ("CREATE TABLE IF NOT EXISTS coach_sig (day TEXT, night INTEGER, k INTEGER, who TEXT, side INTEGER, f BLOB, pm REAL, y REAL, PRIMARY KEY (day, night, k, who))",
       "CREATE TABLE IF NOT EXISTS coach_seen (day TEXT, night INTEGER, PRIMARY KEY (day, night))",
       "CREATE TABLE IF NOT EXISTS coach_rec (day TEXT, night INTEGER, k INTEGER, side INTEGER, who TEXT, p REAL, why0 TEXT, cw REAL, ca REAL, e REAL, sl REAL, t0 INTEGER, end_ts INTEGER, "
       "r REAL, r1 REAL, r2 REAL, why INTEGER, xt INTEGER, created TEXT, PRIMARY KEY (day, night, k))")
_mem: dict = {}


def init():
    from . import data as D
    with D.db() as c:
        for x in DDL:
            c.execute(x)


def seed() -> dict:
    with np.load(SEED) as z:
        return {k: z[k] for k in z.files}


def history() -> dict:
    """研究給的喊單紀錄＋上線後走完的"""
    from .learn import _rows
    S = seed()
    H = {k: S[k] for k in ("F", "pm", "y", "w", "day")}
    r = _rows("SELECT * FROM coach_sig ORDER BY day,night,k,who")
    if not r:
        return H
    new = {"F": np.stack([np.frombuffer(x["f"], np.float32) for x in r]), "pm": np.array([x["pm"] for x in r], np.float32), "y": np.array([x["y"] for x in r], np.float32),
           "w": np.array([WHO.index(x["who"]) for x in r], np.int8), "day": np.array([int(x["day"].replace("-", "")) for x in r], np.int32)}
    return {k: np.concatenate([H[k], v]) for k, v in new.items()}


def fear_of(C: dict, s: int) -> Optional[float]:
    """白天：前一個交易日收盤後的恐慌分數"""
    from . import futlog as FL
    d, night = C["days"][s]
    if night:
        return None
    if _mem.get("fear", (None,))[0] != d:
        F = FL.scores(FL._rows("SELECT * FROM fear_in WHERE date<? ORDER BY date", (d,)))
        before = [x for x, n in C["days"][:s] if not n]
        _mem["fear"] = (d, F.get(before[-1]) if before else None)
    return _mem["fear"][1]


def usual(night: int, k: int, side: int) -> tuple:
    """同一個時間、同方向、同樣兩張單，隨便做的（勝率, 平均報酬）"""
    if "ctl" not in _mem:
        S = seed()
        _mem["ctl"] = S["ctl"]
    v = _mem["ctl"][night, min(k, LC.LAST[night]), 0 if side > 0 else 1]
    return float(v[0]), float(v[1])


def due() -> bool:
    from .learn import _rows
    try:
        return bool(_rows("SELECT 1 FROM coach_rec WHERE r IS NULL LIMIT 1"))
    except Exception:     # noqa: BLE001 — 還沒建表
        return False


def step(now: datetime, C: dict, full: dict) -> int:
    """跟著 learn.tick 走：走完的時段收進歷史、手上的單對答案、現在這個時段有新的就記一筆"""
    from . import data as D, learn as L
    from .learnteam import Rules
    if not C["days"]:
        return 0
    init()
    u = sorted({x for x, _ in C["days"]})
    cx = L.us_ctx(u)
    R = Rules(C, {k: np.array([cx[k][u.index(x)] for x, _ in C["days"]]) for k in ("vix", "spx5", "dow")})
    big, sig = turns(C)
    brains = lambda d, n: [(r["k"], r["who"], r["side"]) for r in L._rows("SELECT k,who,side FROM learn_rec WHERE day=? AND night=? AND who IN ('tree','line')", (d, n))]      # noqa: E731
    seen = {(r["day"], r["night"]) for r in L._rows("SELECT * FROM coach_seen")}
    n, N = 0, len(C["days"])
    settle(C, R, sig)
    for s in range(max(0, N - 4), N):                                          # 最近幾個時段：走完、K 棒齊了才收
        d, night = C["days"][s]
        if not C["done"][s] or (d, night) in seen or not night and C["gap"][s] and L.FD.day_gap(d) or int(d.replace("-", "")) <= int(seed_last()):
            continue
        sg = calls(R, s, brains(d, night), fear_of(C, s))
        F, _ = facts(R, s, sg, big)
        pm, A = past(history()), float(C["A"][R.a[s]])
        with D.db() as c:
            for z, (k, w, g) in enumerate(sg):
                x = two(R.q(s), sig[R.a[s]:R.b[s]], k, g, float(LC.tpsl(A, 0)[1]), min(LC.LAST[night], int(R.b[s] - R.a[s]) - 1), True)
                if x:
                    c.execute("INSERT OR IGNORE INTO coach_sig VALUES(?,?,?,?,?,?,?,?)", (d, night, k, w, g, F[z].astype(np.float32).tobytes(), pm[w], x["r"] / A))
            c.execute("INSERT OR IGNORE INTO coach_seen VALUES(?,?)", (d, night))
    s = N - 1
    if C["done"][s]:
        return n
    d, night = C["days"][s]
    a, m = int(R.a[s]), int(R.b[s] - R.a[s])
    sg = calls(R, s, brains(d, night), fear_of(C, s))
    sg = [x for x in sg if x[0] <= m]
    if not sg:
        return n
    t0 = int(C["ts"][a])
    b = full.get(t0 + m * 300)
    F, ok = facts(R, s, sg, big, float(b[1]) if b else None)
    H = history()
    pm, M = past(H), model(H, int(d[:4]) * 100 + int(d[5:7]))
    p = guess(M, F, np.array([pm[w] for _, w, _ in sg]))
    size = 57 if L.is_settle(d, [x for x, q in C["days"][:s] if not q]) and not night else L.SIZE[night]
    have = {r["k"]: r for r in L._rows("SELECT k,r FROM coach_rec WHERE day=? AND night=?", (d, night))}
    for x in follow(R, s, sg, p, ok, sig):
        t = t0 + x["k"] * 300
        if x["k"] in have or len(have) >= MULTI or x["k"] >= size - 1 or now.timestamp() - t > 2100 or t not in full:      # 太晚或網站停掉漏掉的：不補記（跟團隊一樣）
            continue
        cw, ca = usual(night, x["k"], x["side"])
        why = f"{NAME[x['who']]}喊{'多' if x['side'] > 0 else '空'}" + (f"，{'、'.join(dict.fromkeys(x['with']))}也同方向" if x["with"] else "")
        rec = dict(day=d, night=night, k=x["k"], side=x["side"], who=x["who"], p=x["p"], why0=why, cw=cw, ca=ca, e=float(full[t][1]), sl=x["sl"], t0=t, end_ts=t0 + (min(size - 1, LC.LAST[night]) + 1) * 300, created=now.strftime("%Y-%m-%d %H:%M:%S"))
        with D.db() as c:
            n += c.execute(f"INSERT OR IGNORE INTO coach_rec({','.join(rec)}) VALUES({','.join('?' * len(rec))})", tuple(rec.values())).rowcount
        have[x["k"]] = rec
    return n


def seed_last() -> int:
    if "last" not in _mem:
        _mem["last"] = int(seed()["day"].max())
    return _mem["last"]


def model(H: dict, month: int) -> dict:
    k = (month, len(H["y"]))
    if _mem.get("model", (None,))[0] != k:
        _mem["model"] = (k, learn(H, month))
    return _mem["model"][1]


def settle(C: dict, R: TM.Rules, sig) -> None:
    from . import data as D, learn as L
    at = {v: s for s, v in enumerate(C["days"])}
    for r in L._rows("SELECT * FROM coach_rec WHERE r IS NULL"):
        s = at.get((r["day"], r["night"]))
        if s is None or not r["night"] and C["gap"][s] and L.FD.day_gap(r["day"]):
            continue
        m, done = int(R.b[s] - R.a[s]), bool(C["done"][s])
        x = two(R.q(s), sig[R.a[s]:R.b[s]], r["k"], r["side"], r["sl"], min(LC.LAST[r["night"]], m - 1) if done else LC.LAST[r["night"]], done)
        if x:
            with D.db() as c:
                c.execute("UPDATE coach_rec SET r=?,r1=?,r2=?,why=?,xt=? WHERE day=? AND night=? AND k=? AND r IS NULL", (x["r"], x["r1"], x["r2"], x["why"], int(C["ts"][R.a[s] + x["j"]]), r["day"], r["night"], r["k"]))


BT = ["2021～2023 練習：542 次賺 59%（同時間隨便做 52%），每張平均 +30 點。",
      "2024～2026 考試沒過：1,078 次賺 60%（隨便做 57%），每張平均只有 +7 點，拿掉最賺的 10 天就變成賠。",
      "全部都跟、不挑的話每張 +3 點，所以教練的挑選有沒有幫上忙，還看不出來。"]


def block(now: datetime, px: Optional[float] = None) -> dict:
    """給網頁：現在有沒有單、上線後成績、現在比較聽誰的"""
    from . import learn as L
    init()
    rows = L._rows("SELECT * FROM coach_rec WHERE day>=? ORDER BY t0 DESC", (START,))
    WHY = {0: "時間到", 1: "停損", 2: "第一張 200 點、第二張回成本出", 3: "第一張 200 點、第二張看到反向訊號出", 4: "第一張 200 點、第二張抱到收盤"}

    def one(r):
        v = r["r"] if r["r"] is not None else r["side"] * (px / r["e"] - 1) - LC.COST if px else None
        t = L.FD.tw_dt(r["t0"])
        return {"at": t.strftime("%m/%d %H:%M"), "side": r["side"], "e": round(r["e"]), "stop": round(r["e"] * (1 - r["side"] * r["sl"])), "first": round(r["e"] + r["side"] * T1 * r["e"]), "end": L.FD.tw_dt(r["end_ts"]).strftime("%H:%M"),
                "pts": None if v is None else round(v * r["e"]), "because": r["why0"], "why": WHY.get(r["why"]), "t": None if r["xt"] is None else L.FD.tw_dt(r["xt"] + 300).strftime("%m/%d %H:%M")}
    v = [r for r in rows if r["r"] is not None]
    act = next((r for r in rows if r["r"] is None and now.timestamp() <= r["end_ts"] + 900), None)
    H = history()
    M = model(H, now.year * 100 + now.month)
    q = np.nonzero(H["day"] >= (now.year - 1) * 10000 + now.month * 100 + now.day)[0]
    g = guess(M, H["F"][q], H["pm"][q]) if len(q) else np.zeros(0)
    ear = sorted(({"name": NAME[x], "n": int((H["w"][q] == i).sum()), "take": round(float((g[H["w"][q] == i] > 0).mean()), 2)} for i, x in enumerate(WHO) if (H["w"][q] == i).any()), key=lambda x: -x["take"])
    gr = L.grade([(r["r"] > 0) - r["cw"] for r in v[::-1]], [(r["r"] - r["ca"]) * NOW / 1000 for r in v[::-1]], PLAYERS)
    return {"start": START, "now": one(act) if act else None, "log": [one(r) for r in v[:12]], "rec": L.record(v), "grade": gr, "ear": ear, "n": M["n"], "upto": M["upto"], "bt": BT}
