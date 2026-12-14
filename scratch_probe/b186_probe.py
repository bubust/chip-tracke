"""暫時檢查（B186 部署後）：正式站大盤解析的力道分析、觀察清單等幅測距、稍強選股能不能讀到加權（只印公開的行情數字）"""
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
out = []
for sym in ("TWII", "TX"):
    try:
        s = httpx.get(B + "/api/wave/snapshot", params={"sym": sym, "force": 1}, timeout=300).json()
        f = s.get("force") or {}
        lg = f.get("legs") or []
        out.append(f"{sym} force asof={f.get('asof')} legs={len(lg)} last={json.dumps(lg[-1] if lg else None, ensure_ascii=False)}")
        out.append(f"{sym} setup={json.dumps(f.get('setup'), ensure_ascii=False)} neck={json.dumps(f.get('neck'), ensure_ascii=False)}")
    except Exception as e:      # noqa: BLE001
        out.append(f"{sym} ERR {e!r}"[:300])
try:
    lv = httpx.get(B + "/api/levels", params={"ids": "2330,2317"}, timeout=300).json()
    for k, v in (lv or {}).items():
        out.append(f"levels {k} target={v.get('target')} neck={json.dumps(v.get('neck'), ensure_ascii=False)} err={v.get('error')}")
except Exception as e:      # noqa: BLE001
    out.append(f"levels ERR {e!r}"[:300])
for sid in ("2330", "2317", "2454"):
    try:
        r = httpx.get(B + "/api/backtest/fbd", params={"stock_id": sid, "strategy": "S_RS_STRONG"}, timeout=300)
        j = r.json()
        if isinstance(j, dict):
            brief = {k: (v if not isinstance(v, (list, dict)) else f"{type(v).__name__}[{len(v)}]") for k, v in list(j.items())[:14]}
            out.append(f"bt S_RS_STRONG {sid} status={r.status_code} {json.dumps(brief, ensure_ascii=False)[:600]}")
        else:
            out.append(f"bt {sid} status={r.status_code} {str(j)[:200]}")
    except Exception as e:      # noqa: BLE001
        out.append(f"bt {sid} ERR {e!r}"[:300])
open("scratch_probe/b186_out.txt", "w").write("\n".join(out))
print("\n".join(out))
