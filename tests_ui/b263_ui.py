"""B263 團隊看盤圖（playwright，不用開伺服器；圖表元件要連網）：python tests_ui/b263_ui.py 盯盤樣本.json 截圖資料夾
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
CHECK = """() => { const s = __watch.state, B = s.bars, T = new Set(B.map(b => b.time)), bad = [];
  s.TR.forEach(t => { const her = t.who === 'fanny'; if (her ? t.e > B[t.a].high + 1 || t.e < B[t.a].low - 1 : Math.abs(B[t.a].open - t.e) > 1) bad.push(['進場價', s.day, t.who, t.e, B[t.a].open]); if (t.b != null && !t.old && (t.x > B[t.b].high + 1 || t.x < B[t.b].low - 1)) bad.push(['出場價', s.day, t.who, t.x, B[t.b].low, B[t.b].high]); });
  const m = __watch.marks(); m.forEach((x, i) => { if (!T.has(x.time)) bad.push(['標記沒有 K 棒', x.time]); if (i && m[i - 1].time > x.time) bad.push(['沒照時間排']); if (x.time > B[s.pos - 1].time) bad.push(['先露出後面的單', x.text]); });
  return { bad, n: s.TR.length, m: m.length, day: s.day, pos: s.pos, all: s.n }; }"""


def ck(ok, msg):
    if not ok:
        fails.append(msg)
        print("✗", msg)


async def one(b, w, h, theme):
    ctx = await b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if w < 500 else 1)
    await ctx.add_init_script(f"localStorage.setItem('site_theme', '{theme}')")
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
    ck(r["day"] == LIVE["index"]["days"][-1], f"{w} 一打開不是最近的盯盤：{r['day']}")
    ck("盯盤" in await pg.locator("#sub").inner_text(), f"{w} 沒寫是盯盤")
    ck(await pg.locator("#rec").is_visible() and "△ 只記錄，不是進場單" in await pg.locator("#rec").inner_text(), f"{w} 一打開看不到「只記錄」")
    t = await pg.locator("#team").inner_text()
    ck(t.count("△") == 15 and "／50" in t and "／200" in t and "／150" in t, f"{w} 名字沒標 △ 或判定筆數不對")
    await shot("整頁_盯盤")
    for d in LIVE["index"]["days"]:
        await pg.evaluate(f"__watch.show('{d}')")
        await good(d)
    await pg.locator("#b-bt").click()
    r = await good("回測")
    ck("回測" in await pg.locator("#sub").inner_text() and r["n"] > 0 and r["m"] > 0, f"{w} 回測沒有單或沒有標記：{r}")
    await shot("回測_全部")
    await pg.locator("#list button").first.click()
    t = await pg.locator("#say").inner_text()
    ck("停利" in t and "停損" in t and "進。" in t, f"{w} 點一筆沒寫停利停損：{t}")
    await good("點一筆")
    await shot("回測_點一筆")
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
            ck(r["n"] > 0 and "舊單" in await pg.locator("#say").inner_text(), f"{w} {r['day']} 她的舊單沒寫是舊單")
        await pg.locator("#who").select_option("all")
        await pg.evaluate("__watch.show('2026-11-11')")
        await good("2026-11-11")
        ck("FANNY 舊單 1 筆" in await pg.locator("#head").inner_text(), f"{w} 標題沒把她的舊單分開")
        await shot("舊單_1111")
        await pg.locator("#list button", has_text="FANNY").click()
        t = await pg.locator("#say").inner_text()
        ck("她說出場" in t and "舊單" in t and "+832" in t, f"{w} 她 11/11 那筆寫錯：{t}")
        await good("點她那筆")
        await shot("舊單_點一筆")
        await pg.locator('#team details[data-k="fanny"] summary').click()
        ck("所以不能當勝率" in await pg.locator('#team details[data-k="fanny"]').inner_text(), f"{w} 沒寫舊單不能當勝率")
        await shot("整頁_她")
        await pg.locator('#team details[data-k="fanny"] summary').click()
    await pg.locator("#who").select_option("all")
    await pg.locator("#b-bt").click()
    await pg.wait_for_timeout(300)
    await pg.locator("#play").click()
    seen = []
    for _ in range(12):
        await pg.wait_for_timeout(300)
        r = await pg.evaluate(CHECK)
        seen.append(r["pos"])
        ck(not r["bad"], f"{w} 播放中：{r['bad'][:2]}")
    ck(seen[-1] > seen[0] and seen[-1] < r["all"], f"{w} 播放沒有在走：{seen}")
    await pg.locator("#play").click()
    await shot("播放中")
    await pg.locator("#pos").evaluate("e => { e.value = 40; e.dispatchEvent(new Event('input')); }")
    r = await good("拉到第 40 根")
    ck(r["pos"] == 40, f"{w} 拉桿沒用")
    await pg.locator("#team details[data-k='tree'] summary").click()
    ck(await pg.locator("#team details[data-k='tree'] svg.cur").is_visible(), f"{w} 成績沒有累積線")
    ck(await pg.locator("#team details").count() == 15, f"{w} 不是 15 個人")
    await shot("整頁_成績")
    small = await pg.evaluate("[...document.querySelectorAll('button,select,input,summary')].filter(e => e.offsetParent && e.getBoundingClientRect().height < 40).map(e => e.id || e.textContent.slice(0, 12))")
    ck(not small, f"{w} 太小不好按：{small[:5]}")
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
