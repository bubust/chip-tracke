"""B186 用戶 12/14 選股：拿個股跟加權用同一個尺度比（純函式＋掃描策略；△ 沒有回測）
- 加權最近 4 段（wave.force 同一套「一段」：日 K 轉折到轉折，含還在走的那段），每一段看同一段日期裡個股漲跌幾 %。
- 比大盤稍強（做多觀察）：大盤跌的段它跌得少（不太跌、小跌都算；反向大漲 > 3% 就是「走勢不一樣」）、大盤漲的段它漲得多。
- 比大盤稍弱（之後做空的目標）：大盤跌的段它跌更兇、大盤漲的段它漲得少（反向大跌 > 3% 就是「不一樣」）。
- 4 段裡至少 3 段比大盤強（弱）、平均多賺（少賺）> 0，而且沒有一段走勢完全不一樣，才列。"""
from __future__ import annotations

import time
from typing import Optional

import numpy as np
import pandas as pd

from wave import force as F

N_LEGS, NEED, OPP = 4, 3, 0.03
STRATEGIES = {"S_RS_STRONG": "比大盤稍強（力道選股：大盤跌它跌得少、大盤漲它漲得多）",
              "S_RS_WEAK": "比大盤稍弱（之後做空的目標：大盤跌它跌更兇、大盤漲它漲得少）"}
PARAMS = {k: [{"key": "min_price", "label": "最低股價", "type": "number", "default": 10, "min": 1, "max": 500, "step": 1},
              {"key": "min_vol_lots", "label": "20 日均量至少（張）", "type": "number", "default": 500, "min": 0, "max": 5000, "step": 50}]
          for k in STRATEGIES}
SHORT = {"S_RS_WEAK"}

_IDX = {"t": 0.0, "data": None}


def set_index(df: Optional[pd.DataFrame]) -> None:
    """測試用：直接給加權日 K（date, o, h, l, c）"""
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
    """upto（YYYYMMDD）那天收盤後看得到的加權最後 n 段：[{d_from, d_to, d(+1/-1), pct}]（用那兩天的收盤算 %）"""
    t = int(np.searchsorted(ix["dates"], upto, side="right")) - 1
    if t < 60:
        return []
    lg = F.legs_at(ix["piv"], ix["h"], ix["l"], t)[-n:]
    c, ds = ix["c"], ix["dates"]
    return [{"d_from": ds[x["ia"]], "d_to": ds[x["ib"]], "d": x["d"], "pct": float(c[x["ib"]] / c[x["ia"]] - 1), "done": x["done"]} for x in lg]


def compare(stock: pd.DataFrame, legs: list) -> Optional[dict]:
    """個股（date YYYYMMDD、close）在加權每一段的同一段日期裡漲跌幾 %，判稍強／稍弱／不一樣"""
    if not legs:
        return None
    ds = np.array([str(x).replace("-", "")[:8] for x in stock["date"]])
    cl = stock["close"].to_numpy(float)

    def px(d):                                                        # 那天（沒交易就用之前最近一天）的收盤
        k = int(np.searchsorted(ds, d, side="right")) - 1
        return float(cl[k]) if k >= 0 and np.isfinite(cl[k]) and cl[k] > 0 else None
    rows = []
    for g in legs:
        a, b = px(g["d_from"]), px(g["d_to"])
        if a is None or b is None or ds[0] > g["d_from"]:
            return None
        s = b / a - 1
        opp = (g["d"] < 0 and s > OPP) or (g["d"] > 0 and s < -OPP)   # 反向大漲／大跌＝走勢不一樣
        rows.append({**g, "stk": float(s), "ex": float(s - g["pct"]), "opp": bool(opp)})
    return {"legs": rows, "n_up": sum(r["ex"] > 0 for r in rows), "n_dn": sum(r["ex"] < 0 for r in rows),
            "excess": float(np.mean([r["ex"] for r in rows])), "opp": any(r["opp"] for r in rows)}


def classify(cmp: Optional[dict]) -> Optional[str]:
    if not cmp or cmp["opp"] or len(cmp["legs"]) < N_LEGS:
        return None
    if cmp["n_up"] >= NEED and cmp["excess"] > 0:
        return "strong"
    if cmp["n_dn"] >= NEED and cmp["excess"] < 0:
        return "weak"
    return None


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
        if df is None or len(df) < 60:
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
        o, h, l, cl = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        nk = F.neckline_target(F.pivots(h, l, cl), h, l, len(cl) - 1, c)
        prev = float(df.iloc[-2]["close"]) if len(df) >= 2 else c
        out.append({"stock_id": sid, "name": (names or {}).get(sid, ""), "close": round(c, 2),
                    "change_pct": round((c / prev - 1) * 100, 2) if prev else None, "volume": round(float(last.get("volume", 0) or 0)),
                    "strategy": key, "excess": round(cmp["excess"] * 100, 2), "beat": f"{cmp['n_up'] if want == 'strong' else cmp['n_dn']}/{len(cmp['legs'])}",
                    "legs_txt": legs_text(cmp), "neck_kind": nk["kind"] if nk else None, "neck": round(nk["neck"], 2) if nk else None,
                    "t2": round(nk["t2"], 2) if nk else None, "neck_state": nk["state"] if nk else None,
                    "note": legs_text(cmp) + "（△ 沒有回測）"})
    out.sort(key=lambda r: -r["excess"] if want == "strong" else r["excess"])
    return out


def screen_rs_strong(prices: dict, names: dict = None, params: dict = None) -> list:
    return _screen(prices, names, params, "strong", "S_RS_STRONG")


def screen_rs_weak(prices: dict, names: dict = None, params: dict = None) -> list:
    return _screen(prices, names, params, "weak", "S_RS_WEAK")


FNS = {"S_RS_STRONG": screen_rs_strong, "S_RS_WEAK": screen_rs_weak}
