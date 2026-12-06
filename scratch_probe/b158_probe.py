"""暫時：正式站大盤解析截圖＋存下頁面用到的 API 回應（B158 版面美化，本機重現用）"""
import json, os
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
B = "https://qiangni-tactics.fly.dev"
OUT = "scratch_probe/b158"
os.makedirs(OUT, exist_ok=True)
api = {}
def keep(r):
    u = urlparse(r.url)
    if u.path.startswith("/api/") or u.path.startswith("/regime/api/"):
        try:
            api[u.path + ("?" + u.query if u.query else "")] = r.json()
        except Exception:
            pass
with sync_playwright() as p:
    br = p.chromium.launch()
    for name, vp, scale in (("desk", {"width": 1480, "height": 1000}, 1), ("mob", {"width": 390, "height": 844}, 2)):
        for sym, tf in (("TX", "15m"), ("TWII", "1d")):
            ctx = br.new_context(viewport=vp, device_scale_factor=scale)
            ctx.add_init_script(f"localStorage.setItem('wv_sym','{sym}');localStorage.setItem('wv_tf','{tf}');")
            pg = ctx.new_page()
            pg.on("response", keep)
            pg.goto(B + "/regime/", wait_until="networkidle", timeout=120000)
            pg.wait_for_timeout(6000)
            pg.screenshot(path=f"{OUT}/{name}_{sym}.png", full_page=True)
            ctx.close()
    br.close()
json.dump(api, open(f"{OUT}/api.json", "w"), ensure_ascii=False)
print(len(api), list(api)[:40])
