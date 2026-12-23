"""B228 第 6 類：日 K 級（只用日盤）。python research/b228/daily.py [final] → results/daily.json"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib as L  # noqa: E402

C = 0.0002


def load():
    rows = []
    for f in ("fm_1998-07-01.json", "fm_2006-01-01.json", "fm_2014-01-01.json", "fm_2021-01-01.json"):
        rows += json.load(open(os.path.join(HERE, "data", f)))["data"]
    d = pd.DataFrame(rows)
    d = d[d.contract_date.str.fullmatch(r"\d{6}") & (d.trading_session == "position") & (d.close > 0) & (d.open > 0)]
    d = d.drop_duplicates(["date", "contract_date"])
    cl = d.pivot(index="date", columns="contract_date", values="close")
    v = d.sort_values(["date", "volume"], ascending=[True, False]).drop_duplicates("date").set_index("date")
    # 月份只往後換（量最大的那個月；不會換回去）
    cur, ct = "", []
    for x in v.contract_date:
        cur = max(cur, x)
        ct.append(cur)
    k = d.set_index(["date", "contract_date"])
    out = pd.DataFrame([k.loc[(a, b), ["open", "max", "min", "close"]].tolist() if (a, b) in k.index else [np.nan] * 4 for a, b in zip(v.index, ct)], index=v.index, columns=list("ohlc")).assign(ct=ct).dropna()
    f = np.ones(len(out))
    for i in range(1, len(out)):
        a, b = out.ct.iloc[i - 1], out.ct.iloc[i]
        if a != b:
            p = out.index[i - 1]
            if b in cl.columns and cl.loc[p, b] > 0:
                f[:i] *= cl.loc[p, b] / cl.loc[p, a]
    for z in "ohlc":
        out[z] = out[z].to_numpy(float) * f
    return out


def sigs(x):
    o, h, l, c = (x[k].to_numpy(float) for k in "ohlc")
    s = pd.Series(c)
    ma = {n: s.rolling(n).mean().to_numpy() for n in (5, 20, 60, 120, 200)}
    d = s.diff()
    up2, dn2 = d.clip(lower=0).ewm(alpha=.5).mean(), (-d.clip(upper=0)).ewm(alpha=.5).mean()
    rsi = (100 * up2 / (up2 + dn2)).to_numpy()
    dn = np.zeros(len(c), int)
    up = np.zeros(len(c), int)
    for i in range(1, len(c)):
        dn[i] = dn[i - 1] + 1 if c[i] < c[i - 1] else 0
        up[i] = up[i - 1] + 1 if c[i] > c[i - 1] else 0
    lo = lambda n: c <= s.rolling(n).min().to_numpy()   # noqa: E731
    hi = lambda n: c >= s.rolling(n).max().to_numpy()   # noqa: E731
    th = np.maximum(.03, 2 * np.nan_to_num(L._atrp(h, l, c, 14, 60), nan=.015))
    i_, p_, t_, ci = L.zz(h, l, th)
    leg = np.zeros(len(c), int)
    for k in range(len(ci)):
        leg[ci[k]:] = -t_[k]
    conf = np.zeros(len(c), int)
    conf[ci] = -t_
    S = {}
    for T, tr in (("無", None), ("MA60", ma[60]), ("MA200", ma[200]), ("波浪段", leg)):
        a = np.ones(len(c), bool) if tr is None else (leg > 0 if T == "波浪段" else c > tr)
        b = np.ones(len(c), bool) if tr is None else (leg < 0 if T == "波浪段" else c < tr)
        for n in (2, 3, 4):
            S[f"大方向{T}上・連跌{n}天買"] = (a & (dn >= n), 1)
            S[f"大方向{T}下・連漲{n}天空"] = (b & (up >= n), -1)
        for n in (5, 10, 20):
            S[f"大方向{T}上・{n}天新低買"] = (a & lo(n), 1)
            S[f"大方向{T}上・{n}天新高追"] = (a & hi(n), 1)
            S[f"大方向{T}下・{n}天新高空"] = (b & hi(n), -1)
            S[f"大方向{T}下・{n}天新低追空"] = (b & lo(n), -1)
        for q in (5, 10, 20):
            S[f"大方向{T}上・RSI2<{q}買"] = (a & (rsi < q), 1)
            S[f"大方向{T}下・RSI2>{100 - q}空"] = (b & (rsi > 100 - q), -1)
    S["日K轉折確認順向多"], S["日K轉折確認順向空"] = (conf > 0, 1), (conf < 0, -1)
    return {k: (np.where(m & (np.arange(len(c)) > 210))[0], sd) for k, (m, sd) in S.items()}, ma


def run(x, idx, sd, hold, mode, stop):
    """訊號隔天開盤進；mode：N＝抱 hold 天收盤出；U＝第一次收盤賺錢就出（最多 hold 天）；M＝收盤站回／跌破 5 日線出"""
    o, h, l, c = (x[k].to_numpy(float) for k in "ohlc")
    m5 = pd.Series(c).rolling(5).mean().to_numpy()
    out, busy = [], -1
    for i in idx:
        j = i + 1
        if j >= len(c) or i < busy:
            continue
        e = o[j]
        r = None
        for q in range(j, min(j + hold, len(c))):
            if stop and q > j and sd * (o[q] / e - 1) <= -stop:
                r = sd * (o[q] / e - 1)
                break
            if stop and (sd * ((l[q] if sd > 0 else h[q]) / e - 1) <= -stop):
                r = -stop
                break
            if (mode == "U" and sd * (c[q] - e) > 0) or (mode == "M" and sd * (c[q] - m5[q]) > 0):
                r = sd * (c[q] / e - 1)
                break
        if r is None:
            q = min(j + hold, len(c)) - 1
            r = sd * (c[q] / e - 1)
        out.append((i, r - C))
        busy = q
    return np.array(out).reshape(-1, 2)


if __name__ == "__main__":
    x = load()
    yr = np.array([int(d[:4]) for d in x.index])
    print(len(x), x.index[0], x.index[-1])
    c, o = x.c.to_numpy(float), x.o.to_numpy(float)
    S, _ = sigs(x)
    rows = []
    for nm, (idx, sd) in S.items():
        for mode in "NUM":
            for hold in ((1, 2, 3, 5, 10, 20) if mode == "N" else (5, 10, 20)):
                for stop in (0, .02, .04):
                    r = run(x, idx, sd, hold, mode, stop)
                    if not len(r):
                        continue
                    y = yr[r[:, 0].astype(int)]
                    st = {}
                    for a, m in (("練習", (y >= 1999) & (y <= 2012)), ("複選", (y >= 2013) & (y <= 2019)), ("考試", y >= 2020)):
                        v = r[m, 1]
                        if len(v) > 5:
                            st[a] = [len(v), v.mean() * 100, (v > 0).mean(), v.mean() / v.std() * np.sqrt(len(v))]
                    rows.append({"sig": nm, "sd": sd, "mode": mode, "hold": hold, "stop": stop, **st})
    tr = [r for r in rows if "練習" in r and r["練習"][0] >= 60 and r["練習"][1] > .02]
    tr.sort(key=lambda r: -r["練習"][3])
    print("組合", len(rows))
    seen, k = set(), 0
    for r in tr:
        if r["sig"] in seen:
            continue
        seen.add(r["sig"])
        k += 1
        print(r["sig"], r["mode"], r["hold"], r["stop"], "練習", [round(float(v), 3) for v in r["練習"]])
        if k > 24:
            break
    json.dump(rows, open(os.path.join(HERE, "results", "daily.json"), "w"), ensure_ascii=False, default=float)
