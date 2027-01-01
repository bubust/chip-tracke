"""B285 跑圖練習的介面檢查（playwright；網頁檔直接從資料夾讀、API 用假的，不用開伺服器）
python tests_ui/b285_ui.py [截圖資料夾] [寬度 1440／390]"""
import asyncio
import json
import sys
from pathlib import Path
import tempfile
from datetime import datetime
from urllib.parse import parse_qs, urlparse

from playwright.async_api import async_playwright

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import practice_fake as PF     # noqa: E402
from wave import data as D, practice as PR     # noqa: E402
FR = ROOT / "regime-frontend"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else None
WIDTHS = [int(sys.argv[2])] if len(sys.argv) > 2 else [1440, 390]
TYPE = {".html": "text/html", ".js": "application/javascript", ".css": "text/css", ".json": "application/json"}
bad = []


def ck(name, ok, got=""):
    print("✅" if ok else "❌", name, "" if ok else got)
    if not ok:
        bad.append(name)


# API 走真的程式（暫時的資料庫），日子補到 2027-02，存檔以後的題目才測得到
NOW = datetime(2027, 2, 24, 12, tzinfo=D.TW)
TMP = Path(tempfile.mkdtemp())
D.DB_PATH, PR.DB_PATH = TMP / "wave.db", TMP / "practice.db"
D.init_db()
PF.fill()
net = {"off": False, "auth": False}


async def page(b, w, saved, state=None):
    h = 900 if w > 900 else 844
    cx = await b.new_context(viewport={"width": w, "height": h}, has_touch=w < 900, is_mobile=w < 900, storage_state=state)
    pg = await cx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:300]))
    pg.on("console", lambda m: errs.append(m.text[:300]) if m.type in ("error", "warning") else None)

    async def serve(r):
        u = urlparse(r.request.url)
        if net["off"] and "practice_bars" in u.path:
            return await r.fulfill(status=500, body="")
        if u.path == "/api/wave/practice":
            if r.request.method == "POST":
                if net["auth"] and r.request.headers.get("x-auth-token") != "T":
                    return await r.fulfill(status=401, json={"auth_required": True})
                try:
                    x = PR.save(json.loads(r.request.post_data))
                except ValueError as e:
                    return await r.fulfill(status=400, json={"detail": str(e)})
                saved[:] = PR.runs()
                return await r.fulfill(json=x)
            return await r.fulfill(json=PR.index(NOW))
        if u.path == "/api/auth/login":
            return await r.fulfill(json={"ok": True, "token": "T"})
        if u.path == "/api/wave/practice/bars":
            return await r.fulfill(json=PR.month(parse_qs(u.query)["m"][0], NOW))
        p = FR / u.path[len("/regime/static/"):] if u.path.startswith("/regime/static/") else ROOT / u.path.lstrip("/")
        if p.is_file():
            return await r.fulfill(body=p.read_bytes(), content_type=TYPE.get(p.suffix, "text/plain") + "; charset=utf-8")
        await r.fulfill(status=404, body="")
    await pg.route("**/*", serve)
    await pg.goto("http://px.test/regime/static/practice.html")
    await pg.wait_for_function("window.PXAPP && (!document.getElementById('pop').hidden || PXAPP.G)")
    return cx, pg, errs


async def one(b, w):
    phone, saved = w < 900, []
    PR.DB_PATH.unlink(missing_ok=True)
    net.update(off=False, auth=False)
    print(f"── {w} ──")
    cx, pg, errs = await page(b, w, saved)
    ev = pg.evaluate

    async def shot(n):
        if OUT:
            await pg.wait_for_timeout(150)
            await pg.screenshot(path=str(OUT / f"b285_{w}_{n}.png"))

    async def press(sel):
        await (pg.tap(sel) if phone else pg.click(sel))
        await pg.wait_for_timeout(60)
    seen = "document.getElementById('box').innerText + document.getElementById('qi').innerText"
    leak = "PXAPP.list.at(-1).close===PXAPP.G.B[PXAPP.G.S.i-1].c && PXAPP.ch.getDataList().length===PXAPP.list.length && PXAPP.ch.getDataList().at(-1).close===PXAPP.list.at(-1).close && PXAPP.ch.getDataList().at(-1).high===PXAPP.list.at(-1).high"
    await shot("start")
    # 自己挑日子：2024-08-05（大跌日），真的日期和價位
    await press("#n-n [data-v='3']")                              # B292 預設改成 10 天，這裡照原本的 3 天測
    await press("#pop summary")
    await pg.fill("#n-date", "2024-08-05")
    await press("#n-pick")
    await pg.wait_for_function("PXAPP.G && PXAPP.ch && PXAPP.ch.getDataList().length>100")
    ck("開場：還沒開盤、不能下單", await ev("document.getElementById('b-buy').disabled && document.getElementById('qi').innerText.includes('8/5')"), await ev(seen))
    await press("#b-next")
    ck("走一根：08:50，可以下單", "08:50" in await ev("document.getElementById('qi').innerText") and not await ev("document.getElementById('b-buy').disabled"))
    for tf in ("15", "30", "60", "D", "5"):
        await press(f"#tf [data-v='{tf}']")
        await pg.wait_for_timeout(120)
        ck(f"切到 {tf}：最後一根＝走到的地方，沒有偷看", await ev(leak), await ev("[PXAPP.list.at(-1),PXAPP.ch.getDataList().at(-1),PXAPP.G.S.i]"))
    for _ in range(5):
        await press("#b-next")
    ck("連走 5 根，圖跟時鐘一致", await ev(leak) and "09:15" in await ev("document.getElementById('qi').innerText"), await ev("document.getElementById('qi').innerText"))
    # 下單
    if phone:
        await press("#bar [data-s=trade]")
        ck("手機：停損停利從下面拉出來", await ev("document.getElementById('side').offsetHeight>200"))
        await shot("trade")
    await press("#side [data-w='拉回']")
    if phone:
        await press("#side .sec[id=s-trade] .x")
    await shot("flat")
    ep = await ev("PXAPP.G.B[PXAPP.G.S.i].o")
    await press("#b-sell")
    p = await ev("PXAPP.G.S.pos")
    ck("做空：下一根開盤成交、兩張、有理由", p and p["ep"] == ep and p["side"] == -1 and p["lots"] == 2 and p["why"] == "拉回", p)
    ck("圖上有成本、停損、停利三條線", await ev("PXAPP.ch.getOverlays({groupId:'line'}).length") == 3)
    await shot("pos")
    # 圖上拖停損
    if not phone:
        xy = await ev("(()=>{const r=document.getElementById('ch').getBoundingClientRect(),o=PXAPP.ch.getOverlays({id:'l-sl'})[0],y=PXAPP.ch.convertToPixel({value:o.points[0].value},{paneId:'candle_pane'}).y;return [r.left+300,r.top+y]})()")
        await pg.mouse.move(*xy)
        await pg.mouse.down()
        await pg.mouse.move(xy[0], xy[1] - 12, steps=4)
        await pg.mouse.up()
        await pg.wait_for_timeout(120)
        q = await ev("PXAPP.G.S.pos")
        ck("停損線可以拖，往後拉有記次數", q["sl"] > p["sl"] and q["loosen"] == 1, [p["sl"], q["sl"], q["loosen"]])
    else:
        cdp = await cx.new_cdp_session(pg)
        x, y = await ev("(()=>{const r=document.getElementById('ch').getBoundingClientRect(),o=PXAPP.ch.getOverlays({id:'l-sl'})[0];return [r.left+80,r.top+PXAPP.ch.convertToPixel({value:o.points[0].value},{paneId:'candle_pane'}).y]})()")
        for k, dy in (("touchStart", 0), ("touchMove", -6), ("touchMove", -14), ("touchMove", -20), ("touchEnd", 0)):
            await cdp.send("Input.dispatchTouchEvent", {"type": k, "touchPoints": [] if k == "touchEnd" else [{"x": x, "y": y + dy}]})
            await pg.wait_for_timeout(40)
        await pg.wait_for_timeout(150)
        q = await ev("PXAPP.G.S.pos")
        ck("手指拖停損線", q["sl"] > p["sl"], [p["sl"], q["sl"]])
    for _ in range(60):
        if await ev("!PXAPP.G.S.pos"):
            break
        await press("#b-next")
    t = await ev("PXAPP.G.S.trades[0]")
    ck("單子走完有記錄", bool(t) and sum(f["lots"] for f in t["fills"]) == 2, t)
    await shot("done1")
    # 畫圖：每個工具都畫得出來
    names = await ev("PT.TOOLS.flatMap(g=>g[1]).map(t=>[t[0],t[1],t[3]])")
    box = await ev("(()=>{const r=document.getElementById('ch').getBoundingClientRect();return [r.left,r.top,r.width,r.height]})()")
    vr = await ev("JSON.stringify(PXAPP.ch.getVisibleRange())")
    n0 = 0
    for k, name, n in names:
        if phone:
            await press("#bar [data-s=draw]")
        await press(f"#side [data-t={k}]")
        pts = [(box[0] + box[2] * (.15 + .11 * i), box[1] + 120 + (90 if i % 2 else 20) + 9 * i) for i in range(n)]
        if k == "brush":
            await pg.mouse.move(*pts[0])
            await pg.mouse.down()
            await pg.mouse.move(pts[0][0] + 60, pts[0][1] + 30, steps=5)
            await pg.mouse.up()
        else:
            for x, y in pts:
                if phone:
                    await pg.touchscreen.tap(x, y)
                    await pg.wait_for_timeout(320)
                else:
                    await pg.mouse.move(x - 5, y - 5)
                    await pg.mouse.click(x, y)
                    await pg.wait_for_timeout(260)
        await pg.wait_for_timeout(120)
        n1 = await ev("PXAPP.draws().length")
        ok = n1 == n0 + 1 and await ev("document.getElementById('tip').hidden")
        ck(f"畫「{name}」（{n} 下）", ok, [n0, n1, await ev("document.getElementById('tip').innerText")])
        if not ok:
            await pg.keyboard.press("Escape")
        n0 = await ev("PXAPP.draws().length")
        if k in ("pxW5", "pxFib", "pxChannel", "pxRR", "pxText"):
            await shot("draw_" + k)
        if k not in ("segment", "pxW5"):                          # 留兩個看切週期
            await press("#sel-x")
            n0 = await ev("PXAPP.draws().length")
    ck("手指／滑鼠畫圖時圖沒有被拖走", vr == await ev("JSON.stringify(PXAPP.ch.getVisibleRange())"), [vr, await ev("JSON.stringify(PXAPP.ch.getVisibleRange())")])
    ck("選到會跳出顏色和刪除，刪得掉", n0 == 2, n0)
    a = await ev("JSON.stringify(PXAPP.draws().map(d=>d.points))")
    await press("#tf [data-v='60']")
    await press("#tf [data-v='5']")
    ck("切週期再切回來，畫的線沒跑掉", a == await ev("JSON.stringify(PXAPP.draws().map(d=>d.points))"))
    # 指標：每個都開得起來、算得出數字
    inds = await ev("Object.values(PT.all).map(x=>[x.k,x.n,!!x.main,!!x.vol])")
    if phone:
        await press("#bar [data-s=ind]")
    await shot("ind")
    for k, name, main, vol in inds:
        if not await ev(f"PXAPP.cfg.ind.includes('{k}')"):
            await press(f"#side [data-k={k}]")
        await pg.wait_for_timeout(40)
        r = await ev(f"(()=>{{const i=PXAPP.ch.getIndicators({{id:'i_{k}'}})[0];return i&&[i.paneId,i.result.length===PXAPP.list.length,i.result.slice(-60).some(o=>o&&Object.values(o).some(v=>typeof v==='number'))]}})()")
        ck(f"指標「{name}」", bool(r) and r[1] and r[2] and (r[0] == "candle_pane") == main, [r, await ev("[PXAPP.cfg.ind,document.getElementById('side').dataset.s,document.getElementById('toast').innerText]")])
        if k in ("ichi", "st", "sar"):
            await shot("ind_" + k)
        if k not in ("ma", "macd", "kd"):
            await press(f"#side [data-k={k}]") if await ev(f"PXAPP.cfg.ind.includes('{k}')") else None
    ck("下面的格子有上限", await ev("PXAPP.cfg.ind.filter(k=>!PT.all[k].main).length") <= (2 if phone else 4))
    # 改參數
    if not await ev("PXAPP.cfg.ind.includes('ma')"):
        await press("#side [data-k=ma]")
    else:
        await press("#side [data-k=ma]")
        await press("#side [data-k=ma]")
    await pg.fill("#side .pr input[data-i='0']", "8")
    await pg.keyboard.press("Tab")
    await pg.wait_for_timeout(100)
    ck("均線參數改成 8", await ev("PXAPP.ch.getIndicators({id:'i_ma'})[0].calcParams[0]") == 8)
    if phone:
        await press("#side .sec[id=s-ind] .x")
    # 重新整理：回到同一根、單子和畫的線都在
    before = await ev("JSON.stringify([PXAPP.G.S.i,PXAPP.G.S.trades.length,PXAPP.draws().map(d=>[d.name,d.points])])")
    await pg.reload()
    await pg.wait_for_function("window.PXAPP && PXAPP.G && PXAPP.ch && PXAPP.ch.getDataList().length>100")
    await pg.wait_for_timeout(200)
    ck("重新整理接著跑，不會倒帶", before == await ev("JSON.stringify([PXAPP.G.S.i,PXAPP.G.S.trades.length,PXAPP.draws().map(d=>[d.name,d.points])])") and await ev(leak))
    # 斷網：做過的單不能不見
    net["off"] = True
    await pg.reload()
    await pg.wait_for_selector("#k-re")
    ck("資料抓不到：說還沒接上、單子留著", await ev("JSON.parse(localStorage.getItem('px-run')).S.trades.length") == 1 and "都還在" in await ev("document.getElementById('pop').innerText"))
    net["off"] = False
    errs[:] = [e for e in errs if "500" not in e and "接不回" not in e]
    await press("#k-re")
    await pg.wait_for_function("window.PXAPP && PXAPP.G && PXAPP.ch && PXAPP.ch.getDataList().length>100")
    ck("網路好了按「再試一次」就接回來", before == await ev("JSON.stringify([PXAPP.G.S.i,PXAPP.G.S.trades.length,PXAPP.draws().map(d=>[d.name,d.points])])"))
    # 跑完
    for _ in range(12):
        if await ev("PXAPP.G.done"):
            break
        await press("#b-skip")
    await pg.wait_for_timeout(200)
    txt = await ev("document.getElementById('pop').innerText")
    ck("跑完跳出結果、答案、隨便挑時間", "2024/08/05" in txt and "隨便挑時間" in txt and "做空" in txt, txt[:200])
    await shot("result")
    ck("成績送到伺服器", len(saved) == 1 and saved[0]["d0"] == "2024-08-05" and saved[0]["rnd"] == 0 and saved[0]["trades"][0]["base"] is not None, saved[:1])
    await press("#r-see")
    await shot("see")
    # 隨機題：不露日期、不露真價
    await press("#b-next") if await ev("PXAPP.G.q.rnd") else await press("#b-new")
    await press("#n-go")
    await pg.wait_for_function("PXAPP.G && PXAPP.G.q.rnd===1 && !PXAPP.G.done")
    await pg.wait_for_timeout(200)
    await press("#b-next")
    ck("隨機題：起點換算成 38,306、標題只寫第幾天", await ev("PXAPP.G.B[PXAPP.G.Q.start-1].c===38306 && /^第 1 天/.test(document.getElementById('qi').innerText)"), await ev(seen))
    ck("隨機題：軸和提示的日期都是「第幾天」", await ev("(()=>{const f=PXAPP.fmt,L=PXAPP.list;return [0,50,L.length-1].every(i=>['xAxis','crosshair','tooltip'].every(t=>{const x=f({timestamp:L[i].timestamp,type:t,template:'YYYY-MM-DD'});return /第 \\d 天|前 \\d+ 天/.test(x)&&!/\\d{4}|\\d\\//.test(x)}))})()"))
    await press("#tf [data-v='D']")
    await shot("daily")
    ck("隨機題日 K 也沒偷看", await ev(leak))
    await press("#tf [data-v='15']")
    await shot("random")
    # 2020 年的題目：碰到缺半盤的日子（2020-05-21）不出；正常的日子有量
    await press("#b-new")
    if not await ev("document.querySelector('#pop details').open"):
        await press("#pop summary")
    await pg.fill("#n-date", "2020-05-20")
    await press("#n-pick")
    ck("碰到 K 棒不完整的日子不出題、有說明", "K 棒不完整" in await ev("document.body.innerText") and await ev("!document.getElementById('pop').hidden"))
    await pg.fill("#n-date", "2020-06-15")
    await press("#n-pick")
    await pg.wait_for_function("PXAPP.G && PXAPP.G.q.d0==='2020-06-15' && !PXAPP.G.done")
    await pg.wait_for_timeout(200)
    ck("2020 年的題目：有量、量的指標可以選", await ev("PXAPP.G.hasVol && !document.querySelector('[data-k=vol]').disabled"), await ev("[PXAPP.G.q,PXAPP.G.hasVol]"))
    for k in ("vol", "vwap", "obv", "mfi"):
        if phone:
            await press("#bar [data-s=ind]")
        await press(f"#side [data-k={k}]")
        if phone:
            await press("#side .sec[id=s-ind] .x")
        r = await ev(f"(()=>{{const i=PXAPP.ch.getIndicators({{id:'i_{k}'}})[0];return !!i&&i.result.some(o=>o&&Object.values(o).some(v=>typeof v==='number'))}})()")
        ck(f"量的指標「{k}」", r)
    for _ in range(3):
        await press("#b-next")
    await shot("vol")
    # 走過但沒進場就換題：也要記，之後才不會當成新題
    k0 = len(saved)
    d1 = await ev("PXAPP.G.q.d0")
    # 存檔（12-22）以後的日子：接縫那天和兩個月以後
    for d0, n in (("2026-12-23", 1), ("2027-02-08", 3)):
        await press("#b-new")
        if not await ev("document.querySelector('#pop details').open"):
            await press("#pop summary")
        await pg.fill("#n-date", d0)
        await press("#n-pick")
        await pg.wait_for_function(f"PXAPP.G && PXAPP.G.q.d0==='{d0}' && !PXAPP.G.done && PXAPP.ch.getDataList().length>100")
        await press("#b-next")
        g = await ev("(()=>{const B=PXAPP.G.B;let miss=0;for(let i=1;i<B.length;i++)if(B[i].s!==B[i-1].s&&B[i].night===B[i-1].night)miss++;return {miss,vol:PXAPP.G.hasVol}})()")
        ck(f"{d0} 的題目：白天晚上一盤接一盤、有量", g["miss"] == 0 and g["vol"], g)
        await press("#tf [data-v='D']")
        t = await ev("PXAPP.list.slice(-45).map(b=>b.td)")
        want = sorted({r[0] for r in json.loads((FR / "practice-daily.json").read_text())} | {r[0] for r in PR.index(NOW)["daily"]})
        want = want[:want.index(d0) + 1][-45:]
        ck(f"{d0} 的日 K 一天不少", t == want and await ev(leak), [t[-8:], want[-8:]])
        await shot("after_" + d0)
        await press("#tf [data-v='15']")
    ck("走過沒進場也有記", len(saved) == k0 + 2 and saved[1]["d0"] == d1 and saved[1]["trades"] == [] and saved[0]["d0"] == "2026-12-23", [k0, len(saved), saved[0]["d0"]])
    # 沒登入：碰到結算換月的日子不出題；成績先留著，登入後存上去
    net["auth"], k0 = True, len(saved)
    await press("#b-new")
    if not await ev("document.querySelector('#pop details').open"):
        await press("#pop summary")
    await pg.fill("#n-date", "2027-02-15")
    await press("#n-pick")
    await pg.wait_for_selector("form input[type=password]")
    ck("碰到結算換月不出題、有說明", await ev("PXAPP.G.done && PXAPP.G.q.d0==='2027-02-08' && !document.getElementById('pop').hidden") and "結算換月" in await ev("document.body.innerText"))
    await press("form .cancel")
    await pg.wait_for_timeout(100)
    ck("沒登入：成績留在這台、有說明", len(saved) == k0 and await ev("JSON.parse(localStorage.getItem('px-wait')).length") == 1 and "還沒登入" in await ev("document.body.innerText"))
    await pg.reload()
    await pg.fill("form input[type=password]", "x")
    await press("form [type=submit]")
    await pg.wait_for_function("!localStorage.getItem('px-wait')")
    ck("登入後自動存上去", len(saved) == k0 + 1 and saved[0]["d0"] == "2027-02-08", [k0, len(saved)])
    errs[:] = [e for e in errs if "401" not in e]
    await pg.wait_for_selector("#n-go")
    await press("#n-go")
    await pg.wait_for_function("PXAPP.G && !PXAPP.G.done && PXAPP.ch.getDataList().length>100")
    # 自動跑、成績頁
    i0 = await ev("PXAPP.G.S.i")
    await press("#b-play")
    await pg.wait_for_timeout(2700)
    await press("#b-play")
    ck("自動跑會走、按停就停", await ev("PXAPP.G.S.i") > i0)
    for x in [{"id": f"t{i:07d}", "at": "2027-01-01 10:00", "d0": "2024-05-02", "n": 1, "k": 1.8, "rnd": 1, "seen": 0, "trades": [{"side": 1 if j else -1, "lots": 2, "et": 0, "ep": 38306, "fills": [], "pts": (i % 5) * 60 - 90, "base": -12, "loosen": j, "why": ["突破", "拉回"][j], "tf": 5} for j in (0, 1)]} for i in range(20)]:
        PR.save(x)
    await pg.reload()
    await pg.wait_for_function("window.PXAPP && PXAPP.G")
    await press("#b-rec")
    txt = await ev("document.getElementById('pop').innerText")
    ck("成績頁：一句結論＋分理由", "進場時機比隨便挑" in txt and "實際平均每筆" in txt and "突破" in txt and "40 筆" in txt, txt[:300])
    await shot("stats")
    await ev("document.querySelectorAll('#pop details').forEach(d=>{d.open=true})")
    txt = await ev("document.getElementById('pop').innerText")
    ck("每一題的清單：沒進場的寫沒進場", "沒進場" in txt and "NaN" not in txt and "undefined" not in txt and "・0 筆" not in txt, txt[-400:])
    ck("沒有左右捲動", await ev("document.documentElement.scrollWidth<=innerWidth"))
    small = await ev("[...document.querySelectorAll('#app *')].filter(e=>e.offsetParent&&e.children.length===0&&e.textContent.trim()&&parseFloat(getComputedStyle(e).fontSize)<13).map(e=>e.textContent.slice(0,20))")
    ck("沒有小於 13px 的字", not small, small[:5])
    ck("沒有錯誤訊息", not errs, errs[:4])
    await cx.close()


async def main():
    if OUT:
        OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for w in WIDTHS:
            try:
                await one(b, w)
            except Exception as e:     # noqa: BLE001
                import traceback
                ck(f"{w} 中途停住：{str(e)[:300]}（第 {[f.lineno for f in traceback.extract_tb(e.__traceback__) if f.filename == __file__][-1]} 行）", False)
        await b.close()
    print("全部通過" if not bad else f"沒過 {len(bad)} 項：{bad}")
    sys.exit(bool(bad))


if __name__ == "__main__":
    asyncio.run(main())
