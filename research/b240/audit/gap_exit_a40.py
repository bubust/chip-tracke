"""B240 審計兩件事（只讀 px_a40.npz、sig_all）：
(1) 網站沒有排除除權息跳動（b82 回測排除了）：六個策略裡，有多少訊號落在「近 60 根有 >10.5% 跳動」的股票上，這些訊號的樣本外表現（raw 模式，網站現在的價格做法）。
(2) 出場敏感度：六個策略在 b82 股票池、樣本外、還原價模式下，改停損（8%／15%／不停損）、停利（25%／不停利）、最長持有（250／60 天）的平均每筆與勝率。
輸出：gap_a40.csv、exit_grid_a40.csv"""
import numpy as np
import pandas as pd
import sim_a40 as SM

AUD = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240/research/b240/audit/"
SIG = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-tracker-b81/research/b82/data/sig_all.csv.gz"
OOS0, OOS1 = "20240701", "20261021"
STRATS = ["S_BIAS", "S_BREAKBOTTOM", "S10", "S2", "S_FBD", "S1"]
P = SM.Panel()
POOL = SM.b82_pool(P)
# gap60 不在股票池裡、但流動性過關的遮罩
z = np.load(SM.PX)
V = z["volume"]
vol20 = pd.DataFrame(V).rolling(20, min_periods=20).mean().to_numpy()
liquid = (P.C >= 10) & (vol20 >= 500) & (np.cumsum(np.isfinite(P.C), axis=0) >= 120) & np.isfinite(P.C)
GAP_ONLY = liquid & ~POOL

sig = pd.read_csv(SIG, dtype={"stock_id": str, "date": str})
sidx = {s: i for i, s in enumerate(P.sids)}
didx = {d: i for i, d in enumerate(P.dates)}
sig = sig[sig.date.isin(didx) & sig.stock_id.isin(sidx)].copy()
sig["t"] = sig.date.map(didx); sig["s"] = sig.stock_id.map(sidx)

rows = []
for name in STRATS:
    g = sig[sig.strategy == name]
    in_gap = GAP_ONLY[g.t.to_numpy(), g.s.to_numpy()]
    share = in_gap.mean() * 100
    # 網站（不排除）全部 vs b82 股票池
    tr_site = SM.simulate(P, g.t.to_numpy(), g.s.to_numpy(), mode="raw")
    tr_site["sdate"] = P.dates[tr_site.t.to_numpy()]
    tr_gap = SM.simulate(P, g.t.to_numpy()[in_gap], g.s.to_numpy()[in_gap], mode="raw")
    tr_gap["sdate"] = P.dates[tr_gap.t.to_numpy()]
    for lab, tr in (("網站全部（raw）", tr_site), ("其中：除權息窗口內的訊號", tr_gap)):
        oos = tr[(tr.sdate >= OOS0) & (tr.sdate <= OOS1)]
        rows.append(dict(strategy=name, part=lab, gap_share_pct=round(share, 1), oos_n=len(oos),
                         oos_win=round((oos.ret > 0).mean() * 100, 1) if len(oos) else None,
                         oos_mean=round(oos.ret.mean() * 100, 2) if len(oos) else None))
pd.DataFrame(rows).to_csv(AUD + "gap_a40.csv", index=False, encoding="utf-8-sig")
print(pd.DataFrame(rows).to_string(index=False), flush=True)

grid = []
for name in STRATS:
    g = sig[sig.strategy == name]
    g = g[POOL[g.t.to_numpy(), g.s.to_numpy()]]
    for stp in (0.08, 0.15, 0.99):          # 0.99＝幾乎不停損
        for tgt in (0.25, 9.99):            # 9.99＝不停利
            for cap in (250, 60):
                tr = SM.simulate(P, g.t.to_numpy(), g.s.to_numpy(), mode="adj", stp=stp, tgt=tgt, cap=cap)
                tr["sdate"] = P.dates[tr.t.to_numpy()]
                oos = tr[(tr.sdate >= OOS0) & (tr.sdate <= OOS1)]
                grid.append(dict(strategy=name, stop=stp if stp < 0.9 else "無", target=tgt if tgt < 9 else "無", cap=cap,
                                 oos_n=len(oos), oos_win=round((oos.ret > 0).mean() * 100, 1), oos_mean=round(oos.ret.mean() * 100, 2),
                                 oos_median=round(oos.ret.median() * 100, 2)))
    print(name, "grid done", flush=True)
pd.DataFrame(grid).to_csv(AUD + "exit_grid_a40.csv", index=False, encoding="utf-8-sig")
print(pd.DataFrame(grid).to_string(index=False))
