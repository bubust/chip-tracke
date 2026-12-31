"""B74 大盤解析 API（PLAN-B74 §7）；B75 加 sym＝TWII／TX、分 K 排程（PLAN-B75 §3.4、§9）"""
from __future__ import annotations

import logging
import threading
from datetime import date

import gzip
import json
import re

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from . import data as D, futdata as FD, panel as P, service as S, voldata as VD

log = logging.getLogger(__name__)
router = APIRouter()
_refresh = {"running": False, "error": None, "finished": None}


def startup():
    """伺服器啟動：建表、沒有歷史就背景回補（Yahoo／證交所／FinMind）"""
    try:
        D.init_db()
        D.ensure_history(background=True)
        D.ensure_chips_history(background=True)
        FD.ensure_history(background=True)
        VD.ensure(background=True)              # B80：加權盤中量（近 45 天）＋每日成交金額（2020 起），缺的才補
        import threading
        from . import optoi as OI                # B177 選擇權未平倉：開機背景抓一次最近的
        threading.Thread(target=OI.update, daemon=True, name="optoi-init").start()
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 啟動初始化失敗：{e}")


@router.get("/api/wave/snapshot")
def api_snapshot(request: Request, force: int = 0, sym: str = "TWII"):
    if sym not in S.SYMS:
        raise HTTPException(status_code=400, detail="sym 只能是 TWII 或 TX")
    snap = S.snapshot(force=bool(force), sym=sym)
    # B80：快照約 300KB（多了 15 分 K、量、價位梯）→ 瀏覽器支援就壓縮（只壓這個端點，不動整個網站的串流回應）
    body = json.dumps(snap, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8")
    if "gzip" in (request.headers.get("accept-encoding") or "").lower() and len(body) > 2048:
        return Response(gzip.compress(body, compresslevel=5), media_type="application/json",
                        headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
    return Response(body, media_type="application/json")


@router.post("/api/wave/ask")
def api_ask(body: dict):
    """B158 問問題：用這一刻的快照當資料，AI 回答＋建議（價位只准用系統算好的；△）"""
    from . import ask as A
    sym = body.get("sym") or "TWII"
    if sym not in S.SYMS:
        raise HTTPException(status_code=400, detail="sym 只能是 TWII 或 TX")
    tf = body.get("tf") if body.get("tf") in A.TF_NAME else "1d"
    q = str(body.get("q") or "")
    hist = [{"q": x["q"], "a": x["answer"]} for x in reversed(A.history_list(3, sym))]   # B160：上下文用存下來的（換裝置也接得上）
    r = A.ask(S.snapshot(sym=sym), q, tf, hist)
    if r.get("ok"):
        try:
            r["id"] = A.save(sym, tf, q.strip()[:300], r)
        except Exception as e:     # noqa: BLE001
            log.warning(f"[wave] 問答存檔失敗：{e}")
    return r


@router.get("/api/wave/ask/history")
def api_ask_history(limit: int = 50):
    """B160 以前問過的問題和回答（新的在前）"""
    from . import ask as A
    return {"rows": A.history_list(min(max(limit, 1), 200))}


@router.delete("/api/wave/ask/{qid}")
def api_ask_delete(qid: int):
    from . import ask as A
    return A.delete(qid)


@router.get("/api/wave/quote")
def api_quote(sym: str = "TWII"):
    """B108 即時價（盤中前端每 15 秒問一次；伺服器 10 秒快取）"""
    if sym not in S.SYMS:
        raise HTTPException(status_code=400, detail="sym 只能是 TWII 或 TX")
    return S.quote(sym)


@router.get("/api/wave/bigday")
def api_bigday():
    """B248 台指期「大漲大跌日順著做」記錄（只記錄、不是進場單）"""
    from . import bigday as BD
    return BD.cached()


@router.get("/api/wave/futlog")
def api_futlog():
    """B253／B254／B258 台指期六種單（五種不留倉、恐慌單最多抱 3 天）記錄（只記錄、不是進場單）"""
    from . import futlog as FL
    return FL.cached()


@router.get("/api/wave/learn")
def api_learn():
    """B261 台指期學習程式：盯盤、記單、每週重學（只記錄、不是進場單）"""
    from . import learn as LN
    return LN.cached()


@router.get("/api/wave/watch")
def api_watch():
    """B263 團隊看盤圖：盯盤的日子、每個人上線後的成績（回測的在靜態檔 watch_bt/）"""
    from . import watch as WT
    return WT.index()


@router.get("/api/wave/watch/day")
def api_watch_day(d: str):
    """B263 某一天的 5 分 K＋每個人的進出場＋每次看盤（格式跟 watch_bt/ 的一天一樣）"""
    from . import watch as WT
    try:
        date.fromisoformat(d)
    except ValueError:
        raise HTTPException(status_code=400, detail="日期格式不對")
    return WT.day(d)


@router.get("/api/wave/practice")
def api_practice():
    """B285 跑圖練習：自己的成績＋哪些日子有成交量"""
    from . import practice as PR
    return PR.index()


@router.get("/api/wave/practice/bars")
def api_practice_bars(m: str):
    """B285 某個月的 5 分 K＋成交量（bars5，2026-09 起；格式跟 watch_bt/ 一樣，多了 v）"""
    from . import practice as PR
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", m):
        raise HTTPException(status_code=400, detail="月份格式不對")
    return PR.month(m)


@router.post("/api/wave/practice")
async def api_practice_save(request: Request):
    """B285 存一題的成績（要登入，跟其他寫入一樣）"""
    from . import practice as PR
    raw = await request.body()
    if len(raw) > PR.MAX_JSON * 2:
        raise HTTPException(status_code=413, detail="這一題太大了")
    try:
        return PR.save(json.loads(raw))
    except (ValueError, TypeError, AttributeError) as e:
        raise HTTPException(status_code=400, detail=str(e) or "格式不對")


@router.delete("/api/wave/practice/{rid}")
def api_practice_delete(rid: str):
    from . import practice as PR
    return PR.remove(rid)


@router.get("/api/wave/status")
def api_status():
    with D.db() as c:
        b5 = {r["sym"]: {"n": r["n"], "last": FD.tw_dt(r["mx"]).strftime("%Y-%m-%d %H:%M")}
              for r in c.execute("SELECT sym, COUNT(*) n, MAX(ts) mx FROM bars5 GROUP BY sym").fetchall()}
        fd = c.execute("SELECT COUNT(*) n, MAX(date) mx FROM fut_daily").fetchone()
        fc = c.execute("SELECT COUNT(*) n, MAX(date) mx FROM fut_chips").fetchone()
    return {"sources": D.status(), "refresh": _refresh, "counts": {s: D.count_idx(s) for s in D.SYMS},
            "bars5": b5, "fut_daily": {"n": fd["n"], "last": fd["mx"]}, "fut_chips": {"n": fc["n"], "last": fc["mx"]},
            "volume": VD.status()}


def refresh_job(chips: bool = True):
    if _refresh["running"]:
        return False
    _refresh.update(running=True, error=None)
    try:
        S.refresh_all(chips=chips)
    except Exception as e:     # noqa: BLE001
        log.exception("[wave] 更新失敗")
        _refresh["error"] = str(e)[:200]
    finally:
        _refresh.update(running=False, finished=D.tw_now().strftime("%Y-%m-%d %H:%M:%S"))
    return True


@router.post("/api/wave/refresh")
def api_refresh():
    if _refresh["running"]:
        return {"ok": True, "running": True}
    threading.Thread(target=refresh_job, daemon=True).start()
    return {"ok": True, "started": True}


@router.get("/api/wave/brief")
def api_brief(sym: str = "TX", tf: str = "1d"):
    """B161 大盤解析純文字摘要（現價、各週期方向、她的看法、🤖 引擎、價位；跟「問問題」給 AI 的同一份）——給每日深度研究的報告讀"""
    from fastapi.responses import PlainTextResponse
    from . import ask as A
    if sym not in S.SYMS:
        raise HTTPException(status_code=400, detail="sym 只能是 TWII 或 TX")
    return PlainTextResponse(A.build_context(S.snapshot(sym=sym), tf if tf in A.TF_NAME else "1d"), media_type="text/plain; charset=utf-8")


@router.get("/api/wave/report")
def api_report(part: str = "wave"):
    """研究報告（純文字）：part＝wave（B74 research/wave/REPORT.md）／futures（B75 research/futures/REPORT.md）"""
    import os
    from fastapi.responses import PlainTextResponse
    if part not in ("wave", "futures"):
        raise HTTPException(status_code=400, detail="part 只能是 wave 或 futures")
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "research", part, "REPORT.md")
    try:
        with open(p, encoding="utf-8") as fh:
            return PlainTextResponse(fh.read(), media_type="text/plain; charset=utf-8")
    except OSError:
        raise HTTPException(status_code=404, detail="研究報告不存在")


@router.get("/api/wave/panel")
def api_panel():
    return P.latest()


@router.post("/api/wave/panel/run")
def api_panel_run():
    if not P.providers():
        raise HTTPException(status_code=400, detail="還沒設定任何 AI 金鑰（GEMINI_API_KEY／GROQ_API_KEY）")
    try:
        jid = P.start(S.panel_snapshot, "manual")
    except OverflowError as e:
        raise HTTPException(status_code=429, detail=str(e))
    return {"job": jid}


@router.get("/api/wave/panel/job/{jid}")
def api_panel_job(jid: str):
    return P.job(jid)


# ── 排程與推播用 ──────────────────────────────────────────────────────────────
def _bigday():
    try:
        from . import bigday as BD
        BD.tick()
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 大漲大跌日記錄失敗：{e}")


def _futlog(inputs: bool = False):
    try:
        from . import futlog as FL
        FL.tick(inputs=inputs)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 台指期試單記錄失敗：{e}")


def _futmove():
    try:
        from . import futlog as FL
        FL.watch()
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 白天單記錄失敗：{e}")


def _learn(force: bool = False):
    try:
        from . import learn as LN
        LN.tick(force=force)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 學習程式盯盤失敗：{e}")


def _study():
    """B261 先把走完的時段收進考題庫，該重學的才學（每週、每月一次）；重工作要排隊"""
    try:
        import jobs
        from . import learn as LN
        with jobs.heavy("wave_learn"):
            LN.tick(force=True)                          # 第一次上線：裡面會先學一次
            if LN.stale(D.tw_now()):
                LN.study()
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 學習程式重學失敗：{e}")


def scheduled(kind: str):
    """08:20 國外指數＋台指期夜盤＋重算；13:45 加權收盤；13:50 分 K 存檔；16:30 籌碼＋逐筆檔補分 K＋重算＋AI 圓桌；
    10:46／10:52／11:05 大漲大跌日記錄（B248）；08:46／08:52／08:57／15:01／15:07／15:12／17:10／19:10／21:10 台指期試單記錄（B253、B258）；10:36～12:41 每 5 分鐘看白天單（B254）；開盤中每 5 分鐘學習程式盯盤、二～六 06:05 看要不要重學（B261）；21:40 融資；05:10、05:40（二～六）夜盤分 K 存檔；夜盤 22:40～04:40 每小時存分 K（B83）"""
    try:
        wd = D.tw_now().weekday()
        if kind == "night_close":
            if 1 <= wd <= 5:
                FD.live_bars("TX")
                _futlog()                                # B253：昨晚那筆的結果
                _learn(force=True)                       # B261：昨晚的結果＋昨晚的考題
                S.snapshot(force=True, sym="TX")
            return
        if kind == "learn":                              # B261 開盤中每 5 分鐘：沒有新的看盤點、手上也沒單就直接回來
            _learn()
            return
        if kind == "study":
            _study()
            return
        if kind == "futlog":                             # B253 08:46 恐慌單、15:01 晚上單進場（只記錄、不推播）
            if wd < 5:
                _futlog()
            return
        if kind == "futmove":                            # B254 10:36～12:41 每 5 分鐘：白天順著大動做（只記錄、不推播）
            if wd < 5:
                _futmove()
            return
        if kind == "bigday":                             # B248 10:46／10:52／11:05：大漲大跌日記一筆（只記錄、不推播）
            if wd < 5:
                _bigday()
            return
        if kind == "night_save":                          # B83：夜盤每小時存一次分 K（沒人開網頁時夜盤會整段沒存到）
            if FD.in_session("TX"):
                FD.live_bars("TX")
                _futlog()                                # B258：小三重底每小時看一次
            return
        if kind == "intraday_close":
            if wd < 5:
                FD.live_bars("TX")
                FD.live_bars("TWII")
                S.fill_twii_today()
                try:                                     # B80：今天加權盤中量＋本月每日成交金額
                    VD.backfill_twii_vol(days=3, max_days=2)
                    VD.update_turnover(1)
                except Exception as e:     # noqa: BLE001
                    log.warning(f"[wave] 收盤存量失敗：{e}")
                _bigday()                                # B248：今天那筆的結果
                _futlog()
                _learn(force=True)                       # B261：今天的結果＋今天的考題
                S.snapshot(force=True, sym="TX")
                S.snapshot(force=True)
            return
        if wd >= 5:
            return
        if kind in ("premarket", "chips"):       # B177 選擇權未平倉（期交所收盤後才有；08:20 補前一天、16:30 抓今天）
            try:
                from . import optoi as OI
                OI.update()
            except Exception as e:     # noqa: BLE001
                log.warning(f"[wave] 選擇權未平倉失敗：{e}")
        if kind == "premarket":
            refresh_job(chips=False)
            _futlog(inputs=True)                         # B253：昨天的選擇權還沒補到的話，開盤前最後一次
        elif kind == "close":
            refresh_job(chips=False)
        elif kind == "chips":
            try:                                         # B80：補缺的加權盤中量（每次 ≤5 天，還有缺下次接著補）
                VD.backfill_twii_vol(max_days=5)
                VD.update_turnover(1)
            except Exception as e:     # noqa: BLE001
                log.warning(f"[wave] 補量失敗：{e}")
            refresh_job(chips=True)
            _bigday()                                    # B248：逐筆檔補齊以後，把漏掉的補記
            _futlog(inputs=True)
            _learn(force=True)
            if P.providers():
                P.start(S.panel_snapshot, "auto")
        elif kind == "margin":
            refresh_job(chips=True)
            _futlog(inputs=True)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 排程 {kind} 失敗：{e}")


def push_lines(snap: dict | None = None) -> list:
    """08:30 盤前推播的大盤段（HTML，Telegram）；算不出來回 []"""
    import html as _h
    snap = snap or S.snapshot()
    if not snap or not snap.get("ok"):
        return []
    md = lambda d: f"{int(d[5:7])}/{int(d[8:10])}" if d and len(d) >= 10 else d
    L = [f"🌊 <b>加權 {snap['price']:,.0f}</b>（{md(snap['asof']['date'])} 收，{snap.get('chg_pct'):+.2f}%）"]
    mid = (snap.get("waves") or {}).get("mid") or {}
    p, a = mid.get("primary"), mid.get("alternate")
    if p:
        s = f"劇本：{_h.escape(p['text'])}"
        if a:
            s += f"（替代：{_h.escape(a['text'])}）"
        if p.get("invalid") is not None:
            s += f"；{'跌破' if p['invalid_side'] == 'below' else '漲過'} {p['invalid']:,.0f} 主要劇本失效"
        L.append(s)

    def zz(lst):
        if not lst:
            return "—"
        z = lst[0]
        h = z.get("hold") or {}
        tag = f"，守 {h['rate'] * 100:.0f}%" if h.get("rate") is not None else ""
        return f"{z['price']:,.0f}（{_h.escape(z['type_name'])}{tag}）"
    for k, nm in (("short", "短線"), ("swing", "波段")):
        lv = snap["levels"][k]
        L.append(f"{nm}　撐 {zz(lv['support'])}／壓 {zz(lv['resistance'])}")
    ks = (snap.get("key") or {}).get("short")
    if ks:
        L.append(f"短線{ks['kind']} {ks['price']:,.0f}（{'跌破' if ks['side'] == 'below' else '站上'}＝這一段可能結束）")
    ad = snap.get("advice") or {}
    if ad.get("ok"):
        cs = "；".join(f"{'站上' if c['side'] == 'up' else '跌破'} {c['price']:,.0f} {_h.escape(c['act'].split('→')[-1].strip())}"
                      for c in [next((x for x in ad.get("conds") or [] if x["side"] == sd), None) for sd in ("up", "down")] if c)
        L.append(f"💡 操作：建議持股 {ad['range']['lo']}～{ad['range']['hi']}%" + (f"（{cs}）" if cs else ""))
    orf = snap.get("open_ref")
    if orf and orf.get("night_ret") is not None:
        L.append(f"台指期夜盤 {orf['night_ret']:+.2f}% → 加權今天開盤參考 {orf['gap']:+.2f}%（±{orf['gap_sd']:.1f}%）")
    so = (snap.get("global") or {}).get("sox_overnight")
    if so and so.get("tw_expect") is not None:
        L.append(f"費半 {md(so['date'])} {so['sox_ret']:+.2f}% → 加權今天歷史平均 {so['tw_expect']:+.2f}%（±{so['sd']:.1f}%）")
    h20 = (snap.get("forecast") or {}).get("h20")
    if h20:
        L.append(f"歷史 20 天：上漲 {h20['p_up'] * 100:.0f}%，八成在 {h20['lo_px']:,.0f}～{h20['hi_px']:,.0f}")
    try:
        lt = P.latest().get("result") or {}
        mo = lt.get("moderator") or {}
        if mo.get("summary") and lt.get("day"):
            if lt.get("mode") == "single":
                who = ((lt.get("participants") or [{}])[0] or {}).get("name", "AI")
                head = f"🤖 只有 {_h.escape(str(who))} 的看法"
                tail = ""
            else:
                head = "🤖 AI 圓桌"
                tail = f"（{_h.escape(str(mo.get('agree_count', '')))}）"
            L.append(f"{head}（{md(lt['day'])}）：{_h.escape(str(mo.get('stance', '')))}・{_h.escape(str(mo['summary']))}{tail}")
    except Exception:     # noqa: BLE001
        pass
    L.append("（規則數浪＋歷史條件推估，不是投資建議）")
    return L
