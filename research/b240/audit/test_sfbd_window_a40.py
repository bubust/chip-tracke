"""B240 審計：S_FBD 的 break_window（跌破 MA10 回溯天數）是不是沒有作用。
用現行 scanner.screen_sfbd，對一批股票的每一天，break_window=1 與 =10 各跑一次，比較入選結果。
只讀 px_a40.npz（官方日行情，唯讀）。"""
import sys, time
sys.path.insert(0, "C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240")
import numpy as np
import pandas as pd
import scanner as SC

z = np.load("C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240/research/b240/audit/px_a40.npz")
dates, sids = z["dates"], z["sids"]
O, H, L, C, V = z["open"], z["high"], z["low"], z["close"], z["volume"]
rng = np.random.default_rng(7)
# 抽 30 檔「有量、價 ≥ 10」的股票
ok = np.isfinite(C).all(axis=0) & (np.nanmedian(V, axis=0) >= 500)
cand = np.nonzero(ok)[0]
pick = rng.choice(cand, size=min(30, len(cand)), replace=False)
t0 = time.time()
diff = 0; total = 0; hits_w1 = 0; hits_w10 = 0
for s in pick:
    df_all = pd.DataFrame({"date": dates, "open": O[:, s], "high": H[:, s], "low": L[:, s], "close": C[:, s], "volume": V[:, s]})
    for i in range(70, len(df_all), 3):          # 每 3 天取一天，省時間
        sub = df_all.iloc[:i + 1]
        if not np.isfinite(sub.close.iloc[-1]):
            continue
        r1 = SC.screen_sfbd({"X": sub}, {"X": ""}, params={"break_window": 1})
        r10 = SC.screen_sfbd({"X": sub}, {"X": ""}, params={"break_window": 10})
        a, b = bool(r1), bool(r10)
        total += 1
        hits_w1 += a; hits_w10 += b
        if a != b:
            diff += 1
print(f"股票 {len(pick)} 檔、取樣日 {total} 個；break_window=1 入選 {hits_w1}；break_window=10 入選 {hits_w10}；兩者不同 {diff} 次；耗時 {time.time()-t0:.0f}s")
