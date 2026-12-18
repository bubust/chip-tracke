import json, httpx
B = "https://qiangni-tactics.fly.dev"
out = {}
with httpx.Client(timeout=60) as c:
    for name, path in [("test_status", "/api/params/strategies/test/status"), ("screen_results", "/api/screen/results"), ("screen_status", "/api/screen/status"), ("params", "/api/params/strategies")]:
        try:
            r = c.get(B + path); j = r.json()
            if name == "screen_results":
                res = j.get("results", j) if isinstance(j, dict) else j
                j = {"keys": {k: (len(v) if isinstance(v, list) else v) for k, v in (res.items() if isinstance(res, dict) else [])},
                     "meta": {k: v for k, v in j.items() if k != "results"} if isinstance(j, dict) else None}
            if name == "params":
                j = {k: {"saved": v.get("params") if isinstance(v, dict) else None} for k, v in (j.items() if isinstance(j, dict) else [])}
            out[name] = {"code": r.status_code, "body": j}
        except Exception as e:
            out[name] = {"err": repr(e)}
json.dump(out, open("scratch_probe/b213_snap.json", "w"), ensure_ascii=False, indent=1, default=str)
