"""B192 大盤解析最上面的五塊（用戶 12/16：「要知道現在在什麼位階、她怎麼看、系統怎麼看……我是要你把邏輯做好」）。

系統這一份只用日 K＋60 分轉折自己算（不讀她的價位、不用她的命名）：
- 結構＝日 K small 轉折併段（scenario.struct_of，跟引擎同一套）→ 大段 T→X、反向段 X→rb、rb 之後的回頭段（到現在的極值）。
- 三個條件：① 日線站上 5 日線（唯一決定方向）② 60 分站上低點前最後一個高點（只給時機）③ 反向段途中的低點守住或破了又站回。
- 怎麼做只給一套：進場一定是「站上某條線」的確認單，停損在回頭段極值外面，出場挑現價上面的回撤價位。
大段往上（d＝+1）時全部反過來：價位取負號算完再轉回來，文字換成反方向的詞。方向、價位都沒回測（△）。"""
from __future__ import annotations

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


def build(h, l, c, price: float, p60: Optional[list] = None, her: Optional[dict] = None) -> Optional[dict]:
    """日 K（最後一根可以是盤中那根）＋60 分轉折 [{p, t}] → 五塊的資料。her＝她最新一篇的摘要（stock_wave.her_brief），沒有就不比"""
    h, l, c = (np.asarray(x, dtype=float) for x in (h, l, c))
    price = float(price)
    if len(c) < 30:
        return None
    st, m = SC.struct_of(h, l, c, price, "small")
    if not st:
        return None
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

    # ③ 怎麼做（一套）
    tg = [(low + r * C, f"{W['tgv']}{W['pb']}段的 {r}") for r in (0.382, 0.5, 0.618)] + [(rb, W["rbn"])]
    rows, risk = [], None
    if od >= 0:
        ent = ma5 if ma5 is not None else P                            # 沒單的進場價：等站上（或回踩）5 日線
        xs = [(v, n) for v, n in tg if v > max(P, ent)][:2]           # 出場一定在現價、進場價上面
        if od == 0 and ma5 is not None:
            rows.append({"k": "進場", "p": R(ma5), "t": f"日線收盤{W['up']} 5 日線才進{W['go']}（確認了才進，不在{'低點' if s > 0 else '高點'}接）"})
            if e60 is not None and e60 < ma5:
                rows.append({"k": "提早", "p": R(e60), "t": ("60 分已" + W['up'] + "：可先小量，停損一樣" if c2
                                                            else "60 分" + W['up'] + "可先小量，停損一樣")})
        else:
            rows.append({"k": "進場", "p": R(ma5) if ma5 is not None else None,
                         "t": f"已確認：有單續抱；沒單等{W['retest'].format(f(ma5))}再進" if ma5 is not None else "已確認：有單續抱"})
        rows.append({"k": "停損", "p": R(low), "t": f"{W['dn']}{W['lown']}就出（{W['pb']}還沒走完）" + (f"；{W['dn']} 5 日線先減碼" if od > 0 else "")})
        if xs:
            rows.append({"k": "出場", "p": R(xs[0][0]), "t": (f"先出一半（{xs[0][1]}）；{f(xs[1][0])} 出完（{xs[1][1]}）" if len(xs) > 1
                                                             else f"出完（{xs[0][1]}）")})
        far = abs(low - X)
        rows.append({"k": "不做", "p": None,
                     "t": (f"不做{W['back']}" if od > 0 else
                           f"不在 {f(low)} 附近先接；不追{W['back']}" + (f"（已經{W['pbv']}{W['ctr']}的 {pr * 100:.0f}%，離{W['Xn']} {f(X)} 只剩 {_f(far)} 點）" if pr >= 0.618 else ""))})
        if ent is not None and xs:
            rk, rw = abs(ent - low), abs(xs[0][0] - ent)
            risk = f"從 {f(ent)} 進：停損約 {_f(rk)} 點、先出那一半 +{_f(rw)} 點" + ("（停損比第一個出場遠、不划算：等更近的進場點或先小量）" if rk > rw else "")
    else:
        rows.append({"k": "進場", "p": None, "t": f"不進場：{W['big']}還在走，不逆勢做{W['go']}；也不在{'低點' if s > 0 else '高點'}追{W['back']}"})
        rows.append({"k": "不做", "p": None, "t": f"不做{W['go']}；等{W['ctr']}走出來、再看這裡的三個條件"})
    plan = {"dir": sdir, "rows": rows, "risk": risk}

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
    return {"ok": True, "d": d, "pos": pos, "sys": sys_, "plan": plan, "her": her, "badge": badge, "note": NOTE,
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
    L.append("【怎麼做（一套，日 K 定方向、60 分抓時機，△）】" + "；".join(f"{r['k']}" + (f" {_f(r['p'])}" if r.get("p") is not None else "") + f"：{r['t']}"
                                                        for r in b["plan"]["rows"])
             + (f"；{b['plan']['risk']}" if b["plan"].get("risk") else ""))
    return L
