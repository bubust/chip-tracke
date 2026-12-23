"""B223 分 K 進場（用戶 12/23：「我在最好的時機進場 停損多少 然後目標多少」）——純函式，只給 research/b223 回測用（沒過，網站沒用它進場）。

一組推動（30 分轉折，`scenario.fourth_leg`）：起點 H0、第 2 段高點 H2、低點 L3，反彈看 0.382／0.5／0.618 三層。
E15＝15 分收盤站上 0.382 區上緣；E30＝30 分收盤站上 0.5 區上緣、之後 15 分墊高（確認過的低點高於 L3）；E60＝60 分收盤站上 H0；
EP＝E15 之後不追，掛單等回到 L3＋0.236×(H0−L3)。做空＝價格取負號，同一套算。
只用當時收完的 K 棒、確認過的轉折（`ci`），規則見 research/b223/PLAN.md。"""
from __future__ import annotations

from typing import Optional

import numpy as np

from wave import engine as E
from wave import scenario as SC

PS_N = 20             # 30 分轉折只看最近 20 個（跟網站快照 wave_out 一樣長）
LIFE = 10             # 一組結構第一次看到之後有效幾個交易日
MIN_RISK = 0.003      # 停損至少離 0.3%
KINDS = ("E15", "E30", "E60", "EP")


def flip_bars(b: dict) -> dict:
    """做空：價格取負號（高低對調）"""
    return dict(b, o=-b["o"], h=-b["l"], l=-b["h"], c=-b["c"])


def flip_piv(piv: list) -> list:
    return [dict(q, p=-float(q["p"]), t="L" if q["t"] == "H" else "H") for q in piv]


def bars(o, h, l, c, day, theta) -> dict:
    """15 分 K → 三個週期的 K 棒和轉折。day＝每根是第幾個交易日；theta(h, l, c, deg)＝轉折門檻（wave.intraday）。
    30 分＝每天從第一根起兩根一組、60 分＝四根一組；end30／end60[i]＝第 i 根 15 分 K 收完時、最後一根收完的 30／60 分 K（−1＝還沒有）"""
    o, h, l, c = (np.asarray(x, dtype=float) for x in (o, h, l, c))
    day = np.asarray(day)
    n = len(c)
    out = {"o": o, "h": h, "l": l, "c": c, "day": day}
    first = np.r_[True, day[1:] != day[:-1]]
    pos = np.arange(n) - np.maximum.accumulate(np.where(first, np.arange(n), 0))
    last = np.r_[day[1:] != day[:-1], True]
    for nm, k in (("30", 2), ("60", 4)):
        st = np.where(pos % k == 0)[0]
        en = np.r_[st[1:] - 1, n - 1]
        full = [(a, b) for a, b in zip(st, en) if b - a + 1 == k or last[b]]
        H = np.array([h[a:b + 1].max() for a, b in full])
        L = np.array([l[a:b + 1].min() for a, b in full])
        C = np.array([c[b] for _, b in full])
        ends = np.array([b for _, b in full], dtype=int)
        deg = "intra30" if nm == "30" else "intra"
        out["h" + nm], out["l" + nm], out["c" + nm], out["k" + nm] = H, L, C, ends
        out["end" + nm] = np.searchsorted(ends, np.arange(n), side="right") - 1
        out["p" + nm] = E.zigzag(H, L, theta(H, L, C, deg)) if len(C) >= 2 else []
    out["p15"] = E.zigzag(h, l, theta(h, l, c, "intra15"))
    return out


def side_view(b: dict, s: int) -> dict:
    """s＝−1 時整組反過來（30／60 分的高低也對調）"""
    if s > 0:
        return b
    x = flip_bars(b)
    for nm in ("30", "60"):
        x["h" + nm], x["l" + nm], x["c" + nm] = -b["l" + nm], -b["h" + nm], -b["c" + nm]
    for nm in ("15", "30", "60"):
        x["p" + nm] = flip_piv(b["p" + nm])
    return x


def setup_at(v: dict, j: int) -> Optional[dict]:
    """第 j 根 30 分 K 收完時看得到的那一組（v＝side_view）"""
    if j < 40:
        return None
    cf, tn = E.state_at(v["p30"], v["h30"], v["l30"], j)
    return SC.fourth_leg(cf[-PS_N:] + ([tn] if tn else []), 1)


def far_high(v: dict, i: int, H0: float) -> Optional[float]:
    """H0 之前、比它高 1% 以上的最近一個 60 分高點（只看當時確認過的）"""
    j = int(v["end60"][i])
    hs = [q["p"] for q in v["p60"] if q["ci"] <= j and q["t"] == "H"]
    return next((float(p) for p in reversed(hs) if p >= H0 + 0.01 * abs(H0)), None)


def higher_low(v: dict, i: int, L3: float) -> Optional[float]:
    """L3 之後最後一個確認過的 15 分低點（高於 L3）"""
    w = v["l"][max(0, i - 600): i + 1]
    at = np.where(np.abs(w - L3) <= 1e-6 * max(1.0, abs(L3)))[0]
    i3 = max(0, i - 600) + int(at[-1]) if len(at) else i
    for q in reversed([q for q in v["p15"] if q["ci"] <= i]):
        if q["i"] <= i3:
            return None
        if q["t"] == "L" and q["p"] > L3:
            return float(q["p"])
    return None


def scan(v: dict, i0: int = 0, i1: Optional[int] = None) -> tuple:
    """逐根走 15 分 K，回 (訊號, 每組的狀態)。訊號＝{i, kind, L3, H0, H2, z, hl, far}：第 i 根收完成立（下一根開盤進）。
    EP 的 lv＝掛單價、until＝有效到第幾個交易日；狀態的最後一組給網站顯示「現在」"""
    n = len(v["c"])
    i1 = n if i1 is None else i1
    st, out, cache = {}, [], {}
    conf15 = {}
    for q in v["p15"]:
        conf15.setdefault(q["ci"], []).append(q)
    cur = None
    for i in range(i0, i1):
        j = int(v["end30"][i])
        if j not in cache:
            cache = {j: setup_at(v, j)}
        su = cache[j]
        cur = None
        if not su:
            continue
        L3, H0, c = su["L3"], su["H0"], float(v["c"][i])
        key = (round(L3, 4), round(H0, 4))
        z2, z3 = su["z"][0.382], su["z"][0.5]
        x = st.get(key)
        if x is None:
            x = st[key] = {"i0": i, "su": su, "day": int(v["day"][i]), "dead": False, "x30": None,
                           "ok": {"E15": c < z2[1], "E30": c < z3[1], "E60": c < H0}, "hit": {}}
        cur = x
        if v["l"][i] < L3 - 1e-9 and i > x["i0"]:
            x["dead"] = True
        x["old"] = int(v["day"][i]) - x["day"] >= LIFE
        if x["dead"] or x["old"] or i == x["i0"]:
            continue
        fire = []
        if x["ok"]["E15"] and "E15" not in x["hit"] and c >= z2[1]:
            fire += ["E15", "EP"]
        if x["ok"]["E30"] and "E30" not in x["hit"]:
            if x["x30"] is None:
                if v["k30"][j] == i and c >= z3[1]:
                    x["x30"] = i
            elif c >= z3[0] and any(q["t"] == "L" and q["i"] > x["x30"] and q["p"] > L3 for q in conf15.get(i, [])):
                fire.append("E30")
        j6 = int(v["end60"][i])
        if x["ok"]["E60"] and "E60" not in x["hit"] and j6 >= 0 and v["k60"][j6] == i and c >= H0:
            fire.append("E60")
        for k in fire:
            x["hit"][k] = i
            out.append({"i": i, "kind": k, "L3": L3, "H0": H0, "H2": su["H2"], "z": su["z"], "hl": higher_low(v, i, L3),
                        "far": far_high(v, i, H0), "lv": L3 + 0.236 * (H0 - L3), "until": x["day"] + LIFE})
    return out, cur


def levels(sg: dict, e: float, stop: str = "L3", target: str = "S", rr_min: float = 0.0) -> Optional[tuple]:
    """訊號＋成交價 → (停損, 目標)；不能做回 None。stop：L3／HL（墊高低點）；target：O＝原始目標、S＝結構目標（H0／前高）、2R＝固定 2 倍停損"""
    S = sg["L3"]
    if stop == "HL":
        if sg.get("hl") is None:
            return None
        S = sg["hl"]
        if e <= S:
            return None
        S = min(S, e - MIN_RISK * abs(e))
    if e <= S:
        return None
    H0, H2 = sg["H0"], sg["H2"]
    if target == "2R":
        T = e + 2 * (e - S)
    else:
        if sg["kind"] == "E60":
            T = sg["far"] if sg["far"] is not None else H0 + (H0 - sg["L3"])
        elif target == "S":
            T = H0
        else:
            xs = (sg["z"][0.5][1], H2, H0) if sg["kind"] == "E15" else (H2, H0)
            T = min((x for x in xs if x > e), default=None)
        if T is None or T <= e:
            return None
    if (T - e) / (e - S) < rr_min - 1e-9:
        return None
    return float(S), float(T)
