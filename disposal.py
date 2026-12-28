"""
disposal.py — ⛓ 處置股（PLAN-LINK 第 5 節；講義：權證小哥「雙刀處置」）

每天抓證交所（announcement/punish、notice）＋櫃買（bulletin/disposal、attention），快取 30 分鐘：
- 處置中：起迄、第幾次（初犯／再次）、分盤頻率；今天／明天出關
- 快被處置：最近 30 個營業日的注意次數、連續注意天數、10 日內次數
  （證交所處置條件：連續 3 個營業日、或連續 5 個營業日、或 10 日內 6 日、或 30 日內 12 日達注意標準；櫃買類似）
- 每檔附配對股、偏差、位階、月線斜率和「到買點了沒」（B247，算法在 disposal_knife.py、回測在 research/b247）
"""
from __future__ import annotations

import logging
import re
import time
from datetime import date, datetime, timedelta

import httpx
import numpy as np

log = logging.getLogger(__name__)
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}
_CACHE: dict = {"t": 0.0, "data": None}
TTL = 1800


def _roc(s) -> str:
    m = re.match(r"(\d+)\D+(\d+)\D+(\d+)", str(s).strip())
    if not m:
        return ""
    y, mo, d = map(int, m.groups())
    return f"{y + 1911 if y < 1911 else y:04d}{mo:02d}{d:02d}"


def _get(url, params):
    try:
        return httpx.get(url, params=params, headers=H, timeout=30, follow_redirects=True).json()
    except Exception as e:
        log.warning(f"[disposal] {url}: {e}")
        return {}


def fetch_disposals(days: int = 45) -> list:
    """最近 days 天公布的處置（上市＋上櫃）"""
    end = date.today()
    start = end - timedelta(days=days)
    out = []
    j = _get("https://www.twse.com.tw/rwd/zh/announcement/punish",
             {"startDate": start.strftime("%Y%m%d"), "endDate": end.strftime("%Y%m%d"), "response": "json"})
    for r in j.get("data") or []:
        if len(r) < 9:                              # 欄位不夠的列跳過（審查 Gemini B-F4：以前一列格式怪就整個處置股抓不到）
            continue
        se = re.split(r"[～~]", str(r[6]))
        out.append({"stock_id": str(r[2]).strip(), "name": str(r[3]).strip(), "pub": _roc(r[1]),
                    "start": _roc(se[0]) if se else "", "end": _roc(se[1]) if len(se) > 1 else "",
                    "times": str(r[7]).strip(), "cond": str(r[5]).strip(), "market": "上市",
                    "freq": "20 分鐘" if "二十分鐘" in str(r[8]) else "5 分鐘" if "五分鐘" in str(r[8]) else ""})
    time.sleep(1)
    j = _get("https://www.tpex.org.tw/www/zh-tw/bulletin/disposal",
             {"startDate": start.strftime("%Y/%m/%d"), "endDate": end.strftime("%Y/%m/%d"), "response": "json"})
    for t in j.get("tables") or []:
        for r in t.get("data") or []:
            if len(r) < 9 or not str(r[2]).strip():
                continue
            se = re.split(r"[～~]", str(r[5]))
            txt = str(r[8])
            out.append({"stock_id": str(r[2]).strip(), "name": re.sub(r"\(.*", "", str(r[3])).strip(), "pub": _roc(r[1]),
                        "start": _roc(se[0]) if se else "", "end": _roc(se[1]) if len(se) > 1 else "",
                        "times": str(r[7]).strip(), "cond": str(r[6]).strip(), "market": "上櫃",
                        "freq": "20 分鐘" if "20分鐘" in txt else "5 分鐘" if "5分鐘" in txt else ""})
    return [x for x in out if re.fullmatch(r"\d{4}", x["stock_id"])]


def fetch_attention(days: int = 45) -> list:
    end = date.today()
    start = end - timedelta(days=days)
    out = []
    j = _get("https://www.twse.com.tw/rwd/zh/announcement/notice",
             {"startDate": start.strftime("%Y%m%d"), "endDate": end.strftime("%Y%m%d"), "response": "json"})
    for r in j.get("data") or []:
        if len(r) < 6:
            continue
        out.append({"stock_id": str(r[1]).strip(), "name": str(r[2]).strip(), "date": _roc(r[5]),
                    "reason": re.sub(r"<[^>]+>", "", str(r[4]))[:80], "market": "上市"})
    time.sleep(1)
    j = _get("https://www.tpex.org.tw/www/zh-tw/bulletin/attention",
             {"startDate": start.strftime("%Y/%m/%d"), "endDate": end.strftime("%Y/%m/%d"), "response": "json"})
    for t in j.get("tables") or []:
        for r in t.get("data") or []:
            if len(r) < 6:
                continue
            out.append({"stock_id": str(r[1]).strip(), "name": str(r[2]).strip(), "date": _roc(r[5]),
                        "reason": str(r[4])[:80], "market": "上櫃"})
    return [x for x in out if re.fullmatch(r"\d{4}", x["stock_id"])]


def _trading_days(n: int = 40) -> list:
    """最近 n 個交易日（price_daily 有的日子）"""
    try:
        from linkage import _conn
        c = _conn()
        ds = [r[0] for r in c.execute("SELECT DISTINCT date FROM price_daily ORDER BY date DESC LIMIT ?", (n,)).fetchall()]
        c.close()
        return sorted(str(d).replace("-", "") for d in ds)
    except Exception:
        return []


def _is_first(times: str) -> bool:
    return ("第一次" in times or "初" in times) and not re.search("第二次|再次", times)


def _gap_days(a: str, b: str, tdays: list) -> int:
    """a、b 兩天中間還有幾個交易日（過去看實際有交易的日子，以後的算平日）"""
    d, n = datetime.strptime(a, "%Y%m%d"), 0
    while True:
        d += timedelta(days=1)
        x = d.strftime("%Y%m%d")
        if x >= b:
            return n
        n += x in tdays if tdays and x <= tdays[-1] else d.weekday() < 5


def chains(disp: list, today_s: str, tdays: list = ()) -> list:
    """同一檔還沒關完又被關＝接著算：回每檔一筆（最新那次的起日、次數，真正出關前的最後一天，每一段的起迄）。
    最後一天已經過了的不列。只剩明天以後才開始的，狀態是「明天開始」"""
    by = {}
    for d in disp:
        if d.get("start") and d.get("end") and d["end"] >= d["start"]:
            by.setdefault(d["stock_id"], []).append(d)
    out = []
    for sid, ds in by.items():
        ds = sorted({(d["start"], d["end"]): d for d in ds}.values(), key=lambda d: (d["start"], d["end"]))
        cur = [ds[0]]
        for d in ds[1:]:                                    # 前一段還沒結束（或隔天）就又開始 → 同一串
            end = max(x["end"] for x in cur)
            cur = cur + [d] if d["start"] <= end or _gap_days(end, d["start"], tdays) == 0 else [d]
        last = cur[-1]
        end = max(x["end"] for x in cur)
        if end < today_s:
            continue
        st = "明天開始" if cur[0]["start"] > today_s else "今天出關" if end == today_s else "處置中"
        out.append({**last, "end": end, "status": st, "first": _is_first(last["times"]), "again": len(cur) > 1,
                    "spans": [(x["start"], x["end"]) for x in cur]})
    out.sort(key=lambda x: (x["end"], x["stock_id"]))
    return out


def _panel(ids: list, mem: dict, days: int):
    """這些股票＋同產業的股價（日期×股票的 numpy 表）。只讀需要的股票，正式站記憶體小"""
    from linkage import _conn
    want = sorted({x for i in ids for x in [i] + mem.get(i, [])})
    c = _conn()
    ds = sorted(r[0] for r in c.execute("SELECT DISTINCT date FROM price_daily ORDER BY date DESC LIMIT ?", (days,)).fetchall())
    di, si = {d: k for k, d in enumerate(ds)}, {x: k for k, x in enumerate(want)}
    A = {k: np.full((len(ds), len(want)), np.nan) for k in "OHCV"}
    names = {}
    for a in range(0, len(want), 400):
        part = want[a:a + 400]
        for d, sid, o, h, cl, v, n in c.execute(
                f"SELECT date, stock_id, open, high, close, volume, name FROM price_daily WHERE date >= ? AND stock_id IN ({','.join('?' * len(part))})", (ds[0], *part)):
            t, k = di.get(d), si[sid]
            if t is None:
                continue
            names[sid] = n or names.get(sid, "")
            for key, x in zip("OHCV", (o, h, cl, v)):
                A[key][t, k] = x if x else np.nan
    c.close()
    return [str(d).replace("-", "") for d in ds], si, names, A


def add_knife(rows: list, near: list) -> str:
    """每檔加上 k＝配對、偏差、位階、斜率、買點（算不出來就 None）。回算到哪一天"""
    from linkage import sector_map
    import disposal_knife as K
    secs = sector_map()
    by = {}
    for sid, sec in secs.items():
        by.setdefault(sec, []).append(sid)
    ids = [x["stock_id"] for x in rows + near]
    mem = {i: [x for x in by.get(secs.get(i), []) if x != i] for i in ids}
    ds, si, names, A = _panel(ids, mem, K.NEED)
    O, H, C, V = (A[k] for k in "OHCV")
    T = len(ds)
    if T < K.WIN + 2:
        return ""
    R = K.returns(C)
    with np.errstate(invalid="ignore"):                      # 最近 60 天有除權息／減資大跳動的不能比（股價沒有還原）
        jump = (np.abs(R[-K.WIN:]) > .105).any(0)
    spans = {x["stock_id"]: x["spans"] for x in rows}        # 每一段處置的 起、迄 是第幾列（還沒到的迄日＝T）
    at = {si[i]: [(int(np.searchsorted(ds, a)), T if b > ds[-1] else int(np.searchsorted(ds, b, side="right")) - 1) for a, b in sp]
          for i, sp in spans.items() if i in si}
    def disposed(x, t):
        return any(a <= t <= b for a, b in at.get(x, []))
    inv = {v: k for k, v in si.items()}

    def pub(x):
        p = x["peer"]
        return {"pos": _r(x["pos"], 1), "slope": _r(x["slope"], 2), "dev": _r(x["dev"], 4), "pair": x["pair"], "long": x["long"],
                "peer": {"id": inv[p], "name": names.get(inv[p], ""), "corr": _r(x["corr"], 2)} if p is not None else None}
    for x in rows + near:
        s = si.get(x["stock_id"])
        x["k"] = None
        if s is None or not np.isfinite(C[-1, s]):
            continue
        m = [si[i] for i in mem[x["stock_id"]] if i in si and not jump[si[i]]]
        if jump[s]:
            x["k"] = {"why": "最近有除權息或減資，先不算"}
            continue
        if x["stock_id"] not in spans or x["status"] == "明天開始":
            x["k"] = pub(K.look(C, R, K.in_pool(C, V, T - 1), s, T - 1, m, disposed))
            x["k"].update(pair=False, long=False)
            continue
        got = None
        for a, b in at[s]:                                   # 連著被關幾段：上一段買的還抱著就看它，不然看新的一段
            g = K.track(O, H, C, R, V, s, a, b, m, disposed) if a < T else None
            if g and got and got["since"] and (got.get("trade") or {}).get("back") is None:
                g = {**g, "since": got["since"], "trade": got.get("trade")}
            got = g or got
        if not got:
            x["k"] = {"why": "處置前成交太少或股價太低，不做"}
            continue
        k = pub(got["now"])
        k["fall"], k["day"] = _r(got["fall"], 4), sum(1 for d in ds if x["spans"][0][0] <= d)
        if got["since"]:
            q, t = got["since"], got.get("trade")
            k["since"] = {"date": ds[q["t"]], "long": q["long"], "peer": {"id": inv[q["peer"]], "name": names.get(inv[q["peer"]], "")}, "dev": _r(q["dev"], 4)}
            if t:
                k["trade"] = {"date": ds[t["t"]], "px": t["px"], "px_peer": t["px_peer"], "ret": _r(t["ret"], 4), "both": _r(t["both"], 4),
                              "hit": ds[t["hit"]] if t["hit"] is not None else None, "back": ds[t["back"]] if t["back"] is not None else None}
        k["act"] = act(x["status"], k, ds[-1])
        x["k"] = k
    return ds[-1]


def add_like(rows: list, locked: set, n: int = 3) -> None:
    """B266：同產業沒有夠像的（< 0.6）就列出最像的幾檔 k.like，**只給人參考、不給買點**（放寬找法回測沒過，research/b266）。
    人選用連動股每晚算好的（全市場前 10＋同產業前 5），像幾成和價差用最新股價重算（傍晚算連動股時上櫃的收盤常常還沒進來）。
    同產業的多算 0.1（換產業的常常只是剛好一起動）；自己在處置的、成交太少的不列"""
    from linkage import peers_of, sector_map
    import disposal_knife as K
    todo = {}                                                # 同一檔可能同時在「快被關」和「關過又連漲」，兩筆都要填
    for x in rows:
        if x.get("k") and not x["k"].get("why") and not x["k"].get("peer"):
            todo.setdefault(x["stock_id"], []).append(x["k"])
    if not todo:
        return
    secs = sector_map()
    mem = {i: [p["id"] for p in (peers_of(i) or {}).get("peers", []) if p["id"] not in locked] for i in todo}
    ds, si, names, A = _panel(list(todo), mem, K.NEED)
    C, t = A["C"], len(ds) - 1
    R, pool = K.returns(C), K.in_pool(C, A["V"], t)
    for sid, ks in todo.items():
        s, m = si[sid], [si[i] for i in mem[sid] if pool[si[i]]]
        r = K.corrs(R, s, t, m)
        like = []
        for k in ks:
            k["like"] = like
        if r is None:
            continue
        own = secs.get(sid)
        inv = {si[i]: i for i in mem[sid]}
        for c, j in sorted(((float(c), j) for c, j in zip(r, m)), key=lambda q: -(q[0] + (.1 if own and secs.get(inv[q[1]]) == own else 0)))[:n]:
            i = inv[j]
            like.append({"id": i, "name": names.get(i, ""), "corr": _r(c, 3), "dev": _r(K.deviation(C[:, s], C[:, j], t), 4),
                         "same": bool(own and secs.get(i) == own), "sector": secs.get(i, "")})


def act(status: str, k: dict, today_s: str) -> str:
    """照「雙刀」規則，下一個開盤該做什麼：buy＝可以買、sell＝該賣、hold＝有買的抱著、done＝前幾天就出了、wait＝還沒到買點"""
    t = k.get("trade")
    if not t:
        return "buy" if k.get("since") and k["pair"] else "wait"
    if t["back"] and t["back"] < today_s:
        return "done"
    return "sell" if t["back"] or status == "今天出關" else "hold"


def _r(x, n):
    return round(float(x), n) if x is not None and np.isfinite(x) else None


def _closes(sid: str, upto: str, n: int = 6) -> list:
    try:
        from chip_tracker_v2 import DB_PATH
        import sqlite3
        c = sqlite3.connect(str(DB_PATH))
        rows = c.execute("SELECT close FROM price_daily WHERE stock_id=? AND date<=? AND close IS NOT NULL ORDER BY date DESC LIMIT ?",
                         (sid, upto, n)).fetchall()
        c.close()
        return [float(r[0]) for r in rows[::-1]]
    except Exception:
        return []


def second_candidates(disp: list, tdays: list) -> list:
    """二次處置候選（講義：第一次處置沒跌、又連漲 5 天，就容易被二次處置；可以在門檻附近找空點）：
    第一次處置期間、或出關後 10 個交易日內，收盤連漲 5 天（PLAN-COURSE 項目 8，研究見 research/course）"""
    if not tdays:
        return []
    today_s = tdays[-1]
    out, seen = [], set()
    for d in disp:
        if not d.get("start") or not d.get("end") or d["stock_id"] in seen:
            continue
        if not _is_first(d["times"]) or d["start"] > today_s:
            continue
        after = [x for x in tdays if x > d["end"]]
        if len(after) > 10:
            continue
        cl = _closes(d["stock_id"], today_s)
        if len(cl) == 6 and all(cl[i] > cl[i - 1] for i in range(1, 6)):
            seen.add(d["stock_id"])
            out.append({"stock_id": d["stock_id"], "name": d["name"], "start": d["start"], "end": d["end"],
                        "status": "處置中" if d["end"] >= today_s else f"出關第 {len(after)} 天",
                        "up5": round(cl[-1] / cl[0] - 1, 4), "close": cl[-1]})
    out.sort(key=lambda x: -x["up5"])
    return out


def _build_today() -> dict:
    tdays = _trading_days(40)
    today_s = tdays[-1] if tdays else date.today().strftime("%Y%m%d")
    disp = fetch_disposals()
    att = fetch_attention()
    ch = chains(disp, today_s, tdays)                              # B247：關完前又被關的算同一串（以前會誤列「今天出關」）
    active, releasing = [x for x in ch if x["status"] != "今天出關"], [x for x in ch if x["status"] == "今天出關"]
    # 快被處置：注意次數
    by = {}
    for a in att:
        by.setdefault(a["stock_id"], {"name": a["name"], "market": a["market"], "dates": set(), "reasons": []})
        by[a["stock_id"]]["dates"].add(a["date"])
        by[a["stock_id"]]["reasons"].append(a["reason"])
    disposed = {d["stock_id"] for d in active + releasing}
    near = []
    last30 = tdays[-30:]
    for sid, v in by.items():
        if sid in disposed:
            continue
        ds = v["dates"]
        consec = 0
        for d in reversed(tdays):
            if d in ds:
                consec += 1
            else:
                break
        n10 = sum(1 for d in tdays[-10:] if d in ds)
        n30 = sum(1 for d in last30 if d in ds)
        risk = consec >= 2 or n10 >= 5 or n30 >= 11
        if not ds or max(ds) < (tdays[-5] if len(tdays) >= 5 else ""):
            continue
        near.append({"stock_id": sid, "name": v["name"], "market": v["market"], "consec": consec, "n10": n10, "n30": n30,
                     "last": max(ds), "risk": risk, "reason": v["reasons"][-1] if v["reasons"] else "",
                     "hint": (f"已連續 {consec} 天注意，隨時可能被處置" if consec >= 3 else
                              "再 1 天注意就可能被處置（連續 3 天）" if consec == 2 else
                              "10 日內再 1 次就可能被處置（6 次）" if n10 == 5 else
                              "30 日內再 1 次就可能被處置（12 次）" if n30 == 11 else "")})
    near.sort(key=lambda x: (not x["risk"], -x["consec"], -x["n10"]))
    try:
        second = second_candidates(disp, tdays)
    except Exception:
        second = []
    kdate = ""
    try:
        inch = {x["stock_id"] for x in ch}
        kdate = add_knife(ch, [x for x in near if x["risk"]] + [x for x in second if x["stock_id"] not in inch])
    except Exception:                                       # 買點算不出來，清單照樣要出來
        log.exception("[disposal] 雙刀買點")
    try:
        add_like(ch + near + second, {x["stock_id"] for x in active})
    except Exception:                                       # 最像的幾檔只是參考，壞了不影響買點
        log.exception("[disposal] 最像的幾檔")
    data = {"date": today_s, "kdate": kdate, "updated": datetime.now().strftime("%Y-%m-%d %H:%M"), "active": active, "releasing": releasing,
            "near": near[:60], "second": second, "v": 2}
    _CACHE.update(t=time.time(), data=data)
    return data


# PLAN-B77 C3：以前快取 30 分鐘過期後，第一個打開的人要等約 14 秒（打證交所＋櫃買 4 支 API＋算雙刀）；
# 現在過期先回舊資料、背景更新，結果存檔（重開機後馬上有）
def _swr():
    global _SWR
    if _SWR is None:
        import json as _json
        from pathlib import Path as _P
        from swr import SWR
        _SWR = SWR("disposal", TTL, _build_today, persist=_P(__file__).parent / "chip_data" / "disposal_cache.json")
        try:   # 存檔的資料先過一次 JSON（集合等型別），跟現算的一樣
            _json.dumps(_SWR.data)
            if (_SWR.data or {}).get("v") != 2:             # B266 以前存的沒有「最像的幾檔」，重算
                raise ValueError("舊格式")
        except Exception:
            _SWR.data, _SWR.t = None, 0.0
    return _SWR


_SWR = None


def today(force: bool = False) -> dict:
    """force＝當場重算（18:00 連動重算後用）；平常＝有資料就馬上回，過期在背景更新"""
    return _swr().get(force=force)
