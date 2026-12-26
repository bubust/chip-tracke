"""B253／B254 台指期試單記錄（playwright，不用開伺服器）：python tests_ui/b253_ui.py 快照.json 截圖資料夾
八種狀態 × 手機 390／電腦 1440，看文字對不對、有沒有橫向捲動"""
import asyncio
import json
import re
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
SNAP, OUT = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2])
BT = json.loads((ROOT / "wave" / "futlog_bt.json").read_text(encoding="utf-8"))
T = lambda d, e, x, why, pts, live=True, late=False, side=1, at="15:00": {"date": d, "side": side, "at": at, "e": e, "stop": e - side * 1000, "target": e + side * 500, "x": x, "why": why, "t": "12/24 23:10", "pts": pts, "live": live, "late": late}   # noqa: E731
OLD = [T("2026-12-24", 38200, 38699, 2, 491, False), T("2026-12-22", 38867, 38592, 0, -283, False), T("2026-12-10", 38000, 37000, 1, -1008, False)]
NN = {"date": "2026-12-28", "go": True, "one": 1666, "tp": 500, "sl": 1000}
FN = {"from": "2026-12-24", "ready": True, "score": 10, "go": False, "tp": 500, "sl": 1666}
K = lambda now=None, log=OLD, rec=None, nx=None: {"now": now, "last": log[0] if log else None, "log": log, "rec": rec or {"n": 0}, "next": nx}   # noqa: E731
MN = {"date": "2026-12-28", "lo": 512, "hi": 655, "tp": 417, "sl": 833}
MO = [T("2026-12-23", 37709, 37337, 0, 364, False, side=-1, at="10:35")]
MV = {**K(log=MO, nx=MN), "today": None}
W = lambda n, f, today="2026-12-28", m=MV: {"ok": True, "start": "2026-12-28", "today": today, "bt": BT, "move": m, "night": n, "fear": f}   # noqa: E731
FO = [T("2026-12-07", 39900, 38320, 0, -1588, False, at="08:45")]
STATE = {
    "等進場": (W(K(nx=NN), K(log=FO, nx=FN)), ["今天 10:30～12:30 看要不要做", "離昨天收盤超過約 512～655 點", "停利約 417 點、停損約 833 點，收盤前一定出", "2004～2020 加權指數：1,424 次賺 59%（隨便做 48%），每次平均 +18 點", "是賠的", "滿 160 次（約兩年）", "今天 15:00 做多", "停利約 500 點、停損約 1,000 點，凌晨 5 點前一定出", "上一筆 12/24：停利 +491 點", "沒有單：恐慌分數 10，要超過 80", "只記錄，不是進場單", "2026 年平均 −82 點", "只有 29 次，平均 −26 點", "滿 200 次", "滿 60 次", "回算"], "今天 15:00 做多"),
    "星期日": (W(K(nx=NN), K(log=[], nx={**FN, "ready": False}), "2026-12-27"), ["12/28（一） 15:00 做多", "分數算到 12/24，最新一天的還沒公布", "每一筆（還沒有）"], "12/28（一） 15:00 做多"),
    "晚上單進行中": (W(K(T("2026-12-28", 38500, None, None, 212), nx=NN), K(nx=FN)), ["12/28 15:00 從 38,500 做多，現在 +212 點", "停利 39,000、停損 37,500，都沒碰到凌晨 5 點前出"], "晚上單進行中 +212 點"),
    "恐慌要做": (W(K(nx={**NN, "go": False}), K(nx={**FN, "score": 88, "go": True})), ["現在波動太小，不做", "下一個交易日 08:45 做多", "最多抱 3 天"], "下一個交易日 08:45 做多"),
    "有成績": (W(K(log=[T("2027-02-02", 40000, 40500, 2, 492, True, True)] + OLD, rec={"n": 21, "win": .619, "pts": 64, "sum": 1344}, nx=NN), K(T("2027-02-01", 40000, None, None, -310, at="08:45"), nx={**FN, "score": None}), "2027-02-03"), ["62%", "+64", "補記", "2/1 08:45 從 40,000 做多，現在 −310 點", "第 3 天收盤出"], "恐慌單進行中 −310 點"),
    "白天單進行中": (W(K(nx=NN), K(nx=FN), m={**K(T("2026-12-28", 38100, None, None, 145, side=-1, at="11:05"), log=MO, nx=MN), "today": -1}), ["12/28 11:05 從 38,100 做空，現在 +145 點", "停利 37,600、停損 39,100，都沒碰到收盤前出"], "白天單進行中 +145 點"),
    "白天沒單": (W(K(nx=NN), K(nx=FN), m={**K(log=MO, nx={**MN, "date": "2026-12-29", "lo": None}), "today": 0, "wait": 2}), ["有 2 筆的 K 棒有漏，等資料補齊再算", "12/29（二） 10:30～12:30 看要不要做", "走得比平常大很多就順著做", "今天走得不夠大，沒有單", "上一筆 12/23 做空：時間到 +364 點"], "今天 15:00 做多"),
    "還沒資料": ({"ok": False, "note": "還沒有記錄（台指期資料下載完就開始）"}, ["還沒有記錄"], "還沒開始"),
}
fails = []


async def one(b, name, w, h):
    data, want, rv = STATE[name]
    ctx = await b.new_context(viewport={"width": w, "height": h}, color_scheme="light" if w > 500 else "dark")
    pg = await ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))

    async def route(r):
        p = re.sub(r"\?.*", "", r.request.url.split("//", 1)[1].split("/", 1)[1])
        if p.startswith("api/wave/futlog"):
            return await r.fulfill(json=data)
        if p.startswith("api/wave/snapshot"):
            return await r.fulfill(json=SNAP)
        if p.startswith("api/") or p.startswith("regime/api"):
            return await r.fulfill(json={"ok": False})
        f = ROOT / "regime-frontend" / ("index.html" if p == "regime" else p.replace("regime/static/", ""))
        f = f if f.is_file() else ROOT / p
        return await r.fulfill(path=str(f)) if f.is_file() else await r.fulfill(status=404, body="")
    await pg.route("http://t.local/**", route)
    await pg.goto("http://t.local/regime#wave")
    row = pg.locator('details[data-row="futlog"]')
    await pg.wait_for_function("() => !document.querySelector('#wv-futlog').textContent.includes('載入中')", timeout=8000)
    await row.locator("> summary").click()
    if data["ok"]:
        for k in ("move-old", "move-log", "night-old", "night-log", "fear-old", "fear-log", "rule"):
            await row.locator(f'details[data-k="{k}"] > summary').click()
    tx = re.sub(r"\s+", " ", await pg.locator("#wv-futlog").evaluate("e => e.textContent"))
    bad = [f"少了「{m}」" for m in want if m.replace(" ", "") not in tx.replace(" ", "")] + [f"JS 錯誤 {e}" for e in errs if "Lightweight" not in e]
    got = await pg.locator("#wv-rv-futlog").text_content()
    if got != rv:
        bad.append(f"右邊的字是「{got}」")
    if re.search(r"undefined|NaN|null", tx):
        bad.append("有 undefined／NaN")
    if await pg.evaluate("document.documentElement.scrollWidth > innerWidth + 1"):
        bad.append("橫向捲動")
    await row.screenshot(path=str(OUT / f"{name}_{w}.png"))
    print(("PASS " if not bad else "FAIL ") + f"{name} {w}", bad or "", flush=True)
    fails.extend(bad)
    await ctx.close()


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for n in STATE:
            await asyncio.gather(one(b, n, 390, 844), one(b, n, 1440, 900))
        await b.close()
    print("全部通過" if not fails else f"{len(fails)} 項沒過")
    sys.exit(1 if fails else 0)

asyncio.run(main())
