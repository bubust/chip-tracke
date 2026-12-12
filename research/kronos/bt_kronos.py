"""B184 Kronos 台指期回測：某一年的每個交易日，只用到當天為止的 400 根日 K 預測接下來 1／5／10 天（規則見 PLAN-bt.md）。
在 GitHub Actions 跑（要 torch、Hugging Face）：python research/kronos/bt_kronos.py --year 2025 --data data/tx_d.csv --out results/bt_preds_2025.csv"""
from __future__ import annotations

import argparse
import os
import sys
import time

import numpy as np
import pandas as pd

LOOK, PATHS, HS, MAXH = 400, 20, (1, 5, 10), 10
COLS = ["open", "high", "low", "close", "volume", "amount"]


def load(path: str) -> pd.DataFrame:
    d = pd.read_csv(path).dropna(subset=["o", "h", "l", "c"])
    d = d[(d.h >= d.l) & (d.c > 0)].reset_index(drop=True)
    d["timestamps"] = pd.to_datetime(d.date)
    d = d.rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
    d["volume"] = d["volume"].fillna(0).astype(float)
    d["amount"] = d["volume"] * d[["open", "high", "low", "close"]].mean(axis=1)
    return d


def future_dates(d: pd.DataFrame, t: int) -> pd.Series:
    """t 之後 10 個交易日（資料裡有就用真的日曆，沒有就補週一～五）"""
    xs = list(d.timestamps.iloc[t + 1:t + 1 + MAXH])
    cur = d.timestamps.iloc[t] if not xs else xs[-1]
    while len(xs) < MAXH:
        cur += pd.Timedelta(days=1)
        if cur.weekday() < 5:
            xs.append(cur)
    return pd.Series(xs)


def run_year(pred, d: pd.DataFrame, year: int, seed_fn=None) -> pd.DataFrame:
    import torch
    idx = [t for t in range(LOOK - 1, len(d)) if d.timestamps.iloc[t].year == year]
    rows, t0 = [], time.time()
    for k, t in enumerate(idx):
        x = d.iloc[t - LOOK + 1:t + 1].reset_index(drop=True)
        yt = future_dates(d, t)
        seed = int(d.timestamps.iloc[t].strftime("%Y%m%d"))
        torch.manual_seed(seed)
        np.random.seed(seed % (2 ** 32))
        outs = pred.predict_batch([x[COLS]] * PATHS, [x.timestamps] * PATHS, [yt] * PATHS, pred_len=MAXH, T=1.0, top_p=0.9, sample_count=1, verbose=False)
        cl = np.stack([o["close"].values for o in outs])            # (路, 天)
        c0 = float(d.close.iloc[t])
        r = {"date": d.date.iloc[t], "contract": d.contract.iloc[t] if "contract" in d else "", "c0": c0,
             "o1": float(d.open.iloc[t + 1]) if t + 1 < len(d) else np.nan}
        for h in HS:
            p10, p50, p90 = np.percentile(cl[:, h - 1], [10, 50, 90])
            r.update({f"p10_{h}": round(p10, 1), f"p50_{h}": round(p50, 1), f"p90_{h}": round(p90, 1),
                      f"up_{h}": round(float((cl[:, h - 1] > c0).mean()), 3),
                      f"c_{h}": float(d.close.iloc[t + h]) if t + h < len(d) else np.nan,
                      f"roll_{h}": int(t + h < len(d) and "contract" in d and d.contract.iloc[t + h] != d.contract.iloc[t])})
        rows.append(r)
        if k % 20 == 0:
            print(f"[bt] {year} {k + 1}/{len(idx)} {d.date.iloc[t]} {time.time() - t0:.0f}s", flush=True)
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--src", default=os.environ.get("KRONOS_SRC", "/tmp/kronos-src"))
    a = ap.parse_args()
    sys.path.insert(0, a.src)
    from model import Kronos, KronosTokenizer, KronosPredictor
    import torch
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    pred = KronosPredictor(Kronos.from_pretrained("NeoQuasar/Kronos-small"), KronosTokenizer.from_pretrained("NeoQuasar/Kronos-Tokenizer-base"),
                           device="cpu", max_context=512)
    d = load(a.data)
    out = run_year(pred, d, a.year)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    out.to_csv(a.out, index=False)
    print(f"[bt] {a.year} done {len(out)} rows → {a.out}")


if __name__ == "__main__":
    main()
