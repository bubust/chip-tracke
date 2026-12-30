"""B283 用戶 12/31：「12345 的話 12 不做，純觀察，看看力道如何；如果多方強勁，那就 3 的時候進場」（純函式，網站和研究共用同一套定義）
- 起點 X：轉折比上一個同邊的轉折更低（做空：更高）＝新的起點。
- 第 1 浪 X→Y、第 2 浪 Y→Z（沒破 X）；Z 被確認（只用收完的 K 棒）那一刻起＝第 3 浪可能開始。
- 力道（用戶自己的「力道分析」）：第 1 浪比前一段長 1.1 倍以上、第 2 浪回不到第 1 浪的一半。兩個都有＝強，一個＝中，都沒有＝弱。
- 2020～2023 測過：力道強的沒有比弱的好，照做也沒賺 → 網站只標出現在走到哪裡（△），不是叫人下單。研究在 research/b283（研究分支）。"""
from __future__ import annotations

from typing import Optional

import numpy as np

from . import engine as E
from . import force as FO

SHALLOW = 0.5                      # 第 2 浪回不到第 1 浪的一半＝回檔淺
FORCE = {2: "強", 1: "中", 0: "弱"}
PAD, LO, HI = 10, 50, 1000         # 停損＝第 2 浪終點再過去 10 點，最少 50、最多 1,000 點（跟測試一樣）
FIRST = 200                        # 第一張先走的點數（用戶的兩張單）


def grade(r1: float, r2: float) -> int:
    return int(r1 > FO.STRONG) + int(r2 < SHALLOW)


def pair(p5: list) -> Optional[dict]:
    """五個連續轉折 [O2, P, X, Y, Z] 是不是一組完整的第 1、2 浪；是 → {g, P, X, Y, Z, r1, r2, force}"""
    o2, P, X, Y, Z = p5
    g = 1 if Z["t"] == "L" else -1
    if not (g * (o2["p"] - X["p"]) > 0 and g * (Z["p"] - X["p"]) > 0):
        return None
    l0, l1, l2 = abs(P["p"] - X["p"]), abs(Y["p"] - X["p"]), abs(Y["p"] - Z["p"])
    if min(l0, l1, l2) <= 0:
        return None
    r1, r2 = l1 / l0, l2 / l1
    return {"g": g, "P": P, "X": X, "Y": Y, "Z": Z, "r1": r1, "r2": r2, "force": grade(r1, r2)}


def _start(p3: list) -> Optional[int]:
    """[O2, P, X]：X 是不是新的起點；是 → 方向（+1 從新低往上、-1 從新高往下）"""
    g = 1 if p3[2]["t"] == "L" else -1
    return g if g * (p3[0]["p"] - p3[2]["p"]) > 0 else None


def read(h, l, piv: list, t: Optional[int] = None, price: Optional[float] = None) -> Optional[dict]:
    """第 t 根收完看得到的位置（price＝現價，只拿來看破了沒）。
    wave：1／2＝第 1、2 浪還在走（只看不做）；3＝第 2 浪已經確認走完；0＝看不出新的第 1 浪。broken＝起點（或第 2 浪終點）破了"""
    h, l = np.asarray(h, float), np.asarray(l, float)
    t = len(h) - 1 if t is None else t
    ps = [p for p in piv if p["ci"] <= t]
    if len(ps) < 5:
        return None

    def far(p, side):                                     # p 之後往 side 方向最遠走到哪（含現價）
        seg = h[p["i"] + 1:t + 1] if side > 0 else l[p["i"] + 1:t + 1]
        xs = ([float(seg.max() if side > 0 else seg.min())] if len(seg) else []) + ([float(price)] if price else [])
        return (max(xs) if side > 0 else min(xs)) if xs else p["p"]

    a = pair(ps[-5:])
    if a:
        g, z, one = a["g"], a["Z"]["p"], abs(a["Y"]["p"] - a["X"]["p"])
        return {**a, "wave": 3, "one": one, "two": abs(a["Y"]["p"] - z), "ref": z, "broken": g * (far(a["Z"], -g) - z) <= 0,
                "passed": g * (far(a["Z"], g) - a["Y"]["p"]) > 0, "stop": z - g * PAD, "full": z + g * one,
                "age": t - a["Z"]["ci"], "best": far(a["Z"], g)}
    o2, P, X, Y = ps[-4:]
    g = _start([o2, P, X])
    if g:
        low = far(Y, -g)
        if g * (low - X["p"]) > 0:
            l0, l1, l2 = abs(P["p"] - X["p"]), abs(Y["p"] - X["p"]), abs(Y["p"] - low)
            return {"wave": 2, "g": g, "P": P, "X": X, "Y": Y, "one": l1, "two": l2, "r1": l1 / l0 if l0 else 0.0, "r2": l2 / l1 if l1 else 9.0,
                    "force": grade(l1 / l0 if l0 else 0.0, l2 / l1 if l1 else 9.0), "ref": X["p"], "broken": False, "now": low}
    g = _start(ps[-3:])
    if g:
        P, X = ps[-2:]
        top, l0 = far(X, g), abs(P["p"] - X["p"])
        return {"wave": 1, "g": g, "P": P, "X": X, "one": abs(top - X["p"]), "two": 0.0, "r1": abs(top - X["p"]) / l0 if l0 else 0.0, "r2": None,
                "force": None, "ref": X["p"], "broken": g * (far(X, -g) - X["p"]) <= 0, "now": top}
    return {"wave": 0, "g": 0, "force": None, "broken": False}


def risk(entry: float, g: int, z: float) -> float:
    """停損離進場幾點"""
    return float(min(max(g * (entry - z) + PAD, LO), HI))


def words(s: Optional[dict]) -> dict:
    """白話：在第幾浪、該觀察還是可以準備、為什麼"""
    if not s:
        return {"now": "資料還不夠", "act": "觀察", "why": ""}
    if not s["wave"]:
        return {"now": "還沒有新的第 1 浪", "act": "觀察", "why": "最近的高低點都沒有創新低或新高，等新的起點"}
    d, rev = ("往上", "往下") if s["g"] > 0 else ("往下", "往上")
    r1 = f"第 1 浪是前一段的 {s['r1']:.2f} 倍" + ("（夠強）" if s["r1"] > FO.STRONG else "（要 1.1 倍以上才算強）")
    if s["wave"] == 1:
        if s["broken"]:
            return {"now": f"{d}的第 1 浪作廢", "act": "觀察", "why": "起點破了，等新的起點"}
        return {"now": f"{d}的第 1 浪", "act": "觀察", "why": f"還在走，目前{r1}"}
    r2 = f"第 2 浪回了 {s['r2'] * 100:.0f}%" + ("（淺）" if s["r2"] < SHALLOW else "（超過一半，太深）")
    if s["wave"] == 2:
        return {"now": f"{d}的第 2 浪（正在{rev}回）", "act": "觀察", "why": f"{r1}、{r2}；破起點就作廢"}
    if s["broken"]:
        return {"now": f"{d}的第 3 浪沒走成", "act": "觀察", "why": "第 2 浪的終點破了，等下一組"}
    if s["force"] < 2:
        return {"now": f"{d}的第 3 浪", "act": "觀察", "why": f"力道{FORCE[s['force']]}：{r1}、{r2}"}
    if s["passed"]:
        return {"now": f"{d}的第 3 浪（已經過第 1 浪終點）", "act": "不追", "why": f"力道強，但已經走了一段：{r1}、{r2}"}
    if s["age"]:                                          # 測的是「確認後的下一根開盤就進」，晚了就不是同一件事
        return {"now": f"{d}的第 3 浪", "act": "不追", "why": f"力道強，但 {s['age']} 根 K 棒以前就確認了，現在才進沒測過：{r1}、{r2}"}
    return {"now": f"{d}的第 3 浪剛開始", "act": "條件符合", "why": f"力道強：{r1}、{r2}"}


def at(h, l, c, tf, cfg: Optional[dict] = None, price: Optional[float] = None, piv: Optional[list] = None) -> Optional[dict]:
    """一個週期：收完的 K 棒 → 現在的位置（tf＝5／15／30／60 或 'D'）。門檻：分 K 用網站那個週期的設定、日 K 用力道分析的"""
    from . import intraday as I
    if piv is None:
        piv = FO.pivots(h, l, c) if tf == "D" else E.zigzag(h, l, I.theta(np.asarray(h, float), np.asarray(l, float), np.asarray(c, float), cfg or I.TF[15 if tf == 5 else tf]["cfg"]))
    return read(h, l, piv, price=price)


# 2020-06～2023 測過：力道強、第 2 浪確認的下一根開盤進，兩張單（第一張 200 點走、第二張守成本），成績＝兩張合計每筆幾點（扣成本，照 38,306 點換算）。
# left＝等確認以後才進，第 3 浪最多還剩幾點（中位數）；stop＝停損離進場幾點（中位數）。數字來自研究分支 research/b283/results_site
BT = {"5": {"n": 348, "pts": -8, "weak": 7, "left": 81, "stop": 127}, "15": {"n": 252, "pts": -18, "weak": 18, "left": 86, "stop": 136},
      "30": {"n": 137, "pts": -16, "weak": -6, "left": 107, "stop": 178}, "60": {"n": 90, "pts": -67, "weak": 15, "left": 153, "stop": 237},
      "D": None, "all": {"n": 560, "pts": -15, "weak": 4}}
NAMES = {"5": "5 分", "15": "15 分", "30": "30 分", "60": "60 分", "D": "日 K"}


def table(reads: dict, price: float) -> dict:
    """{週期: (read 的結果, 轉折時間 → 白話)} → 給網頁的一張表。現在該觀察還是條件符合、停損放哪、破哪裡作廢"""
    rows = []
    for k, nm in NAMES.items():
        if k not in reads:
            continue
        s, lab = reads[k]
        w = words(s)
        r = {"tf": k, "name": nm, **w, "wave": s["wave"] if s else None, "g": s["g"] if s else 0, "bt": BT.get(k)}
        if s and s["wave"]:
            r.update({"pts": [{"n": n, "p": round(s[q]["p"]), "t": lab(s[q]["i"])} for q, n in (("X", "起點"), ("Y", "第 1 浪終點"), ("Z", "第 2 浪終點")) if q in s],
                      "ref": round(s["ref"]), "force": FORCE.get(s["force"])})
            if w["act"] == "條件符合":
                d, g = risk(price, s["g"], s["ref"]), s["g"]
                r.update({"stop": round(price - g * d), "risk": round(d), "first": round(price + g * FIRST), "full": round(s["full"])})
        rows.append(r)
    ok = [r["name"] for r in rows if r["act"] == "條件符合"]
    return {"rows": rows, "ok": ok, "all": BT["all"]}
