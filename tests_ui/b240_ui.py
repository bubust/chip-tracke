"""B240 網站編排：今天首頁、選單、選股頁左右分欄（本機跑、不進 CI）
python tests_ui/b240_ui.py [http://127.0.0.1:8789] [截圖資料夾]   電腦 1440、手機 390、黑白底同時跑"""
import asyncio
import os
import re
import sys

from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8789"
OUT = sys.argv[2] if len(sys.argv) > 2 else None
HTML = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dashboard.html"), encoding="utf-8").read()
TABS = ["today", "watchlist", "regime", "preopen", "tape", "tail", "market", "link", "treasury", "mna", "cb", "screen", "disp", "warrant", "notes", "discuss", "sector", "relationship", "lab", "settings"]


async def run(b, w, h, theme):
    bad, errs = [], []

    def ck(name, ok, more=""):
        print(f"{'✅' if ok else '❌'} {w} {theme} {name} {more}")
        if not ok:
            bad.append(name)
    pg = await b.new_page(viewport={"width": w, "height": h}, locale="zh-TW")
    pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
    await pg.goto(URL + "/", wait_until="domcontentloaded", timeout=60000)
    await pg.wait_for_function("typeof switchTab==='function' && document.getElementById('td-steps')", timeout=30000)
    await pg.evaluate(f"document.documentElement.dataset.theme='{theme}'")
    ck("一打開就是今天", await pg.evaluate("document.querySelector('.tab.active').id") == "tab-today")
    await pg.wait_for_function("document.querySelector('.td-mk h2')", timeout=30000)
    ck("大盤有三格數字", await pg.locator(".td-3 > div").count() == 3)
    ck("四個時段最多亮一個", await pg.locator(".td-step").count() == 4 and await pg.locator(".td-step.on").count() <= 1)
    if OUT:
        await pg.screenshot(path=f"{OUT}/b240_{w}_{theme}_today.png")
    await pg.evaluate("switchTab('screen')")
    await pg.wait_for_selector("#scr-lab", state="attached", timeout=20000)
    n = await pg.evaluate("[...document.querySelectorAll('#screen-strat-bar .screen-strat-btn')].map(x=>x.dataset.s)")
    ck("策略按鈕一顆不少、沒有重複", len(n) == len(set(n)) and {x for x in n if not x.startswith("N_")} == set(re.findall(r'screen-strat-btn" data-s="(\w+)"', HTML)), len(n))
    keep = ["S1", "S1_SHORT", "S2", "S5", "S10", "S_FBD", "S_THUNDER", "S_XIANREN", "S_WARRANT_TOP", "S_RS_STRONG", "S_RS_WEAK", "S_GAP_UP", "S_GAP_DN"]
    ck("用戶指定的第一排和力道選股不用展開就看得到", await pg.evaluate(f"{keep}.every(k=>{{const e=document.querySelector(`[data-s=\"${{k}}\"].screen-strat-btn`);return e&&!e.closest('details')}})"))
    await pg.evaluate("viewStrategy('S10')")
    await pg.wait_for_timeout(300)
    if w > 1000:
        a, c = await pg.locator(".scr-bar-card").bounding_box(), await pg.locator(".scr-main").bounding_box()
        ck("股票在策略右邊、同一個高度", c["x"] > a["x"] + a["width"] and abs(a["y"] - c["y"]) < 4)
    if OUT:
        await pg.screenshot(path=f"{OUT}/b240_{w}_{theme}_screen.png")
    wide = []
    for t in TABS:
        await pg.evaluate(f"switchTab('{t}')")
        await pg.wait_for_timeout(250)
        if await pg.evaluate("document.documentElement.scrollWidth - innerWidth") > 1:
            wide.append(t)
    ck("每一頁都打得開、沒有左右超出", not wide, wide)
    if w < 700:
        ck("手機底部八格、設定在右上角", await pg.locator(".ap-tbtn").count() == 8 and await pg.locator("#hd-gear").is_visible())
    ck("沒有程式錯誤", not errs, errs[:3])
    await pg.close()
    return bad


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        r = await asyncio.gather(run(b, 1440, 900, "light"), run(b, 390, 844, "light"), run(b, 1440, 900, "dark"), run(b, 390, 844, "dark"))
        await b.close()
    n = sum(map(len, r))
    print("全部通過" if not n else f"{n} 項沒過")
    sys.exit(1 if n else 0)

asyncio.run(main())
