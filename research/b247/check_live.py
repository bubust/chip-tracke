"""網站用的 disposal_knife.track 跟回測 bt47 對答案：回測有出手的雙刀（還原價、沒有停牌的），網站那套要在同一天、選同一檔配對"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(os.path.dirname(HERE))]
import bt47 as B  # noqa: E402
import disposal_knife as K  # noqa: E402

m = B.M(B.prices())
col = {s: i for i, s in enumerate(m.sids)}
ev = B.events(m.dates, col)
for r in ev.itertuples():
    m.disp[r.i0:r.i1 + 1, r.s] = True
mp = pd.read_csv(os.path.join(B.OLD, "sectors.csv"), dtype=str)
mp = mp[mp.stock_id.isin(col)].drop_duplicates("stock_id")
sec = dict(zip(mp.stock_id, mp.sector_id))
T = pd.read_csv(os.path.join(HERE, "results", "trades_main.csv"), dtype={"sid": str, "start": str, "peer": str})
c = {(r.sid, r.start): r for r in T[T.rule == "C"].itertuples()}
lg = {(r.sid, r.start) for r in T[T.rule == "B"].itertuples()}
ok = miss = extra = same_long = 0
rows = [r for r in ev.itertuples() if (r.stock_id, r.start) in c]
rows += [r for r in ev.sample(500, random_state=1).itertuples() if (r.stock_id, r.start) not in c and r.stock_id in sec]
for r in rows:
    a = r.i0 - 85
    if a < 0:
        continue
    end = min(r.i1 + 1, m.T)
    grp = [col[x] for x in mp[mp.sector_id == sec[r.stock_id]].stock_id]
    sl = slice(a, end)
    g = K.track(m.O[sl], m.H[sl], m.C[sl], K.returns(m.C[sl]), m.V[sl], r.s, r.i0 - a, r.i1 - a, [x for x in grp if x != r.s], lambda x, t: m.disp[t + a, x])
    want, got = c.get((r.stock_id, r.start)), (g or {}).get("since")
    if want is None:
        extra += got is not None
    elif got and got["t"] + a + 1 == want.i and str(m.sids[got["peer"]]) == want.peer:
        ok += 1
    else:
        miss += 1
        print("不同", r.stock_id, r.start, want.i, want.peer, got and (got["t"] + a + 1, m.sids[got["peer"]]))
print(f"回測有出手的：一樣 {ok}、不一樣 {miss}；抽 500 次沒出手的處置，網站多出手 {extra}")
