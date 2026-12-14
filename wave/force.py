"""B186 用戶 12/14「力道分析」（純函式；網站和 research/force 共用，規則見 research/force/PLAN.md）
- 一段＝日 K 的轉折到下一個轉折（只用收完的 K 棒確認，wave.engine 的 ZigZag）。每一段都跟前一段比點數：
  後一段 < 前一段 9 成＝前一段那方強；> 1.1 倍＝後一段那方強；中間＝相等（盤整）。
- 進場（用戶圖上的「3」）：一段下跌確認以後的反彈，彈回前一段跌幅的 3 成～9 成（回漲的少＝空強；用戶：3 成以下看盤整），
  在反彈最高點附近（當天最高離這段反彈的最高點 1% 以內）出現空方訊號＝隔天開盤做空；做多完全反過來。
- 訊號：①跳空 ②長紅／長黑 ③錘子線（放寬）④候選：吞噬、晨星／夜星、島狀反轉、關鍵反轉日、爆量長紅／長黑。
- 目標：等幅（C＝A：從 B 點量前一段的長度）；破底翻／破頂翻的頸線等幅測距（觀察清單用）。"""
from __future__ import annotations

from typing import Optional

import numpy as np

from . import engine as E

LEG = {"m": 1.5, "floor": 0.025}       # 一段的門檻（θ＝max(2.5%, 1.5 × ATR% 近 60 天中位數)）：依用戶 12/14 加權圖上 1～9 對齊（research/force/PLAN.md）
WEAK, STRONG = 0.9, 1.1                 # 後一段 / 前一段：< 0.9＝前一段強、> 1.1＝後一段強、中間＝相等
MIN_REB = 0.3                           # 反彈至少彈回前一段的 3 成才算（用戶 12/14：0.3 以下看盤整；B186 第一、二版研究固定用 0.382）
NEAR = 0.01                             # 「B 的位置」：當天最高（做空）／最低（做多）離這段反彈的極值 1% 以內
GAP = 0.01                              # 跳空：開盤比前一天收盤跳 1% 以上
SIG_HERS = ("gap", "long", "hammer")    # 用戶的三個訊號
SIG_ALL = ("gap", "long", "long_x", "hammer", "engulf", "star", "island", "keyrev", "volbig")
SIG_NAME = {"gap": "跳空", "long": "長紅／長黑", "long_x": "長紅／長黑（嚴：過前一根最高／最低）", "hammer": "錘子線",
            "engulf": "吞噬", "star": "晨星／夜星", "island": "島狀反轉", "keyrev": "關鍵反轉日", "volbig": "爆量（量 ≥ 20 日均量 1.5 倍）"}


def theta(h, l, c, m: float = LEG["m"], floor: float = LEG["floor"]) -> np.ndarray:
    ap = E.atr_pct_median(h, l, c)
    ap = np.where(np.isnan(ap), floor / m, ap)
    return np.maximum(floor, m * ap)


def pivots(h, l, c, m: float = LEG["m"], floor: float = LEG["floor"]) -> list:
    return E.zigzag(h, l, theta(h, l, c, m, floor))


def judge(prev: float, cur: float) -> str:
    """cur / prev（點數都取正）：'prev'＝前一段那方強、'cur'＝後一段那方強、'flat'＝相等"""
    r = abs(cur) / abs(prev) if prev else np.inf
    return "prev" if r < WEAK else "cur" if r > STRONG else "flat"


def legs_at(piv: list, h, l, t: int) -> list:
    """第 t 天收盤後看得到的每一段（確認過的轉折＋進行中的極值）：[{a, b, ia, ib, d(+1 漲/-1 跌), pts, done}]"""
    conf, tent = E.state_at(piv, h, l, t)
    pts = conf + ([tent] if tent else [])
    out = []
    for x, y in zip(pts[:-1], pts[1:]):
        out.append({"a": x["p"], "b": y["p"], "ia": x["i"], "ib": y["i"], "d": 1 if y["p"] > x["p"] else -1,
                    "pts": abs(y["p"] - x["p"]), "done": y.get("ci") is not None})
    return out


# ── 訊號（s＝+1 多方、-1 空方；第 t 根收完才看）────────────────────────────────
def signals(o, h, l, c, v, t: int, s: int, gap: float = GAP) -> list:
    if t < 2:
        return []
    O, H, L, C = float(o[t]), float(h[t]), float(l[t]), float(c[t])
    o1, h1, l1, c1 = float(o[t - 1]), float(h[t - 1]), float(l[t - 1]), float(c[t - 1])
    body, rng = abs(C - O), H - L
    out = []
    if (s > 0 and O >= c1 * (1 + gap)) or (s < 0 and O <= c1 * (1 - gap)):
        out.append("gap")
    up, dn = C > O, C < O
    if (s > 0 and up and C > max(o1, c1)) or (s < 0 and dn and C < min(o1, c1)):
        out.append("long")
    if (s > 0 and up and C > h1) or (s < 0 and dn and C < l1):
        out.append("long_x")
    if rng > 0:
        sh = (min(O, C) - L) if s > 0 else (H - max(O, C))
        if sh >= body and sh >= rng / 3:
            out.append("hammer")
    if (s > 0 and up and c1 < o1 and O <= c1 and C >= o1) or (s < 0 and dn and c1 > o1 and O >= c1 and C <= o1):
        out.append("engulf")
    o2, c2 = float(o[t - 2]), float(c[t - 2])
    b2, b1 = abs(c2 - o2), abs(c1 - o1)
    mid2 = (o2 + c2) / 2
    if b2 > 0 and b1 <= 0.5 * b2:
        if s < 0 and c2 > o2 and min(o1, c1) >= c2 - 0.25 * b2 and dn and C < mid2:
            out.append("star")
        if s > 0 and c2 < o2 and max(o1, c1) <= c2 + 0.25 * b2 and up and C > mid2:
            out.append("star")
    for k in range(max(1, t - 5), t):                                 # 島狀反轉：k 那天跳空、之後幾天都沒補、今天反向跳空
        isl_h, isl_l = float(np.max(h[k:t])), float(np.min(l[k:t]))
        if s < 0 and l[k] > h[k - 1] and isl_l > h[k - 1] and H < isl_l:
            out.append("island")
            break
        if s > 0 and h[k] < l[k - 1] and isl_h < l[k - 1] and L > isl_h:
            out.append("island")
            break
    if t >= 10:
        if (s < 0 and H >= float(np.max(h[t - 10:t])) and C < l1) or (s > 0 and L <= float(np.min(l[t - 10:t])) and C > h1):
            out.append("keyrev")
    if v is not None and t >= 20:
        vv = np.asarray(v[t - 20:t], dtype=float)
        vv = vv[np.isfinite(vv) & (vv > 0)]
        if len(vv) >= 10 and np.isfinite(v[t]) and float(v[t]) >= 1.5 * float(vv.mean()):
            out.append("volbig")                                      # B186 用戶：訊號一個就好、不用一起 → 爆量單獨算（不用同時長紅／長黑）
    return out


def hers_arr(o, h, l, c, s: int, gap: float = GAP) -> np.ndarray:
    """研究用向量版：每一天是否出現用戶的三個訊號任一（跳空、長紅／長黑、錘子線），跟 signals() 逐天一樣（測試比對）"""
    O, H, L, C = (np.asarray(x, dtype=float) for x in (o, h, l, c))
    o1, c1 = np.r_[np.nan, O[:-1]], np.r_[np.nan, C[:-1]]
    body, rng = np.abs(C - O), H - L
    with np.errstate(invalid="ignore"):
        if s > 0:
            g = O >= c1 * (1 + gap)
            lg = (C > O) & (C > np.fmax(o1, c1))
            sh = np.minimum(O, C) - L
        else:
            g = O <= c1 * (1 - gap)
            lg = (C < O) & (C < np.fmin(o1, c1))
            sh = H - np.maximum(O, C)
        hm = (rng > 0) & (sh >= body) & (sh >= rng / 3)
    out = g | lg | hm
    out[:2] = False
    return out


# ── 進場位置（用戶圖上的「3」）──────────────────────────────────────────────
def setup_at(piv: list, h, l, t: int, near: float = NEAR, lo: float = MIN_REB, hi: float = WEAK) -> Optional[dict]:
    """第 t 天收盤後：剛確認一段下跌（H→L），反彈彈回 3 成～9 成、而且今天在反彈最高點附近 → 等空方訊號（s＝-1）；
    做多反過來。回 {s, A(前一段起點), L(前一段終點), B(這段反彈的極值), ratio, target(等幅 C＝A), ia, iL, iB}"""
    conf, tent = E.state_at(piv, h, l, t)
    if len(conf) < 2 or not tent:
        return None
    p1, p2 = conf[-2], conf[-1]
    if p1["t"] == p2["t"] or tent["t"] == p2["t"]:
        return None
    s = -1 if p2["t"] == "L" else 1                                   # 前一段是跌（H→L）＝等空方訊號
    D = abs(p1["p"] - p2["p"])
    R = abs(tent["p"] - p2["p"])
    if D <= 0:
        return None
    ratio = R / D
    if not (lo <= ratio < hi):                                       # B186 第三版回測：回檔無力＝lo=0、hi=0.5（用戶畫圖）
        return None
    if s < 0 and float(h[t]) < tent["p"] * (1 - near):
        return None
    if s > 0 and float(l[t]) > tent["p"] * (1 + near):
        return None
    return {"s": s, "A": p1["p"], "L": p2["p"], "B": tent["p"], "ratio": round(ratio, 3), "target": round(tent["p"] + s * D, 2),
            "ia": p1["i"], "iL": p2["i"], "iB": tent["i"]}


# ── 二次確認：低不破低（用戶 12/14 第五版）──────────────────────────────────
def mirror(piv: list) -> list:
    """做空用：把轉折上下顛倒（價格變負、H↔L），配 -l 當 h、-h 當 l，就能用做多的同一套判斷"""
    return [{"i": p["i"], "p": -p["p"], "t": "L" if p["t"] == "H" else "H", "ci": p["ci"]} for p in piv]


def _retest_long(piv: list, h, l, t: int, near: float, lo: float, hi: float, lo2: float, cap_h2: bool = False) -> Optional[dict]:
    conf, tent = E.state_at(piv, h, l, t)
    if not tent or not conf:
        return None
    if conf[-1]["t"] == "L" and tent["t"] == "H" and len(conf) >= 3:   # 第二次回檔還不到一段：B1 確認了、H2 是還在走的高點
        A, H1, B1, H2 = conf[-3], conf[-2], conf[-1], tent
        if H2["i"] >= t:
            return None
        j = H2["i"] + 1 + int(np.argmin(np.asarray(l[H2["i"] + 1: t + 1], dtype=float)))
        B2 = {"i": j, "p": float(l[j])}
    elif conf[-1]["t"] == "H" and tent["t"] == "L" and len(conf) >= 4:  # 第二次回檔已經一段：H2 也確認了、B2 是還在走的低點
        A, H1, B1, H2, B2 = conf[-4], conf[-3], conf[-2], conf[-1], tent
    else:
        return None
    if not (A["t"] == "L" and H1["t"] == "H" and B1["t"] == "L"):
        return None
    up, bounce = H1["p"] - A["p"], H2["p"] - B1["p"]
    if up <= 0 or bounce <= 0 or not (B2["p"] > B1["p"]):              # 低不破低
        return None
    if cap_h2 and H2["p"] > H1["p"]:                                     # 第六版：中間反彈不能超過前高（做空＝下跌不能跌破前低）
        return None
    r1, r2 = (H1["p"] - B1["p"]) / up, (H2["p"] - B2["p"]) / bounce
    if not (lo <= r1 < hi) or r2 < lo2:
        return None
    if float(l[t]) - B2["p"] > abs(B2["p"]) * near:                     # 今天在第二個低點附近
        return None
    return {"A": A["p"], "H1": H1["p"], "B1": B1["p"], "H2": H2["p"], "B2": B2["p"], "r1": round(r1, 3), "r2": round(r2, 3),
            "iA": A["i"], "iH1": H1["i"], "iB1": B1["i"], "iH2": H2["i"], "iB2": B2["i"]}


def retest_at(piv: list, h, l, t: int, side: int, near: float = NEAR, lo: float = MIN_REB, hi: float = WEAK, lo2: float = MIN_REB,
              mpiv: Optional[list] = None, cap_h2: bool = False) -> Optional[dict]:
    """第 t 天收盤後（做多；做空 side=-1 完全反過來）：A→H1 漲一段；第一次回檔到 B1＝漲幅的 lo～hi 倍、而且 B1 已確認（之後彈出一段）；
    反彈到 H2；第二次回檔到 B2：**B2 比 B1 高（低不破低＝二次確認）**、回了反彈的 lo2 倍以上；今天最低離 B2 1% 以內 → 等多方訊號，
    隔天最低不破訊號那天最低＝確認（呼叫端判斷）。回 {s, A, H1, B1, H2, B2, r1, r2, i…}（做空時 H1＝前低、B1／B2＝兩個反彈高點）"""
    if side > 0:
        r = _retest_long(piv, h, l, t, near, lo, hi, lo2, cap_h2)
        return {**r, "s": 1} if r else None
    r = _retest_long(mpiv if mpiv is not None else mirror(piv), -np.asarray(l, dtype=float), -np.asarray(h, dtype=float), t, near, lo, hi, lo2, cap_h2)
    if not r:
        return None
    return {**r, **{k: -r[k] for k in ("A", "H1", "B1", "H2", "B2")}, "s": -1}


# ── 破底翻／破頂翻 等幅測距（觀察清單用）─────────────────────────────────────
def neckline_target(piv: list, h, l, t: int, price: float, side: Optional[int] = None, since: Optional[int] = None) -> Optional[dict]:
    """破底翻（做多）：最後三個轉折 L1（前低）→ N（中間的高點＝頸線）→ L2（破底：比 L1 低）；
    第一目標＝L1 之前的那個高點（前高）、第二目標＝頸線＋(頸線−L2)。站上頸線＝翻成功；站上過又跌回頸線下＝翻失敗。
    破頂翻（做空）反過來。只用第 t 天收盤後看得到的轉折。
    side＝+1 只找破底翻、-1 只找破頂翻；since＝頸線要在這根 K 棒（含）之後（B186 選股：頸線、B 點都要在最近 4 段裡）"""
    conf, tent = E.state_at(piv, h, l, t)
    pts = conf + ([tent] if tent else [])
    ks = list(range(len(conf) - 1, 2, -1)) + ([len(pts) - 1] if tent and len(pts) >= 4 else [])   # 先用確認過的轉折找最近的一組，沒有才用還在走的極值
    for k in ks:
        a, b, x, y = pts[k - 3], pts[k - 2], pts[k - 1], pts[k]
        if b["t"] == "L" and x["t"] == "H" and y["t"] == "L" and y["p"] < b["p"] and a["t"] == "H":
            s, N, low, prev_hi = 1, x["p"], y["p"], a["p"]
        elif b["t"] == "H" and x["t"] == "L" and y["t"] == "H" and y["p"] > b["p"] and a["t"] == "L":
            s, N, low, prev_hi = -1, x["p"], y["p"], a["p"]
        else:
            continue
        if (side is not None and s != side) or (since is not None and x["i"] < since):
            continue
        after = np.asarray((h if s > 0 else l)[y["i"] + 1: t + 1], dtype=float)
        crossed = bool(len(after)) and bool(after.max() > N if s > 0 else after.min() < N)
        above = (price - N) * s > 0
        state = "翻成功（站上頸線）" if above else "翻了又失敗（跌回頸線下）" if crossed else "還沒翻（在頸線下）"
        if s < 0:
            state = "翻成功（跌破頸線）" if above else "翻了又失敗（站回頸線上）" if crossed else "還沒翻（在頸線上）"
        return {"s": s, "kind": "破底翻" if s > 0 else "破頂翻", "neck": N, "extreme": low, "t1": prev_hi,
                "t2": round(N + (N - low), 2), "state": state, "ok": above, "failed": crossed and not above,
                "i_extreme": y["i"], "i_neck": x["i"], "i_t1": a["i"], "extreme_done": y.get("ci") is not None}
    return None


def describe(o, h, l, c, v=None, t: Optional[int] = None, n_legs: int = 6) -> Optional[dict]:
    """網站用：第 t 天（預設最後一天）收盤後的力道分析。回 {legs:[…每段跟前一段比], now, setup, signals, target}"""
    n = len(c)
    if n < 30:
        return None
    t = n - 1 if t is None else t
    piv = pivots(h, l, c)
    lg = legs_at(piv, h, l, t)
    if len(lg) < 2:
        return None
    rows = []
    for x, y in zip(lg[:-1], lg[1:]):
        j = judge(x["pts"], y["pts"])
        who = {"prev": ("空方強" if x["d"] < 0 else "多方強"), "cur": ("空方強" if y["d"] < 0 else "多方強"), "flat": "相等（盤整）"}[j]
        rows.append({**y, "prev_pts": x["pts"], "ratio": round(y["pts"] / x["pts"], 3) if x["pts"] else None, "who": who})
    st = setup_at(piv, h, l, t)
    sg = signals(o, h, l, c, v, t, st["s"]) if st else []
    return {"legs": rows[-n_legs:], "last": rows[-1], "setup": st, "signals": sg, "neck": neckline_target(piv, h, l, t, float(c[t]))}
