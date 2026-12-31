"""B224 單一股票的五檔掛單＋成交明細（用戶 12/23「幫我補上成交明細跟五檔掛單」），K 線圖右邊那塊用。
- 五檔、總量、漲跌停：證交所 MIS（跟盤中掛單共用送出間隔，每 0.5 秒最多一個請求）
- 成交明細：永豐 ticks 只要最後 N 筆（流量小），每筆標外盤（主動買）／內盤（主動賣）
- 永豐沒登入、流量不夠 → 用 MIS 前後兩次的變化記一筆（幾秒內的成交合成一筆，外盤／內盤用推的）
同一檔 CACHE 秒內只抓一次（幾個分頁一起看也不會多抓）。"""
from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict, deque
from datetime import datetime
from typing import Optional

import tape_live as T

log = logging.getLogger(__name__)
CACHE = 4.0               # 秒
N_TICKS = 60
KEEP = 30                 # 最多記幾檔（記憶體）
BIG_NTD = T.BIG_NTD
_MEM: "OrderedDict[str, dict]" = OrderedDict()
_LOCK = threading.Lock()


def _slot(sid: str) -> Optional[dict]:
    with _LOCK:
        x = _MEM.get(sid)
        if x is not None:
            _MEM.move_to_end(sid)
            return x
    info = T._stock_info(sid)
    if not info:
        return None
    with _LOCK:
        x = _MEM.setdefault(sid, {"mkt": info[0], "name": info[1], "lock": threading.Lock(), "t": 0.0, "out": None,
                                  "prev": None, "day": None, "ring": deque(maxlen=N_TICKS)})
        while len(_MEM) > KEEP:
            _MEM.popitem(last=False)
        return x


def book(it: dict) -> dict:
    """MIS 一筆 → 五檔 {bids:[[價, 張]…], asks:[…]}（最好的在最前面；市價單價格 0 → 顯示「市價」用 None）"""
    def side(p, v):
        ps, vs = [x for x in str(it.get(p) or "").split("_") if x not in ("", "-")], [x for x in str(it.get(v) or "").split("_") if x not in ("", "-")]
        out = []
        for a, b in list(zip(ps, vs))[:5]:
            fa, fb = T._f(a), T._f(b)
            if fa is not None and fb is not None:
                out.append([fa if fa > 0 else None, int(fb)])
        return out
    return {"bids": side("b", "g"), "asks": side("a", "f")}


def _hms(ts) -> str:
    """永豐的 ts（奈秒，台灣時間當成 UTC 存）→ HH:MM:SS"""
    return time.strftime("%H:%M:%S", time.gmtime(int(ts) // 1_000_000_000))


def sj_ticks(sid: str, day: str, n: int = N_TICKS) -> Optional[list]:
    """永豐最後 n 筆 [{t, p, v, s}]（新的在前；s＝1 外盤、−1 內盤、0 不分）；沒登入／失敗回 None"""
    import sj_client as SJ
    api = SJ.get()
    if api is None:
        return None
    k = SJ.contract(api, sid)
    if k is None:
        return None
    own = SJ.last_ticks(sid, n) if day == datetime.now(T.TW).strftime("%Y%m%d") else None
    if own:                                                           # B289 盤中掛單本來就在收這檔的逐筆 → 直接用，不再花流量
        return own
    try:
        import shioaji as sj
        SJ._CNT["hist"] += 1
        r = api.ticks(k, date=f"{day[:4]}-{day[4:6]}-{day[6:]}", query_type=sj.constant.TicksQueryType.LastCount, last_cnt=n, timeout=5000)
        out = [{"t": _hms(ts), "p": float(p), "v": int(v), "s": {1: 1, 2: -1}.get(int(s), 0)}
               for ts, p, v, s in zip(r.ts, r.close, r.volume, r.tick_type)]
    except Exception as e:     # noqa: BLE001
        log.info(f"[depth] 永豐 {sid}：{type(e).__name__}: {str(e)[:120]}")
        return None
    return out[::-1]


def _from_mis(x: dict, cur: dict, t: str, day: str) -> list:
    """備用：總量變多＝這幾秒有成交，記一筆（價格用成交價，沒有就用買賣中間價）"""
    if x["day"] != day:
        x.update(day=day, prev=None)
        x["ring"].clear()
    c = T.classify(x["prev"], cur)
    dv = cur["v"] - x["prev"]["v"] if x["prev"] else 0
    if dv > 0 and (cur["price"] or cur["mid"]):
        x["ring"].appendleft({"t": t, "p": cur["price"] or cur["mid"], "v": dv, "s": 0 if c.get("auc") else c["side"] if (c["buy"] or c["sell"]) else 0})
    x["prev"] = {**cur, "side": c["side"]}
    return list(x["ring"])


def depth(sid: str, fetch_fn=None, ticks_fn=None, now: Optional[datetime] = None) -> Optional[dict]:
    """→ {sid, name, day, time, price, y, chg, up, dn, vol, bids, asks, ticks, src, sum}；找不到股票回 None"""
    sid = str(sid).strip()
    x = _slot(sid)
    if x is None:
        return None
    with x["lock"]:                                                   # 同一檔同時只抓一次，後到的拿剛抓好的
        if x["out"] and time.time() - x["t"] < CACHE:
            return x["out"]
        now = now or datetime.now(T.TW)
        its = (fetch_fn or T._fetch_mis)([sid], {sid: x["mkt"]})
        it = next((i for i in its or [] if str(i.get("c")) == sid), None)
        if it is None:
            return {**(x["out"] or {"sid": sid, "name": x["name"], "bids": [], "asks": [], "ticks": [], "src": None}), "err": "證交所暫時沒有回應"}
        cur = T.parse_item(it)
        day = str(it.get("d") or now.strftime("%Y%m%d"))
        mis = _from_mis(x, cur, str(it.get("t") or now.strftime("%H:%M:%S")), day)
        tk = (ticks_fn or sj_ticks)(sid, day)
        ticks, src = (tk, "永豐逐筆") if tk else (mis, "證交所每 5 秒")
        px = cur["price"] or (ticks[0]["p"] if ticks else None)
        for k in ticks:
            k["big"] = k["p"] * k["v"] * 1000 >= BIG_NTD
        b, s = sum(k["v"] for k in ticks if k["s"] > 0), sum(k["v"] for k in ticks if k["s"] < 0)
        out = {"sid": sid, "name": x["name"], "day": day, "time": it.get("t"), "price": px, "y": cur["y"],
               "chg": round(px / cur["y"] - 1, 4) if px and cur["y"] else None, "up": cur["up"], "dn": cur["dn"], "vol": cur["v"],
               **book(it), "ticks": ticks, "src": src, "sum": {"n": len(ticks), "buy": b, "sell": s}}
        x.update(out=out, t=time.time())
        return out
