"""B266 處置股怎麼找同伴：共用資料。股價、處置公告、出場規則沿用 B247（chip-b247/research/b247/bt47.py），這裡只換「跟誰比」。"""
import os, sys
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
HERE = os.path.dirname(os.path.abspath(__file__)); B47 = os.path.join(HERE, "..", "..", "..", "chip-b247", "research", "b247"); sys.path.insert(0, B47)
import numpy as np, pandas as pd
import bt47 as B

def world():
    m = B.M(B.prices()); col = {s: i for i, s in enumerate(m.sids)}; ev = B.events(m.dates, col)
    mp = pd.read_csv(os.path.join(B.OLD, "sectors.csv"), dtype=str); mp = mp[mp.stock_id.isin(col)].drop_duplicates("stock_id"); sec = np.array([""] * m.S, dtype=object)
    for a, b in zip(mp.stock_id, mp.sector_id): sec[col[a]] = b
    for r in ev.itertuples(): m.disp[r.i0:r.i1 + 1, r.s] = True
    free = np.full((m.T + 1, m.S), m.T)
    for t in range(m.T - 1, -1, -1): free[t] = np.where(m.disp[t], free[t + 1], t)
    m.sec, m.ev, m.free, m.col = sec, ev, free, col; m.etf = np.array([str(s).startswith("00") for s in m.sids]); m.name = dict(zip(ev.stock_id, ev.name))
    return m

def corr_day(m, t):
    """第 t 天收盤：看的股票（池子裡的＋處置中的） × 可以當同伴的股票（池子裡、沒被處置、不是 ETF）的 60 天漲跌相關"""
    R = m.R[t - 59:t + 1]; ok = np.isfinite(R).sum(0) >= 50; q = np.where(m.pool[t] & ~m.disp[t] & ~m.etf & ok)[0]; w = np.where((m.pool[t] | m.disp[t]) & ~m.etf & ok & np.isfinite(m.C[t]))[0]
    f = lambda k: (lambda x: x / np.sqrt((x * x).sum(0) + 1e-30))((lambda x: x - x.mean(0))(np.nan_to_num(R[:, k])))
    c = f(w).T @ f(q); c[w[:, None] == q[None]] = -1
    return w, q, c
