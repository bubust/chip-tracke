"""B240：負乖離「贏隨機」盤點說 +3.8、考卷程式說 +1.1，差在哪？（看過的 2024-07～2026-10）"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np, pandas as pd
K = pd.read_pickle("data/stk_seen_trades.pkl")
z = np.load("data/seen.npz"); dates = z["dates"]
for nm in ("S_BIAS×甲", "S_BIAS×只放寬停損", "S2×甲", "S10×甲"):
    T = K[nm]
    print(nm, "筆數", len(T), "策略", round(T.y.mean() * 100, 2), "每筆配對隨機", round(T.c2.mean() * 100, 2), "｜每天等權：策略", round(T.groupby("t").y.mean().mean() * 100, 2), "隨機", round(T.groupby("t").c2.mean().mean() * 100, 2))
T = K["S_BIAS×甲"].copy(); T["d"] = dates[T.t]
g = T.groupby("d").agg(n=("y", "size"), y=("y", "mean"), c1=("c1", "mean"), c2=("c2", "mean")).sort_values("n", ascending=False)
g["佔比"] = g.n / len(T)
print((g.head(12) * [1, 100, 100, 100, 100]).round(1))
print("前 5 天佔", round(g.n.head(5).sum() / len(T), 3))
