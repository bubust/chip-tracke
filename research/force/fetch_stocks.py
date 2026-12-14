"""B186 選股研究資料（GitHub Actions 抓）：證交所／櫃買收盤表篩股價 ≥ 10、量 ≥ 500 張 → Yahoo 日 K 2 年＋加權
→ research/force/data/stocks.csv.gz（sid, name, date, open, high, low, close, volume(張)）、twii_2y.csv；今天盤中那根不要"""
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
OUT = os.path.join(HERE, "data")
UA = {"User-Agent": "Mozilla/5.0"}
TW = timezone(timedelta(hours=8))
TODAY = datetime.now(TW).strftime("%Y%m%d")
CUT = datetime.now(TW).hour < 14


def num(x):
    try:
        return float(str(x).replace(",", "").strip())
    except Exception:          # noqa: BLE001
        return None


def universe():
    out = {}
    for url, ck, nk, pk, vk, sfx in (("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL", "Code", "Name", "ClosingPrice", "TradeVolume", "TW"),
                                     ("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes", "SecuritiesCompanyCode", "CompanyName", "Close", "TradingShares", "TWO")):
        for r in httpx.get(url, timeout=60, verify=False).json():
            sid, c, v = str(r.get(ck, "")).strip(), num(r.get(pk)), num(r.get(vk))
            if len(sid) == 4 and sid.isdigit() and c and v and c >= 10 and v >= 500_000:
                out[sid] = (str(r.get(nk, "")).strip(), sfx)
    return out


def yahoo(sym: str, rng: str = "2y"):
    for k in range(4):
        host = ("query1", "query2")[k % 2]
        try:
            r = httpx.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}", params={"range": rng, "interval": "1d"}, headers=UA, timeout=30)
            if r.status_code == 429:
                time.sleep(3 + 3 * k)
                continue
            res = r.json()["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            off = int(res["meta"].get("gmtoffset") or 0)
            df = pd.DataFrame({"ts": res["timestamp"], "open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"], "volume": q["volume"]})
            df = df.dropna(subset=["open", "high", "low", "close"])
            df["date"] = pd.to_datetime(df.ts + off, unit="s").dt.strftime("%Y%m%d")
            df = df.drop_duplicates("date", keep="last")
            if CUT:
                df = df[df.date < TODAY]
            df["volume"] = df["volume"].fillna(0) / 1000.0
            return df[["date", "open", "high", "low", "close", "volume"]].reset_index(drop=True)
        except Exception:      # noqa: BLE001
            time.sleep(1 + k)
    return None


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    idx = yahoo("%5ETWII")
    idx.to_csv(os.path.join(OUT, "twii_2y.csv"), index=False)
    uni = universe()
    print("universe", len(uni), flush=True)

    def one(item):
        sid, (nm, sfx) = item
        df = yahoo(f"{sid}.{sfx}")
        if (df is None or len(df) < 60) and sfx == "TWO":
            df = yahoo(f"{sid}.TW")
        return sid, nm, df
    frames, fail = [], []
    with ThreadPoolExecutor(6) as ex:
        for sid, nm, df in ex.map(one, list(uni.items())):
            if df is None or len(df) < 60:
                fail.append(sid)
            else:
                frames.append(df.assign(sid=sid, name=nm))
    allp = pd.concat(frames, ignore_index=True)[["sid", "name", "date", "open", "high", "low", "close", "volume"]]
    buf = io.StringIO()
    allp.to_csv(buf, index=False, float_format="%.4g")
    with gzip.open(os.path.join(OUT, "stocks.csv.gz"), "wt", encoding="utf-8") as f:
        f.write(buf.getvalue())
    print("stocks", allp.sid.nunique(), "rows", len(allp), "fail", len(fail), "index to", idx.date.iloc[-1])
