"""B240 審計用：把 chip-tracker-b81/research/b82/data/best 的官方日行情（唯讀）整理成一個 npz，之後重複用。
輸出：research/b240/audit/px_a40.npz（T×S 陣列；日期、股票代號、名稱）。
只讀 best/ 與 best/../../best/data/events.csv，不碰 research/b240/data/。"""
import glob, gzip, os
import numpy as np
import pandas as pd

SRC = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-tracker-b81/research/b82/data/best"
OUT = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240/research/b240/audit/px_a40.npz"

files = sorted(glob.glob(os.path.join(SRC, "*.csv.gz")))
frames = []
for f in files:
    d = pd.read_csv(f, dtype={"stock_id": str, "date": str}, usecols=["date", "stock_id", "name", "open", "high", "low", "close", "volume", "chg"])
    frames.append(d)
df = pd.concat(frames, ignore_index=True)
dates = np.array(sorted(df["date"].unique()))
sids = np.array(sorted(df["stock_id"].unique()))
di = {d: i for i, d in enumerate(dates)}
si = {s: i for i, s in enumerate(sids)}
T, S = len(dates), len(sids)
arr = {k: np.full((T, S), np.nan, dtype=np.float64) for k in ["open", "high", "low", "close", "volume", "chg"]}
ii = df["date"].map(di).to_numpy()
jj = df["stock_id"].map(si).to_numpy()
for k in arr:
    arr[k][ii, jj] = pd.to_numeric(df[k], errors="coerce").to_numpy(float)
names = df.groupby("stock_id")["name"].last().reindex(sids).fillna("").to_numpy()
np.savez_compressed(OUT, dates=dates.astype(str), sids=sids.astype(str), names=names.astype(str), **arr)
print("files", len(files), "rows", len(df), "T", T, "S", S, dates[0], dates[-1])
