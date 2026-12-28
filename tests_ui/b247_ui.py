"""B247 處置股頁面（選股 → 處置股）：一句結論、四個大數字＝四個分頁、一檔一行點開才看怎麼做；今天首頁有買點才多一行（本機跑、不進 CI）
python tests_ui/b247_ui.py [http://127.0.0.1:8789] [截圖資料夾]   前半段用固定的假資料，最後一段用網站真的資料"""
import asyncio
import json
import os
import sys

from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8789"
OUT = sys.argv[2] if len(sys.argv) > 2 else None
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
Q = {k: json.load(open(os.path.join(ROOT, "research", "b247", "results", f), encoding="utf-8"))["rules"] for k, f in (("now", "result.json"), ("old", "result_old.json"))}
DAYS = json.load(open(os.path.join(ROOT, "research", "link", "results", "link_conclusions.json"), encoding="utf-8"))["disposal"]["relative_days"]


def k(peer, dev, act="wait", pos=6.2, slope=1.3, fall=-.04, day=3, **kw):
    return dict(pos=pos, slope=slope, dev=dev, pair=act == "buy", long=False, peer=dict(id="4164", name=peer, corr=.8) if peer else None, fall=fall, day=day, act=act, **kw)


def lock(i, n, kk, st="處置中", a="20261221", b="20261228"):
    return dict(stock_id=i, name=n, start=a, end=b, times="第一次處置", status=st, k=kk)


LIKE = [dict(id="2419", name="仲琦", corr=.68, dev=-.071, same=False, sector="通信網路業"), dict(id="6472", name="保瑞", corr=.59, dev=.12, same=True, sector="生技醫療業"), dict(id="6589", name="台康生技", corr=.36, dev=None, same=True, sector="生技醫療業")]
SINCE = dict(since=dict(date="20261222", peer=dict(id="4164", name="承業醫"), dev=-.12, long=True))
TR = lambda ret, both, **q: {**SINCE, "trade": {**dict(date="20261223", px=88.5, px_peer=40.0, ret=ret, both=both, hit=None, back=None), **q}}   # noqa: E731
near = [dict(stock_id="7765", name="中華資安", consec=4, n10=6, n30=14, risk=True, hint="已連續 4 天注意，隨時可能被處置", k=k("安碁資訊", .3345))]
near += [dict(stock_id=str(3000 + i), name=f"測試{i}", consec=2, n10=4, n30=9, risk=True, hint="再 1 天注意就可能被處置（連續 3 天）", k=k("華經", .001)) for i in range(24)]
DATA = {"date": "20261224", "kdate": "20261224", "updated": "2026-12-25 19:45", "days": DAYS,
        "record": {a: {x: {i: q[x].get(i) for i in ("n", "win", "avg", "worst", "hold", "ctl", "tag")} for x in ("C", "B", "A1", "A2")} for a, q in Q.items()},
        "near": near + [dict(stock_id="1101", name="不該出現", consec=1, n10=1, n30=1, risk=False, hint="")],
        "active": [lock("8272", "全景軟體", {**k("承業醫", -.123, "buy", pos=2.1), "long": True, "since": dict(date="20261224")}), lock("3564", "其陽", k("閎暉", .435)),
                   lock("4198", "欣大健康", k(None, None, like=LIKE)), lock("6690", "找不到的", k(None, None)), lock("3259", "鑫創", dict(why="處置前成交量太少，不做")), lock("6614", "資拓宏宇", k("凌網", -.05, "hold", **TR(.041, .032))),
                   lock("8932", "智通*", k("凌網", .01, "sell", **TR(.12, .06, back="20261224", hit="20261224"))), lock("5555", "沒算到", None)],
        "releasing": [lock("1795", "美時", k("保瑞", -.08, "sell", **TR(-.03, .015)), "今天出關", "20261218", "20261224"), lock("6241", "鑫永洋", k("甲", .2), "今天出關")],
        "second": [dict(stock_id="6865", name="偉康科技", start="20261210", end="20261216", status="出關第 6 天", up5=.5338, close=72.7, k=k("凌網", .2))]}


async def run(b, w, h, theme):
    bad, errs = [], []

    def ck(name, ok, more=""):
        print(f"{'✅' if ok else '❌'} {w} {theme} {name} {more}")
        if not ok:
            bad.append(name)

    async def shot(n, **kw):
        if OUT:
            await pg.screenshot(path=f"{OUT}/b247_{w}_{theme}_{n}.png", **kw)
    pg = await b.new_page(viewport={"width": w, "height": h}, locale="zh-TW")
    pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
    cur = {"d": DATA}

    async def fake(r):
        await (r.fulfill(json=cur["d"]) if cur["d"] else r.continue_())
    await pg.route("**/api/disposal/today*", fake)
    await pg.goto(URL + "/", wait_until="domcontentloaded", timeout=60000)
    await pg.wait_for_function("typeof switchTab==='function' && typeof dispOnShow==='function' && document.getElementById('td-disp')", timeout=30000)
    await pg.evaluate(f"document.documentElement.dataset.theme='{theme}'")
    ck("今天首頁多一行：可以買、該賣", "".join((await pg.inner_text("#td-disp")).split()) == "處置股：下次開盤可以買全景軟體；該賣智通*、美時看怎麼做→", await pg.inner_text("#td-disp"))
    await pg.click("#td-disp a")
    await pg.wait_for_selector(".dsp-tile")
    ck("在選股底下", await pg.locator(".ap-subbtn.on").first.get_attribute("data-tab") == "disp" and await pg.locator(".ap-gbtn.on, .ap-tbtn.on").first.get_attribute("data-grp") == "pick")
    ck("結論點名、直接開可以買", await pg.inner_text(".dsp-h") == "下次開盤可以買 全景軟體" and "可以買" in await pg.inner_text(".dsp-tile.on"))
    ck("四個大數字", [await pg.locator(".dsp-tile b").nth(i).inner_text() for i in range(4)] == ["1", "6", "3", "26"], [await pg.locator(".dsp-tile b").nth(i).inner_text() for i in range(4)])
    ck("比同伴便宜多少", "比 承業醫 便宜 12%" in await pg.inner_text(".dsp-row"))
    await pg.locator(".dsp-row .go").first.click()
    t = await pg.inner_text(".dsp-row[open]")
    ck("點開有做法、三個條件", all(x in t for x in ("6 成的錢買 全景軟體", "4 成放空 承業醫", "12/28 是最後一天", "✓ 位階 2.1", "三個條件都中")))
    await shot("buy")
    await pg.click(".dsp-tile:nth-child(2)")
    rows = await pg.locator(".dsp-row summary").all_inner_texts()
    ck("處置中：抱著的排最前、算不出來的有說原因", "有買的抱著 +3.2%" in rows[0] and any("資料不夠，沒得比" in x for x in rows) and not any("找不到" in x.replace("找不到的", "") for x in rows) and any("成交量太少" in x for x in rows) and any("還沒算好" in x for x in rows))
    ck("找不到夠像的 → 寫最像誰、只參考", any("最像 仲琦（68%）" in x and "比它便宜 7%，只參考" in x for x in rows))
    for i in range(6):
        await pg.locator(".dsp-row .go").nth(i).click()
    ck("每一檔都點得開", await pg.locator(".dsp-row[open] .dsp-b").count() == 6)
    t = await pg.locator(".dsp-row", has_text="欣大健康").inner_text()
    ck("點開列最像的 3 檔、沒有叫人買", await pg.locator(".dsp-like > div").count() == 3 and all(x in t for x in ("只參考，不是買點", "通信網路業", "比它貴 12%", "沒得比", "剛好一起動")) and "6 成的錢買" not in t, t)
    await shot("lock")
    await pg.click(".dsp-tile:nth-child(3)")
    rows = await pg.locator(".dsp-row summary").all_inner_texts()
    ck("該賣：有買點的寫成績、沒有的不用理", any("差距回到平常了" in x and "+6.0%" in x for x in rows) and any("關完了" in x and "+1.5%" in x for x in rows) and any("沒到過買點" in x for x in rows))
    await pg.click(".dsp-tile:nth-child(4)")
    ck("快被關：先列 8 檔、沒風險的不列", await pg.locator(".dsp-row").count() == 8 and "不該出現" not in await pg.inner_text("#dsp-root"))
    await shot("near")
    await pg.click(".dsp-more")
    ck("再看其他檔（含關過又連漲的）", await pg.locator(".dsp-row").count() == 26 and "關過一次，又連漲 5 天" in await pg.inner_text("#dsp-root"))
    await pg.evaluate("window.__k=null; window.__o=openChartExternal; openChartExternal=(id,n,l)=>{window.__k=[id,n,l.length]}; 0")
    await pg.locator(".dsp-row summary .dsp-id").first.click()
    ck("點股票名字開 K 線、不會順便展開", await pg.evaluate("JSON.stringify(window.__k)") == '["7765","中華資安",26]' and await pg.locator(".dsp-row[open]").count() == 0)
    await pg.locator(".dsp-doc > summary").click()
    t = await pg.inner_text(".dsp-doc")
    ck("說明收在最下面：成績、要小心", "219 次，賺 71%" in t and "試過五種放寬的找法" in t and "74 次，賺 70%" in t and "5 天" in t)
    ck("不會左右超出", await pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1"))
    await shot("doc", full_page=True)
    cur["d"] = {**DATA, "releasing": [], "second": [], "active": [], "near": [], "record": {}, "days": None}
    await pg.evaluate("_dispTab=''; _dispLoad()")
    await pg.wait_for_function("document.querySelector('.dsp-h').textContent.includes('今天沒有買點')")
    ck("全部都沒有時不會壞", "今天沒有" in await pg.inner_text(".dsp-none"))
    await pg.evaluate("switchTab('link')")
    ck("連動頁只剩兩個按鈕", await pg.locator("#tab-link .lk-segbtn").count() == 2)
    await pg.evaluate("linkView('query'); linkView('movers')")
    cur["d"] = None                                                            # 真的資料
    await pg.evaluate("switchTab('disp'); _dispTab=''; _dispLoad()")
    await pg.wait_for_function("document.querySelectorAll('.dsp-row').length>0", timeout=60000)
    print("  真的資料：", await pg.inner_text(".dsp-h"), "｜", (await pg.inner_text(".dsp-tiles")).replace("\n", " "))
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
