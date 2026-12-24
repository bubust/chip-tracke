"""B238 深度分析「基本／財務／新聞／產業」：python tests_ui/b238_ui.py [網址] [截圖資料夾]
每檔股票開一個分頁同時跑；看：畫面沒有 undefined／NaN、沒有程式錯誤、不會左右捲、資料真的有進來"""
import asyncio
import re
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8789"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else None
TABS = {"fund": "基本", "fin": "財務", "news": "新聞", "sec": "產業"}
CASES = [("3481", "群創", 1440, "dark"), ("2330", "台積電", 1440, "light"), ("2891", "中信金", 1440, "dark"), ("6488", "環球晶", 1440, "dark"),
         ("0050", "元大台灣50", 1440, "dark"), ("3481", "群創", 390, "dark")]
MUST = {("3481", "fund"): ["便宜", "每年配多少現金", "公司在做什麼"], ("3481", "fin"): ["項體檢", "本業賺的，還是業外", "真的收到現金"], ("3481", "news"): ["媒體新聞", "公司自己公告的"],
        ("3481", "sec"): ["同業排行", "一起比"], ("2330", "fund"): ["本益比走勢"], ("2891", "fin"): ["每股賺的有沒有變多"], ("0050", "fund"): ["每年配多少現金"], ("0050", "fin"): ["ETF 沒有財報"]}
fails = []


def ck(ok, msg):
    if not ok:
        fails.append(msg)
        print("✗", msg)


async def one(b, sid, name, w, scheme):
    who = f"{sid}@{w}{scheme[0]}"
    ctx = await b.new_context(viewport={"width": w, "height": 900 if w > 500 else 844}, color_scheme=scheme)
    pg = await ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    await pg.goto(URL, wait_until="domcontentloaded")
    await pg.evaluate(f"localStorage.setItem('theme','{scheme}'); document.documentElement.dataset.theme='{scheme}'")
    await pg.evaluate("([s,n]) => openDeepPanel(s,n)", [sid, name])
    await pg.wait_for_function("() => _dpData && _dpData.stock_id === _dpSid", timeout=60000)
    for t, tn in TABS.items():
        t0 = time.time()
        await pg.evaluate("t => dpTab(t)", t)
        try:
            await pg.wait_for_function("() => !document.querySelector('#dp-body').innerText.includes('更多資料載入中')", timeout=40000)
        except Exception:      # noqa: BLE001
            ck(False, f"{who} {tn}：40 秒還沒載完")
        tx = await pg.inner_text("#dp-body")
        print(f"{who} {tn} {time.time() - t0:.1f}s：{tx[:90]!r}")
        ck(not re.search(r"undefined|NaN|\[object|null|畫面產生失敗|這次沒抓到（", tx), f"{who} {tn}：畫面有怪字")
        for m in MUST.get((sid, t), []):
            ck(m in tx, f"{who} {tn}：沒看到「{m}」")
        ov = await pg.evaluate("() => { const b = document.querySelector('#dp-body'); return b.scrollWidth - b.clientWidth }")
        ck(ov <= 1, f"{who} {tn}：左右多出 {ov}px")
        if OUT:
            OUT.mkdir(parents=True, exist_ok=True)
            h = await pg.evaluate("() => document.querySelector('#dp-body').scrollHeight")
            z = 1.22 if w >= 900 else 1
            await pg.set_viewport_size({"width": w, "height": int(min(4200, h * z + 260))})
            await pg.wait_for_timeout(150)
            await pg.screenshot(path=str(OUT / f"{sid}_{w}_{t}.png"))
            await pg.set_viewport_size({"width": w, "height": 900 if w > 500 else 844})
    if sid == "3481" and w > 500:                                          # 點得動：公告全文、分類、排序、換股
        await pg.evaluate("dpTab('news')")
        await pg.click("#dp-body details.dm-n summary")
        await pg.wait_for_function("() => { const p = document.querySelector('#dp-body details[open].dm-n pre'); return p && p.textContent.length > 60 }", timeout=25000)
        await pg.click("#dp-body .dm-chips button:last-child")
        ck(await pg.inner_text("#dp-body .dm-chips button.on") != "", "新聞分類點不動")
        await pg.evaluate("dpTab('sec')")
        await pg.click("#dp-body .dm-chips button:nth-child(2)")
        await pg.click("#dp-body .dm-pick")
        await pg.wait_for_function("() => _dpSid !== '3481' && _dpData && _dpData.stock_id === _dpSid", timeout=60000)
        ck(await pg.evaluate("() => _dpTab") == "sec", "點同業後沒有留在產業頁")
    ck(not errs, f"{who} 程式錯誤：{errs[:3]}")
    await ctx.close()


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        sem = asyncio.Semaphore(3)

        async def run(c):
            async with sem:
                try:
                    await one(b, *c)
                except Exception as e:      # noqa: BLE001
                    ck(False, f"{c[0]}@{c[2]}：{type(e).__name__} {str(e)[:200]}")
        await asyncio.gather(*(run(c) for c in CASES))
        await b.close()
    print("全部通過" if not fails else f"{len(fails)} 項沒過")
    sys.exit(bool(fails))

asyncio.run(main())
