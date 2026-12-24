"""B240 審計：sig_all（20 個做多策略、2021-10～2026-10 每日訊號）兩兩重疊。
輸出：research/b240/audit/overlap_a40.csv（雙向包含率、Jaccard、隨機基準）。"""
import gzip
import itertools
import numpy as np
import pandas as pd

SIG = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-tracker-b81/research/b82/data/sig_all.csv.gz"
OUT = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240/research/b240/audit/overlap_a40.csv"
s = pd.read_csv(SIG, dtype={"stock_id": str, "date": str})
s["key"] = s["date"] + "|" + s["stock_id"]
sets = {k: set(v) for k, v in s.groupby("strategy")["key"]}
# 每天的股票池大小（不含權證以外全部）：用 px 面板的有效股票數做分母
px = np.load("C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240/research/b240/audit/px_a40.npz")
dates = px["dates"]; sids = px["sids"]
valid = np.isfinite(px["close"]).sum()
univ = int(np.isfinite(px["close"][(dates >= "20211001") & (dates <= "20261022")]).sum(axis=1).mean())
rows = []
names = sorted(sets, key=lambda k: -len(sets[k]))
for a, b in itertools.permutations(names, 2):
    A, B = sets[a], sets[b]
    inter = len(A & B)
    if inter == 0:
        continue
    rows.append(dict(A=a, B=b, nA=len(A), nB=len(B), inter=inter,
                     A_in_B=round(inter / len(A), 3), B_in_A=round(inter / len(B), 3),
                     jaccard=round(inter / len(A | B), 3)))
out = pd.DataFrame(rows)
out.to_csv(OUT, index=False, encoding="utf-8-sig")
print("universe avg per day", univ)
print(out.sort_values("jaccard", ascending=False).head(40).to_string(index=False))
print("---sizes per strategy (signals, per day)")
ndays = s["date"].nunique()
for k in names:
    print(k, len(sets[k]), round(len(sets[k]) / ndays, 2))
