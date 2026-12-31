"""B284 K 線圖按鈕全部放出來、對比分左右兩邊（左兩張圖、右股票清單直接點）（本機跑、不進 CI，資料全部是假的，約 30 秒）
python tests_ui/b284_ui.py [http://127.0.0.1:8789] [截圖資料夾]"""
import asyncio
import datetime
import re
import sys
from urllib.parse import parse_qs, unquote, urlparse

from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8789"
OUT = sys.argv[2] if len(sys.argv) > 2 else None
WL = [("2453", "凌群", 58.0, 1.2), ("6214", "精誠", 200.5, 9.92), ("2395", "研華", 799.0, -.75), ("6231", "系微", 286.0, 2.14), ("4540", "全球傳動", 76.0, 2.98), ("4576", "大銀微系統", 307.5, 1.49),
      ("3029", "零壹", 192.0, 4.07), ("5490", "同亨", 55.6, -2.46), ("6614", "資拓宏宇", 97.2, 9.95)] + [(str(7000 + i), f"測試{i}", 40.0 + i, 1.0) for i in range(40)]
PX = {i: (c, p) for i, _, c, p in WL}
OTC = {"6214", "6231", "5490"}


def bars(sid):
    base, d, out = PX.get(sid, (38000, 0))[0], datetime.date(2026, 1, 5), []
    while len(out) < 240:
        if d.weekday() < 5:
            c = base * (.7 + len(out) / 800 + .04 * ((len(out) * 7 + int(re.sub(r"\D", "", sid) or 3)) % 11) / 11)
            out.append(dict(date=d.strftime("%Y%m%d"), open=c * .99, high=c * 1.02, low=c * .98, close=c, volume=3000))
        d += datetime.timedelta(1)
    return out


async def run(b, w, h, theme):
    bad, errs, asked, slow = [], [], [], {}

    def ck(name, ok, more=""):
        print(f"{'✅' if ok else '❌'} {w} {name} {more if not ok else ''}")
        if not ok:
            bad.append(f"{w} {name}")

    async def shot(n):
        if OUT:
            await pg.screenshot(path=f"{OUT}/b284_{w}_{n}.png")
    phone = w < 700
    pg = await b.new_page(viewport={"width": w, "height": h}, locale="zh-TW", has_touch=phone)
    pg.on("pageerror", lambda e: errs.append(str(e)[:160]))

    async def ohlcv(r):
        sid = urlparse(r.request.url).path.split("/")[-2]
        asked.append(sid)
        await asyncio.sleep(slow.get(sid, 0))
        await r.fulfill(json=bars(sid))

    async def quotes(r):
        ids = parse_qs(urlparse(r.request.url).query)["ids"][0].split(",")
        asked.append(("quotes", len(ids)))
        await r.fulfill(json={i: dict(close=PX[i][0], change_pct=PX[i][1], name="") for i in ids if i in PX})

    async def search(r):
        q = unquote(parse_qs(urlparse(r.request.url).query)["q"][0])
        await r.fulfill(json=[dict(stock_id=i, name=n, type="tpex" if i in OTC else "twse") for i, n, _, _ in WL if i == q])
    await pg.route("**/api/stock/*/ohlcv*", ohlcv)
    await pg.route("**/api/index/*/ohlcv*", ohlcv)
    await pg.route("**/api/stock/*/depth", lambda r: r.fulfill(json=dict(price=76.0, chg=.0298, y=73.8, vol=2061, bids=[[75.9 - i * .1, 5 + i] for i in range(5)], asks=[[76 + i * .1, 5 + i] for i in range(5)], ticks=[], sum={})))
    await pg.route("**/api/stock/*?days=500", lambda r: r.fulfill(json=[]))
    await pg.route("**/api/quotes*", quotes)
    await pg.route("**/api/search*", search)
    await pg.goto(URL + "/", wait_until="domcontentloaded", timeout=60000)
    await pg.wait_for_function("typeof chartGo==='function' && typeof openCompare==='function'", timeout=30000)
    await pg.evaluate("t=>{document.documentElement.dataset.theme=t}", theme)
    await pg.wait_for_timeout(1500)
    await pg.evaluate("""r=>{ _cv.depth=true; _wlData=r.map((x,i)=>({stock_id:x[0],name:x[1],grp:i===1?'next':'long'})); _wlGrp='long';
      _wlChartList=_wlData.filter(_wlInGrp).map(x=>x.stock_id); r.forEach(x=>{_chartNames[x[0]]=x[1]}); openWlChart('4540'); }""", WL)
    await pg.wait_for_function("_lwcCharts.length>0 && document.getElementById('chart-modal-title').textContent.startsWith('4540')", timeout=20000)
    await pg.wait_for_timeout(500)
    # ── 1 按鈕全部放出來
    ids = ["chart-bt-btn", "chart-cmp-btn", "chart-link-btn"]
    ck("回測、對比、連動直接看得到，沒有「更多」", await pg.evaluate("i=>i.every(x=>document.getElementById(x).offsetWidth>0 && !document.getElementById(x).closest('details'))", ids)
       and "更多" not in await pg.inner_text("#chart-head"))
    v = await pg.evaluate("(()=>{const b=[...document.querySelectorAll('#chart-head .btn')].filter(x=>x.offsetWidth).map(x=>x.getBoundingClientRect());return [new Set(b.map(r=>Math.round((r.top+r.bottom)/8))).size,Math.max(...b.map(r=>r.right)),innerWidth]})()")
    ck("電腦上排成一列、沒有超出去", phone or (v[0] == 1 and v[1] <= v[2]), v)
    await shot("head")
    if not phone:
        for vw, split in ((w, True), (1100, False)):
            await pg.set_viewport_size({"width": vw, "height": h})
            await pg.evaluate("x=>document.body.classList.toggle('dp-split',x)", split)
            ck(f"寬度不夠時分兩排、股名不會被擠扁（{'同時看' if split else vw}）", await pg.evaluate("document.getElementById('chart-modal-title').offsetHeight<36 && document.getElementById('chart-head').offsetHeight<105"),
               await pg.evaluate("[document.getElementById('chart-modal-title').offsetHeight,document.getElementById('chart-head').offsetHeight]"))
        await pg.evaluate("document.body.classList.remove('dp-split')")
        await pg.set_viewport_size({"width": w, "height": h})
    if phone:
        await pg.evaluate("document.getElementById('chart-cmp-btn').scrollIntoView({inline:'center'})")
    # ── 2 對比：左圖、右清單
    ready = lambda a, z: pg.wait_for_function("([a,z])=>_cmp.a===a&&_cmp.b===z&&_cmp.panes.length===2&&_cmp.panes.every(p=>p.rng.pct!=null)", arg=[a, z], timeout=9000)      # noqa: E731
    await pg.locator("#chart-cmp-btn").click()
    await ready("4540", "TWII")
    await pg.wait_for_timeout(600)
    g = await pg.evaluate("['#cmp-a','#cmp-b','#cmp-list'].map(s=>{const r=document.querySelector(s).getBoundingClientRect();return [r.left,r.top,r.right,r.bottom].map(Math.round)})")
    ck("清單在圖的右邊（手機在下面），沒有蓋到圖", (g[2][1] >= g[1][3] - 1 if phone else g[2][0] >= g[0][2] - 1 and g[2][3] >= g[1][3] - 2) and g[2][2] <= w and g[2][3] <= h, g)
    ck("圖還是大半個畫面", (g[0][2] - g[0][0]) * (g[1][3] - g[0][1]) > .55 * w * h, g)
    rows = await pg.evaluate("[...document.querySelectorAll('#cmp-list .cl-r')].map(x=>x.dataset.sid)")
    ck("列的是這張圖的清單（觀察清單 長線關注）", rows == [x[0] for i, x in enumerate(WL) if i != 1] and "48 檔" in await pg.inner_text("#cmp-list .cmp-lh"), rows[:4])
    t = " ".join((await pg.locator("#cmp-list .cl-r[data-sid='2395']").inner_text()).split())
    ck("有股名、漲跌", "研華" in t and "-0.75%" in t and (phone or "799" in t), t)
    mark = "[...document.querySelectorAll('#cmp-list .cl-r.on')].map(x=>x.dataset.sid+x.children[0].dataset.w).join()"
    ck("現在這檔標出「上圖」、在畫面裡", await pg.evaluate(mark) == "4540上圖" and await pg.evaluate("(()=>{const r=document.querySelector('#cmp-list .cl-r.on').getBoundingClientRect(),b=document.querySelector('#cmp-list .cl-b').getBoundingClientRect();return r.top>=b.top-1&&r.bottom<=b.bottom+1&&r.left>=b.left-1&&r.right<=b.right+1})()"))
    await shot("cmp")
    await pg.evaluate("_cmp.charts[0].timeScale().setVisibleRange({from:'2026-03-02',to:'2026-05-29'})")
    await pg.wait_for_timeout(300)
    r0 = await pg.inner_text("#cmp-a-rng")
    await pg.locator("#cmp-list .cl-r[data-sid='2395']").click()
    await ready("2395", "TWII")
    await pg.wait_for_timeout(400)
    cut = lambda s: s.split("：")[0]      # noqa: E731
    ck("點一檔就換上圖，看的區間不變", await pg.evaluate(mark) == "2395上圖" and cut(r0) == cut(await pg.inner_text("#cmp-a-rng")) and "03/0" in r0, (r0, await pg.inner_text("#cmp-a-rng")))
    await pg.locator("#cmp-list .cl-r[data-sid='6231']").click()
    await ready("6231", "TWOII")
    ck("換成上櫃的，下圖自動換櫃買", "自動帶櫃買指數" in await pg.locator("#cmp-why").text_content())
    await pg.locator("#cmp-list .cmp-put [data-p=b]").click()
    await pg.locator("#cmp-list .cl-r[data-sid='2395']").click()
    await ready("6231", "2395")
    ck("選「下圖」就換下面那張，兩檔都標出來", await pg.evaluate(mark) == "2395下圖,6231上圖" and "弱" in await pg.inner_text("#cmp-diff") or "強" in await pg.inner_text("#cmp-diff"))
    n0 = len(asked)
    await pg.locator("#cmp-list .cl-r[data-sid='6231']").click()
    ck("點已經在圖上的那檔不會重載", len(asked) == n0 and await pg.evaluate("_cmp.a+_cmp.b") == "62312395")
    await shot("two")
    await pg.locator("#cmp-list select").select_option("next")
    ck("可以換成另一組清單", await pg.evaluate("[...document.querySelectorAll('#cmp-list .cl-r')].map(x=>x.dataset.sid).join()") == "6214" and "9.92" in await pg.inner_text("#cmp-list"))
    await pg.locator("#cmp-list select").select_option("long")
    slow["3029"] = 1.2                                                         # 連點：先點的比較晚回來
    await pg.evaluate("cmpPick('3029'); cmpPick('5490')")
    await ready("6231", "5490")
    await pg.wait_for_timeout(1600)
    ck("連點兩檔，停在後點的那檔", await pg.evaluate("_cmp.a+_cmp.b+_cmp.panes.length+_cmp.charts.length+document.querySelectorAll('#cmp-b .cmp-chart').length") == "62315490" + "221")
    await pg.evaluate("cmpIdx('TWII')")
    await ready("6231", "TWII")
    await pg.locator("#cmp-modal button[title='上下交換']").click()
    await ready("TWII", "6231")
    await pg.locator("#cmp-list .cl-r[data-sid='4576']").click()
    await ready("TWII", "4576")
    ck("上下交換後，點清單換的還是股票那張", await pg.evaluate(mark) == "4576下圖")
    ck("價格沒有每點一次就重抓", sum(isinstance(x, tuple) for x in asked) <= 4, [x for x in asked if isinstance(x, tuple)])
    await pg.evaluate("closeCompare(); closeChart(); openCompare('2453','4540')")          # 別頁開的對比：列觀察清單
    await ready("2453", "4540")
    ck("從別頁開的，也有觀察清單可以點", await pg.evaluate(mark) == "2453上圖,4540下圖")
    await pg.evaluate("closeCompare(); openChartExternal('6614','資拓宏宇',[{id:'5490',name:'同亨'},{id:'6614',name:'資拓宏宇'},{id:'3029',name:'零壹'}],'資訊服務業同類股')")
    await pg.wait_for_function("_lwcCharts.length>0", timeout=9000)
    await pg.evaluate("openCompare(_chartStockId,'')")
    await ready("6614", "TWII")
    ck("從別的清單開的，列的就是那一份", await pg.evaluate("[...document.querySelectorAll('#cmp-list .cl-r')].map(x=>x.dataset.sid).join()") == "5490,6614,3029" and "資訊服務業同類股" in await pg.locator("#cmp-list select").inner_text())
    await pg.evaluate("closeCompare(); closeChart(); _wlData=[]; openCompare('2453','')")
    await ready("2453", "TWII")
    ck("沒有清單時，圖用整個寬度", await pg.evaluate("document.getElementById('cmp-list').offsetWidth===0 && document.getElementById('cmp-a').offsetWidth>innerWidth*.95"))
    ck("沒有跳出紅色錯誤通知", await pg.evaluate("![...document.querySelectorAll('body *')].some(x=>x.children.length===0&&x.offsetWidth&&/JS錯誤/.test(x.textContent))"))
    ck("沒有左右超出、沒有程式錯誤", not errs and await pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), errs[:3])
    await pg.close()
    return bad


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        r = await asyncio.gather(run(b, 1920, 1080, "dark"), run(b, 1366, 768, "dark"), run(b, 390, 844, "light"), return_exceptions=True)
        await b.close()
    bad = []
    for x in r:
        if isinstance(x, Exception):
            t = x.__traceback__
            while t.tb_next and "b284_ui" in t.tb_next.tb_frame.f_code.co_filename:
                t = t.tb_next
            x = [f"第 {t.tb_lineno} 行停住：{str(x)[:120]}"]
        bad += x
    print("全部通過" if not bad else f"沒過 {bad}")
    sys.exit(bool(bad))

asyncio.run(main())
