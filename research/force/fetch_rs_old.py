"""B186 第六版樣本外資料（2005-01～2016-03；GitHub Actions 跑）→ research/force/data/old/rs_stocks.csv.gz、rs_twii.csv（同 fetch_rs.py，只改期間）
- 股票：stocks.csv 上市櫃普通股；Yahoo 日 K 2015-07 起，開高低收用「還原權息」（乘 還原收盤／收盤），另存原始收盤（股價 ≥ 10 篩選用）
- 量換成張；今天盤中那根不要"""
import gzip
import io
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(HERE, "data", "old")
UA = {"User-Agent": "Mozilla/5.0"}
TW = timezone(timedelta(hours=8))
TODAY = datetime.now(TW).strftime("%Y%m%d")
CUT = datetime.now(TW).hour < 14
P1 = 1104537600                                                        # 2005-01-01
P2 = 1459468800                                                        # 2016-04-01


def yahoo(sym: str):
    for k in range(5):
        host = ("query1", "query2")[k % 2]
        try:
            r = httpx.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}",
                          params={"period1": P1, "period2": P2, "interval": "1d", "includeAdjustedClose": "true"}, headers=UA, timeout=40)
            if r.status_code == 429:
                time.sleep(5 + 5 * k)
                continue
            if r.status_code == 404:
                return None
            res = r.json()["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            adj = ((res["indicators"].get("adjclose") or [{}])[0]).get("adjclose") or q["close"]
            off = int(res["meta"].get("gmtoffset") or 0)
            df = pd.DataFrame({"ts": res["timestamp"], "o": q["open"], "h": q["high"], "l": q["low"], "craw": q["close"], "adj": adj, "v": q["volume"]})
            df = df.dropna(subset=["o", "h", "l", "craw", "adj"])
            df = df[(df.craw > 0) & (df.h >= df.l)]
            df["date"] = pd.to_datetime(df.ts + off, unit="s").dt.strftime("%Y%m%d")
            df = df.drop_duplicates("date", keep="last")
            if CUT:
                df = df[df.date < TODAY]
            f = df.adj / df.craw
            out = pd.DataFrame({"date": df.date, "o": df.o * f, "h": df.h * f, "l": df.l * f, "c": df.adj, "craw": df.craw,
                                "v": df.v.fillna(0) / 1000.0})
            return out.reset_index(drop=True)
        except Exception:      # noqa: BLE001
            time.sleep(1 + k)
    return None


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    idx = yahoo("%5ETWII")
    idx[["date", "o", "h", "l", "c"]].to_csv(os.path.join(OUT, "rs_twii.csv"), index=False)
    st = pd.read_csv(os.path.join(ROOT, "stocks.csv"), dtype=str)
    items = [(r.stock_id, r.type) for r in st.itertuples() if str(r.stock_id).isdigit() and len(str(r.stock_id)) == 4]
    print("stocks", len(items), flush=True)

    def one(it):
        sid, mkt = it
        df = yahoo(f"{sid}.{'TW' if mkt == 'twse' else 'TWO'}")
        if (df is None or len(df) < 130) and mkt != "twse":
            df = yahoo(f"{sid}.TW")
        return sid, df
    frames, fail, t0 = [], [], time.time()
    with ThreadPoolExecutor(6) as ex:
        for k, (sid, df) in enumerate(ex.map(one, items)):
            if df is None or len(df) < 130:
                fail.append(sid)
            else:
                frames.append(df.assign(sid=sid))
            if k % 200 == 0:
                print(k, f"{time.time() - t0:.0f}s", flush=True)
    allp = pd.concat(frames, ignore_index=True)[["sid", "date", "o", "h", "l", "c", "craw", "v"]]
    buf = io.StringIO()
    allp.to_csv(buf, index=False, float_format="%.6g")
    with gzip.open(os.path.join(OUT, "rs_stocks.csv.gz"), "wt", encoding="utf-8") as f:
        f.write(buf.getvalue())
    print("done", allp.sid.nunique(), "stocks", len(allp), "rows; fail", len(fail), "; twii to", idx.date.iloc[-1], flush=True)
