"""B194 補抓：期交所逐筆檔第一次抓失敗的日子（逾時、斷線）重抓，每天最多 4 次，併進 research/b131/data/tx_5m.csv"""
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

import pandas as pd

sys.path.insert(0, os.getcwd())
from wave import futdata as FD  # noqa: E402

TW = timezone(timedelta(hours=8))
P = "research/b131/data/"
d = pd.read_csv(P + "tx_d.csv")
x = pd.read_csv(P + "tx_5m.csv")
days = list(d.date.astype(str).str[:10])[-30:]
tt = [datetime.fromtimestamp(t, TW) for t in x.ts]                   # 第二次：看日盤（08:45～13:45）有沒有，夜盤是下一天的檔
have = pd.Series([a.date().isoformat() for a in tt if 525 <= a.hour * 60 + a.minute < 825]).value_counts()
miss = [s for s in days if have.get(s, 0) < 50]
print("缺", miss)
rows = []
for s in miss:
    for k in range(4):
        try:
            t0 = time.time()
            r = FD.fetch_taifex_day(date.fromisoformat(s))
            rows += r
            print(s, len(r), f"{time.time() - t0:.1f}s")
            break
        except Exception as e:  # noqa: BLE001
            print(s, "失敗", k + 1, repr(e)[:100])
            time.sleep(10)
    time.sleep(2)
y = pd.concat([x, pd.DataFrame(rows, columns=["ts", "o", "h", "l", "c", "v"])]).drop_duplicates("ts").sort_values("ts")
y.to_csv(P + "tx_5m.csv", index=False)
print("tx_5m", len(x), "→", len(y))
