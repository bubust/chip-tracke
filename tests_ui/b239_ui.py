"""B239 兩檔對比可以選加權／櫃買：python tests_ui/b239_ui.py [網址] [截圖資料夾]"""
import asyncio
import re
import sys
from pathlib import Path

from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8789"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else None
fails = []


def ck(ok, msg):
    print("✓" if ok else "✗", msg)
    if not ok:
        fails.append(msg)


async def one(b, w, h):
    pg = await (await b.new_context(viewport={"width": w, "height": h}, color_scheme="dark")).new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    await pg.goto(URL, wait_until="domcontentloaded")

    async def ready(a, z):
        await pg.wait_for_function("([a,z]) => _cmp.a===a && _cmp.b===z && _cmp.panes.length===2", arg=[a, z], timeout=60000)
        await pg.wait_for_timeout(700)
        t = await pg.inner_text("#cmp-modal")
        ck(not re.search(r"undefined|NaN|載入失敗|沒有資料", t), f"{w} {a}/{z} 畫面正常")
        return t
    await pg.evaluate("openCompare('2597','')")
    t = await ready("2597", "TWII")
    ck("2597 是上市股票，自動帶加權指數" in t and "區間" in t and "個百分點" in t, f"{w} 上市自動帶加權")
    if OUT:
        OUT.mkdir(parents=True, exist_ok=True)
        await pg.screenshot(path=str(OUT / f"cmp_2597_{w}.png"))
    await pg.fill("#cmp-in-a", "6488")                                       # 換成上櫃的 → 大盤跟著換
    await pg.press("#cmp-in-a", "Enter")
    t = await ready("6488", "TWOII")
    ck("上櫃股票，自動帶櫃買指數" in t and " 億" in t, f"{w} 上櫃自動帶櫃買")
    if OUT:
        await pg.screenshot(path=str(OUT / f"cmp_6488_{w}.png"))
    await pg.click(".cmp-ix[data-s=TWII]")                                   # 手動選加權 → 換股票也不變
    await ready("6488", "TWII")
    ck(await pg.inner_text("#cmp-why") == "", f"{w} 手動選就不寫自動")
    await pg.click("button[data-iv='1wk'].cmp-iv")
    await ready("6488", "TWII")
    same = await pg.evaluate("() => { const [p,q]=_cmp.panes.map(x=>Object.keys(x.byTime).slice(-20)); return p.filter(k=>q.includes(k)).length }")
    ck(same >= 18, f"{w} 週 K 日期對得起來（最近 20 根有 {same} 根一樣）")
    await pg.click("button[data-iv='1d'].cmp-iv")
    await ready("6488", "TWII")
    await pg.click("#cmp-modal button[title='上下交換']")
    await ready("TWII", "6488")
    await pg.click(".cmp-ix[data-s=TWOII]")                                  # 大盤在上面 → 換上面那格
    await ready("TWOII", "6488")
    await pg.fill("#cmp-in-a", "2330")
    await pg.fill("#cmp-in-b", "2303")
    await pg.press("#cmp-in-b", "Enter")
    await ready("2330", "2303")                                              # 原本的兩檔對比照舊
    await pg.evaluate("closeCompare(); openIndexChart('otc','上櫃指數')")
    await pg.wait_for_function("() => document.querySelector('#chart-tv-container canvas')", timeout=40000)
    await pg.wait_for_timeout(900)
    t = await pg.inner_text("#chart-modal")
    ck("成交金額" in t and "無法取得" not in t, f"{w} 上櫃指數大圖")
    if OUT:
        await pg.screenshot(path=str(OUT / f"otc_{w}.png"))
    await pg.evaluate("openCompare(_chartStockId,'')")
    await ready("TWOII", "TWII")
    ck(not errs, f"{w} 沒有程式錯誤 {errs[:3]}")


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        rs = await asyncio.gather(one(b, 1440, 900), one(b, 390, 844), return_exceptions=True)
        for r in rs:
            if isinstance(r, Exception):
                ck(False, f"{type(r).__name__} {str(r)[:300]}")
        await b.close()
    print("全部通過" if not fails else f"{len(fails)} 項沒過")
    sys.exit(bool(fails))

asyncio.run(main())
