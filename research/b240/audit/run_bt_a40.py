"""B240 審計：抽 6 個代表策略，用獨立模擬器（sim_a40.py）重算，跟 b82 樣本外數字對帳。
訊號來源：chip-tracker-b81/research/b82/data/sig_all.csv.gz（＝b81 時的網站 screen 函式；現行 S1、S5 已改，見 strategies.md）。
股票池兩種：all＝全部買得到的股票；b82pool＝b82 回測用的流動＋無缺口股票（best/engine.py）。
輸出：bt_summary_a40.csv、bt_fixed_a40.csv、bt_month_a40.csv"""
import numpy as np
import pandas as pd
import sim_a40 as SM

SIG = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-tracker-b81/research/b82/data/sig_all.csv.gz"
AUD = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240/research/b240/audit/"
STRATS = ["S_BIAS", "S_BREAKBOTTOM", "S10", "S2", "S_FBD", "S1"]
OOS0, OOS1 = "20240701", "20261021"
HOLDS = [5, 10, 20, 60]

P = SM.Panel()
POOL = SM.b82_pool(P)
sig = pd.read_csv(SIG, dtype={"stock_id": str, "date": str})
sidx = {s: i for i, s in enumerate(P.sids)}
didx = {d: i for i, d in enumerate(P.dates)}
sig = sig[sig.date.isin(didx) & sig.stock_id.isin(sidx)].copy()
sig["t"] = sig.date.map(didx)
sig["s"] = sig.stock_id.map(sidx)


def stats(df):
    if len(df) == 0:
        return dict(n=0)
    r = df["ret"].to_numpy()
    return dict(n=len(r), win=round((r > 0).mean() * 100, 1), mean=round(r.mean() * 100, 2), median=round(np.median(r) * 100, 2))


rng = np.random.default_rng(240)
summary, fixed_rows, month_rows = [], [], []
R_all = {H: SM.fixed_hold(P, H) for H in HOLDS}
for pool_name, pool_on in (("all", False), ("b82pool", True)):
    # 同日全體股票池平均：all＝當天買得到的全部；b82pool＝前一天（訊號日）符合股票池的
    M = {}
    for H in HOLDS:
        R = R_all[H].copy()
        if pool_on:
            mask = np.zeros_like(POOL)
            mask[1:] = POOL[:-1]          # 訊號日 t＝e−1
            R = np.where(mask, R, np.nan)
        M[H] = np.nanmean(R, axis=1)
        R_all[(H, pool_name)] = R
    for name in STRATS:
        g = sig[sig.strategy == name].copy()
        if pool_on:
            g = g[POOL[g.t.to_numpy(), g.s.to_numpy()]].copy()
        t_arr, s_arr = g.t.to_numpy(), g.s.to_numpy()
        for mode in ("adj", "raw"):
            tr = SM.simulate(P, t_arr, s_arr, mode=mode)
            tr["sdate"] = P.dates[tr.t.to_numpy()]
            for part, sub in (("全期", tr), ("樣本內", tr[tr.sdate < OOS0]), ("樣本外", tr[(tr.sdate >= OOS0) & (tr.sdate <= OOS1)])):
                summary.append(dict(pool=pool_name, strategy=name, mode=mode, part=part, **stats(sub),
                                    stop_pct=round((sub.why == 2).mean() * 100, 1) if len(sub) else None,
                                    tp_pct=round((sub.why == 1).mean() * 100, 1) if len(sub) else None,
                                    cap_pct=round((sub.why == 3).mean() * 100, 1) if len(sub) else None))
            if mode == "adj":
                tr_adj = tr
        # 隨便挑：每個訊號同一天隨機抽 5 檔（股票池內、買得到的）用同樣規則
        tt, ss = [], []
        for t in t_arr:
            e = t + 1
            if e >= P.T:
                continue
            cand = np.nonzero(P.buyable[e] & (POOL[t] if pool_on else True))[0]
            if len(cand) == 0:
                continue
            pick = rng.choice(cand, size=min(5, len(cand)), replace=False)
            tt += [t] * len(pick); ss += list(pick)
        rnd = SM.simulate(P, np.array(tt, dtype=np.int64), np.array(ss, dtype=np.int64), mode="adj")
        rnd["sdate"] = P.dates[rnd.t.to_numpy()]
        for part, sub in (("全期", rnd), ("樣本外", rnd[(rnd.sdate >= OOS0) & (rnd.sdate <= OOS1)])):
            summary.append(dict(pool=pool_name, strategy=name, mode="random5", part=part, **stats(sub)))
        # 固定天數：買 t+1 開盤、賣 t+1+H 開盤；超額＝減去同一天全體（同股票池）平均
        for H in HOLDS:
            e = t_arr + 1
            ok = e + H < P.T
            e2, s2 = e[ok], s_arr[ok]
            d2 = P.dates[t_arr[ok]]
            r = R_all[H][e2, s2] if not pool_on else R_all[(H, pool_name)][e2, s2]
            exc = r - M[H][e2]
            dd = pd.DataFrame({"date": d2, "ret": r, "exc": exc})
            dd = dd[np.isfinite(dd.ret) & np.isfinite(dd.exc)]
            dd["ym"] = dd.date.str[:6]
            for part, sub in (("全期", dd), ("樣本內", dd[dd.date < OOS0]), ("樣本外", dd[(dd.date >= OOS0) & (dd.date <= OOS1)])):
                if len(sub) == 0:
                    continue
                per_day = sub.groupby("date").exc.mean()
                fixed_rows.append(dict(pool=pool_name, strategy=name, H=H, part=part, n=len(sub), win=round((sub.ret > 0).mean() * 100, 1),
                                       mean_ret=round(sub.ret.mean() * 100, 2), mean_exc=round(sub.exc.mean() * 100, 2),
                                       per_day_exc=round(per_day.mean() * 100, 2), days=len(per_day),
                                       exc_excl_202504=round(sub[sub.ym != "202504"].exc.mean() * 100, 2)))
            mm = dd.groupby("ym").exc.agg(["mean", "size"]).reset_index()
            mm["pool"] = pool_name; mm["strategy"] = name; mm["H"] = H
            month_rows.append(mm)
        print(pool_name, name, "done", flush=True)

pd.DataFrame(summary).to_csv(AUD + "bt_summary_a40.csv", index=False, encoding="utf-8-sig")
pd.DataFrame(fixed_rows).to_csv(AUD + "bt_fixed_a40.csv", index=False, encoding="utf-8-sig")
pd.concat(month_rows).to_csv(AUD + "bt_month_a40.csv", index=False, encoding="utf-8-sig")
pd.set_option("display.width", 250)
s = pd.DataFrame(summary)
print(s[s.part == "樣本外"].to_string(index=False))
