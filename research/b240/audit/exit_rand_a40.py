"""B240 審計：出場規則改了以後還贏不贏「同規則隨便挑」？每個訊號同一天隨機抽 5 檔（b82 股票池、買得到）用同樣出場。
輸出 exit_rand_a40.csv：策略、出場設定、樣本外 策略平均／隨機平均／差（百分點）、勝率差。"""
import numpy as np
import pandas as pd
import sim_a40 as SM

AUD = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240/research/b240/audit/"
SIG = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-tracker-b81/research/b82/data/sig_all.csv.gz"
OOS0, OOS1 = "20240701", "20261021"
STRATS = ["S_BIAS", "S_BREAKBOTTOM", "S10", "S2", "S_FBD", "S1"]
CONFIGS = [("8%停損／25%停利／250天", 0.08, 0.25, 250), ("8%停損／25%停利／60天", 0.08, 0.25, 60),
           ("無停損／無停利／60天", 0.99, 9.99, 60), ("無停損／無停利／250天", 0.99, 9.99, 250),
           ("15%停損／無停利／60天", 0.15, 9.99, 60)]
P = SM.Panel()
POOL = SM.b82_pool(P)
sig = pd.read_csv(SIG, dtype={"stock_id": str, "date": str})
sidx = {s: i for i, s in enumerate(P.sids)}
didx = {d: i for i, d in enumerate(P.dates)}
sig = sig[sig.date.isin(didx) & sig.stock_id.isin(sidx)].copy()
sig["t"] = sig.date.map(didx); sig["s"] = sig.stock_id.map(sidx)
rng = np.random.default_rng(11)
rows = []
for name in STRATS:
    g = sig[sig.strategy == name]
    g = g[POOL[g.t.to_numpy(), g.s.to_numpy()]]
    tt, ss = [], []
    for t in g.t.to_numpy():
        e = t + 1
        if e >= P.T:
            continue
        cand = np.nonzero(P.buyable[e] & POOL[t])[0]
        if len(cand) == 0:
            continue
        pick = rng.choice(cand, size=min(5, len(cand)), replace=False)
        tt += [t] * len(pick); ss += list(pick)
    tt, ss = np.array(tt, dtype=np.int64), np.array(ss, dtype=np.int64)
    for lab, stp, tgt, cap in CONFIGS:
        a = SM.simulate(P, g.t.to_numpy(), g.s.to_numpy(), mode="adj", stp=stp, tgt=tgt, cap=cap)
        b = SM.simulate(P, tt, ss, mode="adj", stp=stp, tgt=tgt, cap=cap)
        a["sdate"] = P.dates[a.t.to_numpy()]; b["sdate"] = P.dates[b.t.to_numpy()]
        ao = a[(a.sdate >= OOS0) & (a.sdate <= OOS1)]; bo = b[(b.sdate >= OOS0) & (b.sdate <= OOS1)]
        rows.append(dict(strategy=name, exit=lab, strat_n=len(ao), strat_win=round((ao.ret > 0).mean() * 100, 1),
                         strat_mean=round(ao.ret.mean() * 100, 2), rand_win=round((bo.ret > 0).mean() * 100, 1),
                         rand_mean=round(bo.ret.mean() * 100, 2),
                         diff_mean_pp=round((ao.ret.mean() - bo.ret.mean()) * 100, 2),
                         diff_win_pp=round(((ao.ret > 0).mean() - (bo.ret > 0).mean()) * 100, 1)))
    print(name, "done", flush=True)
out = pd.DataFrame(rows)
out.to_csv(AUD + "exit_rand_a40.csv", index=False, encoding="utf-8-sig")
print(out.to_string(index=False))
