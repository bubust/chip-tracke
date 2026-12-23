"""B131 推演引擎：把她的方法寫成只看轉折的規則（research/b131/PLAN.md §3，2026-11-27 寫死）。純函式，不碰網路、資料庫、日期。

R0 轉折｜R1 併段｜R2 重疊線｜R3 回撤｜R3b 母級｜R4 等幅｜R5 均線｜R6 起推底座｜R7 箱體｜R8 套牢區
沒有任何一條用到她的數字或日期；網站之後用同一份。"""
from __future__ import annotations

from typing import Optional

import numpy as np

from . import engine as E
from . import volume as VO

RET = (0.236, 0.382, 0.5, 0.618, 0.786)
RET3 = (0.382, 0.5, 0.618)
TAIL = 6                       # 結構從併段後最近 6 個轉折裡找最新的極端點


def _pt(q: dict) -> dict:
    return {"i": q["i"], "p": float(q["p"]), "t": q["t"]}


def merge_all(piv: list) -> list:
    """R1 併段：H a、L b、H c、L d、H e、L x——c 沒過 a、d 破 b、x 又破 d，且 b→c 反彈 < a→b 的一半 → 拿掉 b、c（方向相反同理）；
    整串反覆做到不能再併"""
    q = [_pt(x) for x in piv]
    changed = True
    while changed:
        changed = False
        for k in range(len(q) - 6, -1, -1):
            a, b, c, d, e, x = q[k:k + 6]
            if not (a["t"] == c["t"] == e["t"] != b["t"] == d["t"] == x["t"]):
                continue
            s = 1 if a["t"] == "H" else -1
            if (d["p"] - x["p"]) * s <= 0 or (a["p"] - c["p"]) * s <= 0 or (b["p"] - d["p"]) * s <= 0:
                continue
            if abs(c["p"] - b["p"]) >= 0.5 * abs(a["p"] - b["p"]):
                continue
            del q[k + 1:k + 3]
            changed = True
            break
    return q


def daily_pivots(h, l, c, deg: str = "small") -> list:
    """最後一根收盤時看得到的轉折（確認過的＋進行中的極值）"""
    h, l, c = (np.asarray(x, dtype=float) for x in (h, l, c))
    piv = E.zigzag(h, l, E.thresholds(h, l, c, deg))
    conf, tent = E.state_at(piv, h, l, len(c) - 1)
    return conf + ([tent] if tent else [])


def structure(m: list, h, l, price: float) -> Optional[dict]:
    """併段後的轉折 m → T、L1、H2、X（X＝最近 6 個轉折裡最新的極端點）、d（H2→X 的方向）、rb（X 之後反向走到哪）"""
    if len(m) < 4:
        return None
    tail = m[-TAIL:]
    hi = max(tail, key=lambda q: q["p"])
    lo = min(tail, key=lambda q: q["p"])
    X = hi if hi["i"] > lo["i"] else lo
    k = next(j for j in range(len(m)) if m[j]["i"] == X["i"] and m[j]["t"] == X["t"])
    if k < 3:
        return None
    T, L1, H2 = m[k - 3], m[k - 2], m[k - 1]
    d = 1 if X["t"] == "H" else -1
    h, l = np.asarray(h, dtype=float), np.asarray(l, dtype=float)
    after = slice(X["i"] + 1, len(h))
    if after.start < len(h):
        rb = float(np.min(l[after])) if d > 0 else float(np.max(h[after]))
        rb_i = X["i"] + 1 + int(np.argmin(l[after]) if d > 0 else np.argmax(h[after]))
    else:
        rb, rb_i = float(price), X["i"]
    if (rb - price) * d > 0:                                          # 現價比 rb 更反向（盤中延伸）
        rb = float(price)
    return {"T": T, "L1": L1, "H2": H2, "X": X, "d": d, "rb": rb, "rb_i": rb_i, "k": k,
            "beyond": (X["p"] - L1["p"]) * d > 0}


def _ret(a: float, b: float, rs=RET) -> list:
    """a→b 這段的回撤價位（從 b 往 a 回 r）"""
    return [(b - r * (b - a), r) for r in rs]


def _ma(c, n: int) -> Optional[float]:
    c = np.asarray(c, dtype=float)
    return float(np.mean(c[-n:])) if len(c) >= n else None


def third_leg(piv: list, a_p: float, sgn: int) -> Optional[dict]:
    """B139 R10 第 3 段量度（純函式）：piv＝下一級轉折 [{p, t, i}]（舊→新）；a_p＝這一段的起點價、sgn＝這一段的方向（+1 往上）。
    第 1 小段終點 b1＝起點之後第一個同方向轉折；第 2 小段終點 c1＝b1 之後最深、沒越過起點的反向轉折；
    第 3 小段量度＝c1 ± 1、1.618 倍 |b1−起點|（艾略特第 3 浪常見倍數）。條件不合回 None"""
    y_ = lambda p: sgn * p                                            # noqa: E731
    ka = max((k for k, q in enumerate(piv) if abs(q["p"] - a_p) <= 0.0005 * a_p), default=None)
    if ka is None:
        return None
    after = piv[ka + 1:]
    want = "H" if sgn > 0 else "L"
    kb = next((k for k, q in enumerate(after) if q["t"] == want), None)
    if kb is None:
        return None
    b1 = after[kb]
    cs = [q for q in after[kb + 1:] if q["t"] != want]
    if not cs or any(y_(q["p"]) <= y_(a_p) for q in cs):
        return None
    c1 = min(cs, key=lambda q: y_(q["p"]))
    L1_ = abs(b1["p"] - a_p)
    return {"b1": b1["p"], "c1": c1["p"], "targets": [(k_, round(c1["p"] + sgn * k_ * L1_, 2)) for k_ in (1.0, 1.618)]}


def exp_flat(piv: list, guard: Optional[float] = None, scan: bool = False) -> Optional[dict]:
    """B145 R12 擴張平台（她 12/3；純函式，只看轉折）：piv＝轉折 [{p, t}]（舊→新，含暫定）。
    最後一點（或倒數第二點，後面已經有一段反彈）往回連續四點 T、A、B、C：B 越過 T（穿頭）、越過的幅度 ≤ T→A 的 0.382（b ≤ 1.382 倍 a，
    艾略特擴張平台常見比例）、C 越過 A（破底）；guard＝C 不能碰的價（第 1 小段終點，碰到＝重疊、不是 (4)）。
    B148 scan（v7，她 12/4）：平台走完、後面又多了轉折也要認得——往前找最近 12 個轉折裡最新的平台，C 之後同向的低點都沒破 C 才算；
    多回 foot（C 之後最新的較高低點＝右腳，她 41,033）、hi_after（C 之後的最高點）。
    回 {T, A, B, C, d（T 是高點＝+1）, r: {0.5, 0.618, 0.786: B→C 的反彈關卡}, after（C 之後已經有反彈）}；不是回 None"""
    n = len(piv)
    for e in (range(n - 1, max(2, n - 13), -1) if scan else (n - 1, n - 2)):
        if e < 3:
            continue
        if scan and any((1 if piv[e]["t"] == "L" else -1) * (q["p"] - piv[e]["p"]) <= 0 for q in piv[e + 1:] if q["t"] == piv[e]["t"]):
            continue                                                  # C 之後被破了＝這個平台不算了
        T, A, B, C = piv[e - 3:e + 1]
        if T["t"] != B["t"] or A["t"] != C["t"] or T["t"] == A["t"]:
            continue
        s = 1 if T["t"] == "H" else -1
        a = s * (T["p"] - A["p"])
        over = s * (B["p"] - T["p"])
        if a <= 0 or not 0 < over <= 0.382 * a or s * (C["p"] - A["p"]) >= 0:
            continue
        if guard is not None and s * (C["p"] - guard) <= 0:
            continue
        bc = abs(B["p"] - C["p"])
        lows_ = [q["p"] for q in piv[e + 1:] if q["t"] == C["t"]]
        highs_ = [q["p"] for q in piv[e + 1:] if q["t"] == B["t"]]
        return {"T": T["p"], "A": A["p"], "B": B["p"], "C": C["p"], "d": s,
                "r": {k: round(C["p"] + s * k * bc, 2) for k in (0.5, 0.618, 0.786)}, "after": e < n - 1,
                "foot": lows_[-1] if lows_ else None, "hi_after": (max if s > 0 else min)(highs_) if highs_ else None}
    return None


def grp_check(T: float, L1: float, H2: float, X: float, piv: list, ratio: float = 0.5) -> Optional[dict]:
    """B148 R13 級數歸屬（她 12/4；純函式）：三段結構 T→L1→H2→X（例：33,719→40,900→35,933→42,541），X 之後最深的回落
    跟第 2 段 L1→H2 比：不到 ratio 倍、或跌進第 1 段頂 L1（重疊）＝還在 H2 起這一段裡面，不是大一級的第 4 段。piv＝X 之後的轉折也在裡面"""
    s = 1 if X > H2 else -1
    kx = max((k for k, q in enumerate(piv) if abs(q["p"] - X) <= 0.0005 * abs(X)), default=None)
    if kx is None:
        return None
    lows = [q["p"] for q in piv[kx + 1:] if q["t"] == ("L" if s > 0 else "H")]
    if not lows:
        return None
    lo = (min if s > 0 else max)(lows)
    w2, dd = abs(L1 - H2), abs(X - lo)
    if not w2:
        return None
    return {"X": X, "lo": lo, "drop": dd, "w2": w2, "frac": round(dd / w2, 3), "overlap": s * (lo - L1) < 0, "L1": L1, "H2": H2, "d": s,
            "inside": dd < ratio * w2 or s * (lo - L1) < 0}


def grp_text(g: Optional[dict]) -> str:
    if not g:
        return ""
    f = lambda x: f"{x:,.0f}"                                         # noqa: E731
    if not g["inside"]:
        return (f"{f(g['X'])}→{f(g['lo'])} 回落 {f(g['drop'])} 點，有第 2 段 {f(g['L1'])}→{f(g['H2'])}（{f(g['w2'])} 點）的 {g['frac'] * 100:.0f}%、沒跌進 {f(g['L1'])}"
                f"＝可以當大一級的第 4 段看")
    return (f"{f(g['X'])}→{f(g['lo'])} 回落 {f(g['drop'])} 點，只有第 2 段 {f(g['L1'])}→{f(g['H2'])}（{f(g['w2'])} 點）的 {g['frac'] * 100:.0f}%"
            + (f"、而且跌進第 1 段頂 {f(g['L1'])}（重疊）" if g["overlap"] else "")
            + f"＝還在 {f(g['H2'])} 起這一段裡面，不是大一級的第 4 段；要等過 {f(g['X'])} 之後出現跟第 2 段相當的回落，才拿 {f(g['L1'])} 驗大一級第 4 段")


def abc_pull(st: Optional[dict], alt: Optional[dict], price: float, base: Optional[float] = None, min_back: float = 0.236) -> Optional[dict]:
    """B163 R14 三段走完後的壓回（她 12/8；純函式）：主結構 st（例：50,265→37,694→44,911→33,719）之後的反向段走完（33,719→42,587，
    中間有起推底座 35,933＝內部起漲底線），現價從反向段的頂往回走了至少 min_back 倍 → 小 A 段走完、頂起 B-b 壓回 vs 主結構的 C-3。
    反向段用換組三段 alt（方向跟 st 相反才用；有第 1 段終點），沒有就用 st 的 X→rb＋起推底座 base。回價位（PLAN-B163 §2）"""
    if not st or not st.get("beyond"):
        return None
    if alt and alt["d"] == -st["d"]:
        s = alt["d"]
        T, A, B, X = (float(alt[k]["p"]) for k in ("T", "L1", "H2", "X"))
        if s * (X - A) <= 0:
            return None
    else:
        s = -st["d"]
        T, X, A = float(st["X"]["p"]), float(st["rb"]), None
        if base is None or not (s * (base - T) > 0 and s * (X - base) > 0) or s * (X - float(st["L1"]["p"])) <= 0:
            return None                                               # 要有內部起漲底線、而且反向段越過主結構的重疊線
        B = float(base)
    span = abs(X - T)
    back = s * (X - price)
    if not span or back < min_back * span or s * (price - X) > 0:
        return None
    z5, z618 = X - s * 0.5 * span, X - s * 0.618 * span
    nk = float(st["L1"]["p"])
    neck = nk if s * (nk - B) > 0 and s * (z5 - nk) >= 0 else z618
    mT, mX = float(st["T"]["p"]), float(st["X"]["p"])
    relief = mX + 0.382 * (mT - mX)
    y = lambda p: s * p                                               # noqa: E731
    state = ("relief" if y(price) >= y(relief) else "first" if y(price) > y(z5) else "core" if y(price) >= y(min(z618, neck, key=y))
             else "deep" if y(price) >= y(B) else "break")
    return {"d": s, "T": T, "A": A, "B": B, "X": X, "z5": round(z5, 2), "z618": round(z618, 2), "neck": round(neck, 2), "base": B,
            "relief": round(relief, 2), "c3": T, "back": round(back / span, 3), "state": state, "mT": mT, "mX": mX}


def bb_sub_points(piv: list, X: float, s: int = 1, flat: bool = False) -> Optional[dict]:
    """B176 R15 B-b 內部 a、b（純函式；舊版 stock_wave 跟引擎共用）。piv＝轉折（含暫定，舊→新），X＝反向段的頂（42,587），s＝1 往下壓回。
    D＝X 之後最深的低點。候選：D 之前的每個高點 H，a＝H 之前到目前為止的最低點，要佔 X→D 跌幅一半以上（B-b-a＝主要的第一段，
    不是途中 40,408→41,176 那種小波）、H−a ≥ 0.236 倍 X−a、H 比 X 低；取反彈最大的那組＝(a, b)。D 比 a 再低 0.3% 以上＝B-b-c 進行中；
    否則 a＝D、b＝D 之後最高的高點（還在 B-b-b，或 c 剛開始）。
    flat（B185 她 12/13，v10 起）：① 後面的低點只比目前的 a 再低不到 0.3% 不算新低（38,326 之後 12/9 的 38,281 只低 45 點＝橫盤穿頭的 B-b-b 裡面）；
    ② 照時間順序挑「反彈最大」的 (a, b)，但 b 之後走出 c-1、c-2（中間至少一組低、高點）再跌到「b − 0.618 倍 B-b-a」（B-b-c 至少 0.618 倍 a）
    就定案，之後的反彈（c-4）不能再換掉它；一路直接跌下去（像 41,176→38,326）不定案（那是 B-b-a 裡面的小波）。
    （寫程式時用合成資料看到：c-4 反彈比 B-b-b 大、c-5 又破底時，原本的挑法會把 c-4 當成 B-b-b；改「第一個合格的」又會在網站的細轉折
    把 38,992→39,845 那個小反彈當 B-b-b → 改成定案法）"""
    tx, ta = ("H", "L") if s > 0 else ("L", "H")
    y = lambda p: s * p                                               # noqa: E731  往上為正
    kx = max((k for k, q in enumerate(piv or []) if q["t"] == tx and abs(q["p"] - X) <= 0.0005 * abs(X)), default=None)
    if kx is None:
        return None
    af = piv[kx + 1:]
    lows = [k for k, q in enumerate(af) if q["t"] == ta]
    if not lows:
        return None
    kd = min(lows, key=lambda k: (y(af[k]["p"]), -k))
    D = float(af[kd]["p"])
    if flat:
        best, run, frozen, kb_ = None, None, False, None
        for k, q in enumerate(af):
            if q["t"] == ta:
                if run is None or y(q["p"]) < y(run) - 0.003 * abs(run):
                    run = q["p"]
                if best and not frozen and k - kb_ >= 3 and y(q["p"]) <= y(best[1]) - 0.618 * (y(X) - y(best[0])):
                    frozen = True                                     # b 之後至少 c-1 低、c-2 高，再跌到 0.618 倍
            elif run is not None and not frozen and y(X) - y(q["p"]) > 0:
                leg, reb = y(X) - y(run), y(q["p"]) - y(run)
                if leg >= 0.5 * (y(X) - y(D)) and reb >= 0.236 * leg and (best is None or reb > best[2]):
                    best, kb_ = (float(run), float(q["p"]), reb), k
        if best:
            return {"a": best[0], "b": best[1], "broke": y(D) < y(best[0]) - 0.003 * abs(best[0])}
        hs = [q["p"] for q in af[kd + 1:] if q["t"] == tx and y(X) - y(q["p"]) > 0]
        return {"a": D, "b": float(max(hs, key=y)) if hs else None, "broke": False}
    best, run, kr = None, None, None
    for k in range(kd):
        q = af[k]
        if q["t"] == ta:
            if run is None or y(q["p"]) < y(run):
                run, kr = q["p"], k
        elif run is not None and y(X) - y(q["p"]) > 0:
            leg, reb = y(X) - y(run), y(q["p"]) - y(run)
            if leg >= 0.5 * (y(X) - y(D)) and reb >= 0.236 * leg and (best is None or reb > best[2]):
                best = (float(run), float(q["p"]), reb, kr)
    if best and y(D) < y(best[0]) - 0.003 * abs(best[0]):
        return {"a": best[0], "b": best[1], "broke": True}
    hs = [q["p"] for q in af[kd + 1:] if q["t"] == tx and y(X) - y(q["p"]) > 0]
    return {"a": D, "b": float(max(hs, key=y)) if hs else None, "broke": False}


def abc_sub(ab: dict, piv: list, price: float, flat: bool = False) -> Optional[dict]:
    """B176 R15 B-b 內部 a-b-c（她 12/11「追蹤 B-b-c」）：a、b 用 bb_sub_points；現價穿過 a＝B-b-c 進行中。
    量度：B-b-c＝0.618／1 倍 B-b-a（從 b 量）。flat＝B185 v10 起（只低不到 0.3% 不算新低）"""
    s, X = ab["d"], ab["X"]
    pt = bb_sub_points(piv, X, s, flat=flat)
    if not pt:
        return None
    a = pt["a"]
    out = {"a": a, "b": None, "c618": None, "c100": None, "broke": s * (price - a) < 0}
    if pt["b"] is not None:
        b = pt["b"]
        leg = abs(X - a)
        out.update(b=b, c618=round(b - s * 0.618 * leg, 2), c100=round(b - s * leg, 2))
    return out


def bbc_five(piv: list, X: float, s: int = 1, price: Optional[float] = None, relief: Optional[float] = None,
             strict: bool = False) -> Optional[dict]:
    """B185 R16 B-b-c 內部五段（她 12/13；純函式，舊版 stock_wave 跟引擎共用）。piv＝60 分轉折（含暫定，舊→新），X＝反向段的頂，s＝1 往下壓回。
    a、b 用 bb_sub_points(flat)；B-b-c 已經穿過 a（再低 0.3% 以上）才算：
    c-1＝b 之後第一個低點；之後最深的低點 m，c-1 到 m 之間最高的高點＝c-2（要比 b 低）；m 之後出現反彈 ≥ 0.236 倍 c-2→m 的高點＝c-4 開始，
    m 就固定成 c-3（D）；之後再破 D 的低點＝c-5。沒有 c-1、c-2（一路跌下來）就只用 b→D。
    價位：X→D 整段的 0.382（轉浪線）／0.5（B-b-d 目標）／0.618（提前進 B-C）；b→D、c-2→D 的 0.382／0.5／0.618＝c-4 三道關；轉浪線另含 c-1 低點。
    state：c3＝還在低點附近；c4＝從 D 彈回 ≥ 0.236 倍（c-2 或 b）→D；c5＝c-4 高點之後回落 ≥ 0.382 倍（或破 D）；fake＝c-5 破 D 又站回 D（假破底）；
    turned＝站上轉浪線上緣（B-b-c 走完、轉 B-b-d）；bc＝連 X→D 0.618 跟降溫線 relief 都站上（提前進 B-C）
    B187 她 12/15（v11）：tn＝c-5 破 D 的新低時，X→c-5 低點的 0.382／0.5／0.618（R17）；strict＝假破底要 c-5 低點被轉折確認（後面還有轉折）
    而且回到 D 之上，不然還是 c5（她 12/15 破 36,180 到 36,013、彈回 36,2xx，還在空、看更低）"""
    tx, ta = ("H", "L") if s > 0 else ("L", "H")
    y = lambda p: s * p                                               # noqa: E731  往上為正（s＝1：壓回後的反彈往上）
    pt = bb_sub_points(piv, X, s, flat=True)
    if not pt or not pt["broke"] or pt["b"] is None:
        return None
    a, b = pt["a"], pt["b"]
    kx = max(k for k, q in enumerate(piv) if q["t"] == tx and abs(q["p"] - X) <= 0.0005 * abs(X))
    kb = max((k for k, q in enumerate(piv) if k > kx and q["t"] == tx and q["p"] == b), default=None)
    if kb is None:
        return None
    af = [(k, float(q["p"]), q["t"]) for k, q in enumerate(piv) if k > kb]
    if not any(t_ == ta for _, _, t_ in af):
        return None
    k1 = next(k for k, _, t_ in af if t_ == ta)
    c1v = next(p for k, p, t_ in af if k == k1)
    m, km, D, c2, h4, c5, kc5 = None, None, None, None, None, None, None
    for k, p, t_ in af:
        if t_ == ta:
            if D is None:
                if m is None or y(p) < y(m):
                    m, km = p, k
            elif y(p) < y(D) and (c5 is None or y(p) < y(c5)):
                c5, kc5 = p, k
        elif D is None:
            if m is not None and km > k1:
                hs = [p_ for k_, p_, t2 in af if k1 < k_ < km and t2 == tx and y(p_) < y(b)]
                if hs and y(p) - y(m) >= 0.236 * (y(max(hs, key=y)) - y(m)):
                    D, c2, h4 = m, max(hs, key=y), p
        elif c5 is None and y(p) > y(h4):
            h4 = p
    if D is None:                                                     # c-4 還沒出現：最深的低點先當 c-3
        D = m
        hs = [p_ for k_, p_, t2 in af if k1 < k_ < km and t2 == tx and y(p_) < y(b)] if km > k1 else []
        c2 = max(hs, key=y) if hs else None
        h4s = [p_ for k_, p_, t2 in af if k_ > km and t2 == tx]
        h4 = max(h4s, key=y) if h4s else None
    five = c2 is not None and y(D) < y(c1v)
    c1 = c1v if five else None
    if not five:
        c2 = None
    rt = lambda hi, k: round(D + k * (hi - D), 2)                     # noqa: E731  從 D 往 hi 回 k 倍
    R = (0.382, 0.5, 0.618)
    t = {k: rt(X, k) for k in R}
    gc = {k: rt(b, k) for k in R}
    g3 = {k: rt(c2, k) for k in R} if c2 is not None else None
    turn = sorted([t[0.382]] + ([c1] if c1 is not None else []), key=y)
    ref = c2 if c2 is not None else b
    st = None
    if price is not None:
        p = float(price)
        up = y(p) - y(D)
        if relief is not None and y(p) >= max(y(t[0.618]), y(relief)):
            st = "bc"
        elif y(p) >= y(turn[-1]):
            st = "turned"
        elif c5 is not None and up >= 0 and (not strict or kc5 < len(piv) - 1):
            st = "fake"
        elif c5 is not None and up >= 0:
            st = "c5"
        elif up < 0:
            st = "c5" if h4 is not None else "c3"
        elif h4 is not None and y(h4) - y(D) >= 0.236 * (y(ref) - y(D)) and y(h4) - y(p) >= 0.382 * (y(h4) - y(D)):
            st = "c5"
        elif up >= 0.236 * (y(ref) - y(D)):
            st = "c4"
        else:
            st = "c3"
    tn = {k: round(c5 + k * (X - c5), 2) for k in R} if c5 is not None else None
    hc5 = next((float(piv[j]["p"]) for j in range(kc5 - 1, -1, -1) if piv[j]["t"] == tx), None) if kc5 is not None else None   # B190：c-5 新低前一個高點
    return {"a": a, "b": b, "D": D, "c1": c1, "c2": c2, "five": five, "t": t, "gc": gc, "g3": g3,
            "turn": (turn[0], turn[-1]), "h4": h4, "c5": c5, "tn": tn, "hc5": hc5, "state": st}


def wall618(piv: list, s: int = 1) -> Optional[dict]:
    """B187 R18 撞牆區（她 12/15「36,285～36,365 撞牆，看當下轉弱條件再來空」；純函式，舊版 stock_wave 跟引擎共用）。
    piv＝15 分轉折（含暫定，舊→新）。s＝1（往下走、看上方的牆）：最近一個低點 L 前面兩個一路降低的反彈高點 H1＞H2，
    而且 L 是 H1 之後最低的 → L＋0.618×(H−L) 兩個；s＝-1 反過來（最近一個高點、前面兩個一路墊高的低點，各回 0.618）。
    回 {L, H:(H1, H2), z:(低, 高)} 或 None"""
    ta, tb = ("L", "H") if s > 0 else ("H", "L")
    y = lambda p: s * p                                               # noqa: E731  s＝1：往下為「低」
    kl = max((k for k, q in enumerate(piv) if q["t"] == ta), default=None)
    if kl is None:
        return None
    L = float(piv[kl]["p"])
    hs = [(k, float(q["p"])) for k, q in enumerate(piv[:kl]) if q["t"] == tb]
    if len(hs) < 2:
        return None
    (k1, h1), (_, h2) = hs[-2], hs[-1]
    if not (y(h1) > y(h2) > y(L)):
        return None
    if any(y(float(q["p"])) < y(L) for q in piv[k1:kl] if q["t"] == ta):
        return None
    z = sorted(round(L + 0.618 * (h - L), 2) for h in (h1, h2))
    return {"L": L, "H": (h1, h2), "z": (z[0], z[1])}


def fourth_leg(piv: list, s: int = 1) -> Optional[dict]:
    """B222 R20 最近一組分 K 推動的第 4 段反彈（她 12/23：40,074→39,514→39,916→38,053 之後的 (4)；純函式，舊版跟引擎共用）。
    s＝1（往下的推動、看上方）：最近的低點 L3，往回的反彈高點一路墊高到 H0（起點），H0 後面那個＝第 2 段高點 H2；
    兩段（H0→L3、H2→L3）各回 0.382／0.5／0.618。s＝-1 反過來。回 {L3, H0, H2, z:{r:(低, 高)}} 或 None"""
    ta, tb = ("L", "H") if s > 0 else ("H", "L")
    kl = max((k for k, q in enumerate(piv) if q["t"] == ta), default=None)
    if kl is None:
        return None
    while kl >= 2 and (float(piv[kl - 2]["p"]) - float(piv[kl]["p"])) * s < 0:   # 最近的低點只是墊高的那個 → 往回走到這組真正的最低點
        kl -= 2
    L3 = float(piv[kl]["p"])
    run = []                                                          # 由近到遠
    for k in range(kl - 1, -1, -1):
        p = float(piv[k]["p"])
        if piv[k]["t"] == ta:
            if (p - L3) * s < 0:                                      # 中間有更低的低點＝不是同一組
                break
            continue
        if run and (p - run[-1]) * s <= 0:
            break
        run.append(p)
    if len(run) < 2 or (run[0] - L3) * s <= 0:
        return None
    H0, H2 = run[-1], run[-2]
    return {"L3": L3, "H0": H0, "H2": H2,
            "z": {r: tuple(sorted(round(L3 + r * (h - L3), 2) for h in (H0, H2))) for r in (0.382, 0.5, 0.618)}}


def five_text(fv: Optional[dict], price: float, ab: Optional[dict] = None) -> str:
    """B185 R16 白話（引擎用）。B190：ab（R14）給了底線，c-5 刺破底線又站回＝B-B 有機會走完（她 12/15 晚），接 R19 的 B-C 目標帶"""
    if not fv:
        return ""
    f = lambda x: f"{x:,.0f}"                                         # noqa: E731
    sd = ab["d"] if ab else 1
    bend = (ab is not None and fv.get("c5") is not None and fv["state"] in ("c5", "fake")
            and sd * float(fv["c5"]) < sd * float(ab["base"]) <= sd * float(price))
    lo = lambda k: (min(fv["g3"][k], fv["gc"][k]), max(fv["g3"][k], fv["gc"][k])) if fv["g3"] else (fv["gc"][k], fv["gc"][k])   # noqa: E731
    gt = "／".join(f"{f(lo(k)[0])}～{f(lo(k)[1])}" if lo(k)[0] != lo(k)[1] else f(lo(k)[0]) for k in (0.382, 0.5, 0.618))
    path = (f"c-1 {f(fv['b'])}→{f(fv['c1'])}、c-2 →{f(fv['c2'])}、c-3 →{f(fv['D'])}" if fv["five"] else f"c {f(fv['b'])}→{f(fv['D'])}")
    now = {"c3": "還在低點附近", "c4": "c-4 反彈中（彈完還有 c-5）" if fv["five"] else "從低點反彈中", "c5": (f"c-5 壓回中：已跌破 c-3 {f(fv['D'])} 到 {f(fv['c5'])}（整段 0.382／0.5／0.618＝{f(fv['tn'][0.382])}／{f(fv['tn'][0.5])}／{f(fv['tn'][0.618])}；"
                   f"要 60 分彈出一段、回到 {f(fv['D'])} 之上才算假破底）" if fv.get("c5") and fv.get("tn") else "c-4 彈完、c-5 壓回測底中"),
           "fake": f"c-5 破 {f(fv['D'])} 到 {f(fv['c5'] or fv['D'])} 又站回（假破底，看能不能築 B-B 第二隻腳）",
           "turned": "站上轉浪線（要 60 分站穩、回踩不破才算 B-b-c 走完）", "bc": "連提前進 B-C 的線都站上"}.get(fv["state"] or "", "")
    if bend:                                                          # B190 R19
        lb, ba, X = float(fv["c5"]), abs(float(ab["X"]) - float(ab["T"])), float(ab["X"])
        now = (f"c-5 刺破底線 {f(ab['base'])} 到 {f(lb)} 又站回＝B-B 有機會在 {f(lb)} 走完（站穩才更確認）；B-C 第一層 {f(lb + sd * 0.382 * ba)}～{f(lb + sd * 0.5 * ba)}"
               f"（B-A 的 0.382～0.5 倍）、第二層從 B-B 回撤 0.786 {f(lb + 0.786 * (X - lb))} 起（R19 △）")
    return (f"；B-b-c 內部：{path}，現在 {now}；三道關（0.382／0.5／0.618）{gt}；轉浪線 {f(fv['turn'][0])}～{f(fv['turn'][1])}（站穩＝B-b-c 走完、轉 B-b-d 往 "
            f"{f(fv['t'][0.5])}～{f(fv['b'])}），{f(fv['t'][0.618])} 以上才提前進 B-C（R16 △）")


def abc_text(ab: Optional[dict], price: float) -> str:
    if not ab:
        return ""
    f = lambda x: f"{x:,.0f}"                                         # noqa: E731
    dn = "壓回" if ab["d"] > 0 else "反彈"
    brk, rec = ("實體跌破", "反抽站不回") if ab["d"] > 0 else ("實體突破", "回測跌不回")
    now = {"relief": f"已經回到降溫線 {f(ab['relief'])} 的另一邊＝主結構 C-3 的威脅大降",
           "first": f"第一腿{dn}還在走、還沒進核心區",
           "core": f"進了核心區，看能不能逐步止穩、轉入 a-b-c 反覆震盪",
           "deep": f"穿過核心區、還沒破底線 {f(ab['base'])}",
           "break": f"破了底線 {f(ab['base'])}——{rec} {f(ab['neck'])} 就要面對 C-3"}[ab["state"]]
    path = f"{f(ab['T'])}→{f(ab['A'])}→{f(ab['B'])}→{f(ab['X'])}" if ab.get("A") else f"{f(ab['T'])}→{f(ab['X'])}（中間 {f(ab['B'])} 起漲）"
    return (f"{path} 三段走完＝小 A 段，{f(ab['X'])} 起當 B-b {dn}（a-b-c 反覆震盪），"
            f"另一種看法＝主結構的 C-3 往 {f(ab['c3'])}；核心區 {f(ab['z5'])}～{f(ab['z618'])}（頸線 {f(ab['neck'])}），"
            f"{brk}底線 {f(ab['base'])}＋{rec} {f(ab['neck'])}＝C-3，回到 {f(ab['relief'])}＝C-3 威脅大降；現在{now}（R14 △）" + _sub_text(ab, f)
            + five_text(ab.get("five"), price, ab))


def _sub_text(ab: dict, f) -> str:
    sb = ab.get("sub")
    if not sb:
        return ""
    if sb.get("b") is None:
        return f"；B-b 內部：a {f(ab['X'])}→{f(sb['a'])} 走完、等 b 反彈（R15 △）"
    return (f"；B-b 內部：a {f(ab['X'])}→{f(sb['a'])}、b →{f(sb['b'])}、c " + ("進行中（已穿過 a " + f(sb['a']) + "）" if sb["broke"] else "還沒穿過 a " + f(sb['a']))
            + f"，c＝0.618／1 倍 a＝{f(sb['c618'])}／{f(sb['c100'])}（R15 △）")


def abc_scen(ab: dict, price: float) -> list:
    """B163 R14 日線劇本兩張卡（只標現價站在哪一邊 △）"""
    f = lambda x: f"{x:,.0f}"                                         # noqa: E731
    s = ab["d"]
    brk = "跌破" if s > 0 else "突破"
    return [{"title": "B-b 反覆震盪", "tag": f"核心區 {f(ab['z5'])}～{f(ab['z618'])} 止穩，守底線 {f(ab['base'])}", "now": s * (price - ab["base"]) >= 0,
             "confirm": [ab["relief"], "降溫線（主結構 0.382）"], "fail": [ab["base"], "底線（第 2 段低點）"], "target": [ab["X"], "小 A 段終點"],
             "notes": [f"{f(ab['T'])}→{f(ab['X'])} 三段＝小 A 段", "B-b 內部 a↓ b↑ c↓，磨時間" if s > 0 else "B-b 內部 a↑ b↓ c↑，磨時間"]},
            {"title": "C-3 主跌", "tag": f"{brk}底線 {f(ab['base'])}、反抽站不回 {f(ab['neck'])}", "now": s * (price - ab["base"]) < 0,
             "confirm": [ab["base"], "底線"], "fail": [ab["relief"], "降溫線"], "target": [ab["c3"], "三段起點"],
             "notes": [f"{f(ab['T'])}→{f(ab['X'])} 只是 C-2 反彈", f"往 {f(ab['c3'])} 以外"]}]


def flat_text(fl: Optional[dict], price: float) -> str:
    """B145 擴張平台一句話"""
    if not fl:
        return ""
    f = lambda x: f"{x:,.0f}"                                         # noqa: E731
    s, r = fl["d"], fl["r"]
    up, dn = ("站穩", "跌破") if s > 0 else ("跌破", "站上")
    o1, o2 = ("穿頭", "破底") if s > 0 else ("破底", "穿頭")
    pos = "已經" + up + " 0.5" if s * (price - r[0.5]) >= 0 else "還沒" + up + " 0.5"
    return (f"60 分 (4) 擴張平台 {f(fl['T'])}→{f(fl['A'])}→{f(fl['B'])}（{o1}）→{f(fl['C'])}（{o2}）＝(4) 結束候選（現在 {f(price)}，{pos} {f(r[0.5])}）："
            f"{up} {f(r[0.5])} 往 {f(r[0.618])}、{f(r[0.786])}、前{'高' if s > 0 else '低'} {f(fl['T'])}～{f(fl['B'])}；{dn} {f(fl['C'])}＝(4) 還沒走完"
            + (f"；之後右腳 {f(fl['foot'])} {'墊高' if s > 0 else '降低'} {f(abs(fl['foot'] - fl['C']))} 點、{'彈' if s > 0 else '跌'}到 {f(fl['hi_after'])}，"
               f"再攻{'前高' if s > 0 else '前低'} {f(fl['B'])}" if fl.get("foot") is not None and fl.get("hi_after") is not None else ""))


def flat_scen(fl: dict, price: float) -> dict:
    """B145 擴張平台給 60 分劇本多一張卡（只標現價站在哪一邊 △）"""
    f = lambda x: f"{x:,.0f}"                                         # noqa: E731
    s, r = fl["d"], fl["r"]
    up, dn = ("站穩", "跌破") if s > 0 else ("跌破", "站上")
    return {"title": "(4) 擴張平台結束", "tag": f"{up} {f(r[0.5])}，往 {f(fl['T'])}～{f(fl['B'])}", "now": s * (price - r[0.5]) >= 0,
            "confirm": [r[0.5], "擴張平台反彈 0.5"], "fail": [fl["C"], "(4) 擴張平台" + ("低點" if s > 0 else "高點")], "target": [fl["B"], "穿頭那一點"],
            "notes": [f"{f(fl['T'])}→{f(fl['A'])}→{f(fl['B'])}（{'穿頭' if s > 0 else '破底'}）→{f(fl['C'])}（{'破底' if s > 0 else '穿頭'}）",
                      f"{dn} {f(fl['C'])}＝(4) 還沒走完"]}


def big_mid_small(fine: list, a_p: float, b1: float, c1: float, sgn: int, ref_len: Optional[float] = None,
                  cap: Optional[float] = None) -> Optional[dict]:
    """B142 R11「大、中、小」（她 12/2；純函式，照艾略特的定義）：
    大＝第 1 浪 a_p→b1、第 2 浪到 c1（R10 用 60 分算好的）；c1 之後到最新的極值，用較細的轉折 fine（30 分，含暫定）找
    第 4 浪＝衝到最新極值前的最後一個回檔低點、第 3 浪頂＝第 4 浪前面的最高點 → 中＝c1→第 3 浪頂、小＝第 4 浪→最新極值。
    一段比一段短＝縮水（推動第 3 浪該擴張，縮水要防它是 a-b-c 的 c 收尾）；ref_len＝上一級第 1 段長度（7,181），整段比它短也記下來。
    B145 cap＝擴張平台的頂 T（她 12/3：42,343）：極值只是穿頭 b 的話，第 4 浪改用 T 之前的最後一個回檔，終點還是最新極值。
    回 {pts, legs, shrink, shorter, total, ref, top, last_lo（小的起點＝第 4 浪低點）, first_hi（大的高點）}；不夠回 None"""
    y_ = lambda p: sgn * p                                            # noqa: E731
    want = "H" if sgn > 0 else "L"
    kc = max((k for k, q in enumerate(fine) if q["t"] != want and abs(q["p"] - c1) <= 0.0005 * abs(c1)), default=None)
    if kc is None:
        return None
    seq = fine[kc:]
    kt = max((k for k, q in enumerate(seq) if q["t"] == want), key=lambda k: (y_(seq[k]["p"]), -k), default=None)
    if kt is None or kt < 3:
        return None
    end = kt
    if cap is not None:
        kT = max((k for k in range(1, kt) if seq[k]["t"] == want and abs(seq[k]["p"] - cap) <= 0.0005 * abs(cap)), default=None)
        end = kT if kT is not None else kt
    lows = [k for k in range(1, end) if seq[k]["t"] != want]
    if not lows or y_(seq[lows[-1]]["p"]) <= y_(b1):                  # 第 4 浪＝最後衝到極值前的那個回檔；碰到第 1 浪＝不是五段
        return None
    k4 = lows[-1]
    k3 = max((k for k in range(1, k4) if seq[k]["t"] == want), key=lambda k: y_(seq[k]["p"]), default=None)
    if k3 is None:
        return None
    p = [a_p, b1, c1, seq[k3]["p"], seq[k4]["p"], seq[kt]["p"]]
    legs = [abs(p[1] - p[0]), abs(p[3] - p[2]), abs(p[5] - p[4])]
    total = abs(p[5] - p[0])
    return {"pts": p, "legs": [round(x, 2) for x in legs], "shrink": legs[0] > legs[1] > legs[2], "total": round(total, 2),
            "shorter": bool(ref_len) and total < ref_len, "ref": ref_len, "top": p[5], "last_lo": p[4], "first_hi": p[1], "d": sgn,
            "cap": seq[end]["p"] if end != kt else None}


def h30_before_low(piv: list) -> Optional[float]:
    """B193 她 12/16 早 T3 上緣（37,093）：30 分轉折裡最低點之前、比「緊貼低點的那個反彈高點」還高的最後一個反彈高點
    （30 分 37,719→36,593→37,093→35,783→36,448→35,730：緊貼的是 36,448，再往前第一個比它高的是 37,093）"""
    ps = [q for q in piv or [] if q.get("p") is not None]
    if not ps:
        return None
    k = min(range(len(ps)), key=lambda j: ps[j]["p"])
    hs = [float(q["p"]) for q in ps[:k] if q["t"] == "H"]
    if len(hs) < 2:
        return None
    return next((x for x in reversed(hs[:-1]) if x > hs[-1]), None)


def levels(d_h, d_l, d_c, price: float, b60: Optional[list] = None, dates60: Optional[list] = None,
           big: Optional[tuple] = None, b15: Optional[list] = None, v: int = 7, b30: Optional[list] = None) -> dict:
    """R0～R8 的價位。d_h／d_l／d_c＝日 K（最後一根可以是進行中的）；b60＝60 分 K [{time, high, low, close, volume}]（舊→新，只放收完的）；
    dates60＝每根 60 分 K 屬於哪一天日 K 的 index（跟 d_* 對齊，用來把日線轉折對到 60 分 K）；big＝(h, l, c) 算母級的長日 K（沒給就用 d_*）。
    b15＝15 分 K（v≥2 才用）；v＝1：B131 原版（R0～R8）；v＝2：B132 加 R9 換組、R0 週線／母級／15 分轉折；
    v＝3：B136 箱體的結構底線固定在出箱門之後第一個墊高的低點，之後刺得更深另外記「刺破最低」（跟舊版 B135 同步）；
    v＝4：B139 R10 第 3 段量度（往下一級的 60 分小段）、箱頂＝第一個有深回的高點（被突破後箱體還在）；
    v＝5：B142 R11 大中小（b30＝30 分 K：這一段併成五段，看推升是不是一段比一段短）；
    v＝6：B145 R12 擴張平台（60 分 T→A→B 穿頭→C 破底＝(4) 結束候選；大中小遇到穿頭改用 T 之前的回檔）；
    v＝7：B148 R12 平台走完後還認得（右腳）、R13 級數歸屬（回落 < 第 2 段一半或重疊＝還在這一段裡面）；
    v＝8：B163 R14 三段走完後的壓回（換組三段跟主結構反向、壓回 ≥ 0.236＝B-b vs C-3）；
    v＝9：B176 R15 B-b 內部 a-b-c（60 分轉折：X 之後第一個反向轉折＝a、再下一個＝b；B-b-c＝0.618／1 倍 a）。
    v＝10：B185 R15 只低不到 0.3% 不算新低（B-b-a 留在第一個低點）、R16 B-b-c 內部五段（X→最低點整段 0.382／0.5／0.618、c-4 三道關、c-1 轉浪線）。
    v＝11：B187 R17 c-5 破 c-3 新低→X→新低整段 0.382／0.5／0.618、R18 15 分撞牆區（最近兩個反彈高點各回 0.618）、假破底要轉折確認。
    v＝12：B190 R19 B-C 推動目標帶（c-5 新低＝B-B 終點候選：＋B-A × 0.382／0.5、B-B 回撤 0.786）。
    v＝13：B193 R0 多級加 30 分轉折（最近 8 個，網站同一套門檻）。
    v＝14：B194 R19 B-C 等幅投射（B-B 終點＋B-A × 0.786／1／1.272）、R14 B-B 極深回撤（B-A 的 0.886）、R14 母段回撤 0.786（她 12/16 午後）。
    v＝15：B222 R20 最近一組 30 分推動的第 4 段反彈（起點、第 2 段高點各回 0.382／0.5／0.618；她 12/23）。
    回 {levels:[{p, rule, note}], st: structure, alt: 換組的結構, bms: 大中小, flats: 擴張平台}"""
    out = []
    bms = []
    flats = []
    grps = []
    abcs = []

    def add(p, rule, note):
        if p is not None and np.isfinite(p) and p > 0:
            out.append({"p": round(float(p), 2), "rule": rule, "note": note})

    d_h, d_l, d_c = (np.asarray(x, dtype=float) for x in (d_h, d_l, d_c))
    m = merge_all(daily_pivots(d_h, d_l, d_c, "small"))
    for q in m[-8:]:
        add(q["p"], "R0", "日線轉折")
    st = structure(m, d_h, d_l, price)
    bh, bl, bc = big if big else (d_h, d_l, d_c)
    bp = daily_pivots(bh, bl, bc, "big")
    off = len(bh) - len(d_h)                                          # 長日 K 跟 d_* 的 index 差

    def daily_rules(st_, tag):
        T, L1, H2, X, d, rb = st_["T"], st_["L1"], st_["H2"], st_["X"], st_["d"], st_["rb"]
        add(L1["p"], "R2", tag + "重疊線（第 1 段終點）")
        for v_, r in _ret(H2["p"], X["p"]):
            add(v_, "R3", tag + f"最後一段 {r:g}")
        if st_["beyond"]:
            for v_, r in _ret(T["p"], X["p"], RET3):
                add(v_, "R3", tag + f"三段 {r:g}")
        if abs(rb - X["p"]) > 0:
            for v_, r in _ret(X["p"], rb):
                add(v_, "R3", tag + f"反向段 {r:g}")
        L = abs(T["p"] - L1["p"])
        for k_ in (1.0, 1.618):
            add(H2["p"] + d * k_ * L, "R4", tag + f"等幅 {k_:g}")
        prior = [q for q in bp if q["i"] < T["i"] + off and q["t"] != T["t"]]
        if prior:
            for v_, r in _ret(prior[-1]["p"], T["p"], RET3):
                add(v_, "R3b", tag + f"母級 {r:g}")

    alt = None
    if st:
        daily_rules(st, "")
        if v >= 2 and len(m) >= 4:                                    # R9 換組：最後四點自己走出三段、又不是主結構
            T2, L2, H22, X2 = m[-4:]
            d2 = 1 if X2["t"] == "H" else -1
            if X2["i"] != st["X"]["i"] and (X2["p"] - L2["p"]) * d2 > 0 and T2["t"] == H22["t"] != X2["t"]:
                rb2 = float(price)
                if X2["i"] + 1 < len(d_h):
                    seg = slice(X2["i"] + 1, len(d_h))
                    rb2 = float(np.min(d_l[seg])) if d2 > 0 else float(np.max(d_h[seg]))
                alt = {"T": T2, "L1": L2, "H2": H22, "X": X2, "d": d2, "rb": rb2, "rb_i": None, "k": len(m) - 1, "beyond": True}
                daily_rules(alt, "換組")
    if v >= 2:                                                        # R0 多級：週線、母級轉折
        for q in merge_all(daily_pivots(bh, bl, bc, "mid"))[-8:]:
            add(q["p"], "R0", "週線轉折")
        for q in bp[-6:]:
            add(q["p"], "R0", "母級轉折")
    for n in (5, 10, 12, 20, 60):
        add(_ma(np.r_[d_c[:-1], price], n), "R5", f"日線 {n}T")
    s6: list = []
    if b60 and len(b60) >= 30:
        h6, l6, c6 = (np.array([b[k] for b in b60], dtype=float) for k in ("high", "low", "close"))
        from . import intraday as I
        p6 = E.zigzag(h6, l6, I.theta(h6, l6, c6))
        conf, tent = E.state_at(p6, h6, l6, len(c6) - 1)
        s6 = conf + ([tent] if tent else [])
        for q in s6[-10:]:
            add(q["p"], "R0", "60 分轉折")
        if len(s6) >= 3:
            a, b, cc = s6[-3]["p"], s6[-2]["p"], s6[-1]["p"]
            for (x0, x1) in ((s6[-4]["p"], a) if len(s6) >= 4 else (None, None), (a, b), (b, cc)):
                if x0 is not None:
                    for v6, r in _ret(x0, x1, RET3):                   # B185 修：以前用 v 當迴圈變數，蓋掉版本參數 v（之後的版本開關全部失效）
                        add(v6, "R3", f"60 分 {r:g}")
            add(cc - 0.236 * (cc - b), "R3", "60 分 0.236")
            for k_ in (1.0, 1.618):                                   # C＝A：從 c 往 a→b 的方向量 k 倍 a→b
                add(cc + k_ * (b - a), "R4", f"60 分等幅 {k_:g}")
        for n in (5, 12, 20):
            add(_ma(c6, n), "R5", f"60 分 {n}T")
        if v >= 2 and b15 and len(b15) >= 30:                         # R0 多級：15 分轉折
            h5, l5, c5 = (np.array([b[k] for b in b15], dtype=float) for k in ("high", "low", "close"))
            p5 = E.zigzag(h5, l5, I.theta(h5, l5, c5, E.deg_cfg("intra15")))
            cf5, tn5 = E.state_at(p5, h5, l5, len(c5) - 1)
            for q in (cf5 + ([tn5] if tn5 else []))[-8:]:
                add(q["p"], "R0", "15 分轉折")
            if v >= 11:                                               # B187 R18 撞牆區（她 12/15）
                for s_ in (1, -1):
                    wl_ = wall618(cf5 + ([tn5] if tn5 else []), s_)
                    if wl_:
                        for z_ in wl_["z"]:
                            add(z_, "R18", "15 分撞牆區（反彈高點回 0.618）" if s_ > 0 else "15 分回踩區（拉回低點回 0.618）")
        if v >= 13 and b30 and len(b30) >= 30:                        # B193 R0 多級：30 分轉折（她 12/16 早 T3 上緣 37,093＝30 分 K 跌破前最後一個反彈高點）
            h3x, l3x, c3x = (np.array([b[k] for b in b30], dtype=float) for k in ("high", "low", "close"))
            p3x = E.zigzag(h3x, l3x, I.theta(h3x, l3x, c3x, E.deg_cfg("intra30")))
            cf3x, tn3x = E.state_at(p3x, h3x, l3x, len(c3x) - 1)
            for q in (cf3x + ([tn3x] if tn3x else []))[-8:]:
                add(q["p"], "R0", "30 分轉折")
            if v >= 15:                                               # B222 R20（她 12/23）
                for s_ in (1, -1):
                    fl4 = fourth_leg(cf3x + ([tn3x] if tn3x else []), s_)
                    for r_, z_ in ((fl4 or {}).get("z") or {}).items():
                        for x_ in z_:
                            add(x_, "R20", f"30 分第 4 段{'反彈' if s_ > 0 else '回檔'} {r_:g}")
        if st and dates60 is not None:
            dd = np.asarray(dates60)
            i_h2, i_x = st["H2"]["i"], st["X"]["i"]
            j_h2 = np.where(dd >= i_h2)[0]
            j_x = np.where(dd >= i_x)[0]
            if len(j_h2):                                            # 60 分第 (1) 段終點（H2 之後、X 那一型的第一個轉折）
                q1 = next((q for q in s6 if q["i"] > j_h2[0] and q["t"] == st["X"]["t"]), None)
                if q1:
                    add(q1["p"], "R2", "60 分第 (1) 段終點")
            if len(j_x):
                jx0 = int(j_x[0])
                u = -st["d"]                                          # 反向段的方向
                ext_j = jx0 + int(np.argmin(l6[jx0:]) if u > 0 else np.argmax(h6[jx0:]))
                q2 = next((q for q in s6 if q["i"] > ext_j and q["t"] == ("H" if u > 0 else "L")), None)
                if q2:
                    add(q2["p"], "R2", "60 分反向段第 (1) 段終點")
                # R6 起推底座、R7 箱體（全部換成「往上」的座標算：y＝u×p）
                Xp, rb = st["X"]["p"], st["rb"]
                seq = [q for q in s6 if q["i"] >= ext_j]
                y = lambda p: u * p                                   # noqa: E731
                tops = [q for q in seq if q["t"] == ("H" if u > 0 else "L")]
                if tops:
                    top = max(tops, key=lambda q: (y(q["p"]), -q["i"]))
                    base = [q for q in seq if q["i"] < top["i"] and q["t"] != top["t"] and y(top["p"]) - y(q["p"]) >= 0.5 * abs(top["p"] - Xp)]
                    if base:
                        add(base[-1]["p"], "R6", "起推底座")
                    bk = None                                         # 箱頂被突破的那個轉折（v4）
                    if v >= 4:                                        # B139：箱頂＝起點之後第一個有深回的高點；後面再創高＝突破，箱體照樣列
                        for t0 in tops:
                            nxt = next((q for q in seq if q["i"] > t0["i"] and q["t"] == t0["t"] and y(q["p"]) > y(t0["p"])), None)
                            span = [q for q in seq if q["i"] > t0["i"] and (nxt is None or q["i"] < nxt["i"]) and q["t"] != t0["t"]]
                            if span:
                                lo0 = min(span, key=lambda q: y(q["p"]))
                                if y(t0["p"]) - y(lo0["p"]) >= 0.382 * abs(t0["p"] - Xp) and y(lo0["p"]) > y(Xp):
                                    top, bk = t0, nxt
                                    break
                    lows = [q for q in seq if q["i"] > top["i"] and q["t"] != top["t"] and (bk is None or q["i"] < bk["i"])]
                    if lows:
                        lo = min(lows, key=lambda q: y(q["p"]))
                        if y(top["p"]) - y(lo["p"]) >= 0.382 * abs(top["p"] - Xp) and y(lo["p"]) > y(Xp):
                            his = [q for q in seq if q["i"] > lo["i"] and q["t"] == top["t"] and (bk is None or q["i"] < bk["i"])]
                            if his:
                                hi = max(his, key=lambda q: y(q["p"]))
                                if y(hi["p"]) < y(top["p"]) and y(hi["p"]) - y(lo["p"]) >= 0.5 * abs(top["p"] - lo["p"]):
                                    add(top["p"], "R7", "箱頂")
                                    add(lo["p"], "R7", "箱底")
                                    add(hi["p"], "R7", "出箱門")
                                    fl = [q for q in seq if q["i"] > hi["i"] and q["t"] != top["t"] and (bk is None or q["i"] < bk["i"])]
                                    if fl and v >= 3:                 # B136：底線＝出箱門之後第一個墊高的低點（固定）；之後刺得更深另外記
                                        add(fl[0]["p"], "R7", "結構底線")
                                        deep = min(fl, key=lambda q: y(q["p"]))
                                        if y(deep["p"]) < y(fl[0]["p"]):
                                            add(deep["p"], "R7", "刺破最低")
                                    elif fl:
                                        add(min(fl, key=lambda q: y(q["p"]))["p"], "R7", "結構底線")
            if v >= 4:                                                # B139 R10 第 3 段量度（往下一級）：這一段裡 60 分的第 1、2 小段 → 第 3 小段 1、1.618 倍
                def r10(a_p, sgn, tag):
                    tl = third_leg(s6, a_p, sgn)
                    if tl:
                        add(tl["b1"], "R10", tag + "第 1 小段終點（第 4 小段不能碰）")
                        for k_, v_ in tl["targets"]:
                            add(v_, "R10", tag + f"第 3 小段 {k_:g} 倍")
                if st:
                    r10(st["X"]["p"], -st["d"], "")
                if alt:
                    r10(alt["H2"]["p"], alt["d"], "換組")
            fl = None
            if v >= 6:                                                # B145 R12 擴張平台（60 分轉折）
                fl = exp_flat(s6, scan=v >= 7)
                if fl:
                    cs_ = ([(alt["H2"]["p"], alt["d"])] if alt else []) + ([(st["X"]["p"], -st["d"])] if st else [])
                    tl_ = next((x for x in (third_leg(s6, a_, sg_) for a_, sg_ in cs_ if sg_ == fl["d"]) if x), None)
                    if not tl_ or fl["d"] * (fl["C"] - tl_["b1"]) <= 0:  # 要在同方向的第 3 段結構裡（跑完才補）；碰到第 1 小段終點＝重疊，不是 (4)
                        fl = None
                if fl:
                    sd_ = fl["d"]
                    add(fl["C"], "R12", "(4) 擴張平台" + ("低點（跌破" if sd_ > 0 else "高點（突破") + "＝(4) 還沒走完）")
                    add(fl["r"][0.5], "R12", "擴張平台反彈 0.5（" + ("站穩" if sd_ > 0 else "跌破") + "＝新一輪推升）")
                    add(fl["r"][0.618], "R12", "擴張平台反彈 0.618")
                    add(fl["r"][0.786], "R12", "擴張平台反彈 0.786")
                    flats.append(fl)
            if v >= 7 and alt:                                        # B148 R13 級數歸屬（換組結構 X 之後的回落跟第 2 段比）
                g_ = grp_check(alt["T"]["p"], alt["L1"]["p"], alt["H2"]["p"], alt["X"]["p"], s6)
                if g_:
                    add(g_["L1"], "R13", "大一級第 4 段的防線（第 1 段頂）")
                    grps.append(g_)
            if v >= 5 and b30 and len(b30) >= 30:                     # B142 R11 大中小（30 分轉折）
                h3, l3, c3_ = (np.array([b[k] for b in b30], dtype=float) for k in ("high", "low", "close"))
                p3 = E.zigzag(h3, l3, I.theta(h3, l3, c3_, E.deg_cfg("intra30")))
                cf3, tn3 = E.state_at(p3, h3, l3, len(c3_) - 1)
                s30 = cf3 + ([tn3] if tn3 else [])
                cand = ([(alt["H2"]["p"], alt["d"], "換組", abs(alt["L1"]["p"] - alt["T"]["p"]))] if alt else []) + \
                       ([(st["X"]["p"], -st["d"], "", None)] if st else [])
                for a_, sg_, tag, ref in cand:
                    tl = third_leg(s6, a_, sg_)
                    bm = big_mid_small(s30, a_, tl["b1"], tl["c1"], sg_, ref, cap=fl["T"] if fl and fl["d"] == sg_ else None) if tl else None
                    if bm:
                        add(bm["last_lo"], "R11", tag + "小段起點（" + ("跌破" if sg_ > 0 else "突破") + "＝大中小收斂）")
                        add(bm["first_hi"], "R11", tag + "大的高點（收破＝重疊）")
                        bms.append({**bm, "tag": tag})
                        break
            if len(j_h2) and len(j_x):                               # R8 套牢區：H2→X 這段的 60 分成交分布
                k0 = int(j_h2[0]) + int(np.argmax(h6[int(j_h2[0]):]) if st["d"] < 0 else np.argmin(l6[int(j_h2[0]):]))
                k1 = int(j_x[0]) + int(np.argmin(l6[int(j_x[0]):]) if st["d"] < 0 else np.argmax(h6[int(j_x[0]):]))
                seg = b60[min(k0, k1):max(k0, k1) + 1]
                for z in VO.trapped(seg, price)[:2]:
                    add(z["lo"], "R8", "套牢區下緣")
                    add(z["hi"], "R8", "套牢區上緣")
    if v >= 8:                                                        # B163 R14 三段走完後的壓回（她 12/8）
        r6_ = [x["p"] for x in out if x["rule"] == "R6"]
        ab_ = abc_pull(st, alt, float(price), base=r6_[-1] if r6_ else None)
        if ab_:
            add(ab_["z5"], "R14", "B-b 核心區 0.5")
            add(ab_["z618"], "R14", "B-b 核心區 0.618")
            add(ab_["base"], "R14", "B-b 底線（破了＋站不回頸線＝C-3）")
            add(ab_["relief"], "R14", "C-3 降溫線")
            if v >= 14:                                               # B194 她 12/16 午後：B-B 低點守在 B-A 回撤 0.886 之上；母段 0.786＝週線 B 波上限
                add(ab_["X"] - ab_["d"] * 0.886 * abs(ab_["X"] - ab_["T"]), "R14", "B-A 回撤 0.886（B-B 極深）")
                add(ab_["mX"] + 0.786 * (ab_["mT"] - ab_["mX"]), "R14", "母段回撤 0.786（週線 B 波上限）")
            if v >= 9:                                                # B176 R15 B-b 內部 a-b-c（她 12/11）；v10 起只低不到 0.3% 不算新低
                sb_ = abc_sub(ab_, s6, float(price), flat=v >= 10)
                if sb_:
                    ab_["sub"] = sb_
                    add(sb_["a"], "R15", "B-b-a 低點（穿過＝B-b-c 進行中）")
                    if sb_.get("c618") is not None:
                        add(sb_["c618"], "R15", "B-b-c＝0.618 倍 B-b-a")
                        add(sb_["c100"], "R15", "B-b-c＝1 倍 B-b-a")
            if v >= 10:                                               # B185 R16 B-b-c 內部五段（她 12/13）
                fv_ = bbc_five(s6, ab_["X"], ab_["d"], float(price), ab_["relief"], strict=v >= 11)
                if fv_:
                    ab_["five"] = fv_
                    for k_, nm_ in ((0.382, "轉浪線"), (0.5, "B-b-d 目標"), (0.618, "提前進 B-C")):
                        add(fv_["t"][k_], "R16", f"B-b 整段 {k_:g}（{nm_}）")
                    for k_ in (0.382, 0.5, 0.618):
                        add(fv_["gc"][k_], "R16", f"整段 B-b-c 反彈 {k_:g}（c-4 關卡）")
                        if fv_["g3"]:
                            add(fv_["g3"][k_], "R16", f"c-3 那段反彈 {k_:g}（c-4 關卡）")
                    if fv_["c1"] is not None:
                        add(fv_["c1"], "R16", "c-1 低點（c-4 站上＝轉浪）")
                    if v >= 11 and fv_.get("tn"):                       # B187 R17 c-5 破 c-3 新低 → 整段重算（她 12/15 60 分圖）
                        for k_ in (0.382, 0.5, 0.618):
                            add(fv_["tn"][k_], "R17", f"c-5 新低後整段 {k_:g}")
                    if v >= 12 and fv_.get("c5") is not None:            # B190 R19 B-C 推動目標帶（她 12/15 晚）：c-5 新低＝B-B 終點候選
                        lb_, ba_ = float(fv_["c5"]), abs(float(ab_["X"]) - float(ab_["T"]))
                        for k_ in (0.382, 0.5):
                            add(lb_ + ab_["d"] * k_ * ba_, "R19", f"B-C＝B-A × {k_:g}（第一層前置檢驗帶）")
                        add(lb_ + 0.786 * (float(ab_["X"]) - lb_), "R19", "B-B 回撤 0.786（第二層保守滿足）")
                        if v >= 14:                                   # B194 她 12/16 午後：B-C 以 B-A 漲幅等幅投射（一倍＝核心標準）
                            for k_, nm_ in ((0.786, "第一落點下緣"), (1.0, "一倍滿足"), (1.272, "延伸")):
                                add(lb_ + ab_["d"] * k_ * ba_, "R19", f"B-C＝B-A × {k_:g}（{nm_}）")
            abcs.append(ab_)
    return {"levels": out, "st": st, "alt": alt, "m": m, "bms": bms, "flats": flats, "grps": grps, "abcs": abcs}


# ── B132 挑重點線（PLAN-B132 §2，寫死）────────────────────────────────────────
ROLE = (("R2", "", 2.0), ("R7", "", 2.0), ("R6", "", 2.0), ("R3", "三段", 2.0), ("R3", "反向段 0.5", 1.0), ("R3", "反向段 0.618", 1.0),
        ("R3b", "", 1.0), ("R8", "", 1.0), ("R0", "日線轉折", 1.0), ("R0", "週線轉折", 1.0),
        ("R5", "日線 5T", 0.5), ("R5", "日線 12T", 0.5), ("R5", "日線 20T", 0.5))


def _bonus(x: dict) -> float:
    n = x["note"].replace("換組", "")
    return max([w for r, key, w in ROLE if x["rule"] == r and key in n] or [0.0])


def clusters(lv: list, tol: float = 0.0015) -> list:
    """差 0.15% 以內的價位併成一群：{p（群裡角色分最高的那個價位）, rules, notes, score}"""
    xs = sorted(lv, key=lambda x: x["p"])
    out, cur = [], []
    for x in xs:
        if cur and x["p"] > cur[0]["p"] * (1 + tol):
            out.append(cur)
            cur = []
        cur.append(x)
    if cur:
        out.append(cur)
    res = []
    for g in out:
        rules = sorted({x["rule"] for x in g})
        best = max(g, key=lambda x: (_bonus(x), x["rule"] != "R5"))
        bonus = max(_bonus(x) for x in g)
        res.append({"p": best["p"], "rules": rules, "notes": [x["note"] for x in g], "score": len(rules) + bonus, "n": len(g)})
    return res


def rank(lv: list, price: float, k: int = 8, band: float = 0.12) -> list:
    """重點線：±12% 以內、分數＝不同規則數＋角色加分，前 k 群；同分取離現價近的"""
    cs = [c for c in clusters(lv) if abs(c["p"] / price - 1) <= band]
    cs.sort(key=lambda c: (-c["score"], abs(c["p"] - price)))
    return cs[:k]


def bms_text(bm: Optional[dict], price: float) -> str:
    """B142 大中小一句話"""
    if not bm:
        return ""
    f = lambda x: f"{x:,.0f}"                                         # noqa: E731
    lg = "／".join(f(x) for x in bm["legs"])
    brk, back = ("突破", "跌破") if bm.get("d", 1) > 0 else ("跌破", "突破")
    if not bm["shrink"]:
        return f"大中小 {lg} 沒有縮水"
    t = (f"大中小 {lg} 一段比一段短" + (f"（{f(bm['cap'])} 之後只是穿頭）" if bm.get("cap") else "")
         + (f"、整段 {f(bm['total'])} 比上一級第 1 段 {f(bm['ref'])} 短" if bm["shorter"] else "")
         + f"——要防 a-b-c 的 c 收尾：{brk} {f(bm['top'])}＝打破縮水（第 3 浪擴延）；{back} {f(bm['last_lo'])}、收破 {f(bm['first_hi'])}＝收斂成立")
    return t


def box_gone(r7: dict, rb: Optional[float], tol: float = 0.01) -> bool:
    """B163 箱體失效：反向段的極值（rb）衝出箱頂超過 tol（1%）＝已經突破過、往下一段走了，箱子不再拿來列劇本（用戶 12/8：失效就拿掉）"""
    if not r7.get("箱頂") or not r7.get("箱底") or rb is None:
        return False
    u = 1 if r7["箱頂"] > r7["箱底"] else -1
    return u * (float(rb) - r7["箱頂"]) > tol * abs(r7["箱頂"])


def describe(st: Optional[dict], price: float, lv: Optional[list] = None, bms: Optional[list] = None, flats: Optional[list] = None,
             grps: Optional[list] = None, abcs: Optional[list] = None) -> str:
    """引擎的白話判斷（給網站「引擎（新）」那一行）"""
    if not st:
        return "轉折不夠，還分不出結構"
    f = lambda x: f"{x:,.0f}"                                         # noqa: E731
    T, L1, H2, X, d = st["T"]["p"], st["L1"]["p"], st["H2"]["p"], st["X"]["p"], st["d"]
    s_dn = "跌" if d < 0 else "漲"
    head = f"{f(T)}→{f(L1)}→{f(H2)}→{f(X)}（三段{s_dn}{'，最後一段越過第 1 段' if st['beyond'] else ''}）"
    y = lambda p: -d * p                                              # noqa: E731
    if not st["beyond"]:
        return head + f"；現在 {f(price)}，第 3 段還沒越過第 1 段終點 {f(L1)}"
    w382, w618 = X - 0.382 * (X - T), X - 0.618 * (X - T)
    if y(price) < y(L1):
        pos = f"還沒碰到重疊線 {f(L1)}（S1：判延續，回測 △）"
    elif y(price) < y(w382):
        pos = f"過了重疊線 {f(L1)}、還沒到第二道牆 {f(w382)}（S2：判反向，回測 △）"
    elif y(price) < y(w618):
        pos = f"在第二道牆 {f(w382)}～{f(w618)} 裡（S3：兩種都可能，不判）"
    else:
        pos = f"過了第二道牆 {f(w618)}（S4：判轉勢，回測 △）"
    extra = ""
    if abcs:                                                          # B163 R14：三段走完後的壓回優先（舊箱體已經被這三段走過去）
        extra = "；" + abc_text(abcs[0], price)
    elif lv:
        r7 = {x["note"]: x["p"] for x in lv if x["rule"] == "R7"}
        r6 = [x["p"] for x in lv if x["rule"] == "R6"]
        if r7.get("箱底") and r7.get("出箱門") and not box_gone(r7, st.get("rb")):
            u = 1 if r7["箱頂"] > r7["箱底"] else -1                   # 箱子往哪邊推
            if (price - r7["箱底"]) * u < 0:                          # 現價已經在箱底外面＝箱體破了
                extra = f"；跌破箱底 {f(r7['箱底'])}（{f(r7['箱底'])}～{f(r7['箱頂'])} 的箱體已經守不住）" if u > 0 else \
                        f"；站上箱頂 {f(r7['箱底'])}（箱體被突破）"
            elif (price - r7["箱頂"]) * u > 0:
                extra = f"；突破箱頂 {f(r7['箱頂'])}（要停留、回測不退回才算）" if u > 0 else f"；跌破箱底 {f(r7['箱頂'])}"
            else:
                extra = f"；箱體 {f(r7['箱底'])}～{f(r7['箱頂'])}，出箱門 {f(r7['出箱門'])}" + (f"、底線 {f(r7['結構底線'])}" if r7.get("結構底線") else "")
                fl_ = r7.get("結構底線")
                if fl_ is not None and (price - fl_) * u < 0:
                    extra += f"（現在跌破底線 {f(fl_)}，小箱體的急攻斜率斷了）"
                elif r7.get("刺破最低") is not None:
                    extra += f"（刺破底線到 {f(r7['刺破最低'])} 又站回）"
        elif r6:
            extra = f"；起推底座 {f(r6[-1])}"
    bt = bms_text((bms or [None])[0], price) if bms and not abcs else ""   # B176：三段走完後的壓回（R14）成立，舊的大中小那句已經過時，不列
    ft = flat_text((flats or [None])[0], price) if flats else ""
    gt = grp_text((grps or [None])[0]) if grps else ""
    return head + f"；現在 {f(price)}，" + pos + extra + (f"；{bt}" if bt else "") + (f"；{ft}" if ft else "") + (f"；{gt}" if gt else "")


# ── B134 引擎自己列劇本（不看她的貼文；只標價位現在站在哪一邊，不預測哪個會贏 △）──────────────
def struct_of(h, l, c, price: float, kind: str = "small") -> tuple:
    """任何週期的 K 線 → (結構, 併段後轉折)。kind：日 K 的 small／mid／big；分 K 的 intra／intra30／intra15（門檻跟網站同一套）"""
    h, l, c = (np.asarray(x, dtype=float) for x in (h, l, c))
    if len(c) < 30:
        return None, []
    if kind.startswith("intra"):
        from . import intraday as I
        th = I.theta(h, l, c, E.deg_cfg(kind))
    else:
        th = E.thresholds(h, l, c, kind)
    piv = E.zigzag(h, l, th)
    conf, tent = E.state_at(piv, h, l, len(c) - 1)
    m = merge_all(conf + ([tent] if tent else []))
    st = structure(m, h, l, price)
    if st and (st["H2"]["p"] - st["T"]["p"]) * st["d"] < 0:          # 第 2 段越過起點＝不是合法的三段 → 改用另一個極端點當 X
        tail = m[-TAIL:]
        other = (min if st["d"] > 0 else max)(tail, key=lambda q: q["p"])
        k = next((j for j in range(len(m)) if m[j]["i"] == other["i"] and m[j]["t"] == other["t"]), None)
        if k is not None and k >= 3:
            st2 = structure(m[:k + 1], h, l, price)
            if st2 and (st2["H2"]["p"] - st2["T"]["p"]) * st2["d"] > 0:
                return st2, m
        return None, m
    return st, m


def _sc(title, tag, now, confirm=None, fail=None, target=None, notes=()):
    return {"title": title, "tag": tag, "now": bool(now), "confirm": confirm, "fail": fail, "target": target, "notes": [n for n in notes if n]}


def plan(st: Optional[dict], price: float, lv: Optional[list] = None, name: str = "日線", bms: Optional[list] = None) -> Optional[dict]:
    """依引擎判的狀態列 2～3 種發展：每種的確認線、失效線、目標都從結構算（重疊線、第二道牆、前高、等幅、箱體、起推底座）。
    now＝現價站在哪一種那邊（不是預測）。回 {state, scen:[{title, tag, now, confirm:[p, 說明], fail, target, notes}], common, fork}"""
    if not st:
        return None
    f = lambda x: f"{x:,.0f}"                                         # noqa: E731
    T, L1, H2, X, d, rb = st["T"]["p"], st["L1"]["p"], st["H2"]["p"], st["X"]["p"], st["d"], st["rb"]
    u = -d                                                            # 反向段的方向
    y = lambda p: u * p                                               # noqa: E731  反向段方向為正
    cu, cd = ("站上", "跌破") if u > 0 else ("跌破", "站上")           # 往反向段方向越過／往原方向越過
    nx, px = ("新低", "高") if d < 0 else ("新高", "低")
    W = {r: X - r * (X - T) for r in (0.382, 0.5, 0.618)}
    eq = H2 + d * abs(T - L1)
    eq_n = "等幅"
    if (eq - X) * d <= 0:                                              # 等幅目標已經落在後面 → 用延伸
        eq, eq_n = X + d * 0.618 * abs(T - L1), "延伸 0.618 倍第 1 段"
    common = f"共同事實｜{name} {f(T)}→{f(L1)}→{f(H2)}→{f(X)}" + (f"，之後反向走到 {f(rb)}" if abs(rb - X) > 0 else "")
    r7 = {x["note"]: x["p"] for x in lv or [] if x["rule"] == "R7"}
    r6 = [x["p"] for x in lv or [] if x["rule"] == "R6"]
    r10 = sorted({x["p"] for x in lv or [] if x["rule"] == "R10" and "1 倍" in x["note"] and (x["p"] - price) * (-d) > 0},
                 key=lambda p: abs(p - price))                       # B139 往反向段方向、還沒到的第 3 段量度
    broke = r7.get("箱頂") and r7.get("箱底") and (price - r7["箱頂"]) * (1 if r7["箱頂"] > r7["箱底"] else -1) > 0
    gone = box_gone(r7, rb)                                           # B163 用戶「失效就拿掉」：反向段衝出過箱頂又回來＝箱體用完了
    if r7.get("箱底") and r7.get("出箱門") and r7.get("箱頂") and not broke and not gone:   # 箱體（只有日線有；突破箱頂以後回到 S 狀態）
        lo, hi, top, fl = r7["箱底"], r7["出箱門"], r7["箱頂"], r7.get("結構底線")
        b = lambda p: (p - lo) * (1 if top > lo else -1)               # noqa: E731  箱子往上推為正
        inner = fl if fl is not None else lo
        pc = r7.get("刺破最低")
        sc = [_sc("出箱", f"{cu}出箱門 {f(hi)}、停留守住，往箱頂 {f(top)}", b(price) >= b(hi),
                  [hi, "出箱門"], [inner, "結構底線" if fl else "箱底"], [top, "箱頂"],
                  [f"突破箱頂 {f(top)} 停留、回測不退回＝新的一段", f"再上去第二道牆 {f(W[0.5])}"]),
              _sc("箱內輪動", f"{f(inner)}～{f(hi)} 來回", b(inner) <= b(price) < b(hi), None, None, None,
                  ["刺過出箱門留不住又滑回", "等出箱或跌破底線再說", f"已經刺破底線到 {f(pc)} 又站回" if pc is not None else ""]),
              _sc("底線斷裂", f"{cd}結構底線 {f(fl)}、反抽站不回，退回大箱體", fl is not None and b(lo) <= b(price) < b(inner), [fl, "結構底線"] if fl else None,
                  [hi, "出箱門"], [lo, "箱底"], ["急攻的斜率斷了，但還在大箱體裡"]) if fl is not None else None,
              _sc("跌破箱底", f"{cd}箱底 {f(lo)}，箱體守不住", b(price) < b(lo), [lo, "箱底"], [hi, "出箱門"], [X, "前低" if d < 0 else "前高"],
                  [f"{cd} {f(inner)} 先警戒", f"回測 {f(X)}"])]
        sc = [x for x in sc if x]
        return {"state": "箱體", "scen": sc, "common": common, "fork": f"真正分歧｜出箱門 {f(hi)} vs {'結構底線 ' + f(fl) if fl else '箱底 ' + f(lo)}"}
    if r6 and st["beyond"] and abs(rb - X) > 0 and y(price) < y(rb) - 0.382 * abs(rb - X) and y(price) > y(X):
        base = r6[-1]                                                 # 反向段第一大段推完、首次回測
        sc = [_sc("健康回測", f"守住起推底座 {f(base)}，之後再攻 {f(rb)}", y(price) >= y(base), [rb, "反向段高點" if u > 0 else "反向段低點"],
                  [base, "起推底座"], [W[0.5], "第二道牆 0.5"], [f"回測 {f(rb - u * 0.5 * abs(rb - X))}～{f(rb - u * 0.618 * abs(rb - X))}（0.5～0.618）收腳"]),
              _sc("失速", f"{cd}起推底座 {f(base)}、反抽站不回", y(price) < y(base), [base, "起推底座"], [rb, "反向段高點" if u > 0 else "反向段低點"],
                  [X, "前低" if d < 0 else "前高"], [f"回測 {f(X)}"])]
        return {"state": "首次回測", "scen": sc, "common": common, "fork": f"真正分歧｜起推底座 {f(base)} 守不守"}
    if not st["beyond"]:
        sc = [_sc("第 3 段繼續", f"{cd} {f(X)} 再創{nx}，往第 1 段終點 {f(L1)} 外", False, [X, "這一段的極值"], [H2, "第 2 段終點"], [L1, "第 1 段終點"]),
              _sc("第 3 段失敗", f"{cu} {f(H2)}", False, [H2, "第 2 段終點"], [X, "這一段的極值"], [T, "起點"])]
        return {"state": "第 3 段還沒越過第 1 段", "scen": sc, "common": common, "fork": f"真正分歧｜{f(X)} vs {f(H2)}"}
    if y(price) < y(L1):
        sc = [_sc("延續（五段）", f"反向段壓在重疊線 {f(L1)} 下，再{cd} {f(X)}", True, [X, "前一個極值"], [L1, "重疊線"], [eq, eq_n],
                  ["反向段只是第 4 段"]),
              _sc("三段走完", f"帶量實體{cu}重疊線 {f(L1)}（打破 1、4 重疊）", False, [L1, "重疊線"], [X, "前一個極值"], [W[0.382], "第二道牆 0.382"])]
        bm = (bms or [None])[0]
        if bm and bm["shrink"]:                                       # B142 大中小縮水
            bw, kw = ("突破", "跌破") if bm.get("d", 1) > 0 else ("跌破", "突破")
            sc[0]["notes"].append(f"{bw} {f(bm['top'])}＝打破大中小縮水（第 3 浪擴延）")
            sc[1]["notes"].append(f"大中小 {'／'.join(f(x) for x in bm['legs'])} 縮水：{kw} {f(bm['last_lo'])}、收破 {f(bm['first_hi'])}＝c 浪收尾")
        return {"state": "S1 還沒碰重疊線", "scen": sc, "common": common, "fork": f"真正分歧｜重疊線 {f(L1)}"}
    if y(price) < y(W[0.382]):
        sc = [_sc("反向續攻", f"往第二道牆 {f(W[0.382])}～{f(W[0.618])}", True, [W[0.382], "第二道牆 0.382"], [L1, "重疊線"], [W[0.5], "第二道牆 0.5"]),
              _sc("回到延續", f"{cd}重疊線 {f(L1)} 站不回", False, [L1, "重疊線"], [W[0.382], "第二道牆 0.382"], [X, "前一個極值"])]
        return {"state": "S2 過了重疊線", "scen": sc, "common": common, "fork": f"真正分歧｜重疊線 {f(L1)} 守不守"}
    if y(price) < y(W[0.618]):
        sc = [_sc("遇壓折返（大 B 波）" if u > 0 else "遇撐反彈（大 B 波）", f"在第二道牆 {f(W[0.382])}～{f(W[0.618])} 量縮" + ("折返" if u > 0 else "止跌"), False, [W[0.382], "第二道牆 0.382（" + ("跌回" if u > 0 else "站回") + "）"],
                  [W[0.618], "第二道牆 0.618"], [L1, "重疊線"], ["走完再回原方向"]),
              _sc("連過兩道（轉勢）", f"{cu} {f(W[0.618])}、再{cu}前{px} {f(H2)}", False, [W[0.618], "第二道牆 0.618"], [W[0.382], "第二道牆 0.382"], [H2, f"前{px}"],
                  [f"第 3 段量度 {f(r10[0])}" if r10 else "", f"已突破箱頂 {f(r7['箱頂'])}，回測要守" if broke else ""])]
        bm = (bms or [None])[0]
        if bm and bm["shrink"]:                                       # B142 大中小縮水 → 遇壓那一種多一句
            bw, kw = ("突破", "跌破") if bm.get("d", 1) > 0 else ("跌破", "突破")
            sc[0]["notes"].append(f"大中小 {'／'.join(f(x) for x in bm['legs'])} 縮水：{kw} {f(bm['last_lo'])}、收破 {f(bm['first_hi'])}＝c 浪收尾成立")
            sc[1]["notes"].append(f"{bw} {f(bm['top'])}＝打破縮水")
        return {"state": "S3 第二道牆裡", "scen": sc, "common": common, "fork": f"真正分歧｜{f(W[0.382])}～{f(W[0.618])} 過不過"}
    sc = [_sc("轉勢", f"守住 {f(W[0.618])}、{cu}前{px} {f(H2)}", True, [H2, f"前{px}"], [W[0.5], "第二道牆 0.5"], [T, "起點"]),
          _sc("假突破", f"跌回第二道牆 {f(W[0.618])} 裡" if u > 0 else f"站回第二道牆 {f(W[0.618])} 裡", False, [W[0.618], "第二道牆 0.618（" + ("跌回" if u > 0 else "站回") + "）"],
              [H2, f"前{px}"], [W[0.382], "第二道牆 0.382"])]
    return {"state": "S4 過了第二道牆", "scen": sc, "common": common, "fork": f"真正分歧｜前{px} {f(H2)}"}


# ── 考卷 B：每天收盤判一個方向 ────────────────────────────────────────────────
def call(m: list, h, l, price: float) -> dict:
    """PLAN §5：S1 還沒碰到重疊線 → 判 d；S2 越過重疊線、還沒到 W0.382 → 判 −d；S3 W0.382～0.618 → 不判；S4 越過 W0.618 → 判 −d"""
    st = structure(m, h, l, price)
    if not st or not st["beyond"]:
        return {"s": None, "call": 0}
    T, L1, X, d = st["T"]["p"], st["L1"]["p"], st["X"]["p"], st["d"]
    w382, w618 = X - 0.382 * (X - T), X - 0.618 * (X - T)
    y = lambda p: -d * p                                              # noqa: E731  反向段方向為正
    if y(price) < y(L1):
        return {"s": "S1", "call": d}
    if y(price) < y(w382):
        return {"s": "S2", "call": -d}
    if y(price) < y(w618):
        return {"s": "S3", "call": 0}
    return {"s": "S4", "call": -d}
