"""B189 暫時檢查：實際訂閱逐筆（股票＋台指期）、tape_live._fetch_sj 的格式、記憶體、流量"""
import json, os, sys, time
sys.path.insert(0, os.getcwd())
import sj_client as SJ
out = {}
SJ.start()
for _ in range(120):
    if SJ._ST["state"] in ("ok", "fail"):
        break
    time.sleep(1)
api = SJ.get()
out["login"] = SJ.status()
if api:
    import tape_live as TL
    codes = ["2330", "2317", "2454", "3008", "0050"]
    subs = SJ.subscribe_ticks(codes, api)
    out["subs"] = sorted(subs)
    items, miss = TL._fetch_sj(codes, stream=True)
    out["items"] = items
    out["miss"] = miss
    out["parsed"] = [TL.parse_item(x) for x in items[:2]]
    got = {"n": 0, "sample": None}
    import shioaji as sj
    def fop(*a):
        t = a[-1]
        got["n"] += 1
        if got["sample"] is None:
            got["sample"] = {"code": t.code, "dt": str(t.datetime), "close": float(t.close), "vol": t.volume, "tt": t.tick_type}
    api.set_on_tick_fop_v1_callback(fop)
    api.subscribe(SJ.contract(api, "TX"), quote_type=sj.constant.QuoteType.Tick, version=sj.constant.QuoteVersion.v1)
    time.sleep(15)
    out["tx_ticks_15s"] = got
    many = [c.code for c in list(api.Contracts.Stocks.TSE)[:200] if c.code.isdigit() and len(c.code) == 4]
    t0 = time.time(); subs2 = SJ.subscribe_ticks(many, api); out["subscribe_many"] = {"n": len(subs2), "sec": round(time.time() - t0, 1)}
out["end"] = SJ.status()
try:
    api.logout()
except Exception:
    pass
json.dump(out, open("scratch_probe/b189b.json", "w"), ensure_ascii=False, indent=1, default=str)
