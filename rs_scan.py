"""B186 用戶 12/14 選股：拿個股跟加權用同一個尺度比（純函式＋掃描策略；B186 回測 2016～2026：抱 20 天、或在 B 的位置照訊號進出，都跟同一天、同波動的股票隨便挑差不多 △）。第二版規則見 research/force/PLAN-rs.md：
- 加權最近 4 段（wave.force 同一套「一段」，用轉折的高點／低點量；還在走的那段不到 2% 先不算）。
- 個股那一段：起點、終點各取加權轉折那天前後 1 天內的最低／最高（漲段：低→高；跌段：高→低）。
- 每段：稍強＝漲段 g < s ≤ g＋max(3%, |g|)、跌段 g < s ≤ +3%；稍弱鏡像；超出範圍、反向大動＝「不像」（走勢不一樣）。
- 列入：4 段至少 3 段符合、漲段跟跌段各至少 1 段、最新那段一定符合、沒有一段不像；單日漲跌 > 11%（分割、減資）整檔不列。
- 排序：符合段數多的在前，再看每段差值穩不穩（標準差小的在前）。等幅測距：稍強看破底翻、稍弱看破頂翻，頸線要在這 4 段內。"""
from __future__ import annotations

import time
from typing import Optional

import numpy as np
import pandas as pd

from wave import engine as E
from wave import force as F

N_LEGS, NEED, OPP, MIN_LEG, SPLIT, WIN = 4, 3, 0.03, 0.02, 0.11, 1
MIN_CORR, CORR_N = 0.5, 60                                            # 補充：「很像」＝近 60 天每天漲跌跟加權的相關 ≥ 0.5
STRATEGIES = {"S_RS_STRONG": "比大盤稍強（力道選股：大盤跌它跌得少、大盤漲它漲得多，但很像大盤）",
              "S_RS_WEAK": "比大盤稍弱（之後做空的目標：大盤跌它跌更兇、大盤漲它漲得少）"}
PARAMS = {k: [{"key": "min_price", "label": "最低股價", "type": "number", "default": 10, "min": 1, "max": 500, "step": 1},
              {"key": "min_vol_lots", "label": "20 日均量至少（張）", "type": "number", "default": 500, "min": 0, "max": 5000, "step": 50}]
          for k in STRATEGIES}
SHORT = {"S_RS_WEAK"}

_IDX = {"t": 0.0, "data": None}


def set_index(df: Optional[pd.DataFrame]) -> None:
    """測試、研究用：直接給加權日 K（date, o, h, l, c）"""
    _IDX.update(t=time.time() + 10 ** 9 if df is not None else 0.0, data=_prep(df) if df is not None else None)


def _prep(df: pd.DataFrame) -> dict:
    d = df.dropna(subset=["h", "l", "c"]).reset_index(drop=True)
    dates = np.array([str(x).replace("-", "")[:8] for x in d.date])
    h, l, c = (d[k].to_numpy(float) for k in ("h", "l", "c"))
    return {"dates": dates, "h": h, "l": l, "c": c, "piv": F.pivots(h, l, c)}


def _index() -> Optional[dict]:
    if _IDX["data"] is not None and time.time() - _IDX["t"] < 600:
        return _IDX["data"]
    try:
        from wave import data as D
        df = D.load_idx("TWII")
        if df.empty or len(df) < 120:
            return None
        _IDX.update(t=time.time(), data=_prep(df))
    except Exception:          # noqa: BLE001
        return None
    return _IDX["data"]


def index_legs(ix: dict, upto: str, n: int = N_LEGS) -> list:
    """upto（YYYYMMDD）那天收盤後看得到的加權最後 n 段：[{d_from, d_to, d(+1/-1), pct, done}]（用轉折的高低點算 %；
    還在走的那段不到 2% 先不算）"""
    t = int(np.searchsorted(ix["dates"], upto, side="right")) - 1
    if t < 60:
        return []
    conf, tent = E.state_at(ix["piv"], ix["h"], ix["l"], t)
    pts = conf + ([tent] if tent else [])
    ds = ix["dates"]
    out = []
    for a, b in zip(pts[:-1], pts[1:]):
        out.append({"d_from": ds[a["i"]], "d_to": ds[b["i"]], "d": 1 if b["p"] > a["p"] else -1, "pct": float(b["p"] / a["p"] - 1),
                    "done": b.get("ci") is not None})
    if out and not out[-1]["done"] and abs(out[-1]["pct"]) < MIN_LEG:
        out = out[:-1]
    return out[-n:]


def _judge(g: float, s: float, want: str) -> str:
    """一段：'ok'（符合稍強／稍弱）、'no'（沒符合）、'odd'（不像：反向大動或差太多）"""
    up = g > 0
    cap = max(OPP, abs(g))
    if want == "strong":
        if up:
            return "odd" if (s < -OPP or s > g + cap) else "ok" if s > g else "no"
        return "odd" if s > OPP else "ok" if s > g else "no"
    if up:
        return "odd" if s < -OPP else "ok" if s < g else "no"          # 漲段：漲得少＝弱；反向大跌＝不像
    return "odd" if (s > OPP or s < g - cap) else "ok" if s < g else "no"   # 跌段：跌更兇＝弱，但兇超過一倍或 3 個百分點＝不像


def compare(stock: pd.DataFrame, legs: list) -> Optional[dict]:
    """個股在加權每一段（同樣的轉折日前後 1 天）漲跌幾 %（網站用；研究用 compare_arr 同一份）"""
    ds = np.array([str(x).replace("-", "")[:8] for x in stock["date"]])
    hi, lo, cl = (pd.to_numeric(stock[k], errors="coerce").to_numpy(float) for k in ("high", "low", "close"))
    return compare_arr(ds, hi, lo, cl, legs)


def compare_arr(ds, hi, lo, cl, legs: list) -> Optional[dict]:
    """同上，直接吃陣列（ds＝YYYYMMDD 字串，已經截到評估那天為止）"""
    if not legs or not len(ds) or ds[0] > legs[0]["d_from"]:
        return None

    def ext(d, kind):                                                 # 那天前後 1 天內的最高／最低（沒交易就用之前最近一天）
        k = int(np.searchsorted(ds, d, side="right")) - 1
        if k < 0:
            return None
        w = slice(max(0, k - WIN), min(len(ds), k + WIN + 1))
        v = (hi if kind == "H" else lo)[w]
        v = v[np.isfinite(v) & (v > 0)]
        return float(v.max() if kind == "H" else v.min()) if len(v) else None
    k0 = max(0, int(np.searchsorted(ds, legs[0]["d_from"], side="left")) - 5)
    seg = cl[k0:]
    ch = seg[1:] / seg[:-1] - 1
    split = bool(np.any(np.abs(ch[np.isfinite(ch)]) > SPLIT))
    rows = []
    for g in legs:
        a = ext(g["d_from"], "L" if g["d"] > 0 else "H")
        b = ext(g["d_to"], "H" if g["d"] > 0 else "L")
        if a is None or b is None:
            return None
        s = b / a - 1
        rows.append({**g, "stk": float(s), "ex": float(s - g["pct"]),
                     "strong": _judge(g["pct"], s, "strong"), "weak": _judge(g["pct"], s, "weak")})
    return {"legs": rows, "split": split, "excess": float(np.mean([r["ex"] for r in rows])), "sd": float(np.std([r["ex"] for r in rows]))}


def classify(cmp: Optional[dict]) -> Optional[str]:
    if not cmp or cmp["split"] or len(cmp["legs"]) < N_LEGS:
        return None
    for want in ("strong", "weak"):
        js = [r[want] for r in cmp["legs"]]
        if "odd" in js or js[-1] != "ok" or js.count("ok") < NEED:
            continue
        if (cmp["excess"] <= 0) if want == "strong" else (cmp["excess"] >= 0):   # 補充：平均也要比大盤強（弱）
            continue
        if any(r[want] == "ok" and r["d"] > 0 for r in cmp["legs"]) and any(r[want] == "ok" and r["d"] < 0 for r in cmp["legs"]):
            return want
    return None


def corr_index(ix: dict, stock: pd.DataFrame, n: int = CORR_N) -> Optional[float]:
    """近 n 個共同交易日，個股跟加權每天漲跌的相關係數（「很像」大盤）"""
    ds = np.array([str(x).replace("-", "")[:8] for x in stock["date"]])
    return corr_arr(ix, ds, pd.to_numeric(stock["close"], errors="coerce").to_numpy(float), n)


def corr_arr(ix: dict, ds, cl, n: int = CORR_N) -> Optional[float]:
    """同上，直接吃陣列（已經截到評估那天為止）"""
    sc = pd.Series(cl[-(n + 40):], index=ds[-(n + 40):])
    ic = pd.Series(ix["c"], index=ix["dates"])
    j = pd.concat([sc.pct_change(), ic.pct_change()], axis=1, join="inner").dropna().tail(n)
    if len(j) < n // 2:
        return None
    v = float(j.iloc[:, 0].corr(j.iloc[:, 1]))
    return v if np.isfinite(v) else None


def legs_text(cmp: dict) -> str:
    return "；".join(f"{r['d_from'][4:6]}/{r['d_from'][6:]}→{r['d_to'][4:6]}/{r['d_to'][6:]} 加權{'漲' if r['d'] > 0 else '跌'} {abs(r['pct']) * 100:.1f}%、"
                    f"它{'漲' if r['stk'] >= 0 else '跌'} {abs(r['stk']) * 100:.1f}%" for r in cmp["legs"])


def _screen(prices: dict, names: dict, params: dict, want: str, key: str) -> list:
    p = params or {}
    min_price, min_lots = float(p.get("min_price", 10)), float(p.get("min_vol_lots", 500))
    ix = _index()
    if not ix:
        return []
    out = []
    for sid, df in prices.items():
        if df is None or len(df) < 60 or str(sid).startswith("00"):     # 補充：ETF（00 開頭）本來就跟大盤一樣，不列
            continue
        last = df.iloc[-1]
        c = float(last["close"])
        if not np.isfinite(c) or c < min_price:
            continue
        vol = pd.to_numeric(df["volume"].tail(20), errors="coerce").mean() if "volume" in df else np.nan
        if min_lots > 0 and not (vol >= min_lots):
            continue
        legs = index_legs(ix, str(last["date"]).replace("-", "")[:8])
        cmp = compare(df, legs)
        if classify(cmp) != want:
            continue
        cr = corr_index(ix, df)
        if cr is None or cr < MIN_CORR:                               # 補充：走勢要跟大盤「很像」
            continue
        o, h, l, cl = (pd.to_numeric(df[k], errors="coerce").to_numpy(float) for k in ("open", "high", "low", "close"))
        ds = np.array([str(x).replace("-", "")[:8] for x in df["date"]])
        since = int(np.searchsorted(ds, legs[0]["d_from"], side="left"))
        nk = F.neckline_target(F.pivots(h, l, cl), h, l, len(cl) - 1, c, side=1 if want == "strong" else -1, since=since)
        if nk and abs(nk["t2"] / c - 1) > 0.5:
            nk = None
        prev = float(df.iloc[-2]["close"]) if len(df) >= 2 else c
        n_ok = sum(r[want] == "ok" for r in cmp["legs"])
        out.append({"stock_id": sid, "name": (names or {}).get(sid, ""), "close": round(c, 2),
                    "change_pct": round((c / prev - 1) * 100, 2) if prev else None, "volume": round(float(last.get("volume", 0) or 0)),
                    "strategy": key, "excess": round(cmp["excess"] * 100, 2), "steady": round(cmp["sd"] * 100, 2),
                    "beat": f"{n_ok}/{len(cmp['legs'])}", "n_ok": n_ok, "corr": round(cr, 2),
                    "legs_txt": legs_text(cmp), "neck_kind": nk["kind"] if nk else None, "neck": round(nk["neck"], 2) if nk else None,
                    "t2": round(nk["t2"], 2) if nk else None, "neck_state": nk["state"] if nk else None,
                    "note": legs_text(cmp) + "（△ 回測 2016～2026：抱 20 天或照訊號進出，都跟同一天、同波動的股票隨便挑差不多）"})
    out.sort(key=lambda r: (-r["n_ok"], r["steady"]))
    return out


def screen_rs_strong(prices: dict, names: dict = None, params: dict = None) -> list:
    return _screen(prices, names, params, "strong", "S_RS_STRONG")


def screen_rs_weak(prices: dict, names: dict = None, params: dict = None) -> list:
    return _screen(prices, names, params, "weak", "S_RS_WEAK")


FNS = {"S_RS_STRONG": screen_rs_strong, "S_RS_WEAK": screen_rs_weak}
