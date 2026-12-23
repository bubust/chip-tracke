"""B227 台指期 5 分 K（B226 抓的 tx5.csv.gz）→ 換月調整 → 15／60 分 K、全盤日 K。純函式，規則見 PLAN.md
tx5.csv.gz 不在 git：git show e000422:research/b226/data/tx5.csv.gz > research/b227/data/tx5.csv.gz"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
from wave import futdata as FD  # noqa: E402


def load5(path=None):
    d = pd.read_csv(path or os.path.join(HERE, "data", "tx5.csv.gz")).dropna()
    d = d.sort_values("ts").drop_duplicates("ts").reset_index(drop=True)
    t = pd.to_datetime(d.ts, unit="s", utc=True).dt.tz_convert("Asia/Taipei").dt.tz_localize(None)
    hm = (t.dt.hour * 60 + t.dt.minute).to_numpy()
    # 換月：每月第三個星期三（遇假日順延）13:30 換到下一個月份
    day = t.dt.normalize()
    rolls = []
    days = pd.DatetimeIndex(sorted(day[(hm >= 525) & (hm < 825)].unique()))
    for ym in sorted(set(zip(days.year, days.month))):
        first = pd.Timestamp(ym[0], ym[1], 1)
        third = first + pd.Timedelta(days=(2 - first.weekday()) % 7 + 14)
        s = days[days >= third]
        if len(s):
            rolls.append(s[0])
    px = d[["o", "h", "l", "c"]].to_numpy(float)
    fac, info = np.ones(len(d)), []
    pos = {k: i for i, k in enumerate(t)}
    for r in rolls:
        a, b = pos.get(r + pd.Timedelta(hours=13, minutes=25)), pos.get(r + pd.Timedelta(hours=13, minutes=30))
        if a is None or b is None:
            info.append((str(r.date()), None))
            continue
        k = px[b, 0] / px[a, 3]
        fac[: a + 1] *= k
        info.append((str(r.date()), round((k - 1) * 1e4, 1)))
    d[["o", "h", "l", "c"]] = px * fac[:, None]
    return d, info


class M:
    """15 分 K：numpy 陣列（simulate 逐根讀比 DataFrame 快很多）"""

    def __init__(s, **k):
        s.__dict__.update(k)

    def __len__(s):
        return len(s.c)


def build(path=None):
    d, info = load5(path)
    rows = list(zip(d.ts.astype(int), d.o, d.h, d.l, d.c, d.v))
    out = {}
    for tf in (15, 60):
        b = FD.agg_bars(rows, "TX", tf)
        ts = np.array([x["time"] for x in b])
        t = pd.to_datetime(ts, unit="s", utc=True).tz_convert("Asia/Taipei").tz_localize(None)
        out[tf] = dict(ts=ts, t=t, **{k: np.array([x[n] for x in b], float) for k, n in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"), ("v", "volume"))})
    m = out[15]
    hm = m["t"].hour * 60 + m["t"].minute
    isday = (hm >= 525) & (hm < 825)
    cal = pd.DatetimeIndex(sorted(set(m["t"][isday].normalize())))
    # 夜盤算下一個交易日：15:00 之後 → 今天之後第一個有日盤的日子；00:00～05:00 → 今天（含）之後第一個
    d0 = m["t"].normalize()
    k = np.where(hm >= 900, cal.searchsorted(d0, side="right"), cal.searchsorted(d0, side="left"))
    ok = k < len(cal)
    for key in m:
        m[key] = m[key][ok]
    dn = k[ok]
    m15 = M(o=m["o"], h=m["h"], l=m["l"], c=m["c"], v=m["v"], ts=m["ts"], day_of=dn, isday=np.asarray(isday)[ok], cal=cal,
            date=np.array([str(x)[:16] for x in m["t"]]), day=np.array([str(cal[j].date()) for j in dn]))
    st = np.r_[0, np.where(np.diff(dn))[0] + 1]
    en = np.r_[st[1:] - 1, len(dn) - 1]
    daily = M(o=m15.o[st], h=np.maximum.reduceat(m15.h, st), l=np.minimum.reduceat(m15.l, st), c=m15.c[en], first=st, last=en)
    h60 = out[60]
    # 這根 60 分 K 收完時對應到哪一根 15 分 K
    ends = np.r_[h60["ts"][1:], h60["ts"][-1] + 3600]
    k60 = np.searchsorted(m15.ts, ends, side="left") - 1
    return m15, daily, h60, k60, info


if __name__ == "__main__":
    m15, daily, h60, k60, info = build()
    print("15 分 K", len(m15), m15.date[0], m15.date[-1], "交易日", len(daily), "60 分 K", len(h60["c"]))
    print("換月", len(info), "沒有的", [x for x in info if x[1] is None], "最大", sorted((x for x in info if x[1]), key=lambda x: -abs(x[1]))[:5])
    for j in range(-6, 0):
        print(m15.day[daily.last[j]], *(round(float(getattr(daily, k)[j])) for k in "ohlc"))
