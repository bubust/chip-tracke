"""B171 K 線「智慧看盤」（用戶 12/10：跳空缺口、上升／下降趨勢線、頸線、多頭／空頭走勢、假突破／假跌破、箱型整理…）。
純函式：吃前端畫出來的那一串 K 棒（含盤中那根），回傳要畫在圖上的東西；之後可以直接拿來回測（規則寫死在 PLAN-B171.md）。
轉折點跟 K 線圖上「前高／前低」標記同一套（price_levels.pivots／recent_high，前端 _swingPoints），自動畫的線才會接在看得到的點上。
全部還沒回測 △：只是把常用的看圖規則自動化，不是買賣訊號。"""
from __future__ import annotations

from typing import Optional

import numpy as np

from price_levels import pivots, recent_high

FAKE_WITHIN = 3          # 突破／跌破後 3 根內收回＝假突破／假跌破
STALE_LINE = 10          # 趨勢線穿過超過 10 根就不畫（跑完才補：正式站 6199 畫出很久以前的 91 元下降趨勢線）
STALE_NECK = 20          # 頸線突破超過 20 根就不畫
RECENT_FILL = 30         # 缺口：沒補的都畫，補完的只畫最近 30 根內補的（跑完才補：2330 兩年 61 個缺口，畫面太亂）
MIN_BARS = 30


def _atr(h, l, c, n: int = 14) -> float:
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    return float(np.mean(tr[-n:])) if len(tr) else 0.0


def _ma(c, n: int) -> Optional[float]:
    return float(np.mean(c[-n:])) if len(c) >= n else None


def swing_points(h, l) -> dict:
    """前高＝pivots(h, 5)＋還沒確認的近期高點；前低＝相鄰兩個 3 根波段高點之間的最低點（最後一段到昨天）——跟 K 線圖的「前高／前低」標記一樣"""
    n = len(h)

    def peaks(k):
        out = pivots(h, k, "high")
        r = recent_high(h, k) if n > k + 1 else None
        if r is not None and r not in out:
            out.append(r)
        return sorted(out)

    highs = peaks(5)
    bounds = peaks(3) + [n - 1]
    lows = []
    for a, b in zip(bounds[:-1], bounds[1:]):
        if b - a < 2:
            continue
        lows.append(a + 1 + int(np.argmin(l[a + 1:b])))
    return {"highs": highs, "lows": lows}


def gaps(o, h, l, c, min_pct: float = 0.002, look: int = 250) -> list:
    """跳空缺口：向上＝今天最低 ＞ 昨天最高（缺口 昨高～今低）、向下＝今天最高 ＜ 昨天最低（缺口 今高～昨低）。
    之後價格回到缺口另一邊＝補完（記第幾根補的）；缺口太小（< min_pct）不算。只看最近 look 根"""
    n = len(c)
    out = []
    for i in range(max(1, n - look), n):
        if l[i] > h[i - 1] and (l[i] - h[i - 1]) / c[i - 1] >= min_pct:
            lo, hi, d = float(h[i - 1]), float(l[i]), 1
            fill = next((k for k in range(i + 1, n) if l[k] <= lo), None)
        elif h[i] < l[i - 1] and (l[i - 1] - h[i]) / c[i - 1] >= min_pct:
            lo, hi, d = float(h[i]), float(l[i - 1]), -1
            fill = next((k for k in range(i + 1, n) if h[k] >= hi), None)
        else:
            continue
        out.append({"i": i, "lo": round(lo, 4), "hi": round(hi, 4), "dir": d, "fill": fill, "pct": round((hi - lo) / c[i - 1] * 100, 2)})
    return out


def _line(a: int, pa: float, b: int, pb: float):
    m = (pb - pa) / (b - a)
    return lambda k: pa + m * (k - a)


def trendline(h, l, c, piv: list, up: bool, tol: float) -> Optional[dict]:
    """上升趨勢線（up）＝最近兩個墊高的前低連線；下降趨勢線＝最近兩個降低的前高連線。
    兩點之間 K 棒不能穿過線超過 tol；之後收盤穿過線（超過 tol）＝跌破／突破，3 根內收回＝假跌破／假突破"""
    src = l if up else h
    s = 1 if up else -1
    n = len(c)
    for bi in range(len(piv) - 1, max(-1, len(piv) - 4), -1):
        b = piv[bi]
        for ai in range(bi - 1, max(-1, bi - 5), -1):
            a = piv[ai]
            if b - a < 5 or s * (src[b] - src[a]) <= 0:
                continue
            f = _line(a, float(src[a]), b, float(src[b]))
            if any(s * (src[k] - f(k)) < -tol for k in range(a + 1, b)):
                continue
            brk = fake = None
            k = b + 1
            while k < n:
                if s * (c[k] - f(k)) < -tol:
                    back = next((j for j in range(k + 1, min(n, k + 1 + FAKE_WITHIN)) if s * (c[j] - f(j)) >= 0), None)
                    if back is not None:
                        fake = back
                        k = back + 1
                        continue
                    brk = k
                    break
                k += 1
            end = n - 1
            return {"kind": "up_tl" if up else "down_tl", "a": int(a), "pa": round(float(src[a]), 4), "b": int(b), "pb": round(float(src[b]), 4),
                    "end": end, "pe": round(f(end), 4), "broken": brk, "fake": fake,
                    "label": ("上升趨勢線" if up else "下降趨勢線") + ("（已跌破）" if up and brk is not None else "（已突破）" if brk is not None else "")}
    return None


def box(h, l, c, atrp: float, min_len: int = 15, max_len: int = 80, recent: int = 15) -> Optional[dict]:
    """箱型整理：最近一段 K 棒的最高、最低差 ≤ 寬度上限（4.5 倍 ATR%，夾在 4%～18%），而且箱頂、箱底各碰過 2 次以上（隔 3 根以上才算另一次）。
    從最近往回找（箱子最晚結束在 recent 根前）、同一個結束點取最長的；結束點之後那根收在箱外＝突破／跌破，又回到箱內＝假突破／假跌破"""
    n = len(c)
    wmax = min(0.18, max(0.04, 4.5 * atrp))

    def touches(idx):
        g, last = 0, -99
        for k in idx:
            if k - last >= 3:
                g += 1
            last = k
        return g

    for e in range(n - 1, max(min_len - 1, n - 1 - recent), -1):
        for L in range(min(max_len, e + 1), min_len - 1, -1):
            s0 = e - L + 1
            top, bot = float(np.max(h[s0:e + 1])), float(np.min(l[s0:e + 1]))
            if bot <= 0 or (top - bot) / bot > wmax:
                continue
            band = 0.15 * (top - bot)
            nt = touches([k for k in range(s0, e + 1) if h[k] >= top - band])
            nb = touches([k for k in range(s0, e + 1) if l[k] <= bot + band])
            if nt < 2 or nb < 2:
                continue
            if e < n - 1 and bot <= c[e + 1] <= top:
                break                                               # 下一根還在箱內，不是這個結束點
            st, fake = "in", None
            if e < n - 1:
                out_up = c[e + 1] > top
                if c[-1] > top:
                    st = "up"
                elif c[-1] < bot:
                    st = "down"
                else:
                    back = next((k for k in range(e + 2, n) if bot <= c[k] <= top), None)
                    st, fake = ("fake_up" if out_up else "fake_down"), back
            return {"s": int(s0), "e": int(e), "top": round(top, 4), "bot": round(bot, 4), "state": st, "fake": fake,
                    "width_pct": round((top - bot) / bot * 100, 1)}
    return None


def neck_pattern(h, l, c, sw: dict, atrp: float, recent: int = 60) -> Optional[dict]:
    """頸線：W 底／M 頭（兩個差不多的低點／高點，中間的高點／低點＝頸線）、頭肩底／頭肩頂（中間最深，兩肩差不多，頸線＝兩個反彈高點連線）。
    只看最近 recent 根內完成右腳的；收盤過頸線＝突破，3 根內收回＝假突破"""
    n = len(c)
    hs, ls = sw["highs"], sw["lows"]
    sim = max(0.03, 1.0 * atrp)
    depth = max(0.04, 2.0 * atrp)
    cands = []
    for kind, piv, src, s in (("W", ls, l, 1), ("M", hs, h, -1)):
        if len(piv) >= 3:                                         # 頭肩
            a, b, d = piv[-3], piv[-2], piv[-1]
            if d >= n - recent and s * (src[a] - src[b]) > 0 and s * (src[d] - src[b]) > 0 \
                    and abs(src[a] - src[d]) / src[a] <= max(0.05, 1.5 * atrp) \
                    and s * ((min(src[a], src[d]) if s > 0 else max(src[a], src[d])) - src[b]) / src[b] >= sim:
                opp = h if s > 0 else l
                k1 = a + (int(np.argmax(opp[a:b + 1])) if s > 0 else int(np.argmin(opp[a:b + 1])))
                k2 = b + (int(np.argmax(opp[b:d + 1])) if s > 0 else int(np.argmin(opp[b:d + 1])))
                if k2 > k1:
                    cands.append({"kind": "HS_bot" if s > 0 else "HS_top", "pts": [int(a), int(b), int(d)], "n1": int(k1), "n2": int(k2),
                                  "p1": float(opp[k1]), "p2": float(opp[k2]), "s": s, "right": int(d)})
        if len(piv) >= 2:                                         # W／M
            a, b = piv[-2], piv[-1]
            if b >= n - recent and b - a >= 8 and abs(src[b] - src[a]) / src[a] <= sim:
                opp = h if s > 0 else l
                k = a + (int(np.argmax(opp[a:b + 1])) if s > 0 else int(np.argmin(opp[a:b + 1])))
                nk = float(opp[k])
                ext = max(src[a], src[b]) if s > 0 else min(src[a], src[b])
                pre = (h if s > 0 else l)[max(0, a - 40):a]
                came = len(pre) and s * ((float(np.max(pre)) if s > 0 else float(np.min(pre))) - nk) > 0   # B171 跑完才補：前面要有一段跌下來（漲上去）
                if s * (nk - ext) / nk >= depth and came:
                    cands.append({"kind": kind, "pts": [int(a), int(b)], "n1": int(k), "n2": int(k), "p1": nk, "p2": nk, "s": s, "right": int(b)})
    # 現價已經跌破兩個底（漲過兩個頭）＝型態失效，不畫（B171 跑完才補）
    cands = [x for x in cands if s_ok(x, h, l, c)]
    if not cands:
        return None
    pt = max(cands, key=lambda x: (x["right"], x["kind"].startswith("HS")))
    s, d = pt["s"], pt["right"]
    f = _line(pt["n1"], pt["p1"], pt["n2"], pt["p2"]) if pt["n2"] > pt["n1"] else (lambda k, v=pt["p1"]: v)
    brk = fake = None
    k = d + 1
    while k < n:
        if s * (c[k] - f(k)) > 0:
            back = next((j for j in range(k + 1, min(n, k + 1 + FAKE_WITHIN)) if s * (c[j] - f(j)) <= 0), None)
            if back is not None:
                fake = back
                k = back + 1
                continue
            brk = k
            break
        k += 1
    name = {"W": "W 底", "M": "M 頭", "HS_bot": "頭肩底", "HS_top": "頭肩頂"}[pt["kind"]]
    return {"kind": pt["kind"], "name": name, "pts": pt["pts"], "a": pt["n1"], "pa": round(pt["p1"], 4), "end": n - 1, "pe": round(f(n - 1), 4),
            "broken": brk, "fake": fake, "dir": s,
            "label": f"{name}頸線" + (("（已突破）" if s > 0 else "（已跌破）") if brk is not None else "")}


def s_ok(x: dict, h, l, c) -> bool:
    src = l if x["s"] > 0 else h
    ext = min(src[i] for i in x["pts"]) if x["s"] > 0 else max(src[i] for i in x["pts"])
    return x["s"] * (c[-1] - ext) >= 0


def trend_state(h, l, c, sw: dict) -> dict:
    """多頭走勢＝最近兩個前高、前低都墊高（收盤在 20 日線上）；空頭走勢＝都降低（收盤在 20 日線下）；其他＝盤整"""
    hs, ls = sw["highs"], sw["lows"]
    ma20 = _ma(c, 20)
    if len(hs) < 2 or len(ls) < 2:
        return {"state": "side", "text": "轉折不夠，還看不出方向"}
    h1, h2, l1, l2 = h[hs[-2]], h[hs[-1]], l[ls[-2]], l[ls[-1]]
    up, dn = h2 > h1 and l2 > l1, h2 < h1 and l2 < l1
    above = ma20 is not None and c[-1] >= ma20
    f = lambda v: f"{v:,.2f}".rstrip("0").rstrip(".")               # noqa: E731
    pts = f"前高 {f(h1)}→{f(h2)}、前低 {f(l1)}→{f(l2)}"
    if up:
        return {"state": "bull" if above else "bull_pull", "text": ("多頭走勢" if above else "多頭走勢・拉回到 20 日線下") + f"（{pts} 都墊高）"}
    if dn:
        return {"state": "bear" if not above else "bear_bounce", "text": ("空頭走勢" if not above else "空頭走勢・反彈到 20 日線上") + f"（{pts} 都降低）"}
    return {"state": "side", "text": f"盤整（{pts}，高低點方向不一致）"}


def analyze(bars: list, interval: str = "1d") -> dict:
    """bars＝[{o,h,l,c,v}]（舊→新，跟圖上一樣）。回傳 index 都是 bars 的位置"""
    n = len(bars)
    if n < MIN_BARS:
        return {"ok": False, "msg": f"K 棒太少（{n} 根），至少 {MIN_BARS} 根"}
    o, h, l, c = (np.array([float(b.get(k) or 0) for b in bars]) for k in ("o", "h", "l", "c"))
    if np.any(c <= 0):
        c = np.where(c <= 0, np.nan, c)
        c = np.nan_to_num(c, nan=float(np.nanmean(c)))
    atr = _atr(h, l, c)
    atrp = atr / c[-1] if c[-1] else 0.02
    tol = 0.25 * atr
    sw = swing_points(h, l)
    tr = trend_state(h, l, c, sw)
    lines = [x for x in (trendline(h, l, c, sw["lows"], True, tol), trendline(h, l, c, sw["highs"], False, tol)) if x]
    lines = [x for x in lines if x["broken"] is None or n - 1 - x["broken"] <= STALE_LINE]          # 很久以前就穿過的線＝已經沒用（B171 跑完才補）
    bx = box(h, l, c, atrp)
    nk = neck_pattern(h, l, c, sw, atrp)
    if nk and nk["broken"] is not None and n - 1 - nk["broken"] > STALE_NECK:
        nk = None
    gp = [g for g in gaps(o, h, l, c, min_pct=0.003) if g["fill"] is None or n - 1 - g["fill"] <= RECENT_FILL]
    events = []
    f = lambda v: f"{v:,.2f}".rstrip("0").rstrip(".")               # noqa: E731
    if bx and bx["fake"] is not None:
        up = bx["state"] == "fake_up"
        events.append({"i": bx["fake"], "kind": "fake_up" if up else "fake_down", "label": "假突破箱頂" if up else "假跌破箱底"})
    for ln in lines:
        if ln["fake"] is not None:
            up = ln["kind"] == "up_tl"
            events.append({"i": ln["fake"], "kind": "fake_down" if up else "fake_up", "label": "假跌破趨勢線" if up else "假突破趨勢線"})
    if nk and nk["fake"] is not None:
        events.append({"i": nk["fake"], "kind": "fake_up" if nk["dir"] > 0 else "fake_down", "label": f"假{'突破' if nk['dir'] > 0 else '跌破'}頸線"})
    events.sort(key=lambda x: x["i"])
    # 一句話
    parts = [tr["text"].split("（")[0]]
    if bx:
        parts.append({"in": f"箱型整理 {f(bx['bot'])}～{f(bx['top'])}", "up": f"突破箱頂 {f(bx['top'])}", "down": f"跌破箱底 {f(bx['bot'])}",
                      "fake_up": f"假突破箱頂 {f(bx['top'])}、回到箱內", "fake_down": f"假跌破箱底 {f(bx['bot'])}、回到箱內"}[bx["state"]])
    if nk:
        parts.append(f"{nk['name']}頸線 {f(nk['pe'])} " + ("已突破" if nk["dir"] > 0 and nk["broken"] is not None else
                                                       "已跌破" if nk["broken"] is not None else ("還沒突破" if nk["dir"] > 0 else "還沒跌破")))
    for ln in lines:
        up = ln["kind"] == "up_tl"
        parts.append(f"{'上升' if up else '下降'}趨勢線 {f(ln['pe'])} " + (("已跌破" if up else "已突破") if ln["broken"] is not None else ("守住" if up else "壓著")))
    price = c[-1]
    op = [g for g in gp if g["fill"] is None]
    above = min((g for g in op if g["lo"] > price), key=lambda g: g["lo"], default=None)
    below = max((g for g in op if g["hi"] < price), key=lambda g: g["hi"], default=None)
    if above:
        parts.append(f"上方缺口 {f(above['lo'])}～{f(above['hi'])} 未補")
    if below:
        parts.append(f"下方缺口 {f(below['lo'])}～{f(below['hi'])} 未補")
    return {"ok": True, "interval": interval, "n": n, "atr": round(atr, 4), "trend": tr, "swings": sw, "lines": lines, "box": bx, "neck": nk,
            "gaps": gp, "events": events, "summary": "｜".join(parts), "note": "智慧看盤：把常用的看圖規則自動畫出來，還沒回測 △，不是買賣訊號"}
