"""B186 力道分析回測資料（GitHub Actions 抓；雲端 session 連不到 Yahoo／FinMind）→ research/force/data/
- twii_d.csv：加權日 K 2000 起（Yahoo ^TWII；今天盤中還沒收的那根不要）
- tx_d.csv：台指期日 K 2017 起（FinMind，日盤＋夜盤合一根，網站同一套；沿用 research/b94/fetch.py）"""
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import httpx
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "research", "b94"))
import fetch as B94  # noqa: E402

OUT = os.path.join(HERE, "data")
UA = {"User-Agent": "Mozilla/5.0"}                       # B183：完整的瀏覽器 UA 在 Actions 會被擋
TW = timezone(timedelta(hours=8))


def twii() -> pd.DataFrame:
    for k in range(6):
        host = ("query1", "query2")[k % 2]
        try:
            r = httpx.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/%5ETWII",
                          params={"interval": "1d", "period1": 946684800, "period2": int(time.time())}, headers=UA, timeout=60)
            res = r.json()["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            off = int(res["meta"].get("gmtoffset") or 0)
            df = pd.DataFrame({"ts": res["timestamp"], "o": q["open"], "h": q["high"], "l": q["low"], "c": q["close"], "v": q["volume"]})
            df = df.dropna(subset=["o", "h", "l", "c"])
            df["date"] = pd.to_datetime(df.ts + off, unit="s").dt.strftime("%Y-%m-%d")
            df = df.drop_duplicates("date", keep="last").reset_index(drop=True)
            now = datetime.now(TW)
            if now.hour < 14:                                 # 盤中：今天那根還沒收完，不要
                df = df[df.date < now.strftime("%Y-%m-%d")]
            return df[["date", "o", "h", "l", "c", "v"]]
        except Exception as e:      # noqa: BLE001
            print("yahoo", host, repr(e)[:160])
            time.sleep(5)
    raise RuntimeError("yahoo ^TWII")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    d = twii()
    d.to_csv(os.path.join(OUT, "twii_d.csv"), index=False)
    print("twii", len(d), d.date.iloc[0], d.date.iloc[-1])
    tx = B94.finmind_tx()
    tx.to_csv(os.path.join(OUT, "tx_d.csv"), index=False)
    print("tx", len(tx), tx.date.iloc[0], tx.date.iloc[-1])
