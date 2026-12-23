"""B229（同 B226，只抓 2020 年，當全新的考卷）：永豐台指期近月連續（TXFR1）1 分 K → 5 分 K，從最近往回抓（GitHub Actions 跑）。
永豐一天流量 500MB 跟正式站共用 → 剩不到 STOP_MB 就停。存 research/b229/data/tx5_2020.csv.gz（ts＝真正的 epoch 秒，K 棒開始時間）"""
import os
import sys
import time
from datetime import date, timedelta

import pandas as pd

sys.path.insert(0, os.getcwd())
import sj_client as SJ  # noqa: E402

STOP_MB, FIRST = 190, date(2020, 3, 1)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def main():
    SJ.start()
    for _ in range(150):
        if SJ._ST["state"] in ("ok", "fail"):
            break
        time.sleep(1)
    api = SJ._ST["api"]
    if api is None:
        sys.exit("永豐登入失敗")
    k = SJ.contract(api, "TX")
    end, parts, empty = date(2021, 1, 31), [], 0
    try:
        while end >= FIRST:
            st = max(FIRST, end - timedelta(days=27))
            left = api.usage().remaining_bytes / 1e6
            if left < STOP_MB:
                print("流量剩", round(left), "MB → 停", flush=True)
                break
            r = None
            for t in range(3):
                try:
                    r = api.kbars(k, start=st.isoformat(), end=end.isoformat(), timeout=60000)
                    break
                except Exception as e:     # noqa: BLE001
                    print(st, type(e).__name__, str(e)[:100], flush=True)
                    time.sleep(3)
            n = len(r.ts) if r is not None else 0
            print(st, end, n, "剩", round(left), "MB", flush=True)
            empty = 0 if n else empty + 1
            if empty >= 3:
                break
            if n:
                parts.append(pd.DataFrame({"ts": [int(x) // 10**9 - 8 * 3600 for x in r.ts], "o": r.Open, "h": r.High, "l": r.Low, "c": r.Close, "v": r.Volume}))
            end = st - timedelta(days=1)
            time.sleep(0.6)
    finally:
        try:
            api.logout()
        except Exception:     # noqa: BLE001
            pass
    d = pd.concat(parts).drop_duplicates("ts").sort_values("ts")
    d["k"] = (d.ts - 60) // 300                                       # 永豐 1 分 K 的時間是「結束」（08:46＝08:45～08:46）
    g = d.groupby("k")
    b = pd.DataFrame({"ts": g.ts.first(), "o": g.o.first(), "h": g.h.max(), "l": g.l.min(), "c": g.c.last(), "v": g.v.sum()}).reset_index()
    b["ts"] = b.k * 300
    os.makedirs(OUT, exist_ok=True)
    b.drop(columns="k").to_csv(os.path.join(OUT, "tx5_2020.csv.gz"), index=False)
    print("1 分 K", len(d), "5 分 K", len(b), pd.to_datetime(b.ts.iloc[[0, -1]] + 28800, unit="s").tolist())
    print(pd.to_datetime(d.ts.head(3) + 28800, unit="s").tolist(), d.tail(3).to_dict("records"))


main()
