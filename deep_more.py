"""
deep_more.py — 深度分析「基本／財務／新聞／產業」四個分頁的加強資料（B238，規則見 PLAN-B238.md）

點到分頁才抓（/api/stock/{sid}/deep-more?part=…），不拖慢原本的深度分析。
FinMind 整理過的結果存 chip_data/deep_more.db：重開不用重抓、省免費額度；抓失敗就用上一份。
判斷全部是純函式（valuation_band／dividend_years／health／tidy_news／…），tests/test_b238_deep_more.py 直接測。
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

import deep_data as dd

log = logging.getLogger(__name__)
_TW = timezone(timedelta(hours=8))
DB = Path(__file__).parent / "chip_data" / "deep_more.db"
H = 3600
_neg: dict = {}                     # key -> 最近一次抓失敗的時間（10 分鐘內不重試）
_mem: dict = {}                     # 只放記憶體的短快取（新聞、同業）key -> (t, data)
_lock = threading.Lock()


# ── 小倉庫 ───────────────────────────────────────────────────────────────────

def _conn():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB), timeout=10.0)
    c.execute("CREATE TABLE IF NOT EXISTS more (k TEXT PRIMARY KEY, t REAL, data TEXT)")
    return c


def cached(key: str, ttl: float, fetch, fresh: bool = False):
    """ttl 內用存的；過期就重抓，抓不到（None 或例外）沿用上一份；失敗後 10 分鐘內不重試"""
    now = time.time()
    c = _conn()
    try:
        r = c.execute("SELECT t, data FROM more WHERE k=?", (key,)).fetchone()
    finally:
        c.close()
    old = json.loads(r[1]) if r else None
    if r and now - r[0] < (min(ttl, 1800) if fresh else ttl):
        return old
    if now - _neg.get(key, 0) < dd.NEG_TTL and not fresh:
        return old
    try:
        new = fetch()
    except Exception as e:      # noqa: BLE001
        log.warning(f"[deep_more] {key}: {type(e).__name__} {e}")
        new = None
    if new is None:
        _neg[key] = now
        return old
    _neg.pop(key, None)
    with _lock:
        c = _conn()
        try:
            c.execute("INSERT OR REPLACE INTO more VALUES (?,?,?)", (key, now, json.dumps(new, ensure_ascii=False)))
            c.execute("DELETE FROM more WHERE t < ?", (now - 120 * 86400,))
            c.commit()
        finally:
            c.close()
    return new


def _short(key: str, ttl: float, fn, fresh: bool = False):
    hit = _mem.get(key)
    if hit and not fresh and time.time() - hit[0] < ttl:
        return hit[1]
    v = fn()
    if v is not None:
        if len(_mem) > 200:
            _mem.clear()
        _mem[key] = (time.time(), v)
    return v


def _fm(dataset: str, sid: str, start: str) -> list | None:
    """FinMind 一次（不放進 deep_data 的記憶體快取：十年日 K 原始資料一檔就好幾百 KB，正式站只有 512MB）；沒資料回 []，失敗回 None"""
    r = httpx.get("https://api.finmindtrade.com/api/v4/data", timeout=20.0,
                  params={"dataset": dataset, "data_id": sid, "start_date": start, "token": dd.FINMIND_TOKEN})
    j = r.json()
    if r.status_code == 200 and isinstance(j.get("data"), list):
        return j["data"]
    log.warning(f"[deep_more] FinMind {dataset} {sid}: {r.status_code} {str(j.get('msg'))[:80]}")
    return None


GAP = 14                            # 兩個交易日差超過 14 天（過年最長約 12 天）＝中間缺資料，不能當成一天的漲跌


def _gap(a: str, b: str) -> int:
    """兩個日期（YYYY-MM-DD 或 YYYYMMDD）差幾天"""
    f = lambda d: date(int(d[:4]), int(d[-4:-2] if "-" not in d else d[5:7]), int(d[-2:]))      # noqa: E731
    return (f(b) - f(a)).days


def day_changes(days: list, closes: list) -> dict:
    """{日期: 當天漲跌%}；中間缺資料、或超過 11%（台股漲跌停 10%，超過＝除權／減資／分割）的那天不給"""
    out = {}
    for d0, d, a, b in zip(days, days[1:], closes, closes[1:]):
        x = (b / a - 1) * 100 if a else 99
        if abs(x) <= 11 and _gap(d0, d) <= GAP:
            out[d] = round(x, 2)
    return out


def last_run(days: list) -> int:
    """最後一段沒有缺資料的日子從第幾筆開始"""
    return next((i for i in range(len(days) - 1, 0, -1) if _gap(days[i - 1], days[i]) > GAP), 0)


def _r(x, nd=2):
    return None if x is None or x != x else round(float(x), nd)


def _pctl(vals: list, q: float) -> float:
    """線性內插的百分位（vals 已排序）"""
    if len(vals) == 1:
        return vals[0]
    p = (len(vals) - 1) * q
    i = int(p)
    return vals[i] + (vals[min(i + 1, len(vals) - 1)] - vals[i]) * (p - i)


# ── 📋 基本 ──────────────────────────────────────────────────────────────────

def compact_per(rows) -> dict | None:
    """FinMind TaiwanStockPER（每天）→ 每週最後一天一筆 [日期, 本益比, 淨值比, 殖利率]＋最新一天"""
    wk, last = {}, None
    for x in sorted(rows or [], key=lambda r: str(r.get("date"))):
        d = str(x.get("date") or "")[:10]
        if len(d) != 10:
            continue
        row = [d, dd.num(x.get("PER")), dd.num(x.get("PBR")), dd.num(x.get("dividend_yield"))]
        wk[date.fromisoformat(d).isocalendar()[:2]] = row
        last = row
    return {"weeks": list(wk.values()), "last": last} if last else None


def valuation_band(per: dict | None, price: float | None, closes: dict | None = None) -> dict | None:
    """現在的本益比／淨值比在自己近 5 年裡的位置，換算成價格。closes＝{YYYY-MM-DD: 收盤}（倍數是收盤算的，盤中要換算）"""
    if not per or not per.get("last") or not price:
        return None
    wk, last = per["weeks"], per["last"]
    pe_ok = [w[1] for w in wk if w[1] and w[1] > 0]
    use_pe = len(pe_ok) >= .8 * len(wk) and bool(last[1] and last[1] > 0)
    i = 1 if use_pe else 2
    vals = sorted(w[i] for w in wk if w[i] and w[i] > 0)
    now = last[i]
    if not now or now <= 0 or len(vals) < 52:                       # 不到一年不判斷
        return None
    base = (closes or {}).get(last[0]) or price
    now = now * price / base
    pos = round(sum(v < now for v in vals) / len(vals) * 100)
    lv = {k: _pctl(vals, q) for k, q in (("low", .3), ("mid", .5), ("high", .7))}
    per_unit = price / now                                           # 1 倍等於幾元（每股盈餘或每股淨值）
    return {"kind": "per" if use_pe else "pbr", "name": "本益比" if use_pe else "股價淨值比", "now": _r(now), "pos": pos,
            "tag": "cheap" if pos < 30 else "rich" if pos > 70 else "mid", "years": round(len(wk) / 52) or 1,
            "band": {k: _r(v) for k, v in lv.items()}, "price": {k: _r(v * per_unit) for k, v in lv.items()},
            "min": _r(vals[0]), "max": _r(vals[-1]), "loss_weeks": round((1 - len(pe_ok) / len(wk)) * 100),
            "series": [[w[0], _r(w[i])] for w in wk if w[i] and w[i] > 0], "date": last[0]}


def fill_days(px: list, ex: str, before: float):
    """px＝[(日期, 收盤)] 舊→新。除息日起第幾個交易日收盤 ≥ 除息前收盤；還沒＝0；中間有分割／減資（單日 > 11%）＝None"""
    prev = None
    n = 0
    for d, c in px:
        if d < ex:
            continue
        n += 1
        if prev and abs(c / prev - 1) > .11:
            return None
        if c >= before:
            return n
        prev = c
    return 0 if n else None


def dividend_years(div: list, res: list, px: list, today: str) -> dict | None:
    """股利表＋除權息結果＋收盤 → 每年（照除息日的年份）一列＋連續幾年配現金、平均殖利率、下一次除息"""
    before = {str(r.get("date"))[:10]: dd.num(r.get("before_price")) for r in res or []}
    ev = []
    for x in div or []:
        cash = (dd.num(x.get("CashEarningsDistribution")) or 0) + (dd.num(x.get("CashStatutorySurplus")) or 0)
        stock = (dd.num(x.get("StockEarningsDistribution")) or 0) + (dd.num(x.get("StockStatutorySurplus")) or 0)
        ex = str(x.get("CashExDividendTradingDate") or "")[:10] or str(x.get("StockExDividendTradingDate") or "")[:10]
        if len(ex) != 10 or (cash <= 0 and stock <= 0):
            continue
        b = before.get(ex)
        ev.append({"ex": ex, "cash": round(cash, 4), "stock": round(stock, 4), "yld": _r(cash / b * 100, 2) if b and cash else None,
                   "fill": fill_days(px, ex, b) if b and cash and ex <= today else None, "before": b})
    ev = sorted({e["ex"]: e for e in ev}.values(), key=lambda e: e["ex"])
    if not ev:
        return None
    nxt = next((e for e in ev if e["ex"] > today), None)
    past = [e for e in ev if e["ex"] <= today]
    by: dict = {}
    for e in past:
        y = by.setdefault(int(e["ex"][:4]), {"cash": 0.0, "stock": 0.0, "yld": 0.0, "n": 0, "fills": []})
        y["cash"] += e["cash"]
        y["stock"] += e["stock"]
        y["yld"] += e["yld"] or 0
        y["n"] += 1
        y["fills"].append(e["fill"])
    years = [{"y": y, "cash": round(v["cash"], 2), "stock": round(v["stock"], 2), "yld": _r(v["yld"], 2) or None, "n": v["n"],
              "fill": v["fills"][-1] if v["n"] == 1 else None} for y, v in sorted(by.items())]
    this = int(today[:4])
    streak, y = 0, this if by.get(this, {}).get("cash") else this - 1
    while by.get(y, {}).get("cash"):
        streak, y = streak + 1, y - 1
    ok = [e["fill"] for e in past if e["fill"] is not None]
    rec = [r["yld"] for r in years if r["y"] >= this - 5 and r["yld"]]
    return {"years": years[-10:], "streak": streak, "avg_yield": _r(sum(rec) / len(rec), 1) if rec else None, "avg_n": len(rec),
            "filled": sum(1 for f in ok if f), "fill_n": len(ok), "fill_med": sorted(f for f in ok if f)[len([f for f in ok if f]) // 2] if any(ok) else None,
            "last": past[-1] if past else None, "next": nxt, "events": past[-12:]}


_MOPS = "https://mops.twse.com.tw/mops/api"
_MOPS_HDR = {"Content-Type": "application/json", "Referer": "https://mops.twse.com.tw/mops/", "Origin": "https://mops.twse.com.tw",
             "Accept": "application/json, text/plain, */*", "User-Agent": dd._UA["User-Agent"]}


def _mops(api: str, body: dict):
    with httpx.Client(timeout=20.0, verify=False, headers=_MOPS_HDR) as c:
        j = c.post(f"{_MOPS}/{api}", json=body).json()
    return j.get("result") if j.get("code") == 200 else None


def _roc_slash(s) -> str | None:
    """'95/10/24' → '2006-10-24'"""
    m = re.fullmatch(r"\s*(\d{2,3})/(\d{1,2})/(\d{1,2})\s*", str(s or ""))
    return f"{int(m[1]) + 1911}-{int(m[2]):02d}-{int(m[3]):02d}" if m else None


def profile(sid: str, fresh: bool = False) -> dict | None:
    def go():
        r = _mops("t05st03", {"companyId": sid})
        if not r or not (r.get("companyName") or {}).get("value"):
            return None
        v = lambda k: str((r.get(k) or {}).get("value") or "").strip() or None      # noqa: E731
        web = v("internetAddress")
        if web and not re.match(r"https?://", web):
            web = "https://" + web
        return {"full": v("companyName"), "industry": v("industryCategory"), "business": v("mainBusiness"), "chairman": v("chairman"),
                "founded": _roc_slash(v("establishDate")), "listed": _roc_slash(v("listingDate")) or _roc_slash(v("publishDate")),
                "web": web, "old_name": v("beforeChangeName")}
    return cached(f"profile:{sid}", 30 * 86400, go, fresh)


def fund(sid: str, price: float | None, closes: dict | None, fresh: bool = False) -> dict:
    today = datetime.now(_TW).date()
    y5 = (today - timedelta(days=5 * 365 + 7)).isoformat()
    etf = dd.is_etf(sid)
    per = None if etf else cached(f"per:{sid}", 10 * H, lambda: compact_per(_fm("TaiwanStockPER", sid, y5)), fresh)

    def divs():
        st = f"{today.year - 10}-01-01"
        d = _fm("TaiwanStockDividend", sid, st)
        if d is None:
            return None
        r = _fm("TaiwanStockDividendResult", sid, st) or []
        ex = sorted(str(x.get("date"))[:10] for x in r)
        px = []
        if ex:
            rows = _fm("TaiwanStockPrice", sid, ex[max(0, len(ex) - 24)]) or []
            px = [(str(x["date"])[:10], float(x["close"])) for x in rows if dd.num(x.get("close"))]
        return dividend_years(d, r, px, today.isoformat()) or {"years": []}
    out = {"etf": etf, "band": valuation_band(per, price, closes), "dividend": cached(f"div:{sid}", 20 * H, divs, fresh),
           "profile": None if etf else profile(sid, fresh)}
    out["say"] = say_fund(out)
    return out


def say_fund(o: dict) -> str:
    b, dv, s = o.get("band"), o.get("dividend") or {}, []
    if b:
        word = {"cheap": "算便宜", "mid": "在中間", "rich": "偏貴"}[b["tag"]]
        s.append(f"跟自己過去 {b['years']:g} 年比，現在的價位{word}（{b['name']} {b['now']:g} 倍，比 {b['pos']}% 的時間貴）")
    if dv.get("years"):
        s.append(f"連續 {dv['streak']} 年{'以上' if dv['streak'] >= 10 else ''}配現金" + (f"，平均殖利率 {dv['avg_yield']:g}%" if dv.get("avg_yield") else "") if dv.get("streak") else "最近一年沒有配現金")
    return "；".join(s) + "。" if s else ""


# ── 💰 財務 ──────────────────────────────────────────────────────────────────

_INC = {"Revenue": "rev", "GrossProfit": "gp", "OperatingIncome": "op", "TotalNonoperatingIncomeAndExpense": "non", "PreTaxIncome": "pre",
        "EquityAttributableToOwnersOfParent": "ni", "IncomeAfterTaxes": "ni0", "IncomeAfterTax": "ni0", "EPS": "eps", "CostOfGoodsSold": "cogs"}
_BS = {"TotalAssets": "ta", "Liabilities": "tl", "EquityAttributableToOwnersOfParent": "eq", "Equity": "eq0", "CurrentAssets": "ca",
       "CurrentLiabilities": "cl", "Inventories": "inv", "CashAndCashEquivalents": "cash"}
_CF = {"CashFlowsFromOperatingActivities": "ocf", "NetCashInflowFromOperatingActivities": "ocf0", "PropertyAndPlantAndEquipment": "capex"}


def _pivot(rows, mp: dict) -> dict:
    by: dict = {}
    for x in rows or []:
        k, v, d = mp.get(x.get("type")), dd.num(x.get("value")), str(x.get("date") or "")[:10]
        if k and v is not None and len(d) == 10:
            by.setdefault(d, {})[k] = v
    return by


def quarters(inc_rows, bs_rows, cf_rows) -> list:
    """三張表 → 每季一列（舊→新，最多 9 季，億元）；現金流量表是今年累計，要減掉上一季"""
    inc, bs, cf = _pivot(inc_rows, _INC), _pivot(bs_rows, _BS), _pivot(cf_rows, _CF)
    ds = sorted(d for d, v in inc.items() if "eps" in v or "rev" in v)[-9:]
    e8 = lambda v: None if v is None else round(v / 1e8, 2)                  # noqa: E731
    out = []
    for d in ds:
        a, b = inc[d], bs.get(d, {})
        rev, q = a.get("rev"), (int(d[5:7]) - 1) // 3 + 1
        pct = lambda k: round(a[k] / rev * 100, 1) if rev and a.get(k) is not None else None      # noqa: E731,B023
        ni = a.get("ni", a.get("ni0"))
        row = {"q": f"{d[:4]}Q{q}", "eps": a.get("eps"), "rev": e8(rev), "gm": pct("gp"), "om": pct("op"),
               "nm": round(ni / rev * 100, 1) if rev and ni is not None else None, "op": e8(a.get("op")), "non": e8(a.get("non")),
               "pre": e8(a.get("pre")), "ni": e8(ni)}
        eq = b.get("eq", b.get("eq0"))
        row["eq"] = e8(eq)
        row["debt"] = round(b["tl"] / b["ta"] * 100, 1) if b.get("ta") and b.get("tl") is not None else None
        row["cur"] = round(b["ca"] / b["cl"] * 100) if b.get("cl") and b.get("ca") is not None else None
        row["cash"] = e8(b.get("cash"))
        row["inv_days"] = round(b["inv"] / a["cogs"] * 91) if b.get("inv") and a.get("cogs") and a["cogs"] > 0 else None
        c, p = cf.get(d, {}), {}
        if q > 1:
            pd_ = {2: "03-31", 3: "06-30", 4: "09-30"}[q]
            p = cf.get(f"{d[:4]}-{pd_}")
        ocf = c.get("ocf", c.get("ocf0"))
        if ocf is not None and p is not None:
            pocf, cap = p.get("ocf", p.get("ocf0", 0.0)), c.get("capex", 0.0) - p.get("capex", 0.0)
            row["ocf"], row["fcf"] = e8(ocf - pocf), e8(ocf - pocf + cap)       # 買設備在表上是負的
        out.append(row)
    return out


def health(qs: list, yoy3: float | None, financial: bool = False) -> list:
    """體檢表：[{k, st: good|mid|bad, v, why}]；沒資料的項目不列。門檻是常用標準，沒回測（PLAN-B238）"""
    out = []
    if not qs:
        return out
    q, ly = qs[-1], qs[-5] if len(qs) >= 5 else {}
    add = lambda k, st, v, why: out.append({"k": k, "st": st, "v": v, "why": why})          # noqa: E731
    pick = lambda v, g, m: "good" if v >= g else "mid" if v >= m else "bad"                  # noqa: E731
    last4 = qs[-4:]

    def s4(k):
        return sum(x[k] for x in last4) if len(last4) == 4 and all(x.get(k) is not None for x in last4) else None
    if yoy3 is not None and not financial:
        add("營收有沒有成長", pick(yoy3, 5, -5), f"近 3 個月比去年 {yoy3:+.1f}%", "賣得比去年多才有成長空間")
    if q.get("gm") is not None and ly.get("gm") is not None:
        x = round(q["gm"] - ly["gm"], 1)
        add("毛利率變好還是變差", pick(x, 1, -.999), f"{q['gm']:g}%，比去年同季 {x:+.1f} 個百分點", "往上＝東西賣得更有價值；往下＝削價或成本變高")
    if q.get("op") is not None and not financial:
        lo = ly.get("op")
        st = "bad" if q["op"] <= 0 else "mid" if lo is not None and q["op"] < lo else "good"
        add("本業有沒有賺錢", st, f"{q['q']} 本業{'賺' if q['op'] > 0 else '賠'} {abs(q['op']):,.1f} 億" + (f"（去年同季{'賺' if lo > 0 else '賠'} {abs(lo):,.1f} 億）" if lo is not None else ""), "本業＝真的賣東西賺的，不含業外")
    if q.get("pre") and q["pre"] > 0 and q.get("non") is not None and not financial:
        sh = round(q["non"] / q["pre"] * 100)
        st = "good" if sh < 30 else "mid" if sh <= 60 else "bad"
        add("賺的錢是不是靠業外", st, f"業外占 {max(sh, 0)}%" + ("（業外是賠的）" if sh < 0 else ""), "業外多半是一次性的（賣資產、匯率），下一季不一定有")
    ni4 = s4("ni")
    eqs = [x["eq"] for x in (qs[-1], ly) if x.get("eq")]
    if ni4 is not None and eqs and q.get("eq"):
        roe = round(ni4 / (sum(eqs) / len(eqs)) * 100, 1)
        add("用股東的錢賺得好不好", pick(roe, 15, 8), f"近四季股東權益報酬率 {roe:g}%", "15% 以上算優秀，低於 8% 算偏低")
    if financial and q.get("eps") is not None and ly.get("eps"):
        x = round((q["eps"] - ly["eps"]) / abs(ly["eps"]) * 100, 1)
        add("每股賺的有沒有變多", pick(x, 5, -5), f"最新一季 EPS {q['eps']:g} 元，比去年同季 {x:+.1f}%", "金融股看這個最直接")
    if q.get("debt") is not None and not financial:
        d = q["debt"]
        add("欠的錢多不多", "good" if d < 50 else "mid" if d <= 65 else "bad", f"負債占資產 {d:g}%", "越低越安全，超過 65% 要小心升息或景氣差")
    if q.get("cur") is not None and not financial:
        add("一年內要還的錢夠不夠", pick(q["cur"], 150, 100), f"短期資產是短期負債的 {q['cur'] / 100:.2f} 倍", "低於 1 倍＝手上能變現的不夠還短期債")
    o4, f4 = s4("ocf"), s4("fcf")
    if o4 is not None and f4 is not None and not financial:
        st = "bad" if o4 <= 0 else "good" if f4 > 0 else "mid"
        add("真的有現金進來嗎", st, f"近四季營業收進 {o4:,.0f} 億，扣掉買設備剩 {f4:,.0f} 億", "帳面賺錢但沒現金進來，要小心")
    if q.get("inv_days") and ly.get("inv_days") and not financial:
        x = round((q["inv_days"] / ly["inv_days"] - 1) * 100)
        add("東西有沒有賣不掉", "good" if x <= -15 else "bad" if x >= 15 else "mid", f"存貨要 {q['inv_days']} 天才賣完（去年同季 {ly['inv_days']} 天）", "天數變長＝貨堆著，可能要降價")
    return out


def say_fin(hs: list, qs: list) -> str:
    if not hs:
        return ""
    n = {s: sum(h["st"] == s for h in hs) for s in ("good", "mid", "bad")}
    s = f"{len(hs)} 項體檢：" + "、".join(f"{n[k]} 項{t}" for k, t in (("good", "好"), ("mid", "普通"), ("bad", "要注意")) if n[k]) + "。"
    bad = [h["k"] + "：" + h["v"] for h in hs if h["st"] == "bad"]
    good = [h["k"] + "：" + h["v"] for h in hs if h["st"] == "good"]
    if bad:
        s += f"最該注意的是{'獲利來源，' if '業外' in bad[0] else ''}{bad[0].split('：', 1)[1]}。"
    elif good:
        s += f"最好的是{good[0].split('：', 1)[1]}。"
    return s


def fin(sid: str, fresh: bool = False) -> dict:
    if dd.is_etf(sid):
        return {"etf": True}
    st = (datetime.now(_TW).date() - timedelta(days=930)).isoformat()

    def go():
        inc = _fm("TaiwanStockFinancialStatements", sid, st)
        if not inc:
            return None
        bs, cf = _fm("TaiwanStockBalanceSheet", sid, st), _fm("TaiwanStockCashFlowsStatement", sid, st)
        if bs is None or cf is None:
            _neg[f"fin-part:{sid}"] = time.time()
        q = quarters(inc, bs, cf)
        return {"qs": q, "financial": not any(x.get("type") == "OperatingIncome" for x in inc), "full": bs is not None and cf is not None} if q else None
    d = cached(f"fin:{sid}", 20 * H, go, fresh)
    if d and not d.get("full") and time.time() - _neg.get(f"fin-part:{sid}", 0) > dd.NEG_TTL:      # 上次少抓一張表 → 10 分鐘後再試
        d = cached(f"fin:{sid}", 0, go) or d
    if not d:
        return {"qs": [], "health": [], "say": ""}
    rh = dd.revenue_history(sid) or {}
    hs = health(d["qs"], rh.get("yoy3"), d["financial"])
    return {**d, "health": hs, "say": say_fin(hs, d["qs"])}


# ── 📰 新聞 ──────────────────────────────────────────────────────────────────

_CATS = [("盤勢", r"買賣超|三大法人|外資買|外資賣|投信買|投信賣|排行|盤中|盤後|收盤|開盤|台股|加權|大盤|漲停|跌停|權證|當沖|ETF|成交量|技術面|融資|籌碼|熱門股|類股|概念股|注意股|處置"),
         ("法人看法", r"目標價|評等|外資|投顧|券商|喊|上看|看好|看壞|升評|降評|大摩|小摩|高盛|美銀|花旗|瑞銀|摩根|里昂|麥格理|分析師"),
         ("營收財報", r"營收|EPS|獲利|財報|毛利|盈餘|虧損|轉盈|季報|年報|法說|配息|股利|除息|股東會|自結"),
         ("訂單產品", r"訂單|接單|大單|出貨|量產|產能|擴產|新廠|建廠|認證|客戶|供應鏈|代工|合作|簽約|報價|漲價|跌價|封裝|併購|收購|減產|停產|賣廠|轉型")]
_MOVE = r"盤中|漲逾|跌逾|漲近|跌近|重挫|反彈|強彈|大漲|大跌|抗跌|爆量|週跌|週漲|齊揚|失守|站上|股價"
_JUNK = r"爆料同學會|股價預測|熱門話題"                              # 網友貼文、自動產生的頁面
_UP = r"創高|新高|成長(?!.{0,4}(?:有限|趨緩|放緩))|強彈|齊揚|報捷|年增|月增|調升|上修|升評|優於預期|轉盈|接單|大單|擴產|漲停|大漲|飆|強攻|看好|上看|利多|受惠|回溫|搶手|旺|填息|買進|加碼|漲價|樂觀"
_DN = r"新低|砍|失守|隱憂|套牢|成長.{0,4}(?:有限|趨緩|放緩)|衰退|年減|月減|下滑|虧損|轉虧|調降|下修|降評|低於預期|跌停|大跌|重挫|崩|減產|停工|裁員|利空|開罰|罰款|訴訟|看淡|看壞|保守|疲弱|砍單|跌價|賣出|減碼|意外|火警|違約|處置|示警|逃"


def news_cat(title: str) -> str:
    if re.search(r"目標價|評等|升評|降評", title):
        return "法人看法"
    if not re.search(r"排行|買賣超|[買賣]超|三大法人|熱門股|權證|概念股", title):
        for c, p in (_CATS[2], _CATS[3], _CATS[1]):                # 公司本身的事先看，最後才歸盤勢
            if re.search(p, title):
                return c
    return "盤勢" if re.search(_CATS[0][1] + "|" + _MOVE, title) else "其他"


def news_tone(title: str) -> str | None:
    u, d = bool(re.search(_UP, title)), bool(re.search(_DN, title))
    return "up" if u and not d else "dn" if d and not u else None


def _grams(t: str) -> set:
    t = re.sub(r"[\W_]+", "", t)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def tidy_news(items: list, limit: int = 30) -> list:
    """新→舊排好；標題很像的合併成一則（more＝另外幾家也報）"""
    out: list = []
    for x in sorted(items, key=lambda i: i.get("ts") or i.get("date") or "", reverse=True):
        g = _grams(x["title"])
        dup = next((o for o in out if g and o["_g"] and len(g & o["_g"]) / len(g | o["_g"]) >= .55), None)
        if dup:
            dup["more"] += 1
            continue
        out.append({**x, "cat": news_cat(x["title"]), "tone": news_tone(x["title"]), "more": 0, "_g": g})
    return [{k: v for k, v in o.items() if k != "_g"} for o in out[:limit]]


def reaction(when: str, days: list, chg: dict) -> dict | None:
    """when＝'YYYY-MM-DD HH:MM'。13:30 前看當天、之後看下一個交易日；days＝交易日（舊→新）、chg＝{日期: 漲跌%}"""
    d, hm = when[:10], when[11:16] or "16:00"                       # 只有日期＝Google 的舊新聞，實際在那天 16:00～隔天 16:00 之間 → 下一個交易日
    day = next((x for x in days if (x == d and hm < "13:30") or x > d), None)
    return None if day is None or chg.get(day) is None else {"day": day, "pct": chg[day], "next": day != d}


def _google(sid: str, name: str) -> list:
    import xml.etree.ElementTree as ET
    cut = (datetime.now(_TW) - timedelta(days=30)).strftime("%Y-%m-%d")
    out, seen = [], set()
    with httpx.Client(timeout=12, headers={"User-Agent": "Mozilla/5.0"}, follow_redirects=True) as c:
        for q in ([f'"{name}" {sid} when:30d', f'"{name}" when:30d'] if name and name != sid else [f"{sid} when:30d"]):
            r = c.get("https://news.google.com/rss/search", params={"q": q, "hl": "zh-TW", "gl": "TW", "ceid": "TW:zh-Hant"})
            if not (r.is_success and r.text.strip().startswith("<")):
                continue
            for it in ET.fromstring(r.text).findall(".//item")[:60]:
                t, src = (it.findtext("title") or "").strip(), (it.findtext("source") or "").strip()
                if src and t.endswith(f" - {src}"):
                    t = t[: -len(src) - 3].strip()
                if not t or t in seen or (name not in t and sid not in t) or re.search(_JUNK, t):      # 標題沒提到這檔的不要
                    continue
                try:
                    u = parsedate_to_datetime(it.findtext("pubDate"))
                    ts = u.astimezone(_TW).strftime("%Y-%m-%d %H:%M")
                    if u.strftime("%H:%M:%S") in ("07:00:00", "08:00:00"):          # Google 舊新聞只給日期（美西 0 點＝台灣 16:00）
                        ts = ts[:10]
                except Exception:      # noqa: BLE001
                    continue
                if ts[:10] >= cut:
                    seen.add(t)
                    out.append({"title": t, "publisher": src or "Google 新聞", "link": (it.findtext("link") or "").strip(), "ts": ts})
            if len(out) >= 25:
                break
    return out


_ANN = [("營收", r"營收"), ("財報", r"財務報告|財報|自結|損益|董事會.*(財|通過)"), ("法說會", r"法人說明會|法說"), ("股利", r"股利|除權|除息|配發"),
        ("股價異常", r"注意交易|處置|異常|達公布"), ("買賣資產", r"取得|處分|不動產|設備|股權|有價證券"), ("澄清", r"澄清|說明媒體|報導"), ("人事", r"異動|辭任|新任|改派|發言人|主管"),
        ("增資發債", r"^(?!.*員工).*(增資|減資|公司債|私募|庫藏股|買回)")]


def parse_announce(result: dict | None, cut: str) -> list:
    """公開資訊觀測站 t05st01 → [{ts, title, cat, p:{enterDate, serialNumber, marketKind}}]，新→舊"""
    out = []
    for x in (result or {}).get("data") or []:
        d = _roc_slash(x[2]) if len(x) >= 6 else None
        if not d or d < cut:
            continue
        t = re.sub(r"\s+", " ", str(x[4])).strip()
        p = (x[5] or {}).get("parameters") or {}
        out.append({"ts": f"{d} {str(x[3])[:5]}", "title": t, "cat": next((c for c, r in _ANN if re.search(r, t)), "其他"),
                    "p": {k: str(p.get(k) or "") for k in ("enterDate", "serialNumber", "marketKind")}})
    return sorted(out, key=lambda i: i["ts"], reverse=True)


def announce(sid: str, fresh: bool = False) -> list | None:
    now = datetime.now(_TW)
    cut = (now - timedelta(days=90)).strftime("%Y-%m-%d")

    def go():
        yrs = {now.year, int(cut[:4])}
        got = [_mops("t05st01", {"companyId": sid, "year": str(y - 1911), "month": "all", "firstDay": "", "lastDay": ""}) for y in sorted(yrs)]
        if all(g is None for g in got):
            return None
        return sorted((a for g in got for a in parse_announce(g, cut)), key=lambda i: i["ts"], reverse=True)[:40]
    return cached(f"ann:{sid}", H, go, fresh)


def announce_text(sid: str, enter: str, serial: str, market: str) -> str | None:
    """重大訊息全文（點開才抓，抓過就存著）"""
    def go():
        r = _mops("t05st01_detail", {"companyId": sid, "enterDate": enter, "serialNumber": serial, "marketKind": market})
        best = ""

        def walk(o):
            nonlocal best
            if isinstance(o, str):
                best = o if len(o) > len(best) else best
            elif isinstance(o, dict):
                [walk(v) for v in o.values()]
            elif isinstance(o, list):
                [walk(v) for v in o]
        walk(r)
        best = re.sub(r"<[^>]+>", "", best).replace("\r", "").strip()
        return best[:6000] if len(best) > 20 else None
    return cached(f"annt:{sid}:{enter}:{serial}", 90 * 86400, go)


def news(sid: str, name: str, days: list, closes: list, fresh: bool = False) -> dict:
    """days／closes＝近 60 多個交易日（YYYY-MM-DD、收盤，舊→新）"""
    k = last_run(days)
    days, closes = days[k:], closes[k:]
    chg = day_changes(days, closes)

    def media():
        try:
            return _google(sid, name)
        except Exception as e:      # noqa: BLE001
            log.warning(f"[deep_more] news {sid}: {type(e).__name__} {e}")
            return None
    raw = _short(f"news:{sid}", 1200, media, fresh)
    items = tidy_news(raw or [])
    ann = announce(sid, fresh) if not dd.is_etf(sid) else []
    for x in items + (ann or []):
        x["re"] = reaction(x["ts"], days, chg)
    out = {"items": items, "ann": ann or [], "ann_ok": ann is not None, "media_ok": raw is not None,
           "days": days[-60:], "closes": [_r(c) for c in closes[-60:]]}
    out["say"] = say_news(out)
    return out


def say_news(o: dict) -> str:
    it, an = [x for x in o["items"] if x["cat"] != "盤勢"], o["ann"]
    s = []
    if o["items"]:
        u, d = sum(x["tone"] == "up" for x in it), sum(x["tone"] == "dn" for x in it)
        s.append(f"近 30 天有 {len(it)} 則講公司本身的新聞" + (f"，標題偏多 {u} 則、偏空 {d} 則" if u or d else ""))
    big = [x for x in it + an if x.get("re") and x["cat"] not in ("其他", "買賣資產", "人事")]      # 例行公告不要拿來解釋漲跌
    if big:
        b = max(big, key=lambda x: abs(x["re"]["pct"]))
        s.append(f"股價反應最大的一天是 {int(b['re']['day'][5:7])}/{int(b['re']['day'][8:])}（{b['re']['pct']:+.1f}%），那天前後的消息：{b['title'][:36]}{'…' if len(b['title']) > 36 else ''}")
    return "；".join(s) + "。" if s else ""


# ── 🔄 產業 ──────────────────────────────────────────────────────────────────

def ew_line(cl) -> "list":
    """同業等權重指數（起點 100）；單日漲跌 > 11%（除權、減資、分割）那天那檔不算。cl＝DataFrame(日期×股票)"""
    r = cl.pct_change(fill_method=None)
    r = r.where(r.abs() <= .11)
    return ((1 + r.mean(axis=1, skipna=True).fillna(0.0)).cumprod() * 100).tolist()


def above_ma20(cl) -> float | None:
    """收盤在 20 日均線上的比例（少於 20 天的不算）"""
    if len(cl) < 20:
        return None
    x = cl.ffill(limit=3)
    ma, last = x.iloc[-20:].mean(), x.iloc[-1]
    ok = last.notna() & (x.iloc[-20:].notna().sum() == 20)
    return round(float((last[ok] > ma[ok]).mean()), 4) if ok.any() else None


def peer_table(cl, me: str, meta: dict) -> list:
    """每檔：收盤、今天、5 日、20 日漲跌；meta＝{sid: {name, cap, per, yoy}}；照 20 日排"""
    out, n = [], len(cl)
    for s in cl.columns:
        v = cl[s]
        if n < 2 or v.iloc[-3:].isna().all():
            continue
        x = v.ffill()
        ret = lambda k: _r((x.iloc[-1] / x.iloc[-1 - k] - 1) * 100, 1) if n > k and x.iloc[-1 - k] == x.iloc[-1 - k] else None      # noqa: E731,B023
        out.append({"id": s, "close": _r(x.iloc[-1]), "d1": ret(1), "d5": ret(5), "d20": ret(20), "me": s == me, **meta.get(s, {})})
    out.sort(key=lambda r: (r["d20"] is None, -(r["d20"] or 0)))
    for i, r in enumerate(out):
        r["rk"] = i + 1
    return out


def sec(sid: str, mkt: str, fresh: bool = False) -> dict | None:
    import pandas as pd
    from chip_tracker_v2 import DB_PATH
    from sector.db import db as sector_db
    with sector_db() as s:
        m = s.execute("SELECT m.sector_id, COALESCE(x.sector_name, m.sector_id) nm FROM stock_sector_map m LEFT JOIN sector_master x USING(sector_id) "
                      "WHERE m.stock_id=? ORDER BY m.effective_date DESC LIMIT 1", (sid,)).fetchone()
        if not m:
            return None
        ids = [r[0] for r in s.execute("SELECT DISTINCT stock_id FROM stock_sector_map WHERE sector_id=?", (m["sector_id"],))]
        hist = [dict(r) for r in s.execute("SELECT observation_date d, relative_rank_5d r5, relative_rank_20d r20, above_ma20_ratio a20, breadth_up_ratio up, "
                                           "market_relative_20d mr20, return_ew_20d ret20 FROM sector_daily WHERE sector_id=? ORDER BY observation_date DESC LIMIT 60", (m["sector_id"],))][::-1]
        total = s.execute("SELECT COUNT(*) FROM sector_daily WHERE observation_date=?", (hist[-1]["d"],)).fetchone()[0] if hist else 0
    if sid not in ids:
        ids.append(sid)

    def prices():
        cut = (datetime.now(_TW) - timedelta(days=130)).strftime("%Y%m%d")
        c = sqlite3.connect(str(DB_PATH), timeout=10.0)
        try:
            q = ",".join("?" * len(ids))
            rows = c.execute(f"SELECT date, stock_id, close FROM price_daily WHERE date>=? AND close>0 AND stock_id IN ({q})", (cut, *ids)).fetchall()
        finally:
            c.close()
        if not rows:
            return None
        cl = pd.DataFrame(rows, columns=["d", "s", "c"])
        cl["d"] = cl["d"].astype(str).str.replace("-", "").str[:8]
        cl = cl.pivot_table(index="d", columns="s", values="c", aggfunc="last").sort_index()
        cl = cl[cl.notna().sum(axis=1) >= max(1, .5 * cl.notna().any().sum())]      # 只有幾檔有資料的日子（零星補抓）不算
        return cl.iloc[last_run(list(cl.index)):].iloc[-61:]
    cl = _short(f"sec:{m['sector_id']}", 900, prices, fresh)
    out = {"name": m["nm"], "sector_id": m["sector_id"], "total": total,
           "hist": [{"d": h["d"], "r20": h["r20"], "r5": h["r5"]} for h in hist],
           "now": {k: _r(hist[-1][k], 4) for k in ("a20", "up", "mr20", "ret20")} if hist else {}, "date": hist[-1]["d"] if hist else None}
    out["stale"] = bool(out["date"]) and _gap(out["date"], datetime.now(_TW).strftime("%Y%m%d")) > GAP       # 名次太舊就不寫進結論
    if cl is not None and sid in cl.columns and len(cl) >= 6:
        meta = _peer_meta(list(cl.columns))
        out["peers"] = peer_table(cl, sid, meta)
        ds = list(cl.index)
        me = cl[sid].ffill()
        b = me.dropna().iloc[0] if me.notna().any() else None
        lines = {"me": [_r(v / b * 100) if b and v == v else None for v in me], "peer": [_r(v) for v in ew_line(cl)]}
        try:
            from wave import data as WD
            ix = WD.load_idx("TWOII" if mkt == "tpex" else "TWII")
            mp = {str(d).replace("-", "")[:8]: float(c) for d, c in zip(ix["date"], ix["c"])}
            v = pd.Series([mp.get(d) for d in ds], dtype=float).ffill(limit=2)
            if v.notna().sum() >= .8 * len(v) and v.iloc[-1] == v.iloc[-1]:          # 指數資料停在舊的日子就不畫，免得變一條平線
                lines["mkt"] = [_r(x / v.dropna().iloc[0] * 100) if x == x else None for x in v]
        except Exception as e:      # noqa: BLE001
            log.info(f"[deep_more] 大盤線：{e}")
        out["now"]["a20"] = above_ma20(cl)                                         # 用最新收盤自己算，不等產業輪動更新
        out.update(days=[f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in ds], lines=lines, mkt_name="櫃買指數" if mkt == "tpex" else "加權指數")
    try:
        import linkage
        nm = _names()
        lk = (linkage.peers_of(sid) or {})
        ps = lk.get("peers") if isinstance(lk, dict) else lk
        out["link"] = [{"id": p.get("id"), "name": nm.get(p.get("id"), p.get("name") or p.get("id")), "corr": _r(p.get("corr"))} for p in (ps or [])[:8] if p.get("id")]
    except Exception:      # noqa: BLE001
        out["link"] = []
    out["say"] = say_sec(out)
    return out


def _names() -> dict:
    from yahoo_price import get_stock_list
    st = get_stock_list()
    return dict(zip(st["stock_id"], st["stock_name"]))


def _peer_meta(ids: list) -> dict:
    """股名、本益比、月營收年增、股數（算市值）：官方整包表（deep_data 的快取，不另外抓）"""
    nm, out = _names(), {}
    for s in ids:
        o = {"name": nm.get(s, s)}
        r, m = dd._row("pe", s, "twse")
        if r:
            pe = dd._pe_of(r, m)[0]
            o["per"] = pe if pe and pe > 0 else None
        r, _ = dd._row("rev", s, "twse")
        if r:
            o["yoy"] = dd._r1(dd.num(r.get("營業收入-去年同月增減(%)")))
        r, m = dd._row("co", s, "twse")
        if r:
            sh = dd.num(r.get("已發行普通股數或TDR原股發行股數") if m == "twse" else r.get("IssueShares"))
            o["sh"] = _r(sh / 1e8, 3) if sh else None
        out[s] = o
    return out


def say_sec(o: dict) -> str:
    s, h = [], [x for x in o.get("hist") or [] if x["r20"]]
    if h and o["total"] and not o.get("stale"):
        a, b = h[-1]["r20"], h[-6]["r20"] if len(h) >= 6 else None
        mv = "，比一週前前進 %d 名" % (b - a) if b and b - a >= 2 else "，比一週前退後 %d 名" % (a - b) if b and a - b >= 2 else ""
        s.append(f"{o['name']}近 20 天在 {o['total']} 個產業裡排第 {a}{mv}")
    ps = [p for p in o.get("peers") or [] if p["d20"] is not None]
    me = next((p for p in ps if p["me"]), None)
    if me and len(ps) >= 3:
        med = sorted(p["d20"] for p in ps)[len(ps) // 2]
        x = round(me["d20"] - med, 1)
        s.append(f"這檔 20 天 {me['d20']:+.1f}%，在 {len(ps)} 檔同業裡第 {me['rk']}，比一般同業{'強' if x >= 0 else '弱'} {abs(x):.1f} 個百分點")
    return "；".join(s) + "。" if s else ""
