"""B261 台指期學習程式卡片（playwright，不用開伺服器）：python tests_ui/b261_ui.py 快照.json 截圖資料夾
五種狀態 × 手機 390／電腦 1440，看文字對不對、有沒有橫向捲動"""
import asyncio
import json
import re
import sys
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
SNAP, OUT = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2])
T = lambda at, side, e, x, why, pts, late=False: {"date": "2026-12-28", "at": at, "side": side, "e": e, "stop": e - side * 833, "target": e + side * 417, "x": x, "why": why, "t": "12/28 11:00", "end": "13:45" if at[6:8] < "14" else "05:00", "pts": pts, "because": "一天內在跌、前一段沒有下影", "late": late}   # noqa: E731
LEARN = [{"upto": "2026-12-25", "made": "2026-12-28 00:10", "n": 71234, "top": {"白天": ["一天內在跌", "前一段沒有下影", "離一週低點遠"], "晚上": ["前一段留下長上影", "剛開始一週", "這幾根跳動大"]}}]
OLD = [{"upto": "2026-12-18", "made": "2026-12-21 00:10", "n": 71000, "top": {"白天": ["一天內在跌", "前一段沒有下影", "VIX 高"], "晚上": ["前一段留下長上影", "剛開始一週", "這幾根跳動大"]}}]
S = lambda k, now=None, log=(), rec=None, g="trial", left=150, learn=LEARN, wait=0: {"key": k, "name": k, "every": "W", "now": now, "log": list(log), "wait": wait, "rec": rec or {"n": 0}, "grade": {"s": g, "left": left}, "learn": learn}   # noqa: E731
BT = {k: {"lines": ["2024～2026 考試：123 次賺 56%"]} for k in ("line", "tree")}
W = lambda *who, look=None, nx="2026-12-28 08:50", today="2026-12-27", board=(): {"ok": True, "start": "2026-12-28", "today": today, "bt": BT, "next": nx, "look": look, "seen": 0, "who": list(who), "board": list(board)}   # noqa: E731
STATE = {
    "還沒開始": (W(S("line"), S("tree")), ["只記錄，不是進場單", "下一次看盤：12/28（一） 08:50", "加分法", "是非題法", "至少再 150 筆", "讀過 71,234 題，學到 12/25", "白天偏多的線索：一天內在跌、前一段沒有下影、離一週低點遠。反過來就偏空", "跟其他做法比（還沒有成績）", "123 次賺 56%"], "盯盤中，現在沒有單"),
    "有單": (W(S("line", T("12/28 10:05", -1, 38500, None, None, 120)), S("tree"), look={"at": "2026-12-28 10:20", "by": {"line": {"side": -1, "go": True}, "tree": {"side": 1, "go": False}}}, nx="2026-12-28 10:35", today="2026-12-28"),
             ["12/28 10:05 從 38,500 做空，現在 +120 點", "停利 38,083、停損 39,333，都沒碰到 13:45 出", "為什麼：一天內在跌、前一段沒有下影", "今天 10:20 看盤：偏多，還不夠好，沒做", "下一次看盤：今天 10:35"], "加分法做空 +120 點"),
    "有成績": (W(S("line", log=[T("12/28 10:05", -1, 38500, 38083, 2, 409), T("12/28 15:05", 1, 38000, 37167, 1, -841, True)], rec={"n": 42, "win": .571, "cw": .5, "pts": 21, "ca": -9, "sum": 882}, left=108, learn=LEARN + OLD, wait=1), S("tree", rec={"n": 50, "win": .4, "cw": .5, "pts": -30, "ca": -9, "sum": -1500}, g="bad", left=150),
                board=[{"key": "night", "n": 9, "win": .667, "pts": 80, "sum": 720}, {"key": "move", "n": 0}], today="2027-02-10", nx="2027-02-10 15:05"),
             ["57%", "隨便做 50%", "+21", "隨便做 −9", "至少再 108 筆", "補記", "停損", "先別理它", "跟上一次比，新看重：白天「離一週低點遠」偏多", "波動大的晚上做多", "9 次 賺 67%", "有 1 筆的 K 棒有漏"], "盯盤中，現在沒有單"),
    "通過": (W(S("line", T("12/28 15:05", 1, 38500, None, None, None), rec={"n": 230, "win": .6, "cw": .5, "pts": 40, "ca": -9, "sum": 9200}, g="good", left=0), S("tree", rec={"n": 180, "win": .52, "cw": .5, "pts": 3, "ca": -9, "sum": 540}, left=0)), ["通過：勝率和點數都明顯比隨便做好", "筆數夠了，但贏得還不夠明顯"], "加分法做多中"),
    "準備中": ({"ok": False, "note": "還在讀過去的考題，等一下再來看"}, ["還在讀過去的考題"], "準備中"),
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
        if p.startswith("api/wave/learn"):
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
    row = pg.locator('details[data-row="study"]')
    await pg.wait_for_function("() => !document.querySelector('#wv-study').textContent.includes('載入中')", timeout=8000)
    await row.locator("> summary").click()
    if data["ok"]:
        await row.screenshot(path=str(OUT / f"{name}_{w}_收.png"))
        for k in ("line", "tree"):
            for q in (k, f"{k}-old", f"{k}-learn", f"{k}-log"):
                await row.locator(f'details[data-k="{q}"] > summary').click()
        for q in ("board", "rule"):
            await row.locator(f'details[data-k="{q}"] > summary').click()
    tx = re.sub(r"\s+", " ", await pg.locator("#wv-study").evaluate("e => e.textContent"))
    bad = [f"少了「{m}」" for m in want if m.replace(" ", "") not in tx.replace(" ", "")] + [f"JS 錯誤 {e}" for e in errs if "Lightweight" not in e]
    got = await pg.locator("#wv-rv-study").text_content()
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
