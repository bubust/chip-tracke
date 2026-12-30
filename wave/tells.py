"""B274 盤面判讀：她 12/28～12/29 文字裡的看盤方法，寫成「現在是哪一種狀態」（用戶 12/29「把它融入我們的程式的判斷」）。
純函式，只用收完的 K 棒。回測在 research/b274：只有「剛衝過就追＋兩層停損」比隨便挑好（資料重複用過，只當線索），其他沒用或分不出來 → 只說明現況，不改進場單的方向。"""
from __future__ import annotations

from typing import Optional

IN, OUT = 0.005, 0.006          # 兩層停損：15 分收破 0.5%／碰到 0.6%（她 38,785 → 38,590／38,555）


def box(piv: list) -> Optional[tuple]:
    """60 分最後 4 個確認的轉折 → (箱底, 箱頂)；太窄太寬不算箱子（跟 research/b274/run.py 同一條）"""
    p = piv[-4:]
    hi, lo = [float(q["p"]) for q in p if q["t"] == "H"], [float(q["p"]) for q in p if q["t"] == "L"]
    if len(p) < 4 or not hi or not lo:
        return None
    b, t = min(lo), max(hi)
    return (b, t) if 0.01 <= (t - b) / b <= 0.06 else None


def squeeze(days: list, swing: float = 0.04) -> Optional[tuple]:
    """B277 她 12/30「高點逐波降低、低點逐步墊高」：近 60 天從較早的那個極值開始，輪流取「之後的最低／最高」，一段至少 4%
    → (最後 3 個高點, 最後 3 個低點)；湊不滿 3 個高 3 個低就不算。日 K（含夜盤）{high, low}"""
    d = days[-60:]
    if len(d) < 30:
        return None
    H, L = [float(b["high"]) for b in d], [float(b["low"]) for b in d]
    iH, iL = H.index(max(H)), L.index(min(L))
    up, i = iH > iL, min(iH, iL)                                        # up＝下一個要找高點
    hs, ls = ([], [L[i]]) if up else ([H[i]], [])
    while i + 1 < len(d):
        v = (H if up else L)[i + 1:]
        x = max(v) if up else min(v)
        if abs(x / (ls if up else hs)[-1] - 1) < swing:
            break
        (hs if up else ls).append(x)
        i, up = i + 1 + v.index(x), not up
    return (hs[-3:], ls[-3:]) if len(hs) >= 3 and len(ls) >= 3 and hs[-3] > hs[-2] > hs[-1] and ls[-3] < ls[-2] < ls[-1] else None


def read(piv60: list, tent: Optional[dict], b15: list, b30: list, price: float, basis: Optional[dict] = None, days: Optional[list] = None) -> list:
    """→ [{k 名稱, t 白話, s 1 偏多／-1 偏空／0 中性, v 回測結果}]。piv60＝確認過的 60 分轉折 {time,p,t}、tent＝進行中的極值；
    b15／b30＝K 棒 {time,open,high,low,close,partial}；basis＝{now, prev 昨收時的價差, spot 現貨漲跌點, fut 期貨漲跌點}"""
    f = lambda v: f"{float(v):,.0f}"                                    # noqa: E731
    out, bx, old = [], box(piv60), box(piv60[:-1])
    d15, d30 = [b for b in b15 if not b.get("partial")], [b for b in b30 if not b.get("partial")]
    q = piv60[-1] if piv60 else None
    if old and q and old[0] <= price <= old[1] and (q["p"] > old[1] if q["t"] == "H" else q["p"] < old[0]):     # B277：最後一個轉折衝出前一個箱子、現在又跌回來 → 還是看原來的箱子
        T, up = (old[1], True) if q["t"] == "H" else (old[0], False)
        out.append({"k": "箱子", "s": 0, "v": "△", "t": f"衝過箱{'頂' if up else '底'} {f(T)}（最{'高' if up else '低'} {f(q['p'])}）又回到箱內 {f(old[0])}～{f(old[1])}：先當假突破，30 分收{'上' if up else '下'} {f(T)} 才算收復"})
        bx = None
    if bx and d15 and d30:
        lo, hi = bx
        t0 = max(q.get("confirmed") or q["time"] for q in piv60[-4:]) + 3600        # 箱子成形（最後一個轉折確認那根收完）之後才算；造出箱頂的那根不能算「衝過」
        aft = [b for b in d15 if b["time"] >= t0]
        o_hi, o_lo = [b["time"] for b in aft if b["high"] > hi], [b["time"] for b in aft if b["low"] < lo]
        s = 1 if price > hi else -1 if price < lo else 0 if not (o_hi or o_lo) else 1 if (o_hi or [0])[-1] >= (o_lo or [0])[-1] else -1      # 上下都碰過看最近那邊
        if not s:
            out.append({"k": "箱子", "s": 0, "v": "△", "t": f"在箱內 {f(lo)}～{f(hi)}：30 分收出去之前，不當突破"})
        else:
            T, mine, other = (hi, o_hi, o_lo) if s > 0 else (lo, o_lo, o_hi)
            w, nm, a, b = "上" if s > 0 else "下", f"箱{'頂' if s > 0 else '底'} {f(T)}", T * (1 - s * IN), T * (1 - s * OUT)
            hit = next((t for t in mine if t > (other or [0])[-1]), None)            # 這一趟第一次碰到
            c30 = [x for x in d30 if hit and x["time"] >= hit - 1800]
            cl = next((x for x in c30 if s * (x["close"] - T) > 0), None) if c30 and s * (c30[-1]["close"] - T) > 0 else None
            if lo <= price <= hi:
                out.append({"k": "箱子", "s": 0, "v": "△", "t": f"衝過{nm} 又回到箱內：先當假突破，等 30 分再收{w}去"})
            else:
                if cl:
                    back = any(s * ((x["low"] if s > 0 else x["high"]) - T) <= 0 and s * (x["close"] - T * (1 - s * .003)) >= 0 for x in aft if x["time"] > cl["time"] + 900)
                    t = f"30 分已收{w}{nm}，" + ("回踩過而且守住" if back else f"還沒回踩（她計畫裡的一種：第一次縮量{'回踩' if s > 0 else '反彈到'} {f(T)} {'守住再接' if s > 0 else '過不去再空'}，不追）")
                else:
                    t = f"碰過{nm}，30 分還沒收{w}去：還不算突破"
                out.append({"k": "箱子", "s": s if cl else 0, "v": "△", "t": t})
                out.append({"k": "兩層停損", "s": 0, "v": "△" if cl else "線索", "t": f"以{nm} 為準：15 分收{'破' if s > 0 else '過'} {f(a)} 就出，或碰到 {f(b)} 就出"})
    bx = bx or (old if out else None)
    if bx and d15 and d30:
        ups = [float(q["p"]) for q in piv60 if q["t"] == "H" and q["p"] > price] + ([float(tent["p"])] if tent and tent["t"] == "H" and tent["p"] > price else [])
        dns = [float(q["p"]) for q in piv60 if q["t"] == "L" and q["p"] < price] + [T for T in bx if T < price]
        if ups and dns:
            u, d = min(ups) - price, price - max(dns)
            t = f"上面 {f(min(ups))}（{f(u)} 點）、下面 {f(max(dns))}（{f(d)} 點）"
            out.append({"k": "位置", "s": 0, "v": "沒測", "t": t + ("：做多離壓力太近，不划算" if u * 1.5 < d else "：做空離支撐太近，不划算" if d * 1.5 < u else "：卡在中間，她寫過這種位置不做")})
            w = d15[-2:]
            if len(w) == 2 and all(x["high"] >= min(ups) * .998 and x["close"] < min(ups) for x in w) and u > 0:
                out.append({"k": "該過不過", "s": -1, "v": "沒測", "t": f"連兩根 15 分過不了 {f(min(ups))}：多單先收一部分"})
    ps = piv60[-2:] + ([tent] if tent else [])
    if len(ps) == 3:
        v = [(abs(y["p"] - x["p"]), max(1, round((y["time"] - x["time"]) / 3600))) for x, y in zip(ps, ps[1:])]
        r = [a / n for a, n in v]
        out.append({"k": "推升效率", "s": 0, "v": "沒用", "t": f"這段 {'漲' if ps[2]['t'] == 'H' else '跌'} {f(v[1][0])} 點、每小時約 {f(r[1])} 點；上一段 {f(v[0][0])} 點、每小時約 {f(r[0])} 點"})
    sq = squeeze(days or [])
    if sq:
        a = lambda v: "→".join(f(x) for x in v)                          # noqa: E731
        out.append({"k": "收斂", "s": 0, "v": "沒測", "t": f"高點 {a(sq[0])} 越來越低、低點 {a(sq[1])} 越來越高；站上 {f(sq[0][-2])} 或跌破 {f(sq[1][-1])} 才算打破"})
    if basis and basis.get("prev") is not None:
        n, p, sp, fu = (float(basis[k]) for k in ("now", "prev", "spot", "fut"))
        g = abs(n) < abs(p)
        t = (f"現貨 {sp:+,.0f} 點、期貨 {fu:+,.0f} 點，價差 {p:+,.0f} → {n:+,.0f}：")
        t += (("現貨跟上來" if sp > 0 else "期貨往下找現貨") if g and n > 0 else "期貨自己先跑，現貨還沒跟上" if not g and n * fu > 0 else "兩邊差不多")
        out.append({"k": "期現貨", "s": 0, "v": "分不出來", "t": t})
    return out
