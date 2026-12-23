"""B158 大盤解析「問問題」（用戶 12/4：「這邊加上一個讓我問問題的地方，然後系統給我建議」）。
把這一刻的快照（現價、各週期方向、舊版＝她的看法、🤖 引擎、價位、持股建議）整理成一份資料，連同問題交給 AI（AI 圓桌同一套：有金鑰的 Gemini／Claude…）。
規則：價位只准用資料裡有的（回答裡出現資料沒有的價位會標出來）、白話、分清楚她 vs 引擎、建議寫成「如果…就…、停損放哪」、系統判斷都 △。"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
import time
from typing import Optional

from . import panel as P

log = logging.getLogger(__name__)
_LOCK = threading.Lock()
TF_NAME = {"15m": "15 分", "30m": "30 分", "60m": "60 分", "1d": "日 K", "1wk": "週 K"}


def _n(v) -> str:
    try:
        return f"{float(v):,.0f}"
    except (TypeError, ValueError):
        return "—"


def _view_lines(v: dict, who: str) -> list:
    out = []
    if v.get("where"):
        out.append(f"{who}位置：{v['where']}")
    for p in v.get("plays") or []:
        out.append(f"{who}做法［{p.get('tag', '')}］{p.get('t', '')}")
    tl = v.get("tiles") or {}
    for k, nm in (("up", "上方"), ("down", "下方"), ("stop", "改判")):
        x = tl.get(k)
        if x:
            out.append(f"{who}{nm}：{_n(x.get('price'))}（{x.get('name', '')}；{x.get('act', '')}）")
    for s in v.get("scen") or []:
        out.append(f"{who}劇本「{s.get('title', '')}」{'（現在）' if s.get('now') else ''}：{s.get('tag', '')}；" + "；".join(s.get("notes") or []))
    if v.get("flip"):
        out.append(f"{who}{v['flip']}")
    return out


def build_context(snap: dict, tf: str) -> str:
    """快照 → 給 AI 的資料（純文字；只放現在這個週期＋日 K）"""
    L = []
    sess = (snap.get("sess") or {}).get("cur") or {}
    L.append(f"商品：{snap.get('name', '')}；資料時間 {snap.get('generated', '')}；現價 {_n(snap.get('price'))}"
             + (f"（{sess.get('label', '')} {sess.get('date', '')}，漲跌 {_n(sess.get('chg'))} 點、{sess.get('chg_pct', '—')}%）" if sess else ""))
    try:                                                              # B192 用戶看到的最上面四塊放最前面：回答不能跟上面打架
        from . import brief as BR
        L += BR.text(snap.get("brief"))
    except Exception:     # noqa: BLE001
        pass
    if snap.get("ladder_text"):
        L.append(f"各週期方向：{snap['ladder_text']}")
    try:                                                              # B177 選擇權未平倉（她說的「破千口結算的地板」）
        from . import optoi as OI
        ot = OI.text(snap.get("optoi"))
        if ot:
            L.append(ot)
    except Exception:     # noqa: BLE001
        pass
    for r in snap.get("ladder") or []:
        k = r.get("key") or {}
        L.append(f"{r.get('label', '')}：{r.get('title', '')}；{k.get('kind', '')} {_n(k.get('price'))}；下方支撐 {_n((r.get('s1') or {}).get('price'))}、"
                 f"上方壓力 {_n((r.get('r1') or {}).get('price'))}")
    adv = snap.get("advice") or {}
    if adv.get("headline"):
        L.append(f"持股建議（回測 △）：{adv['headline']}")
        for x in (adv.get("lines") or [])[:4]:
            L.append(f"　{x.get('k', '')}：{x.get('t', '')}")
    card = (((snap.get("nest") or {}).get("60m") or {}).get("tiers") or {}).get("card") or {}
    views = card.get("views") or {}
    for t in dict.fromkeys([tf, "1d"]):
        v = views.get(t)
        if v:
            L += _view_lines(v, f"舊版（她 @fanny55520 的看法）{TF_NAME.get(t, t)} ")
    eng = snap.get("engine") or {}
    for t in dict.fromkeys([tf, "1d"]):
        if (eng.get("texts") or {}).get(t):
            L.append(f"🤖 引擎（只看轉折自己算）{eng['texts'][t]}")
        pl = (eng.get("plans") or {}).get(t) or {}
        for s in pl.get("scen") or []:
            L.append(f"🤖 引擎 {TF_NAME.get(t, t)} 劇本「{s.get('title', '')}」{'（現價在這邊）' if s.get('now') else ''}：{s.get('tag', '')}")
    for g in ((eng.get("by_tf") or {}).get(tf) or [])[:12]:
        L.append(f"🤖 引擎價位 {_n(g.get('p'))}：{'、'.join(g.get('notes') or [])}")
    return "\n".join(L)


def build_prompt(ctx: str, q: str, tf: str, history: Optional[list] = None) -> str:
    h = ""
    for x in (history or [])[-3:]:
        h += f"\n用戶先前問：{str(x.get('q', ''))[:200]}\n你先前答：{str(x.get('a', ''))[:600]}"
    return f"""你是台股「戰術中心」網站的看盤助理，用戶正在看「大盤解析」{TF_NAME.get(tf, tf)}。用下面的【系統資料】回答用戶的問題，給具體建議。
規則：
1. 價位只准用【系統資料】裡出現的數字，不准自己算、不准編新的價位；資料沒有的就說「系統沒有算這個」。
2. 繁體中文白話，少用術語；數字講清楚是點數還是 %。
3. 分清楚「她（@fanny55520）的看法」和「系統（只看轉折自己算的）」，兩邊不一樣要講出來；用戶畫面最上面是【現在位階】【她怎麼看】【系統怎麼看】【進場單（做多、做空各一張）】，回答以這幾塊為準、不要跟它們打架。
4. 建議寫成條件：「如果…（哪個價位、怎麼收）→ 怎麼做」，有進場就要有停損／改判價位。
5. 系統的判斷和劇本都還沒回測通過（△），不要說得很肯定；最後一行提醒「只是依網站資料整理，不是投資建議」。
6. 3～10 行，先給結論。
只回 JSON：{{"answer": "回答（可以用 \\n 換行）", "levels": [用到的價位數字]}}

【系統資料】
{ctx}
{('【先前的對話】' + h) if h else ''}
【用戶的問題】
{q}"""


_NUM = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d{4,6})(?:\.\d+)?(?![\d%])")


def unknown_levels(answer: str, ctx: str, price: Optional[float]) -> list:
    """回答裡出現、但系統資料沒有的價位（離現價 ±40% 以內才算價位；±0.1% 算同一個）"""
    def nums(s):
        out = []
        for m in _NUM.finditer(s or ""):
            try:
                out.append(float(m.group(1).replace(",", "")))
            except ValueError:
                pass
        return out
    have = nums(ctx)
    bad = []
    for x in nums(answer):
        if price and not (0.6 * price <= x <= 1.4 * price):
            continue
        if not any(abs(x - h) <= 0.001 * max(h, 1) for h in have) and x not in bad:
            bad.append(x)
    return bad


# ── B160 用戶「我上次問的問題要幫我保留下來」：問答存在伺服器（換裝置也看得到）──────────────
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "chip_data", "wave_ask.db")


def _db(path: Optional[str] = None) -> sqlite3.Connection:
    c = sqlite3.connect(path or DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS ask_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, sym TEXT, tf TEXT, q TEXT, answer TEXT, "
              "who TEXT, model TEXT, sec REAL, warn TEXT, asof TEXT)")
    return c


def save(sym: str, tf: str, q: str, r: dict, path: Optional[str] = None, now: Optional[str] = None) -> int:
    from datetime import datetime, timedelta, timezone
    ts = now or datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    c = _db(path)
    try:
        cur = c.execute("INSERT INTO ask_log (ts, sym, tf, q, answer, who, model, sec, warn, asof) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (ts, sym, tf, q, r.get("answer"), r.get("who"), r.get("model"), r.get("sec"), json.dumps(r.get("warn") or []), r.get("asof")))
        c.commit()
        return int(cur.lastrowid)
    finally:
        c.close()


def history_list(limit: int = 50, sym: Optional[str] = None, path: Optional[str] = None) -> list:
    c = _db(path)
    try:
        sql = "SELECT * FROM ask_log" + (" WHERE sym=?" if sym else "") + " ORDER BY id DESC LIMIT ?"
        rows = c.execute(sql, ((sym, limit) if sym else (limit,))).fetchall()
    finally:
        c.close()
    return [{**dict(r), "warn": json.loads(r["warn"] or "[]")} for r in rows]


def delete(qid: int, path: Optional[str] = None) -> dict:
    c = _db(path)
    try:
        c.execute("DELETE FROM ask_log WHERE id=?", (int(qid),))
        c.commit()
    finally:
        c.close()
    return {"ok": True}


def ask(snap: dict, q: str, tf: str = "1d", history: Optional[list] = None, providers=None, ask_fn=None) -> dict:
    q = (q or "").strip()[:300]
    if not q:
        return {"ok": False, "msg": "請輸入問題"}
    ps = providers if providers is not None else P.providers()
    if not ps:
        return {"ok": False, "msg": "網站還沒設定 AI 金鑰（GEMINI_API_KEY 或 ANTHROPIC_API_KEY），沒辦法回答"}
    ctx = build_context(snap, tf)
    prompt = build_prompt(ctx, q, tf, history)
    if not _LOCK.acquire(timeout=90):
        return {"ok": False, "msg": "上一個問題還在回答，請等一下"}
    t0 = time.time()
    errs = []
    try:
        for p in ps:
            try:
                r = (ask_fn or P.ask)(p, prompt)
                j = r.get("json") or {}
                ans = str(j.get("answer") or "").strip()
                if not ans:
                    raise ValueError("回答是空的")
                return {"ok": True, "answer": ans, "who": p.get("name"), "model": r.get("model"), "sec": round(time.time() - t0, 1),
                        "warn": unknown_levels(ans, ctx, snap.get("price")), "asof": snap.get("generated")}
            except Exception as e:     # noqa: BLE001
                errs.append(f"{p.get('name')}：{P._clean(e)[:160]}")
        return {"ok": False, "msg": "AI 這次沒回答成功：" + "；".join(errs)}
    finally:
        _LOCK.release()
