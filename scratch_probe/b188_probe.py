"""B188 暫時檢查：永豐 Shioaji 連得上嗎、抓得到哪些資料（只存市場資料，不存帳號、不印金鑰）"""
import json, os, resource, time, traceback
from datetime import date, timedelta
import shioaji as sj

out = {"version": sj.__version__, "steps": {}}
def rss():
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)   # MB（峰值）
def step(name, fn):
    t = time.time()
    try:
        r = fn()
        out["steps"][name] = {"ok": True, "sec": round(time.time() - t, 2), "res": r}
    except Exception as e:
        out["steps"][name] = {"ok": False, "sec": round(time.time() - t, 2), "err": f"{type(e).__name__}: {e}"[:400]}
def _clean(x):
    if type(x) in (int, float, bool) or x is None: return x
    if type(x) is str: return x
    if isinstance(x, dict): return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)): return [_clean(v) for v in x]
    return str(x)
def dump():
    json.dump(_clean(out), open("scratch_probe/b188.json", "w"), ensure_ascii=False, indent=1)

out["rss_start"] = rss()
api = sj.Shioaji(simulation=False)
def login():
    accs = api.login(api_key=os.environ["SJ_KEY"], secret_key=os.environ["SJ_SEC"], subscribe_trade=False)
    api.fetch_contracts(contract_download=True) if "contract_download" in str(__import__("inspect").signature(api.fetch_contracts)) else None
    return {"n_accounts": len(accs or []), "types": sorted({str(getattr(a, "account_type", "")) for a in (accs or [])})}
step("login", login)
out["rss_after_login"] = rss()
if not out["steps"]["login"]["ok"]:
    dump(); raise SystemExit(0)

step("usage_start", lambda: str(api.usage()))
tsmc = api.Contracts.Stocks["2330"]
txf = min([c for c in api.Contracts.Futures.TXF if c.code[-2:] not in ("R1", "R2")], key=lambda c: c.delivery_date)
out["txf"] = {"code": txf.code, "delivery": str(txf.delivery_date)}
step("n_contracts", lambda: {"stocks": sum(1 for x in api.Contracts.Stocks.TSE) + sum(1 for x in api.Contracts.Stocks.OTC)})

def snaps():
    s = api.snapshots([tsmc, txf])
    return [{k: getattr(x, k, None) for k in ("code", "ts", "close", "change_rate", "total_volume", "volume_ratio", "tick_type", "buy_price", "sell_price")} for x in s]
step("snapshots", snaps)

def ticks_day():
    d = None
    for back in range(0, 7):       # 今天沒有就往前找有資料的交易日
        dd = (date.today() - timedelta(days=back)).isoformat()
        t = api.ticks(contract=tsmc, date=dd)
        if len(t.ts):
            d = dd; break
    tt = list(t.tick_type)
    return {"date": d, "n": len(t.ts), "tick_type_counts": {str(k): tt.count(k) for k in sorted(set(tt))},
            "first": [t.ts[0], t.close[0], t.volume[0], t.tick_type[0]], "last": [t.ts[-1], t.close[-1], t.volume[-1], t.tick_type[-1]],
            "vol_out": sum(v for v, k in zip(t.volume, tt) if k == 1), "vol_in": sum(v for v, k in zip(t.volume, tt) if k == 2)}
step("ticks_2330", ticks_day)

def ticks_old():
    t = api.ticks(contract=tsmc, date="2024-01-02")
    return {"n": len(t.ts)}
step("ticks_2330_2024", ticks_old)

def kb(c, s, e):
    k = api.kbars(contract=c, start=s, end=e)
    return {"n": len(k.ts), "first": [k.ts[0], k.Close[0]] if len(k.ts) else None, "last": [k.ts[-1], k.Close[-1]] if len(k.ts) else None}
today = date.today().isoformat(); wk = (date.today() - timedelta(days=7)).isoformat()
step("kbars_txf_7d", lambda: kb(txf, wk, today))
step("kbars_2330_2019", lambda: kb(tsmc, "2019-01-02", "2019-01-04"))
step("kbars_txfR1_2021", lambda: kb(api.Contracts.Futures.TXF.TXFR1, "2021-01-04", "2021-01-05"))

def scan():
    r = api.scanners(scanner_type=sj.ScannerType.ChangePercentRank, count=5)
    return [{k: getattr(x, k, None) for k in ("code", "name", "close", "rank_value", "total_volume")} for x in r]
step("scanner_change_pct", scan)
step("punish", lambda: {"n": len(api.punish().code), "sample": list(api.punish().code)[:5]})
step("notice", lambda: {"n": len(api.notice().code)})
step("credit_2330", lambda: [x.dict() if hasattr(x, "dict") else str(x) for x in api.credit_enquires([tsmc])][:3])
step("short_src_2330", lambda: [x.dict() if hasattr(x, "dict") else str(x) for x in api.short_stock_sources([tsmc])][:3])
def dq():
    d = api.daily_quotes()
    return {"n": len(d.Code), "date": str(d.Date[0]) if len(d.Date) else None}
step("daily_quotes", dq)

# 即時：訂閱台指期近月 20 秒（夜盤時間）看推了幾筆
got = {"tick": 0, "bidask": 0, "sample": None}
@api.on_tick_fop_v1()
def _t(exchange, tick):
    got["tick"] += 1
    if got["sample"] is None:
        got["sample"] = {"dt": str(tick.datetime), "close": str(tick.close), "vol": tick.volume, "tick_type": tick.tick_type, "simtrade": tick.simtrade}
@api.on_bidask_fop_v1()
def _b(exchange, ba):
    got["bidask"] += 1
def live():
    api.subscribe(txf, quote_type=sj.constant.QuoteType.Tick, version=sj.constant.QuoteVersion.v1)
    api.subscribe(txf, quote_type=sj.constant.QuoteType.BidAsk, version=sj.constant.QuoteVersion.v1)
    time.sleep(20)
    return dict(got)
step("live_txf_20s", live)
step("usage_end", lambda: str(api.usage()))
out["rss_end"] = rss()
try:
    api.logout()
except Exception:
    pass
dump()
