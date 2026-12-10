"""暫時檢查（B170～B172 部署後）：正式站 gzip、K 線智慧看盤拿真的股票跑"""
import json
import httpx
B = "https://qiangni-tactics.fly.dev"
out = []
r = httpx.get(B + "/", headers={"Accept-Encoding": "gzip"}, timeout=60)
out.append(f"首頁 content-encoding={r.headers.get('content-encoding')} 傳輸大小≈{r.headers.get('content-length') or len(r.content)}")
for sid in ("2330", "2317", "2454", "3481", "2603", "6199"):
    try:
        bars = httpx.get(f"{B}/api/stock/{sid}/ohlcv", params={"interval": "1d"}, timeout=60).json()
        body = {"interval": "1d", "bars": [{"o": b["open"], "h": b["high"], "l": b["low"], "c": b["close"], "v": b["volume"]} for b in bars]}
        s = httpx.post(B + "/api/smart/analyze", json=body, timeout=60).json()
        out.append(f"{sid}：{len(bars)} 根；{s.get('summary')}；缺口 {len(s.get('gaps') or [])} 個（未補 {sum(1 for g in s.get('gaps') or [] if g['fill'] is None)}）；假突破／假跌破 {len(s.get('events') or [])}")
    except Exception as e:  # noqa: BLE001
        out.append(f"{sid}：失敗 {e}")
open("scratch_probe/b172_out.txt", "w").write("\n".join(out))
print("\n".join(out))
