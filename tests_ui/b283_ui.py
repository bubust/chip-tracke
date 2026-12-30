"""B283 各週期第幾浪（本機跑、不進 CI；快照用正式站存下來的，wave3 另外算好）：python tests_ui/b283_ui.py 網址 快照.json wave3.json [截圖資料夾]"""
import asyncio
import copy
import json
import sys

from playwright.async_api import async_playwright

URL, SNAP, W3 = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8")), json.load(open(sys.argv[3], encoding="utf-8"))
OUT = sys.argv[4] if len(sys.argv) > 4 else None
ON = copy.deepcopy(W3)
ON["rows"][1].update(now="往上的第 3 浪剛開始", act="條件符合", why="力道強：第 1 浪是前一段的 1.52 倍（夠強）、第 2 浪回了 38%（淺）", wave=3, g=1, stop=38512, risk=121, first=38833, full=38990)
ON["ok"] = [ON["rows"][1]["name"]]


async def run(b, w, h):
    bad, errs = [], []

    def ck(n, ok, more=""):
        print(f"{'✅' if ok else '❌'} {w} {n} {more if not ok else ''}")
        if not ok:
            bad.append(f"{w} {n}")
    for nm, w3 in (("都觀察", W3), ("有一個符合", ON), ("沒有資料", None)):
        pg = await b.new_page(viewport=dict(width=w, height=h))
        pg.on("pageerror", lambda e: errs.append(str(e)[:120]))
        await pg.add_init_script("localStorage.setItem('wv_sym', 'TX'); localStorage.setItem('wv_open', 'w3')")
        s = {k: v for k, v in SNAP.items() if k != "wave3"}
        if w3:
            s["wave3"] = w3
        body = json.dumps(s, ensure_ascii=False)

        async def snap(r, _body=body):
            await r.fulfill(body=_body, content_type="application/json")
        await pg.route("**/api/wave/snapshot*", lambda r: snap(r))                # noqa: B023 — 每頁各自一個，用完就關
        await pg.route("**/api/wave/quote*", lambda r: r.fulfill(json=dict(ok=False, sym="TX", session=False, label="休市")))
        await pg.goto(URL + "/regime/", wait_until="domcontentloaded")
        await pg.wait_for_function("document.querySelectorAll('#wv-sum .ap-row').length>2", timeout=40000)
        x = pg.locator('#wv-sum [data-row="w3"]')
        if not w3:
            ck("沒資料就不出現", await x.count() == 0)
            await pg.close()
            continue
        ck(f"{nm}：只有一列", await x.count() == 1)
        ck(f"{nm}：標題", ("條件符合 △" if w3 is ON else "都先觀察") in await x.locator("summary").first.inner_text())
        t = await x.inner_text()
        ck(f"{nm}：先寫沒賺", "測過沒賺，先不要照這個下單" in t[:80], t[:120])
        ck(f"{nm}：五個週期", await x.locator(".w3-r").count() == len(w3["rows"]))
        ck(f"{nm}：停損目標", ("停損 38,512（121 點）" in t and "38,833" in t) if w3 is ON else "現價進" not in t)
        await x.locator(".w3-d summary").first.click()
        t = await x.inner_text()
        ck(f"{nm}：以前成績", "−67" in t or "-67" in t, t[-400:])
        ck(f"{nm}：沒有超出畫面", await pg.evaluate("(()=>{const e=document.querySelector('[data-row=\"w3\"]');return [...e.querySelectorAll('*')].every(n=>n.getBoundingClientRect().right<=innerWidth+1)})()"))
        if OUT:
            await x.screenshot(path=f"{OUT}/b283_{w}_{'on' if w3 is ON else 'off'}.png")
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
