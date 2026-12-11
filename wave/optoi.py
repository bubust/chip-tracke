"""B177 台指選擇權未平倉（用戶 12/11：她說「期貨眼下 36,600～36,500 是破千口結算的地板」，問這個籌碼資料抓不抓得到）。
來源：期交所「選擇權每日交易行情」下載（optDataDown，每個到期別、每個履約價的未沖銷契約數；收盤後才有，盤中 MIS 沒有未平倉）。
看法（她的用法）：最近要結算的那個合約，Put 未平倉 ≥ 1,000 口的履約價＝地板、Call ≥ 1,000 口＝天花板。
例：12/10 收盤，12/11 結算的週五選 F2：Put 36,500 有 1,016 口（36,600 只有 382 口）＝她說的「破千口結算的地板」。
還沒回測 △：只是把籌碼位置列出來，不是買賣訊號。"""
from __future__ import annotations

import csv
import io
import json
import logging
import os
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional

log = logging.getLogger(__name__)
TW = timezone(timedelta(hours=8))
URL = "https://www.taifex.com.tw/cht/3/optDataDown"
PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "chip_data", "opt_oi.json")
MIN_OI = 1000
KEEP_DAYS = 10


def _ymd(x: str) -> str:
    """日期欄位統一成 YYYY-MM-DD：2026/12/10、2026-12-10、20261210、民國 1151210 都接受；看不懂回空字串"""
    x = x.strip()
    p = [q for q in x.replace("-", "/").split("/") if q]
    if len(p) == 3 and all(q.isdigit() for q in p):
        y = int(p[0]) + (1911 if len(p[0]) <= 3 else 0)
        return f"{y:04d}-{int(p[1]):02d}-{int(p[2]):02d}"
    if x.isdigit() and len(x) in (7, 8):
        y = int(x[:-4]) + (1911 if len(x) == 7 else 0)
        return f"{y:04d}-{x[-4:-2]}-{x[-2:]}"
    return ""


def parse(text: str) -> dict:
    """optDataDown 的 CSV（已解碼）→ {交易日 'YYYY-MM-DD': {到期別: {"due": 'YYYY-MM-DD', "put": {履約價: 口}, "call": {…}}}}。只用一般交易時段"""
    out: dict = {}
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return out
    hd = [h.strip() for h in rows[0]]
    try:
        ix = {k: hd.index(k) for k in ("交易日期", "到期月份(週別)", "履約價", "買賣權", "未沖銷契約數", "交易時段")}
    except ValueError:
        return out
    idue = hd.index("契約到期日") if "契約到期日" in hd else None
    for r in rows[1:]:
        if len(r) <= max(ix.values()):
            continue
        if r[ix["交易時段"]].strip() not in ("一般", ""):
            continue
        oi = r[ix["未沖銷契約數"]].strip().replace(",", "")
        if not oi.isdigit():
            continue
        try:
            k = int(float(r[ix["履約價"]]))
        except ValueError:
            continue
        d = _ymd(r[ix["交易日期"]])
        exp = r[ix["到期月份(週別)"]].strip()
        due = _ymd(r[idue]) if idue is not None and idue < len(r) else ""
        if not d:
            continue
        side = "put" if "賣" in r[ix["買賣權"]] else "call"
        c = out.setdefault(d, {}).setdefault(exp, {"due": due, "put": {}, "call": {}})
        c[side][k] = int(oi)
    return out


def fetch(day: date, post=None) -> dict:
    post = post or (lambda u, data: httpx_post(u, data))
    raw = post(URL, {"down_type": "1", "commodity_id": "TXO", "commodity_id2": "",
                     "queryStartDate": day.strftime("%Y/%m/%d"), "queryEndDate": day.strftime("%Y/%m/%d")})
    return parse(raw.decode("big5", "ignore") if isinstance(raw, (bytes, bytearray)) else raw)


def httpx_post(u: str, data: dict) -> bytes:
    import httpx
    return httpx.post(u, data=data, headers={"User-Agent": "Mozilla/5.0"}, timeout=60).content


def load(path: Optional[str] = None) -> dict:
    try:
        with open(path or PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:     # noqa: BLE001
        return {}


def save(data: dict, path: Optional[str] = None) -> None:
    keep = dict(sorted(data.items())[-KEEP_DAYS:])
    p = path or PATH
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(keep, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def update(now: Optional[datetime] = None, post=None, path: Optional[str] = None) -> Optional[str]:
    """抓最近一個有資料的交易日（今天 14:30 以後先試今天，往前最多 6 天）；存檔。回抓到的日期，沒抓到回 None"""
    now = now or datetime.now(TW)
    d = now.date() if (now.hour, now.minute) >= (14, 30) else now.date() - timedelta(days=1)
    data = load(path)
    for _ in range(7):
        if d.weekday() < 5:
            k = d.strftime("%Y-%m-%d")
            if k in data and data[k]:
                return k
            try:
                got = fetch(d, post)
            except Exception as e:     # noqa: BLE001
                log.info(f"[optoi] {k}：{e}")
                got = {}
            if got.get(k):
                data[k] = got[k]
                save(data, path)
                return k
            time.sleep(0.3) if post is None else None
        d -= timedelta(days=1)
    return None


def _label(code: str, due: str) -> str:
    md = f"{int(due[5:7])}/{int(due[8:10])}" if len(due) == 10 and due[5:7].isdigit() and due[8:10].isdigit() else due
    if len(code) == 6:
        return f"月選（{md} 結算）"
    kind = "週五選" if "F" in code[6:] else "週三選" if "W" in code[6:] else "週選"
    return f"{kind} {code[6:]}（{md} 結算）"


def walls(snapshot: dict, price: float, min_oi: int = MIN_OI, win: float = 0.08) -> Optional[dict]:
    """最近一個交易日的未平倉 → 最近要結算的合約（＋最近的月選，如果不是同一個）的地板／天花板。
    還在交易的合約＝到期日在資料日之後（當天結算的已經結束）。地板＝現價以下最近的 Put ≥ min_oi 口；天花板＝現價以上最近的 Call ≥ min_oi 口；
    另外列現價 ±win 內的千口 Put／Call、未平倉最多的履約價"""
    if not snapshot:
        return None
    d = max(snapshot)
    cons = [(code, c) for code, c in snapshot[d].items() if len(c.get("due", "")) == 10 and c["due"] > d]
    if not cons:
        return None
    cons.sort(key=lambda x: (x[1]["due"], len(x[0])))
    pick = [cons[0]]
    mon = next((x for x in cons if len(x[0]) == 6), None)
    if mon and mon[0] != cons[0][0]:
        pick.append(mon)
    out = []
    for code, c in pick:
        put = {int(k): v for k, v in c["put"].items()}
        call = {int(k): v for k, v in c["call"].items()}
        pw = sorted((k, v) for k, v in put.items() if v >= min_oi)
        cw = sorted((k, v) for k, v in call.items() if v >= min_oi)
        fl = max(((k, v) for k, v in pw if k <= price), default=None)
        ce = min(((k, v) for k, v in cw if k >= price), default=None)
        lo, hi = price * (1 - win), price * (1 + win)
        out.append({"code": code, "due": c["due"], "label": _label(code, c["due"]),
                    "floor": {"k": fl[0], "oi": fl[1]} if fl else None, "ceiling": {"k": ce[0], "oi": ce[1]} if ce else None,
                    "put_walls": [[k, v] for k, v in pw if lo <= k <= hi], "call_walls": [[k, v] for k, v in cw if lo <= k <= hi],
                    "max_put": max(put.items(), key=lambda x: x[1]) if put else None, "max_call": max(call.items(), key=lambda x: x[1]) if call else None})
    return {"date": d, "min_oi": min_oi, "contracts": out,
            "note": f"台指選擇權未平倉（期交所 {d} 收盤資料，每天 16:30 更新）：Put ≥ {min_oi:,} 口＝地板、Call ≥ {min_oi:,} 口＝天花板；還沒回測 △"}


def text(w: Optional[dict]) -> str:
    """一句話（給問問題、晨報摘要用）"""
    if not w or not w.get("contracts"):
        return ""
    f = lambda x: f"{x:,}"                                            # noqa: E731
    parts = []
    for c in w["contracts"]:
        a = f"地板 Put {f(c['floor']['k'])}（{f(c['floor']['oi'])} 口）" if c["floor"] else "下方沒有千口 Put"
        b = f"天花板 Call {f(c['ceiling']['k'])}（{f(c['ceiling']['oi'])} 口）" if c["ceiling"] else "上方沒有千口 Call"
        parts.append(f"{c['label']}：{a}、{b}")
    return f"選擇權未平倉（{w['date']} 收盤，千口＝≥{w['min_oi']:,} 口）：" + "；".join(parts)
