"""B75 台指期＋分 K 資料（PLAN-B75 §3、§4.1）
- fut_daily：FinMind TaiwanFuturesDaily（TX），每個交易日選「日盤＋夜盤總量最大」的月份（排除價差、週契約）；
  夜盤屬於下一個交易日（期交所慣例，FinMind after_market 的 date 就是那個交易日）；夜盤另存 ref_close＝同一個月份前一個交易日的日盤收盤
- bars5：5 分 K（K 棒開始時間 epoch 秒）。台指期：鉅亨當前交易日（夜盤＋日盤）＋期交所逐筆檔回補近 30 天；加權：Yahoo 5m 60 天＋鉅亨當天
- fut_chips：小台總未平倉、三大法人小台多空、散戶小台多空比、外資選擇權未平倉金額淨多
- 彙總：5 分 K → 30／60 分 K，錨點依盤別（加權 09:00、台指期日盤 08:45、夜盤 15:00）；收盤撮合那根併進最後一根
純函式（parse_*、select_*、agg_*、in_session）不碰網路；fetch／update 才連網"""
from __future__ import annotations

import io
import logging
import math
import threading
import time
import zipfile
from datetime import date, datetime, timedelta, timezone
from typing import Iterable, Optional

import httpx
import numpy as np
import pandas as pd

from . import data as D

log = logging.getLogger(__name__)
TW = timezone(timedelta(hours=8))
CNYES_SYM = {"TX": "TWF:TXF:FUTURES", "TWII": "TWS:TSE01:INDEX"}
CNYES_HIST = "https://ws.api.cnyes.com/ws/api/v1/charting/history"
CNYES_QUOTE = "https://ws.api.cnyes.com/ws/api/v1/quote/quotes/"
TAIFEX_ZIP = "https://www.taifex.com.tw/file/taifex/Dailydownload/DailydownloadCSV/Daily_{d}.zip"
# 盤別：(開始時:分, 結束時:分, 跨日)；結束那一刻的撮合併入最後一根
SESSIONS = {"TWII": [("day", (9, 0), (13, 30))],
            "TX": [("day", (8, 45), (13, 45)), ("night", (15, 0), (5, 0))]}
DAY_MIN_BARS = {"TWII": 54, "TX": 54}       # 完整一盤的 5 分 K 根數（判斷要不要回補；台指期結算日日盤到 13:30＝57 根）
NIGHT_MIN_BARS = 150                         # 夜盤 168 根，假日前提早收盤也不會低於這個
_bf_lock = threading.Lock()


# ── 時間 ─────────────────────────────────────────────────────────────────────
def tw_dt(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, TW)


def in_session(sym: str, now: Optional[datetime] = None) -> bool:
    """TWII 週一～五 09:00～13:35；TX 日盤 週一～五 08:45～13:50、夜盤 週一～五 15:00～24:00＋週二～六 00:00～05:05（PLAN §5）"""
    now = now or D.tw_now()
    wd, hm = now.weekday(), (now.hour, now.minute)
    if sym == "TWII":
        return wd < 5 and (9, 0) <= hm <= (13, 35)
    if wd < 5 and (8, 45) <= hm <= (13, 50):
        return True
    if wd < 5 and hm >= (15, 0):
        return True
    return 1 <= wd <= 5 and hm <= (5, 5)


def session_of(sym: str, ts: float):
    """5 分 K 開始時間 → (盤別, 這一盤開始的 epoch 秒, 結束的 epoch 秒)；不在任何盤內 → None"""
    t = tw_dt(ts)
    for name, (sh, sm), (eh, em) in SESSIONS[sym]:
        start = t.replace(hour=sh, minute=sm, second=0, microsecond=0)
        if name == "night" and (t.hour, t.minute) < (sh, sm):
            start -= timedelta(days=1)
        end = start.replace(hour=eh, minute=em)
        if end <= start:
            end += timedelta(days=1)
        if start <= t <= end:
            return name, start.timestamp(), end.timestamp()
    return None


def session_changes(rows: Iterable, price: float, now_ts: float, day_closes: Optional[dict] = None,
                    settles: Optional[dict] = None, live_ref: Optional[float] = None) -> Optional[dict]:
    """B111 用戶 11/16：台指期日盤、夜盤的漲跌點數要分開算（夜盤 15:18 顯示「▼2,926（-6.68%）」＝拿夜盤價去比上週五日盤收盤，
    把當天日盤的大跌也算進去了）。照期貨的習慣：日盤的漲跌比「前一個交易日日盤」，夜盤的漲跌比「當天日盤」。
    B113：基準是那個日盤的**結算價**，不是最後成交價（期交所日行情表、看盤軟體都這樣；11/16 收盤 40,885、結算 40,781，差 104 點）。
    結算價的來源：盤中用報價反推的 live_ref（成交 − 漲跌）＞ settles {日期: 結算價}（FinMind 日資料）＞ 沒有才用收盤。
    rows：5 分 K [(ts, o, h, l, c, v)]（舊→新，含盤中那一根）；price：現價；day_closes：{日期: 日盤收盤}（日資料有就用它，沒有才用 5 分 K 最後一根）。
    回 {cur: 現在（或最後）這一盤 {kind, label, date, open, price, ref, ref_label, chg, chg_pct}, other: 另一盤的結果 {kind, label, date, close, ref, chg, chg_pct} 或 None}；
    資料不夠回 None"""
    ss: dict = {}
    for r in rows:
        if r[4] is None or not math.isfinite(r[4]):
            continue
        s = session_of("TX", r[0])
        if s:
            ss.setdefault(s[1], {"kind": s[0], "st": s[1], "en": s[2]})["close"] = float(r[4])
    now_s = session_of("TX", now_ts)
    open_now = bool(now_s) and in_session("TX", tw_dt(now_ts))
    if open_now and now_s[1] not in ss:
        ss[now_s[1]] = {"kind": now_s[0], "st": now_s[1], "en": now_s[2], "close": float(price)}   # 剛開盤、還沒有 5 分 K
    seq = [ss[k] for k in sorted(ss)]
    if not seq:
        return None
    cur = seq[-1]
    md = lambda x: tw_dt(x["st"]).strftime("%m/%d")                   # noqa: E731
    dk = lambda x: tw_dt(x["st"]).strftime("%Y-%m-%d")                # noqa: E731
    dclose = lambda x: float((day_closes or {}).get(dk(x)) or x["close"])   # noqa: E731
    pct = lambda a, b: round((a / b - 1) * 100, 2) if b else None     # noqa: E731

    def base(x):                                                      # 這個日盤給後面比的基準：結算價，沒有才用收盤
        sv = (settles or {}).get(dk(x))
        return (float(sv), "結算價") if sv else (dclose(x), "收盤")
    days = [x for x in seq if x["kind"] == "day" and x["st"] < cur["st"]]
    if not days:
        return None
    is_open = open_now and now_s[1] == cur["st"]
    ref, how = base(days[-1])
    if is_open and live_ref and abs(float(live_ref) / dclose(days[-1]) - 1) < 0.02:      # 盤中：報價自己帶的基準（離收盤太遠＝資料怪，不用）
        ref, how = float(live_ref), "結算價"
    px = float(price)
    if cur["kind"] == "night":                                        # 夜盤：比當天日盤；另一盤＝那個日盤（比再前一個日盤）
        other = None
        if len(days) >= 2:
            dc, (r1, _) = dclose(days[-1]), base(days[-2])
            other = {"kind": "day", "label": "日盤收", "date": md(days[-1]), "close": dc, "ref": r1, "chg": round(dc - r1, 2), "chg_pct": pct(dc, r1)}
        lab = "夜盤" if is_open else "夜盤收"
    else:                                                             # 日盤：比前一個交易日的日盤；另一盤＝中間那個夜盤（同一個基準）
        nights = [x for x in seq if x["kind"] == "night" and days[-1]["st"] < x["st"] < cur["st"]]
        other = None
        if nights:
            nc = nights[-1]["close"]
            other = {"kind": "night", "label": "夜盤收", "date": md(nights[-1]), "close": nc, "ref": ref, "chg": round(nc - ref, 2), "chg_pct": pct(nc, ref)}
        lab = "日盤" if is_open else "日盤收"
    return {"cur": {"kind": cur["kind"], "label": lab, "date": md(cur), "open": is_open, "price": px, "ref": ref,
                    "ref_label": f"{md(days[-1])} 日盤{how}", "chg": round(px - ref, 2), "chg_pct": pct(px, ref)},
            "other": other}


# ── 5 分 K → 30／60 分 K ─────────────────────────────────────────────────────
def agg_bars(rows: Iterable, sym: str, tf_min: int) -> list:
    """rows：[(ts, o, h, l, c, v)]（ts＝5 分 K 開始時間，升冪）→ [{time, open, high, low, close, volume}]（time＝該根開始時間）
    錨點＝每一盤的開始；剛好在收盤那一刻（13:30／13:45／05:00）的撮合 K 棒併進最後一根"""
    out: dict = {}
    order = []
    step = tf_min * 60
    for ts, o, h, l, c, v in rows:
        if c is None or not math.isfinite(c):
            continue
        s = session_of(sym, ts)
        if s is None:
            continue
        _, st, en = s
        t = min(ts, en - 300)                    # 收盤撮合 → 最後一根 5 分 K
        k = st + int((t - st) // step) * step
        o = c if o is None or not math.isfinite(o) else o
        h = max(o, c) if h is None or not math.isfinite(h) else h
        l = min(o, c) if l is None or not math.isfinite(l) else l
        v = float(v) if v is not None and math.isfinite(float(v)) else 0.0      # NaN 量當 0（審查 Groq F1）
        b = out.get(k)
        if b is None:
            out[k] = {"time": int(k), "open": o, "high": h, "low": l, "close": c, "volume": v}
            order.append(k)
        else:
            b["high"] = max(b["high"], h)
            b["low"] = min(b["low"], l)
            b["close"] = c
            b["volume"] += v
    return [out[k] for k in sorted(order)]


# ── FinMind 日 K → 連續月 ───────────────────────────────────────────────────
def _plain_month(s) -> bool:
    s = str(s).strip()
    return len(s) == 6 and s.isdigit()


def select_continuous(df: pd.DataFrame) -> pd.DataFrame:
    """FinMind TaiwanFuturesDaily（單一商品）→ 每個交易日一個月份（日盤＋夜盤總量最大）的 day／night 列。
    回傳欄位 date, sess, contract, o, h, l, c, v, oi, ref_close（ref_close 只有夜盤：同月份前一個交易日的日盤收盤）"""
    if df is None or df.empty:
        return pd.DataFrame(columns=["date", "sess", "contract", "o", "h", "l", "c", "v", "oi", "ref_close"])
    x = df[df["contract_date"].map(_plain_month)].copy()
    x["contract"] = x["contract_date"].astype(str).str.strip()
    x["sess"] = np.where(x["trading_session"].astype(str) == "after_market", "night", "day")
    if "settlement_price" not in x.columns:
        x["settlement_price"] = np.nan
    for k in ("open", "max", "min", "close", "volume", "open_interest", "settlement_price"):
        x[k] = pd.to_numeric(x[k], errors="coerce")
    x = x.dropna(subset=["open", "max", "min", "close"])          # 缺值列直接丟（審查 Groq F2）
    x = x[(x["close"] > 0) & (x["open"] > 0) & (x["max"] >= x["min"])]
    vol = x.groupby(["date", "contract"])["volume"].sum().reset_index()
    vol = vol.sort_values(["date", "volume", "contract"], ascending=[True, False, True]).drop_duplicates("date")
    sel = x.merge(vol[["date", "contract"]], on=["date", "contract"], how="inner")
    # 同月份「這個交易日之前最後一個」日盤收盤（夜盤報酬的分母；結算日換月不會有假跳空）
    day_by = {c: (g["date"].astype(str).values, g["close"].values)
              for c, g in x[x["sess"] == "day"].sort_values("date").groupby("contract")}
    out = []
    for r in sel.itertuples():
        rc = None
        if r.sess == "night" and r.contract in day_by:
            ds, cs = day_by[r.contract]
            k = int(np.searchsorted(ds, str(r.date), side="left")) - 1
            rc = float(cs[k]) if k >= 0 else None
        out.append({"date": str(r.date)[:10], "sess": r.sess, "contract": r.contract, "o": float(r.open), "h": float(r.max),
                    "l": float(r.min), "c": float(r.close), "v": float(r.volume or 0),
                    "oi": None if pd.isna(r.open_interest) or r.sess == "night" else float(r.open_interest), "ref_close": rc,
                    "settle": float(r.settlement_price) if r.sess == "day" and not pd.isna(r.settlement_price) and r.settlement_price > 0 else None})
    return pd.DataFrame(out).sort_values(["date", "sess"]).reset_index(drop=True)


def full_bars(fd: pd.DataFrame) -> pd.DataFrame:
    """fut_daily（day／night）→ 全盤日 K：開＝夜盤開（沒有夜盤用日盤）、高低＝兩盤、收＝日盤收、量相加；沒有日盤的那天不出（還沒收）"""
    if fd is None or fd.empty:
        return pd.DataFrame(columns=["date", "o", "h", "l", "c", "v", "contract"])
    rows = []
    for d, g in fd.groupby("date", sort=True):
        day = g[g.sess == "day"]
        if day.empty:
            continue
        dy = day.iloc[0]
        nt = g[g.sess == "night"]
        ok = lambda v: v is not None and not pd.isna(v) and float(v) > 0
        n0 = nt.iloc[0] if len(nt) else None
        o = float(n0.o) if n0 is not None and ok(n0.o) else float(dy.o)
        h = max([float(dy.h)] + ([float(n0.h)] if n0 is not None and ok(n0.h) else []))
        l = min([float(dy.l)] + ([float(n0.l)] if n0 is not None and ok(n0.l) else []))
        rows.append({"date": str(d), "o": o, "h": h, "l": l, "c": float(dy.c),
                     "v": float(dy.v or 0) + (float(nt.iloc[0].v or 0) if len(nt) else 0), "contract": dy.contract})
    return pd.DataFrame(rows)


def night_returns(fd: pd.DataFrame) -> pd.DataFrame:
    """每個交易日的夜盤報酬＝夜盤收／同月份前一日盤收−1（PLAN §3.2）"""
    if fd is None or fd.empty:
        return pd.DataFrame(columns=["date", "night_ret", "night_c", "ref_close"])
    n = fd[(fd.sess == "night") & fd.ref_close.notna() & (fd.ref_close > 0)]
    return pd.DataFrame({"date": n.date.values, "night_ret": (n.c / n.ref_close - 1).values,
                         "night_c": n.c.values, "night_h": n.h.values, "night_l": n.l.values, "ref_close": n.ref_close.values})


# ── 小台散戶、外資選擇權 ─────────────────────────────────────────────────────
def fut_chips_from_finmind(mtx_daily: Optional[pd.DataFrame], mtx_inst: Optional[pd.DataFrame],
                           txo_inst: Optional[pd.DataFrame]) -> pd.DataFrame:
    """散戶多＝小台總未平倉−法人多、散戶空＝總未平倉−法人空 → retail_ratio＝(法人空−法人多)÷總未平倉；
    opt_f_bull＝外資未平倉金額（買方買權−賣方買權）−（買方賣權−賣方賣權）（千元）"""
    parts = []
    if mtx_daily is not None and not mtx_daily.empty:
        m = mtx_daily[(mtx_daily["trading_session"].astype(str) != "after_market") & mtx_daily["contract_date"].map(_plain_month)]
        oi = m.groupby("date")["open_interest"].apply(lambda s: pd.to_numeric(s, errors="coerce").sum())
        parts.append(pd.DataFrame({"mtx_oi": oi}))
    if mtx_inst is not None and not mtx_inst.empty:
        g = mtx_inst.groupby("date")
        parts.append(pd.DataFrame({"mtx_inst_long": g["long_open_interest_balance_volume"].sum().astype(float),
                                   "mtx_inst_short": g["short_open_interest_balance_volume"].sum().astype(float)}))
    if txo_inst is not None and not txo_inst.empty:
        f = txo_inst[txo_inst["institutional_investors"].astype(str).str.contains("外資")].copy()
        sign = np.where(f["call_put"].astype(str).str.contains("買"), 1.0, -1.0)
        f["bull"] = sign * (f["long_open_interest_balance_amount"].astype(float) - f["short_open_interest_balance_amount"].astype(float))
        parts.append(pd.DataFrame({"opt_f_bull": f.groupby("date")["bull"].sum()}))
    if not parts:
        return pd.DataFrame(columns=["date"])
    out = pd.concat(parts, axis=1).sort_index()
    if {"mtx_oi", "mtx_inst_long", "mtx_inst_short"} <= set(out.columns):
        ok = out["mtx_oi"] > 0
        out["retail_ratio"] = np.where(ok, (out["mtx_inst_short"] - out["mtx_inst_long"]) / out["mtx_oi"].where(ok), np.nan)
    out.index.name = "date"
    return out.reset_index()


# ── 鉅亨 ─────────────────────────────────────────────────────────────────────
def parse_cnyes_hist(j: dict) -> list:
    """charting/history → [(ts, o, h, l, c, v)] 升冪（鉅亨回傳是降冪；ts＝K 棒開始時間）"""
    d = (j or {}).get("data") or {}
    t = d.get("t") or []
    if not t:
        return []
    g = lambda k: d.get(k) or [None] * len(t)
    o, h, l, c, v = g("o"), g("h"), g("l"), g("c"), g("v")
    rows = {}
    for i, ts in enumerate(t):
        if c[i] is None:
            continue
        rows[int(ts)] = (int(ts), o[i], h[i], l[i], float(c[i]), v[i])
    return [rows[k] for k in sorted(rows)]


def parse_cnyes_quote(j: dict) -> Optional[dict]:
    """quote → {price, ref, chg, high, low, open, ts}（6 成交、21 參考價、11 漲跌、12 高、13 低、19 開、200007 時間）
    B113：台指期沒有 21，用「成交 − 漲跌」當基準＝期交所的結算價（夜盤比當天日盤結算價、日盤比前一天結算價；跟看盤軟體一樣）"""
    try:
        x = (j.get("data") or [])[0]
        f = lambda k: float(x[k]) if x.get(k) not in (None, "", "-") else None
        p = f("6")
        if p is None:
            return None
        chg, ref = f("11"), f("21")
        if ref is None and chg is not None:
            ref = round(p - chg, 2)
        return {"price": p, "ref": ref, "chg": chg, "high": f("12"), "low": f("13"), "open": f("19"), "ts": int(x.get("200007") or 0)}
    except Exception:     # noqa: BLE001
        return None


def _cnyes_get(url: str, params: Optional[dict] = None, get=None) -> dict:
    get = get or (lambda u, p: httpx.get(u, params=p, headers=D.UA, timeout=8).json())
    last = None
    for _ in range(2):                         # 失敗重試 1 次（PLAN §3.4）
        try:
            return get(url, params)
        except Exception as e:     # noqa: BLE001
            last = e
            time.sleep(0.5)
    raise RuntimeError(f"鉅亨：{last!r}"[:200])


def fetch_cnyes(sym: str, resolution: str = "5", days: int = 3, get=None) -> list:
    now = int(time.time())
    j = _cnyes_get(CNYES_HIST, {"resolution": resolution, "symbol": CNYES_SYM[sym], "from": now, "to": now - days * 86400}, get)
    if j.get("statusCode") not in (200, None):
        raise RuntimeError(f"鉅亨 {sym}：{j.get('message')}")
    return parse_cnyes_hist(j)


def fetch_cnyes_quote(sym: str, get=None) -> Optional[dict]:
    return parse_cnyes_quote(_cnyes_get(CNYES_QUOTE + CNYES_SYM[sym], {"column": "G"}, get))


TAIFEX_MIS = "https://mis.taifex.com.tw/futures/api/getQuoteList"


def parse_taifex_quote(j: dict, cid: str = "TXF") -> Optional[dict]:
    """B156 期交所 MIS getQuoteList → 台指期近月（-F 結尾、成交量最大那個）{price, ref, high, low, open, chg, ts, month}；
    B174 cid 可以換：FXF＝金融期、EXF＝電子期（主網站指數列用；期交所 MIS 的代號不是 TF／TE）"""
    try:
        rows = [x for x in ((j.get("RtData") or {}).get("QuoteList") or [])
                if str(x.get("SymbolID", "")).startswith(cid) and str(x.get("SymbolID", ""))[-2:] in ("-F", "-M")]   # B175：夜盤是 -M（以前只認 -F，夜盤官方報價從來沒用到）
        f = lambda x, k: float(x[k]) if str(x.get(k) or "").strip() not in ("", "0", "0.00") else None   # noqa: E731
        rows = [x for x in rows if f(x, "CLastPrice")]
        if not rows:
            return None
        x = max(rows, key=lambda r: f(r, "CTotalVolume") or 0)
        d, t = str(x.get("CDate") or ""), str(x.get("CTime") or "").zfill(6)
        ts = int(datetime.strptime(d + t, "%Y%m%d%H%M%S").replace(tzinfo=TW).timestamp())
        if str(x.get("SymbolID", "")).endswith("-M") and t < "060000":   # B175：夜盤過午夜，期交所日期還是開盤那天（12/11 00:28 標 20261210）
            ts += 86400
        p = f(x, "CLastPrice")
        return {"price": p, "ref": f(x, "CRefPrice"), "chg": f(x, "CDiff"), "high": f(x, "CHighPrice"), "low": f(x, "CLowPrice"),
                "open": f(x, "COpenPrice"), "ts": ts, "month": x.get("DispCName")}
    except Exception:     # noqa: BLE001
        return None


def fetch_taifex_quote(now: Optional[float] = None, post=None, cid: str = "TXF", market: Optional[str] = None) -> Optional[dict]:
    """B156：期交所官方即時行情（日盤 MarketType 0、夜盤 1）。B174：日盤收盤到夜盤開盤前（13:50～15:00）也看日盤（夜盤那邊還是前一晚的）；
    B175 market＝"0"／"1" 可以指定（要日盤的最後成交時用）"""
    d = datetime.fromtimestamp(now or time.time(), TW)
    day = (8 * 60 + 40) <= d.hour * 60 + d.minute < 15 * 60
    body = {"MarketType": market or ("0" if day else "1"), "SymbolType": "F", "KindID": "1", "CID": cid, "ExpireMonth": "",
            "RowSize": "全部", "PageNo": "", "SortColumn": "", "AscDesc": "A"}
    post = post or (lambda u, b: httpx.post(u, json=b, timeout=6, headers={
        **D.UA, "Content-Type": "application/json;charset=UTF-8", "Origin": "https://mis.taifex.com.tw",
        "Referer": "https://mis.taifex.com.tw/futures/RegularSession/EquityIndices/FuturesDomestic/"}).json())
    return parse_taifex_quote(post(TAIFEX_MIS, body), cid)


QUOTE_STALE = 180     # B155：報價成交時間超過幾秒＝當它卡住


def fresh_quote(sym: str, get=None, now: Optional[float] = None, post=None) -> Optional[dict]:
    """即時價（3 分鐘內有成交才算新的）。B189 用戶 12/15「期交所資料可以處理的就別改，不穩定的才用永豐」：
    台指期：期交所 MIS（官方）→ 永豐 → 鉅亨報價；加權：證交所 MIS（官方）→ 永豐 → 鉅亨報價。
    都不新：用最新的那個並標卡住（stale_quote）；最後還有鉅亨 5 分 K（B155：鉅亨報價會卡住）。
    回 {price, ref, ts, src, stale_quote}；全部抓不到回 None"""
    now = now or time.time()
    fresh = lambda x: bool(x and x.get("price") and x.get("ts") and -60 <= now - x["ts"] <= QUOTE_STALE)   # noqa: E731
    cands = []
    off = None                                                        # ① 官方
    if sym == "TX" and (get is None or post is not None):
        try:
            off = fetch_taifex_quote(now, post)
            if off:
                off = {**off, "src": "期交所 MIS"}
        except Exception as e:     # noqa: BLE001
            log.info(f"[wave] 期交所 MIS：{e}")
    elif sym == "TWII" and get is None:
        off = _taiex_quote(now)
    if off:
        cands.append(off)
        if fresh(off):
            _mark(sym, off["src"])
            return {**off, "stale_quote": False}
    sq = None                                                         # ② 永豐（B189）
    if get is None and post is None and not (off and off.get("src") == "永豐"):
        try:
            import sj_client as SJ
            sq = SJ.quote(sym)
        except Exception as e:     # noqa: BLE001
            log.info(f"[wave] 永豐報價 {sym}：{e}")
        if sq:
            sq = {**sq, "src": "永豐"}
            cands.append(sq)
            if fresh(sq):
                _mark(sym, "永豐", "官方的沒有新報價")
                return {**sq, "stale_quote": False}
    q = None                                                          # ③ 鉅亨報價
    try:
        q = fetch_cnyes_quote(sym, get) if get else fetch_cnyes_quote(sym)
    except Exception as e:     # noqa: BLE001
        log.info(f"[wave] 鉅亨報價 {sym}：{e}")
    if q and q.get("price") and q.get("ts") and -60 <= now - q["ts"] <= QUOTE_STALE:
        _mark(sym, "鉅亨報價", "官方、永豐都沒有新報價")
        return {**q, "src": "鉅亨報價", "stale_quote": False}
    if not cands:                                                     # ④ 鉅亨 5 分 K
        try:
            rows = fetch_cnyes(sym, "5", days=1, get=get)
            if rows:
                ts, o, h, l, c, v = rows[-1]
                cands.append({"price": float(c), "ref": (q or {}).get("ref"), "ts": int(min(ts + 300, now)), "src": "鉅亨 5 分 K"})
        except Exception as e:     # noqa: BLE001
            log.info(f"[wave] 鉅亨 5 分 K {sym}：{e}")
    alt = max((x for x in cands if x.get("price") and x.get("ts")), key=lambda x: x["ts"], default=None)
    if alt and (not q or not q.get("ts") or alt["ts"] > q["ts"]):
        if q and q.get("ts"):
            log.info(f"[wave] {sym} 鉅亨報價卡在 {tw_dt(q['ts']):%H:%M:%S}，改用{alt['src']}")
        _mark(sym, alt["src"], "都不是 3 分鐘內的報價")
        return {**(q or {}), **alt, "ref": alt.get("ref") or (q or {}).get("ref"), "stale_quote": True}
    if q and q.get("price"):
        return {**q, "src": "鉅亨報價", "stale_quote": True}
    return None


def _taiex_quote(now: float) -> Optional[dict]:
    """加權：證交所 MIS（data.live_taiex，抓不到它自己會改用永豐）→ fresh_quote 的格式"""
    lt = D.live_taiex()
    if not (lt and lt.get("c") and lt.get("time")):
        return None
    try:
        hh, mm, ss = (int(x) for x in str(lt["time"]).split(":"))
        d = datetime.fromtimestamp(now, TW)
        ts = int(d.replace(hour=hh, minute=mm, second=ss, microsecond=0).timestamp())
    except Exception:     # noqa: BLE001
        return None
    return {"price": float(lt["c"]), "ref": lt.get("y"), "high": lt.get("h"), "low": lt.get("l"), "open": lt.get("o"), "ts": ts,
            "src": lt.get("src") or "證交所 MIS"}


def _mark(sym: str, src: str, note: str = "") -> None:
    try:
        import sj_client as SJ
        if SJ.enabled():
            SJ.mark(f"quote_{sym}", src, note=note)
    except Exception:     # noqa: BLE001
        pass


# ── 期交所逐筆檔 ─────────────────────────────────────────────────────────────
def parse_taifex_ticks(fh, product: str = "TX") -> dict:
    """逐筆 CSV（cp950 文字串流）單次掃描 → {月份: {5 分 K 開始 epoch: [o,h,l,c,v]}}。
    欄位：成交日期,商品代號,到期月份(週別),成交時間,成交價格,成交數量(B+S),…；量是買賣合計 → ÷2；排除價差（月份含 /）"""
    agg: dict = {}
    head = f",{product} "
    head2 = f",{product},"
    for line in fh:
        if head not in line[:20] and head2 not in line[:20]:
            continue
        p = line.split(",")
        if len(p) < 6:
            continue
        mon = p[2].strip()
        if not _plain_month(mon):
            continue
        try:
            d, tm = p[0].strip(), p[3].strip().zfill(6)
            px, q = float(p[4]), float(p[5]) / 2
            dt = datetime(int(d[:4]), int(d[4:6]), int(d[6:8]), int(tm[:2]), int(tm[2:4]), int(tm[4:6]), tzinfo=TW)
        except Exception:     # noqa: BLE001
            continue
        ts = int(dt.timestamp())
        k = ts - ts % 300
        b = agg.setdefault(mon, {}).get(k)
        if b is None:
            agg[mon][k] = [px, px, px, px, q]
        else:
            if px > b[1]:
                b[1] = px
            if px < b[2]:
                b[2] = px
            b[3] = px
            b[4] += q
    return agg


def select_tick_month(agg: dict) -> list:
    """逐筆彙總 → 量最大的月份（日盤＋夜盤合計，跟 fut_daily 同一規則）的 5 分 K [(ts,o,h,l,c,v)]。
    B229 結算日：近月 13:30 到期。只拿量最大的（下個月）會讓前一晚 15:00 憑空跳一段（12/16 差約 130 點）→ 到期前用近月、13:30 起才換下個月"""
    if not agg:
        return []
    mon = max(agg, key=lambda m: (sum(b[4] for b in agg[m].values()), -int(m)))
    near = min(agg, key=int)
    if near != mon and len(agg[near]) >= 100:
        e = tw_dt(max(agg[near]))
        if (e.hour, e.minute) in ((13, 20), (13, 25), (13, 30)) and max(agg[mon]) > max(agg[near]):   # 近月做到 13:30 就沒了、下個月還有＝今天結算
            cut = int(e.replace(hour=13, minute=30, second=0).timestamp())
            return [(k, *(agg[near] if k < cut else agg[mon])[k]) for k in sorted({k for k in agg[near] if k < cut} | {k for k in agg[mon] if k >= cut})]
    return [(k, *agg[mon][k]) for k in sorted(agg[mon])]


def fetch_taifex_day(day: date, get=None) -> list:
    """下載某交易日的逐筆檔（含前一晚夜盤）→ 5 分 K；串流讀、不整檔載入"""
    url = TAIFEX_ZIP.format(d=day.strftime("%Y_%m_%d"))
    get = get or (lambda u: httpx.get(u, headers={**D.UA, "Referer": "https://www.taifex.com.tw/cht/3/dlFutPrevious30DataView"},
                                      timeout=60, follow_redirects=True))
    r = get(url)
    if getattr(r, "status_code", 200) != 200 or not r.content[:2] == b"PK":
        raise FileNotFoundError(f"期交所逐筆檔 {day} 沒有資料（{getattr(r, 'status_code', '?')}）")
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        name = z.namelist()[0]
        with z.open(name) as raw:
            agg = parse_taifex_ticks(io.TextIOWrapper(raw, encoding="cp950", errors="replace"))
    rows = select_tick_month(agg)
    del agg
    return rows


# ── 資料庫 ───────────────────────────────────────────────────────────────────
def save_bars5(sym: str, rows: list, src: str, now_ts: Optional[float] = None) -> int:
    """只存「已經收完」的 5 分 K（開始時間＋5 分鐘 ≤ 現在）。B229：期交所逐筆檔（TAIFEX）、用官方高低修過的（FIX）存過的，鉅亨、Yahoo 不能蓋回來"""
    now_ts = time.time() if now_ts is None else now_ts
    rows = [r for r in rows if r[0] + 300 <= now_ts and r[4] is not None]
    if not rows:
        return 0
    with D.db() as c:
        c.executemany("INSERT INTO bars5(sym,ts,o,h,l,c,v,src) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(sym,ts) DO UPDATE SET "
                      "o=excluded.o,h=excluded.h,l=excluded.l,c=excluded.c,v=excluded.v,src=excluded.src "
                      "WHERE excluded.src='TAIFEX' OR (excluded.src='FIX' AND bars5.src!='TAIFEX') OR COALESCE(bars5.src,'') NOT IN ('TAIFEX','FIX')",
                      [(sym, int(ts), o, h, l, cl, v, src) for ts, o, h, l, cl, v in rows])
    return len(rows)


def load_bars5(sym: str, since_ts: Optional[int] = None) -> list:
    with D.db() as c:
        rs = c.execute("SELECT ts,o,h,l,c,v FROM bars5 WHERE sym=? AND ts>=? ORDER BY ts", (sym, int(since_ts or 0))).fetchall()
    return [tuple(r) for r in rs]


def locked_bars5(sym: str, since_ts: float) -> dict:
    """B229：已經用官方資料定案的 5 分 K {ts: (ts,o,h,l,c,v)}——盤中鉅亨回傳的同一根以這個為準"""
    try:
        with D.db() as c:
            rs = c.execute("SELECT ts,o,h,l,c,v FROM bars5 WHERE sym=? AND ts>=? AND src IN ('TAIFEX','FIX')", (sym, int(since_ts))).fetchall()
        return {r["ts"]: tuple(r) for r in rs}
    except Exception:     # noqa: BLE001
        return {}


FIX_AGE = 900         # 收完超過 15 分鐘才定案（鉅亨最後一兩根還會補）


def fix_session(rows: list, q: Optional[dict]) -> tuple:
    """B229 用戶 12/24「好 修改」：鉅亨 5 分 K 會少一根（12/23 夜盤 23:05 沒有，最高少 42 點）、收盤前約 40 秒的成交沒收到
    （12/23 日盤 37,358，官方 37,391）→ 用期交所 MIS 這一盤的最高、最低、最後成交補。
    - 官方高（低）比 5 分 K 的還高（低）：中間有缺的那根就補在那裡，沒有缺就放寬最接近的那根（價位對、時間是推測）
    - 最後成交在收盤前 1 分鐘內：最後一根的收盤改成官方的
    回 (修好的 rows, 改過的 ts 集合)；q 不是同一盤、差太多（>3%）＝不動"""
    if not rows or not q or not q.get("ts") or not q.get("price"):
        return rows, set()
    s = session_of("TX", q["ts"])
    if not s:
        return rows, set()
    m = {int(r[0]): tuple(r) for r in rows if r[4] is not None}
    ks = [k for k in sorted(m) if s[1] <= k < s[2]]
    if len(ks) < 3:
        return rows, set()
    ch = set()
    H, L = max(m[k][2] for k in ks), min(m[k][3] for k in ks)
    gap = [int(k) for k in range(int(s[1]), int(min(q["ts"] - 300, s[2] - 300)) + 1, 300) if k not in m]
    gap = gap if len(gap) <= 3 else []                                 # 缺太多＝鉅亨整段沒來，不自己編
    for hi, v, cur in ((True, q.get("high"), H), (False, q.get("low"), L)):
        if not v or (v - cur if hi else cur - v) <= 0.5 or abs(v / cur - 1) > 0.03:
            continue
        if gap:
            k = gap[0]
            if k not in m:
                pv = max((x for x in ks if x < k), default=None)
                nx = min((x for x in ks if x > k), default=None)
                a = m[pv][4] if pv is not None else m[nx][1]
                b = m[nx][1] if nx is not None else a
                m[k] = (k, a, max(a, b), min(a, b), b, 0.0)
        else:
            k = max(ks, key=lambda x: m[x][2]) if hi else min(ks, key=lambda x: m[x][3])
        r = m[k]
        m[k] = (r[0], r[1], max(r[2], float(v)) if hi else r[2], r[3] if hi else min(r[3], float(v)), r[4], r[5])
        ch.add(k)
    last = int(s[2] - 300)
    if last in m and s[2] - 60 <= q["ts"] <= s[2] + 60 and abs(q["price"] / m[last][4] - 1) < 0.01 and q["price"] != m[last][4]:
        r, p_ = m[last], float(q["price"])
        m[last] = (r[0], r[1], max(r[2], p_), min(r[3], p_), p_, r[5])
        ch.add(last)
    return ([m[k] for k in sorted(m)] if ch else rows), ch


def save_fut_daily(df: pd.DataFrame, src: str) -> int:
    if df is None or df.empty:
        return 0
    with D.db() as c:
        c.executemany("INSERT INTO fut_daily(date,sess,contract,o,h,l,c,v,oi,ref_close,src) VALUES(?,?,?,?,?,?,?,?,?,?,?) "
                      "ON CONFLICT(date,sess) DO UPDATE SET contract=excluded.contract,o=excluded.o,h=excluded.h,l=excluded.l,"
                      "c=excluded.c,v=excluded.v,oi=excluded.oi,ref_close=excluded.ref_close,src=excluded.src",
                      [(r["date"], r["sess"], r["contract"], r["o"], r["h"], r["l"], r["c"], r["v"],
                        None if r.get("oi") is None or (isinstance(r.get("oi"), float) and math.isnan(r["oi"])) else r["oi"],
                        None if r.get("ref_close") is None or (isinstance(r.get("ref_close"), float) and math.isnan(r["ref_close"])) else r["ref_close"],
                        src) for r in df.to_dict("records")])
    return len(df)


def save_settles(items: dict, src: str) -> int:
    """B113 {日期: 日盤結算價} → fut_settle（漲跌的基準；FinMind 日資料或鉅亨報價反推）"""
    rows = [(str(d)[:10], float(v), src) for d, v in (items or {}).items() if v is not None and math.isfinite(float(v)) and float(v) > 0]
    if not rows:
        return 0
    with D.db() as c:
        c.executemany("INSERT INTO fut_settle(date,settle,src) VALUES(?,?,?) ON CONFLICT(date) DO UPDATE SET settle=excluded.settle, src=excluded.src "
                      "WHERE excluded.src='FINMIND' OR fut_settle.src!='FINMIND'", rows)      # 報價反推的不蓋掉日資料的正式結算價
    return len(rows)


def load_settles(n: int = 40) -> dict:
    try:
        with D.db() as c:
            rs = c.execute("SELECT date, settle FROM fut_settle ORDER BY date DESC LIMIT ?", (int(n),)).fetchall()
        return {r["date"]: float(r["settle"]) for r in rs}
    except Exception:     # noqa: BLE001
        return {}


def load_fut_daily() -> pd.DataFrame:
    with D.db() as c:
        rs = c.execute("SELECT date,sess,contract,o,h,l,c,v,oi,ref_close FROM fut_daily ORDER BY date, sess").fetchall()
    return pd.DataFrame([dict(r) for r in rs], columns=["date", "sess", "contract", "o", "h", "l", "c", "v", "oi", "ref_close"])


def save_fut_chips(df: pd.DataFrame, src: str) -> int:
    if df is None or df.empty:
        return 0
    cols = ["mtx_oi", "mtx_inst_long", "mtx_inst_short", "retail_ratio", "opt_f_bull"]
    with D.db() as c:
        for r in df.to_dict("records"):
            d = str(r["date"])[:10]
            c.execute("INSERT INTO fut_chips(date) VALUES(?) ON CONFLICT(date) DO NOTHING", (d,))
            for k in cols:
                v = r.get(k)
                if v is not None and not (isinstance(v, float) and math.isnan(v)):
                    c.execute(f"UPDATE fut_chips SET {k}=?, src=? WHERE date=?", (float(v), src, d))
    return len(df)


def load_fut_chips() -> pd.DataFrame:
    with D.db() as c:
        rs = c.execute("SELECT date,mtx_oi,mtx_inst_long,mtx_inst_short,retail_ratio,opt_f_bull FROM fut_chips ORDER BY date").fetchall()
    return pd.DataFrame([dict(r) for r in rs], columns=["date", "mtx_oi", "mtx_inst_long", "mtx_inst_short", "retail_ratio", "opt_f_bull"])


def count_bars5(sym: str, start_ts: float, end_ts: float) -> int:
    with D.db() as c:
        return c.execute("SELECT COUNT(*) FROM bars5 WHERE sym=? AND ts>=? AND ts<?", (sym, int(start_ts), int(end_ts))).fetchone()[0]


# ── 更新 ─────────────────────────────────────────────────────────────────────
def update_fut_daily(full: bool = False) -> int:
    """FinMind TX 日 K（日盤＋夜盤）→ fut_daily；失敗 → 鉅亨日 K 補最近缺的日子（全盤，沒有夜盤報酬）"""
    start = "2017-01-01" if full else (D.tw_now().date() - timedelta(days=45)).strftime("%Y-%m-%d")
    try:
        df = D._finmind("TaiwanFuturesDaily", start, data_id="TX")
        sel = select_continuous(df)
        n = save_fut_daily(sel, "FINMIND")
        try:                                                          # B113：日盤結算價（漲跌的基準）
            save_settles({r["date"]: r["settle"] for r in sel.to_dict("records") if r["sess"] == "day" and r.get("settle")}, "FINMIND")
        except Exception as e:     # noqa: BLE001
            log.warning(f"[fut] 結算價沒存到：{e}")
        D.mark("finmind_txdaily", True)
        return n
    except Exception as e:     # noqa: BLE001
        D.mark("finmind_txdaily", False, repr(e))
    try:
        rows = fetch_cnyes("TX", "D", days=40)
        have = set(load_fut_daily().query("sess == 'day'")["date"])
        add = [{"date": tw_dt(ts).strftime("%Y-%m-%d"), "sess": "day", "contract": "", "o": o, "h": h, "l": l, "c": c, "v": v,
                "oi": None, "ref_close": None} for ts, o, h, l, c, v in rows]
        today = D.tw_now().strftime("%Y-%m-%d")
        add = [r for r in add if r["date"] not in have and r["date"] < today]
        D.mark("cnyes_txdaily", True)
        return save_fut_daily(pd.DataFrame(add), "CNYES_D") if add else 0
    except Exception as e:     # noqa: BLE001
        D.mark("cnyes_txdaily", False, repr(e))
        return 0


def update_fut_chips(full: bool = False) -> int:
    start = "2017-01-01" if full else (D.tw_now().date() - timedelta(days=15)).strftime("%Y-%m-%d")
    got = {}
    for key, ds, did in (("mtx", "TaiwanFuturesDaily", "MTX"), ("mtx_inst", "TaiwanFuturesInstitutionalInvestors", "MTX"),
                         ("txo", "TaiwanOptionInstitutionalInvestors", "TXO")):
        try:
            got[key] = D._finmind(ds, start, data_id=did)
            D.mark(f"finmind_{key}", True)
        except Exception as e:     # noqa: BLE001
            D.mark(f"finmind_{key}", False, repr(e))
            got[key] = None
        time.sleep(1)
    return save_fut_chips(fut_chips_from_finmind(got.get("mtx"), got.get("mtx_inst"), got.get("txo")), "FINMIND")


def live_bars(sym: str, get=None, post=None, now_ts: Optional[float] = None) -> list:
    """鉅亨當前交易日 5 分 K（含盤中最後一根）；收完的順便存檔。失敗回 []。
    B229 台指期：拿期交所這一盤的最高、最低、最後成交核對，缺的補上；已經用官方資料定案的以官方為準"""
    try:
        rows = fetch_cnyes(sym, "5", days=3, get=get)
        save_bars5(sym, rows, "CNYES")
        D.mark(f"cnyes_{sym.lower()}5", True)
        if sym == "TX" and rows and (get is None or post is not None):
            try:
                lk = locked_bars5("TX", rows[0][0])
                if lk:
                    rows = [x for _, x in sorted({**{int(r[0]): r for r in rows}, **lk}.items())]
                rows, ch = fix_session(rows, fetch_taifex_quote(now_ts, post))
                if ch:
                    t0 = (now_ts or time.time()) - FIX_AGE
                    save_bars5("TX", [r for r in rows if r[0] in ch and r[0] + 300 <= t0], "FIX", now_ts)
            except Exception as e:     # noqa: BLE001
                log.info(f"[wave] 5 分 K 用期交所核對：{e}")
        return rows
    except Exception as e:     # noqa: BLE001
        D.mark(f"cnyes_{sym.lower()}5", False, repr(e))
        return []


def live_tx_day() -> Optional[dict]:
    """鉅亨台指期日 K 最新一根＝目前（或剛結束）交易日的全盤 K：{date, o, h, l, c, v}（日期用鉅亨的，自動處理假日；PLAN §5）"""
    try:
        rows = fetch_cnyes("TX", "D", days=6)
        if not rows:
            return None
        ts, o, h, l, c, v = rows[-1]
        D.mark("cnyes_txd", True)
        out = {"date": tw_dt(ts).strftime("%Y-%m-%d"), "o": o, "h": h, "l": l, "c": c, "v": v}
        try:                                               # B155：日 K／報價可能卡住，5 分 K 比較新 → 用它校正收盤、最高、最低
            r5 = [r for r in fetch_cnyes("TX", "5", days=1) if r[0] >= day_start("TX", out["date"])]
            if r5:
                out["c"] = r5[-1][4]
                out["h"] = max(out["h"], max(r[2] for r in r5))
                out["l"] = min(out["l"], min(r[3] for r in r5))
        except Exception as e:     # noqa: BLE001
            log.info(f"[wave] 5 分 K 校正日 K：{e}")
        return out
    except Exception as e:     # noqa: BLE001
        D.mark("cnyes_txd", False, repr(e))
        return None


def backfill_twii_yahoo(get=None) -> int:
    """Yahoo ^TWII 5m 60 天 → bars5（第一次、或今天鉅亨不完整時補）"""
    get = get or (lambda u, p: httpx.get(u, params=p, headers=D.UA, timeout=40, follow_redirects=True).json())
    try:
        j = get("https://query1.finance.yahoo.com/v8/finance/chart/%5ETWII", {"interval": "5m", "range": "60d"})
        r = j["chart"]["result"][0]
        q = r["indicators"]["quote"][0]
        rows = [(int(ts), q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i])
                for i, ts in enumerate(r.get("timestamp") or []) if q["close"][i] is not None]
        n = save_bars5("TWII", rows, "YAHOO")
        D.mark("yahoo_twii5", True)
        return n
    except Exception as e:     # noqa: BLE001
        D.mark("yahoo_twii5", False, repr(e))
        return 0


def day_start(sym: str, d: str) -> float:
    """交易日 d 的日盤開始 epoch（加權 09:00、台指期 08:45）"""
    y, m, dd = (int(x) for x in d.split("-"))
    return datetime(y, m, dd, 9, 0, tzinfo=TW).timestamp() if sym == "TWII" else datetime(y, m, dd, 8, 45, tzinfo=TW).timestamp()


def incomplete_tx_days(trading_days: list, prev_of: dict) -> list:
    """bars5 裡日盤 < 60 根或夜盤 < 150 根的交易日（夜盤＝前一個交易日 15:00 起 14 小時）"""
    out = []
    for d in trading_days:
        ds = day_start("TX", d)
        day_n = count_bars5("TX", ds, ds + 300 * 60)
        night_n = NIGHT_MIN_BARS
        p = prev_of.get(d)
        if p:
            y, m, dd = (int(x) for x in p.split("-"))
            ns = datetime(y, m, dd, 15, 0, tzinfo=TW).timestamp()
            night_n = count_bars5("TX", ns, ns + 14 * 3600)
        if day_n < DAY_MIN_BARS["TX"] or night_n < NIGHT_MIN_BARS:
            out.append(d)
    return out


def mismatch_tx_days(trading_days: list, prev_of: dict, fd: pd.DataFrame, look: int = 6) -> list:
    """B229：根數夠、但高／低／收跟期交所日 K 對不上的交易日（最近 look 天）。以前只看根數，收盤前 40 秒沒收到也算完整。
    那一盤已經全部是逐筆檔（TAIFEX）的就不再抓——結算日日 K 已經換月、分 K 還沒，永遠對不上。
    用官方高低補過的（FIX）時間是推測的，也換成逐筆檔"""
    day = {(str(r["date"])[:10], r["sess"]): r for r in fd.to_dict("records")}
    out = []
    for d in trading_days[-look:]:
        y, m, dd = (int(x) for x in d.split("-"))
        spans = [("day", datetime(y, m, dd, 8, 45, tzinfo=TW).timestamp(), 5 * 3600)]
        if prev_of.get(d):
            y, m, dd = (int(x) for x in prev_of[d].split("-"))
            spans.append(("night", datetime(y, m, dd, 15, 0, tzinfo=TW).timestamp(), 14 * 3600))
        for sess, t0, n in spans:
            r = day.get((d, sess))
            if not r:
                continue
            with D.db() as c:
                b = c.execute("SELECT MAX(h) h, MIN(l) l, SUM(src!='TAIFEX') k, SUM(src='FIX') f FROM bars5 WHERE sym='TX' AND ts>=? AND ts<=?", (int(t0), int(t0 + n))).fetchone()
                e = c.execute("SELECT c FROM bars5 WHERE sym='TX' AND ts>=? AND ts<=? ORDER BY ts DESC LIMIT 1", (int(t0), int(t0 + n))).fetchone()
            if b["h"] is None or not b["k"]:
                continue
            if b["f"] or max(abs(b["h"] - r["h"]), abs(b["l"] - r["l"]), abs(e["c"] - r["c"])) > 0.5:
                out.append(d)
                break
    return out


def backfill_taifex(max_files: int = 5, days: int = 30, get=None) -> int:
    """期交所逐筆檔補近 30 個交易日裡 bars5 不完整的（只看 fut_daily 有日盤的交易日；下載失敗記 src_status，下次排程再試）"""
    if not _bf_lock.acquire(blocking=False):
        return 0
    try:
        fd = load_fut_daily()
        tds = sorted(set(fd[fd.sess == "day"]["date"]))
        today = D.tw_now().strftime("%Y-%m-%d")
        tds = [d for d in tds if d < today or D.tw_now().hour >= 16][-days:]
        prev_of = {tds[i]: tds[i - 1] for i in range(1, len(tds))}
        todo = [d for d in sorted(set(incomplete_tx_days(tds, prev_of)) | set(mismatch_tx_days(tds, prev_of, fd))) if d in prev_of]   # 第一天沒有前一晚可比，略過
        n = 0
        for d in sorted(todo, reverse=True)[:max_files]:
            try:
                rows = fetch_taifex_day(date.fromisoformat(d), get)
                n += save_bars5("TX", rows, "TAIFEX")
                D.mark("taifex_tick", True)
            except FileNotFoundError as e:
                D.mark("taifex_tick", False, str(e))
                log.info(f"[wave] {e}")
            except Exception as e:     # noqa: BLE001
                D.mark("taifex_tick", False, repr(e))
            if get is None:
                time.sleep(3)
        return n
    finally:
        _bf_lock.release()


def ensure_history(background: bool = True) -> bool:
    """沒有台指期日 K／小台籌碼／分 K 就回補（依序、間隔 3 秒；PLAN §3.4）"""
    with D.db() as c:
        nfd = c.execute("SELECT COUNT(*) FROM fut_daily").fetchone()[0]
        nfc = c.execute("SELECT COUNT(*) FROM fut_chips").fetchone()[0]
        ntw = c.execute("SELECT COUNT(*) FROM bars5 WHERE sym='TWII'").fetchone()[0]
        ntx = c.execute("SELECT COUNT(*) FROM bars5 WHERE sym='TX'").fetchone()[0]
    need = nfd < 500 or nfc < 500 or ntw < 500 or ntx < 2000
    if not need:
        return False

    def _run():
        try:
            if nfd < 500:
                update_fut_daily(full=True)
                time.sleep(3)
            if nfc < 500:
                update_fut_chips(full=True)
                time.sleep(3)
            if ntw < 500:
                backfill_twii_yahoo()
                time.sleep(3)
            live_bars("TX")
            live_bars("TWII")
            if ntx < 2000:
                for _ in range(6):                     # 30 天，每次 5 檔
                    if backfill_taifex(max_files=5) == 0:
                        break
        except Exception as e:     # noqa: BLE001
            log.warning(f"[wave] 期貨回補失敗：{e}")
    if background:
        threading.Thread(target=_run, daemon=True).start()
    else:
        _run()
    return True


_DAY_CLOSE: dict = {}


def official_day_close(date: str, now_ts: Optional[float] = None, post=None) -> Optional[float]:
    """B175 用戶 12/10 截圖：收盤後到 16:30 期交所日資料進來以前，大盤解析的「日盤收」是鉅亨 5 分 K 拼的（12/10 顯示 38,983，
    期交所官方最後成交 38,930、結算價 38,968）→ 用期交所 MIS 日盤近月的最後成交（13:44 以後、同一天才算收盤），抓到就記住不再抓"""
    if date in _DAY_CLOSE:
        return _DAY_CLOSE[date]
    try:
        q = fetch_taifex_quote(now_ts, post, "TXF", market="0")
    except Exception as e:     # noqa: BLE001
        log.info(f"[wave] 期交所日盤收盤：{e}")
        return None
    if not q or not q.get("price"):
        return None
    d = tw_dt(q["ts"])
    if d.strftime("%Y-%m-%d") != date or (d.hour, d.minute) < (13, 44):
        return None
    _DAY_CLOSE[date] = float(q["price"])
    return _DAY_CLOSE[date]


def fill_from_bars5(fb: pd.DataFrame, rows: list, now_ts: float) -> pd.DataFrame:
    """B130 用戶 11/27「更新」：盤後到晚上 FinMind 更新以前，日 K 最後一天還是前一天，即時那根又是夜盤（算下一個交易日）
    → 今天的日盤整根不見（11/27 日盤結算 39,350，日 K 只到 11/26）。用 5 分 K 把「日盤已經收完、日 K 還沒有」的交易日拼出來：
    那天＝前一個交易日 15:00 起的夜盤＋當天 08:45～13:45 的日盤；日盤不到 50 根（假日、資料缺）就不補。
    fb＝full_bars 的結果（date, o, h, l, c, v）；rows＝bars5 [(ts, o, h, l, c, v)]；now_ts＝現在 epoch。回補好的 DataFrame"""
    if fb is None or fb.empty or not rows:
        return fb
    last = pd.Timestamp(str(fb.date.iloc[-1])[:10])
    prev, d = last, last + pd.offsets.BDay(1)
    add = []
    while True:
        y, m, dd = d.year, d.month, d.day
        d0, d1 = datetime(y, m, dd, 8, 45, tzinfo=TW).timestamp(), datetime(y, m, dd, 13, 45, tzinfo=TW).timestamp()
        if d1 + 600 > now_ts:                                 # 日盤還沒收完（收盤後 10 分鐘才算）
            break
        n0 = datetime(prev.year, prev.month, prev.day, 15, 0, tzinfo=TW).timestamp()
        day = [r for r in rows if d0 <= r[0] < d1 and r[4] is not None]
        if len(day) >= 50:
            seg = [r for r in rows if n0 <= r[0] < d1 and r[4] is not None]
            add.append({"date": d.strftime("%Y-%m-%d"), "o": float(seg[0][1]), "h": float(max(r[2] for r in seg)), "l": float(min(r[3] for r in seg)),
                        "c": float(seg[-1][4]), "v": float(sum(r[5] or 0 for r in seg))})
            prev = d
        d = d + pd.offsets.BDay(1)
        if len(add) > 5 or (d - last).days > 14:
            break
    if not add:
        return fb
    return pd.concat([fb, pd.DataFrame(add)[[c_ for c_ in fb.columns if c_ in ("date", "o", "h", "l", "c", "v")]]], ignore_index=True)
