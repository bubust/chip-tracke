"""B74 大盤解析快照（PLAN-B74 §4、§7）：引擎＋支撐壓力＋籌碼＋國際＋預判＋既有研究訊號 → 一份 JSON。
- 轉折只用收完的日 K；盤中即時價只當現價（算距離、判斷在支撐還是壓力那邊），並檢查「可能轉折」
- 研究結果讀 wave/stats.json（research/wave/run.py 產生）；沒通過的一律標 △
- 預測區間＝全部歷史分布（R6：相似狀態沒有比較準 → 只當參考）
B75：sym＝TWII（加權）／TX（台指期近月、全盤含夜盤）分開算、分開快取；超短線（60 分 K）、轉折點、期貨＋籌碼綜合研判、融資增減
B80：15 分 K、成交量（volume[tf]）、價位梯＋如果…就…＋三條路（levelmap[tf]）、K 棒帶 volume（加權＝億、台指期＝口）"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np
import pandas as pd

from . import advice as AD, composite as CP, data as D, engine as E, features as F, forecast as FC, futdata as FD, nest as NE, \
    intraday as I, keylevel as KL, levelmap as LM, levels as LV, voldata as VD, volume as VO
from .plain import plain

log = logging.getLogger(__name__)
TW = timezone(timedelta(hours=8))
STATS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stats.json")
INTRADAY_TTL = 120
SYMS = ("TWII", "TX")
SYM_NAME = {"TWII": "加權指數", "TX": "台指期（近月，含夜盤）"}
_cache: dict = {s: {"t": 0.0, "data": None, "session": None} for s in SYMS}
_locks = {s: threading.Lock() for s in SYMS}
_stats = {"mtime": None, "data": {}}
DISCLAIMER = "劇本＝規則數浪＋歷史條件推估，不是投資建議"
CHIP_FACTORS = {   # 欄位 → (名稱, 高的意思, 低的意思)
    "f5_z": ("外資現貨 5 日", "外資買超（偏多方）", "外資賣超（偏空方）"),
    "fut_pct": ("外資台指期淨部位水位", "期貨淨多水位高（偏多方）", "期貨淨空水位高（偏空方）"),
    "fut_chg5": ("外資期貨 5 日變化", "期貨多單增加（偏多方）", "期貨空單增加（偏空方）"),
    "margin_chg20": ("融資 20 日變化", "融資增加（散戶加碼）", "融資減少（籌碼較乾淨）"),
}
GLOBAL_SYMS = ("SOX", "IXIC", "GSPC", "N225", "KS11")
US_SYMS = {"SOX", "IXIC", "GSPC"}


def stats() -> dict:
    try:
        mt = os.path.getmtime(STATS_PATH)
        if _stats["mtime"] != mt:
            with open(STATS_PATH, encoding="utf-8") as fh:
                _stats["data"] = json.load(fh)
            _stats["mtime"] = mt
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 讀 stats.json 失敗：{e}")
    return _stats["data"] or {}


def _f(x, nd=2):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if not math.isfinite(x) else round(x, nd)


def _pct(a, b):
    return None if a is None or b in (None, 0) else _f((a / b - 1) * 100, 2)


def _with_dates(obj, dates):
    """引擎輸出的 i → 日期"""
    if obj is None:
        return None
    o = dict(obj)
    if "labels" in o:
        o["labels"] = [{**x, "date": str(dates[x["i"]])} for x in o["labels"]]
    return o


def _pts(lst, dates):
    return [{"date": str(dates[p["i"]]), "p": _f(p["p"]), "t": p["t"],
             "confirmed": None if p.get("ci") is None else str(dates[p["ci"]])} for p in lst]


def weekly(df: pd.DataFrame, n: int = 260) -> list:
    if df.empty:
        return []
    d = df.copy()
    d["dt"] = pd.to_datetime(d["date"])
    d["wk"] = d["dt"].dt.strftime("%G-%V")
    g = d.groupby("wk", sort=False).agg(date=("date", "last"), o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"))
    return [{"time": r.date, "open": _f(r.o), "high": _f(r.h), "low": _f(r.l), "close": _f(r.c)} for r in g.tail(n).itertuples()]


def _trend(c, t):
    if t + 1 < 240:
        return 0
    m = float(np.mean(c[t - 239:t + 1]))
    return 1 if c[t] > m else -1


def maybe_pivot(an: dict, live: Optional[dict], h, l, c, deg: str) -> Optional[str]:
    """盤中即時 K 棒若已經從進行中的極值反向走 θ → 「可能轉折，收盤後確認」"""
    if not live or not an or not an.get("tentative"):
        return None
    th = float(E.thresholds(h, l, c, deg)[-1])
    tent = an["tentative"]
    if E.deg_cfg(deg).get("full") and an.get("pivots"):      # B269 大級：走回這一段的起點以外也算轉彎
        p0 = float(an["pivots"][-1]["p"])
        if (tent["t"] == "H" and live["l"] < p0) or (tent["t"] == "L" and live["h"] > p0):
            return f"大級：盤中已經{'跌破' if tent['t'] == 'H' else '漲過'}這一段的起點 {p0:,.0f}：收盤後這一段作廢、重新數"
    if tent["t"] == "H" and live["l"] <= tent["p"] * (1 - th):
        return f"盤中已從高點 {tent['p']:,.0f} 回落 {th:.0%} 以上：可能轉折，收盤後確認"
    if tent["t"] == "L" and live["h"] >= tent["p"] * (1 + th):
        return f"盤中已從低點 {tent['p']:,.0f} 反彈 {th:.0%} 以上：可能轉折，收盤後確認"
    if tent["t"] == "H" and live["h"] > tent["p"]:
        return f"盤中創新高 {live['h']:,.0f}（進行中這段延伸）"
    if tent["t"] == "L" and live["l"] < tent["p"]:
        return f"盤中創新低 {live['l']:,.0f}（進行中這段延伸）"
    return None


def _scenario(an: dict, lv: dict, price: float, fc: dict) -> dict:
    out = {"lines": []}
    mid, small = an.get("mid") or {}, an.get("small") or {}
    p, a = mid.get("primary"), mid.get("alternate")

    def tg(x):
        ends = [t for t in (x or {}).get("targets", []) if t["kind"] == "end"]
        return "、".join(f"{t['price']:,.0f}（{t['label']}）" for t in ends[:3])

    def inv(x):
        if not x or x.get("invalid") is None:
            return ""
        return f"{'跌破' if x['invalid_side'] == 'below' else '漲過'} {x['invalid']:,.0f} 這個劇本失效"
    if p:
        s = f"主要劇本（中級）：{p['text']}"
        if tg(p):
            s += f"；這一浪目標 {tg(p)}"
        if inv(p):
            s += f"；{inv(p)}"
        out["lines"].append(s)
        out["primary"] = p["text"]
        out["invalid"] = p.get("invalid")
        out["invalid_side"] = p.get("invalid_side")
    else:
        out["lines"].append("中級：結構不清楚，無法數浪（只看費波那契與支撐壓力）")
    if a:
        s = f"替代劇本：{a['text']}"
        if tg(a):
            s += f"；目標 {tg(a)}"
        if inv(a):
            s += f"；{inv(a)}"
        out["lines"].append(s)
        out["alternate"] = a["text"]
    sp = small.get("primary")
    sh = lv.get("short") or {}
    sup = (sh.get("support") or [None])[0]
    res = (sh.get("resistance") or [None])[0]
    s = "短線（小級）：" + (sp["text"] if sp else "結構不清楚")
    if sup:
        s += f"；最近支撐 {sup['price']:,.0f}"
    if res:
        s += f"、壓力 {res['price']:,.0f}"
    out["lines"].append(s)
    h20 = (fc or {}).get("h20") or {}
    if h20.get("p_up") is not None:
        out["lines"].append(f"歷史上任一天之後 20 個交易日：上漲 {h20['p_up'] * 100:.0f}%，"
                            f"八成落在 {h20['lo_px']:,.0f}～{h20['hi_px']:,.0f}（全部歷史分布，不是預測方向）")
    out["lines"].append(DISCLAIMER)
    return out


def _chips(feat: pd.DataFrame, st: dict) -> dict:
    if "f_net" not in feat:
        return {"ok": False, "note": "籌碼資料暫缺"}
    have = feat[feat[[k for k in ("f_net", "fut_f_oi", "margin_amt") if k in feat]].notna().any(axis=1)]
    if have.empty:
        return {"ok": False, "note": "籌碼資料暫缺"}
    r = have.iloc[-1]
    i = have.index[-1]
    t5 = feat["t_net"].iloc[max(0, i - 4):i + 1].sum(min_count=1) if "t_net" in feat else None
    out = {"ok": True, "date": r["date"],
           "f_net": _f(r.get("f_net")), "f5": _f(r.get("f5")), "f20": _f(r.get("f20")),
           "f_streak": int(r.get("f_streak") or 0) if "f_streak" in feat else 0,
           "t_net": _f(r.get("t_net")), "t5": _f(t5), "d_net": _f(r.get("d_net")),
           "fut_f_oi": _f(r.get("fut_f_oi"), 0), "fut_chg5": _f(r.get("fut_chg5"), 0), "fut_pct": _f(r.get("fut_pct"), 3),
           "margin_amt": _f(r.get("margin_amt"), 1), "margin_chg20": _f(r.get("margin_chg20"), 4), "factors": []}
    sc = st.get("chips") or {}
    for k, (name, hi, lo) in CHIP_FACTORS.items():
        v = r.get(k)
        ed = (sc.get(k) or {}).get("edges")
        state = None
        if v is not None and not (isinstance(v, float) and math.isnan(v)) and ed and None not in ed:
            state = hi if v > ed[1] else lo if v <= ed[0] else "中性"
        res = sc.get(k) or {}
        out["factors"].append({"key": k, "name": name, "value": _f(v, 4), "state": state,
                               "pass": bool((res.get("h20") or {}).get("pass")),
                               "oos_diff20": (res.get("h20") or {}).get("oos_diff")})
    return out


def _global(tw: pd.DataFrame, st: dict, frames: dict) -> dict:
    out = {"items": []}
    tw_ret = tw.set_index("date")["c"].pct_change()
    for s in GLOBAL_SYMS:
        df = frames.get(s)
        if df is None or df.empty or len(df) < 61:
            out["items"].append({"sym": s, "name": D.SYM_NAME[s], "ok": False})
            continue
        c = df["c"].values.astype(float)
        last = len(c) - 1
        ma60 = float(np.mean(c[-60:]))
        hi52 = float(np.max(c[-252:]))
        o_ret = df.set_index("date")["c"].pct_change()
        # 美股：台股當天對前一晚；日韓：同一天
        if s in US_SYMS:
            al = F.align_prev(pd.Series(tw_ret.index), o_ret.reset_index().rename(columns={"c": "r"}), "r")
        else:
            al = pd.Series(o_ret.reindex(tw_ret.index).values)
        x = pd.Series(tw_ret.values).tail(60).reset_index(drop=True)
        y = pd.Series(al.values).tail(60).reset_index(drop=True)
        corr = x.corr(y) if len(y) >= 60 else None
        tw20 = _pct(float(tw.c.iloc[-1]), float(tw.c.iloc[-21])) if len(tw) > 21 else None
        o20 = _pct(c[-1], c[-21])
        out["items"].append({"sym": s, "name": D.SYM_NAME[s], "ok": True, "date": str(df.date.iloc[-1]), "close": _f(c[-1]),
                             "chg1": _pct(c[-1], c[-2]), "chg5": _pct(c[-1], c[-6]), "chg20": o20,
                             "above_ma60": bool(c[-1] > ma60), "dd52": _pct(c[-1], hi52),
                             "corr60": _f(corr, 2), "rs20": None if tw20 is None or o20 is None else _f(tw20 - o20, 2)})
    # 費半：同一套中級數浪＋支撐壓力
    sox = frames.get("SOX")
    if sox is not None and len(sox) > 300:
        h, l, c = sox.h.values, sox.l.values, sox.c.values
        t = len(c) - 1
        an = {deg: E.analyze(sox.o.values, h, l, c, deg, trend=_trend(c, t)) for deg in ("small", "mid", "big")}
        lv = LV.build(h, l, c, t, an, float(E.atr(h, l, c)[-1]), dates=sox.date.values)
        p = an["mid"].get("primary")
        sw = lv.get("swing") or {}
        out["sox_wave"] = {"text": p["text"] if p else "結構不清楚", "invalid": p.get("invalid") if p else None,
                           "invalid_side": p.get("invalid_side") if p else None,
                           "support": [z["price"] for z in sw.get("support", [])][:2],
                           "resistance": [z["price"] for z in sw.get("resistance", [])][:2]}
        r1 = (c[-1] / c[-2] - 1) if len(c) > 1 else None
        sb = (st.get("global") or {}).get("sox_beta") or {}
        if r1 is not None and sb.get("beta") is not None:
            out["sox_overnight"] = {"date": str(sox.date.iloc[-1]), "sox_ret": _f(r1 * 100, 2),
                                    "tw_expect": _f((sb.get("alpha", 0) + sb["beta"] * r1) * 100, 2),
                                    "sd": _f((sb.get("resid_sd") or 0) * 100, 2), "beta": sb["beta"],
                                    "oos_r2": sb.get("oos_r2_with_is_beta"),
                                    "corr": (st.get("global") or {}).get("sox_overnight_corr")}
    return out


def _forecast(feat: pd.DataFrame, price: float, st: dict) -> dict:
    out = {}
    t = len(feat) - 1
    for hz in (5, 20, 60):
        y = feat[f"fwd{hz}"].dropna().values
        y = y[260:] if len(y) > 400 else y
        if len(y) < 100:
            continue
        k = int((y > 0).sum())
        q20, q50, q80 = np.quantile(y, [0.2, 0.5, 0.8])
        out[f"h{hz}"] = {"n": int(len(y)), "p_up": _f(k / len(y), 4), "ci": FC.wilson(k, len(y)),
                         "median": _f(q50, 5), "q20": _f(q20, 5), "q80": _f(q80, 5),
                         "lo_px": _f(price * (1 + q20), 0), "mid_px": _f(price * (1 + q50), 0), "hi_px": _f(price * (1 + q80), 0)}
    an = st.get("analog") or {}
    conds = an.get("conds") or ["above_ma60", "dd_b"]
    ref = {}
    for hz in (5, 20):
        a = FC.analog(feat, t, conds, horizon=hz, start=260)
        if a.get("n"):
            a["lo_px"] = _f(price * (1 + a["q20"]), 0)
            a["hi_px"] = _f(price * (1 + a["q80"]), 0)
        a["pass"] = bool((an.get(f"h{hz}") or {}).get("pass"))
        a["improve"] = (an.get(f"h{hz}") or {}).get("improve")
        ref[f"h{hz}"] = a
    out["analog"] = ref
    return out


def _context(tw: pd.DataFrame) -> dict:
    out = {}
    c = tw["c"].values.astype(float)
    try:
        from deep_patterns import trend_box, mslope_info
        if len(c) >= 100:
            out["box"] = trend_box(c[-1], float(np.mean(c[-20:])), float(np.mean(c[-100:])))
        ms = mslope_info(list(c[-60:]))
        if ms:
            out["mslope"] = {"slope": ms["slope"], "tier": ms.get("tier"), "streak": ms.get("streak")}
    except Exception as e:     # noqa: BLE001
        log.debug(f"[wave] 格局／斜率：{e}")
    try:
        import crash_routes
        cs = crash_routes.today_state()
        if not cs.get("error"):
            out["crash"] = {"dd": cs.get("dd"), "bias": cs.get("bias"), "deep": [k for k, v in (cs.get("deep") or {}).items() if v],
                            "hi60": cs.get("hi60"), "ma60": cs.get("ma60")}
    except Exception as e:     # noqa: BLE001
        log.debug(f"[wave] 大跌買點：{e}")
    try:
        import course_live
        mk = course_live.latest("market")
        if mk:
            out["dist_day"] = {"date": mk.get("date"), "dist_day": mk.get("dist_day"), "recent": (mk.get("recent_dist") or [])[-3:]}
    except Exception as e:     # noqa: BLE001
        log.debug(f"[wave] 出貨日：{e}")
    try:
        from regime.db import db as rdb
        with rdb() as conn:
            oh = {}
            for ser, k in (("OVERHEATING_INDEX", "overheating"), ("PANIC_INDEX", "panic")):
                x = conn.execute("SELECT date, value FROM market_daily WHERE series=? AND value IS NOT NULL ORDER BY date DESC LIMIT 1",
                                 (ser,)).fetchone()
                if x:
                    oh[k], oh["date"] = float(x["value"]), str(x["date"])
            if oh:
                out["oh"] = oh               # B76：操作建議用（總經面板的過熱／恐慌）
    except Exception as e:     # noqa: BLE001
        log.debug(f"[wave] 過熱恐慌：{e}")
    try:
        from regime.db import db as rdb
        with rdb() as conn:
            r = conn.execute("SELECT date, regime_label, direction, risk_score FROM factors ORDER BY date DESC LIMIT 1").fetchone()
        if r:
            from regime.factor import tw_label
            out["regime"] = {"date": r["date"], "label": tw_label(r["regime_label"]), "direction": r["direction"], "risk": r["risk_score"]}
    except Exception as e:     # noqa: BLE001
        log.debug(f"[wave] regime：{e}")
    return out


def _research(st: dict) -> dict:
    hold = st.get("hold") or {}
    fib = st.get("fib") or {}
    return {"generated": st.get("generated"), "data_end": st.get("data_end"), "n_tests": st.get("n_tests"),
            "hold": hold, "fib": fib, "wave_state": st.get("wave_state") or {}, "analog": st.get("analog") or {},
            "global": st.get("global") or {}, "coverage": st.get("coverage") or {},
            "summary": [
                "費波那契：加權的回檔比例沒有集中在 0.382／0.5／0.618；費波那契價位守住率跟普通比例差不多 △",
                "支撐壓力：前高前低、均線、整數、費波那契都沒有比隨機價位好到門檻；≥2 種來源重疊的區略好（+3 點）但沒過 △",
                "波浪狀態：每種浪別之後 5／20／60 天跟平常差不多 △",
                "籌碼（外資現貨、期貨、融資）：對之後 5／20 天加權沒有預測力 △",
                "國際：只有「前一晚費半 → 加權隔天」有效（樣本外 R² 約 0.2）✅",
                "過去相似狀態：比直接看全部歷史還略差 → 預測區間改用全部歷史 △",
            ] + _research_b75(st) + _research_b80(st) + _research_b99(st) + _research_b106(st),
            "entry": st.get("entry_b99"), "pierce": st.get("entry_b106")}


def _research_b106(st: dict) -> list:
    """B106 她的進場做法（research/b106）：刺穿再收回才進、停損放尖端外、三口分批，一句話結論"""
    x = st.get("entry_b106") or {}
    if not x:
        return []
    return [f"她的進場做法（事先畫好的價位被刺穿、收回才進，停損放尖端外，三口分批；網站 60 分價位、加權 15 分 K {x['n']} 筆）："
            f"勝率 {x['win']}%、每口平均 {x['pts_mean']:+.1f} 點（扣成本後每筆 {x['r_mean']:+.3f}%），"
            f"跟同樣距離的假價位 {x['vs_fake']['verdict']}、跟隨便挑時間進場 {x['vs_rand']['verdict']} 差不多；"
            f"三口分批跟一次出 2R 差不多 {x['e3_vs_e1']['verdict']}"]


def _research_b99(st: dict) -> list:
    """B99 她的進單規矩（research/b99）：空間到達以後接刀 vs 等止穩訊號，一句話結論"""
    x = st.get("entry_b99") or {}
    if not x:
        return []
    return [f"她的進單規矩（{x['n_events']} 個 60 分波浪區、15 分 K 進出）：碰到區就掛單＝接刀，每區平均 {x['knife']:+.2f}%"
            f"（勝率 {x['knife_win']}%，煞車區接刀 {x['knife_x']:+.2f}%）；等止穩、停損放在低點下方比較好"
            f"（站回 5 均 {x['v2']:+.2f}%，比接刀多 {x['v2_vs_knife']['mean']:+.2f}% {x['v2_vs_knife']['verdict']}），"
            f"但跟同一區隨便挑時間進場差不多 {x['v2_vs_rand']['verdict']}；走一口留一口跟一次出差不多 {x['e2_vs_e1']['verdict']}"]


def _research_b80(st: dict) -> list:
    """B80 量能規則（research/b80）：一句話結論"""
    tests = (st.get("volume") or {}).get("tests") or {}
    if not tests:
        return []
    ok = [k for k, x in tests.items() if x.get("pass_d1") or x.get("pass_d2")]
    return ["量能（帶量突破、最後一推、站不住、修正成熟度、量縮修正、成交密集區）：" +
            (f"{'、'.join(ok)} 有效 ✅，其他 △" if ok else "扣掉離兩邊距離造成的差異後，日 K（2000 起）、60 分 K（近 3 年）都跟隨機差不多 △")]


def _research_b75(st: dict) -> list:
    fu = (st.get("futures") or {}).get("factors") or {}
    kl = (st.get("keylevel") or {}).get("modes") or {}
    out = []
    nx = (fu.get("night_ret") or {})
    if nx.get("open"):
        o, r = nx["open"], nx.get("next") or {}
        out.append(f"台指期夜盤 → 加權當天：開盤跳空樣本外 R² {o.get('oos_r2')}、全天 {r.get('oos_r2')}（2022 起 {o.get('years_same')} 年同方向）"
                   f"{'✅' if o.get('pass') else '△'}，比前一晚費半更準")
    bad = [CP.FACTORS[k][0] for k in ("fut_chg1", "opt_chg1", "retail_chg1", "f_net", "basis_z", "basis_d5", "opt_z", "retail", "margin_chg5")
           if k in fu and not any((v or {}).get("pass") for v in fu[k].values())]
    if bad:
        out.append("期貨籌碼（" + "、".join(bad) + "）：對隔天（扣掉夜盤之後）、1～2 週、1～3 個月都沒有預測力 △")
    if kl:
        out.append("轉折點：三個模式都用「最近的反向小轉折」（波浪失效點太遠）；跌破後會不會繼續走，回測跟隨便畫線差不多 △，當停損參考")
    return out


_base: dict = {s: {"key": None, "data": None} for s in SYMS}
KEY_LOOK = {"short": 60, "swing": 120}
MODE_DEG = {"short": "small", "swing": "mid"}


def wave_states(h, l, c, deg: str = "mid", start: int = 260) -> list:
    """每一天中級主要劇本的浪別（研究 R3／R6 的 wstate，同一套寫法）"""
    piv = E.pivots(h, l, c, deg)
    out = [None] * len(c)
    for t in range(start, len(c)):
        conf, tent = E.state_at(piv, h, l, t)
        p, _ = E.primary_alternate(E.count_waves(conf + ([tent] if tent else []), trend=_trend(c, t)))
        if p:
            out[t] = f"{p['kind'][:3]}{'+' if p['dir'] > 0 else '-'}:{p['current']}"
    return out


def _daily(sym: str) -> pd.DataFrame:
    if sym == "TX":
        fb = FD.full_bars(FD.load_fut_daily())
        fb = fb[["date", "o", "h", "l", "c", "v"]] if not fb.empty else fb
        try:                                                  # B130：日盤收完、FinMind 還沒進來的那天用 5 分 K 拼
            if not fb.empty:
                y, m, d = (int(x) for x in str(fb.date.iloc[-1])[:10].split("-"))
                rows = FD.load_bars5("TX", int(datetime(y, m, d, 14, 0, tzinfo=TW).timestamp()))
                last0 = str(fb.date.iloc[-1])[:10]
                fb = FD.fill_from_bars5(fb, rows, time.time())
                if str(fb.date.iloc[-1])[:10] > last0:            # B175：拼出來的那天，收盤改用期交所官方最後成交（鉅亨 5 分 K 對不上）
                    oc = FD.official_day_close(str(fb.date.iloc[-1])[:10])
                    if oc:
                        k = fb.index[-1]
                        fb.loc[k, "c"] = oc
                        fb.loc[k, "h"] = max(float(fb.loc[k, "h"]), oc)
                        fb.loc[k, "l"] = min(float(fb.loc[k, "l"]), oc)
        except Exception as e:     # noqa: BLE001
            log.info(f"[wave] 用 5 分 K 補日 K 失敗：{e}")
        return fb
    return D.load_idx("TWII")


def base(sym: str = "TWII") -> dict:
    """只跟「收完的資料」有關的部分；最新日期、籌碼、國外指數或研究檔沒變就不重算（盤中只重算現價相關）"""
    st = stats()
    I.set_params(st)
    tw = _daily(sym)
    if tw.empty or len(tw) < 300:
        return {"ok": False, "error": ("台指期" if sym == "TX" else "加權") + "歷史資料還在下載（第一次約 1～3 分鐘），請稍後重新整理"}
    twii = tw if sym == "TWII" else D.load_idx("TWII")
    frames = {s: D.load_idx(s) for s in GLOBAL_SYMS}
    chips = D.load_chips()
    fchips = FD.load_fut_chips()
    fd = FD.load_fut_daily()
    key = (sym, str(tw.date.iloc[-1]), len(tw), float(tw.c.iloc[-1]), None if chips.empty else str(chips.date.iloc[-1]),
           None if fchips.empty else str(fchips.date.iloc[-1]), None if fd.empty else (str(fd.date.iloc[-1]), len(fd)),
           None if twii.empty else str(twii.date.iloc[-1]),
           tuple(None if frames[s].empty else str(frames[s].date.iloc[-1]) for s in GLOBAL_SYMS), _stats["mtime"])
    if _base[sym]["key"] == key and _base[sym]["data"] is not None:
        return _base[sym]["data"]
    dates = tw.date.values.astype(str)
    o, h, l, c = (tw[k].values.astype(float) for k in ("o", "h", "l", "c"))
    t = len(c) - 1
    trend = _trend(c, t)
    an = {deg: E.analyze(o, h, l, c, deg, trend=trend) for deg in ("small", "mid", "big")}
    feat = F.build(tw, chips if not chips.empty else None, frames.get("SOX"))
    if "wstate" in ((st.get("analog") or {}).get("conds") or []):
        feat["wstate"] = wave_states(h, l, c)
    waves = {}
    for deg, a in an.items():
        f = a["fib"]
        waves[deg] = {"label": a["label"], "pivots": _pts(a["pivots"][-14:], dates),
                      "tentative": _pts([a["tentative"]], dates)[0] if a["tentative"] else None,
                      "primary": _with_dates(a["primary"], dates), "alternate": _with_dates(a["alternate"], dates),
                      "fib": None if not f else {**f, "from": {**f["from"], "date": str(dates[f["from"]["i"]])},
                                                 "to": {**f["to"], "date": str(dates[f["to"]["i"]])}}}
    comp = CP.build(twii, fd if not fd.empty else None, chips if not chips.empty else None,
                    fchips if not fchips.empty else None, frames.get("SOX"))
    b = {"ok": True, "sym": sym, "st": st, "tw": tw, "dates": dates, "o": o, "h": h, "l": l, "c": c, "an": an, "feat": feat,
         "atr": float(E.atr(h, l, c)[-1]), "trend": trend, "waves": waves, "weekly": weekly(tw),
         "chips": _chips(feat, st), "global": _global(tw, st, frames), "context": _context(twii), "research": _research(st),
         "comp": comp, "chips_df": chips, "fchips": fchips, "fd": fd,
         "twii_last": None if twii.empty else {"date": str(twii.date.iloc[-1]), "c": float(twii.c.iloc[-1])}}
    _base[sym].update(key=key, data=b)
    return b


# ── 轉折點 ───────────────────────────────────────────────────────────────────
def _key_rule(st: dict, mode: str) -> tuple:
    m = ((st.get("keylevel") or {}).get("modes") or {}).get(mode) or {}
    return m.get("rule") or "K3", bool(m.get("sig"))


def _key_out(cands: dict, mode: str, price: float, atr_v: float, st: dict) -> Optional[dict]:
    rule, sig = _key_rule(st, mode)
    k = KL.pick(cands, rule, price, atr_v)
    if not k:
        return None
    k["sig"] = sig
    k["broken"] = bool((k["side"] == "below" and price < k["price"]) or (k["side"] == "above" and price > k["price"]))
    return k


# ── 夜盤 → 開盤參考 ──────────────────────────────────────────────────────────
def _night_info(b: dict, now=None) -> Optional[dict]:
    """台指期夜盤報酬：夜盤進行中或 05:05～08:45 → 鉅亨即時（價／參考價）；其他時間 → fut_daily 最新一筆夜盤（同月份基準）"""
    now = now or D.tw_now()
    hm = (now.hour, now.minute)
    night_live = FD.in_session("TX", now) and not ((8, 45) <= hm <= (13, 50))
    pre_open = now.weekday() < 5 and (5, 5) < hm < (8, 45)
    if night_live or pre_open:
        try:
            q = FD.fresh_quote("TX")                     # B155：報價卡住會改用 5 分 K
            if q and q.get("ref"):
                return {"ret": q["price"] / q["ref"] - 1, "price": q["price"], "ref": q["ref"], "live": night_live,
                        "src": "鉅亨即時" if q.get("src") == "鉅亨報價" else q.get("src", "鉅亨"), "time": FD.tw_dt(q["ts"]).strftime("%H:%M") if q.get("ts") else ""}
        except Exception as e:     # noqa: BLE001
            log.info(f"[wave] 夜盤即時：{e}")
    ah = _tx_after_hours(str(b["dates"][-1]), night_only=True) if b.get("dates") is not None and len(b["dates"]) else None
    if ah:                                                  # B86 週末／夜盤結束後：本機存的夜盤 5 分 K（期交所日資料要等下一個交易日）
        ref = float(b["c"][-1])
        return {"ret": ah["c"] / ref - 1, "price": ah["c"], "ref": ref, "live": False, "src": "夜盤 5 分 K（本機存檔）",
                "time": ah["time"].replace("夜盤收 ", ""), "date": ah["date"], "h": ah["h"], "l": ah["l"]}
    fd = b.get("fd")
    if fd is None or fd.empty:
        return None
    n = fd[(fd.sess == "night") & fd.ref_close.notna()]
    if n.empty:
        return None
    r = n.iloc[-1]
    return {"ret": float(r.c / r.ref_close - 1), "price": float(r.c), "ref": float(r.ref_close), "live": False,
            "src": "期交所（FinMind）", "date": str(r.date), "h": float(r.h), "l": float(r.l)}


def _open_ref(b: dict, st: dict, night: Optional[dict]) -> Optional[dict]:
    fu = ((st.get("futures") or {}).get("factors") or {}).get("night_ret") or {}
    go, gr = fu.get("open") or {}, fu.get("next") or {}
    if not night or not go.get("pass") or go.get("beta") is None:
        return None
    x = night["ret"]
    return {"night_ret": _f(x * 100, 2), "gap": _f((go.get("alpha", 0) + go["beta"] * x) * 100, 2),
            "gap_sd": _f((go.get("resid_sd") or 0) * 100, 2),
            "r1": _f((gr.get("alpha", 0) + gr.get("beta", 0) * x) * 100, 2) if gr.get("beta") is not None else None,
            "r1_sd": _f((gr.get("resid_sd") or 0) * 100, 2), "oos_r2": go.get("oos_r2"), "live": night.get("live"),
            "src": night.get("src"), "date": night.get("date"), "time": night.get("time"), "price": _f(night.get("price"), 0)}


# ── 綜合研判 ─────────────────────────────────────────────────────────────────
def _latest(comp: pd.DataFrame, col: str):
    if comp is None or col not in comp:
        return None, None
    s = comp[["date", col]].dropna()
    return (None, None) if s.empty else (float(s[col].iloc[-1]), str(s["date"].iloc[-1]))


def _composite(b: dict, st: dict, night: Optional[dict]) -> dict:
    fu = ((st.get("futures") or {}).get("factors") or {})
    comp = b["comp"]
    rows, by_h = [], {h: [] for h in CP.HORIZONS}
    for key, (name, kind, meaning, unit) in CP.FACTORS.items():
        res = fu.get(key) or {}
        so = (b.get("global") or {}).get("sox_overnight") or {}
        if key == "night_ret" and night:
            val, d = night["ret"], night.get("date") or "即時"
        elif key == "sox_ret1" and so.get("sox_ret") is not None:
            val, d = so["sox_ret"] / 100, so.get("date")     # 最新那一晚的費半（跟「國際」區塊同一個），不是表格最後一列對齊的
        else:
            val, d = _latest(comp, key)
        hz = ["next"] if kind in ("night", "a") else ["w2", "m3"]
        cells = {}
        for h in hz:
            r = res.get(h) or {}
            stt = CP.state_of(key, val, r) if r else None
            cells[h] = {"state": stt, "pass": bool(r.get("pass")), "q": r.get("q"),
                        "eff": r.get("oos_r2") if r.get("kind") == "reg" else r.get("oos_diff")}
            by_h[h].append((key, stt, bool(r.get("pass"))))
        rows.append({"key": key, "name": name, "meaning": meaning, "unit": unit, "value": _f(val, 6), "date": d, "cells": cells})
    dirs = {h: CP.direction(v) for h, v in by_h.items()}
    return {"rows": rows, "dir": dirs, "horizons": CP.HORIZONS,
            "research": {k: (st.get("futures") or {}).get(k) for k in ("is", "oos", "generated", "n_tests")}}


_credit_tried: list = []


def credit_out(rows: list) -> dict:
    """B115 證交所台股儀表板（BFIJ3U）：整戶擔保維持率（上市＋上櫃、融資＋融券合併）、維持率低於 130% 的戶數、當天通知補繳金額、
    處分（斷頭）戶數和金額。倍數＝低於 130% 戶數 ÷ 前 20 天平均"""
    rows = [r for r in rows or [] if r.get("keep") is not None]
    if not rows:
        return {"ok": False}
    last = rows[-1]
    prev = [r["below_acc"] for r in rows[-21:-1] if r.get("below_acc")]
    avg = sum(prev) / len(prev) if prev else None
    yi = lambda v: None if v is None else round(v / 1e8, 2)        # noqa: E731
    tail = [{"date": r["date"], "keep": r["keep"], "below": r["below_acc"], "call_yi": yi(r["call_amt"]), "exe": r["exe_acc"],
             "exe_yi": yi(r["exe_amt"])} for r in rows[-60:]]
    return {"ok": True, "date": last["date"], "keep": last["keep"], "below": last["below_acc"], "call_yi": yi(last["call_amt"]),
            "exe": last["exe_acc"], "exe_yi": yi(last["exe_amt"]), "mult": round(last["below_acc"] / avg, 1) if avg and last.get("below_acc") else None,
            "chg": round(last["keep"] - rows[-2]["keep"], 2) if len(rows) >= 2 else None, "low": min(r["keep"] for r in rows[-60:]),
            "series": tail}


# ── B128 借券賣出餘額（上市＋上櫃）───────────────────────────────────────────────
def is_stock(sid: str) -> bool:
    """普通股＝4 碼數字、不是 0 開頭（0 開頭＝ETF；6 碼＝ETF／債券 ETF）"""
    return len(sid) == 4 and sid.isdigit() and sid[0] != "0"


def sbl_out(days: dict, px=None, top_n: int = 8) -> dict:
    """days＝{YYYY-MM-DD: [{sid, mkt, name, sell, ret, bal}]}（股），px(sid, date)→收盤價或 None。
    只算普通股（ETF 借券大多是避險、套利，另外列一個總數）。金額＝餘額 × 當天收盤（億）；增減的金額用最新一天的收盤換算"""
    px = px or (lambda s, d: None)
    ds = sorted(d for d, rs in (days or {}).items() if rs)
    if not ds:
        return {"ok": False, "note": "借券資料還沒抓到（每天 16:30、21:40 跟著籌碼一起抓）"}
    last = ds[-1]
    bal = {d: {r["sid"]: r for r in days[d] if is_stock(r["sid"])} for d in ds}
    cur = bal[last]
    close = {s: px(s, last) for s in cur}

    def yi(shares: dict) -> Optional[float]:
        v = [(n, close.get(s)) for s, n in shares.items()]
        tot = sum(n * c for n, c in v if c)
        return round(tot / 1e8, 1) if any(c for _, c in v) else None

    def lots(rs) -> float:
        return round(sum(r["bal"] for r in rs.values()) / 1000)

    def chg(k: int):
        """跟 k 個交易日前比：張數、金額（億，用最新收盤換算）"""
        if len(ds) <= k:
            return None, None
        old = bal[ds[-1 - k]]
        dlt = {s: cur.get(s, {}).get("bal", 0) - old.get(s, {}).get("bal", 0) for s in set(cur) | set(old)}
        for s in dlt:
            close.setdefault(s, px(s, last))
        return round(sum(dlt.values()) / 1000), yi(dlt)

    series = []
    for d in ds[-60:]:
        rs = bal[d]
        amt = sum(r["bal"] * (px(s, d) or 0) for s, r in rs.items())
        series.append({"date": d, "lots": lots(rs), "amt_yi": round(amt / 1e8, 1) if amt else None,
                       "sell": round(sum(r["sell"] for r in rs.values()) / 1000), "ret": round(sum(r["ret"] for r in rs.values()) / 1000)})
    for i in range(1, len(series)):
        series[i]["chg"] = series[i]["lots"] - series[i - 1]["lots"]
    streak = 0
    for r in reversed(series[1:]):
        c = r.get("chg") or 0
        if c == 0 or (streak and (c > 0) != (streak > 0)):
            break
        streak += 1 if c > 0 else -1
    c1, c1y = chg(1)
    c5, c5y = chg(5)
    c20, c20y = chg(20)
    amt = yi({s: r["bal"] for s, r in cur.items()})
    cover = sum(r["bal"] for s, r in cur.items() if close.get(s)) / (sum(r["bal"] for r in cur.values()) or 1)
    top = []
    if len(ds) >= 2:
        prev = bal[ds[-2]]
        for s in set(cur) | set(prev):
            n = cur.get(s, {}).get("bal", 0) - prev.get(s, {}).get("bal", 0)
            if n:
                r = cur.get(s) or prev.get(s)
                c = close.get(s) or px(s, last)
                top.append({"sid": s, "name": r["name"], "mkt": r["mkt"], "chg": round(n / 1000), "chg_yi": round(n * c / 1e8, 2) if c else None,
                            "bal": round(cur.get(s, {}).get("bal", 0) / 1000), "close": c})
    key = lambda t: t["chg_yi"] if t["chg_yi"] is not None else t["chg"] * 1e-4      # noqa: E731
    etf = sum(r["bal"] for r in days[last] if not is_stock(r["sid"]))
    by_mkt = {m: yi({s: r["bal"] for s, r in cur.items() if r["mkt"] == m}) for m in ("twse", "tpex")}
    return {"ok": True, "date": last, "lots": lots(cur), "amt_yi": amt, "twse_yi": by_mkt["twse"], "tpex_yi": by_mkt["tpex"],
            "chg1": c1, "chg1_yi": c1y, "chg5": c5, "chg5_yi": c5y, "chg20": c20, "chg20_yi": c20y, "streak": streak,
            "sell": series[-1]["sell"], "ret": series[-1]["ret"], "etf_lots": round(etf / 1000), "cover": round(cover, 3),
            "up": sorted([t for t in top if t["chg"] > 0], key=key, reverse=True)[:top_n],
            "down": sorted([t for t in top if t["chg"] < 0], key=key)[:top_n], "series": series}


_sbl_cache: dict = {}
_sbl_tried: list = []


def _closes(since: str):
    """price_daily（官方日行情，不還原）→ px(sid, YYYY-MM-DD)：那天或之前最近一天的收盤"""
    import bisect
    import sqlite3
    from contextlib import closing
    import price_cache as PC
    m: dict = {}
    try:
        with closing(sqlite3.connect(str(PC.DB_PATH), timeout=10.0)) as c:
            for sid, d, cl in c.execute("SELECT stock_id, date, close FROM price_daily WHERE date>=? AND close>0 ORDER BY date",
                                        (since.replace("-", ""),)):
                m.setdefault(sid, ([], []))
                m[sid][0].append(d)
                m[sid][1].append(cl)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 借券用的收盤價讀取失敗：{e}")

    def px(sid, d):
        v = m.get(sid)
        if not v:
            return None
        i = bisect.bisect_right(v[0], d.replace("-", "")) - 1
        return v[1][i] if i >= 0 else None
    return px


def _sbl_block() -> dict:
    try:
        days = D.load_sbl()
        if len(days) < 21 and not _sbl_tried:             # 剛上線：先抓最新 1 天，其他的在背景補到 60 天（約 4 分鐘，只是網路請求）
            _sbl_tried.append(1)
            if not days:
                D.update_sbl(max_fetch=1)
                days = D.load_sbl()
            threading.Thread(target=D.update_sbl, kwargs={"max_fetch": 60}, daemon=True, name="sbl-backfill").start()
        if not days:
            return sbl_out({})
        ds = sorted(days)
        key = (ds[-1], len(ds), sum(len(v) for v in days.values()), datetime.now(TW).strftime("%Y-%m-%d %H"))
        if _sbl_cache.get("k") == key:
            return _sbl_cache["v"]
        since = (datetime.strptime(ds[0], "%Y-%m-%d") - timedelta(days=10)).strftime("%Y-%m-%d")
        v = sbl_out(days, _closes(since))
        _sbl_cache.update(k=key, v=v)
        return v
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 借券失敗：{e}")
        return {"ok": False, "note": "借券資料讀取失敗"}


def _margin_out(chips_df, now) -> dict:
    """融資餘額＋大盤融資維持率（官方融資金額 ÷ 融資股票市值，margin_maint.market_maint）"""
    out = CP.margin_block(chips_df, now.strftime("%Y-%m-%d"))
    try:
        import margin_maint as MM
        mt = MM.market_maint()
        if mt.get("ok"):
            out["maint"] = mt
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 大盤融資維持率失敗：{e}")
    try:                                                   # B115：證交所公布的全市場整戶擔保維持率、追繳／處分
        rows = D.load_credit_keep()
        if not rows and not _credit_tried:                 # 剛上線、資料表還是空的：先抓一次（之後跟著 16:30、21:40 排程）
            _credit_tried.append(1)
            D.update_credit_keep()
            rows = D.load_credit_keep()
        out["credit"] = credit_out(rows)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 整戶擔保維持率失敗：{e}")
    return out


def _fut_chips_out(fc: pd.DataFrame) -> dict:
    if fc is None or fc.empty or "retail_ratio" not in fc:
        return {"ok": False}
    r = fc.dropna(subset=["retail_ratio"]).tail(6)
    if r.empty:
        return {"ok": False}
    last = r.iloc[-1]
    return {"ok": True, "date": str(last.date), "retail_ratio": _f(last.retail_ratio, 4), "mtx_oi": _f(last.mtx_oi, 0),
            "retail_chg1": _f(last.retail_ratio - r.iloc[-2].retail_ratio, 4) if len(r) > 1 else None,
            "opt_f_bull": _f(last.opt_f_bull, 0), "opt_chg1": _f(last.opt_f_bull - r.iloc[-2].opt_f_bull, 0) if len(r) > 1 else None}


# ── B80 成交量（PLAN-B80 §5）────────────────────────────────────────────────
VOL_UNIT = {"TWII": "億", "TX": "口"}


def _disp_v(sym: str, v) -> Optional[float]:
    """畫圖用：加權元 → 億（1 位小數）、台指期口；沒有量 → None（計算一律用原始值）"""
    v = VO.vol_of(v)
    if v is None:
        return None
    return round(v / 1e8, 1) if sym == "TWII" else int(round(v))


def _disp_bars(sym: str, bs: list) -> list:
    out = []
    for x in bs:
        y = {k: x[k] for k in ("time", "open", "high", "low", "close") if k in x}
        if x.get("partial"):
            y["partial"] = True
        y["volume"] = _disp_v(sym, x.get("volume"))
        out.append(y)
    return out


def _slot_fn(sym: str, tf: int):
    def f(bar):
        s = FD.session_of(sym, bar["time"])
        return None if not s else (s[0], int((bar["time"] - s[1]) // (tf * 60)))
    return f


def _leg_out(leg: Optional[dict], lab) -> Optional[dict]:
    if not leg:
        return None
    x = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in leg.items() if k not in ("k_ext", "start")}
    x["start"] = {"p": _f(leg["start"]["p"]), "t": lab(leg["start"]["i"])}
    x["ext_t"] = lab(leg["k_ext"])
    return x


def _vol_block(sym: str, rv: list, vols: list, h, l, c, piv: list, atr_v: float, price: float, key: str, lab,
               look: int, partial: Optional[dict] = None) -> dict:
    """共用：最後一根量、進行中、波段力道／修正成熟度、帶量突破、成交密集區（rv、vols 跟 h／l／c 對齊＝收完的 K 棒）"""
    has = sum(1 for v in vols if VO.vol_of(v) is not None)
    out = {"ok": True, "unit": VOL_UNIT[sym], "has_vol": has >= max(5, 0.5 * len(vols[-look:]) if vols else 5)}
    if not out["has_vol"]:
        out["note"] = "這段沒有量的資料"
    k = len(rv) - 1
    if k >= 0:
        out["last"] = {"v": _disp_v(sym, vols[k]), "rv": None if rv[k] is None else round(rv[k], 2), "label": VO.rv_label(rv[k]), "t": lab(k)}
    if partial:
        out["partial"] = partial
    dif = VO.macd_dif(c) if len(c) >= 30 else None
    leg = VO.leg_info(h, l, c, rv, dif, piv, price=price)
    out["leg"] = _leg_out(leg, lab)
    out["breaks"] = [{"t": lab(e["k"]), "dir": e["dir"], "level": _f(e["level"]), "rv": None if e["rv"] is None else round(e["rv"], 2),
                      "kind": e["kind"]} for e in VO.breakouts(c, rv, piv, VO.BREAK_LOOK[key])]
    out["zones"] = VO.vol_zones(h, l, c, vols, atr_v, look)
    return out


def _vol_intra(sym: str, tf: int, bs: list, a: dict, price: float, now_ts: float) -> dict:
    """分 K：rvol 比同時段（之前的交易日）；a＝analyze_tf（收完的 K 棒）"""
    if not bs or not a.get("ok"):
        return {"ok": False, "note": (a or {}).get("note") or "分 K 資料不足"}
    try:
        rv_all, refs = VO.rvol_slots(bs, _slot_fn(sym, tf))
        done = [x for x in bs if not x.get("partial")]
        rv = rv_all[:len(done)]
        part = None
        if bs[-1].get("partial"):
            x = bs[-1]
            s = FD.session_of(sym, x["time"])
            length = (min(x["time"] + tf * 60, s[2]) if s else x["time"] + tf * 60) - x["time"]
            r = VO.partial_rvol(x.get("volume"), refs.get(_slot_fn(sym, tf)(x)), now_ts - x["time"], length)
            part = {"v": _disp_v(sym, x.get("volume")), "rv": None if r is None else round(r, 2), "label": VO.rv_label(r),
                    "early": (now_ts - x["time"]) < VO.PARTIAL_MIN * length}
        h, l, c = a["hlc"]
        times = a["times"]
        lab = lambda i: FD.tw_dt(times[i]).strftime("%m/%d %H:%M")     # noqa: E731
        return _vol_block(sym, rv, [x.get("volume") for x in done], h, l, c, a["an"]["pivots"], a["atr"], price,
                          f"{tf}m", lab, I.SHOW[tf], part)
    except Exception as e:     # noqa: BLE001
        log.exception(f"[wave] 分 K 量能失敗 {sym} {tf}：{e}")
        return {"ok": False, "note": f"量能計算失敗：{e}"}


_ratio_cache: dict = {"day": None, "v": None}


def _mi5_ratio() -> float:
    """每日成交金額（FMTQIK，含零股等）÷ 盤中統計（MI_5MINS）近 20 天中位數（約 1.05）；算不出來 → 1"""
    today = D.tw_now().strftime("%Y-%m-%d")
    if _ratio_cache["day"] == today and _ratio_cache["v"]:
        return _ratio_cache["v"]
    r = 1.0
    try:
        to = VD.load_turnover()
        per: dict = {}
        for ts, v in VD.load_vol5("TWII", int(time.time() - 40 * 86400)).items():
            d = FD.tw_dt(ts).strftime("%Y-%m-%d")
            per.setdefault(d, [0, 0.0])
            per[d][0] += 1
            per[d][1] += v
        xs = [to[d] / s for d, (n, s) in per.items() if n >= 50 and s > 0 and to.get(d) and d != today]
        if len(xs) >= 3:
            r = float(np.median(xs[-20:]))
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 成交金額換算比例失敗：{e}")
    _ratio_cache.update(day=today, v=r)
    return r


def _twii_fracs(now) -> list:
    """加權過去 20 個完整交易日：開盤後同一時間累計占全天的比例（日 K 盤中預估全天量）"""
    per: dict = {}
    base_today = now.strftime("%Y-%m-%d")
    for ts, v in VD.load_vol5("TWII", int(time.time() - 35 * 86400)).items():
        dt = FD.tw_dt(ts)
        d = dt.strftime("%Y-%m-%d")
        if d == base_today:
            continue
        per.setdefault(d, []).append((dt.hour * 3600 + dt.minute * 60 - 9 * 3600, v))
    per = {d: r for d, r in per.items() if len(r) >= 50}
    keep = dict(sorted(per.items())[-20:])
    el = now.hour * 3600 + now.minute * 60 + now.second - 9 * 3600
    return VD.day_fracs(keep, el)


def _daily_vols(sym: str, b: dict) -> list:
    if sym == "TX":
        return [None if pd.isna(v) else float(v) for v in b["tw"]["v"].values] if "v" in b["tw"] else [None] * len(b["dates"])
    to = VD.load_turnover()
    return [to.get(str(d)) for d in b["dates"]]


def _week(d) -> str:
    return pd.Timestamp(str(d)).strftime("%G-%V")


def _weekly_vols(dates, vols: list) -> dict:
    """週 K 量＝這週每天（收完的日 K）加總，週別跟 weekly() 一樣 %G-%V；→ {週別: 量}（週 K 棒本來就不含盤中今天）"""
    out: dict = {}
    for d, v in zip(dates, vols):
        wk = _week(d)
        out.setdefault(wk, None)
        if VO.vol_of(v) is not None:
            out[wk] = (out[wk] or 0.0) + float(v)
    return out


def _vol_daily(sym: str, b: dict, an_deg: dict, vols: list, price: float, key: str, look: int,
               part_v: Optional[float] = None, est: Optional[dict] = None) -> dict:
    try:
        rv = VO.rvol_plain(vols)
        lab = lambda i: str(b["dates"][i])[5:]     # noqa: E731
        part = None
        if part_v is not None:
            ref = [VO.vol_of(v) for v in vols[-VO.N_REF:]]
            ref = [v for v in ref if v is not None]
            mean = sum(ref) / len(ref) if len(ref) >= VO.MIN_N else None
            part = {"v": _disp_v(sym, part_v), "est": None if not est else _disp_v(sym, est["est"]),
                    "rv": None if not (est and mean) else round(est["est"] / mean, 2)}
            part["label"] = VO.rv_label(part["rv"])
        return _vol_block(sym, rv, vols, b["h"], b["l"], b["c"], an_deg.get("pivots") or [], b["atr"], price, key, lab, look, part)
    except Exception as e:     # noqa: BLE001
        log.exception(f"[wave] 日 K 量能失敗 {sym}：{e}")
        return {"ok": False, "note": f"量能計算失敗：{e}"}


def _vol_research(st: dict) -> dict:
    """stats.json volume（research/b80）→ 每條規則 ✅／△；還沒跑研究 → 全部 △"""
    v = st.get("volume") or {}
    tests = v.get("tests") or {}
    out = {}
    for k in ("V1", "V2", "V2b", "V3", "V4", "V5"):
        x = tests.get(k) or {}
        # 分 K（15／30／60 分）看 60 分 K 的回測（pass_d2）、日 K／週 K 看日 K 的回測（pass_d1）
        out[k] = {"pass_d1": bool(x.get("pass_d1")), "pass_d2": bool(x.get("pass_d2")), "text": x.get("text") or "研究還沒跑，先當參考"}
    out["note"] = v.get("note") or ""
    return out


def _session_label(sym: str, now) -> str:
    if not FD.in_session(sym, now):
        return "休市"
    if sym == "TWII":
        return "盤中"
    return "日盤" if (8, 45) <= (now.hour, now.minute) <= (13, 50) else "夜盤"


def _intraday(sym: str, b: dict, price: float, lv_c, live_rows: list, st: dict, vol_live: Optional[dict] = None,
              live_ref: Optional[float] = None) -> dict:
    now_ts = time.time()
    rows = I.rows5(sym, live_rows, now_ts, vol_live)
    b60 = I.bars(sym, 60, rows=rows, now_ts=now_ts)
    b30 = I.bars(sym, 30, rows=rows, now_ts=now_ts)
    b15 = I.bars(sym, 15, rows=rows, now_ts=now_ts)
    # 「昨天」＝最後一根收完的日 K（盤中＝昨天；收盤後＝今天，給下一盤用）
    daily = {"prev_h": float(b["h"][-1]), "prev_l": float(b["l"][-1]), "prev_c": float(b["c"][-1]),
             "ma20": float(np.mean(lv_c[-20:])) if len(lv_c) >= 20 else None}
    if sym == "TX":
        nb = [x for x in b60 if (FD.session_of("TX", x["time"]) or ("",))[0] == "night"]
        if nb:
            s0 = FD.session_of("TX", nb[-1]["time"])[1]
            cur = [x for x in nb if FD.session_of("TX", x["time"])[1] == s0]
            daily["night_h"] = max(x["high"] for x in cur)
            daily["night_l"] = min(x["low"] for x in cur)
    trend = 0 if daily["ma20"] is None else (1 if price > daily["ma20"] else -1)
    a = I.analyze(sym, b60, b30, price, daily, trend, b15=b15)
    out = {"tf60": _disp_bars(sym, b60[-I.SHOW[60]:]), "tf30": _disp_bars(sym, b30[-I.SHOW[30]:]),
           "tf15": _disp_bars(sym, b15[-I.SHOW[15]:]), "ok": a.get("ok"), "note": a.get("note")}
    n60 = _nest(a, 60, price, b)
    seg = ((n60.get("primary") or {}).get("seg1")) if n60.get("ok") else None
    parent = None if not seg else {"t0": seg["time"], "t1": seg["time"] + 3600, "typ": seg["t"], "role": seg.get("role")}
    out["nest"] = {"60m": n60, "30m": _nest(a.get("m30") or {}, 30, price, b), "15m": _nest(a.get("m15") or {}, 15, price, b, parent)}
    # B80 量能＋價位梯要用的（_tf 只在伺服器端，compute 用完就刪，不進快照）
    out["_tf"] = {"60m": a, "30m": a.get("m30") or {}, "15m": a.get("m15") or {}}
    if sym == "TX":                                        # B111：日盤、夜盤的漲跌分開算
        try:
            dc = {str(d)[:10]: float(x) for d, x in zip(b["dates"][-15:], b["c"][-15:])}
            out["sess"] = FD.session_changes([r for r in rows if r[0] >= now_ts - 15 * 86400], price, now_ts, dc,
                                             settles=FD.load_settles(), live_ref=live_ref)   # B113：基準＝結算價
        except Exception as e:     # noqa: BLE001
            log.warning(f"[wave] 日夜盤漲跌失敗：{e}")
    try:                                                   # B110：兩道關卡用「看得比較久」的 60 分轉折
        out["_tf"]["60m_long"] = _a60_long(sym, a, now_ts)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 長期 60 分轉折失敗：{e}")
    if sym == "TX":                                        # B283 用戶 12/31「12 不做，看力道，強才做 3」：每個週期現在走到第幾浪（△ 測過沒賺，只標位置）
        try:
            out["_w3"] = _wave3_intra(out["_tf"], rows, now_ts, price)
        except Exception as e:     # noqa: BLE001
            log.warning(f"[wave] 各週期第幾浪失敗：{e}")
    out["vol"] = {"60m": _vol_intra(sym, 60, b60, a, price, now_ts), "30m": _vol_intra(sym, 30, b30, a.get("m30") or {}, price, now_ts),
                  "15m": _vol_intra(sym, 15, b15, a.get("m15") or {}, price, now_ts)}
    if a.get("ok"):
        out["wave"] = I.wave_out(a)
        out["levels"] = a["levels"]
        out["key"] = _key_out(a["cands"], "ultra", price, a["atr"], st)
        out["atr"] = _f(a["atr"], 0)
    m30 = a.get("m30") or {}
    out["m30"] = {"ok": bool(m30.get("ok")), "note": m30.get("note")}
    if m30.get("ok"):
        out["m30"].update(wave=I.wave_out(m30), levels=m30["levels"], key=_key_out(m30["cands"], "m30", price, m30["atr"], st),
                          atr=_f(m30["atr"], 0))
    m15 = a.get("m15") or {}
    out["m15"] = {"ok": bool(m15.get("ok")), "note": m15.get("note")}
    if m15.get("ok"):
        out["m15"].update(wave=I.wave_out(m15), levels=m15["levels"], key=_key_out(m15["cands"], "m15", price, m15["atr"], st),
                          atr=_f(m15["atr"], 0))
    return out


def _wave3_intra(tfs: dict, rows: list, now_ts: float, price: float) -> dict:
    """B283 5／15／30／60 分現在走到第幾浪（15～60 分沿用已經算好的轉折；5 分用最近 2,000 根收完的，跟研究對過一樣）"""
    from . import wave3 as W3
    lab = lambda ts: (lambda i: FD.tw_dt(ts[i]).strftime("%m/%d %H:%M"))      # noqa: E731
    out = {}
    q = [r for r in rows if r[0] + 300 <= now_ts and r[4] is not None][-2000:]
    if len(q) >= 300:
        h, l, c = (np.array([r[i] for r in q], float) for i in (2, 3, 4))
        out["5"] = (W3.at(h, l, c, 5, price=price), lab([r[0] for r in q]))
    for k, tf in (("15", "15m"), ("30", "30m"), ("60", "60m")):
        a = tfs.get(tf) or {}
        if a.get("ok"):
            h, l, _ = a["hlc"]
            out[k] = (W3.read(h, l, a["piv"], price=price), lab(a["times"]))
    return out


def _pulses_mid(snap: dict, big: Optional[dict], price: float) -> None:
    """B89 她 11/3：60 分三種細微脈動的「最後一腳」＝日線中線支撐（日線黃金切割的 0.5 大關卡）→ 補進關卡、版本、判斷"""
    n60 = (snap.get("nest") or {}).get("60m") or {}
    pz = n60.get("pulses")
    if not (big and big.get("mid") and pz):
        return
    m50 = next(v for v in big["mid"]["levels"] if v["r"] == 0.5)
    lab = f"{big['mid']['from']:,.0f}→{big['mid']['to']:,.0f} 的 0.5"
    pz["mid"] = {"price": m50["price"], "label": lab, "from": big["mid"]["from"], "to": big["mid"]["to"]}
    add = f"{m50['price']:,.0f}（{lab}）"
    for g in n60.get("gates") or []:
        if g.get("k") == "支撐":
            g["t"] = g["t"].replace("（0.5 大關卡）", f" {add}")
    n60["plan"] = [x.replace("日線中線支撐 0.5 大關卡", f"日線中線支撐 {add}") for x in n60.get("plan") or []]
    pz["plan"] = [x.replace("日線中線支撐 0.5 大關卡", f"日線中線支撐 {add}") for x in pz.get("plan") or []]
    pz["judge"] = [x.replace("（0.5 大關卡）", f" {add}") for x in pz.get("judge") or []]
    if (price - m50["price"]) * -(n60.get("dir") or -1) > 0:
        n60.setdefault("gates", []).append({"k": "中線支撐", "price": m50["price"], "ok": False,
                                           "t": f"日線中線支撐 {add} → 破底延伸的最後一腳看這裡（0.5 大關卡）"})


def _first_leg(a60: Optional[dict], T: dict, L1: dict) -> Optional[list]:
    """B95：60 分確認過的轉折裡，從日線這一段的起點 T 到第一段終點 L1（用價位對：同一份台指期 K 棒，高低點一樣）"""
    if not a60 or not a60.get("ok"):
        return None
    pv = [{"p": float(q["p"]), "t": q["t"]} for q in (a60.get("an") or {}).get("pivots") or []]
    same = lambda q, x: q["t"] == x["t"] and abs(q["p"] / float(x["p"]) - 1) < 0.001   # noqa: E731
    iL = next((k for k in range(len(pv) - 1, -1, -1) if same(pv[k], L1)), None)
    if iL is None:
        return None
    iT = next((k for k in range(iL - 1, -1, -1) if same(pv[k], T)), None)
    return pv[iT:iL + 1] if iT is not None and iL - iT >= 5 else None


def _setup_tfc(tf: str, sres: dict) -> str:
    """試單回測用哪一組：日 K／週 K 自己的；15 分有 B97 的 15 分 K 回測就用 15 分的，其他分 K 用 60 分（B81）"""
    if tf not in ("15m", "30m", "60m"):
        return tf
    return "intra15" if tf == "15m" and (sres or {}).get("intra15") else "intra"


def _full_from(waves: dict, sm: dict, big: list) -> Optional[float]:
    """B98 她 11/6 的「全波段」：日線這段高點 T 之前，大級（背景）最後一個反向轉折（台指期＝2025/4/10 的 17,015）"""
    piv = sm.get("pivots") or []
    if len(big) < 4 or len(piv) < 3:
        return None
    T = big[-4]
    td = next((str(q.get("date")) for q in reversed(piv) if abs(float(q["p"]) / T["p"] - 1) < 1e-6 and q["t"] == T["t"]), None)
    if td is None:
        return None
    bp = list((waves.get("big") or {}).get("pivots") or [])
    return next((float(q["p"]) for q in reversed(bp) if str(q.get("date")) < td and q["t"] != T["t"]), None)


ENG_TF = {                                                            # B132 每個週期挑那個級數的引擎線（看 note）
    "1wk": ("週線轉折", "母級", "三段", "重疊線（第 1 段終點）", "等幅", "第 3 小段"),
    "1d": ("日線轉折", "重疊線（第 1 段終點）", "最後一段", "三段", "反向段 ", "等幅", "日線 ", "起推底座", "箱", "出箱門", "結構底線", "套牢區", "第 3 小段", "大一級第 4 段", "B-b", "C-3", "B-b-c"),
    "60m": ("60 分", "起推底座", "箱", "出箱門", "結構底線", "套牢區", "小段", "大的高點", "擴張平台"),
    "30m": ("15 分轉折", "60 分 5T", "60 分 12T", "60 分 0.236", "起推底座", "出箱門", "結構底線", "擴張平台"),
    "15m": ("15 分轉折", "60 分 5T", "60 分 12T", "60 分 0.236", "起推底座", "出箱門", "結構底線", "擴張平台"),
}


ENG_ROLE = ("重疊線", "三段", "箱", "出箱門", "結構底線", "起推底座", "母級 0", "第 (1) 段終點", "第 3 小段", "第 1 小段終點", "小段起點", "大的高點", "擴張平台", "B-b", "C-3 降溫線")


def _engine(snap: dict, h, l, c, dates: list, price: float) -> Optional[dict]:
    """B132 用 wave/scenario.py 自己算（不看她的貼文）：白話判斷、換組、每個週期現價上下各 4 條最近的線（挑線還不會 △，只照遠近）"""
    import stock_wave as SW  # noqa: F401
    from . import scenario as SC
    ch = snap.get("chart") or {}
    b60 = [b for b in ch.get("i60") or [] if not b.get("partial")]
    b15 = [b for b in ch.get("i15") or [] if not b.get("partial")]
    idx = {d: i for i, d in enumerate(dates)}

    def di(ts):                                                       # 60 分 K 屬於哪一天日 K（15:00 以後的夜盤算下一個交易日）
        dt = FD.tw_dt(ts)
        base = (dt + timedelta(days=1)).strftime("%Y-%m-%d") if dt.hour >= 15 else dt.strftime("%Y-%m-%d")
        nxt = next((d for d in dates if d >= base), None)
        return idx.get(nxt, len(dates) - 1)
    d60 = [di(b["time"]) for b in b60]
    b30_ = [b for b in ch.get("i30") or [] if not b.get("partial")]
    out = SC.levels(np.asarray(h, float), np.asarray(l, float), np.asarray(c, float), float(price), b60 or None, d60 or None, b15=b15 or None, v=12,
                    b30=b30_ or None)
    lv = out["levels"]
    st, alt = out["st"], out.get("alt")
    by_tf = {}
    for tf, keys in ENG_TF.items():
        sub = [x for x in lv if any(k in x["note"] for k in keys)
               and not (tf in ("1wk", "1d") and ("60 分" in x["note"] or "15 分" in x["note"]))]
        cs = [g for g in SC.clusters(sub) if abs(g["p"] / price - 1) <= 0.12]
        role = [g for g in cs if any(k in n for n in g["notes"] for k in ENG_ROLE)]   # 結構線（重疊線、牆、箱體、底座、母級）
        up = sorted([g for g in cs if g["p"] > price and g not in role], key=lambda g: g["p"])[:3]
        dn = sorted([g for g in cs if g["p"] <= price and g not in role], key=lambda g: -g["p"])[:3]
        by_tf[tf] = [{"p": g["p"], "notes": sorted(g["notes"], key=lambda n: not any(k in n for k in ENG_ROLE))[:3], "rules": g["rules"],
                      "role": g in role} for g in sorted(role + up + dn, key=lambda g: -g["p"])]
    # B134 每個週期用自己的轉折列劇本（週 K＝週線級、日 K＝日線＋箱體／底座、60／30／15 分＝各自的 K 線）
    b30 = [b for b in ch.get("i30") or [] if not b.get("partial")]
    arr = lambda bs: tuple(np.array([b[k] for b in bs], dtype=float) for k in ("high", "low", "close"))   # noqa: E731
    plans, texts = {}, {}
    for tf, src, kind in (("1wk", None, "mid"), ("1d", None, None), ("60m", b60, "intra"), ("30m", b30, "intra30"), ("15m", b15, "intra15")):
        try:
            if tf == "1d":
                st_, lv_ = st, lv
            elif src is None:
                st_, _ = SC.struct_of(h, l, c, float(price), kind)
                lv_ = None
            else:
                st_ = SC.struct_of(*arr(src), float(price), kind)[0] if len(src) >= 30 else None
                lv_ = None
            nm = {"1wk": "週線", "1d": "日線", "60m": "60 分", "30m": "30 分", "15m": "15 分"}[tf]
            bm_ = out.get("bms") if tf in ("1d", "60m") else None       # B142 大中小（30 分轉折）給日線、60 分
            fl_ = out.get("flats") if tf in ("1d", "60m") else None     # B145 擴張平台（60 分轉折）
            plans[tf] = SC.plan(st_, float(price), lv_, nm, bms=bm_)
            if tf == "60m" and fl_ and plans[tf]:
                plans[tf]["scen"].append(SC.flat_scen(fl_[0], float(price)))
            ab_ = out.get("abcs") if tf == "1d" else None               # B163 R14 三段走完後的壓回（她 12/8：B-b vs C-3）
            if ab_ and plans[tf]:                                      # 三段走完後的壓回優先：舊的 S 狀態／箱體卡拿掉（用戶 12/8：失效就拿掉、不要太亂）
                a0 = ab_[0]
                plans[tf] = {"state": "三段走完後的壓回", "scen": SC.abc_scen(a0, float(price)),
                             "common": f"共同事實｜{a0['T']:,.0f}→{a0['X']:,.0f} 三段走完，現在從 {a0['X']:,.0f} 往回走了 {a0['back'] * 100:.0f}%",
                             "fork": f"真正分歧｜底線 {a0['base']:,.0f} 守不守（B-b）vs 破了又站不回 {a0['neck']:,.0f}（C-3）"}
            texts[tf] = f"{nm}：" + SC.describe(st_, float(price), lv_, bms=bm_, flats=fl_, grps=out.get("grps") if tf == "1d" else None, abcs=ab_)
        except Exception as e:     # noqa: BLE001
            log.info(f"[wave] 引擎劇本 {tf}：{e}")
    txt = SC.describe(st, float(price), lv)
    if alt:
        txt += f"；換組：{alt['T']['p']:,.0f}→{alt['L1']['p']:,.0f}→{alt['H2']['p']:,.0f}→{alt['X']['p']:,.0f} 也自己走出三段，另外算一份"
    return {"text": txt, "by_tf": by_tf, "n": len(lv), "plans": plans, "texts": texts,
            "st": None if not st else {k: st[k]["p"] for k in ("T", "L1", "H2", "X")} | {"d": st["d"], "rb": st["rb"]},
            "note": "引擎只看轉折自己算（R0～R15）。列的是它算出的結構線（重疊線、牆、箱體、底座、母級）＋現價上下各 3 條最近的；挑哪幾條最重要還不會（B132 △）；判方向回測跟亂猜差不多 △"}


def _pv15_full(snap: Optional[dict]) -> list:
    """B145：快照的 waves 只留最後 20 個 15 分轉折（看不到 12/1 的 42,343、40,965）→ 用圖上的 15 分 K（約一週）照網站同一套門檻重算"""
    from . import intraday as I
    bs = [b for b in ((snap or {}).get("chart") or {}).get("i15") or [] if not b.get("partial")]
    if len(bs) < 30:
        return []
    h, l, c = (np.array([b[k] for b in bs], dtype=float) for k in ("high", "low", "close"))
    cf, tn = E.state_at(E.zigzag(h, l, I.theta(h, l, c, E.deg_cfg("intra15"))), h, l, len(c) - 1)
    return [{"p": float(q["p"]), "t": q["t"]} for q in cf + ([tn] if tn else [])]


def _box_legs(waves: dict, pv: list, box: dict, ext: float, p60: Optional[list] = None) -> dict:
    """B142 她 12/2（舊版）：突破箱頂以後，箱底 35,933 起的 60 分五段「大、中、小」＋15 分換題線。
    大中小用 30 分轉折（引擎 R11 同一個純函式 big_mid_small）；她的「小」從 15 分最後一個回檔低點算（40,965），15 分窗口看得到才換。
    換題線＝15 分第一次站上箱頂的高點之後、第一個回測低點（她 40,860）；15 分窗口看不到突破那一段就不給。pv＝15 分轉折（含暫定）
    B145 她 12/3：60 分 T→A→B（穿頭）→C（破底）＝(4) 擴張平台（42,343→41,373→42,541→40,828；C 不能碰第一推高點 39,688）→ flat；
    這時大中小的「小」從 T 之前的回檔算到 B（她 ④：40,965→42,541）；頂底互換帶＝C 之後第一個 60 分反彈高點～B 之前最後一個 30 分低點（41,564～41,656）"""
    from . import scenario as SC
    out = {}
    w30 = waves.get("intra30") or {}
    p30 = [{"p": float(q["p"]), "t": q["t"]} for q in w30.get("pivots") or []]
    if w30.get("tentative"):
        p30.append({"p": float(w30["tentative"]["p"]), "t": w30["tentative"]["t"]})
    fl = SC.exp_flat(p60 or [], guard=box["hi"], scan=True)          # B148：平台走完、後面又多了轉折也要認得
    if fl and not (fl["d"] > 0 and fl["T"] > box["top"]):
        fl = None
    if fl:
        kc = max((k for k, q in enumerate(p30) if q["t"] == "L" and abs(q["p"] - fl["C"]) <= 0.0005 * fl["C"]), default=None)
        h1 = next((q["p"] for q in p30[kc + 1:] if q["t"] == "H"), None) if kc is not None else None
        kb = max((k for k, q in enumerate(p30) if q["t"] == "H" and abs(q["p"] - fl["B"]) <= 0.0005 * fl["B"]), default=None)
        l1 = next((p30[k]["p"] for k in range(kb - 1, -1, -1) if p30[k]["t"] == "L"), None) if kb else None
        out["flat"] = {**fl, "zone": sorted([h1, l1]) if h1 and l1 else None}
    bm = SC.big_mid_small(p30, box["lo"], box["hi"], box["c3"], 1, ref_len=box["top"] - ext, cap=fl["T"] if fl else None)
    if bm:
        p = list(bm["pts"])
        ref = fl["T"] if fl else p[5]
        kt = max((k for k, q in enumerate(pv) if q["t"] == "H" and abs(q["p"] - ref) <= 0.0005 * ref), default=None)
        l15 = [pv[k]["p"] for k in range(kt) if pv[k]["t"] == "L"] if kt else []
        if l15 and p[1] < l15[-1] < p[3]:
            p[4] = l15[-1]
        lg = [p[1] - p[0], p[3] - p[2], p[5] - p[4]]
        out["bms"] = {"pts": p, "legs": [round(x, 2) for x in lg], "shrink": lg[0] > lg[1] > lg[2], "merged": round(p[5] - p[2], 2)}
    top = box["top"]
    kh = next((k for k, q in enumerate(pv) if q["t"] == "H" and q["p"] > top), None)
    if kh is not None and any(q["p"] < top for q in pv[:kh]):
        out["swap"] = next((q["p"] for q in pv[kh + 1:] if q["t"] == "L"), None)
    return out


def _frame_for(t: dict, waves: dict, sm: dict, price: float, snap: Optional[dict] = None) -> Optional[dict]:
    """B123：big_frame 要的東西——全波段起點（17,015）、日線前面的大低點（31,740）、月線級低點（8,268、12,652）、最近一段 15 分上漲"""
    import stock_wave as SW
    T = t["big"]["T"]
    mid = list((waves.get("mid") or {}).get("pivots") or [])
    k = next((j for j in range(len(mid) - 1, -1, -1) if mid[j]["t"] == "H" and abs(float(mid[j]["p"]) / T - 1) < 1e-6), None)
    lows = [float(q["p"]) for q in (mid[:k] if k is not None else []) if q["t"] == "L"]
    bp = list((waves.get("big") or {}).get("pivots") or [])
    cyc = None
    bl = [j for j, q in enumerate(bp) if q["t"] == "L"]
    if bl:
        ja = min(bl, key=lambda j: float(bp[j]["p"]))
        rest = [float(q["p"]) for q in bp[ja + 2:] if q["t"] == "L"]
        if rest:
            cyc = [float(bp[ja]["p"]), min(rest)]
            jb = next((k for k in range(ja + 2, len(bp)) if bp[k]["t"] == "L" and float(bp[k]["p"]) == cyc[1]), None)
            hb = next((float(bp[k]["p"]) for k in range((jb or len(bp)) + 1, len(bp)) if bp[k]["t"] == "H"), None)
            if hb:                                                    # B130 她：24,449＝12,652 起算的不重疊底線（12,652 之後第一個高點）
                cyc.append(hb)
    w15 = waves.get("intra15") or {}
    pv = [{"p": float(q["p"]), "t": q["t"]} for q in w15.get("pivots") or []]
    if w15.get("tentative"):
        pv.append({"p": float(w15["tentative"]["p"]), "t": w15["tentative"]["t"]})
    leg = box = None
    w60 = waves.get("intra") or {}                                    # B130：箱體用 60 分轉折找（15 分窗口只有約 5 天，看不到 40,900）
    p60 = [{"p": float(q["p"]), "t": q["t"]} for q in w60.get("pivots") or []]
    if w60.get("tentative"):
        p60.append({"p": float(w60["tentative"]["p"]), "t": w60["tentative"]["t"]})
    ls60 = [j for j, q in enumerate(p60) if q["t"] == "L"]
    je = min(ls60, key=lambda j: p60[j]["p"]) if ls60 else 0          # 只看最低點（33,719）之後
    hs_ = [j for j, q in enumerate(p60) if q["t"] == "H" and j > je]
    if hs_:                                                           # B130 她 11/26：40,900 之後 35,933 收腳、再拉到 39,688 → 箱體
        ext_ = float(t["big"]["ext"])
        rbd = float(t.get("rebound") or 0)
        for jt in hs_:                                                # B139：箱頂＝33,719 之後第一個有深回的高點；之後再創高＝突破（她 11/30 站上 40,900），箱體照樣在
            tp = p60[jt]["p"]
            jb = next((k for k in range(jt + 1, len(p60)) if p60[k]["t"] == "H" and p60[k]["p"] > tp), None)
            end = jb if jb is not None else len(p60)
            la = [k for k in range(jt + 1, end) if p60[k]["t"] == "L"]
            if not la:
                continue
            jl = min(la, key=lambda k: p60[k]["p"])
            lo_ = p60[jl]["p"]
            if not (tp - lo_ >= 0.382 * (tp - ext_) and lo_ > ext_):
                continue
            ha = [k for k in range(jl + 1, end) if p60[k]["t"] == "H"]
            if ha:
                jh2 = max(ha, key=lambda k: (p60[k]["p"], -k))
                hi2 = p60[jh2]["p"]
                # 結構底線＝15 分轉折裡，出箱門之後第一個墊高的低點（她 39,003；固定不跟著往下移）；15 分窗口看不到就用 60 分
                k15 = max((k for k, q in enumerate(pv) if q["t"] == "H" and abs(q["p"] - hi2) <= 0.0005 * hi2), default=None)
                lb_ = [q["p"] for q in pv[k15 + 1:] if q["t"] == "L"] if k15 is not None else []
                l60 = [p60[k]["p"] for k in range(jh2 + 1, end) if p60[k]["t"] == "L"]
                if jb is not None:                                    # 突破以後，15 分的低點只算到突破以前（60 分的就夠）
                    lb_ = []
                if not lb_:
                    lb_ = l60
                if hi2 < tp and hi2 - lo_ >= 0.5 * (tp - lo_) and price > lo_ and tp <= rbd * 1.002:
                    fl_ = lb_[0] if lb_ else None
                    box = {"top": tp, "lo": lo_, "hi": hi2, "floor": fl_,
                           "pierce": min(lb_) if lb_ and min(lb_) < fl_ else None,   # 之後刺破底線最低到哪（11/27 夜盤 38,801）
                           "c3": min(l60) if l60 else None,           # 60 分第 2 小段低點（38,465）
                           "brk": max(p60[k]["p"] for k in range(jb, len(p60)) if p60[k]["t"] == "H") if jb is not None else None}
                    if jb is not None and box["c3"] is not None:
                        box.update(_box_legs(waves, _pv15_full(snap) or pv, box, ext_, p60))
            break
    ls = [j for j, q in enumerate(pv) if q["t"] == "L"]
    j0 = min(ls, key=lambda j: pv[j]["p"]) if ls else 0                # 從最低點之後算
    hs = [j for j, q in enumerate(pv) if q["t"] == "H" and j > j0]
    if box and box.get("brk") and box.get("c3"):                       # B139 突破箱頂以後：短線鎖利看 38,465→最新高點這一段
        leg = (box["c3"], max(box["brk"], float(price)))
    elif box:
        leg = (box["lo"], box["hi"])
    elif hs:
        jh = max(hs, key=lambda j: (pv[j]["p"], -j))
        hi_, lo0 = pv[jh]["p"], pv[j0]["p"]
        # B127：起推底座＝最高點之前、拉到最高點至少走了這段反彈一半的那個低點（她：36,280→40,900，不是途中 40,330 那種小回檔）
        lo = [q["p"] for q in pv[j0:jh] if q["t"] == "L" and hi_ - q["p"] >= 0.5 * (hi_ - lo0)]
        if lo:
            leg = (lo[-1], hi_)
    clock = None
    try:                                                              # B124 她的時間條件：幾天、週線／月線哪天收、換手量
        ch = (snap or {}).get("chart") or {}
        bars = ch.get("bars") or []
        dts = {}
        for q in list(sm.get("pivots") or []) + ([sm["tentative"]] if sm.get("tentative") else []):
            dts.setdefault((round(float(q["p"]), 2), q["t"]), str(q.get("date") or "")[:10])
        dd = lambda k, tt: dts.get((round(float(t["big"][k]), 2), tt)) or ""   # noqa: E731
        if bars:
            # B130：「今天」用台灣時間的日期——夜盤那根日 K 標的是下一個交易日（11/27 夜盤標 11/30），拿它當今天，週線收盤會算成下週
            today = min(str(bars[-1]["time"])[:10], D.tw_now().strftime("%Y-%m-%d"))
            clock = SW.frame_clock(bars, ch.get("weekly") or [], dd("L1", "L"), dd("H2", "H"), dd("ext", "L"), today)
            cl_ = [float(b["close"]) for b in bars if b.get("close") is not None]
            if len(cl_) >= 12:                                        # B127 她 11/25：日線 5T、12T
                clock["ma5"], clock["ma12"] = round(sum(cl_[-5:]) / 5, 2), round(sum(cl_[-12:]) / 12, 2)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 兩道牆的時間失敗：{e}")
    supply = None
    try:                                                              # B125 套牢區：H2→ext 這段 60 分 K 的成交分布
        from wave import volume as VO
        b60 = [b for b in ((snap or {}).get("chart") or {}).get("i60") or [] if b.get("volume")]
        H2, ext = float(t["big"]["H2"]), float(t["big"]["ext"])
        k = next((i for i, b in enumerate(b60) if abs(float(b["high"]) - H2) <= 0.0005 * H2), None)
        if k is not None:
            m = min(range(k, len(b60)), key=lambda i: float(b60[i]["low"]))
            if abs(float(b60[m]["low"]) - ext) <= 0.0005 * ext:
                supply = VO.trapped(b60[k:m + 1], price)
                for z in supply:
                    for key in ("first", "last"):
                        if z.get(key):
                            z[key] = FD.tw_dt(z[key]).strftime("%-m/%-d")
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 套牢區失敗：{e}")
    if clock is not None and leg:                                     # B127 底座下面、低點上面的前低（她：回測 35,712 甚至 33,719）
        clock["mid_lows"] = [q["p"] for q in pv[j0 + 1:] if q["t"] == "L" and q["p"] < leg[0]]
    return SW.big_frame(t, price, full=t.get("full"), lows=lows, cyc=cyc, leg=leg, clock=clock, supply=supply, box=box)


def _tiers_inputs(big: list, n60: dict, P: dict, sm: dict, a60: Optional[dict]):
    """兩道關卡用哪一組（日線轉折, 60 分轉折）：
    ① 原本（B93）：60 分的起點＝日線這一段的起點（日線倒數第 2 個轉折），60 分轉折用多層浪名的 marks；
    ② B101：日線這一段已經走完（極值變成確認轉折、後面又有反向的暫定轉折，例：37,694 之後的 42,317）→ 拿掉最後那個暫定轉折，
       60 分轉折改用 60 分分析確認過的轉折，從日線 H2（47,607）接到現在——她 11/6～11/10 都還是用 47,607 起跌那組在看 37,694 之後的反彈；
    ③ B110：之後日線又多出轉折（44,911 確認成高點、後面又有暫定低點 42,371）→ 最多拿掉最後 3 個，她還是用同一組（5-1、5-2 都從 37,694 起算）"""
    anchor = float(n60["anchor"]["p"])
    if len(big) >= 4 and abs(big[-2]["p"] / anchor - 1) <= 0.005:
        yield big, [{"p": anchor, "t": big[-2]["t"]}] + [{"p": float(m["p"]), "t": m["t"]} for m in P.get("marks") or []]
    if len(big) < 5 or not a60 or not a60.get("ok"):
        return
    an = a60.get("an") or {}
    pv = [{"p": float(q["p"]), "t": q["t"]} for q in an.get("pivots") or []]
    if an.get("tentative"):
        pv.append({"p": float(an["tentative"]["p"]), "t": an["tentative"]["t"]})
    for drop in (1, 2, 3):
        bg = big[:-drop]
        if len(bg) < 4 or (drop == 1 and not sm.get("tentative")):
            continue
        H2 = bg[-2]
        k = next((j for j in range(len(pv) - 1, -1, -1) if pv[j]["t"] == H2["t"] and abs(pv[j]["p"] / H2["p"] - 1) < 0.001), None)
        if k is not None and len(pv) - k >= 6:
            yield bg, pv[k:]


FORCE_BT = ("B186 回測（加權 2000～2026 日 K）：照這套規則在 B 的位置看訊號進場，抱 5 天、20 天、到等幅目標，"
            "或照用戶說的「反彈（下跌）出一段以後出現反向訊號才出場」（抱約 1～2 週），也試過回檔深淺、訊號隔天確認、二次確認（低不破低），都跟隨便挑一天進場差不多（全部 △）；「彈得少之後跌破前低」約七成，但打亂順序的假資料也有六成多（大部分是幾何）。只當參考。")


def _force(dates, o, h, l, c, price: float, v=None) -> Optional[dict]:
    """B186 力道分析（wave/force.py）：每段跟前一段比、B 的位置有沒有出訊號、等幅目標、破底翻／破頂翻"""
    from . import force as FO
    r = FO.describe(o, h, l, c, v)
    if not r:
        return None
    ds = lambda i: str(dates[int(i)])                                  # noqa: E731
    legs = [{"from": _f(x["a"]), "to": _f(x["b"]), "d": x["d"], "pts": _f(x["pts"], 0), "prev_pts": _f(x["prev_pts"], 0), "ratio": x["ratio"],
             "who": x["who"], "d_from": ds(x["ia"]), "d_to": ds(x["ib"]), "done": bool(x["done"])} for x in r["legs"]]
    st = r["setup"]
    setup = None
    if st:
        setup = {"side": "做空" if st["s"] < 0 else "做多", "s": st["s"], "A": _f(st["A"]), "P": _f(st["L"]), "B": _f(st["B"]), "ratio": st["ratio"],
                 "target": _f(st["target"]), "signals": [FO.SIG_NAME[k] for k in r["signals"] if k in FO.SIG_HERS + ("engulf", "star", "island", "keyrev", "volbig")]}
    nk = r["neck"]
    neck = None
    if nk:
        neck = {"kind": nk["kind"], "s": nk["s"], "neck": _f(nk["neck"]), "extreme": _f(nk["extreme"]), "t1": _f(nk["t1"]), "t2": _f(nk["t2"]),
                "state": nk["state"], "ok": bool(nk["ok"]), "failed": bool(nk["failed"]), "extreme_done": bool(nk["extreme_done"]),
                "d_extreme": ds(nk["i_extreme"]), "d_neck": ds(nk["i_neck"])}
    return {"legs": legs, "setup": setup, "neck": neck, "asof": str(dates[-1]), "price": _f(price), "bt": FORCE_BT,
            "rule": "一段＝日 K 轉折到轉折（門檻約 3%）；每段跟前一段比點數：少於 9 成＝前一段那方強、多 1 成以上＝這段那方強、中間＝相等（盤整）"}


def _basis_chg(snap: dict) -> Optional[dict]:
    """B274 期現貨：昨天加權收盤（13:30）那時的價差 vs 現在。只在今天白天兩邊都有報價時算，不然回 None"""
    bs = snap.get("basis") or {}
    if "盤中" not in str(bs.get("when") or ""):
        return None
    day = str(snap["generated"])[:10]
    tw = [r for r in FD.load_bars5("TWII", FD.day_start("TWII", day) - 12 * 86400) if FD.tw_dt(r[0]).strftime("%Y-%m-%d") < day]
    if not tw:
        return None
    t, c = tw[-1][0], float(tw[-1][4])
    tx = [r for r in FD.load_bars5("TX", t - 3600) if r[0] <= t]
    if not tx or t - tx[-1][0] > 600:
        return None
    f0, spot, px = float(tx[-1][4]), float(bs["twii"]), float(snap["price"])
    return {"now": px - spot, "prev": f0 - c, "spot": spot - c, "fut": px - f0}


def _bb_sub(waves: dict, ext: float, price: Optional[float] = None, relief: Optional[float] = None, a60: Optional[dict] = None) -> Optional[dict]:
    """B176 她 12/11：B-b 內部 a、b——60 分轉折（含暫定），規則跟引擎 R15 同一個（scenario.bb_sub_points）。
    B185 她 12/13：只低不到 0.3% 不算新低（B-b-a＝38,326）＋B-b-c 內部五段（scenario.bbc_five，引擎 R16 同一個）
    B194／B201：平常的 60 分轉折只看近 40 天，12/17 起 B-b 的頂 42,587 滑出去 → 改用 a60（_a60_long 接起來的長轉折），
    只取「頂 ext 那一點起」的部分（更早的 33,719 比 34,815 低，不能算進「最低點之前的低點」lo_prev）"""
    from . import scenario as SC
    w60 = waves.get("intra") or {}
    p60 = [{"p": float(q["p"]), "t": q["t"]} for q in w60.get("pivots") or []]
    if w60.get("tentative"):
        p60.append({"p": float(w60["tentative"]["p"]), "t": w60["tentative"]["t"]})
    has_ext = lambda ps: any(q["t"] == "H" and abs(q["p"] / ext - 1) < 1e-6 for q in ps)   # noqa: E731
    an = ((a60 or {}).get("an") or {}) if (a60 or {}).get("ok") else {}
    if not has_ext(p60) and an.get("pivots"):                          # B201：近 40 天的 60 分轉折已經看不到 ext（42,587，12/04）→ 用看得比較久的那份
        lp = [{"p": float(q["p"]), "t": q["t"]} for q in an["pivots"]]
        if an.get("tentative"):
            lp.append({"p": float(an["tentative"]["p"]), "t": an["tentative"]["t"]})
        if has_ext(lp):
            p60 = lp[max(k for k, q in enumerate(lp) if q["t"] == "H" and abs(q["p"] / ext - 1) < 1e-6):]
    pt = SC.bb_sub_points(p60, ext, 1, flat=True)
    if pt:
        pt["p60"] = p60                                                     # B201 她 12/17 晚：B-c-1 內部（低點之後的 60 分轉折）
        pt["five"] = SC.bbc_five(p60, ext, 1, price, relief, strict=True)   # B187 她 12/15：假破底要 c-5 低點被 60 分確認、回到 c-3 之上
        w15 = waves.get("intra15") or {}                                    # B187 R18 撞牆區（15 分轉折）
        p15 = [{"p": float(q["p"]), "t": q["t"]} for q in w15.get("pivots") or []]
        if w15.get("tentative"):
            p15.append({"p": float(w15["tentative"]["p"]), "t": w15["tentative"]["t"]})
        pt["wall"] = SC.wall618(p15, 1)
        k_lo = min(range(len(p15)), key=lambda k: p15[k]["p"], default=None)   # B190：15 分最低點之後彈到哪（刺破大牆後有沒有站回過）
        pt["reb5"] = max((q["p"] for q in p15[k_lo + 1:] if q["t"] == "H"), default=None) if k_lo is not None else None
        k0 = min(range(len(p60)), key=lambda k: p60[k]["p"], default=None)
        if k0 is not None and (k_lo is None or p15[k_lo]["p"] > p60[k0]["p"] * 1.0005):   # B222：15 分轉折已經看不到那個低點（34,815）→ 用 60 分的，不然「反彈到」會變成最近的小高點
            pt["reb5"] = max((q["p"] for q in p60[k0 + 1:] if q["t"] == "H"), default=None)
        w30 = waves.get("intra30") or {}                                    # B193 她 12/16 早 T3 上緣 37,093：30 分 K 最後一段跌之前的反彈高點
        p30 = [{"p": float(q["p"]), "t": q["t"]} for q in w30.get("pivots") or []]
        if w30.get("tentative"):
            p30.append({"p": float(w30["tentative"]["p"]), "t": w30["tentative"]["t"]})
        pt["h30"] = SC.h30_before_low(p30)
        pt["leg4"] = SC.fourth_leg(p30, 1)                                  # B222 她 12/23：最近一組 30 分下跌的 (4) 反彈（引擎 R20 同一個）
        k6 = min(range(len(p60)), key=lambda k: p60[k]["p"], default=None)     # B193 她 12/16 早「收復失土」：最低點之前最低的那個低點
        pt["lo_prev"] = min((q["p"] for q in p60[:k6] if q["t"] == "L"), default=None) if k6 is not None else None
    return pt


def _mother_low(waves: dict, full: Optional[float]) -> Optional[float]:
    """B185 她 12/13「週線 0.618 37,564」：full（50,265）之前大級最後一個低點（17,015）"""
    if not full:
        return None
    big = [q for q in (waves.get("big") or {}).get("pivots") or []]
    k = max((j for j, q in enumerate(big) if q["t"] == "H" and abs(float(q["p"]) / float(full) - 1) < 1e-6), default=None)
    lows = [float(q["p"]) for q in big[:k] if q["t"] == "L"] if k is not None else []
    return lows[-1] if lows else None


def _tiers_rank(t: Optional[dict]) -> int:
    """B110：幾組都算得出來時挑哪一組——有她的「大中小／5-2」的（3）＞有初推小 5 段的（2）＞其他（1）"""
    if not t:
        return 0
    pu = (((t.get("ext3") or {}).get("paths") or {}).get("push")) or {}
    return 3 if pu.get("sub") else 2 if pu else 1


def join_pivots(old: list, new: list) -> list:
    """B110：把「看得比較久」的 60 分轉折（old）跟平常那份（new，近 40 天）接起來。兩份用同一套 θ，但 new 的窗口開頭 60 根門檻還沒暖機、
    轉折會比較碎 → 重疊的部分以 old 為準，只在「最後一個兩邊都有的轉折」之後接 new（old 沒有的最新轉折）；完全對不上就只用 new。
    每個轉折 {time, p, t}"""
    for k in range(len(new) - 1, -1, -1):
        j = next((j for j in range(len(old) - 1, -1, -1) if old[j]["time"] == new[k]["time"] and old[j]["t"] == new[k]["t"]
                  and abs(old[j]["p"] - new[k]["p"]) < 1e-6), None)
        if j is not None:
            return old[:j] + new[k:]
    return list(new)


LONG_DAYS = 400           # B110：兩道關卡的 60 分轉折最多往前看幾天（資料庫的 5 分 K 不會刪）
_long60: dict = {}        # sym → (最後一根收完的 60 分 K 時間, 更早的轉折)


def _a60_long(sym: str, a: dict, now_ts: float) -> Optional[dict]:
    """B110：兩道關卡要用的 60 分轉折。平常的分 K 分析只看近 40 天，日線這一段的起點（10/7 的 50,265、10/29 的 47,607）滑出去以後
    她的框架就對不上（結論卡整個不見）→ 資料庫裡更早的 5 分 K 也拿來數（同一套 θ），接在前面；每收一根 60 分 K 才重算一次"""
    if not a.get("ok") or not a.get("times"):
        return None
    times, an = a["times"], a["an"]
    tm = lambda q: {"time": int(times[q["i"]]), "p": float(q["p"]), "t": q["t"]}   # noqa: E731
    new = [tm(q) for q in an.get("pivots") or []]
    hit = _long60.get(sym)
    if not hit or hit[0] != times[-1]:
        old = []
        bs = [b for b in FD.agg_bars(FD.load_bars5(sym, int(now_ts - LONG_DAYS * 86400)), sym, 60) if b["time"] <= times[-1]]
        if len(bs) > len(times) + 20:                                 # 資料庫真的有更早的才算
            o, h, l, c = I._arr(bs)
            conf, _ = E.state_at(E.zigzag(h, l, I.theta(h, l, c, I.TF[60]["cfg"])), h, l, len(c) - 1)
            old = [{"time": int(bs[q["i"]]["time"]), "p": float(q["p"]), "t": q["t"]} for q in conf]
        hit = _long60[sym] = (times[-1], old)
    return {"ok": True, "an": {"pivots": join_pivots(hit[1], new), "tentative": an.get("tentative")}}


def _tiers(snap: dict, waves: dict, closes, price: float, a60: Optional[dict] = None) -> None:
    """B93 她 11/4：日線（大級：50,265→45,523→47,607→42,050）＋60 分（小級：47,607 起的大、中、小）兩道關卡
    → nest.60m.tiers；關卡加「日線關卡」、分水嶺補上匯聚的 0.382／日線 5 均、版本加進場（第二隻腳）。
    B95：a60＝60 分分析（拿 50,265→45,523 那段的 60 分轉折，算第一段落點 46,107／45,523 兩種看法）"""
    import stock_wave as SW
    n60 = (snap.get("nest") or {}).get("60m") or {}
    P = n60.get("primary") if n60.get("ok") else None
    sm = waves.get("small") or {}
    if not P or not sm.get("pivots"):
        return
    big = [{"p": float(q["p"]), "t": q["t"]} for q in sm["pivots"]]
    if sm.get("tentative"):
        big.append({"p": float(sm["tentative"]["p"]), "t": sm["tentative"]["t"]})
    big = SW.merge_pause(big)                                         # B123 她 11/22：50,265→37,694 併成同一筆
    c = [float(x) for x in closes]
    ma5 = sum(c[-5:]) / 5 if len(c) >= 5 else None
    ma10 = sum(c[-10:]) / 10 if len(c) >= 10 else None
    t = None
    w30 = waves.get("intra30") or {}
    fine = [{"p": float(q["p"]), "t": q["t"]} for q in (w30.get("pivots") or [])]   # B107：30 分前低（5-2 大買點旁邊）
    if w30.get("tentative"):                                          # B110：5-2-B 高點之後的腳（C-4 反彈到哪）要連暫定的一起看
        fine.append({"p": float(w30["tentative"]["p"]), "t": w30["tentative"]["t"]})
    cands = []
    for bg, small in _tiers_inputs(big, n60, P, sm, a60):
        first = _first_leg(a60, bg[-4], bg[-3])
        x = SW.structure(bg, small, price, ma5, ma10, {"big": "日線", "small": "60 分"}, first_leg=first, full=_full_from(waves, sm, bg),
                         fine=fine)
        if _tiers_rank(x) > _tiers_rank(t):                           # B110：挑有她那套「大中小／5-2」的那一組
            t = x
        if x and x.get("dir") == -1 and x.get("case") == "3":
            cands.append(x)
    if not t:
        return
    fr = None
    if _tiers_rank(t) < 3 and t.get("tag") not in ("up5", "52"):
        # B127：33,719 確認成日線低點、後面多了暫定高點以後，第一組會變成「33,719 起漲」那組 → 兩道牆的框架要從所有候選裡找
        for x in [t] + [c for c in cands if c is not t]:
            try:
                fr = _frame_for(x, waves, sm, price, snap)
            except Exception as e:     # noqa: BLE001
                log.warning(f"[wave] 兩道牆失敗：{e}")
                fr = None
            if fr:
                t = x
                break
    bb = None
    if not fr:                                                        # B163 她 12/8：往上三段走完後壓回＝日線 B-b 震盪 vs C-3（B176：她最新的看法優先，不管舊樣板排名）
        mid = list((waves.get("mid") or {}).get("pivots") or [])
        for x in [t] + [c for c in cands if c is not t]:
            try:
                T_ = float(x["big"]["T"])
                k = max((j for j, q in enumerate(mid) if q["t"] == "L" and abs(float(q["p"]) / T_ - 1) < 1e-6), default=None)
                pl = [float(q["p"]) for q in (mid[:k] if k is not None else []) if q["t"] == "L"]
                T_f = float(x.get("full") or 0)
                rel = T_ + 0.382 * (T_f - T_) if T_f > T_ else None
                sub_ = _bb_sub(waves, float(x["big"]["ext"]), price, rel, a60)
                if sub_ is not None:                                  # B193 她 12/16 早：60 分 5T／12T（收完的 60 分 K）
                    c60 = [float(b["close"]) for b in ((snap.get("chart") or {}).get("i60") or []) if not b.get("partial") and b.get("close") is not None]
                    sub_["ma60"] = (round(sum(c60[-5:]) / 5, 2), round(sum(c60[-12:]) / 12, 2)) if len(c60) >= 12 else None
                    bars_ = (snap.get("chart") or {}).get("bars") or []   # 盤中最低（60 分轉折還沒更新時，新低用今天日 K 的最低）
                    sub_["live_lo"] = float(bars_[-1]["low"]) if bars_ and bars_[-1].get("low") is not None else None
                    sub_["mon5"] = SW.month_ma5(bars_, price)           # B194 她 12/16 午後：月線 5T（第二落點共振）
                bb = SW.bb_frame(x, price, pl[-1] if pl else None, sub=sub_, mother=_mother_low(waves, T_f), ma5=x.get("ma5"))
            except Exception as e:     # noqa: BLE001
                log.warning(f"[wave] B-b 雙軌失敗：{e}")
                bb = None
            if bb:
                t = x
                break
    if bb:
        t["bb"] = bb
        t["status"] = bb["status"]
        t["lines"] = bb["lines"]
    if fr:                                                            # B123：狀態、文字改成她 11/22～11/23 的兩道牆
        t["frame"] = fr
        t["status"] = fr["status"]
        t["lines"] = fr["lines"] + [x for x in t["lines"][3:] if x.startswith("等") or x.startswith("進場")][:1]
    try:                                                              # B108 結論卡：現在位階＋照她的進出場怎麼做＋「刺穿再收回」有沒有出現
        ch, it = snap.get("chart") or {}, snap.get("intra") or {}
        b15 = [b for b in ch.get("i15") or [] if not b.get("partial")]
        card = SW.plan_card(t, price, b15, (it.get("m15") or {}).get("atr"), it.get("atr"))
        if card and (t.get("frame") or t.get("bb")):                  # B126 切週期，結論卡跟著換（B174：她 12/8 的雙軌也要）
            pv, m5 = {}, {}
            for tf, wk, ck_ in (("1wk", "mid", None), ("60m", "intra", "i60"), ("30m", "intra30", "i30"), ("15m", "intra15", "i15")):
                w_ = waves.get(wk) or {}
                ps = [{"p": float(q["p"]), "t": q["t"]} for q in w_.get("pivots") or []]
                if w_.get("tentative"):
                    ps.append({"p": float(w_["tentative"]["p"]), "t": w_["tentative"]["t"]})
                pv[tf] = ps
                cl = [float(b["close"]) for b in ch.get(ck_) or [] if b.get("close") is not None] if ck_ else []
                if len(cl) >= 5:
                    m5[tf] = round(sum(cl[-5:]) / 5, 2)
            if t.get("frame"):
                card["tfs"] = SW.frame_tfs(t["frame"], price, pv, m5)
                card["views"] = SW.frame_views(card, t["frame"], price)   # B127 三段版面
            else:
                card["views"] = {**SW.bb_tfs(t["bb"], price, pv, m5), **(card.get("views") or {})}   # 1d 照 bb_card
        if card and card.get("signal") and card["signal"].get("time"):
            card["signal"]["label"] = FD.tw_dt(card["signal"]["time"]).strftime("%m/%d %H:%M")
        t["card"] = card
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 結論卡失敗：{e}")
    n60["tiers"] = t
    gates = n60.setdefault("gates", [])
    g1 = t["gate1"]
    conf = [f"{lab} {SW._fmt(v)}" for v, lab in g1["lv"][1:]]
    for g in gates:
        if g.get("k") == "分水嶺" and conf and "匯聚" not in g.get("t", ""):
            g["t"] = g["t"].replace("）→", f"；同時匯聚 {'、'.join(conf)}）→", 1)
    if t.get("gate2"):
        g2 = t["gate2"]
        d = t["dir"]
        gates.append({"k": "日線關卡", "price": g2["price"], "ok": g2["passed"],
                      "t": f"日線第 (1) 段{'低' if d < 0 else '高'}點 {SW._fmt(g2['price'])}（日線第 4 段不能碰到）→ "
                           f"{'站穩' if d < 0 else '跌破'}＝三段式告一段落，但先當大 B 波反彈震盪；在 "
                           + "～".join(SW._fmt(v) for v in g2["zone"]) + " 受阻＝日線再殺第 (5) 段"})
    plan = n60.setdefault("plan", [])
    line = (t.get("entry") or {}).get("t") or t["lines"][-1]
    if line not in plan:
        plan.insert(min(len(plan), 3), line)
    e3 = t.get("ext3")                                                 # B98 她 11/6：點位只是空間到達，止穩訊號＋分批
    if e3 and e3["lines"][-1] not in plan:
        plan.insert(min(len(plan), 4), e3["lines"][-1])


def _nest(a: dict, tf: int, price: float, b: dict, parent: Optional[dict] = None) -> dict:
    """B79 多層浪名（學 @fanny55520）：分 K 轉折從「日 K 這一浪的起點」開始拆成 C-1-4-b 式浪名＋關卡＋操作紀律"""
    if not a.get("ok"):
        return {"ok": False, "note": a.get("note")}
    times = a["times"]
    tdate = lambda i: FD.tw_dt(times[i]).date()                       # noqa: E731
    tlabel = lambda i: FD.tw_dt(times[i]).strftime("%m/%d %H:%M")     # noqa: E731
    try:
        out = NE.build(a["an"], times, price, I.TF[tf]["tfn"], daily_cnt=(b["an"].get("small") or {}).get("primary"),
                       daily_dates=b["dates"], tdate=tdate, tlabel=tlabel, parent_seg=parent,
                       closes=(a.get("hlc") or (None, None, None))[2])
    except Exception as e:     # noqa: BLE001
        log.exception(f"[wave] 多層浪名失敗 {tf}：{e}")
        return {"ok": False, "note": f"多層浪名計算失敗：{e}"}
    if out.get("ok") and a.get("piv") is not None:
        try:
            out["timeline"] = _nest_timeline(a, tf, b, tdate, tlabel)
        except Exception as e:     # noqa: BLE001
            log.warning(f"[wave] 浪名演變失敗 {tf}：{e}")
    return out


def _nest_timeline(a: dict, tf: int, b: dict, tdate, tlabel, n_days: int = 10) -> list:
    """B79 浪名演變：最近 n_days 天，每天最後一根分 K 當時（只用那時候以前的資料）系統怎麼數（她：注意貼文上下文的時間）"""
    import bisect
    times = a["times"]
    h, l, c = a["hlc"]
    days = [tdate(k) for k in range(len(times))]
    ends = [k for k in range(len(times)) if k == len(times) - 1 or days[k + 1] != days[k]][-n_days:]
    small = b["an"].get("small") or {}
    dpiv = small.get("pivots") or []
    ddates = [str(x)[:10] for x in b["dates"]]
    cache: dict = {}

    def daily_at(i):
        k = bisect.bisect_right(ddates, days[i].isoformat()) - 1      # 那天（含）以前最後一根日 K
        if k < 0:
            return None
        if k not in cache:
            conf, tent = E.state_at(dpiv, b["h"], b["l"], k)
            cache[k] = E.primary_alternate(E.count_waves(conf + ([tent] if tent else []), trend=_trend(b["c"], k)))[0]
        return cache[k]
    return NE.timeline(a["piv"], h, l, c, times, ends, I.TF[tf]["tfn"], daily_at, b["dates"], tdate, tlabel)


# ── B76 多週期一覽 ─────────────────────────────────────────────────────────
# 週期 → (waves 的鍵, key／levels 的鍵)。舊鍵：ultra＝60 分、short＝日 K、swing＝週 K（B75 名稱沿用，AI 圓桌與推播相容）
TF_KEYS = {"15m": ("intra15", "m15"), "30m": ("intra30", "m30"), "60m": ("intra", "ultra"), "1d": ("small", "short"), "1wk": ("mid", "swing")}
TF_LABEL = {"15m": "15 分", "30m": "30 分", "60m": "60 分", "1d": "日 K", "1wk": "週 K"}
TF_WIN = {"15m": I.TF[15]["win"], "30m": I.TF[30]["win"], "60m": I.TF[60]["win"], "1d": LV.SHORT_WIN, "1wk": LV.SWING_WIN}


def _ladder(waves: dict, key: dict, lv: dict) -> list:
    rows = []
    for tf, (wk, kk) in TF_KEYS.items():
        w, k, l_ = waves.get(wk) or {}, key.get(kk), lv.get(kk) or {}
        d = (k or {}).get("dir")
        if d not in (1, -1):
            tent = w.get("tentative")
            d = (1 if tent["t"] == "H" else -1) if tent else 0
        p = plain(w.get("primary"))
        s1 = (l_.get("support") or [None])[0]
        r1 = (l_.get("resistance") or [None])[0]
        rows.append({"tf": tf, "label": TF_LABEL[tf], "dir": d, "title": p["title"] if p else ("結構不清楚" if w else "資料不足"),
                     "key": None if not k else {x: k.get(x) for x in ("kind", "price", "side", "dist_pct", "broken")},
                     "s1": None if not s1 else {"price": s1["price"], "dist_pct": s1["dist_pct"]},
                     "r1": None if not r1 else {"price": r1["price"], "dist_pct": r1["dist_pct"]}})
    return rows


def _vol_live(sym: str) -> Optional[dict]:
    """加權盤中：今天 MI_5MINS（收完的＋進行中那根）；台指期 → None（bars5 的量本來就對）"""
    if sym != "TWII":
        return None
    m = VD.mi5_today()
    if not m:
        return None
    mp = dict(m["done"])
    if m.get("part"):
        mp[m["part"][0]] = m["part"][1]
    return {"map": mp, "cum": m["cum"], "s": m["s"]}


def _tx_after_hours(last_date: str, night_only: bool = False) -> Optional[dict]:
    """B86 台指期收盤後（週末、夜盤結束到下一個日盤前）：日 K 最後一天 13:45 之後存下來的 5 分 K（夜盤）＝下一個交易日的一部分
    （期交所把夜盤算進下一個交易日）→ 當成「進行中的那根日 K」，現價＝夜盤最後成交（以前週末現價停在日盤收盤，
    11/1 顯示 45,301，夜盤已經跌到 44,052、收 44,442，多層浪名的關卡用錯價）"""
    try:
        y, m, d = (int(x) for x in last_date[:10].split("-"))
        rows = [r for r in FD.load_bars5("TX", int(datetime(y, m, d, 13, 50, tzinfo=TW).timestamp())) if r[4] is not None]
    except Exception as e:     # noqa: BLE001
        log.info(f"[wave] 夜盤 5 分 K：{e}")
        return None
    nxt = (pd.Timestamp(last_date[:10]) + pd.offsets.BDay(1)).strftime("%Y-%m-%d")
    if night_only:                                          # 夜盤報酬：只要下一個交易日 08:45 開盤以前的
        y2, m2, d2 = (int(x) for x in nxt.split("-"))
        rows = [r for r in rows if r[0] < datetime(y2, m2, d2, 8, 45, tzinfo=TW).timestamp()]
    if not rows:
        return None
    return {"date": nxt, "o": rows[0][1], "h": max(r[2] for r in rows), "l": min(r[3] for r in rows), "c": rows[-1][4],
            "v": sum(r[5] or 0 for r in rows), "time": "夜盤收 " + FD.tw_dt(rows[-1][0] + 300).strftime("%H:%M"), "after_hours": True}


def compute(sym: str = "TWII", live: Optional[dict] = None, live_rows: Optional[list] = None, vol_live: Optional[dict] = None) -> dict:
    b = base(sym)
    if not b.get("ok"):
        return b
    st, dates, o, h, l, c, an = b["st"], b["dates"], b["o"], b["h"], b["l"], b["c"], b["an"]
    t = len(c) - 1
    last_date = str(dates[-1])
    now = D.tw_now()
    if sym == "TX" and not live:
        live = _tx_after_hours(last_date)
    use_live = bool(live and live.get("date") and live["date"] > last_date and live.get("c"))
    price = float(live["c"]) if use_live else float(c[-1])
    prev = float(c[-1]) if use_live else float(c[-2])
    # 轉折與數浪只用收完的 K 棒；盤中多接一根（只給均線、近期高低點、現價在哪一邊用）
    if use_live:
        lv_c = np.r_[c, price]
        lv_h = np.r_[h, max(price, live.get("h") or price)]
        lv_l = np.r_[l, min(price, live.get("l") or price)]
        lv_dates = np.append(dates, str(live["date"]))
    else:
        lv_c, lv_h, lv_l, lv_dates = c, h, l, dates
    lv = LV.build(lv_h, lv_l, lv_c, len(lv_c) - 1, an, b["atr"], dates=lv_dates, hold=st.get("hold") or {})
    fc = _forecast(b["feat"], price, st)
    waves = {deg: {**w, "maybe_pivot": maybe_pivot(an[deg], live if use_live else None, h, l, c, deg)}
             for deg, w in b["waves"].items()}
    bars = [{"time": str(dates[i]), "open": _f(o[i]), "high": _f(h[i]), "low": _f(l[i]), "close": _f(c[i])}
            for i in range(max(0, t - 299), t + 1)]
    if use_live:
        bars.append({"time": live["date"], "open": _f(live.get("o")), "high": _f(live.get("h")), "low": _f(live.get("l")),
                     "close": _f(price), "partial": True})
    mas = {}
    off = len(lv_c) - len(bars)
    for n in (20, 60, 240):
        s = pd.Series(lv_c).rolling(n).mean().values
        mas[str(n)] = [{"time": bar["time"], "value": _f(s[off + k])} for k, bar in enumerate(bars) if np.isfinite(s[off + k])]
    # 轉折點（日 K：短線＝小級、波段＝中級；轉折只用收完的 K 棒，現價用即時）
    key = {}
    for mode, deg in MODE_DEG.items():
        cands = KL.candidates(an[deg], h, l, c, t, b["atr"], price=price, k=3, look=KEY_LOOK[mode])
        key[mode] = _key_out(cands, mode, price, b["atr"], st)
    # 超短線（60 分 K）
    try:
        intra = _intraday(sym, b, price, lv_c, live_rows or [], st, (vol_live or {}).get("map"), live_ref=(live or {}).get("ref"))
    except Exception as e:     # noqa: BLE001
        log.exception(f"[wave] 分 K 失敗 {sym}：{e}")
        intra = {"ok": False, "note": f"分 K 計算失敗：{e}", "tf60": [], "tf30": [], "tf15": [],
                 "m30": {"ok": False, "note": f"分 K 計算失敗：{e}"}, "m15": {"ok": False, "note": f"分 K 計算失敗：{e}"}}
    if intra.get("ok"):
        waves["intra"] = intra["wave"]
        lv["ultra"] = intra["levels"]
        key["ultra"] = intra["key"]
    else:
        lv["ultra"] = {"support": [], "resistance": [], "note": [intra.get("note") or "60 分 K 資料不足"]}
        key["ultra"] = None
    m30 = intra.get("m30") or {}
    if m30.get("ok"):
        waves["intra30"] = m30["wave"]
        lv["m30"] = m30["levels"]
        key["m30"] = m30["key"]
    else:
        lv["m30"] = {"support": [], "resistance": [], "note": [m30.get("note") or "30 分 K 資料不足"]}
        key["m30"] = None
    m15 = intra.get("m15") or {}
    if m15.get("ok"):
        waves["intra15"] = m15["wave"]
        lv["m15"] = m15["levels"]
        key["m15"] = m15["key"]
    else:
        lv["m15"] = {"support": [], "resistance": [], "note": [m15.get("note") or "15 分 K 資料不足"]}
        key["m15"] = None
    # B80 成交量：日 K（加權＝FMTQIK 成交金額、台指期＝日盤＋夜盤口數）、週 K、分 K
    vols = _daily_vols(sym, b)
    part_v, est = None, None
    if use_live:
        if sym == "TWII" and vol_live and vol_live.get("cum"):
            part_v = vol_live["cum"] * _mi5_ratio()
            try:
                est = VO.day_estimate(part_v, _twii_fracs(now))
            except Exception as e:     # noqa: BLE001
                log.warning(f"[wave] 預估全天量失敗：{e}")
        elif sym == "TX":
            part_v = VO.vol_of(live.get("v"))
    for k, bar in enumerate(bars):
        i = t - 299 + k if t >= 299 else k
        if bar.get("partial"):
            bar["volume"] = _disp_v(sym, part_v)
        elif 0 <= i < len(vols):
            bar["volume"] = _disp_v(sym, vols[i])
    wvol = _weekly_vols(dates, vols)
    weekly_bars = [{**w, "volume": _disp_v(sym, wvol.get(_week(w["time"])))} for w in b["weekly"]]
    vol = dict(intra.get("vol") or {})
    vol["1d"] = _vol_daily(sym, b, an["small"], vols, price, "1d", 120, part_v, est)
    vol["1wk"] = _vol_daily(sym, b, an["mid"], vols, price, "1wk", 250)
    try:
        now_wk = _week(live["date"] if use_live else now.strftime("%Y-%m-%d"))
        wks = [_week(w["time"]) for w in b["weekly"]]
        cur_wk = None
        if wks and wks[-1] == now_wk:                    # 這週還沒走完：最後一根是進行中（含盤中今天）
            cur_wk = (wvol.get(wks[-1]) or 0.0) + (VO.vol_of(part_v) or 0.0)
            wks = wks[:-1]
        wk_list = [wvol.get(k) for k in wks]
        wrv = VO.rvol_plain(wk_list)
        if wk_list and vol["1wk"].get("ok"):
            vol["1wk"]["last"] = {"v": _disp_v(sym, wk_list[-1]), "rv": None if wrv[-1] is None else round(wrv[-1], 2),
                                  "label": VO.rv_label(wrv[-1]), "t": "上週" if cur_wk is not None else "這週"}
            vol["1wk"]["partial"] = None if not cur_wk else {"v": _disp_v(sym, cur_wk), "rv": None, "label": "這週到目前"}
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 週 K 量失敗：{e}")
    stale_reason = None
    if not use_live and FD.in_session(sym, now) and live is None:
        stale_reason = ("盤中即時加權抓不到" if sym == "TWII" else "台指期即時抓不到") + "，顯示最近收盤"
    if sym == "TWII" and now.weekday() < 5 and (now.hour, now.minute) >= (14, 30) and last_date < now.strftime("%Y-%m-%d"):
        stale_reason = f"今天收盤資料還沒進來（最新 {last_date}）"
    problems = D.problems(now)
    night = _night_info(b, now)
    sess = intra.get("sess") if sym == "TX" else None      # B111：台指期的漲跌比「這一盤該比的收盤」（夜盤比當天日盤收、日盤比前一天日盤收）
    if sess:
        prev = float(sess["cur"]["ref"])
        if use_live and live.get("after_hours") and sess["cur"]["kind"] == "day":      # 日盤收盤到夜盤開盤中間：最後一筆是日盤的
            live = {**live, "time": str(live.get("time") or "").replace("夜盤收", "日盤收")}
    snap = {
        "ok": True, "sym": sym, "name": SYM_NAME[sym], "generated": now.strftime("%Y-%m-%d %H:%M:%S"),
        "asof": {"date": last_date, "live": {"time": live.get("time"), "date": live["date"]} if use_live else None, "ts": int(time.time()),
                 "stale": stale_reason is not None, "stale_reason": stale_reason, "session": _session_label(sym, now)},
        "price": _f(price), "prev_close": _f(prev), "chg": _f(price - prev), "chg_pct": _pct(price, prev), "sess": sess,
        "atr": _f(b["atr"], 0), "trend240": b["trend"],
        "chart": {"bars": bars, "weekly": weekly_bars, "ma": mas, "i60": intra.get("tf60") or [], "i30": intra.get("tf30") or [],
                  "i15": intra.get("tf15") or []},
        "nest": intra.get("nest") or {},
        "v": 81,
        "intra": {"ok": bool(intra.get("ok")), "note": intra.get("note"), "atr": intra.get("atr"), "m": E.INTRA["m"],
                  "m30": {"ok": bool(m30.get("ok")), "note": m30.get("note"), "atr": m30.get("atr"), "m": E.INTRA30["m"]},
                  "m15": {"ok": bool(m15.get("ok")), "note": m15.get("note"), "atr": m15.get("atr"), "m": E.INTRA15["m"]}},
        "volume": vol, "vol_unit": VOL_UNIT[sym],
        "waves": waves, "levels": lv, "key": key, "forecast": fc,
        "chips": b["chips"], "global": b["global"], "context": b["context"], "research": b["research"],
        "fut_chips": _fut_chips_out(b["fchips"]), "margin": _margin_out(b["chips_df"], now),
        "sbl": _sbl_block(),
        "night": None if not night else {k: (_f(v * 100, 2) if k == "ret" else v) for k, v in night.items()},
        "open_ref": _open_ref(b, st, night),          # 夜盤 → 加權開盤參考（B76：台指期頁的操作建議也用）
        "composite": _composite(b, st, night),
        "problems": problems,
        "disclaimer": DISCLAIMER,
    }
    if sym == "TX":
        tw_px, tw_when = None, None
        if D.is_tw_session(now):
            lt = D.live_taiex()
            if lt and lt.get("c"):
                tw_px, tw_when = float(lt["c"]), f"加權盤中 {lt.get('time', '')}"
        if tw_px is None and b.get("twii_last"):
            tw_px, tw_when = b["twii_last"]["c"], f"加權 {b['twii_last']['date'][5:]} 收盤"
        if tw_px:
            snap["basis"] = {"pts": _f(price - tw_px, 0), "pct": _pct(price, tw_px), "twii": _f(tw_px), "when": tw_when,
                             "label": "正價差" if price > tw_px else "逆價差"}
    try:                                                   # B177 台指選擇權未平倉：最近結算合約的千口地板／天花板（加權、台指期都放）
        from . import optoi as OI
        ow = OI.walls(OI.load(), price)
        if ow:
            snap["optoi"] = ow
    except Exception as e:     # noqa: BLE001
        log.info(f"[wave] 選擇權未平倉：{e}")
    try:                                                   # B186 用戶 12/14「力道分析」（日 K 收完才判斷；回測 △）
        tw_ = b.get("tw")
        vv_ = tw_["v"].to_numpy(float) if tw_ is not None and "v" in tw_ else None
        snap["force"] = _force(dates, o, h, l, c, price, vv_ if vv_ is not None and len(vv_) == len(c) else None)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 力道分析失敗：{e}")
    if intra.get("_w3"):                                   # B283 各週期第幾浪：接上日 K，組成一張表
        try:
            from . import force as FO, wave3 as W3
            snap["wave3"] = W3.table({**intra["_w3"], "D": (W3.read(h, l, FO.pivots(h, l, c), price=price), lambda i: str(dates[i])[5:10].replace("-", "/"))}, price)
        except Exception as e:     # noqa: BLE001
            log.warning(f"[wave] 各週期第幾浪失敗：{e}")
    snap["scenario"] = _scenario(an, lv, price, fc)
    # B79 她的「日線定位」寫法（母尺、防守區、鐵律底線、威脅版本）
    snap["positioning"] = {tf: NE.positioning(waves.get(dg, {}).get("primary"), waves.get(dg, {}).get("alternate"), price, nm)
                           for tf, dg, nm in (("1d", "small", "日 K"), ("1wk", "mid", "週 K"))}
    # B86 她 11/1「50265 起的下跌三種日線定位」（週 K 轉折）＋60 分源頭三段式的 C＝A 等幅
    try:
        mp = (waves.get("mid") or {})
        hi_d = max((q for q in mp.get("pivots") or [] if q.get("t") == "H"), key=lambda q: q["p"], default=None)
        lows_d = [float(q["p"]) for q in ((waves.get("small") or {}).get("pivots") or []) + [(waves.get("small") or {}).get("tentative") or {}]
                  if q and q.get("t") == "L" and hi_d and str(q.get("date")) > str(hi_d.get("date"))]
        big = NE.big_picture(mp.get("pivots") or [], price, mp.get("primary"), low_after=min(lows_d) if lows_d else None)   # B105
        src3 = (((snap.get("nest") or {}).get("60m") or {}).get("source") or {}).get("three")
        if big and src3 and src3.get("targets"):
            t0 = src3["targets"][0]
            big["scenarios"][0]["levels"].insert(0, {"label": f"60 分三段式 C＝A 等幅（{src3['segs'][0]['from']:,.0f}→{src3['segs'][0]['to']:,.0f}）",
                                                     "price": t0["price"], "hit": bool(price <= t0["price"])})
        snap["big"] = big
        try:
            _pulses_mid(snap, big, price)
        except Exception as e:     # noqa: BLE001
            log.warning(f"[wave] 三種細微脈動的日線中線支撐失敗：{e}")
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 三種日線定位失敗：{e}")
        snap["big"] = None
    try:                                                   # B93 她 11/4：日線＋60 分兩道關卡、大中小
        _tiers(snap, waves, lv_c, price, (intra.get("_tf") or {}).get("60m_long") or (intra.get("_tf") or {}).get("60m"))
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 兩道關卡失敗：{e}")
    if sym == "TX":
        try:                                               # B132 推演引擎（只看轉折）：跟她的樣板並排對照
            snap["engine"] = _engine(snap, lv_h, lv_l, lv_c, [str(x) for x in lv_dates], price)
        except Exception as e:     # noqa: BLE001
            log.warning(f"[wave] 推演引擎失敗：{e}")
    try:                                                   # B192 最上面五塊：位階、她怎麼看、系統怎麼看、怎麼做（系統只看日 K＋60 分轉折自己算）
        import stock_wave as SW
        from . import brief as BR
        if sym == "TX":
            her = SW.her_brief(price, (snap.get("chart") or {}).get("i60") or [])
        else:
            her = {"none": True, "t": "她只寫台指期——切到「台指期」看她怎麼看"}
        w60 = waves.get("intra") or {}
        p60 = [{"p": float(q["p"]), "t": q["t"]} for q in w60.get("pivots") or []]
        if w60.get("tentative"):
            p60.append({"p": float(w60["tentative"]["p"]), "t": w60["tentative"]["t"]})
        w15 = waves.get("intra15") or {}                           # B198 15 分轉折：找近的進場（風報比 1:3）
        p15 = [{"p": float(q["p"]), "t": q["t"]} for q in w15.get("pivots") or []]
        if w15.get("tentative"):
            p15.append({"p": float(w15["tentative"]["p"]), "t": w15["tentative"]["t"]})
        snap["brief"] = BR.build(lv_h, lv_l, lv_c, price, p60, her, p15)
        if sym == "TX" and snap["brief"]:
            try:                                                   # B274 盤面判讀（失敗不影響上面幾塊）
                from . import tells as TL
                ch_ = snap.get("chart") or {}
                snap["brief"]["tells"] = TL.read(w60.get("pivots") or [], w60.get("tentative"), ch_.get("i15") or [], ch_.get("i30") or [], price, _basis_chg(snap), ch_.get("bars") or [])
            except Exception as e:     # noqa: BLE001
                log.warning(f"[wave] 盤面判讀：{e}")
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 最上面五塊失敗：{e}")
    # B80 價位梯＋如果…就…＋三條路（每個週期一份）
    vres = _vol_research(st)
    snap["research"] = {**(snap.get("research") or {}), "volume": vres}
    lm = {}
    snap["ladder"] = _ladder(waves, key, lv)
    ldir = {r["tf"]: r.get("dir") or 0 for r in snap["ladder"]}
    # B81：週 K 的母尺跟日 K 同一段 → 週 K 不再重複放母尺那組（PLAN-B81 §7.2）
    same_pos = LM.same_ruler(snap["positioning"].get("1wk"), snap["positioning"].get("1d"))
    sres = st.get("setups") or {}
    for tf, (wk, lk) in TF_KEYS.items():
        try:
            intra_tf = tf in ("15m", "30m", "60m")
            nz = (snap["nest"].get(tf) or {}) if intra_tf else None
            vx = vol.get(tf) or {}
            leg = vx.get("leg") or {}
            ld = (nz.get("cur_dir") if nz and nz.get("ok") else None) or leg.get("dir") or 0
            a_tf = ((intra.get("_tf") or {}).get(tf) or {}) if intra_tf else None
            hlc = (a_tf.get("hlc") if a_tf and a_tf.get("ok") else None) if intra_tf else (h, l, c)
            w = waves.get(wk) or {}
            pos = None if intra_tf or (tf == "1wk" and same_pos) else snap["positioning"].get(tf)
            lm[tf] = LM.build({"price": price, "win": TF_WIN[tf], "levels": lv.get(lk) or {}, "key": key.get(lk),
                               "nest": nz, "wave": {"primary": w.get("primary"), "alternate": w.get("alternate")},
                               "positioning": pos, "zones": vx.get("zones") or [],
                               "leg_dir": ld, "vol_ok": bool((vres.get("V1") or {}).get("pass_d2" if intra_tf else "pass_d1")), "hlc": hlc})
            if tf == "1wk" and same_pos:
                lm[tf]["mother_note"] = "母尺跟日 K 同一段（防守區、鐵律底線看日 K）"
            # B81 試單地圖：ATR＝該週期（週 K 用日 K 的 ATR，跟回測一樣）；順逆勢看週期按鈕的方向
            atr_tf = (a_tf.get("atr") if a_tf and a_tf.get("ok") else None) if intra_tf else b["atr"]
            tfc = _setup_tfc(tf, sres)
            res = {sid: {tr: {**r, "tfc": tfc} for tr, r in (x or {}).items()} for sid, x in (sres.get(tfc) or {}).items()
                   if sid in ("L", "S", "B")}
            su = LM.setups(lm[tf].get("items") or [], price, atr_tf, ldir.get(tf, 0), sym, res)
            lm[tf]["setups"] = su
            if not isinstance(lm[tf].get("top3"), dict):          # 審查 Groq F1：停損格一定寫回快照
                lm[tf]["top3"] = {}
            top = lm[tf]["top3"]
            mid = su.get("main")
            lst = su.get("list") or []
            mx = next((x for x in lst if x["id"] == mid), None)
            if mx is not None and sym == "TWII" and mx["id"] == "S":    # 加權的減碼區不是交易 → 停損格改用多單那筆
                mx = next((x for x in lst if x["id"] != "S" and x["rr"] is not None and x["rr"] >= LM.SETUP_MIN_RR), None)
            if top.get("stop") is None and mx is not None:    # 停損格不空白：用主要試單的停損（她的多空線）
                top["stop"] = {"price": mx["stop"], "dist_pct": round((mx["stop"] / price - 1) * 100, 2) if price else None,
                               "name": "多空線", "act": f"{mx['title']}的停損（{'跌破' if mx['side'] == 1 else '漲過'}就出場）"}
                top["stop_src"] = "setup"
        except Exception as e:     # noqa: BLE001
            log.exception(f"[wave] 價位梯失敗 {sym} {tf}：{e}")
            lm[tf] = {"ok": False, "note": f"價位梯計算失敗：{e}"}
    snap["levelmap"] = lm
    snap["ladder_text"] = AD.ladder_summary(snap["ladder"])
    snap["advice"] = AD.build(snap)
    abt = st.get("advice_bt") or {}
    if snap["advice"].get("ok") and abt.get("text") and isinstance(snap["advice"].get("range"), dict):   # B81 R-A：方向一致調持股的回測結果照實標
        snap["advice"]["range"]["why"] = list(snap["advice"]["range"].get("why") or []) + [abt["text"]]
        snap["advice"]["range"]["bt"] = "✅" if abt.get("pass_S0") else "△"
    kind = ("live" if use_live else "close") if sym == "TWII" else f"TX:{'live' if use_live else 'close'}"
    try:
        with D.db() as conn:
            conn.execute("INSERT INTO wave_snapshot(day,kind,created_at,json) VALUES(?,?,?,?) "
                         "ON CONFLICT(day,kind) DO UPDATE SET created_at=excluded.created_at, json=excluded.json",
                         (live["date"] if use_live else last_date, kind, snap["generated"], json.dumps(snap, ensure_ascii=False)))
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 存快照失敗：{e}")
    return snap


def last_good(sym: str = "TWII") -> Optional[dict]:
    kinds = ("close", "live") if sym == "TWII" else ("TX:close", "TX:live")
    try:
        with D.db() as conn:
            r = conn.execute("SELECT json FROM wave_snapshot WHERE kind IN (?,?) ORDER BY day DESC, created_at DESC LIMIT 1",
                             kinds).fetchone()
        return json.loads(r["json"]) if r else None
    except Exception:     # noqa: BLE001
        return None


def _live_day(sym: str) -> Optional[dict]:
    if sym == "TWII":
        return D.live_taiex()
    x = FD.live_tx_day()
    if not x:
        return None
    ref = None
    try:                                                   # B113：報價帶的漲跌基準（＝結算價）；夜盤時順便把當天日盤的結算價存起來
        q = FD.fresh_quote("TX")
        ref = (q or {}).get("ref")
        now = D.tw_now()
        if ref and now.hour >= 15:                         # 夜盤（當天 15:00 以後）：基準＝今天日盤的結算價
            FD.save_settles({now.strftime("%Y-%m-%d"): ref}, "CNYES_Q")
    except Exception as e:     # noqa: BLE001
        log.info(f"[wave] 報價基準抓不到：{e}")
    return {"date": x["date"], "o": x["o"], "h": x["h"], "l": x["l"], "c": x["c"], "v": x.get("v"), "time": D.tw_now().strftime("%H:%M:%S"),
            "ref": ref}


def snapshot(force: bool = False, sym: str = "TWII") -> dict:
    """盤中（依商品：加權 09:00～13:35、台指期日盤＋夜盤）超過 2 分鐘用即時價重算；盤後資料日期沒變就用快取。
    算失敗 → 上一次成功的快照（標過期）"""
    if sym not in SYMS:
        raise ValueError(sym)
    session = FD.in_session(sym)
    cc = _cache[sym]
    with _locks[sym]:
        now = time.time()
        if not force and cc["data"] is not None:
            if session and now - cc["t"] < INTRADAY_TTL:
                return cc["data"]
            if not session and cc.get("session") is False and now - cc["t"] < 600:
                return cc["data"]
        try:
            live = _live_day(sym) if session else None
            rows = FD.live_bars(sym) if session else []
            vl = _vol_live(sym) if session else None
            snap = compute(sym, live, rows, vol_live=vl)
        except Exception as e:     # noqa: BLE001
            log.exception(f"[wave] 計算失敗 {sym}：{e}")
            snap = last_good(sym) or {"ok": False, "error": f"計算失敗：{e}"}
            if snap.get("ok"):
                snap = {**snap, "asof": {**(snap.get("asof") or {}), "stale": True, "stale_reason": "這次計算失敗，顯示上一次成功的結果"}}
        if snap.get("ok"):
            cc.update(t=now, data=snap, session=session)
        return snap


_quote_cache: dict = {}
QUOTE_TTL = 10


def quote(sym: str) -> dict:
    """B108 只回即時價（鉅亨報價，10 秒快取）：前端盤中每 15 秒更新價格和時間，不用重算整份快照。
    回 {ok, sym, price, time（成交時間 HH:MM:SS）, session, label}；休市或抓不到 → ok=False"""
    if sym not in SYMS:
        raise ValueError(sym)
    now = time.time()
    cc = _quote_cache.get(sym)
    if cc and now - cc[0] < QUOTE_TTL:
        return cc[1]
    tnow = D.tw_now()
    session = FD.in_session(sym, tnow)
    out = {"ok": False, "sym": sym, "session": session, "label": _session_label(sym, tnow)}
    if session:
        try:
            q = FD.fresh_quote(sym)                                     # B155：鉅亨報價卡住 → 改用證交所 MIS／5 分 K
            if q and q.get("price"):
                ts = int(q.get("ts") or 0)
                t = FD.tw_dt(min(ts, now)) if ts else tnow                 # B155：不再把舊時間換成伺服器時間（以前卡住也顯示「10 秒前」）
                out.update(ok=True, price=float(q["price"]), time=t.strftime("%H:%M:%S"), ts=int(t.timestamp()), ref=q.get("ref"),
                           src=q.get("src"), stale=now - t.timestamp() > FD.QUOTE_STALE)
        except Exception as e:     # noqa: BLE001
            out["error"] = str(e)[:120]
    _quote_cache[sym] = (now, out)
    return out


def fill_twii_today() -> int:
    """加權今天 5 分 K 不完整（< 54 根）→ Yahoo 補（PLAN §3.4，審查 R3 G-F1）"""
    now = D.tw_now()
    if now.weekday() >= 5 or (now.hour, now.minute) < (13, 35):
        return 0
    s = FD.day_start("TWII", now.strftime("%Y-%m-%d"))
    if FD.count_bars5("TWII", s, s + 270 * 60) >= FD.DAY_MIN_BARS["TWII"]:
        return 0
    return FD.backfill_twii_yahoo()


def refresh_all(chips: bool = True) -> dict:
    """排程／按鈕：重抓資料＋重算（加權、台指期都算）"""
    D.init_db()
    D.ensure_history(background=False)
    D.update_indices()
    FD.update_fut_daily()
    FD.live_bars("TX")
    FD.live_bars("TWII")
    if chips:
        D.update_chips()
        D.update_credit_keep()                              # B115：全市場整戶擔保維持率、追繳／處分
        D.update_sbl()                                      # B128：借券賣出餘額（逐檔，一次最多補 15 天）
        FD.update_fut_chips()
        FD.backfill_taifex(max_files=5)
        fill_twii_today()
    snapshot(force=True, sym="TX")
    return snapshot(force=True)


def panel_snapshot() -> dict:
    """AI 圓桌用：加權快照＋台指期快照（PLAN-B75 §8）"""
    s = snapshot()
    if not s.get("ok"):
        return s
    try:
        tx = snapshot(sym="TX")
    except Exception as e:     # noqa: BLE001
        log.warning(f"[wave] 圓桌台指期快照失敗：{e}")
        tx = None
    return {**s, "tx": tx if tx and tx.get("ok") else None}
