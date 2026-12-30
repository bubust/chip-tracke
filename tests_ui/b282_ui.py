"""B282 學習程式裡的「教練」（本機跑、不進 CI；資料是假的）：python tests_ui/b282_ui.py 網址 快照.json [截圖資料夾]"""
import asyncio
import json
import sys

from playwright.async_api import async_playwright

sys.path.insert(0, ".")
from wave import learncoach as CO  # noqa: E402

URL, SNAP, OUT = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8")), sys.argv[3] if len(sys.argv) > 3 else None
T = dict(at="01/05 09:15", side=1, e=38700, stop=38200, first=38902, end="13:45", pts=64, because="加分法喊多，恐慌單也同方向", why=None, t=None)
LOG = [dict(T, at="01/04 21:05", side=-1, e=38910, pts=-420, because="小三重底喊多", why="停損"), dict(T, pts=231, why="第一張 200 點、第二張看到反向訊號出")]
EAR = [dict(name=CO.NAME[w], n=40 + i, take=round(1 - i * .09, 2)) for i, w in enumerate(CO.WHO)]
BASE = dict(start=CO.START, rec=dict(n=0), log=[], now=None, grade=dict(s="trial", left=150), ear=EAR, n=4997, upto=20261222, bt=CO.BT)
ON = dict(BASE, now=T, log=LOG, rec=dict(n=2, win=.5, cw=.53, pts=-94, ca=2, sum=-189), grade=dict(s="trial", left=148))
TREE = dict(key="tree", name="是非題法", every="M", now=None, log=[], wait=0, rec=dict(n=0), grade=dict(s="trial", left=150), learn=[])


async def run(b, w, h):
    bad, errs = [], []

    def ck(n, ok, more=""):
        print(f"{'✅' if ok else '❌'} {w} {n} {more if not ok else ''}")
        if not ok:
            bad.append(f"{w} {n}")
    for nm, co in (("沒單", BASE), ("有單", ON), ("舊資料", None)):
        pg = await b.new_page(viewport=dict(width=w, height=h))
        pg.on("pageerror", lambda e: errs.append(str(e)[:120]))
        await pg.add_init_script("localStorage.setItem('wv_sym', 'TX')")
        d = dict(ok=True, start="2026-12-28", today="2027-01-05", bt={}, next="2027-01-05 10:05", look=None, seen=1, who=[TREE], board=[], **({"coach": co} if co else {}))

        async def give(r, _d):
            await r.fulfill(body=json.dumps(_d, ensure_ascii=False), content_type="application/json")
        await pg.route("**/api/wave/snapshot*", lambda r: give(r, SNAP))
        await pg.route("**/api/wave/learn*", lambda r: give(r, d))                # noqa: B023 — 每頁各自一個，用完就關
        await pg.route("**/api/wave/quote*", lambda r: r.fulfill(json=dict(ok=False, sym="TX", session=False, label="休市")))
        await pg.goto(URL + "/regime/", wait_until="domcontentloaded")
        await pg.wait_for_function("document.getElementById('wv-study') && document.querySelectorAll('#wv-study .fl-one').length>0", timeout=40000)
        await pg.evaluate("(()=>{let e=document.getElementById('wv-study');while(e){if(e.tagName==='DETAILS')e.open=true;e=e.parentElement}})()")
        x = pg.locator('#wv-study [data-k="coach"]')
        ck(f"{nm}：有沒有這一列", await x.count() == (1 if co else 0))
        if co:
            await x.locator("summary").first.click()
            await pg.wait_for_timeout(100)
            t = await x.inner_text()
            ck(f"{nm}：寫明沒過", "考試沒過，只記錄" in t, t[:200])
            ck(f"{nm}：現在的單", ("停損 38,200" in t and "38,902" in t and "做多中" in t) if co is ON else "現在沒有單" in t, t[:200])
            for k in ("old", "ear", "log"):
                await x.locator(f'[data-k="coach-{k}"] > summary').click()
            t = await x.inner_text()
            ck(f"{nm}：以前成績、聽誰的", "1,078 次" in t and "晚上單" in t and "跟 100%" in t)
            ck(f"{nm}：每一筆", "第二張看到反向訊號出" in t if co is ON else "還沒有" in t)
            ck(f"{nm}：沒有超出畫面", await pg.evaluate("[...document.querySelectorAll('[data-k=\"coach\"] *')].every(n=>n.getBoundingClientRect().right<=innerWidth+1)"))
            if OUT:
                await x.screenshot(path=f"{OUT}/b282_{w}_{'on' if co is ON else 'off'}.png")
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
