"""暫時檢查（B178 部署後）：正式站大盤解析是不是新版"""
import httpx
B = "https://qiangni-tactics.fly.dev"
out = []
for u in ("/regime/", "/regime/static/wave.js?v=20261211b178", "/regime/static/apple.css?v=20261211b178"):
    try:
        r = httpx.get(B + u, timeout=60, follow_redirects=True)
        t = r.text
        out.append(f"{u} {r.status_code} len={len(t)} b178={'b178' in t} wv-list={'wv-list' in t} heroHtml={'function heroHtml' in t} ap-row={'.ap-row' in t}")
    except Exception as e:  # noqa: BLE001
        out.append(f"{u} err {e}")
open("scratch_probe/b178_out.txt", "w").write("\n".join(out))
print("\n".join(out))
