"""B229 順勢單：轉折出現之後、順著新方向才進場，不追突破（用戶 12/24：「順勢單是轉折之後的順勢 不是突破或跌破的順勢 常常一追就反向」）

B231 用戶 12/24：「多空都要 不要只顯示多 因為大的趨勢都是從小的趨勢開始 看大做小」→ 兩個方向都有單、都有價位：
- 順大方向（rel=1）：下面的規則。逆大方向（rel=-1）：同一套，只是 30 分轉的方向跟 60 分相反（小的先轉，賭大的跟著轉）；回測長期小賠，照實寫。

規則（research/b229，考試前就固定；回測 △：2025～26 年每筆 +16 點、從沒看過的 2020 年每筆 −2 點，沒有過關）：
- 大的看 60 分：60 分轉折確認後的那一段往上，做多＝順、做空＝逆；往下相反。
- 30 分先往反方向走一段（拉回），5 分 K 收盤從那段的最低點回升 1U（做空相反）＝30 分轉折出現 → 下一根 5 分 K 開盤進。
  U＝30 分 K 自己的轉折門檻（跟網站波浪同一個，會跟著波動變）。已經越過這段拉回的起點＝突破了，不追。
- 只做日盤的訊號；停損 1U；不設目標，抱 1 小時（12 根 5 分 K）出；順、逆各自一次一筆。同一個低點只給一次。
進場單的「記憶」＝拿存下來的 5 分 K 從頭重播同一套規則（跟回測同一份程式），不是每次重算一個新價位；進場後的價位另外鎖在 turn_log。
純函式：replay(rows, now_ts)；rows＝[(ts, o, h, l, c, v)] 5 分 K（可以含還沒收完的最後一根）。"""
from __future__ import annotations

import json
import logging
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np

from . import engine as E, futdata as FD, intraday as I

log = logging.getLogger(__name__)
HOLD = 12             # 抱幾根 5 分 K（1 小時）
COST = 0.0002         # 來回成本
WARM = 8              # 前 8 個轉折不用（暖機）


@lru_cache(maxsize=1)
def stats() -> dict:
    """回測數字、每段波浪長度（research/b229/export.py 產生，不手寫）"""
    try:
        return json.loads((Path(__file__).parent / "turns_bt.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _roll_day(t) -> bool:
    """每月第三個星期三（遇假日順延的情況用不到：順延那天的差距留著）"""
    return t.weekday() == 2 and 15 <= t.day <= 21


def prep(rows: list, now_ts: float) -> Optional[dict]:
    """整理 5 分 K：收盤那一刻的撮合併進最後一根、結算日 13:30 換月的跳空調掉（舊的價位乘上比例，f＝比例，顯示時除回去）"""
    out: dict = {}
    for ts, o, h, l, c, _v in rows:
        if c is None or not np.isfinite(c):
            continue
        s = FD.session_of("TX", ts)
        if s is None:
            continue
        k = int(min(ts, s[2] - 300))
        o, h, l = (c if x is None or not np.isfinite(x) else x for x in (o, h, l))
        b = out.get(k)
        if b is None:
            out[k] = [k, float(o), float(max(h, o, c)), float(min(l, o, c)), float(c), s[0], int(s[1]), int(s[2])]
        else:
            b[2], b[3], b[4] = max(b[2], h), min(b[3], l), float(c)
    if len(out) < 300:
        return None
    b = [out[k] for k in sorted(out)]
    ts = np.array([x[0] for x in b])
    p = np.array([x[1:5] for x in b], float)
    f = np.ones(len(b))
    for i in range(1, len(b)):
        t = FD.tw_dt(b[i][0])
        if _roll_day(t) and (t.hour, t.minute) == (13, 30) and ts[i] - ts[i - 1] == 300:
            f[:i] *= p[i, 0] / p[i - 1, 3]
    p = p * f[:, None]
    n = int(np.searchsorted(ts, now_ts - 300, side="right"))           # 收完的有幾根
    return {"ts": ts, "o": p[:, 0], "h": p[:, 1], "l": p[:, 2], "c": p[:, 3], "f": f, "day": np.array([x[5] == "day" for x in b]),
            "st": np.array([x[6] for x in b]), "en": np.array([x[7] for x in b]), "n": n}


def tf_state(b: dict, tf: int, cfg: dict) -> Optional[dict]:
    """收完的 5 分 K → tf 分 K → 門檻、轉折（跟網站波浪同一套 zigzag）；at＝每個轉折在第幾根 5 分 K 收盤才看得出來"""
    n = b["n"]
    k = b["st"][:n] + (b["ts"][:n] - b["st"][:n]) // (tf * 60) * (tf * 60)
    a = np.where(np.r_[True, k[1:] != k[:-1]])[0]
    e = np.r_[a[1:] - 1, n - 1]
    end = np.minimum(k[a] + tf * 60, b["en"][a])
    if len(e) and b["ts"][e[-1]] + 300 < end[-1]:                      # 最後一根還沒收完
        a, e = a[:-1], e[:-1]
    if len(a) < 80:
        return None
    m = e[-1] + 1
    h, l, c = np.maximum.reduceat(b["h"][:m], a), np.minimum.reduceat(b["l"][:m], a), b["c"][e]
    th = I.theta(h, l, c, cfg)
    pv = E.zigzag(h, l, th)
    return {"a": a, "e": e, "th": th, "pv": pv, "at": np.array([e[q["ci"]] for q in pv if q.get("ci") is not None], int),
            "p": np.array([q["p"] for q in pv if q.get("ci") is not None], float), "t": np.array([1 if q["t"] == "H" else -1 for q in pv if q.get("ci") is not None], int),
            "i": np.array([q["i"] for q in pv if q.get("ci") is not None], int)}


def _u(s: dict, q: int) -> float:
    return float(s["th"][max(int(np.searchsorted(s["e"], q, side="right")) - 1, 0)])


def _dir60(s: dict, q: int) -> int:
    k = int(np.searchsorted(s["at"], q, side="right")) - 1
    return -int(s["t"][k]) if k >= 0 else 0


def signals(b: dict, s30: dict, s60: dict) -> tuple:
    """逐根走一遍 → ([{i, side, rel, ext, u}], 現在 30 分走到哪 {d, ext, piv, done, k, w})。只用 i 以前收完的 K 棒"""
    h, l, c = b["h"], b["l"], b["c"]
    at, p, t = s30["at"], s30["p"], s30["t"]
    out, k, ext, w, done, piv = [], -1, None, 0, False, None
    uq = s30["th"][np.maximum(np.searchsorted(s30["e"], np.arange(b["n"]), side="right") - 1, 0)]
    for q in range(1, b["n"]):
        while k + 1 < len(at) and at[k + 1] <= q:
            k += 1
            a, e = s30["a"][s30["i"][k]], s30["e"][s30["i"][k]]
            pi = a + int(np.argmin(l[a:e + 1]) if t[k] < 0 else np.argmax(h[a:e + 1]))
            piv = p[k]
            if pi + 1 <= q:
                w = pi + 1 + int(np.argmax(h[pi + 1:q + 1]) if t[k] < 0 else np.argmin(l[pi + 1:q + 1]))
            else:
                w = q
            ext, done = (h[w] if t[k] < 0 else l[w]), False
        if k < WARM:
            continue
        d = -int(t[k])                                                 # 30 分現在這段的方向
        x = h[q] if d > 0 else l[q]
        if d * (x - ext) > 0:
            ext, w, done = x, q, False
        if not done and d * (ext - c[q]) / ext >= uq[q] and d * (c[q] - piv) > 0:
            done = True
            big = _dir60(s60, q)
            if b["day"][q] and big:
                out.append({"i": q, "side": -d, "rel": -d * big, "ext": float(ext), "u": float(uq[q])})
    if k < WARM:
        return out, None
    return out, {"d": -int(t[k]), "ext": float(ext), "piv": float(piv), "done": done, "k": k, "w": int(w)}


def walk(b: dict, sg: dict) -> dict:
    """一筆單：下一根開盤進、停損 1U、抱 12 根收盤出。還沒走完＝open。價位都換回當時真正的價（除掉換月比例）"""
    j, s, u, m = sg["i"] + 1, sg["side"], sg["u"], len(b["c"])
    tr = {"side": s, "rel": sg["rel"], "sig_ts": int(b["ts"][sg["i"]] + 300), "u": u, "st": "new"}
    if j >= m:                                                         # 剛收完、下一根還沒開
        return {**tr, "x": None}
    f = b["f"][j]
    e = b["o"][j]
    sp = e * (1 - s * u)
    tr.update(st="open", e=round(e / f, 1), s=round(sp / f, 1), ts=int(b["ts"][j]))
    for q in range(j, min(j + HOLD, m)):
        x = None
        if q > j and s * (b["o"][q] - sp) <= 0:
            x = b["o"][q]
        elif s * ((b["l"][q] if s > 0 else b["h"][q]) - sp) <= 0:
            x = sp
        if x is not None:
            tr.update(st="stop", x=round(x / f, 1), x_i=q, x_ts=int(b["ts"][q] + 300))
            break
        if q == j + HOLD - 1 and q < b["n"]:
            tr.update(st="time", x=round(b["c"][q] / f, 1), x_i=q, x_ts=int(b["ts"][q] + 300))
    if tr["st"] == "open":
        k = min(j + HOLD - 1, m - 1)
        left = j + HOLD - 1 - k                                        # 還要幾根才到時間（遇到收盤就跨到下一盤）
        end = b["ts"][k] + 300 + left * 300
        tr.update(x=None, x_i=None, out_ts=int(end) if end <= b["en"][k] else None)
    else:
        tr["pts"] = round(s * (tr["x"] - tr["e"]) - COST * tr["e"], 1)
    return tr


def leg_info(b: dict, s: dict, tf: int) -> Optional[dict]:
    """這一段走了幾點、平常走幾點、照過去通常還剩幾點（最近 40 段的中位數＋6 年的比例表）"""
    p, t, n = s["p"], s["t"], b["n"]
    if len(p) < 12:
        return None
    sz = np.abs(p[1:] / p[:-1] - 1)
    typ = float(np.median(sz[-40:]))
    d, a = -int(t[-1]), s["e"][s["i"][-1]] + 1
    seg = (b["h"] if d > 0 else b["l"])[a:]
    ext = float((np.max if d > 0 else np.min)(seg)) if len(seg) else float(b["c"][n - 1])
    c, f = float(b["c"][-1]), b["f"][-1]
    if d * (ext / p[-1] - 1) <= 0:
        return None
    r = abs(ext / p[-1] - 1) / typ
    left = None
    tb = ((stats().get("legs") or {}).get(str(tf)) or {}).get("left") or []
    if tb:                                                             # [[走到平常的幾倍, 還剩幾倍（中位）], …]
        left = float(np.interp(r, [x[0] for x in tb], [x[1] for x in tb]))
    k = c / f
    return {"tf": tf, "dir": d, "from": round(p[-1] / f), "ext": round(ext / f), "gone": round(abs(ext - p[-1]) / f), "typ": round(typ * k), "ratio": round(r, 2),
            "left": None if left is None else round(left * typ * k), "back": round(abs(c - ext) / f), "u": round(float(s["th"][-1]) * k)}


def replay(rows: list, now_ts: float) -> dict:
    """整套：訊號 → 一次一筆 → 現在兩個方向各在等什麼。回 {ok, trades, tickets, legs, dir60}"""
    b = prep(rows, now_ts)
    if not b:
        return {"ok": False, "note": "5 分 K 還不夠，順勢單先不算"}
    s60, s30, s15 = tf_state(b, 60, E.INTRA), tf_state(b, 30, E.INTRA30), tf_state(b, 15, E.INTRA15)
    if not s60 or not s30 or len(s30["at"]) <= WARM:
        return {"ok": False, "note": "5 分 K 還不夠，順勢單先不算"}
    sg, now = signals(b, s30, s60)
    trades = []
    for rel in (1, -1):                                                # 順、逆各自一次一筆（跟回測一樣）
        busy = -1
        for x in sg:
            if x["rel"] != rel or x["i"] < busy:                       # 上一筆還沒出場：不做
                continue
            tr = walk(b, x)
            trades.append(tr)
            if tr["st"] in ("open", "new"):
                break
            busy = tr["x_i"]
    trades.sort(key=lambda x: x["sig_ts"])
    legs = [y for y in (leg_info(b, s, tf) for tf, s in ((15, s15), (30, s30), (60, s60)) if s) if y]
    d60 = _dir60(s60, b["n"] - 1)
    out = {"ok": True, "dir60": d60, "dir30": now["d"] if now else 0, "trades": trades, "legs": legs, "asof": int(b["ts"][-1])}
    out["tickets"] = [ticket(b, sd, d60, now, s30, s60, trades, now_ts) for sd in (1, -1)]
    out["turn60"] = turn60(b, s60, d60)
    return out


def _f(v) -> str:
    return f"{float(v):,.0f}"


def _hm(ts) -> str:
    return FD.tw_dt(ts).strftime("%H:%M")


def next_day_open(now_ts: float) -> str:
    """下一個日盤（不認得國定假日）"""
    t = FD.tw_dt(now_ts)
    if t.weekday() < 5 and (t.hour, t.minute) < (8, 45):
        return "今天 08:45"
    d = t + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return ("明天 " if (d.date() - t.date()).days == 1 else f"{d.month}/{d.day} ") + "08:45"


def turn60(b: dict, s60: dict, d60: int) -> Optional[int]:
    """大的（60 分）現在這一段走到哪個價會確認反轉"""
    if not d60:
        return None
    k = len(s60["p"]) - 1
    seg = (b["h"] if d60 > 0 else b["l"])[s60["e"][s60["i"][k]] + 1:b["n"]]
    x = float((np.max if d60 > 0 else np.min)(seg)) if len(seg) else float(b["c"][b["n"] - 1])
    return round(x * (1 - d60 * float(s60["th"][-1])) / b["f"][-1])


def ticket(b: dict, side: int, d60: int, now: Optional[dict], s30: dict, s60: dict, trades: list, now_ts: float) -> dict:
    """一個方向一張，都有價位（B231「多空都要」）：st＝in 進行中／go 可以進／wait 等；rel＝1 順大方向、-1 逆大方向。
    E、S＝進場、停損；還不能算進場價的時候給 pre（要先走到哪裡）＋ need（之後要轉幾點）"""
    up, f, q = side > 0, b["f"][-1], b["n"] - 1
    t = {"side": side, "name": "做多" if up else "做空", "rel": 1 if d60 == side else -1}
    u = _u(s30, q)
    last = next((x for x in reversed(trades) if x["side"] == side and x["st"] in ("open", "new")), None)
    if last:
        t["rel"] = last["rel"]
        if last["st"] == "new":
            e = b["c"][-1] / f
            return {**t, "st": "go", "now": f"30 分剛{'往上' if up else '往下'}轉，現在可以進", "E": round(e), "S": round(e * (1 - side * u)), "sp": round(e * u), "sig_ts": last["sig_ts"]}
        g = side * (b["c"][-1] / f - last["e"])
        fresh = b["ts"][-1] == last["ts"]                              # 進場那根 5 分 K 還在走
        return {**t, "st": "go" if fresh else "in", "E": last["e"], "S": last["s"], "sp": round(abs(last["e"] - last["s"])), "sig_ts": last["sig_ts"], "out_ts": last.get("out_ts"), "pl": round(g),
                "now": f"{_hm(last['ts'])} 進 {_f(last['e'])}，" + (f"抱到 {_hm(last['out_ts'])}" if last.get("out_ts") else "抱滿 1 小時")}
    if not now or not d60:
        return {**t, "st": "no", "now": "轉折還不夠，先不算"}
    ext, lo, back, turn = now["ext"], "低點" if up else "高點", "拉回" if up else "反彈", "轉上來" if up else "轉下去"
    pre = lambda v, why: {**t, "st": "wait", "pre": round(v / f), "need": round(v / f * u), "sp": round(v / f * u), **why}   # noqa: E731
    if now["d"] == side:                                               # 30 分已經順著走：等它先拉回一段（30 分反向轉折）
        rev = ext * (1 - side * u)
        return pre(rev, {"now": f"30 分已經{'往上' if up else '往下'}走了，不追；等{back}", "why": f"{back}到 {_f(rev / f)} 附近才算 30 分{'往下' if up else '往上'}轉（離{'高' if up else '低'}點 {_f(ext / f)} 有 {_f(ext / f * u)} 點），之後再{turn}才進"})
    trig = ext * (1 + side * u)
    if side * (trig - now["piv"]) >= 0:
        return pre(now["piv"] / (1 + side * u), {"now": f"{back}還太淺，再等", "why": f"現在就{turn}的話已經越過前{'高' if up else '低'} {_f(now['piv'] / f)}＝追突破，不做；要先{back}深一點"})
    if now["done"]:
        return pre(ext, {"now": f"{lo} {_f(ext / f)} 這次轉過了，不補追", "why": f"要再{'跌破' if up else '站上'} {_f(ext / f)}、重新{turn}才有下一張"})
    day = FD.session_of("TX", now_ts)
    hint = None if day and day[0] == "day" else f"只做日盤（夜盤回測沒有用）：{next_day_open(now_ts)} 開始看，{lo}和價位會跟著夜盤變"
    return {**t, "st": "wait", "now": f"等 5 分 K 收盤{'站上' if up else '跌破'} {_f(trig / f)}", "E": round(trig / f), "S": round(trig / f * (1 - side * u)), "sp": round(trig / f * u),
            "why": f"從{lo} {_f(ext / f)} {'回升' if up else '回落'} {_f(ext / f * u)} 點＝小的（30 分）{turn}", **({"next": hint} if hint else {})}


# ── 鎖住已經進場的單（之後 5 分 K 被修正也不改當時的價）────────────────────────
DDL = ("CREATE TABLE IF NOT EXISTS turn_log (sig_ts INTEGER, side INTEGER, rel INTEGER, e REAL, s REAL, u REAL, ts INTEGER, x REAL, x_ts INTEGER, st TEXT, pts REAL, live INTEGER, "
       "created TEXT, PRIMARY KEY (sig_ts, side))")


def lock(trades: list, now_ts: float, db=None) -> list:
    """進場了就寫進 turn_log、不再改；出場後補上結果。live＝1：訊號出來 15 分鐘內就記到的（上線後真的即時記的，不是事後回算）。
    回最近的單（新的在前），以鎖住的價位為準"""
    from . import data as D
    with (db or D.db)() as c:
        c.execute(DDL)
        for t in trades:
            if t["st"] == "new":
                continue
            c.execute("INSERT OR IGNORE INTO turn_log(sig_ts,side,rel,e,s,u,ts,st,live,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (t["sig_ts"], t["side"], t["rel"], t["e"], t["s"], t["u"], t["ts"], "open", int(now_ts - t["sig_ts"] <= 900), FD.tw_dt(now_ts).strftime("%Y-%m-%d %H:%M:%S")))
            if t["st"] != "open":
                r = c.execute("SELECT e,st FROM turn_log WHERE sig_ts=? AND side=?", (t["sig_ts"], t["side"])).fetchone()
                if r and r["st"] == "open":
                    c.execute("UPDATE turn_log SET x=?,x_ts=?,st=?,pts=? WHERE sig_ts=? AND side=?",
                              (t["x"], t["x_ts"], t["st"], round(t["side"] * (t["x"] - r["e"]) - COST * r["e"], 1), t["sig_ts"], t["side"]))
        rs = c.execute("SELECT * FROM turn_log ORDER BY sig_ts DESC LIMIT 200").fetchall()
    return [dict(r) for r in rs]


def record(logs: list, rel: int) -> dict:
    """上線後即時記到的成績（只算已經出場的；順、逆分開）"""
    p = [r["pts"] for r in logs if r.get("live") and r.get("pts") is not None and r.get("rel") == rel]
    return {"n": len(p), "win": None if not p else round(sum(1 for x in p if x > 0) / len(p), 3), "avg": None if not p else round(sum(p) / len(p), 1)}


def block(rows: list, now_ts: float, db=None) -> dict:
    """給快照用的整塊"""
    r = replay(rows, now_ts)
    if not r.get("ok"):
        return r
    try:
        logs = lock(r["trades"], now_ts, db)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 順勢單存檔失敗：{e}")
        logs = [t for t in reversed(r["trades"]) if t["st"] != "new"]
    for t in r["tickets"]:                                             # 進行中的單用鎖住的進場價
        k = next((x for x in logs if x["sig_ts"] == t.get("sig_ts") and x["side"] == t["side"]), None)
        if k and t["st"] == "in":
            t["pl"] = t["pl"] + round(t["side"] * (t["E"] - k["e"]))
            t.update(E=k["e"], S=k["s"], sp=round(abs(k["e"] - k["s"])))
    keep = ("sig_ts", "side", "rel", "e", "s", "ts", "x", "x_ts", "st", "pts", "live")
    return {"ok": True, "dir60": r["dir60"], "dir30": r["dir30"], "turn60": r["turn60"], "tickets": r["tickets"], "legs": r["legs"], "log": [{k: x.get(k) for k in keep} for x in logs if x["st"] != "open"][:8],
            "rec": {"1": record(logs, 1), "-1": record(logs, -1)}, "bt": {k: stats().get(k) for k in ("fwd", "rev", "tp", "oos", "grow")}}


def text(r: Optional[dict]) -> list:
    """給「問問題」的 AI：順勢單的白話"""
    if not r or not r.get("ok"):
        return []
    L, bt = [], r.get("bt") or {}
    if r.get("dir60"):
        L.append(f"【看大做小】大（60 分）{'往上' if r['dir60'] > 0 else '往下'}、小（30 分）{'往上' if (r.get('dir30') or 0) > 0 else '往下'}" + (f"；60 分{'跌破' if r['dir60'] > 0 else '站上'} {_f(r['turn60'])} 大方向才算轉" if r.get("turn60") else ""))
    for t in r["tickets"]:
        L.append(f"【{'順' if t.get('rel') == 1 else '逆'}大方向的單：{t['name']}，△】{t['now']}" + (f"；進場 {_f(t['E'])}、停損 {_f(t['S'])}（{t['sp']:,} 點）、不設目標、抱 1 小時就出" if t.get("E") else "")
                 + (f"；先到 {_f(t['pre'])}，之後反向轉約 {t['need']:,} 點才進、停損約 {t['sp']:,} 點" if t.get("pre") else "") + (f"；{t['why']}" if t.get("why") else "") + (f"；{t['next']}" if t.get("next") else ""))
    for k, nm, end in (("fwd", "順", "沒有過統計門檻，只當參考"), ("rev", "逆", "長期沒賺")):
        v = bt.get(k)
        if v:
            L.append(f"【{nm}大方向回測 △】台指期 {v['n']} 筆勝率 {v['win'] * 100:.0f}%（打平要 {v['be'] * 100:.0f}%），每筆平均 {v['pts']:+.0f} 點"
                     f"（2021～24 {v['parts'][0]:+d}、2025～26 {v['parts'][1]:+d}、2020 {v['parts'][2]:+d}）；{end}")
    for g in r.get("legs") or []:
        L.append(f"【{g['tf']} 分這一段】{'往上' if g['dir'] > 0 else '往下'}走了 {g['gone']:,} 點，平常一段 {g['typ']:,} 點" + (f"，照過去通常還剩約 {g['left']:,} 點" if g.get("left") is not None else ""))
    return L
