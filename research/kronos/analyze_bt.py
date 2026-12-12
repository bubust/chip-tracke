"""B184 Kronos 台指期回測分析（本機跑，讀 results/bt_preds_*.csv）→ REPORT-bt.md、results/bt_summary.json。規則見 PLAN-bt.md"""
from __future__ import annotations

import glob
import json
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
COST, N_RAND, N_BOOT, OOS = 0.0002, 5, 2000, "2025-09-01"
RNG = np.random.default_rng(20261212)
TESTS = [("L5", 5, 1, lambda u: u >= 0.70), ("S5", 5, -1, lambda u: u <= 0.30), ("L10", 10, 1, lambda u: u >= 0.70), ("S10", 10, -1, lambda u: u <= 0.30)]


def boot(real, plac, mr, mp):                                       # 同 research/b94/run60.py：月份 block bootstrap
    real, plac = np.asarray(real), np.asarray(plac)
    if len(real) < 10 or len(plac) < 10:
        return None
    ug = np.unique(np.r_[mr, mp])
    ir = {g: np.where(mr == g)[0] for g in ug}
    ip = {g: np.where(mp == g)[0] for g in ug}
    vals = []
    for _ in range(N_BOOT):
        pk = RNG.choice(ug, size=len(ug), replace=True)
        a = np.concatenate([ir[g] for g in pk])
        b = np.concatenate([ip[g] for g in pk])
        if len(a) and len(b):
            vals.append(real[a].mean() - plac[b].mean())
    vals = np.array(vals)
    lo, hi = np.quantile(vals, [0.025, 0.975])
    return {"est": float(real.mean() - plac.mean()), "lo": float(lo), "hi": float(hi),
            "p": float(max(2 * min((vals <= 0).mean(), (vals >= 0).mean()), 1 / N_BOOT))}


def bh(pv):
    ks = [k for k, v in pv.items() if v is not None]
    ps = np.array([pv[k] for k in ks])
    if not len(ps):
        return {}
    order = np.argsort(ps)
    q, prev, m = np.empty(len(ps)), 1.0, len(ps)
    for rank, i in reversed(list(enumerate(order, 1))):
        prev = min(prev, ps[i] * m / rank)
        q[i] = prev
    return {k: float(q[j]) for j, k in enumerate(ks)}


def load() -> pd.DataFrame:
    fs = sorted(glob.glob(os.path.join(RES, "bt_preds_*.csv")))
    d = pd.concat([pd.read_csv(f, dtype={"contract": str}) for f in fs], ignore_index=True)
    return d.drop_duplicates("date").sort_values("date").reset_index(drop=True)


def trades(d: pd.DataFrame, h: int, side: int, cond) -> pd.DataFrame:
    """一次只抱一筆：第 i 天收盤看訊號 → i+1 開盤進、i+h 收盤出；出場那天收盤後才看下一筆"""
    out, i, n = [], 0, len(d)
    while i < n:
        r = d.iloc[i]
        if cond(r[f"up_{h}"]) and pd.notna(r.o1) and pd.notna(r[f"c_{h}"]):
            ent, ex = r.o1, r[f"c_{h}"]
            out.append({"date": r.date, "year": r.date[:4], "month": r.date[:7], "pts": side * (ex - ent),
                        "ret": side * (ex - ent) / ent - COST, "roll": int(r[f"roll_{h}"])})
            i += h
        else:
            i += 1
    return pd.DataFrame(out)


def rand_ctrl(d: pd.DataFrame, tr: pd.DataFrame, h: int, side: int) -> pd.DataFrame:
    """每筆真交易配 5 筆：同一年隨機挑一天、同方向、同樣 t+1 開盤進、t+h 收盤出"""
    ok = d[d.o1.notna() & d[f"c_{h}"].notna()]
    by_year = {y: g for y, g in ok.groupby(ok.date.str[:4])}
    out = []
    for y in tr.year:
        g = by_year[y]
        for j in RNG.integers(0, len(g), N_RAND):
            r = g.iloc[j]
            out.append({"month": r.date[:7], "ret": side * (r[f"c_{h}"] - r.o1) / r.o1 - COST})
    return pd.DataFrame(out)


def summ(tr: pd.DataFrame) -> dict:
    if not len(tr):
        return {"n": 0}
    cum = tr.pts.cumsum()
    return {"n": int(len(tr)), "win": float((tr.ret > 0).mean()), "avg_ret": float(tr.ret.mean()), "avg_pts": float(tr.pts.mean()),
            "sum_pts": float(tr.pts.sum()), "mdd_pts": float((cum.cummax().clip(lower=0) - cum).max()), "rolls": int(tr.roll.sum())}


def verdict(s, b, q):
    if not b or s["n"] < 15:
        return "△"
    if b["est"] > 0 and b["lo"] > 0 and q is not None and q < 0.05 and s["avg_ret"] > 0:
        return "✅"
    return "✗" if b["hi"] < 0 else "△"


def calib(d: pd.DataFrame) -> dict:
    c0 = d.c0.to_numpy(float)
    out = {}
    for h in (1, 5, 10):
        lo_n, hi_n = np.full(len(d), np.nan), np.full(len(d), np.nan)
        for i in range(400, len(d)):                                 # 簡單範圍：過去 400 天的 h 日報酬 p10／p90（只用當時看得到的）
            past = c0[i - 400 + h:i + 1] / c0[i - 400:i + 1 - h] - 1
            q10, q90 = np.quantile(past, [0.1, 0.9])
            lo_n[i], hi_n[i] = c0[i] * (1 + q10), c0[i] * (1 + q90)
        y = d[f"c_{h}"].to_numpy(float)
        for per, m in (("oos", d.date >= OOS), ("ref", d.date < OOS)):
            k = m.to_numpy() & ~np.isnan(y)
            kn = k & ~np.isnan(lo_n)
            out[f"{per}_{h}"] = {
                "n": int(k.sum()),
                "kronos_cover": float(((d.loc[k, f"p10_{h}"] <= y[k]) & (y[k] <= d.loc[k, f"p90_{h}"])).mean()) if k.any() else None,
                "kronos_width": float((d.loc[k, f"p90_{h}"] - d.loc[k, f"p10_{h}"]).mean()) if k.any() else None,
                "naive_cover": float(((lo_n[kn] <= y[kn]) & (y[kn] <= hi_n[kn])).mean()) if kn.any() else None,
                "naive_width": float((hi_n[kn] - lo_n[kn]).mean()) if kn.any() else None,
                "dir_hit": float((np.sign(d.loc[k, f"p50_{h}"] - c0[k]) == np.sign(y[k] - c0[k])).mean()) if k.any() else None,
                "always_up": float((y[k] > c0[k]).mean()) if k.any() else None,
                "avg_up": float(d.loc[k, f"up_{h}"].mean()) if k.any() else None}
    return out


def dip(d: pd.DataFrame) -> dict:
    prev = d.c0 / d.c0.shift(1) - 1
    out = {}
    for per, m in (("oos", d.date >= OOS), ("ref", d.date < OOS)):
        k = m & (prev <= -0.02) & d.c_5.notna()
        a = m & d.c_5.notna()
        out[per] = {"n": int(k.sum()), "avg_up5": float(d.loc[k, "up_5"].mean()) if k.any() else None,
                    "real_up5": float((d.loc[k, "c_5"] > d.loc[k, "c0"]).mean()) if k.any() else None,
                    "all_avg_up5": float(d.loc[a, "up_5"].mean()) if a.any() else None,
                    "all_real_up5": float((d.loc[a, "c_5"] > d.loc[a, "c0"]).mean()) if a.any() else None}
    return out


def zdiag(d: pd.DataFrame) -> list:
    """補充（看到結果才加的，不判 ✅）：現價在最近 400 天裡多高（z＝(現價−400 天平均)÷400 天標準差）
    跟 Kronos 5 天預測的關係。只用回測檔裡的收盤，前 399 天算不出來。"""
    c = d.c0
    z = (c - c.rolling(400).mean()) / c.rolling(400).std()
    out = []
    for lo, hi, lab in ((-99, 0, "低於平均"), (0, 1, "0～1"), (1, 1.5, "1～1.5"), (1.5, 2, "1.5～2"), (2, 2.5, "2～2.5"), (2.5, 99, "2.5 以上")):
        k = (z >= lo) & (z < hi) & d.c_5.notna()
        if not k.any():
            continue
        x = d[k]
        out.append({"z": lab, "n": int(k.sum()), "avg_up5": float(x.up_5.mean()), "p50_chg5": float((x.p50_5 / x.c0 - 1).mean()),
                    "real_up5": float((x.c_5 > x.c0).mean()), "real_chg5": float((x.c_5 / x.c0 - 1).mean()),
                    "cover5": float(((x.c_5 >= x.p10_5) & (x.c_5 <= x.p90_5)).mean())})
    return out


def main():
    d = load()
    res = {"data": {"first": d.date.iloc[0], "last": d.date.iloc[-1], "days": int(len(d)), "oos_from": OOS}, "tests": {}}
    for per, m in (("oos", d.date >= OOS), ("ref", d.date < OOS)):
        dd = d[m].reset_index(drop=True)
        pv, tmp = {}, {}
        for name, h, side, cond in TESTS:
            tr = trades(dd, h, side, cond)
            s = summ(tr)
            b = None
            if len(tr):
                rc = rand_ctrl(dd, tr, h, side)
                s["rand_ret"] = float(rc.ret.mean())
                b = boot(tr.ret.to_numpy(), rc.ret.to_numpy(), tr.month.to_numpy(), rc.month.to_numpy())
            tmp[name] = (s, b)
            pv[name] = b["p"] if b else None
            if per == "ref" and len(tr):
                s["by_year"] = {y: {"n": int(len(g)), "avg_ret": float(g.ret.mean())} for y, g in tr.groupby("year")}
        qs = bh(pv)
        for name, (s, b) in tmp.items():
            q = qs.get(name)
            res["tests"][f"{per}_{name}"] = {**s, "boot": b, "q": q, "verdict": verdict(s, b, q) if per == "oos" else "參考（可能偷看）"}
    res["calib"] = calib(d)
    res["dip"] = dip(d)
    res["zdiag"] = zdiag(d)
    res["zdiag_from"] = d.date.iloc[399] if len(d) >= 400 else None
    json.dump(res, open(os.path.join(RES, "bt_summary.json"), "w"), ensure_ascii=False, indent=1)
    report(res)


def pct(x, nd=2):
    return "—" if x is None else f"{x * 100:+.{nd}f}%"


def report(res):
    L = [f"# Kronos 台指期回測報告（B184，程式產生）", "",
         f"資料：台指期近月連續日 K，預測日 {res['data']['first']}～{res['data']['last']}（{res['data']['days']} 天）。"
         f"主要＝樣本外 {OOS} 起；之前標「可能偷看」只當參考。規則見 PLAN-bt.md。", "",
         "換月那天近月換次月有價差跳動（通常幾十點），照 PLAN 不調整：抱單跨換月時進出場價分屬不同月份合約。", "",
         "## 主要檢定：照 Kronos 的上漲比例進場 vs 同一年隨便挑一天（扣來回 0.02%）", "",
         "| 期間 | 做法 | 筆數 | 勝率 | 每筆平均 | 每筆點數 | 總點數 | 最大回落（點） | 隨便挑日子 | 差（95% 區間） | q | 判定 |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    nm = {"L5": "上漲比例≥70% 做多抱 5 天", "S5": "上漲比例≤30% 做空抱 5 天", "L10": "上漲比例≥70% 做多抱 10 天", "S10": "上漲比例≤30% 做空抱 10 天"}
    for per in ("oos", "ref"):
        for k in nm:
            s = res["tests"][f"{per}_{k}"]
            if not s.get("n"):
                L.append(f"| {'樣本外' if per == 'oos' else '參考'} | {nm[k]} | 0 | | | | | | | | | △ |")
                continue
            b = s.get("boot")
            ci = f"{pct(b['est'])}（{pct(b['lo'])}～{pct(b['hi'])}）" if b else "筆數太少"
            L.append(f"| {'樣本外' if per == 'oos' else '參考'} | {nm[k]} | {s['n']} | {s['win']:.0%} | {pct(s['avg_ret'])} | {s['avg_pts']:+,.0f} | {s['sum_pts']:+,.0f} "
                     f"| {s['mdd_pts']:,.0f} | {pct(s.get('rand_ret'))} | {ci} | {'' if s['q'] is None else f'{s[chr(113)]:.3f}'} | {s['verdict']} |")
    L += ["", "## 範圍準不準：實際收盤落在 p10～p90 的比例（應該 80%）", "",
          "| 期間 | 第幾天 | 天數 | Kronos 涵蓋 | Kronos 平均寬（點） | 簡單範圍涵蓋 | 簡單範圍寬（點） | p50 方向命中 | 永遠猜漲命中 | 平均上漲比例 |", "|---|---|---|---|---|---|---|---|---|---|"]
    for per in ("oos", "ref"):
        for h in (1, 5, 10):
            c = res["calib"][f"{per}_{h}"]
            f = lambda x: "—" if x is None else f"{x:.0%}"                    # noqa: E731
            w = lambda x: "—" if x is None else f"{x:,.0f}"                   # noqa: E731
            L.append(f"| {'樣本外' if per == 'oos' else '參考'} | {h} | {c['n']} | {f(c['kronos_cover'])} | {w(c['kronos_width'])} | {f(c['naive_cover'])} | {w(c['naive_width'])} "
                     f"| {f(c['dir_hit'])} | {f(c['always_up'])} | {f(c['avg_up'])} |")
    L += ["", "## 跌深就猜彈？（非主要）前一天跌 ≥ 2% 的日子", "", "| 期間 | 天數 | 平均上漲比例（5 天） | 實際 5 天後收高 | 全部日子：平均上漲比例 | 全部日子：實際收高 |", "|---|---|---|---|---|---|"]
    for per in ("oos", "ref"):
        x = res["dip"][per]
        f = lambda v: "—" if v is None else f"{v:.0%}"                          # noqa: E731
        L.append(f"| {'樣本外' if per == 'oos' else '參考'} | {x['n']} | {f(x['avg_up5'])} | {f(x['real_up5'])} | {f(x['all_avg_up5'])} | {f(x['all_real_up5'])} |")
    if res.get("zdiag"):
        L += ["", "## 補充（看到結果才加的，不判 ✅）：現價離 400 天平均多遠 vs Kronos 5 天預測", "",
              f"z＝(現價 − 最近 400 天平均) ÷ 最近 400 天標準差；Kronos 每次只看這 400 根，先把它們標準化再預測。樣本外＋參考期一起算，但要先有 400 天預測紀錄才算得出 z，所以從 {res['zdiag_from']} 起。", "",
              "| z | 天數 | Kronos 平均上漲比例 | Kronos 中位數 5 天漲跌 | 實際 5 天後收高 | 實際 5 天平均漲跌 | 實際落在八成範圍 |", "|---|---|---|---|---|---|---|"]
        for r in res["zdiag"]:
            L.append(f"| {r['z']} | {r['n']} | {r['avg_up5']:.0%} | {pct(r['p50_chg5'], 1)} | {r['real_up5']:.0%} | {pct(r['real_chg5'], 1)} | {r['cover5']:.0%} |")
    by = res["tests"]["ref_L5"].get("by_year") or {}
    if by:
        L += ["", "## 參考期每年（L5 做多抱 5 天）", "", "| 年 | 筆數 | 每筆平均 |", "|---|---|---|"] + [f"| {y} | {v['n']} | {pct(v['avg_ret'])} |" for y, v in by.items()]
    open(os.path.join(HERE, "REPORT-bt.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
