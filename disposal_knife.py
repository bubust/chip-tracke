"""
disposal_knife.py — ⛓ 處置股「雙刀／多刀」買點（B247；用戶整理的處置股課程，規則和回測在 research/b247）

被關之後找買點：處置第 2 天起，收盤看
- 偏差＝處置股 ÷ 配對股 的股價比值，跟 60 天平均比。便宜超過 3% → 雙刀：隔天開盤買處置股、空配對股（6：4）
- 再加 位階 < 4、月線斜率 > 1 → 多刀：只買處置股
出場：偏差回到平均（雙刀）、漲 10%（多刀）、不然出關第一天開盤賣。
配對股＝同產業、60 天漲跌相關最高（≥ 0.6）、20 日均量 ≥ 500 張、自己沒有在處置的那一檔。
放寬找法（降到 0.5、全市場、五檔平均）B266 測過沒過，不要拿來給買點。

純函式，只看到最後一根收盤；跟 research/b247/bt47.py 同一套算法（tests/test_b247_knife.py 對照）。
"""
from __future__ import annotations

import numpy as np

DEV, POS, SLOPE, UP, CORR = -.03, 4., 1., .10, .6
MIN_VOL, MIN_PX, MIN_BARS, WIN = 500., 10., 60, 60
NEED = 95                                                    # 要讀幾個交易日（60 天比值＋處置前一天的均量＋緩衝）


def place(c: np.ndarray, t: int) -> tuple:
    """位階（布林上軌 10、月線 0）、月線斜率（一天增加股價的百分之幾）"""
    w, w1 = c[t - 19:t + 1], c[t - 20:t]
    if t < 20 or not np.isfinite(w).all() or not np.isfinite(w1).all():
        return None, None
    ma, sd = w.mean(), w.std()
    return (float((c[t] - ma) / (2 * sd) * 10) if sd > 0 else None), float((ma - w1.mean()) / c[t] * 100)


def deviation(a: np.ndarray, b: np.ndarray, t: int):
    """a 對 b 比平常貴（正）或便宜（負）多少"""
    if t < WIN - 1:
        return None
    q = a[t - WIN + 1:t + 1] / b[t - WIN + 1:t + 1]
    x = q[-1] / np.nanmean(q) - 1
    return float(x) if np.isfinite(x) else None


def in_pool(C: np.ndarray, V: np.ndarray, t: int) -> np.ndarray:
    """那天收盤看得到的股票池"""
    if t < 19:
        return np.zeros(C.shape[1], bool)
    v = V[t - 19:t + 1]
    with np.errstate(invalid="ignore"):
        return (np.where(np.isfinite(v).all(0), v.mean(0), 0) >= MIN_VOL) & (C[t] >= MIN_PX) & (np.isfinite(C[:t + 1]).sum(0) >= MIN_BARS)


def corrs(R: np.ndarray, s: int, t: int, cand: list):
    """s 跟 cand 每一檔最近 60 天漲跌有多像（相關）；資料不夠回 None"""
    if t < WIN + 1 or not cand:
        return None
    a, B = R[t - WIN + 1:t + 1, s], R[t - WIN + 1:t + 1][:, cand]
    if np.isfinite(a).sum() < 50:
        return None
    a, B = np.nan_to_num(a), np.nan_to_num(B)
    a, B = a - a.mean(), B - B.mean(0)
    with np.errstate(all="ignore"):
        r = np.nan_to_num(a @ B / np.sqrt((a @ a) * (B * B).sum(0)), nan=-1)
    return r


def best_pair(C: np.ndarray, R: np.ndarray, s: int, t: int, cand: list):
    """cand＝可以當配對的欄（同產業、在股票池、沒在處置）。回 (欄, 相關) 或 None"""
    r = corrs(R, s, t, cand)
    if r is None:
        return None
    k = int(np.argmax(r))
    return (cand[k], float(r[k])) if r[k] >= CORR else None


def returns(C: np.ndarray) -> np.ndarray:
    """每天漲跌（停牌的日子跟上一次收盤比）"""
    F = C.copy()
    for t in range(1, len(F)):
        F[t] = np.where(np.isfinite(F[t]), F[t], F[t - 1])
    R = np.full(C.shape, np.nan)
    R[1:] = C[1:] / F[:-1] - 1
    return R


def can_enter(O, C, s: int, p: int, i: int) -> bool:
    """第 i 天開盤買得到處置股、空得到配對股嗎（開盤就漲停不追、配對股開盤跌停不空）；還沒到那天先當可以"""
    if i >= len(O):
        return True
    a, b = O[i, s] / C[i - 1, s] - 1, O[i, p] / C[i - 1, p] - 1
    return bool(np.isfinite(a) and np.isfinite(b) and a < .095 and b > -.095)


def look(C, R, pool, s: int, t: int, mem: list, disposed) -> dict:
    """第 t 天收盤看這一檔：位階、斜率、配對、偏差、到了哪一招"""
    pos, slope = place(C[:, s], t)
    p = best_pair(C, R, s, t, [x for x in mem if x != s and pool[x] and not disposed(x, t)])
    d = deviation(C[:, s], C[:, p[0]], t) if p else None
    cheap = d is not None and d < DEV
    return {"pos": pos, "slope": slope, "peer": p[0] if p else None, "corr": p[1] if p else None, "dev": d,
            "pair": cheap, "long": bool(cheap and pos is not None and pos < POS and slope > SLOPE)}


def track(O, H, C, R, V, s: int, i0: int, i1: int, mem: list, disposed) -> dict | None:
    """一次處置（第 i0～i1 列；i1＝處置最後一天，還沒到就給最後一列之後的數字）從第 2 天看到最新一天。
    回最新一天的狀況＋第一次到買點那天（since）＋照規則隔天開盤買到現在的狀況（trade）"""
    T = len(C)
    if i0 < 21 or not in_pool(C, V, i0 - 1)[s]:
        return None                                          # 處置前就沒什麼量，不做
    now, since = None, None
    for t in range(i0 + 1, min(i1, T)):                      # 隔天還要在處置中，所以最後一天不看
        x = look(C, R, in_pool(C, V, t), s, t, mem, disposed)
        if since is None and x["pair"] and can_enter(O, C, s, x["peer"], t + 1):
            since = {"t": t, "long": x["long"], "peer": x["peer"], "dev": x["dev"]}
        now = {**x, "t": t}
    if now is None or now["t"] != T - 1:                     # 今天是第 1 天或最後一天：只給數字，不給買點
        now = {**look(C, R, in_pool(C, V, T - 1), s, T - 1, mem, disposed), "t": T - 1}
        now["pair"] = now["long"] = False
    out = {"now": now, "since": since, "fall": float(C[T - 1, s] / C[i0 - 1, s] - 1) if np.isfinite(C[T - 1, s]) else None}
    if since and since["t"] + 1 < T:
        i, p = since["t"] + 1, since["peer"]
        hit = next((d for d in range(i + 1, T) if H[d, s] >= O[i, s] * (1 + UP)), None)
        back = next((d for d in range(i, T) if (deviation(C[:, s], C[:, p], d) or -1) >= 0), None)
        a, b = float(C[T - 1, s] / O[i, s] - 1), float(C[T - 1, p] / O[i, p] - 1)
        out["trade"] = {"t": i, "px": float(O[i, s]), "px_peer": float(O[i, p]), "ret": a, "both": .6 * a - .4 * b, "hit": hit, "back": back}
    return out
