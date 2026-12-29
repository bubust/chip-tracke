"""B276 跳空選股（純函式＋掃描策略，網站和 research/b276 共用）。用戶 12/29：「多方跳空跟空方跳空選出來，第一個跳空稱為表態，
第二個跳空叫做中繼；還有跳空往上但回檔沒有封閉缺口也可以抓出來，空方反之」。
- 向上跳空＝今天最低 > 昨天最高（至少 min_gap）；缺口下緣＝昨天最高，之後最低 ≤ 下緣＝補掉（封閉）。空方整個反過來。
- 表態＝第一個；中繼＝20 個交易日內的第二個，而且表態那個還沒補；再來是「第 3 個以上」（漲跌一大段了）。表態補掉或超過 20 天沒有新缺口，重新數。
- 回檔沒補＝最近一個缺口 20 天內，從跳空後最高點拉回至少 3%、缺口沒補，而且最近 3 天才創拉回低點（還在回檔附近）。
- 除權息、減資會造成假的向下跳空：掃描前先把事件日以前的價格接平（ex_events）；名單抓不到時照樣列，但標「除權息沒查到」。"""
from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

LINK, PULL, FRESH, SPLIT = 20, 0.03, 3, 0.105
KINDS = {1: "表態", 2: "中繼", 3: "第3個以上", 9: "回檔沒補"}
STRATEGIES = {"S_GAP_UP": "多方跳空（表態＝第一個向上跳空、中繼＝第二個、回檔沒補缺口）",
              "S_GAP_DN": "空方跳空（表態＝第一個向下跳空、中繼＝第二個、反彈沒補缺口）"}
PARAMS = {k: [{"key": "min_gap", "label": "缺口至少（%）", "type": "number", "default": 1, "min": 0, "max": 9, "step": 0.5},
              {"key": "min_price", "label": "最低股價", "type": "number", "default": 10, "min": 1, "max": 500, "step": 1},
              {"key": "min_vol_lots", "label": "20 日均量至少（張）", "type": "number", "default": 500, "min": 0, "max": 5000, "step": 50}]
          for k in STRATEGIES}
SHORT = {"S_GAP_DN"}
NEED = ("上市除權息", "上櫃除權息")                                        # 這兩張一定要有；減資、面額變更一年沒幾檔，而且多半一天跳超過 10.5%，本來就會被擋掉
EV_FILE = Path(__file__).resolve().parent / "chip_data" / "ex_events.json"
_EV: dict = {"t": 0.0, "d": None}


def states(h, l, side: int = 1, min_gap: float = 0.01) -> list:
    """每一天收盤後的狀態：None 或 {k 種類, g 缺口在第幾根, a 靠近昨天那邊的邊（補到這裡＝封閉）, b 另一邊, n 第幾個, pull 拉回幾成（0.05＝5%）}"""
    hi, lo = (np.asarray(h, float), np.asarray(l, float)) if side > 0 else (-np.asarray(l, float), -np.asarray(h, float))
    out, live, n = [None] * len(hi), [], 0                              # live＝這一串還沒補的缺口 [(根, 下緣, 上緣, 第幾個)]
    top = low = None
    for t in range(1, len(hi)):
        if live and lo[t] <= live[0][1]:                               # 表態補掉 → 這一串結束
            live, n = [], 0
        live = [g for g in live if lo[t] > g[1]]
        gap = (lo[t] - hi[t - 1]) / abs(hi[t - 1])
        if gap > 0 and gap >= min_gap - 1e-9:
            if not live or t - live[-1][0] > LINK:
                live, n = [], 0
            n = n + 1 if live else 1
            live.append((t, hi[t - 1], lo[t], n))
            top, low, lt = hi[t], None, t
            out[t] = {"k": min(n, 3), "g": t, "a": side * hi[t - 1], "b": side * lo[t], "n": n, "pull": 0.0}
            continue
        if not live or t - live[-1][0] > LINK:
            continue
        if hi[t] >= top:
            top, low = hi[t], None
        elif low is None or lo[t] <= low:
            low, lt = lo[t], t
        g = live[-1]
        if low is not None and (top - low) / abs(top) >= PULL and t - lt < FRESH:
            out[t] = {"k": 9, "g": g[0], "a": side * g[1], "b": side * g[2], "n": g[3], "pull": (top - low) / abs(top)}
    return out


# ── 除權息、減資、面額變更（把事件日以前的價格乘 參考價÷前一天收盤）──
def _num(v) -> Optional[float]:
    try:
        x = float(str(v).replace(",", "").strip())
        return x if x > 0 else None
    except ValueError:
        return None


def _day(s) -> str:
    m = re.match(r"\s*(\d{2,3})\D*(\d{2})\D*(\d{2})", str(s))
    return f"{int(m.group(1)) + 1911}{m.group(2)}{m.group(3)}" if m else ""


def parse_events(j: dict) -> list:
    """證交所／櫃買的除權息、減資、面額變更表 → [[日期, 股號, 倍數]]（四種表的前五欄都是 日期、股號、名稱、前收、參考價）"""
    rows = list(j.get("data") or [])
    for t in j.get("tables") or []:
        rows += t.get("data") or []
    out = []
    for r in rows:
        if len(r) < 5:
            continue
        d, sid, a, b = _day(r[0]), str(r[1]).strip(), _num(r[3]), _num(r[4])
        if d and re.fullmatch(r"\d{4}", sid) and a and b:
            out.append([d, sid, b / a])
    return out


def _sources(a: date, b: date) -> list:
    tw = {"startDate": a.strftime("%Y%m%d"), "endDate": b.strftime("%Y%m%d"), "response": "json"}
    tp = {"startDate": a.strftime("%Y/%m/%d"), "endDate": b.strftime("%Y/%m/%d"), "response": "json"}
    T, P = "https://www.twse.com.tw/rwd/zh/", "https://www.tpex.org.tw/www/zh-tw/bulletin/"
    return [("上市除權息", T + "exRight/TWT49U", tw), ("上市減資", T + "reducation/TWTAUU", tw), ("上市面額", T + "change/TWTB8U", tw),
            ("上櫃除權息", P + "exDailyQ", tp), ("上櫃減資", P + "revivt", tp)]


def fetch_events(day: Optional[date] = None, get=None, gap: float = 6.0) -> dict:
    """抓最近 120 天到今天的事件，存檔；某一張表抓不到就沿用上次的、並記在 miss（慢慢抓：證交所太快會擋）"""
    import httpx
    b = day or date.today()
    a, old = b - timedelta(days=120), _load()
    get = get or (lambda u, p: httpx.get(u, params=p, headers={"User-Agent": "Mozilla/5.0"}, timeout=25, follow_redirects=True).json())
    src, miss = dict(old.get("src") or {}), []
    for i, (nm, u, p) in enumerate(_sources(a, b)):
        if i and gap:
            time.sleep(gap)
        try:
            j = get(u, p)
            if not isinstance(j, dict) or not ("data" in j or "tables" in j or str(j.get("stat", "")).startswith("很抱歉")):
                raise ValueError("不是資料")
            src[nm] = {"day": b.strftime("%Y%m%d"), "rows": parse_events(j)}
        except Exception as e:                                         # noqa: BLE001
            miss.append(nm)
            print(f"[GAP] {nm} 抓不到：{type(e).__name__}")
    out = {"day": b.strftime("%Y%m%d"), "at": datetime.now().strftime("%Y-%m-%d %H:%M"), "src": src, "miss": miss}
    try:
        EV_FILE.parent.mkdir(exist_ok=True)
        tmp = EV_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        tmp.replace(EV_FILE)
    except OSError as e:
        print(f"[GAP] 除權息名單存檔失敗：{e}")
    _EV.update(t=0.0, d=None)
    return out


def _load() -> dict:
    try:
        return json.loads(EV_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def stale(today: str) -> bool:
    """今天還沒抓過（抓過但有表失敗，隔 1 小時再試）"""
    j = _load()
    if j.get("day") != today:
        return True
    try:
        return any(k in NEED for k in j.get("miss") or []) and (datetime.now() - datetime.strptime(j["at"], "%Y-%m-%d %H:%M")).total_seconds() > 3600
    except (KeyError, ValueError):
        return True


def ex_events() -> dict:
    """{股號: [(日期, 倍數)]}, 另有 "_day"＝除權息名單查到哪一天（之後的除權息可能漏掉；沒有就是空字串）"""
    if _EV["d"] is None or time.time() - _EV["t"] > 600:
        j, d = _load(), {}
        src = j.get("src") or {}
        for s in src.values():
            for day, sid, f in s["rows"]:
                d.setdefault(sid, []).append((day, f))
        d["_day"] = min(src[k]["day"] for k in NEED) if all(k in src for k in NEED) else ""
        _EV.update(t=time.time(), d=d)
    return _EV["d"]


def level(ds: list, arrs: list, ev: list) -> tuple:
    """事件日以前的價格乘上倍數接平 → (接平後的陣列, 每一天的倍數)"""
    f = np.ones(len(ds))
    for day, k in ev or []:
        if ds and ds[0] < day <= ds[-1]:
            f[: next(i for i, x in enumerate(ds) if x >= day)] *= k
    return [np.asarray(a, float) * f for a in arrs], f


def _screen(prices: dict, names: dict, params: dict, side: int, key: str) -> list:
    p = params or {}
    mg, mp, mv = float(p.get("min_gap", 1)) / 100, float(p.get("min_price", 10)), float(p.get("min_vol_lots", 500))
    out, evs = [], ex_events()
    for sid, df in prices.items():
        if df is None or len(df) < 60 or str(sid).startswith("00"):
            continue
        d = df.tail(120)
        o, h, l, c, v = (pd.to_numeric(d[k], errors="coerce").to_numpy(float) for k in ("open", "high", "low", "close", "volume"))
        if not np.isfinite(c[-1]) or c[-1] < mp or not np.isfinite(h[-60:]).all() or not np.isfinite(l[-60:]).all():
            continue
        lots = float(np.nanmean(v[-20:]))
        if lots < mv or v[-1] <= 0:
            continue
        ds = [str(x).replace("-", "")[:8] for x in d["date"]]
        (H, L, C), f = level(ds, [h, l, c], evs.get(str(sid)))
        if np.nanmax(np.abs(C[-45:][1:] / C[-45:][:-1] - 1)) > SPLIT:       # 接平後還有超過漲跌停的跳動＝分割、減資沒查到，缺口不可信
            continue
        st = states(np.maximum.reduce([H, C]), np.minimum.reduce([L, C]), side, mg)[-1]
        if not st:
            continue
        g, k = st["g"], KINDS[st["k"]]
        if side < 0 and st["k"] == 9:
            k = "反彈沒補"
        lim = "漲停鎖住，可能買不到" if side > 0 and h[-1] == l[-1] and C[-1] / C[-2] > 1.09 else "跌停鎖住，可能空不到" if side < 0 and h[-1] == l[-1] and C[-1] / C[-2] < 0.91 else ""
        ex = bool(evs.get("_day")) and evs["_day"] >= ds[g]             # 缺口那天的除權息查過了嗎
        lo, hi = sorted((st["a"], st["b"]))
        dist = abs(C[-1] / st["a"] - 1) * 100
        ps = [f"缺口 {lo:,.2f}～{hi:,.2f}"] + ([f"{'拉回' if side > 0 else '反彈'} {st['pull'] * 100:.1f}%"] if st["k"] == 9 else []) + ([lim] if lim else [])
        if side < 0 and not ex:
            ps.append("⚠ 除權息名單沒查到，可能是假缺口")
        brk = bool(st["k"] < 9 and (C[-1] > np.nanmax(H[-61:-1]) if side > 0 else C[-1] < np.nanmin(L[-61:-1])))      # 收盤過 60 天新高（新低）
        rk = {"表態": 1, "中繼": 2, "回檔沒補": 3, "反彈沒補": 3}.get(k, 4) - (0.5 if brk and st["k"] == 1 else 0)
        out.append({"stock_id": sid, "name": (names or {}).get(sid, ""), "close": round(float(c[-1]), 2), "change_pct": round(float(C[-1] / C[-2] - 1) * 100, 2),
                    "volume": round(float(v[-1])), "strategy": key, "gap_kind": k, "gap_rank": rk, "gap_new60": brk, "gap_n": st["n"], "gap_day": ds[g], "gap_lo": round(lo, 2), "gap_hi": round(hi, 2),
                    "gap_pct": round((hi / lo - 1) * 100, 1), "gap_dist": round(dist, 1), "gap_edge": round(st["a"], 2), "stop": round(st["a"], 2), "locked": bool(lim), "ex_ok": ex, "note": "；".join(ps)})
    out.sort(key=lambda r: (r["gap_rank"], r["gap_dist"]))
    return out


def screen_gap_up(prices: dict, names: dict = None, params: dict = None) -> list:
    return _screen(prices, names, params, 1, "S_GAP_UP")


def screen_gap_dn(prices: dict, names: dict = None, params: dict = None) -> list:
    return _screen(prices, names, params, -1, "S_GAP_DN")


FNS = {"S_GAP_UP": screen_gap_up, "S_GAP_DN": screen_gap_dn}
