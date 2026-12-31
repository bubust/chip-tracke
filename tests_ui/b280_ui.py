"""B280 資料來源警告（本機跑、不進 CI；快照用正式站存下來的）：python tests_ui/b280_ui.py 網址 快照.json [截圖資料夾]"""
import asyncio
import json
import sys

from playwright.async_api import async_playwright

URL, SNAP, OUT = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8")), sys.argv[3] if len(sys.argv) > 3 else None
MIS = dict(src="mis", name="證交所加權即時報價", hit="盤中的加權指數", spare="永豐、鉅亨", fails=2, last_ok="2026-12-30 10:26", last_try="2026-12-30 13:15")
TX5 = dict(src="cnyes_tx5", name="台指期 5 分 K（鉅亨）", hit="台指期 15／30／60 分的分析", spare="", fails=3, last_ok="2026-12-30 13:00", last_try="2026-12-30 13:15")


async def run(b, w, h):
    bad, errs = [], []

    def ck(n, ok, more=""):
        print(f"{'✅' if ok else '❌'} {w} {n} {more if not ok else ''}")
        if not ok:
            bad.append(f"{w} {n}")
    for nm, ps, when in (("沒問題", [], "加權 12-30 收盤"), ("有備援", [MIS], "加權盤中 10:30:00"), ("真的壞", [MIS, TX5], "加權 12-30 收盤")):
        pg = await b.new_page(viewport=dict(width=w, height=h))
        pg.on("pageerror", lambda e: errs.append(str(e)[:120]))
        await pg.add_init_script("localStorage.setItem('wv_sym', JSON.stringify('TX')); localStorage.setItem('wv_sym', 'TX')")
        s = {**SNAP, "problems": ps, "basis": {**SNAP["basis"], "when": when}}
        body = json.dumps(s, ensure_ascii=False)

        async def snap(r, _body=body):
            await r.fulfill(body=_body, content_type="application/json")
        await pg.route("**/api/wave/snapshot*", lambda r: snap(r))
        await pg.route("**/api/wave/quote*", lambda r: r.fulfill(json=dict(ok=False, sym="TX", session=False, label="休市")))
        await pg.goto(URL + "/regime/", wait_until="domcontentloaded")
        await pg.wait_for_function("document.getElementById('wv-asof') && document.getElementById('wv-asof').textContent.length>5", timeout=40000)
        t = await pg.inner_text("#wv-asof")
        ck(f"{nm}：價差的字", ("比加權收盤" in t and "價差" not in t) if "盤中" not in when else "價差" in t, t)
        x = pg.locator("[data-src-warn]")
        if not ps:
            ck("沒問題就不亮", await x.count() == 0, t)
        else:
            w1 = await x.inner_text()                                         # 只看這個標籤（快照放久了，旁邊的「幾分鐘前」自己會有 ⚠）
            ck(f"{nm}：標籤", ("證交所加權即時報價連不上，已用備援" in w1 and "⚠" not in w1) if nm == "有備援" else "⚠ 2 個資料來源連不上" in w1, t)
            await x.click()
            d = await pg.inner_text(".wv-src")
            ck(f"{nm}：點開看得懂", "先改用永豐、鉅亨" in d and "12/30 10:26" in d and (nm == "有備援" or "台指期 15／30／60 分的分析可能不是最新的" in d), d)
            ck(f"{nm}：沒有超出畫面", await pg.evaluate("(()=>{const r=document.querySelector('.wv-src').getBoundingClientRect();return r.right<=innerWidth+1&&r.left>=0})()"))
            if OUT:
                await pg.screenshot(path=f"{OUT}/b280_{w}_{'spare' if nm == '有備援' else 'bad'}.png", clip=dict(x=0, y=0, width=w, height=min(h, 360)))
            await x.click()
            ck(f"{nm}：再點收起來", await pg.locator(".wv-src").count() == 0)
        await pg.close()
    ck("沒有程式錯誤", not errs, errs[:3])
    return bad


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        r = sum(await asyncio.gather(run(b, 1440, 900), run(b, 390, 844)), [])
        await b.close()
    print("全部通過" if not r else f"沒過 {r}")
    sys.exit(bool(r))

asyncio.run(main())
