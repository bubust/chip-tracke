"""暫時（B182，第 2 次：加密後 commit） 整理觀察清單）：打開正式站，記下頁面用到的 GET /api 資料，備註類欄位換成同長度的假字（repo 是公開的，不存私人筆記），只放成 1 天就刪的 artifact"""
import asyncio
import json
import os
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

B = "https://qiangni-tactics.fly.dev"
SENS = {"memo", "note"}
os.makedirs("scratch_probe/out", exist_ok=True)


def anon(x, key=""):
    if isinstance(x, dict):
        return {k: anon(v, k) for k, v in x.items()}
    if isinstance(x, list):
        return [anon(v, key) for v in x]
    if key in SENS and isinstance(x, str) and x:
        return ("備註" * 100)[:len(x)]
    return x


async def main():
    rec, order = {}, []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={"width": 390, "height": 844})

        async def on_resp(r):
            u = urlsplit(r.url)
            if "/api/" not in u.path or r.request.method != "GET":
                return
            try:
                j = await r.json()
            except Exception:  # noqa: BLE001
                return
            k = u.path + ("?" + u.query if u.query else "")
            if "/api/watchlist" in u.path:
                j = anon(j)
            rec[k] = j
            order.append(k)
        pg.on("response", lambda r: asyncio.ensure_future(on_resp(r)))
        await pg.goto(B + "/", wait_until="domcontentloaded", timeout=120000)
        await pg.wait_for_timeout(25000)
        n = await pg.evaluate("() => document.querySelectorAll('#wl-table-wrap tr, #wl-table-wrap .wl-card').length")
        h = await pg.evaluate("() => document.getElementById('tab-watchlist').scrollHeight")
        await b.close()
    json.dump(rec, open("scratch_probe/out/api.json", "w"), ensure_ascii=False)
    s = [f"rows={n} watchlist_height_phone={h}", f"{len(rec)} 個 API"] + [f"{k[:120]} {len(json.dumps(rec[k], ensure_ascii=False))}" for k in rec]
    open("scratch_probe/out/summary.txt", "w").write("\n".join(s))
    print("\n".join(s))

asyncio.run(main())
