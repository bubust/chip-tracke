"""B291 跑圖練習：鍵盤操作、往回看、波浪對照（playwright；不用開伺服器，網頁檔直接從資料夾讀）
python tests_ui/b291_ui.py [截圖資料夾] [寬度 1440／390]"""
import asyncio
import json
import re
import sys
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).parent))
import b285_ui as U     # noqa: E402  共用：假的 API、讀檔

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else None
WIDTHS = [int(sys.argv[2])] if len(sys.argv) > 2 else [1440, 390]
ck, bad = U.ck, U.bad
SNAP = "JSON.stringify([PXAPP.G.S, PXAPP.draws()])"
SEE = "JSON.stringify([PXAPP.list.at(-1), PXAPP.list.length, PXAPP.W && [PXAPP.W.t, PXAPP.W.p, PXAPP.W.act], document.getElementById('qi').innerText, document.getElementById('s-wave').innerText])"
WAVE = "(()=>{const o=PXAPP.ch.getOverlays({id:'w-now'})[0];return o&&o.extendData})()"


async def pick(pg, day, ev):
    await pg.evaluate("document.getElementById('b-new').click()")
    await pg.evaluate("document.querySelector(\"#n-n [data-v='3']\").click()")
    await pg.evaluate("document.querySelector('#pop details').open=true")
    await pg.fill("#n-date", day)
    await pg.evaluate("document.getElementById('n-pick').click()")
    await pg.wait_for_function(f"PXAPP.G && PXAPP.G.q.d0==='{day}' && PXAPP.ch.getDataList().length>100 && document.getElementById('pop').hidden")
    await pg.wait_for_timeout(150)


async def one(b, w):
    phone = w < 900
    tag = f"[{w}] "
    cx, pg, errs = await U.page(b, w, [])
    ev = pg.evaluate

    async def shot(n):
        if OUT:
            await pg.wait_for_timeout(200)
            await pg.screenshot(path=str(OUT / f"b291_{w}_{n}.png"))

    async def key(*ks):
        for k in ks:
            await pg.keyboard.press(k)
            await pg.wait_for_timeout(50)
    await shot("start")
    await pick(pg, "2024-08-05", ev)
    ms = await ev("(()=>{const t=performance.now();PW.build(PXAPP.G.W.B,[],1,0);return performance.now()-t})()")
    ck(tag + "數浪開場只算一次，不到半秒", ms < 500, ms)
    ck(tag + "圖上有浪名和作廢線", await ev(f"(()=>{{const e={WAVE};return e.pts.length>1&&e.inv>0&&e.pts.at(-1).tent}})()"), await ev(WAVE))
    # ── 往回看 ──
    await key("ArrowRight", "ArrowRight", "ArrowRight")
    ck(tag + "→ 走三根：09:00", "09:00" in await ev("document.getElementById('qi').innerText"), await ev("document.getElementById('qi').innerText"))
    await ev("(()=>{const L=PXAPP.list,p=[L.at(-30),L.at(-1)].map(b=>({timestamp:b.timestamp,value:b.high}));PXAPP.addDraw({name:'segment',points:p})})()")
    ck(tag + "先畫一條線到最新那根", await ev("PXAPP.draws().length") == 1)
    snaps, s0 = [await ev(SEE)], await ev(SNAP)
    for _ in range(4):
        await key("ArrowLeft")
        snaps.append(await ev(SEE))
    ck(tag + "← 四次：每次都不一樣、時間往回", len(set(snaps)) == 5 and await ev("PXAPP.view<PXAPP.G.S.i"), snaps[-1][:200])
    ck(tag + "回看時圖上最後一根＝當時那根", await ev("PXAPP.ch.getDataList().at(-1).close===PXAPP.G.B[PXAPP.view-1].c && PXAPP.ch.getDataList().length===PXAPP.list.length"))
    ck(tag + "回看時不能按做多做空", await ev("document.getElementById('b-buy').hidden && !document.getElementById('b-now').hidden"))
    await shot("back")
    if not phone:
        await key("ArrowUp")
        ck(tag + "回看時按 ↑：回到現在、沒有下單", await ev("PXAPP.view===null && !PXAPP.G.S.pos && !PXAPP.G.S.ord") and s0 == await ev(SNAP))
        await key("ArrowLeft", "ArrowLeft", "ArrowLeft", "ArrowLeft")
    for i in range(4):
        await key("ArrowRight")
        got = await ev(SEE)
        ck(tag + f"→ 走回來第 {i + 1} 步，跟剛才一模一樣", got == snaps[3 - i], [got[:300], snaps[3 - i][:300]])
    ck(tag + "回到現在，單子和時鐘沒動", s0 == await ev(SNAP) and await ev("PXAPP.view===null"))
    await key("ArrowLeft", "ArrowLeft", "ArrowLeft", "ArrowLeft")
    for _ in range(12):                                             # 按住 → 不放
        await pg.keyboard.down("ArrowRight")
    await pg.keyboard.up("ArrowRight")
    await pg.wait_for_timeout(60)
    ck(tag + "按住 → 走回來：停在現在，沒有衝過去；畫的線也沒跑掉", s0 == await ev(SNAP) and await ev("PXAPP.view===null"), await ev("[PXAPP.view,PXAPP.G.S.i]"))
    i0 = await ev("PXAPP.G.S.i")
    await key("ArrowRight")
    ck(tag + "放開再按一次 →：才走新的一根", await ev("PXAPP.G.S.i") == i0 + 1)
    await ev("PXAPP.ch.removeOverlay({groupId:'draw'})")
    # ── ↑↓ ──（換平靜一點的日子，8/5 那種一進場就停損）
    await pick(pg, "2024-07-02", ev)
    await key("ArrowRight", "ArrowRight", "ArrowRight")
    await key("ArrowUp")
    p = await ev("PXAPP.G.S.pos")
    ck(tag + "空手按 ↑＝做多，記下第幾浪", p and p["side"] == 1 and p["w"]["n"] and p["w"]["d"] in (1, -1) and p["w"]["r"] in (0, 1, 2), p)
    i0 = await ev("PXAPP.G.S.i")
    await key("ArrowUp")
    ck(tag + "有多單再按 ↑：不加碼、不往前走", await ev("PXAPP.G.S.i") == i0 and await ev("PXAPP.G.S.pos.lots") == 2)
    await shot("long")
    await key("ArrowLeft")
    ck(tag + "回看時不畫停損線，記號只到當時", await ev("PXAPP.ch.getOverlays({groupId:'line'}).length===0 && PXAPP.ch.getOverlays({groupId:'mark'}).length===0"))
    await key("ArrowRight")
    ck(tag + "回到現在，三條線回來", await ev("PXAPP.ch.getOverlays({groupId:'line'}).length") == 3)
    if await ev("!!PXAPP.G.S.pos"):
        await pg.keyboard.down("ArrowDown")                         # 按住不放：會一直重複送
        for _ in range(6):
            await pg.keyboard.down("ArrowDown")
        await pg.keyboard.up("ArrowDown")
        await pg.wait_for_timeout(60)
        ck(tag + "按住 ↓：多單平掉，沒有反手做空", await ev("!PXAPP.G.S.pos && !PXAPP.G.S.ord && PXAPP.G.S.trades.length===1 && PXAPP.G.S.i") == i0 + 1, await ev(SNAP))
    ck(tag + "成交單有記浪", await ev("!!PXAPP.G.S.trades[0].w.n"))
    await key("ArrowDown")
    ck(tag + "空手按 ↓＝做空", await ev("PXAPP.G.S.pos && PXAPP.G.S.pos.side") == -1)
    if not phone:
        ck(tag + "平倉鍵寫 ↑", await ev("document.getElementById('b-flat').dataset.key") == "↑")
    if await ev("!!PXAPP.G.S.pos"):
        await key("ArrowUp")
        ck(tag + "空單按 ↑＝平倉", await ev("!PXAPP.G.S.pos && PXAPP.G.S.trades.length===2"))
    # ── 選過停損再按方向鍵 ──
    if not phone:
        n0 = await ev("PXAPP.G.S.trades.length")                  # 進場那根就碰到停損也算有下到單
        await pg.select_option("#t-stop", "wv")
        await pg.focus("#t-stop")
        await key("ArrowUp")
        ck(tag + "選完停損接著按 ↑：是做多，不是改選單", await ev("PXAPP.cfg.stop") == "wv" and await ev("(PXAPP.G.S.pos || PXAPP.G.S.trades.at(-1)).side") == 1 and await ev("PXAPP.G.S.trades.length+(PXAPP.G.S.pos?1:0)") == n0 + 1, await ev("[PXAPP.cfg.stop,PXAPP.G.S]"))
        if await ev("!!PXAPP.G.S.pos"):
            await key("ArrowDown")
        await pg.keyboard.press("Shift+ArrowLeft")
        ck(tag + "Shift＋← 留給圖表左右移，不算回看", await ev("PXAPP.view===null"))
    # ── 各週期 ──
    for tf in ("15", "30", "60", "D", "5"):
        await ev(f"document.querySelector(\"#s-wave [data-wtf='{tf}']\").click()")
        await pg.wait_for_timeout(120)
        e = await ev(WAVE)
        ck(tag + f"{tf}：浪的每個點都在 K 棒的高低點上", bool(e) and await ev(f"(()=>{{const e={WAVE},m=new Map(PXAPP.list.map(b=>[b.timestamp,b]));return e.pts.at(-1).p===PXAPP.W.p.pts.at(-1).p&&e.pts.filter(p=>p.disp).length<=PXAPP.W.p.pts.length&&e.pts.at(-1).disp===PXAPP.W.p.pts.at(-1).disp&&e.pts.every(p=>m.has(p.ts)&&p.p===(p.top?m.get(p.ts).high:m.get(p.ts).low))}})()"), e)
        await shot("tf" + tf)
        a = await ev(SEE)
        await key("ArrowLeft", "ArrowRight")
        ck(tag + f"{tf}：← → 回到原樣", a == await ev(SEE))
    t = await ev("(()=>{const t=performance.now();dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft'}));dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight'}));return performance.now()-t})()")
    ck(tag + "← → 夠快（兩下不到 0.3 秒）", t < 300, t)
    ck(tag + "自動數浪不會存進畫的線", await ev("PXAPP.draws().length") == 0 and "pxWave" not in await ev("localStorage.getItem('px-run')"))
    if phone:
        await pg.tap("#bar [data-s=wave]")
        await pg.wait_for_timeout(150)
        ck(tag + "手機：波浪從下面拉出來", await ev("document.getElementById('s-wave').offsetHeight>150 && document.getElementById('s-draw').offsetHeight===0"))
        ck(tag + "手機：下面六顆按鈕沒有擠出去", await ev("[...document.querySelectorAll('#bar button')].every(b=>!b.offsetWidth||(b.scrollWidth<=b.offsetWidth+1&&b.getBoundingClientRect().right<=innerWidth))"))
        await shot("sheet")
    await ev("document.getElementById('w-more').open=true")
    await pg.wait_for_timeout(60)
    await key("ArrowRight")
    ck(tag + "小抄打開後走一根還是開著", await ev("document.getElementById('w-more').open"))
    await shot("more")
    await ev("document.querySelector('#s-wave [data-wv]').click()")
    ck(tag + "關掉：圖上和旁邊都收起來", await ev("!PXAPP.ch.getOverlays({id:'w-now'}).length") and "先自己數" in await ev("document.getElementById('s-wave').innerText"))
    await pg.reload()
    await pg.wait_for_function("window.PXAPP && PXAPP.G && PXAPP.ch && PXAPP.ch.getDataList().length>100")
    ck(tag + "重新整理：還是關著", await ev("PXAPP.cfg.wave===false && !PXAPP.ch.getOverlays({id:'w-now'}).length"))
    await ev("document.querySelector('#s-wave [data-wv]').click()")
    ck(tag + "再打開就有", await ev(f"!!{WAVE}"))
    # ── 跑完：結果和成績 ──
    for _ in range(40):
        if await ev("PXAPP.G.done"):
            break
        await ev("document.getElementById('b-skip').click()")
        await pg.wait_for_timeout(30)
    r = await ev("document.getElementById('pop').innerText")
    ck(tag + "結果寫在第幾浪進場", "做" in r and any(x in r for x in ("浪順著做", "浪反著做", "複雜整理")), r[:400])
    await ev("document.getElementById('r-see').click()")
    await key("ArrowLeft")
    ck(tag + "跑完還能往回看", await ev("PXAPP.view!==null"))
    await key("ArrowRight")
    # ── 隨機題：成績照第 3 浪規則分開算，重新整理後還在 ──
    await ev("document.getElementById('b-new').click()")
    await ev("document.getElementById('n-go').click()")
    await pg.wait_for_function("PXAPP.G && PXAPP.G.q.rnd && !PXAPP.G.done && document.getElementById('pop').hidden")
    await key("ArrowRight", "ArrowRight", "ArrowUp")
    await key("ArrowLeft", "ArrowLeft", "ArrowLeft", "ArrowLeft")
    x = await ev("document.getElementById('qi').innerText+document.getElementById('side').innerText")
    ck(tag + "隨機題往回看不會露出日期", "天" in x and "往回看" in x and not re.search(r"20\d\d[/-]|\d+/\d+ ", x), x[:300])
    for _ in range(60):
        if await ev("PXAPP.G.done"):
            break
        await ev("document.getElementById('b-skip').click()")
        await pg.wait_for_timeout(30)
    await pg.wait_for_timeout(200)
    await pg.reload()
    await pg.wait_for_function("window.PXAPP && !document.getElementById('pop').hidden")
    await ev("document.getElementById('b-rec').click()")
    ck(tag + "成績有「照你的第 3 浪規則」", "照你的第 3 浪規則" in await ev("document.getElementById('pop').innerText"), await ev("document.getElementById('pop').innerText"))
    await shot("score")
    ck(tag + "沒有橫向捲動", await ev("document.documentElement.scrollWidth<=innerWidth"))
    ck(tag + "沒有錯誤訊息", not errs, errs[:3])
    await cx.close()


async def shell(b):
    """嵌在戰術中心裡：切到跑圖練習、重新整理，都不用先點圖就能按鍵盤"""
    cx = await b.new_context(viewport={"width": 1440, "height": 900})
    pg = await cx.new_page()
    from urllib.parse import urlparse

    async def serve(r):
        u = urlparse(r.request.url)
        if u.hostname != "px.test":
            return await r.abort()
        if u.path == "/api/wave/practice":
            return await r.fulfill(json=U.PR.index(U.NOW))
        p = U.ROOT / "dashboard.html" if u.path == "/" else U.FR / u.path[len("/regime/static/"):] if u.path.startswith("/regime/static/") else U.ROOT / u.path.lstrip("/")
        if p.is_file():
            return await r.fulfill(body=p.read_bytes(), content_type=U.TYPE.get(p.suffix, "text/plain") + "; charset=utf-8")
        await r.fulfill(status=404, json={})
    await pg.route("**/*", serve)
    await pg.goto("http://px.test/")
    await pg.wait_for_function("typeof switchTab==='function'")
    await pg.evaluate("switchTab('practice')")
    f = None
    for _ in range(60):
        f = next((x for x in pg.frames if "practice.html" in x.url), None)
        if f and await f.evaluate("!!window.PXAPP && !document.getElementById('pop').hidden"):
            break
        await pg.wait_for_timeout(100)
    await pick(f, "2024-08-05", f.evaluate)
    await pg.evaluate("switchTab('watchlist')")
    await pg.evaluate("document.querySelector('button').focus()")
    await pg.evaluate("switchTab('practice')")
    await pg.wait_for_timeout(120)
    i = await f.evaluate("PXAPP.G.S.i")
    await pg.keyboard.press("ArrowRight")
    ck("[戰術中心] 切回這一頁，直接按 → 就會走", await f.evaluate("PXAPP.G.S.i") == i + 1, await pg.evaluate("document.activeElement.id"))
    await f.evaluate("location.reload()")
    for _ in range(60):
        await pg.wait_for_timeout(100)
        f = next((x for x in pg.frames if "practice.html" in x.url), None)
        if f and await f.evaluate("!!(window.PXAPP && PXAPP.G && PXAPP.ch && PXAPP.ch.getDataList().length>100)"):
            break
    i = await f.evaluate("PXAPP.G.S.i")
    await pg.keyboard.press("ArrowRight")
    ck("[戰術中心] 重新整理後直接按 → 就會走", await f.evaluate("PXAPP.G.S.i") == i + 1, await pg.evaluate("document.activeElement.id"))
    await cx.close()


async def main():
    if OUT:
        OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for w in WIDTHS:
            await one(b, w)
            if w > 900:
                await shell(b)
        await b.close()
    print("全部通過" if not bad else f"沒過 {len(bad)} 項：{json.dumps(bad, ensure_ascii=False)}")
    sys.exit(bool(bad))


if __name__ == "__main__":
    asyncio.run(main())
