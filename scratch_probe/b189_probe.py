"""B189 暫時檢查：sj_client 實際連永豐（台指期 TXFR1、加權 TSE001、櫃買 OTC101、2330）跟期交所／證交所比"""
import json, os, sys, time
sys.path.insert(0, os.getcwd())
import sj_client as SJ
from wave import futdata as FD
out = {}
SJ.start()
for _ in range(120):
    if SJ._ST["state"] in ("ok", "fail"):
        break
    time.sleep(1)
out["status_login"] = SJ.status()
api = SJ.get()
if api:
    try:
        out["idx_tse"] = [(c.code, c.name) for c in list(api.Contracts.Indexs.TSE)[:8]]
        out["idx_otc"] = [(c.code, c.name) for c in list(api.Contracts.Indexs.OTC)[:5]]
    except Exception as e:
        out["idx_err"] = repr(e)
    out["picked"] = {k: str(getattr(SJ.contract(api, k), "code", None)) for k in ("TX", "TWII", "OTC", "2330")}
for i in range(3):
    row = {"t": time.strftime("%H:%M:%S", time.gmtime(time.time() + 28800))}
    if api:
        sn = SJ.snapshots(["TX", "TWII", "OTC", "2330"], api)
        row["sj"] = {k: {x: v.get(x) for x in ("price", "ref", "chg", "pct", "high", "low", "vol", "ts")} for k, v in sn.items()}
        row["sj_age"] = {k: round(time.time() - v["ts"], 1) if v.get("ts") else None for k, v in sn.items()}
    try:
        tq = FD.fetch_taifex_quote()
        row["taifex"] = {k: tq.get(k) for k in ("price", "ref", "ts", "month")}
    except Exception as e:
        row["taifex"] = str(e)
    try:
        row["fresh_TX"] = {k: v for k, v in FD.fresh_quote("TX").items() if k in ("price", "ref", "src", "stale_quote", "ts")}
    except Exception as e:
        row["fresh_TX"] = str(e)
    out.setdefault("rows", []).append(row)
    time.sleep(10)
out["status_end"] = SJ.status()
try:
    api.logout()
except Exception:
    pass
json.dump(out, open("scratch_probe/b189.json", "w"), ensure_ascii=False, indent=1, default=str)
