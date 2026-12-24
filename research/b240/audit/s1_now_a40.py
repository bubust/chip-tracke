"""B240 審計：用「現行」scanner.screen_s1（12/19 守前低＋B206 破前低濾網）重算全市場 S1 訊號，跟 sig_all（b81 舊版）比。
做法：先用向量化的前置條件（紅 K、MACD 四個正負號、價格≥10）篩出候選股日，只對候選呼叫現行函式（結果一致，因為前置條件是函式的必要條件）。
輸出：s1_now_a40.csv（date, stock_id, strategy＝S1 或 S1_LOWBRK）、s1_now_summary_a40.txt"""
import sys, time
sys.path.insert(0, "C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240")
import numpy as np
import pandas as pd
import scanner as SC

AUD = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240/research/b240/audit/"
z = np.load(AUD + "px_a40.npz")
dates, sids = z["dates"], z["sids"]
O, H, L, C = z["open"], z["high"], z["low"], z["close"]
T, S = C.shape
Cf = pd.DataFrame(C)
ema = lambda x, n: x.ewm(span=n, adjust=False).mean()
dif1 = ema(Cf, 12) - ema(Cf, 26); dea1 = ema(dif1, 9); osc1 = dif1 - dea1
dif2 = ema(Cf, 108) - ema(Cf, 216); dea2 = ema(dif2, 18); osc2 = dif2 - dea2
cand = ((C > 10) & (C > O) & (dif1.to_numpy() > 0) & (dea1.to_numpy() > 0) & (osc1.to_numpy() < 0)
        & (dif2.to_numpy() > 0) & (dea2.to_numpy() > 0) & (osc2.to_numpy() > 0))
cand[:234] = False
ti, si = np.nonzero(cand)
print("候選股日", len(ti), "佔", round(len(ti) / (T * S) * 100, 2), "%", flush=True)
rows = []
t0 = time.time()
for k, (t, s) in enumerate(zip(ti, si)):
    if np.isnan(C[t, s]) or not np.isfinite(C[:t + 1, s]).all():
        pass
    sub = pd.DataFrame({"date": dates[:t + 1], "open": O[:t + 1, s], "high": H[:t + 1, s], "low": L[:t + 1, s],
                        "close": C[:t + 1, s], "volume": z["volume"][:t + 1, s]})
    sub = sub.dropna(subset=["close"]).reset_index(drop=True)
    if len(sub) < 235 or sub.iloc[-1]["date"] != dates[t]:
        continue
    r = SC.screen_s1({"X": sub}, {"X": ""}, params={"_keep_broken": True})
    for x in r:
        rows.append((dates[t], sids[s], "S1_LOWBRK" if x.get("broke_low") else "S1"))
    if k % 20000 == 0:
        print(k, len(rows), round(time.time() - t0), "s", flush=True)
out = pd.DataFrame(rows, columns=["date", "stock_id", "strategy"])
out.to_csv(AUD + "s1_now_a40.csv", index=False, encoding="utf-8-sig")
print("現行 S1 訊號", (out.strategy == "S1").sum(), "；S1_LOWBRK（被破前低刷掉）", (out.strategy == "S1_LOWBRK").sum(), "；耗時", round(time.time() - t0), "s")
