"""B263 看盤圖、B267 一次只講一筆＋看圖教學（playwright，不用開伺服器；圖表元件要連網）：python tests_ui/b263_ui.py 盯盤樣本.json 截圖資料夾
樣本＝{"index": /api/wave/watch 的回應, "days": {日期: /api/wave/watch/day 的回應}}。看進出場標記對不對得到 K 棒、播放時不會先露出後面的單、手機不會橫向捲動"""
import asyncio
import json
import re
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
LIVE, OUT = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2])
fails = []
# 每筆：進場價＝那根開盤（±1 點四捨五入；FANNY 是她寫的價，在那根高低之間就好）、出場價在那根高低之間、標記的時間都有 K 棒
CHECK = r"""() => { const s = __watch.state, B = s.bars, T = new Set(B.map(b => b.time)), bad = [];
  s.TR.forEach(t => { const her = t.who === 'fanny'; if (her ? t.e > B[t.a].high + 1 || t.e < B[t.a].low - 1 : Math.abs(B[t.a].open - t.e) > 1) bad.push(['進場價', s.day, t.who, t.e, B[t.a].open]); if (t.b != null && !t.old && (t.x > B[t.b].high + 1 || t.x < B[t.b].low - 1)) bad.push(['出場價', s.day, t.who, t.x, B[t.b].low, B[t.b].high]); });
  const p = __watch.shapes() || { flags: [], nums: [], runs: [], tags: [] }, m = [...p.flags, ...p.nums, ...p.runs, ...(p.now ? [p.now] : [])];      // 圖上畫的：都要對到 K 棒、不能先露出後面的
  m.forEach(q => { if (!(q.i >= 0 && q.i < s.pos)) bad.push(['先露出後面的', q.i, s.pos]); }); if (p.box && p.box.z >= s.pos) bad.push(['區塊畫到後面去了', p.box.z]);
  const t = s.TR[s.sel], end = t && t.b != null && t.b < s.pos; if (t && !end && p.flags.length > 1) bad.push(['還沒出場就寫結果']); if (t && end && s.L < 0 && p.flags.length !== 2) bad.push(['出場了沒寫結果', t.who]);
  const tl = document.querySelector('#tiles'); if (t && !tl.hidden && !end && (t.b != null || s.pos < s.n) && /結果\s*[賺賠]/.test(tl.innerText)) bad.push(['四格先露出結果']);
  const num = (id, re) => { const m = re.exec(document.querySelector(id).textContent); return m && +m[1].replace(/,/g, ''); }, sum = v => Math.abs(v.reduce((a, q) => a + q.pts, 0));
  if (s.L < 0) { const w = s.TR.filter(q => (s.who === 'all' || q.who === s.who) && (!q.old || s.who === 'fanny')), dn = w.filter(q => q.b != null && q.b < s.pos || s.pos >= s.n && q.x != null), z = num('#sum', /(\d+) 筆做完/), z2 = num('#sum', /合計[賺賠] ([\d,]+)/);      // 跑圖時：標題、合計、清單都只能講已經出場的
    if (z !== null && z !== dn.length || z2 !== null && z2 !== sum(dn)) bad.push(['清單先講合計', z, z2]);
    if (!t) { const x = num('#head', /(\d+) 筆/), y = num('#head', /合計[賺賠] ([\d,]+)/); if (s.pos < s.n && x !== null && s.TR.every(q => !q.old) && x !== w.filter(q => q.a < s.pos).length) bad.push(['標題先講筆數', x]); if (y !== null && y !== sum(dn)) bad.push(['標題先講合計', y]); }
    document.querySelectorAll('#list button[data-i]').forEach(e => { const q = s.TR[+e.dataset.i], p = e.querySelector('.pt'); if (p && q.b != null && q.b >= s.pos) bad.push(['清單先講結果', q.who, p.textContent]); }); }
  return { bad, n: s.TR.length, m: m.length, day: s.day, pos: s.pos, all: s.n }; }"""


def ck(ok, msg):
    if not ok:
        fails.append(msg)
        print("✗", msg)


async def one(b, w, h, theme):
    ctx = await b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if w < 500 else 1)
    await ctx.add_init_script(f"localStorage.setItem('site_theme', '{theme}')")
    await ctx.add_init_script("if (!localStorage.getItem('t_les')) localStorage.setItem('watch_les', '1')")      # 先看平常的畫面，教學最後再考
    pg = await ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))

    async def route(r):
        u = r.request.url.split("//", 1)[1].split("/", 1)[1]
        p = re.sub(r"\?.*", "", u)
        if p == "api/wave/watch":
            return await r.fulfill(json=LIVE["index"])
        if p == "api/wave/watch/day":
            return await r.fulfill(json=LIVE["days"][u.split("d=")[1]])
        f = ROOT / "regime-frontend" / p.replace("regime/static/", "")
        f = f if f.is_file() else ROOT / p
        if p.endswith("watch_bt/index.json"):                                  # 樣本是拿以前的日子當盯盤：那之後的回測先拿掉
            j, z = json.loads(f.read_text(encoding="utf-8")), LIVE["index"]["days"][0]
            j["days"] = [d for d in j["days"] if d < z]
            j["log"] = {k: [x for x in v if x[0] < z] for k, v in j["log"].items()}
            return await r.fulfill(json=j)
        return await r.fulfill(path=str(f)) if f.is_file() else await r.fulfill(status=404, body="")
    await pg.route("http://t.local/**", route)
    await pg.goto("http://t.local/regime/static/watch.html")
    await pg.wait_for_function("() => window.__watch && __watch.state.day && !document.querySelector('#head').textContent.includes('載入中')", timeout=20000)
    shot = lambda n: pg.screenshot(path=str(OUT / f"{w}_{n}.png"), full_page=n.startswith("整頁"))   # noqa: E731

    async def good(where):
        await pg.wait_for_timeout(150)
        r = await pg.evaluate(CHECK)
        ck(not r["bad"], f"{w} {where}：{r['bad'][:3]}")
        ck(await pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"{w} {where}：會橫向捲動")
        return r
    r = await good("一打開")
    first = await pg.evaluate("(() => { const s = __watch.state, t = s.TR[s.sel]; return t && { who: t.who, open: t.x == null }; })()")
    ck(first, f"{w} 一打開沒有先選好一筆")
    last = LIVE["index"]["days"][-1]
    held = [d for d in LIVE["index"]["days"] for t in LIVE["days"][d]["t"] if t[8] is None and t[10] is not None and not (len(t) > 14 and t[14])]
    ck(not held or r["day"] == held[-1] and first["open"], f"{w} 有單還抱著，沒有先看那筆：{r['day']} {first}")
    if held:                                                                  # 抱過夜的只知道進場那天收盤的賺賠：不能寫「現在」；標題、四格、圖上三處要一樣
        word, t = "現在" if held[-1] == last else "這天收盤時", [await pg.locator(q).inner_text() for q in ("#head", "#tiles")]
        n = await pg.evaluate("Math.abs(__watch.shapes().now.p).toLocaleString('en-US')")
        ck(all(word in q and n in q for q in t) and (word == "現在" or not any("現在" in q for q in t)), f"{w} 還抱著的寫法不對：{word} {n} {t}")
    ck("盯盤" in await pg.locator("#sub").inner_text(), f"{w} 沒寫是盯盤")
    ck(await pg.locator("#rec").is_visible() and "△ 只記錄，不是進場單" in await pg.locator("#rec").inner_text(), f"{w} 一打開看不到「只記錄」")
    t = await pg.locator("#tiles").inner_text()
    ck(all(x in t for x in ("進場", "停利", "停損")) and any(x in t for x in ("現在", "結果", "這天收盤時")), f"{w} 四格不對：{t}")
    y = await pg.evaluate("document.querySelector('#play').getBoundingClientRect().bottom")
    ck(y <= h, f"{w} 第一屏看不到「跑一遍」：{y}")
    await shot("一打開")
    for d in LIVE["index"]["days"]:
        await pg.evaluate(f"__watch.show('{d}')")
        await good(d)
        ck(await pg.locator("#tiles").is_hidden(), f"{w} {d} 沒選單還留著四格")
    await pg.locator("#b-bt").click()
    r = await good("回測")
    ck("回測" in await pg.locator("#sub").inner_text() and r["n"] > 0 and r["m"] > 0, f"{w} 回測沒有單或沒有標記：{r}")
    await shot("回測_一筆")
    if await pg.locator("#b-all").is_visible():
        await pg.locator("#b-all").click()
        r = await good("全部一起看")
        ck(r["m"] >= r["n"] and "圖上的號碼" in await pg.locator("#sub").inner_text(), f"{w} 全部一起看少了號碼")
        await shot("回測_全部")
        xy = await pg.evaluate("(() => { const q = __watch.hits()[0], b = document.querySelector('#box').getBoundingClientRect(); return [b.x + q[0], b.y + q[1], q[2]]; })()")
        await pg.mouse.click(xy[0], xy[1])
        await pg.wait_for_timeout(250)
        ck(await pg.evaluate("__watch.state.sel") == xy[2], f"{w} 點圖上的號碼沒選到那一筆")
    await pg.locator("#more summary").click()
    for k in ("tree", "both", "vote", "tense", "bigday"):                      # 每個人往前跳三筆，圖要跟著到那天那筆
        await pg.locator("#who").select_option(k)
        await pg.wait_for_timeout(250)
        for _ in range(3):
            await pg.locator("#p-tr").click()
            await pg.wait_for_timeout(250)
            s = await pg.evaluate("(() => { const s = __watch.state; return s.sel >= 0 && s.TR[s.sel].who; })()")
            ck(s == k, f"{w} 上一筆沒選到 {k}：{s}")
            await good(f"上一筆 {k}")
    if LIVE["index"].get("old"):                                              # B265 她的舊單：併在回測的圖上，合計不算進去
        await pg.locator("#who").select_option("fanny")
        for _ in range(6):
            if not await pg.locator("#p-tr").is_enabled():
                break
            await pg.locator("#p-tr").click()
            await pg.wait_for_timeout(250)
            r = await good("上一筆 fanny")
            ck(r["n"] > 0 and "舊單" in await pg.locator("#sub").inner_text(), f"{w} {r['day']} 她的舊單沒寫是舊單")
            ck("null" not in await pg.locator("main").inner_text() and "NaN" not in await pg.locator("main").inner_text(), f"{w} {r['day']} 她沒寫的價位顯示成亂碼")
        await pg.locator("#who").select_option("all")
        await pg.evaluate("__watch.show('2026-11-11')")
        await good("2026-11-11")
        ck("FANNY 舊單 1 筆" in await pg.locator("#head").inner_text(), f"{w} 標題沒把她的舊單分開")
        await pg.locator("#list button", has_text="FANNY").click()
        t = await pg.locator("#head").inner_text() + await pg.locator("#tiles").inner_text() + await pg.locator("#sub").inner_text()
        ck("她說出場" in t and "舊單" in t and "賺 832 點" in t and "她沒寫" in t, f"{w} 她 11/11 那筆寫錯：{t}")
        await good("點她那筆")
        await shot("舊單_點一筆")
    await pg.evaluate("__watch.show('2026-12-01', { pick: ['tree', 0, 10] })" if "2026-12-01" < LIVE["index"]["days"][0] else "__watch.show(__watch.state.day, { pick: [__watch.state.TR[0].who, __watch.state.TR[0].night, __watch.state.TR[0].k] })")
    await pg.wait_for_timeout(300)
    here = await pg.evaluate("[__watch.state.day, __watch.state.TR[__watch.state.sel]].map(x => x.who ? [x.who, x.night, x.k] : x)")
    await pg.evaluate("__watch.show('2026-11-23', { pick: ['night', 1, 0] })")                               # 晚上單：前面有整個白天
    await pg.locator("#pos").evaluate("e => { e.value = e.min; e.dispatchEvent(new Event('input')); }")      # 選著一筆拉到最左：圖不能是空白的
    ck(await pg.evaluate("__watch.state.sel >= 0 && __watch.seen() >= 3"), f"{w} 選著一筆拉到最左，圖是空白的")
    await good("選著一筆拉到最左")
    await shot("選著一筆拉到最左")
    await pg.evaluate("h => __watch.show(h[0], { pick: h[1] })", here)
    for one_trade in (True, False):                                           # 跑一筆、跑一整天：每一格都不能先露出後面的
        if not one_trade:
            await pg.evaluate("__watch.show(__watch.state.day)")
            await pg.wait_for_timeout(300)
        await pg.locator("#play").click()
        seen = []
        for _ in range(8):
            await pg.wait_for_timeout(200)
            r = await pg.evaluate(CHECK)
            seen.append(r["pos"])
            ck(not r["bad"], f"{w} 播放中：{r['bad'][:2]}")
        ck(seen[-1] > seen[0] or r["pos"] == r["all"], f"{w} 播放沒有在走：{seen}")
        if await pg.evaluate("__watch.state.playing"):
            await shot("播放中" + ("一筆" if one_trade else "一整天"))
            await pg.locator("#play").click()
    await pg.locator("#pos").evaluate("e => { e.value = 40; e.dispatchEvent(new Event('input')); }")
    r = await good("拉到第 40 根")
    ck(r["pos"] == 40, f"{w} 拉桿沒用")
    await pg.locator("#score > summary").click()
    t = await pg.locator("#team").inner_text()
    ck(t.count("△") == 15 and "／50" in t and "／200" in t and "／150" in t, f"{w} 名字沒標 △ 或判定筆數不對")
    if LIVE["index"].get("old"):
        await pg.locator('#team details[data-k="fanny"] summary').click()
        ck("所以不能當勝率" in await pg.locator('#team details[data-k="fanny"]').inner_text(), f"{w} 沒寫舊單不能當勝率")
        await pg.locator('#team details[data-k="fanny"] summary').click()
    await pg.locator("#team details[data-k='tree'] summary").click()
    ck(await pg.locator("#team details[data-k='tree'] svg.cur").is_visible(), f"{w} 成績沒有累積線")
    ck(await pg.locator("#team details").count() == 15, f"{w} 不是 15 個人")
    await shot("整頁_成績")
    small = await pg.evaluate("[...document.querySelectorAll('button,select,input,summary')].filter(e => e.offsetParent && e.getBoundingClientRect().height < 40).map(e => e.id || e.textContent.slice(0, 12))")
    ck(not small, f"{w} 太小不好按：{small[:5]}")
    # B267 看圖教學：第一次打開自己播；六步都用真的單子；結束回到最近的單，之後不再自動播
    await pg.evaluate("localStorage.setItem('t_les', '1'); localStorage.removeItem('watch_les')")
    await pg.reload()
    await pg.wait_for_function("() => window.__watch && __watch.state.L === 0 && document.querySelector('#head').textContent.includes('先看圖')", timeout=20000)
    want = [("往右走就是時間", ""), ("他出手了", ""), ("先講好兩個價", ""), ("賺 471 點", "收工"), ("賠 1,073 點", "兩倍多"), ("賺 428 點", "不要跟單")]
    for i, (a, c) in enumerate(want):
        await pg.evaluate("document.querySelector('#spd').onclick()") if not i else None                 # 快一點播完
        await pg.wait_for_function("() => !__watch.state.playing", timeout=20000)
        await pg.wait_for_timeout(200)
        t = await pg.locator("#head").inner_text() + "｜" + await pg.locator("#sub").inner_text()
        ck(a in t and c in t and "undefined" not in t, f"{w} 教學第 {i + 1} 步：{t}")
        await good(f"教學第 {i + 1} 步")
        y = await pg.evaluate("document.querySelector('#l-f').getBoundingClientRect().bottom")
        ck(y <= h, f"{w} 教學第 {i + 1} 步看不到「下一步」：{y}")
        ck(await pg.evaluate("new Set([...document.querySelectorAll('#nav button')].filter(e => e.offsetParent).map(e => Math.round(e.getBoundingClientRect().top))).size") == 1, f"{w} 教學第 {i + 1} 步按鈕擠成兩排")
        await shot(f"教學{i + 1}")
        await pg.locator("#l-f").click()
        await pg.wait_for_timeout(250)
    await pg.wait_for_timeout(400)
    s = await pg.evaluate("[__watch.state.L, __watch.state.sel >= 0, localStorage.getItem('watch_les'), document.body.className]")
    ck(s == [-1, True, "1", ""], f"{w} 教學結束沒回到單子：{s}")
    ck(not errs, f"{w} 程式錯誤：{errs[:3]}")
    await ctx.close()


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        await asyncio.gather(one(b, 390, 844, "light"), one(b, 1440, 900, "dark"))
        await b.close()
    print("全部通過" if not fails else f"{len(fails)} 個問題")
    sys.exit(bool(fails))

asyncio.run(main())
