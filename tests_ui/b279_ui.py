"""B279 K 線圖右邊三塊：上＝股票清單（直接點）、中＝五檔、下＝明細（本機跑、不進 CI，資料全部是假的，約 30 秒）
python tests_ui/b279_ui.py [http://127.0.0.1:8789] [截圖資料夾]"""
import asyncio
import datetime
import re
import sys
from urllib.parse import parse_qs, urlparse

from playwright.async_api import async_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8789"
OUT = sys.argv[2] if len(sys.argv) > 2 else None
D = "20261230"
S5 = [("3029", "零壹", 184.5, 8.21), ("2480", "敦陽科", 232.5, 9.93), ("6146", "耕興", 236.5, 6.77), ("6902", "GOGOLOOK-創", 177.0, 9.94)]
PX = {i: (c, p) for i, _, c, p in S5}
ROWS = [dict(stock_id=i, name=n, close=c - 5, change_pct=-1.0, volume=4000, last_date=D, bb_score=9, q=dict(hi=-1)) for i, n, c, p in S5]   # 掃描存的是舊價，清單不能用它
BIG = [dict(id=str(5000 + i), name=f"測試{i}") for i in range(224)]


def bars(sid):
    base, d, out = PX.get(sid, (50, 0))[0], datetime.date(2026, 6, 1), []
    while len(out) < 140:
        if d.weekday() < 5:
            c = base * (.8 + len(out) / 700)
            out.append(dict(date=d.strftime("%Y%m%d"), open=c * .99, high=c * 1.02, low=c * .98, close=c, volume=3000))
        d += datetime.timedelta(1)
    return out


def depth(sid):
    c, p = PX.get(sid, (50.0, 1.0))
    y = round(c / (1 + p / 100), 2)
    return dict(time="13:30:00", price=c, chg=c / y - 1, y=y, vol=4546, bids=[[c - i * .5, 20 + i] for i in range(5)], asks=[], src="假的", sum=dict(n=60, buy=60, sell=0),
                ticks=[dict(t=f"13:{59 - i:02d}:00", p=c, v=1 + i % 4, s=1, big=i == 0) for i in range(60)])


async def run(b, w, h, theme):
    bad, errs, asked, slow, up = [], [], [], {}, [0]

    def ck(name, ok, more=""):
        print(f"{'✅' if ok else '❌'} {w} {name} {more if not ok else ''}")
        if not ok:
            bad.append(f"{w} {name}")

    async def shot(n):
        if OUT:
            await pg.screenshot(path=f"{OUT}/b279_{w}_{n}.png")
    phone = w < 700
    pg = await b.new_page(viewport={"width": w, "height": h}, locale="zh-TW")
    pg.on("pageerror", lambda e: errs.append(str(e)[:160]))
    sid_of = lambda r: re.search(r"/api/stock/([^/?]+)", r.request.url).group(1)      # noqa: E731

    async def ohlcv(r):
        asked.append((sid_of(r), parse_qs(urlparse(r.request.url).query)["interval"][0]))
        await asyncio.sleep(slow.get(sid_of(r), 0))
        await r.fulfill(json=bars(sid_of(r)))

    async def quotes(r):
        ids = parse_qs(urlparse(r.request.url).query)["ids"][0].split(",")
        asked.append(("quotes", len(ids)))
        await r.fulfill(json={i: dict(close=PX.get(i, (50.0, 0))[0] + up[0], change_pct=PX.get(i, (0, 1.5))[1], name="") for i in ids if i != "6146"})
    await pg.route("**/api/stock/*/ohlcv*", ohlcv)
    await pg.route("**/api/stock/*/depth", lambda r: r.fulfill(json=depth(sid_of(r))))
    await pg.route("**/api/quotes*", quotes)
    await pg.goto(URL + "/", wait_until="domcontentloaded", timeout=60000)
    await pg.wait_for_function("typeof chartGo==='function' && typeof switchTab==='function'", timeout=30000)
    await pg.evaluate("t=>{document.documentElement.dataset.theme=t}", theme)
    await pg.wait_for_timeout(1500)
    table = await pg.evaluate("r=>{ _cv.depth=true; _screenAllResults={S5:r}; switchTab('screen'); viewStrategy('S5'); sortScreenBy('stock_id'); const t=[..._screenChartList]; openScreenChart('2480'); return t; }", ROWS)
    drawn = lambda s: pg.wait_for_function("s=>document.getElementById('chart-modal-title').textContent.startsWith(s) && !document.getElementById('chart-modal-title').textContent.includes('載入中') && _lwcCharts.length>0", arg=s, timeout=30000)   # noqa: E731
    await drawn("2480")
    await pg.wait_for_function("document.querySelectorAll('#chart-dq .dq-t').length>50 && document.querySelector('#chart-list .cl-r.on .cl-p').textContent!=='—'")
    order = await pg.evaluate("[...document.querySelectorAll('#chart-list .cl-r')].map(x=>x.dataset.sid)")
    ck("清單跟選股表同一份、同順序", order == table == ["2480", "3029", "6146", "6902"], (order, table, await pg.evaluate("_screenChartList")))
    t = [" ".join(x.split()) for x in await pg.locator("#chart-list .cl-r").all_inner_texts()]
    ck("寫股名和漲跌，用現在的價不是掃描時的舊價", "敦陽科" in t[0] and "+9.93%" in t[0] and "+8.21%" in t[1] and "-1.00%" not in "".join(t), t)
    ck("抓不到價的寫 —", "耕興" in t[2] and "—" in t[2], t[2])
    tops = await pg.evaluate("['#chart-list','#chart-dq .dq-r','#chart-dq .dq-tk'].map(s=>document.querySelector(s).getBoundingClientRect().top)")
    ck("由上往下：清單、五檔、明細", tops[0] < tops[1] and (phone or tops[1] < tops[2]), tops)
    v = await pg.evaluate("(()=>{const t=document.querySelector('#chart-dq .dq-tk').getBoundingClientRect(),d=document.getElementById('chart-depth').getBoundingClientRect();return [t.height,Math.round(d.bottom-t.bottom),innerHeight-d.bottom]})()")
    ck("明細看得到好幾筆、沒有被擠出去", v[0] >= (70 if phone else 150) and v[1] >= 0 and v[2] >= -1, v)
    ck("五檔都看得到", await pg.evaluate("(()=>{const r=[...document.querySelectorAll('#chart-dq .dq-r')].pop().getBoundingClientRect();return r.bottom<=innerHeight})()"))
    await shot("s5")
    await pg.evaluate("setChartPeriod('1wk')")
    await drawn("2480")
    await pg.evaluate("window.__row=document.querySelectorAll('#chart-list .cl-r')[3]; 0")
    await pg.locator("#chart-list .cl-r").nth(3).click()
    await drawn("6902")
    ck("點一下就換股：圖、五檔、底色都換、週期不變", asked[-1][0] == "6902" and [x for x in asked if x[0] == "6902"][-1][1] == "1wk" and "177.0" in await pg.inner_text("#chart-dq .dq-px")
       and await pg.evaluate("document.querySelector('#chart-list .cl-r.on').dataset.sid") == "6902", asked[-3:])
    ck("同一份清單不重畫、價不重抓", await pg.evaluate("window.__row===document.querySelectorAll('#chart-list .cl-r')[3]") and sum(x[0] == "quotes" for x in asked) == 1)
    ck("最後一檔：▶ 不能按、◀ 退回上一檔", await pg.locator("#chart-next-btn").is_disabled())
    await pg.locator("#chart-prev-btn").click()
    await drawn("6146")
    ck("◀ ▶ 也會帶著底色走", await pg.evaluate("document.querySelector('#chart-list .cl-r.on').dataset.sid") == "6146" and (phone or "第 3 檔，共 4 檔" in await pg.inner_text("#chart-list small")))
    slow["3029"] = 1.5                                                         # 連點：先點的比較晚回來
    await pg.evaluate("chartGo(1); chartGo(0)")
    await drawn("2480")
    await pg.wait_for_timeout(2000)
    ck("連點兩檔，停在後點的那檔", (await pg.inner_text("#chart-modal-title")).startswith("2480") and await pg.evaluate("_lwcCharts.length>0 && document.querySelector('#chart-list .cl-r.on').dataset.sid==='2480'"))
    await pg.evaluate("chartGo(1); closeChart()")
    await pg.wait_for_timeout(1900)
    ck("還沒載完就關掉，不會在背後畫圖", await pg.evaluate("_lwcCharts.length===0"))
    await pg.evaluate("l=>openChartExternal('5150','',l,'半導體業同類股')", BIG)
    await drawn("5150")
    vis = "(()=>{const r=document.querySelector('#chart-list .cl-r.on').getBoundingClientRect(),b=document.querySelector('.cl-b').getBoundingClientRect();return r.top>=b.top-1&&r.bottom<=b.bottom+1&&r.left>=b.left-1&&r.right<=b.right+1})()"
    ck("224 檔：自動捲到現在這檔、五檔明細沒被擠掉", await pg.evaluate(vis) and await pg.evaluate("document.querySelector('.dq-tk').clientHeight") >= (70 if phone else 100) and asked[-1] is not None)
    await shot("big")
    sc = "[document.querySelector('.cl-b').scrollTop,document.querySelector('.cl-b').scrollLeft]"
    await pg.evaluate("(()=>{const b=document.querySelector('.cl-b'); b.scrollTop=0; b.scrollLeft=0})()")
    await pg.evaluate("d=>{_depthRender(d); _clRender()}", depth("5150"))
    ck("五檔更新時，清單停在你捲到的地方", await pg.evaluate(sc) == [0, 0])
    # 盤中：把「現在是不是盤中」換成是，價格會自己更新，清單不重畫、不亂捲（60 秒整張圖重畫也一樣）
    n0, up[0] = sum(x[0] == "quotes" for x in asked), 7
    await pg.evaluate("(()=>{ _dqLive=()=>true; _cl.next=0; window.__r0=document.querySelectorAll('#chart-list .cl-r')[0]; window.__b0=__r0.querySelector('b'); })()")
    try:
        await pg.wait_for_function("document.querySelectorAll('#chart-list .cl-r')[0].querySelector('.cl-c').textContent==='57.0'", timeout=8000)
    except Exception:
        pass
    ck("盤中會自己更新價格", sum(x[0] == "quotes" for x in asked) == n0 + 1 and await pg.evaluate("__r0.querySelector('.cl-c').textContent") == "57.0", asked[-3:])
    await pg.evaluate("openChart(_chartStockId, _lwcCharts[0].timeScale().getVisibleLogicalRange())")
    await drawn("5150")
    ck("更新、整張圖重畫後，清單還是原來那份、停在原地", await pg.evaluate(sc) == [0, 0] and await pg.evaluate("__r0===document.querySelectorAll('#chart-list .cl-r')[0] && __b0===__r0.querySelector('b')"), await pg.evaluate(sc))
    ck("ETF 50 元以上顯示到 0.05", await pg.evaluate("(()=>{const r=document.querySelectorAll('#chart-list .cl-r')[1],k=r.dataset.sid; r.dataset.sid='0056'; _clQ['0056']={close:95.65,change_pct:1}; _clFill(); const t=r.children[1].textContent; r.dataset.sid=k; _clFill(); return t})()") == "95.65")
    await pg.evaluate("toggleDepth()")
    ck("按「五檔明細」整塊收起來", not await pg.locator("#chart-depth").is_visible())
    await pg.evaluate("toggleDepth()")
    await pg.evaluate("openChartExternal('2480','敦陽科',[],'今天')")
    await drawn("2480")
    ck("只有一檔時不放清單", await pg.locator("#chart-list").evaluate("e=>e.innerHTML===''&&e.offsetHeight===0"))
    ck("沒有左右超出、沒有程式錯誤", not errs and await pg.evaluate("(()=>{const d=document.getElementById('chart-depth');return d.scrollWidth<=d.clientWidth+1})()"), errs[:3])
    await pg.close()
    return bad


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        r = await asyncio.gather(run(b, 1920, 1080, "dark"), run(b, 1366, 768, "dark"), run(b, 390, 844, "light"))
        await b.close()
    bad = sum(r, [])
    print("全部通過" if not bad else f"沒過 {bad}")
    sys.exit(bool(bad))

asyncio.run(main())
