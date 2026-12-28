"""B254 波浪教學頁（playwright，不用開伺服器）：python tests_ui/b254_ui.py 快照.json 截圖資料夾
標題旁的按鈕 → 蓋滿整頁打開 → 裡面能操作 → 按「回大盤解析」或 Esc 回來；手機 390、375／電腦 1440、白底／黑底"""
import asyncio
import json
import re
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
SNAP, OUT = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2])
fails = []


async def one(b, w, h, theme):
    ctx = await b.new_context(viewport={"width": w, "height": h})
    await ctx.add_init_script(f"localStorage.setItem('site_theme','{theme}')")
    pg = await ctx.new_page()
    errs, asked, bad = [], [], []
    pg.on("pageerror", lambda e: errs.append(str(e)))

    async def route(r):
        p = re.sub(r"\?.*", "", r.request.url.split("//", 1)[1].split("/", 1)[1])
        asked.append(p)
        if p.startswith("api/wave/snapshot"):
            return await r.fulfill(json=SNAP)
        if p.startswith("api/") or p.startswith("regime/api"):
            return await r.fulfill(json={"ok": False})
        f = ROOT / "regime-frontend" / ("index.html" if p == "regime" else p.replace("regime/static/", ""))
        f = f if f.is_file() else ROOT / p
        return await r.fulfill(path=str(f)) if f.is_file() else await r.fulfill(status=404, body="")
    await pg.route("http://t.local/**", route)
    await pg.goto("http://t.local/regime#wave")
    await pg.wait_for_timeout(1200)
    ck = lambda ok, t: None if ok else bad.append(t)                                              # noqa: E731
    ck(not any("wave-school" in a for a in asked), "還沒點就載入了")
    ck(not await pg.evaluate("document.documentElement.scrollWidth > innerWidth + 1"), "大盤解析橫向捲動")
    await pg.screenshot(path=str(OUT / f"top_{w}_{theme}.png"))
    btn = pg.locator("#wv-school-btn")
    box = await btn.bounding_box()
    ck(box["height"] >= 30, f"按鈕太小 {box}")
    await pg.evaluate("window.scrollTo(0, 500)")
    await pg.wait_for_timeout(300)
    await pg.screenshot(path=str(OUT / f"stuck_{w}_{theme}.png"))
    ck(await btn.is_visible() == (w > 640), "往下捲之後按鈕該不該在")
    if w <= 640:                                                                                  # 手機往下捲時收起來，讓位給價格；回最上面再點
        await pg.evaluate("window.scrollTo(0, 0)")
        await btn.wait_for(state="visible")
    t, x = await pg.locator(".wv-title").bounding_box(), await btn.bounding_box()
    ck(x["x"] - t["x"] - t["width"] >= 6 and abs(x["y"] + x["height"] / 2 - t["y"] - t["height"] / 2) < 8, "按鈕跟標題沒排好")
    y0 = await pg.evaluate("scrollY")
    await btn.click()
    fr = pg.frame_locator("#wv-school iframe")
    await fr.locator("h1").wait_for(timeout=8000)
    ck(await fr.locator("h1").text_content() == "小鴨數浪學堂", "標題不對")
    ck(await fr.locator("html").get_attribute("data-theme") == theme, "白底黑底沒跟著")
    f = next(x for x in pg.frames if "wave-school" in x.url)
    ck(not await f.evaluate("document.documentElement.scrollWidth > innerWidth + 1"), "教學頁橫向捲動")
    n0 = await fr.locator("#sn").text_content()
    await fr.locator("#nx").click()
    ck(await fr.locator("#sn").text_content() != n0, "下一步沒反應")
    await pg.wait_for_timeout(500)
    await pg.screenshot(path=str(OUT / f"school_{w}_{theme}.png"))
    # B268 拿真的大盤數一次：每一步只畫到那一根，跑到一半不可以先露出後面的 K 棒、號碼、結論
    see = """() => ({n: document.querySelectorAll('#wk path[stroke-width="1.4"]').length, h: wh.textContent, go: wx.textContent,
              t: [...document.querySelectorAll('#wk g text')].map(e => e.textContent).join('')})"""
    await f.evaluate("document.documentElement.style.scrollBehavior = 'auto'; walk.scrollIntoView()")
    size = await f.evaluate("wx.getBoundingClientRect().bottom - walk.getBoundingClientRect().top")
    ck(w != 390 or size <= 844, f"手機一個畫面裝不下教學 {size}")
    for want in (((7, "起點"), (13, "起點1"), (15, "起點12"), (23, "起點123"), (25, "起點1234"), (36, "起點12345"), (57, "起點12345ABC")),
                 ((9, "起點12"), (14, "起點123"), (16, "起點123"), (29, "起點123"))):
        for k, (n, t) in enumerate(want):
            if not k and len(want) == 4:                                                          # 剛切到「數錯的一次」：跑完才寫第幾步、認錯線
                ck(await f.evaluate("w1.textContent + w2.textContent") == "K 棒在跑等一下" and (await f.evaluate(see))["n"] < n, "剛切過去就先講了")
            if k:
                old = await f.evaluate(see)
                await fr.locator("#wx").click()
                await pg.wait_for_timeout(160)
                mid = await f.evaluate(see)
                ck(mid["h"] == old["h"] and old["n"] <= mid["n"] < n and mid["t"] == old["t"], f"跑到一半先露出後面 {old} {mid}")
            if (await f.evaluate(see))["n"] != n:
                await fr.locator("#wx").click()                                                   # 跑的時候再按＝直接到這一步的終點
            got = await f.evaluate(see)
            ck(await f.evaluate("w1.textContent") != "K 棒在跑", "跑完了還寫在跑")
            ck((got["n"], got["t"]) == (n, t), f"第 {k + 1} 步畫錯 {got} 應該是 {n} {t}")
        ck(got["go"] == ("看數錯的一次" if len(want) == 7 else "那到底準不準？"), f"最後一步的按鈕 {got}")
        await pg.screenshot(path=str(OUT / f"walk{len(want)}_{w}_{theme}.png"))
        await fr.locator("#wx").click()
    await pg.wait_for_timeout(900)
    ck(abs(await f.evaluate("document.getElementById('true').getBoundingClientRect().top")) < 80, "沒有接到準不準")
    await f.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    await pg.wait_for_timeout(400)
    ck(await f.evaluate("[...document.querySelectorAll('svg[id]')].every(s => s.childElementCount && s.getBoundingClientRect().width > 100)"), "點開後有圖沒畫出來")
    ck(not await f.evaluate("document.documentElement.scrollWidth > innerWidth + 1"), "點開後橫向捲動")
    await pg.locator("#wv-school-x").click()
    ck(await pg.locator("#wv-school").is_hidden() and await pg.evaluate("scrollY") == y0, "回來的位置跑掉")
    await btn.click()
    ck(await fr.locator("#sn").text_content() != n0, "再打開沒記住進度")
    await pg.keyboard.press("Escape")
    ck(await pg.locator("#wv-school").is_hidden(), "Esc 沒關")
    wb = pg.locator("#wv-watch-btn")                                                              # B267 看盤圖按鈕：緊跟在波浪教學右邊
    x, z = await btn.bounding_box(), await wb.bounding_box()
    ck(z and abs(z["y"] - x["y"]) < 3 and 0 < z["x"] - x["x"] - x["width"] < 30 and await wb.text_content() == "看盤圖", f"看盤圖按鈕沒跟在波浪教學旁邊 {x} {z}")
    await wb.click()
    fr = pg.frame_locator("#wv-watch iframe")
    await fr.locator("#nav").wait_for(timeout=15000)                                              # 第一次打開＝看圖教學
    ck("先看圖" in await fr.locator("#head").inner_text(), "第一次打開沒有教學")
    await pg.screenshot(path=str(OUT / f"watch_{w}_{theme}.png"))
    await pg.locator("#wv-watch-x").click()
    ck(await pg.locator("#wv-watch").is_hidden() and await pg.evaluate("document.activeElement.id") == "wv-watch-btn", "看盤圖關掉沒回到按鈕")
    bad += [f"JS 錯誤 {e}" for e in errs if "Lightweight" not in e]
    print(("PASS " if not bad else "FAIL ") + f"{w} {theme}", bad or "", flush=True)
    fails.extend(bad)
    await ctx.close()


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        await asyncio.gather(one(b, 390, 844, "light"), one(b, 1440, 900, "dark"))
        await asyncio.gather(one(b, 375, 667, "dark"), one(b, 1440, 900, "light"))
        await b.close()
    print("全部通過" if not fails else f"{len(fails)} 項沒過")
    sys.exit(1 if fails else 0)

asyncio.run(main())
