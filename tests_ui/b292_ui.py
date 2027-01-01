"""B292 跑圖練習手機版：放大到整個螢幕、部位卡、下單張數、剛剛成交的字、連點保護（playwright；不用開伺服器）
python tests_ui/b292_ui.py [截圖資料夾] [chromium／webkit]"""
import asyncio
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.async_api import async_playwright

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else None
ENG = sys.argv[2] if len(sys.argv) > 2 else "chromium"
sys.argv[1:] = []                                      # b285_ui 也會讀參數，不要給它
sys.path.insert(0, str(Path(__file__).parent))
import b285_ui as U     # noqa: E402  共用：假的 API、讀檔

ck, bad = U.ck, U.bad
W, H = 402, 713                                        # iPhone 16 Pro 的 Safari，扣掉上面狀態列和下面網址列
TXT = "document.getElementById('{}').innerText"


async def site(b, theme="light", w=W, h=H, phone=True):
    """整個戰術中心（dashboard.html）＋裡面的跑圖練習"""
    cx = await b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, has_touch=phone, **({"is_mobile": phone} if ENG != "firefox" else {}))
    await cx.add_init_script(f"try{{localStorage.setItem('site_theme','{theme}')}}catch(e){{}}")
    pg = await cx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)[:300]))

    async def serve(r):
        u = urlparse(r.request.url)
        if u.hostname != "px.test":
            return await r.abort()
        if u.path == "/api/wave/practice":
            return await r.fulfill(json=U.PR.index(U.NOW))
        if u.path == "/api/wave/practice/bars":
            return await r.fulfill(json=U.PR.month(parse_qs(u.query)["m"][0], U.NOW))
        p = U.ROOT / "dashboard.html" if u.path == "/" else U.FR / "index.html" if u.path == "/regime/" else U.FR / u.path[len("/regime/static/"):] if u.path.startswith("/regime/static/") else U.ROOT / u.path.lstrip("/")
        if p.is_file():
            return await r.fulfill(body=p.read_bytes(), content_type=U.TYPE.get(p.suffix, "text/plain") + "; charset=utf-8")
        await r.fulfill(status=404, json={})
    await pg.route("**/*", serve)
    await pg.goto("http://px.test/")
    await pg.wait_for_function("typeof switchTab==='function'")
    return cx, pg, errs


async def frame(pg, want="!!window.PXAPP && !document.getElementById('pop').hidden"):
    for _ in range(100):
        f = next((x for x in pg.frames if "practice.html" in x.url), None)
        if f and await f.evaluate(want):
            return f
        await pg.wait_for_timeout(100)
    raise RuntimeError("跑圖練習沒有載入")


async def deal(pg, f, day=None, n=None):
    if n:
        await f.evaluate(f"document.querySelector(\"#n-n [data-v='{n}']\").click()")
    if day:
        await f.evaluate("document.querySelector('#pop details').open=true")
        await f.fill("#n-date", day)
        await f.evaluate("document.getElementById('n-pick').click()")
    else:
        await f.evaluate("document.getElementById('n-go').click()")
    await f.wait_for_function("PXAPP.G && !PXAPP.G.done && PXAPP.ch.getDataList().length>100 && document.getElementById('pop').hidden")
    await pg.wait_for_timeout(250)


async def shot(pg, n):
    if OUT:
        await pg.wait_for_timeout(700)
        await pg.screenshot(path=str(OUT / f"b292_{ENG}_{n}.png"))


FULL = "(()=>{const r=document.querySelector('iframe[data-pxf]');if(!r)return null;const b=r.getBoundingClientRect(),e=document.elementFromPoint(innerWidth/2,innerHeight-4);return [b.left,b.top,b.width,b.height,innerWidth,innerHeight,e===r,document.elementFromPoint(innerWidth/2,4)===r]})()"


async def phone(b, theme):
    t = f"[{ENG} {theme}] "
    cx, pg, errs = await site(b, theme)
    await pg.evaluate("switchTab('practice')")
    f = await frame(pg)
    ev = f.evaluate
    ck(t + "預設一題 10 天、停損自動", await ev("PXAPP.cfg.n===10 && PXAPP.cfg.stop==='auto'"))
    await shot(pg, f"{theme}_0start")
    await deal(pg, f, "2024-07-02")
    a = await pg.evaluate(FULL)
    ck(t + "出題後蓋滿整個螢幕，網站的標題和底下那排都不見", a and a[0] == 0 and a[1] == 0 and abs(a[2] - a[4]) < 1 and abs(a[3] - a[5]) < 1 and a[6] and a[7], a)
    ck(t + "圖至少占螢幕一半", await ev("document.getElementById('box').offsetHeight/innerHeight") > .5, await ev("[document.getElementById('box').offsetHeight,innerHeight]"))
    ck(t + "還沒開盤：寫按下一根開始", "按「下一根」開始" in await ev(TXT.format("ev")))
    for _ in range(14):
        await f.tap("#b-next")
    ck(t + "上面兩行：開高低收、四條均線，沒有被切掉", await ev("(()=>{const d=[...document.querySelectorAll('#lg>div')];return d.length===2&&/開.*高.*低.*收/.test(d[0].innerText.replace(/\\n/g,' '))&&d[1].children.length===4&&d.every(x=>x.scrollWidth<=x.clientWidth+1)})()"), await ev("document.getElementById('lg').innerText+[...document.querySelectorAll('#lg>div')].map(x=>[x.scrollWidth,x.clientWidth])"))
    await shot(pg, f"{theme}_1flat")
    ck(t + "空手：寫空手、按鈕寫張數和停損多遠", "空手" in await ev(TXT.format("st")) and "做多 2 張" in await ev(TXT.format("b-buy")) and "停損約" in await ev(TXT.format("b-sell")), await ev(TXT.format("bar")))
    await f.tap("#st [data-lot='1']")
    ck(t + "按 1 張：按鈕跟著變", "做空 1 張" in await ev(TXT.format("b-sell")))
    await f.tap("#st [data-lot='2']")
    px = await ev("PXAPP.G.B[PXAPP.G.S.i].o")
    await f.tap("#b-sell")
    await ev("document.getElementById('b-flat').click()")           # 連點第二下
    await ev("document.getElementById('b-half').click()")
    p = await ev("PXAPP.G.S.pos")
    ck(t + "連點兩下做空：只進場、沒有馬上平掉", p and p["side"] == -1 and p["left"] == 2 and p["ep"] == px, p)
    s = await ev(TXT.format("st"))
    ck(t + "部位卡：空 2 張、成本、停損", "空 2 張" in s and f"{px:,}" in s and "停損" in s, s)
    ck(t + "寫剛剛成交多少", f"做空 2 張，{px:,} 成交" in await ev(TXT.format("ev")), await ev(TXT.format("ev")))
    await shot(pg, f"{theme}_2pos")
    await f.tap("#b-next")
    await pg.wait_for_timeout(600)
    if await ev("!!PXAPP.G.S.pos && PXAPP.G.S.pos.left===2"):
        await f.tap("#b-half")
        ck(t + "先平 1 張：剩 1 張", "空 1 張" in await ev(TXT.format("st")), await ev(TXT.format("bar")))
        await shot(pg, f"{theme}_3half")
        await pg.wait_for_timeout(600)
    if await ev("!!PXAPP.G.S.pos"):
        await f.tap("#b-flat")
        await ev("document.getElementById('b-sell').click()")       # 連點第二下
        ck(t + "連點兩下平倉：沒有反手做空", await ev("!PXAPP.G.S.pos"))
    r = await ev("PXAPP.G.S.trades.at(-1)")
    say = await ev(TXT.format("ev"))
    ck(t + "平倉：寫這筆合計賺賠，圖上跟累計是同一個數字", "這筆" in say and await ev("(()=>{const t=PXAPP.G.S.trades.at(-1),o=PXAPP.ch.getOverlays({groupId:'mark'}).at(-1).extendData.outs.at(-1).text;return o.endsWith(PT.sg(t.pts))&&document.getElementById('ev').innerText.includes(PT.sg(t.pts))})()"), [say, r])
    await pg.wait_for_timeout(600)
    for side in ("#b-buy", "#b-sell", "#b-buy"):
        for _ in range(3):
            await f.tap("#b-next")
        await pg.wait_for_timeout(560)
        if await ev("document.getElementById('b-buy').hidden||document.getElementById('b-buy').disabled"):
            continue
        await f.tap(side)
        for _ in range(4):
            await f.tap("#b-next")
        await pg.wait_for_timeout(560)
        if await ev("!!PXAPP.G.S.pos") and side != "#b-buy":
            await f.tap("#b-flat")
            await pg.wait_for_timeout(560)
    await shot(pg, f"{theme}_4many")
    await f.tap("#st [data-log]")
    await pg.wait_for_timeout(150)
    ck(t + "點賺賠：每一筆的張數、進出價", await ev("document.getElementById('s-log').offsetHeight>100") and "進場" in await ev(TXT.format("s-log")), await ev(TXT.format("s-log")))
    await shot(pg, f"{theme}_5log")
    await ev("document.querySelector('#s-log .x').click()")
    await f.tap("#bar [data-s=trade]")
    await shot(pg, f"{theme}_6trade")
    await ev("[...document.querySelectorAll('#side .x')].find(x=>x.offsetParent).click()")
    small = await ev("[...document.querySelectorAll('#app *')].filter(e=>e.offsetParent&&e.children.length===0&&e.textContent.trim()&&parseFloat(getComputedStyle(e).fontSize)<13).map(e=>e.textContent.slice(0,20))")
    ck(t + "沒有小於 13px 的字", not small, small[:5])
    ck(t + "按鈕沒有擠出去、字沒有被切掉", await ev("[...document.querySelectorAll('#bar button,#top button')].every(b=>!b.offsetWidth||(b.scrollWidth<=b.offsetWidth+1&&b.getBoundingClientRect().right<=innerWidth+.5&&b.getBoundingClientRect().left>=-.5))"), await ev("[...document.querySelectorAll('#bar button,#top button')].filter(b=>b.offsetWidth&&b.scrollWidth>b.offsetWidth+1).map(b=>b.innerText)"))
    ck(t + "部位卡一行放得下", await ev("document.getElementById('st').scrollWidth<=document.getElementById('st').clientWidth+1"))
    for tf in ("60", "D"):
        await f.tap(f"#tf [data-v='{tf}']")
        await shot(pg, f"{theme}_7tf{tf}")
    await f.tap("#tf [data-v='5']")
    await f.tap("#b-play")
    ck(t + "自動跑的時候可以換速度", await ev("!document.getElementById('b-spd').hidden && document.getElementById('b-skip').hidden"))
    await f.tap("#b-play")
    # 離開、再放大
    await f.tap("#b-full")
    ck(t + "按離開：網站的選單回來", await pg.evaluate("!document.querySelector('iframe[data-pxf]') && !!document.elementFromPoint(innerWidth/2,innerHeight-10).closest('#ap-tabbar')") and await ev(TXT.format("b-full")) == "放大")
    await shot(pg, f"{theme}_8exit")
    await f.tap("#b-next")
    ck(t + "離開以後繼續走圖：不會自己又放大", await pg.evaluate("!document.querySelector('iframe[data-pxf]')"))
    await f.tap("#b-full")
    ck(t + "再按放大", bool(await pg.evaluate(FULL)))
    # 橫著拿
    await pg.set_viewport_size({"width": 874, "height": 360})
    await pg.wait_for_timeout(300)
    ck(t + "橫著拿：圖在左、下單在右，沒有東西跑出去", await ev("(()=>{const r=id=>document.getElementById(id).getBoundingClientRect();return r('box').right<=r('bar').left+1&&r('box').height>200&&r('bar').bottom<=innerHeight+1&&document.getElementById('bar').scrollHeight<=document.getElementById('bar').clientHeight+1})()"), await ev("['box','bar'].map(i=>{const r=document.getElementById(i).getBoundingClientRect();return [r.left,r.top,r.right,r.bottom]})"))
    await shot(pg, f"{theme}_9land")
    ck(t + "沒有錯誤", not [e for e in errs if "px" in e.lower() or "practice" in e.lower()], errs[:4])
    await cx.close()


async def nested(b):
    """從大盤解析打開（蓋滿的內頁，外面兩層）也要撐滿"""
    t = f"[{ENG} 大盤解析] "
    cx, pg, errs = await site(b)
    await pg.evaluate("switchTab('regime')")
    rf = None
    for _ in range(100):
        rf = next((x for x in pg.frames if x.url.endswith("/regime/")), None)
        if rf and await rf.evaluate("!!(document.getElementById('wv-practice-btn')||{}).onclick"):
            break
        await pg.wait_for_timeout(100)
    await rf.evaluate("parent.switchTab=()=>{throw new Error('x')}; document.getElementById('wv-practice-btn').click()")
    f = await frame(pg)
    await deal(pg, f, "2024-07-02")
    a = await pg.evaluate(FULL)
    ck(t + "兩層都撐滿，「回大盤解析」那條也蓋掉", a and abs(a[3] - a[5]) < 1 and await f.evaluate("innerHeight") == a[5], [a, await f.evaluate("innerHeight")])
    await shot(pg, "nested")
    await f.tap("#b-full")
    ck(t + "離開後「回大盤解析」還在", await rf.evaluate("document.querySelector('#wv-practice-x').getBoundingClientRect().height>20 && document.elementFromPoint(60,30).closest('#wv-practice-x,.sc-bar')!==null"))
    await cx.close()


async def old_settings(b):
    """以前存過設定的人：換成新的預設一次；之後自己改的不動；做到一半的舊題目接得回來"""
    cx, pg, errs = await U.page(b, W, [])
    ev = pg.evaluate
    await ev("localStorage.setItem('px-set',JSON.stringify({n:5,stop:'k3',lots:2,tf:5}))")
    await pg.reload()
    await pg.wait_for_function("window.PXAPP && !document.getElementById('pop').hidden")
    ck(f"[{ENG}] 舊設定換成 10 天、停損自動", await ev("PXAPP.cfg.n===10&&PXAPP.cfg.stop==='auto'"))
    await ev("document.querySelector(\"#n-n [data-v='20']\").click()")
    await ev("document.getElementById('n-go').click()")
    await pg.wait_for_function("PXAPP.G && PXAPP.ch.getDataList().length>100")
    ck(f"[{ENG}] 一題 20 天", await ev("PXAPP.G.Q.days.length") == 20 and "共 20 天" in await ev(TXT.format("qi")))
    await ev("document.querySelector(\"#t-stop\").value='k3';document.querySelector('#t-stop').dispatchEvent(new Event('change',{bubbles:true}))")
    await pg.reload()
    await pg.wait_for_function("window.PXAPP && PXAPP.G && PXAPP.ch")
    ck(f"[{ENG}] 自己改回最近 3 根、20 天：重新整理不會被改掉", await ev("PXAPP.cfg.stop==='k3'&&PXAPP.cfg.n===20"))
    ck(f"[{ENG}] 不在網站裡面：沒有放大按鈕", await ev("document.getElementById('b-full').hidden"))
    for _ in range(80):
        if await ev("PXAPP.G.done"):
            break
        await ev("document.getElementById('b-skip').click()")
        await pg.wait_for_timeout(20)
    await pg.wait_for_timeout(300)
    ck(f"[{ENG}] 20 天跑完存得進去", any(r["n"] == 20 for r in U.PR.runs()))
    ck(f"[{ENG}] 沒有錯誤訊息", not errs, errs[:3])
    await cx.close()


async def desktop(b):
    cx, pg, errs = await site(b, "light", 1440, 900, False)
    await pg.evaluate("switchTab('practice')")
    f = await frame(pg)
    await deal(pg, f, "2024-07-02")
    for _ in range(14):
        await pg.keyboard.press("ArrowRight")
    await pg.keyboard.press("ArrowDown")
    for _ in range(3):
        await pg.keyboard.press("ArrowRight")
    ck("[電腦] 不會蓋滿螢幕、沒有放大按鈕", await pg.evaluate("!document.querySelector('iframe[data-pxf]')") and await f.evaluate("document.getElementById('b-full').hidden"))
    ck("[電腦] 部位卡有張數", "張" in await f.evaluate(TXT.format("st")))
    await shot(pg, "desk_pos")
    await pg.keyboard.press("ArrowUp")
    await shot(pg, "desk_flat")
    await cx.close()


async def main():
    if OUT:
        OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        b = await getattr(p, ENG).launch()
        for name, job in (("light", lambda: phone(b, "light")), ("dark", lambda: phone(b, "dark")), ("nested", lambda: nested(b)), ("old", lambda: old_settings(b)), *((("desk", lambda: desktop(b)),) if ENG == "chromium" else ())):
            try:
                await job()
            except Exception as e:     # noqa: BLE001
                import traceback
                traceback.print_exc()
                ck(f"{name} 中途停住：{str(e)[:300]}", False)
        await b.close()
    print("全部通過" if not bad else f"沒過 {len(bad)} 項：{bad}")
    sys.exit(bool(bad))


if __name__ == "__main__":
    asyncio.run(main())
