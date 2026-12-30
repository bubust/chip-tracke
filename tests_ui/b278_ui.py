"""B278 選股表點「產業」→ 同產業的全部股票：一句結論、排序、K 線蓋在上面關掉會回來、手機放得下（本機跑、不進 CI）
python tests_ui/b278_ui.py [http://127.0.0.1:8789] [截圖資料夾]   前半段用固定的假資料，最後一段用網站真的資料"""
import asyncio
import sys
from urllib.parse import unquote

from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8789"
OUT = sys.argv[2] if len(sys.argv) > 2 else None
D = "20261230"


def pick(i, n, c, p, v):
    return dict(stock_id=i, name=n, close=c, change_pct=p, volume=v, last_date=D, bb_score=8.8, q=dict(hi=-1.6))


S2 = [pick("3704", "合勤控", 58.8, 5, 72474), pick("2412", "中華電", 175, 1.74, 14600), pick("6486", "互動", 88.4, 5.49, 1247),
      pick("3029", "零壹", 184.5, 8.21, 28000), pick("9999", "沒產業", 20, 1, 500)]
RES = {"S2": S2, "S10": [pick("6245", "立端", 165.5, 9.97, 35840)], "S5": [pick("3704", "合勤控", 58.8, 5, 72474)]}
IND = {"3704": "通信網路業", "2412": "通信網路業", "6486": "通信網路業", "3029": "資訊服務業", "6245": "通信網路業"}
st = lambda i, n, c, chg, r20, v=5000, d=D: dict(stock_id=i, name=n, close=c, volume=v, date=d, change_pct=chg, return_20d=r20)      # noqa: E731
NET = [st("6245", "立端", 165.5, 9.97, 105.33, 35840), st("3704", "合勤控", 58.8, 5.0, 69.45, 72474), st("6486", "互動", 88.4, 5.49, 20.1, 1247), st("2412", "中華電", 175.0, 1.74, 3.2, 14600),
       st("4906", "正文", 30.0, -2.5, -4.0), st("3380", "明泰", 25.0, 0.0, None), st("1111", "停牌的", 12.0, None, 1.0, 10, "20261220"), dict(stock_id="2222", name="沒資料的", close=None, volume=None, date=None, change_pct=None, return_20d=None)]
NET += [st(str(5000 + i), f"測試{i}", 20.0 + i, -1.0, -5.0 - i) for i in range(30)]
SEC = {"通信網路業": NET, "資訊服務業": [st("3029", "零壹", 184.5, 8.21, 40.0)]}


async def run(b, w, h, theme):
    bad, errs = [], []

    def ck(name, ok, more=""):
        print(f"{'✅' if ok else '❌'} {w} {theme} {name} {more if not ok else ''}")
        if not ok:
            bad.append(name)

    async def shot(n):
        if OUT:
            await pg.screenshot(path=f"{OUT}/b278_{w}_{theme}_{n}.png")
    phone = w < 700
    pg = await b.new_page(viewport={"width": w, "height": h}, locale="zh-TW")
    pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
    real = {"on": False, "slow": ""}

    async def sec(r):
        name = unquote(r.request.url.split("/sector/api/sector/")[1].split("/")[0])
        if real["on"]:
            return await r.continue_()
        if name == real["slow"]:
            await asyncio.sleep(1.2)
        await r.fulfill(json={"date": D, "stocks": SEC.get(name, [])})
    await pg.route("**/sector/api/sector/*/stocks", sec)
    await pg.route("**/api/industry-map", lambda r: r.fulfill(json=IND))
    await pg.route("**/api/screen/results", lambda r: r.fulfill(json={"finished_at": "2026-12-30T18:20:00", "data_date": D, "server_now": "2026-12-30T19:00:00", "strategies": {}, "results": RES}))
    await pg.goto(URL + "/", wait_until="domcontentloaded", timeout=60000)
    await pg.wait_for_function("typeof switchTab==='function' && typeof openIndustry==='function'", timeout=30000)
    await pg.evaluate(f"document.documentElement.dataset.theme='{theme}'")
    await pg.wait_for_timeout(2500)
    show = "([r])=>{ _screenAllResults=r; switchTab('screen'); viewStrategy('S2'); }"
    await pg.evaluate(show, [RES])
    await pg.wait_for_function("_qRes!==null && _optRes!==null && _exam!==null && _indMap!==null")      # 這幾份晚到會重畫整張表
    await pg.wait_for_selector(".ind-link", state="attached")
    ck("有產業的才能點、沒有的照樣是 —", await pg.locator("#screen-tbody .ind-link").count() == 4)
    if phone:                                                                  # 手機要先點 › 展開
        ck("手機收起來時看不到產業", not await pg.locator(".ind-link").first.is_visible())
        await pg.locator("#screen-tbody tr", has_text="合勤控").locator(".mc-tg").click()
    lk = pg.locator("#screen-tbody tr", has_text="合勤控").locator(".ind-link")
    await lk.scroll_into_view_if_needed()
    await shot("table")
    await lk.click()
    await pg.wait_for_selector(".ind-list tbody tr")
    t = await pg.inner_text(".ind-hd")
    ck("一句結論：幾檔、漲跌、日期、這次選到誰", all(x in t for x in ("通信網路業", "共 38 檔", "12/30 收盤", "4 檔漲", "31 檔跌", "另外 2 檔沒有當天資料")) and all(x in t for x in ("合勤控", "中華電", "互動")) and "零壹" not in t, t)
    first = await pg.locator(".ind-list tbody tr td:first-child b").all_inner_texts()
    ck("今天漲最多的在最前、停牌和沒資料的墊底", first[:4] == ["6245", "6486", "3704", "2412"] and set(first[-2:]) == {"1111", "2222"}, first)
    ck("這次選到的有底色", await pg.locator(".ind-list tr.pick").count() == 3)
    r = pg.locator(".ind-list tbody tr")
    ck("當天沒資料的照實寫、附上舊日期", "沒有 12/30 資料" in await r.filter(has_text="停牌的").inner_text() and "12/20" in await r.filter(has_text="停牌的").inner_text() and "沒資料" in await r.filter(has_text="沒資料的").inner_text())
    ck("選單和底部按鈕被蓋住、清單自己捲", await pg.evaluate("(()=>{const l=document.querySelector('.ind-list');return l.scrollHeight>l.clientHeight && document.querySelector('.ind-box').getBoundingClientRect().bottom<=innerHeight+1})()"))
    ck("不會左右超出", await pg.evaluate("(()=>{const l=document.querySelector('.ind-list');return l.scrollWidth<=l.clientWidth+1 && document.documentElement.scrollWidth<=innerWidth+1})()"))
    if not phone:
        ck("其他選股法也列出來", "S10 漲停" in await r.filter(has_text="立端").inner_text() and "S5 站上均線" in await r.filter(has_text="合勤控").inner_text())
    await shot("open")
    await pg.locator(".ind-list th", has_text="近 20 天").click()
    a = await pg.locator(".ind-list tbody tr td:first-child b").all_inner_texts()
    await pg.locator(".ind-list th", has_text="近 20 天").click()
    c = await pg.locator(".ind-list tbody tr td:first-child b").all_inner_texts()
    ck("點表頭換排序、再點一次反過來、沒資料的都在最下面", a[0] == "6245" and c[0] == "5029" and {a[-1], a[-2]} == {c[-1], c[-2]} == {"3380", "2222"}, (a[:2], c[:2], a[-2:], c[-2:]))
    await pg.locator(".ind-list th", has_text="漲跌").click()
    await pg.locator(".ind-list tbody tr", has_text="互動").locator("td.nm > span").click()
    await pg.wait_for_function("document.getElementById('chart-modal').style.display==='flex'")
    top = await pg.evaluate("!!document.elementFromPoint(innerWidth/2, innerHeight/2).closest('#chart-modal')")
    ck("K 線蓋在清單上面、上一檔下一檔照同產業的順序", top and await pg.evaluate("_frozenChartList.length===38 && _frozenChartList[0]==='6245' && _frozenChartIdx===1"))
    await pg.keyboard.press("Escape")
    ck("K 線開著時按 Esc 不會把底下的清單關掉", await pg.locator("#ind-modal.open").count() == 1)
    await pg.evaluate("closeChart()")
    ck("關掉 K 線回到清單", await pg.locator(".ind-list tbody tr").first.is_visible())
    if not phone:
        await pg.locator(".ind-list tbody tr", has_text="互動").locator(".dp-open-btn").click()
        await pg.wait_for_selector("#deep-panel.dp-open")
        await pg.wait_for_timeout(400)
        ck("深度分析也蓋在上面", await pg.evaluate("!!document.elementFromPoint(innerWidth/2, innerHeight/2).closest('#deep-panel')"))
        await pg.keyboard.press("Escape")
        ck("Esc 先關深度分析、清單還在", await pg.locator("#deep-panel.dp-open").count() == 0 and await pg.locator("#ind-modal.open").count() == 1)
    await pg.keyboard.press("Escape")
    ck("再按 Esc 關掉清單", await pg.locator("#ind-modal.open").count() == 0)
    real["slow"] = "通信網路業"
    await pg.evaluate("Object.keys(_apiOnceMap).forEach(k=>delete _apiOnceMap[k]); openIndustry('通信網路業'); openIndustry('資訊服務業'); 0")
    await pg.wait_for_timeout(1800)
    t = await pg.inner_text(".ind-hd")
    ck("連點兩個產業，晚回來的不會蓋掉後點的", "資訊服務業" in t and "共 1 檔" in t, t)
    await pg.locator(".ind-hd button").click()
    ck("✕ 關得掉", await pg.locator("#ind-modal.open").count() == 0)
    await pg.evaluate("openIndustry('沒有這個'); 0")
    await pg.wait_for_function("document.querySelector('.ind-hd').textContent.includes('沒有股票資料')")
    await pg.evaluate("closeIndustry()")
    real.update(on=True, slow="")                                              # 真的資料
    await pg.evaluate("Object.keys(_apiOnceMap).forEach(k=>delete _apiOnceMap[k]); openIndustry('通信網路業'); 0")
    await pg.wait_for_selector(".ind-list tbody tr", timeout=60000)
    print("  真的資料：", " ".join((await pg.inner_text(".ind-hd")).split()))
    ck("真的資料也不會左右超出", await pg.evaluate("(()=>{const l=document.querySelector('.ind-list');return l.scrollWidth<=l.clientWidth+1})()"))
    await shot("real")
    ck("沒有程式錯誤", not errs, errs[:3])
    await pg.close()
    return bad


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        r = await asyncio.gather(run(b, 1440, 900, "dark"), run(b, 390, 844, "light"))
        await b.close()
    bad = sum(r, [])
    print("全部通過" if not bad else f"沒過 {bad}")
    sys.exit(bool(bad))

asyncio.run(main())
