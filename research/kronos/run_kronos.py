"""Kronos（開源的 K 線基礎模型，github.com/shiyu-coder/Kronos，MIT）拿台股日 K 預測接下來 N 天。

只在 GitHub Actions 跑（雲端 session 連不到 Hugging Face、Yahoo）：.github/workflows/kronos.yml 讀 research/kronos/request.txt。
- 資料：Yahoo 日 K（^TWII 加權、4 碼個股先試 .TW 再試 .TWO、也可以直接寫 2330.TW）
- 模型：官方 NeoQuasar/Kronos-small＋Kronos-Tokenizer-base（Hugging Face，safetensors）；Kronos 程式碼釘在固定 commit
- 一次跑 paths 條路（同一段歷史餵 paths 次，各自抽樣）→ 每天收盤的 10／50／90 百分位、N 天後收高於現價的比例
- 輸出：results/<代號>_<資料最後一天>.json＋.png、results/latest.md（一張表）
還沒回測 △：這是模型猜的分布，不是訊號；要用之前照 backtest-research 跟隨機比。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta

import httpx
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")
UA = "Mozilla/5.0"
MODELS = {"mini": ("NeoQuasar/Kronos-mini", "NeoQuasar/Kronos-Tokenizer-2k", 2048),
          "small": ("NeoQuasar/Kronos-small", "NeoQuasar/Kronos-Tokenizer-base", 512),
          "base": ("NeoQuasar/Kronos-base", "NeoQuasar/Kronos-Tokenizer-base", 512)}


def yahoo_daily(sym: str) -> tuple[str, pd.DataFrame]:
    """代號 → (Yahoo 代號, 日 K DataFrame[timestamps, open, high, low, close, volume, amount])。
    User-Agent 用簡短的 "Mozilla/5.0"（跟 research/b80/fetch.py 一樣；完整瀏覽器字串在 Actions 會被擋）；query1／query2 輪流、重試 3 次"""
    import time
    cands = [sym] if ("." in sym or sym.startswith("^")) else [sym + ".TW", sym + ".TWO"]
    errs = []
    for ys in cands:
        for k in range(3):
            host = ("query1", "query2")[k % 2]
            try:
                r = httpx.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{ys}", params={"interval": "1d", "range": "5y"},
                              headers={"User-Agent": UA}, timeout=30, follow_redirects=True)
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code} {r.text[:60]!r}")
                res = (r.json().get("chart") or {}).get("result")
                if not res:
                    raise RuntimeError(f"沒有資料 {r.text[:60]!r}")
                j = res[0]
                q = j["indicators"]["quote"][0]
                df = pd.DataFrame({"timestamps": pd.to_datetime(j["timestamp"], unit="s", utc=True).tz_convert("Asia/Taipei").tz_localize(None).normalize(),
                                   "open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"], "volume": q["volume"]})
                df = df.dropna(subset=["open", "high", "low", "close"]).drop_duplicates("timestamps", keep="last").reset_index(drop=True)
                df["volume"] = df["volume"].fillna(0).astype(float)
                df["amount"] = df["volume"] * df[["open", "high", "low", "close"]].mean(axis=1)
                if len(df) >= 100:
                    return ys, df
                raise RuntimeError(f"只有 {len(df)} 根")
            except Exception as e:  # noqa: BLE001
                errs.append(f"{ys}@{host}: {str(e)[:80]}")
                print(f"[kronos] {errs[-1]}", flush=True)
                time.sleep(2 + 3 * k)
            if errs and "只有" in errs[-1]:
                break
    raise RuntimeError("抓不到日 K：" + "；".join(errs[-2:]))


def next_days(last: pd.Timestamp, n: int) -> pd.Series:
    """接下來 n 個週一～五（不扣國定假日，結果用「第幾個交易日」看）"""
    out, d = [], last
    while len(out) < n:
        d += timedelta(days=1)
        if d.weekday() < 5:
            out.append(d)
    return pd.Series(out)


def forecast(predictor, df: pd.DataFrame, lookback: int, pred: int, paths: int, seed: int = 0) -> np.ndarray:
    """回傳 (paths, pred, 6)：每條路每天的 open, high, low, close, volume, amount"""
    import torch
    x = df.iloc[-lookback:].reset_index(drop=True)
    cols = ["open", "high", "low", "close", "volume", "amount"]
    xt, yt = x["timestamps"], next_days(x["timestamps"].iloc[-1], pred)
    torch.manual_seed(seed)
    np.random.seed(seed)
    outs = predictor.predict_batch([x[cols]] * paths, [xt] * paths, [yt] * paths, pred_len=pred, T=1.0, top_p=0.9, sample_count=1, verbose=False)
    return np.stack([o[cols].values for o in outs]), yt


def summarize(sym, ys, df, arr, yt, model_name, lookback) -> dict:
    last = float(df["close"].iloc[-1])
    cl = arr[:, :, 3]
    days = []
    for i in range(cl.shape[1]):
        p10, p50, p90 = np.percentile(cl[:, i], [10, 50, 90])
        days.append({"n": i + 1, "date": yt.iloc[i].strftime("%Y-%m-%d"), "p10": round(float(p10), 2), "p50": round(float(p50), 2),
                     "p90": round(float(p90), 2), "up": round(float((cl[:, i] > last).mean()), 3)})
    return {"sym": sym, "yahoo": ys, "data_end": df["timestamps"].iloc[-1].strftime("%Y-%m-%d"), "last_close": round(last, 2),
            "model": model_name, "lookback": lookback, "paths": int(cl.shape[0]), "days": days,
            "generated": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
            "note": "Kronos 模型抽樣的分布（p10～p90＝八成的路落在這裡；up＝收盤高於現價的路占幾成）。還沒回測 △，不是買賣訊號；日期不扣國定假日。"}


def plot(res, df, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    h = df.iloc[-90:]
    d = res["days"]
    fx = [pd.Timestamp(x["date"]) for x in d]
    fig, ax = plt.subplots(figsize=(9, 4), dpi=130)
    ax.plot(h["timestamps"], h["close"], color="#333", lw=1.2, label="close")
    ax.fill_between(fx, [x["p10"] for x in d], [x["p90"] for x in d], color="#ff9f0a", alpha=.25, label="p10-p90")
    ax.plot(fx, [x["p50"] for x in d], color="#ff9f0a", lw=1.6, label="p50")
    ax.axhline(res["last_close"], color="#999", lw=.8, ls="--")
    ax.set_title(f"{res['yahoo']}  Kronos-{res['model']}  {res['data_end']} +{len(d)}d  ({res['paths']} paths, not backtested)")
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(alpha=.3)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--request", default=os.path.join(HERE, "request.txt"))
    ap.add_argument("--src", default=os.environ.get("KRONOS_SRC", "/tmp/kronos-src"))
    a = ap.parse_args()
    cfg = {"syms": ["^TWII"], "pred": 10, "lookback": 400, "paths": 20, "model": "small"}
    for line in open(a.request, encoding="utf-8"):
        line = line.split("#")[0].strip()
        if "=" in line:
            k, v = [x.strip() for x in line.split("=", 1)]
            cfg[k] = v.split() if k == "syms" else v if k == "model" else int(v)
    sys.path.insert(0, a.src)
    from model import Kronos, KronosTokenizer, KronosPredictor
    mid, tid, ctx = MODELS[cfg["model"]]
    tok, mdl = KronosTokenizer.from_pretrained(tid), Kronos.from_pretrained(mid)
    predictor = KronosPredictor(mdl, tok, device="cpu", max_context=ctx)
    os.makedirs(OUT, exist_ok=True)
    rows = []
    for sym in cfg["syms"]:
        try:
            ys, df = yahoo_daily(sym)
            lb = min(cfg["lookback"], ctx, len(df))
            arr, yt = forecast(predictor, df, lb, cfg["pred"], cfg["paths"])
            res = summarize(sym, ys, df, arr, yt, cfg["model"], lb)
            base = os.path.join(OUT, f"{sym.replace('^', '')}_{res['data_end']}")
            json.dump(res, open(base + ".json", "w"), ensure_ascii=False, indent=1)
            plot(res, df, base + ".png")
            d5, dn = res["days"][min(4, len(res["days"]) - 1)], res["days"][-1]
            rows.append(f"| {sym} | {res['data_end']} | {res['last_close']:,} | {d5['p10']:,}～{d5['p90']:,}（中 {d5['p50']:,}）| {d5['up']:.0%} "
                        f"| {dn['p10']:,}～{dn['p90']:,}（中 {dn['p50']:,}）| {dn['up']:.0%} |")
            print(f"[kronos] {sym} ok")
        except Exception as e:  # noqa: BLE001
            rows.append(f"| {sym} | 失敗：{str(e)[:160]} | | | | | |")
            print(f"[kronos] {sym} 失敗：{e}")
    n = cfg["pred"]
    md = [f"# Kronos 最近一次預測（{datetime.utcnow():%Y-%m-%d %H:%M} UTC，Kronos-{cfg['model']}，{cfg['paths']} 條路）", "",
          "還沒回測 △：模型猜的範圍，不是買賣訊號。區間＝八成的路落在這裡；上漲比例＝收盤高於現價的路占幾成（50% ≈ 沒看法）。", "",
          f"| 代號 | 資料到 | 現價 | 第 5 天收盤區間 | 第 5 天上漲比例 | 第 {n} 天收盤區間 | 第 {n} 天上漲比例 |", "|---|---|---|---|---|---|---|"] + rows
    open(os.path.join(OUT, "latest.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")


if __name__ == "__main__":
    main()
