"""B253／B254／B258 台指期試單記錄（playwright，不用開伺服器）：python tests_ui/b253_ui.py 快照.json 截圖資料夾
十種狀態 × 手機 390／電腦 1440，看文字對不對、有沒有橫向捲動"""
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
G = {"tp": 416, "sl": 833}
TN = {**G, "date": "2026-12-28", "vix": 14.8, "low": False, "go": False, "asof": "2026-12-24", "ready": True}
TE = K(log=[T("2026-12-17", 38625, 39068, 2, 436, False, at="15:05")], nx=TN)
TR = K(log=[T("2026-12-18", 38404, 37560, 1, -850, False, at="02:35")], nx=G)
SH = K(log=[T("2026-12-22", 39604, 39168, 2, 428, False, side=-1, at="08:50")], nx={**G, "date": "2026-12-28", "go": False})
W = lambda n, f, today="2026-12-28", m=MV, te=TE, tr=TR, sh=SH: {"ok": True, "start": "2026-12-28", "today": today, "bt": BT, "move": m, "night": n, "fear": f, "tense": te, "triple": tr, "shadow": sh}   # noqa: E731
FO = [T("2026-12-07", 39900, 38320, 0, -1588, False, at="08:45")]
PT = lambda x, each, live=True, side=1: {"date": "2026-12-29", "ses": "night", "kind": "triple", "side": side, "at": "21:35", "e": 38000, "stop": 37870, "goal": 38198, "x": x, "why": [2 if x[0] else None, None], "t": ["12/29 22:40" if x[0] else None, None], "each": each, "pts": sum(each), "live": live, "late": False}   # noqa: E731
PL = [{**PT([39396, 39000], [198, 314], False, -1), "date": "2026-12-22", "ses": "day", "kind": "shadow", "at": "08:50", "e": 39604, "why": [2, 4]}, {**PT([37870, 37870], [-138, -138], False), "date": "2026-12-18", "why": [1, 1]}]
PAIR = lambda now=None, rec=None: {"start": "2026-12-29", "bt": json.loads((ROOT / "wave" / "futpair_bt.json").read_text(encoding="utf-8")), **{s: {"now": now, "log": PL, "wait": 0, "rec": rec or {"n": 0}} for s in "kw"}}   # noqa: E731
STATE = {
    "等進場": (W(K(nx=NN), K(log=FO, nx=FN)), ["只記錄，不是進場單", "白天（不留倉）", "晚上（不留倉）", "要抱過夜，最多 3 天", "今天 10:30～12:30 看要不要做", "離昨天收盤超過約 512～655 點", "停利約 417 點、停損約 833 點，收盤前一定出", "2004～2020 加權指數：1,424 次賺 59%（隨便做 48%），每次平均 +18 點", "是賠的", "滿 160 次", "今天 15:00 做多", "停利約 500 點、停損約 1,000 點，凌晨 5 點前一定出", "上一筆 12/24：停利 +491 點", "沒有單：恐慌分數 10，要超過 80", "2026 年平均 −82 點", "只有 29 次，平均 −26 點", "滿 200 次", "滿 60 次", "回算",
                                                        "今天不做：市場不緊張", "12/24 美股收盤：VIX 14.8（要 20 以上），標普在 5 日線上面（要在下面）", "2024～2026：79 次賺 70%（同時間隨便做 58%），每次平均 +62 點", "合計賠約 2,190 點", "滿 50 次", "每天晚上看有沒有出現", "滿 110 次", "今天不做：前一晚沒有長下影", "2025 年平均 −15 點", "上一筆 12/18：停損 −850 點"], "今天 15:00 做多"),
    "星期日": (W(K(nx=NN), K(log=[], nx={**FN, "ready": False}), "2026-12-27", te=K(log=[], nx={**TN, "ready": False}), sh=K(log=[], nx={**G, "date": "2026-12-28", "go": None})), ["12/28（一） 15:00 做多", "分數算到 12/24，最新一天的還沒公布", "每一筆（還沒有）", "等美股收盤", "12/28（一） 15:05 看要不要做", "等晚上走完", "12/28（一） 08:50 看要不要做"], "12/28（一） 15:00 做多"),
    "晚上單進行中": (W(K(T("2026-12-28", 38500, None, None, 212), nx=NN), K(nx=FN)), ["做多中 +212 點", "12/28 15:00 從 38,500 做多，現在 +212 點", "停利 39,000、停損 37,500，都沒碰到凌晨 5 點前出"], "波動大的晚上做多 +212 點"),
    "恐慌要做": (W(K(nx={**NN, "go": False}), K(nx={**FN, "score": 88, "go": True})), ["現在波動太小，不做", "下一個交易日 08:45 做多", "最多抱 3 天"], "下一個交易日 08:45 做多"),
    "有成績": (W(K(log=[T("2027-02-02", 40000, 40500, 2, 492, True, True)] + OLD, rec={"n": 21, "win": .619, "pts": 64, "sum": 1344}, nx=NN), K(T("2027-02-01", 40000, None, None, -310, at="08:45"), nx={**FN, "score": None}), "2027-02-03"), ["62%", "+64", "補記", "2/1 08:45 從 40,000 做多，現在 −310 點", "都沒碰到第 3 天收盤出"], "恐慌單 −310 點"),
    "三種都要做": (W(K(nx={**NN, "go": False}), K(nx=FN), te=K(log=[], nx={**TN, "vix": 24.6, "low": True, "go": True}), sh=K(log=[], nx={**G, "date": "2026-12-28", "go": True})), ["今天 15:05 做多", "VIX 24.6（要 20 以上），標普在 5 日線下面（要在下面）", "今天 08:50 做空", "前一晚留下長下影。停利約 416 點、停損約 833 點，收盤前一定出"], "今天 08:50 做空"),
    "兩種進行中": (W(K(nx=NN), K(nx=FN), te=K(T("2026-12-28", 38000, None, None, -120, at="15:05"), nx=TN), tr=K(T("2026-12-28", 37900, None, None, 55, at="21:35"), nx=G)), ["12/28 21:35 從 37,900 做多，現在 +55 點", "做多中 −120 點"], "2 種進行中"),
    "白天單進行中": (W(K(nx=NN), K(nx=FN), m={**K(T("2026-12-28", 38100, None, None, 145, side=-1, at="11:05"), log=MO, nx=MN), "today": -1}), ["12/28 11:05 從 38,100 做空，現在 +145 點", "停利 37,600、停損 39,100，都沒碰到收盤前出"], "順著大動做 +145 點"),
    "白天沒單": (W(K(nx=NN), K(nx=FN), m={**K(log=MO, nx={**MN, "date": "2026-12-29", "lo": None}), "today": 0, "wait": 2}), ["有 2 筆的 K 棒有漏，等資料補齊再算", "12/29（二） 10:30～12:30 看要不要做", "走得比平常大很多就順著做", "今天走得不夠大，沒有單", "上一筆 12/23 做空：時間到 +364 點"], "今天 15:00 做多"),
    "兩張單等進場": ({**W(K(nx=NN), K(nx=FN)), "pair": PAIR()}, ["你的兩張單", "等進場訊號", "上一筆 12/22 做空：兩張合計 +512 點", "427 次賺 49%（隨便進場 35%），兩張合計每次平均 +35 點；最慘一次 −815 點，中間最多吐回 6,201 點", "2024 年 −4、2025 年 +19、2026 年 +99", "滿 290 次", "427 次賺 68%", "多方訊號", "假跌破站回：晚上跌破白天最低點"], "今天 15:00 做多"),
    "兩張單剛進場": ({**W(K(nx=NN), K(nx=FN)), "pair": PAIR(PT([None, None], [120, 120]))}, ["12/29 21:35 從 38,000 做多", "第一張：到 38,198 就走，現在 +120 點", "第二張：第一張走了以後守成本，出現空方訊號才出", "停損：37,870，碰到兩張一起出", "進場原因：小三重底"], "兩張單做多 +240 點"),
    "第一張走了": ({**W(K(nx=NN), K(nx=FN)), "pair": PAIR(PT([38198, None], [190, 322]), {"n": 12, "win": .5, "pts": 41, "sum": 492})}, ["第一張：12/29 22:40 走了，+190 點", "第二張：守成本 38,000，出現空方訊號就出，現在 +322 點", "上線後 12 次，賺 50%，平均 +41 點"], "兩張單做多 +512 點"),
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
        await row.screenshot(path=str(OUT / f"{name}_{w}_收.png"))
        for k in ("shadow", "move", "tense", "triple", "night", "fear"):
            for q in (k, f"{k}-old", f"{k}-log"):
                await row.locator(f'details[data-k="{q}"] > summary').click()
        for q in ("pair-old", "pair-w", "pair-log") if data.get("pair") else ():
            await row.locator(f'details[data-k="{q}"] > summary').click()
        await row.locator('details[data-k="rule"] > summary').click()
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
