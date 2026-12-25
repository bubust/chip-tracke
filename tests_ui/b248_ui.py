"""B248 大漲大跌日記錄（playwright，不用開伺服器）：python tests_ui/b248_ui.py 快照.json 截圖資料夾
五種狀態 × 手機 390／電腦 1440，看文字對不對、有沒有橫向捲動"""
import asyncio
import json
import re
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
SNAP, OUT = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2])
BT = json.loads((ROOT / "wave" / "bigday_bt.json").read_text(encoding="utf-8"))
NX = {"base": 38301, "one": 1666, "up": 39967, "dn": 36635, "stop": 833, "target": 416, "from": "2026-12-28"}
T = lambda d, s, e, x, why, pts, live=True, late=False: {"date": d, "side": s, "mv": 1.4 * s, "e": e, "stop": e - s * 833, "target": e + s * 416, "x": x, "why": why, "t": "11:30", "pts": pts, "pct": pts and round(pts / e * 100, 2), "live": live, "late": late}   # noqa: E731
OLD = [T("2026-12-11", -1, 36903, 36840, 0, 56, False), T("2026-11-25", -1, 36788, 38140, 1, -1360, False), T("2026-11-20", -1, 36212, 35668, 2, 537, False)]
base = {"ok": True, "start": "2026-12-28", "today": "2026-12-28", "asof": "2026-12-28", "mv": -0.42, "lk": 0, "side": 0, "last": None, "log": OLD, "rec": {"n": 0, "days": 1}, "bt": BT, "next": NX}
new = [T("2027-03-02", 1, 39000, 39416, 2, 408), T("2027-02-11", -1, 38000, 38833, 1, -841, True, True)]
STATE = {
    "沒有": (base, ["今天沒有：10:45 只跌了 0.4 天份", "下一次 10:45 要漲過 39,967 或跌破 36,635 才記一筆", "上線後次數", "只記錄，不是進場單", "2026 年是賠的", "滿 60 次再判定"], "今天沒有"),
    "進行中": ({**base, "mv": -1.4, "side": -1, "last": {**T("2026-12-28", -1, 36500, None, None, 210)}, "next": {**NX, "from": "2026-12-24"}}, ["今天有：10:45 從 36,500 做空，現在 +210 點", "停損 37,333、停利 36,084"], "今天做空 進行中"),
    "停利": ({**base, "mv": 1.4, "side": 1, "last": T("2026-12-28", 1, 39000, 39416, 2, 408), "log": [T("2026-12-28", 1, 39000, 39416, 2, 408)] + OLD, "rec": {"n": 1, "days": 1, "win": 1.0, "ctl": .5, "pct": 1.05, "pts": 408, "sum": 408}}, ["今天有：做多，停利，+408 點", "100%"], "今天做多 +408 點"),
    "有成績": ({**base, "today": "2027-03-03", "asof": "2027-03-02", "log": new + OLD, "mv": 1.4, "side": 1, "last": new[0], "rec": {"n": 21, "days": 190, "win": .619, "ctl": .505, "pct": .09, "pts": 34, "sum": 714}}, ["3/2 有：做多", "62%", "上線後同一段時間隨便進場是 51%", "補記", "回算"], "3/2 做多 +408 點"),
    "鎖跌停": ({**base, "mv": -2.1, "lk": 1}, ["今天沒記：鎖在跌停，追不到"], "今天沒有"),
    "還沒資料": ({"ok": False, "note": "還沒有記錄（台指期資料下載完、下一個交易日 10:46 開始記）"}, ["還沒有記錄"], "還沒開始"),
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
        if p.startswith("api/wave/bigday"):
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
    row = pg.locator('details[data-row="bigday"]')
    await pg.wait_for_function("() => !document.querySelector('#wv-bigday').textContent.includes('載入中')", timeout=8000)
    await row.locator("> summary").click()
    if data["ok"]:
        for k in ("rule", "log"):
            await row.locator(f'details[data-k="{k}"] > summary').click()
    tx = re.sub(r"\s+", " ", await pg.locator("#wv-bigday").evaluate("e => e.textContent"))
    bad = [f"少了「{m}」" for m in want if m.replace(" ", "") not in tx.replace(" ", "")] + [f"JS 錯誤 {e}" for e in errs if "Lightweight" not in e]
    got = await pg.locator("#wv-rv-bigday").text_content()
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
