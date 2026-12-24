"""B192 大盤解析最上面的五塊（用戶 12/16：「要知道現在在什麼位階、她怎麼看、系統怎麼看……我是要你把邏輯做好」）。

系統這一份只用日 K＋60 分轉折自己算（不讀她的價位、不用她的命名）：
- 結構＝日 K small 轉折併段（scenario.struct_of，跟引擎同一套）→ 大段 T→X、反向段 X→rb、rb 之後的回頭段（到現在的極值）。
- 三個條件：① 日線站上 5 日線（唯一決定方向）② 60 分站上低點前最後一個高點（只給時機）③ 反向段途中的低點守住或破了又站回。
- 怎麼做只給一套：進場一定是「站上某條線」的確認單，停損在回頭段極值外面，出場挑現價上面的回撤價位。
大段往上（d＝+1）時全部反過來：價位取負號算完再轉回來，文字換成反方向的詞。方向、價位都沒回測（△）。"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np

from . import scenario as SC

WORDS = {
    1: {"big": "大跌段", "ctr": "反彈", "pb": "回檔", "up": "站上", "dn": "跌破", "stopw": "止跌", "go": "多", "back": "空",
        "Xn": "大跌低點", "Tn": "大跌起點", "rbn": "反彈高點", "lown": "回檔低點", "ksn": "反彈途中的低點", "hi60": "60 分高點",
        "head": "大跌後的反彈", "ctrv": "彈回", "pbv": "回掉", "extn": "低點", "re": "站回", "tgv": "收回", "retest": "回踩 5 日線 {} 不破"},
    -1: {"big": "大漲段", "ctr": "回檔", "pb": "反彈", "up": "跌破", "dn": "站上", "stopw": "止漲", "go": "空", "back": "多",
         "Xn": "大漲高點", "Tn": "大漲起點", "rbn": "回檔低點", "lown": "反彈高點", "ksn": "回檔途中的高點", "hi60": "60 分低點",
         "head": "大漲後的回檔", "ctrv": "回掉", "pbv": "收回", "extn": "高點", "re": "跌回", "tgv": "回吐", "retest": "反彈到 5 日線 {} 站不上"},
}
NOTE = "系統只看轉折自己算（日 K 定方向、60 分只抓時機）；方向和價位都還沒回測 △，只當紀律參考"


def _f(v) -> str:
    return f"{float(v):,.0f}"


def depth(pr: float) -> str:
    """回頭段佔反向段的比例 → 白話"""
    return ("淺" if pr < 0.382 else "正常" if pr < 0.618 else "深" if pr < 0.786 else "很深、接近起點" if pr < 1 else "超過起點")


def _e60(p60: Optional[list], low: float) -> Optional[float]:
    """（已轉成「往上找」的方向）60 分轉折裡、回頭段極值那個低點之前最後一個高點＝站上它＝低不破低後 60 分轉強"""
    ps = [q for q in (p60 or []) if q.get("p") is not None and q.get("t") in ("H", "L")]
    ks = [j for j, q in enumerate(ps) if q["t"] == "L" and abs(q["p"] - low) <= 0.003 * abs(low)]
    if not ks:
        return None
    k = ks[-1]
    hs = [q["p"] for q in ps[:k] if q["t"] == "H"]
    return float(hs[-1]) if hs and hs[-1] > low else None


FLIP = 0.786          # B209 用戶 12/18：反向段走掉大段的 0.786 倍以上＝原本的大段被吃掉，改拿反向段當大段（None＝舊版，回測對照用）


def flip(st: dict, h, l, price: float) -> dict:
    """B209：反向段 X→rb 走掉大段 T→X 的 FLIP 倍以上 → 大段改成 X→rb，新的反向段終點＝rb 之後往回走最遠的價位（含現價）"""
    A, B = abs(st["X"]["p"] - st["T"]["p"]), abs(st["rb"] - st["X"]["p"])
    if FLIP is None or A <= 0 or B < FLIP * A:
        return st
    d = -int(st["d"])                                                 # 新大段的方向
    i0 = int(st.get("rb_i") if st.get("rb_i") is not None else st["X"]["i"])
    seg = (np.asarray(h, dtype=float) if d < 0 else -np.asarray(l, dtype=float))[i0 + 1:]   # 新反向段往 -d 走：大段往下時找最高
    if len(seg):
        k = int(np.argmax(seg))
        rb_i = i0 + 1 + k
        rb = float(np.asarray(h if d < 0 else l, dtype=float)[rb_i])
    else:
        rb, rb_i = float(price), i0
    if (price - rb) * (-d) > 0:                                       # 現價比它更遠（盤中延伸）
        rb = float(price)
    newX = {"p": float(st["rb"]), "i": i0, "t": "L" if d < 0 else "H"}
    return dict(st, T=st["X"], X=newX, d=d, rb=rb, rb_i=rb_i, flip=True)


RR = 2.0              # B198 用戶 12/17：風報比至少 1:3 → B199 改 1:2
MIN_RISK = 0.003      # 分 K 停損至少留現價的 0.3%（約 110 點），太近會被正常波動洗掉


def swing_entry(ps: list, low: float, P: float, minrisk: float) -> Optional[tuple]:
    """（已轉成「往上找」的方向）分 K 轉折：最後一個低點＝停損、它之後（或之前）最近的高點＝站上就進。回 (進場, 停損)"""
    ps = [q for q in ps or [] if q.get("t") in ("H", "L")]
    ls = [j for j, q in enumerate(ps) if q["t"] == "L"]
    if not ls:
        return None
    k = ls[-1]
    Lr = float(ps[k]["p"])
    if Lr < low - 1e-9:
        return None
    hs = [float(q["p"]) for q in ps if q["t"] == "H"]
    hk = [float(q["p"]) for q in ps[k + 1:] if q["t"] == "H"] or [float(q["p"]) for q in ps[:k] if q["t"] == "H"][-1:]
    if not hs or not hk:
        return None
    E = max(hk[-1], P) if hk[-1] > P else P
    S = min(Lr, E - minrisk)
    return (E, S) if E > S else None


def other_side(pv: list, pv15: list, P: float, rb: float, low: float, X: float, A: float) -> dict:
    """B223 用戶 12/23「多空都做 不要專注單向」：④ 的反方向（順著回頭段／大段）。輸入是「往上找」的方向，這裡全部取負號再算同一套 swing_entry。
    回 {E, S, T, tn, tf} 或 {need, E, T, tf}（還沒有 1:2：停損最遠能放哪）或 {}；價位都是傳進來的那個方向"""
    neg = lambda ps: [{"p": -float(q["p"]), "t": "L" if q["t"] == "H" else "H"} for q in ps]   # noqa: E731
    p_, lim = -P, -rb
    tg = [(-low, "low"), (-X, "X"), (-X + 0.236 * A, "x236"), (-X + 0.382 * A, "x382")]
    wait = {}
    for nm, ps in (("60 分", neg(pv)), ("15 分", neg(pv15))):
        cd = swing_entry(ps, lim, p_, MIN_RISK * abs(P))
        if cd:
            E_, S_ = cd
            t_ = next(((v, n) for v, n in tg if v > max(p_, E_) and v - E_ >= RR * (E_ - S_)), None)
            if t_:
                return {"E": -E_, "S": -S_, "T": -t_[0], "tn": t_[1], "tf": nm, "now": E_ <= p_}
        cd = swing_entry(ps, lim, p_, 0.0)
        if cd and cd[0] > p_:
            v = max(x for x, _ in tg)
            need = cd[0] - (v - cd[0]) / RR
            if v > cd[0] and lim < need < p_:                         # 現價已經越過停損那條＝這個條件做不到了
                wait = {"E": -cd[0], "need": -need, "T": -v, "tf": nm}   # 15 分的蓋過 60 分（比較近）
    return wait


@lru_cache(maxsize=1)
def entry_bt() -> dict:
    """B223 每個方向的回測數字（research/b223/run2.py 產生，不手寫）"""
    try:
        return json.loads((Path(__file__).parent / "entry_bt.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ticket(side: int, src: str, price: float, od: Optional[dict], why: str = "", wait: Optional[dict] = None, sdir: int = 0) -> dict:
    """B223 進場單（用戶 12/23：「最好的時機進場 停損多少 目標多少」「多空都做」）：一個方向一張。
    od＝{E, S, T, how(close/limit/stop), tf, tn}；st＝go（條件到了）／wait（等價位）／no（沒有划算的進場）。src＝s（反向段方向）／o（反方向），對應回測數字"""
    up = side > 0
    t = {"side": side, "name": "做多" if up else "做空", "against": bool(sdir and sdir != side), "bt": (entry_bt().get(src) or {}).get(str(side))}
    if od:
        E_, S_, T_ = float(od["E"]), float(od["S"]), float(od["T"])
        cross, back = ("站上", "回踩") if up else ("跌破", "反彈")
        if od["how"] == "limit":
            go = abs(price - E_) <= 0.002 * abs(price)
            now = f"{od['tf']}條件到了，在 {_f(E_)} 附近可以進" if go else f"等{back}到 {_f(E_)}"
        else:
            go = False
            now = f"等日線收盤{cross} {_f(E_)}" if od["how"] == "close" else f"等 {od['tf']}{cross} {_f(E_)}"
        t.update(st="go" if go else "wait", now=now, E=round(E_, 2), S=round(S_, 2), T=round(T_, 2), sp=round(abs(E_ - S_)), tp=round(abs(T_ - E_)),
                 rr=round(abs(T_ - E_) / abs(E_ - S_), 1), tn=od.get("tn"), tf=od["tf"])
    else:
        t.update(st="no", now=why)
        if wait:
            t["next"] = (f"{wait['tf']}{'拉回不破' if up else '反彈不過'} {_f(wait['need'])}、再{'站上' if up else '跌破'} {_f(wait['E'])} 就可以進"
                         f"（停損 {_f(wait['need'])}、目標 {_f(wait['T'])}）")
    return t


def build(h, l, c, price: float, p60: Optional[list] = None, her: Optional[dict] = None, p15: Optional[list] = None) -> Optional[dict]:
    """日 K（最後一根可以是盤中那根）＋60 分轉折 [{p, t}] → 五塊的資料。her＝她最新一篇的摘要（stock_wave.her_brief），沒有就不比"""
    h, l, c = (np.asarray(x, dtype=float) for x in (h, l, c))
    price = float(price)
    if len(c) < 30:
        return None
    st, m = SC.struct_of(h, l, c, price, "small")
    if not st:
        return None
    st = flip(st, h, l, price)
    d = int(st["d"])
    s = -d                                                            # 反向段的方向：+1＝反彈（找多）、−1＝回檔（找空）
    W = WORDS[s]
    o = lambda v: s * float(v)                                        # noqa: E731  轉成「往上找」的方向
    T, X, rb = o(st["T"]["p"]), o(st["X"]["p"]), o(st["rb"])
    rb_i = int(st.get("rb_i") if st.get("rb_i") is not None else st["X"]["i"])
    P = o(price)
    lo_arr = (l if s > 0 else -h)[rb_i + 1:]
    low = min([P] + ([float(np.min(lo_arr))] if len(lo_arr) else []))   # 回頭段極值（含盤中；已經轉過方向）
    ks = None                                                         # 反向段途中最後一個跟 X 同類的轉折（大跌時＝反彈途中的低點）
    for q in m:
        if st["X"]["i"] < q["i"] < rb_i and q["t"] == st["X"]["t"]:
            ks = o(q["p"])
    ma5 = o(np.mean(c[-5:])) if len(c) >= 5 else None
    pv = [{"p": o(q["p"]), "t": (q["t"] if s > 0 else {"H": "L", "L": "H"}[q["t"]])} for q in (p60 or []) if q.get("p") is not None]
    e60 = _e60(pv, low)
    pv15 = [{"p": o(q["p"]), "t": (q["t"] if s > 0 else {"H": "L", "L": "H"}[q["t"]])} for q in (p15 or []) if q.get("p") is not None]
    A, B, C = T - X, rb - X, rb - low
    R = lambda v: None if v is None else round(s * float(v), 2)       # noqa: E731  轉回真的價位
    f = lambda v: _f(R(v))                                            # noqa: E731
    rr = B / A if A > 0 else 0.0
    pr = C / B if B > 0 else 0.0
    trend = B <= 0 or rr < 0.236
    brk = (not trend) and low < X and P < X                           # B195：跌破起點後又站回起點上面＝假跌破，不算延續（加權 12/17：34,848 破 35,442 後回到 38,267）

    # ① 現在位階
    pos_lines = [f"{W['big']} {f(T)}→{f(X)}（{'跌' if s > 0 else '漲'} {_f(A)} 點）"]
    if trend:
        title = f"{W['big']}還在走（{W['ctr']}還不到大段的 0.236）"
    else:
        pos_lines.append(f"{W['ctr']}段 {f(X)}→{f(rb)}（{W['ctrv']}{W['big'][:2]}的 {rr * 100:.0f}%）")
        pos_lines.append(f"{W['pb']}段 {f(rb)}→{f(low)}（{W['pbv']}{W['ctr']}的 {pr * 100:.0f}%，{depth(pr)}）")
        title = (f"{W['pb']}超過{W['ctr']}起點 {f(X)}：{W['big']}延續" if brk
                 else f"{W['head']}・{W['pbv']} {pr * 100:.0f}%（{depth(pr)}）")
    pos_lines.append(f"現在 {_f(price)}")
    marks = [{"p": R(X), "k": "X", "t": W["Xn"]}, {"p": R(T), "k": "T", "t": W["Tn"]}]
    if not trend:
        marks += [{"p": R(rb), "k": "rb", "t": W["rbn"]}, {"p": R(low), "k": "low", "t": W["lown"]}]
    if ks is not None and not trend:
        marks.append({"p": R(ks), "k": "ks", "t": W["ksn"]})
    pos = {"title": title, "lines": pos_lines, "ratio": None if trend else round(pr, 3), "depth": None if trend else depth(pr),
           "bar": {"lo": R(min(X, T, low)) if s > 0 else R(max(X, T, low)), "hi": R(max(X, T, rb)) if s > 0 else R(min(X, T, rb)),
                   "price": round(price, 2), "marks": marks}}

    # ② 系統怎麼看：三個條件
    checks = []
    c1 = ma5 is not None and P >= ma5
    if ma5 is not None:
        checks.append({"ok": c1, "main": True, "p": R(ma5), "t": f"日線：{W['up']} 5 日線 {f(ma5)}（收盤才算；定方向）"})
    c2 = e60 is not None and P > e60
    if e60 is not None:
        checks.append({"ok": c2, "p": R(e60), "t": f"60 分：{W['up']} {f(e60)}（{W['extn']}前最後一個 {W['hi60']}；"
                       + ("低不破低後轉強" if s > 0 else "高不過高後轉弱") + "，抓時機）"})
    c3 = None
    if ks is not None and not trend:
        if low >= ks:
            c3, t3 = True, f"{W['ksn']} {f(ks)}：守住（{'低點墊高' if s > 0 else '高點下降'}）"
        elif P >= ks:
            c3, t3 = True, f"{W['ksn']} {f(ks)}：{W['dn']}又{W['re']}（假{W['dn']}）"
        else:
            c3, t3 = False, f"{W['ksn']} {f(ks)}：{W['dn']}了、還沒{W['re']}"
        checks.append({"ok": c3, "p": R(ks), "t": t3})
    if trend or brk:
        od, state = -1, "trend" if trend else "break"
        label = f"{W['big']}還在走：不逆勢" if trend else f"{W['ctr']}結構失敗、{W['big']}延續"
    elif c1:
        od, state, label = 1, "ok", f"{W['stopw']}確認：偏{W['go']}"
    elif c2 or c3:
        od, state, label = 0, "early", f"有{W['stopw']}跡象、還沒確認：等"
    else:
        od, state, label = 0, "falling", f"還在{W['pb']}、沒有{W['stopw']}訊號：等"
    sdir = s * od
    n_ok = sum(1 for x in checks if x["ok"])
    sys_ = {"dir": sdir, "state": state, "label": label, "checks": checks, "n_ok": n_ok}

    # ③ 怎麼做（一套）——B198 用戶 12/17「改成用 60 分或 15 分找比較近的進場點，要符合風報比 1:3」（B199 改 1:2）：
    # 先看日線進場（站上 5 日線、停損在回頭段極值）有沒有 1:2；沒有就用 60 分、再用 15 分的「低不破低後站上前高」當進場、前低當停損；都不到 1:2 就不進場
    tg = [(low + r * C, f"{W['tgv']}{W['pb']}段的 {r}") for r in (0.382, 0.5, 0.618)] + [(rb, W["rbn"])]
    rows, risk, wt, main = [], None, None, None                       # B223 wt／main：給進場單用的（停損最遠能放哪、真的可以做的那套）
    if od >= 0:
        ent = ma5 if ma5 is not None else P                            # 日線的進場價：站上（或回踩）5 日線
        hit3 = lambda e, rk: next(((v, n) for v, n in tg if v > max(P, e) and rk > 0 and v - e >= RR * rk), None)   # noqa: E731
        d_t = hit3(ent, ent - low) if ent > low else None
        intra = None
        if not d_t:
            for nm, ps in (("60 分", pv), ("15 分", pv15)):
                cd = swing_entry(ps, low, P, MIN_RISK * abs(P))
                if cd and cd[0] - cd[1] < ent - low:
                    t_ = hit3(cd[0], cd[0] - cd[1])
                    if t_:
                        intra = (nm, cd[0], cd[1], t_)
                        break
        far = abs(low - X)
        nodo = {"k": "不做", "p": None,
                "t": (f"不做{W['back']}" if od > 0 else
                      f"不在 {f(low)} 附近先接；不追{W['back']}" + (f"（已經{W['pbv']}{W['ctr']}的 {pr * 100:.0f}%，離{W['Xn']} {f(X)} 只剩 {_f(far)} 點）" if pr >= 0.618 else ""))}
        rr = lambda e, st_, t: f"從 {f(e)} 進：停損 {_f(e - st_)} 點、目標 +{_f(t - e)} 點＝風報比 1:{(t - e) / (e - st_):.1f}"   # noqa: E731
        if d_t:                                                        # 日線進場就有 1:2
            if od == 0:
                rows.append({"k": "進場", "p": R(ent), "how": "close", "t": f"日線收盤{W['up']} 5 日線才進{W['go']}（確認了才進，不在{'低點' if s > 0 else '高點'}接）"})
            else:
                rows.append({"k": "進場", "p": R(ent), "how": "limit", "t": f"已確認：有單續抱；沒單等{W['retest'].format(f(ent))}再進"})
            rows.append({"k": "停損", "p": R(low), "t": f"{W['dn']}{W['lown']}就出（{W['pb']}還沒走完）"})
            rows.append({"k": "出場", "p": R(d_t[0]), "t": f"{d_t[1]}（至少 1:{RR:g} 才出）"})
            rows.append(nodo)
            risk = rr(ent, low, d_t[0])
            main = {"E": R(ent), "S": R(low), "T": R(d_t[0]), "how": "close" if od == 0 else "limit", "tf": "日線", "tn": d_t[1]}
        elif intra:                                                    # 日線太遠 → 60 分／15 分的轉折找近的進場
            nm, E_, S_, t_ = intra
            now_ = E_ <= P
            rows.append({"k": "進場", "p": R(E_), "how": "limit" if now_ else "stop", "tf": nm, "t": (f"{nm}已{W['up']}前{'高' if s > 0 else '低'}：{'回踩' if s > 0 else '反彈'}不破就進{W['go']}" if now_
                                                       else f"{nm}{W['up']}前{'高' if s > 0 else '低'}才進{W['go']}（{'低不破低' if s > 0 else '高不過高'}之後轉{'強' if s > 0 else '弱'}；比日線早、停損近）")})
            rows.append({"k": "停損", "p": R(S_), "t": f"{W['dn']} {nm}前{'低' if s > 0 else '高'}就出（至少留 {MIN_RISK * 100:.1f}% 空間）"})
            rows.append({"k": "出場", "p": R(t_[0]), "t": f"{t_[1]}（1:{RR:g} 以上）"})
            if od == 0 and ma5 is not None:
                rows.append({"k": "加碼", "p": R(ma5), "t": f"日線收盤{W['up']} 5 日線＝方向確認，再加碼、停損移到進場價"})
            rows.append(nodo)
            risk = rr(E_, S_, t_[0])
            main = {"E": R(E_), "S": R(S_), "T": R(t_[0]), "how": "limit" if now_ else "stop", "tf": nm, "tn": t_[1]}
        else:                                                          # 都不到 1:2：不進場
            xs = [(v, n) for v, n in tg if v > max(P, ent)]
            rows.append({"k": "進場", "p": None, "t": f"現在沒有風報比 1:{RR:g} 的進場點：等 60 分／15 分走出{'低不破低' if s > 0 else '高不過高'}、或拉回更近再看"})
            for nm, ps in (("15 分", pv15), ("60 分", pv)):           # 告訴你怎樣才會有 1:2：前高站上（目標看到反向段終點）時，停損最遠只能放多少
                cd = swing_entry(ps, low, P, 0.0)
                if cd and cd[0] > P and rb > cd[0]:
                    need = cd[0] - (rb - cd[0]) / RR
                    if low < need < P:                                 # B223：現價已經在它下面＝已經破了，不列
                        wt = {"E": R(cd[0]), "need": R(need), "T": R(rb), "tf": nm}
                        rows.append({"k": "等", "p": R(cd[0]), "t": f"{nm}{'拉回不破' if s > 0 else '反彈不過'} {f(need)} 做出{'低' if s > 0 else '高'}點、"
                                                                    f"再{W['up']} {f(cd[0])} 就有 1:{RR:g}（停損放那個{'低' if s > 0 else '高'}點、目標 {f(rb)}）"})
                        break
            if ma5 is not None:
                rows.append({"k": "觀察", "p": R(ma5), "t": f"日線收盤{W['up']} 5 日線＝方向確認（但停損 {f(low)} 太遠）"})
            rows.append(nodo)
            if xs and ent > low:
                risk = rr(ent, low, xs[0][0]) + f"，不到 1:{RR:g}"
    else:
        rows.append({"k": "進場", "p": None, "t": f"不進場：{W['big']}還在走，不逆勢做{W['go']}；也不在{'低點' if s > 0 else '高點'}追{W['back']}"})
        rows.append({"k": "不做", "p": None, "t": f"不做{W['go']}；等{W['ctr']}走出來、再看這裡的三個條件"})
    plan = {"dir": sdir, "rows": rows, "risk": risk, "side": s}       # side：進場的方向（+1 做多、−1 做空；B200 回測用）

    # B223 反方向（順著回頭段／大段）也算一套，兩個方向各一張進場單（做多在前）
    ot = other_side(pv, pv15, P, rb, low, X, A)
    plan["other"] = {**{k: R(ot[k]) for k in ("E", "S", "T", "need") if k in ot}, **{k: ot[k] for k in ("tn", "tf", "now") if k in ot}, "side": -s}
    po = plan["other"]
    tn = {"low": W["lown"], "X": W["Xn"], "x236": f"{W['big']}再延伸 0.236", "x382": f"{W['big']}再延伸 0.382"}
    o_od = {**po, "how": "limit" if po["now"] else "stop", "tn": tn[po["tn"]]} if "S" in po else None
    far_ = f"現在沒有風報比 1:{RR:g} 的進場點"
    plan["tickets"] = sorted([ticket(s, "s", price, main, f"先不進：{W['big']}還在走，不逆勢" if od < 0 else far_, wt, sdir),
                              ticket(-s, "o", price, o_od, far_, po if "need" in po else None, sdir)], key=lambda t: -t["side"])

    # ④ 跟她比
    badge = None
    if her and not her.get("none") and her.get("dir") is not None:
        hd = int(her["dir"])
        dw = {1: "偏多", -1: "偏空", 0: "等"}
        if hd and sdir and hd == sdir:
            badge = {"k": "ok", "t": "✅ 方向一致"}
        elif hd and sdir:
            badge = {"k": "warn", "t": "⚠️ 看法相反"}
        elif hd == sdir == 0:
            badge = {"k": "ok", "t": "✅ 都在等"}
        else:
            badge = {"k": "wait", "t": f"⏳ 她{dw[hd]}、系統{dw[sdir]}"}
        e_sys = next((r for r in rows if r["k"] == "進場" and r.get("p") is not None), None)
        if hd and her.get("E") is not None and e_sys and hd == s and od >= 0:
            act = "試多" if hd > 0 else "試空"
            badge["diff"] = (f"差在進場：她在 {_f(her['E'])} 先{act}" + (f"（看錯線 {_f(her['fail'])}）" if her.get("fail") is not None else "")
                             + f"；系統等 {_f(e_sys['p'])} 確認才進（停損 {f(low)}）")
        if her.get("warn"):
            badge["t"] += f"（她的{her.get('fail_k', '看錯線')}被碰過）"
    return {"ok": True, "d": d, "flip": bool(st.get("flip")), "pos": pos, "sys": sys_, "plan": plan, "her": her, "badge": badge, "note": NOTE,
            "st": {"T": R(T), "L1": round(float(st["L1"]["p"]), 2), "H2": round(float(st["H2"]["p"]), 2), "X": R(X), "rb": R(rb),
                   "low": R(low), "ks": R(ks), "ma5": R(ma5), "e60": R(e60)}}


def text(b: Optional[dict]) -> list:
    """給「問問題」的 AI：最上面四塊的白話（回答不能跟上面打架）"""
    if not b or not b.get("ok"):
        return []
    L = [f"【最上面：現在位階】{b['pos']['title']}；" + "；".join(b["pos"]["lines"])]
    hr = b.get("her") or {}
    if hr.get("none"):
        L.append(f"【她怎麼看】{hr.get('t', '')}")
    elif hr:
        L.append(f"【她怎麼看（她 {hr.get('date', '')} 的貼文，價位是她寫的）】{hr.get('t', '')}；{hr.get('act', '')}"
                 + (f"；{hr.get('fail_k', '看錯線')}：{hr['fail_t']}" if hr.get("fail_t") else "") + (f"；事實：{hr['warn']}" if hr.get("warn") else ""))
    sy = b["sys"]
    L.append(f"【系統怎麼看（只看轉折，△）】{sy['label']}；" + "；".join(("✓ " if x["ok"] else "✗ ") + x["t"] for x in sy["checks"]))
    if b.get("badge"):
        L.append(f"【她 vs 系統】{b['badge']['t']}" + (f"；{b['badge']['diff']}" if b["badge"].get("diff") else ""))
    if (b.get("turns") or {}).get("ok"):                              # B229 進場單換成轉折之後的順勢單
        from . import turns as TN
        return L + TN.text(b["turns"])
    for t in b["plan"].get("tickets") or []:
        bt = t.get("bt") or {}
        L.append(f"【進場單：{t['name']}{'（跟系統方向相反）' if t['against'] else ''}，△】{t['now']}"
                 + (f"；進場 {_f(t['E'])}、停損 {_f(t['S'])}（{t['sp']:,} 點）、目標 {_f(t['T'])}（{t['tp']:,} 點，{t['tn']}）、風報比 1:{t['rr']}" if t["st"] != "no" else "")
                 + (f"；{t['next']}" if t.get("next") else "")
                 + (f"；回測 {bt['n']} 筆勝率 {bt['win'] * 100:.0f}%（打平要 {bt['be'] * 100:.0f}%、隨便進場 {bt['rand'] * 100:.0f}%）{bt['v']}" if bt else ""))
    return L
