"""只看找不找得到同伴，不看賺賠"""
from kit66 import *
m = world(); print("股票", m.S, "ETF", m.etf.sum(), "日期", m.dates[0], m.dates[-1], "處置", len(m.ev)); rows = []; cache = {}
last = m.T - 1
for r in m.ev.itertuples():
    t = min(r.i0 + 1, last)
    if r.i0 < 66 or not m.pool[r.i0 - 1, r.s] or t >= m.T: continue
    if t not in cache: cache[t] = corr_day(m, t)
    w, q, c = cache[t]; k = np.where(w == r.s)[0]
    if not len(k): rows.append((r.stock_id, r.start, None, None, None, None)); continue
    x = c[k[0]]; same = (m.sec[q] == m.sec[r.s]) & bool(m.sec[r.s]); o = np.argsort(-x)[:5]; a = x[same].max() if same.any() else np.nan
    b = np.nan_to_num(m.R[t - 59:t + 1][:, q[o]]).mean(1); z = np.nan_to_num(m.R[t - 59:t + 1, r.s]); rows.append((r.stock_id, r.start, a, x[o[0]], float(np.corrcoef(b, z)[0, 1]), [(str(m.sids[q[i]]), round(float(x[i]), 2)) for i in o]))
d = pd.DataFrame(rows, columns="sid start same all basket top".split()); d["yr"] = d.start.str[:4]
f = lambda g: pd.Series({"處置": len(g), "同產業≥.6": (g.same >= .6).mean(), "同產業≥.5": (g.same >= .5).mean(), "全市場≥.6": (g["all"] >= .6).mean(), "全市場≥.5": (g["all"] >= .5).mean(), "五檔平均≥.6": (g.basket >= .6).mean(), "五檔平均≥.5": (g.basket >= .5).mean()})
print(d.groupby("yr").apply(f).round(2).to_string()); print(f(d).round(2).to_string())
for s in ("6590", "7717", "4198", "6241", "6614", "3259", "7819"):
    for x in d[d.sid == s].tail(1).itertuples(): print(s, m.sec[m.col[s]], x.start, "同產業", x.same, "全市場", x.all, "五檔", x.basket, x.top)
    if not (d.sid == s).any(): print(s, "不在樣本", s in m.col, m.sec[m.col[s]] if s in m.col else "")
