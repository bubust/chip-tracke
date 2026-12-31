"""B285 跑圖練習的資料：台指期近月 5 分 K＋成交量（2020-03-02～2026-12-22 白天）→ regime-frontend/practice_bars/YYYY-MM.json，
日 K（2019 起，一天一列 [日期, 開, 高, 低, 收, 量]，第 7 欄 1＝不出題的日子）→ regime-frontend/practice-daily.json
python research/b285/pack85.py <wave.db（要有 fut_daily）> <tx5_all.csv.gz（ts,o,h,l,c,v）>
整理規則：
1. 結算日白天只留到 13:30（後面 15 分鐘是下個月的價）
2. 5 分 K 的最高／最低超出期交所公布的那一盤（價差單留下的假影線）→ 那一根縮回前後兩根的範圍，縮完要跟期交所一樣
3. 前一晚或白天缺一大段、整天鎖漲跌停的日子：5 分 K 不放、不出題，日 K 用期交所的"""
import csv
import gzip
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from wave.bigday import is_settle  # noqa: E402

FR = os.path.join(ROOT, "regime-frontend")
OUT, LAST, FIRST_D = os.path.join(FR, "practice_bars"), "2026-12-22", "2019-01-01"
TW = timezone(timedelta(hours=8))

F = {}
with sqlite3.connect("file:" + sys.argv[1].replace("\\", "/") + "?mode=ro", uri=True) as c:
    for d, s, k, *q in c.execute("SELECT date,sess,contract,o,h,l,c,v FROM fut_daily WHERE date>=? AND date<=? AND o>0 ORDER BY date", (FIRST_D, LAST)):
        F.setdefault(d[:10], {})[s] = [round(x) for x in q] + [k]
S = {}                                                             # (日期, 晚上?) → {第幾根: [開, 高, 低, 收, 量]}
with gzip.open(sys.argv[2], "rt") as f:
    for r in csv.DictReader(f):
        t = datetime.fromtimestamp(int(r["ts"]), TW)
        m = t.hour * 60 + t.minute
        if 525 <= m < 825:
            k, i = (t.strftime("%Y-%m-%d"), 0), (m - 525) // 5
        elif m >= 900 or m < 300:
            k, i = ((t - timedelta(hours=5)).strftime("%Y-%m-%d"), 1), ((m - 900) % 1440) // 5
        else:
            continue
        S.setdefault(k, {})[i] = [round(float(r[x])) for x in "ohlcv"]
sat = sorted(d for d, n in S if not n and d not in F and datetime.fromisoformat(d).weekday() >= 5)      # 殘缺的測試星期六
days = sorted({d for d, n in S if not n and d not in sat and d <= LAST} | {d for d, e in F.items() if d >= "2020-03-02" and "day" in e})
settle = {d for i, d in enumerate(days) if is_settle(d, days[max(0, i - 25):i])}
for d in settle:
    S[d, 0] = {i: b for i, b in S.get((d, 0), {}).items() if i < 57}

skip, fixed, other = {}, [], []
# 沒有超出當天範圍、日資料看不出來的假影線：量沒放大、收盤沒動，單獨凸出 0.8%（跟 2. 同一種）。其他凸出的都有放量，是真的行情
S["2021-08-02", 0][7][1] = max(S["2021-08-02", 0][7][0], S["2021-08-02", 0][6][1], S["2021-08-02", 0][8][1])
for pre, d in zip([None] + days, days):
    a, n = S.get((d, 0), {}), S.get((pre, 1), {}) if pre else {}
    tail = [a[i] for i in sorted(a)[-5:]]
    lock = bool(tail) and all(b[1] == b[2] for b in tail)          # 鎖漲跌停：後面沒有成交
    why = "鎖死" if a and sum(b[1] > b[2] for b in a.values()) < 20 else "白天" if 0 not in a or (len(a) < 55 and not lock) else "晚上" if 0 not in n or len(n) < 150 else None
    if why:
        skip[d] = f"{why} {len(a)}／{len(n)} 根"
        continue
    for x, s, k in ((n, "night", pre), (a, "day", d)):
        o = F.get(d, {}).get(s)
        if not o or abs(x[0][0] - o[0]) > 2:                       # 期交所沒有那列，或那列是別的月份（開盤價不同）：不能比
            other.append((d, s))
            continue
        for j, f, g in ((1, max, min), (2, min, max)):
            top = f(b[j] for b in x.values())
            if abs(top - o[j]) <= 2 or f(top, o[j]) == o[j]:
                continue
            for i in [i for i, b in x.items() if f(b[j], o[j]) == b[j] != o[j]]:
                b, was = x[i], x[i][j]
                b[j] = g(b[j], f([b[0], b[3]] + [x[z][j] for z in (i - 1, i + 1) if z in x]))
                fixed.append((d, s, i, was, b[j]))
        now = [x[min(x)][0], max(b[1] for b in x.values()), min(b[2] for b in x.values()), x[max(x)][3]]
        if any(abs(u - v) > 2 for u, v in zip(now, o)):
            print("  跟期交所不同", d, s, now, o)


def pack(q, d, night):
    """跟 wave/watch.py 的 pack 一樣的格式；中間漏的補上一根收盤、量 0"""
    t0 = int(datetime.fromisoformat(d).replace(hour=15 if night else 8, minute=0 if night else 45, tzinfo=TW).timestamp())
    x = c0 = q[0][0]
    f, v = [], []
    for i in range(max(q) + 1):
        o, h, l, z, w = q.get(i, [x, x, x, x, 0])
        h, l = max(h, o, z), min(l, o, z)
        f += [o - x, h - max(o, z), min(o, z) - l, z - o]
        v.append(w)
        x = z
    return [night, t0, c0, f], v


months, rows = {}, []
for d, e in sorted(F.items()):
    if d < days[0] and "day" in e:
        p = [e[k] for k in ("night", "day") if k in e]
        rows.append([d, p[0][0], max(q[1] for q in p), min(q[2] for q in p), p[-1][3], sum(q[4] for q in p)])
for pre, d in zip([None] + days, days):
    if d in skip:
        p = [F[d][k] for k in ("night", "day") if k in F[d]]
        rows.append([d, p[0][0], max(q[1] for q in p), min(q[2] for q in p), p[-1][3], sum(q[4] for q in p), 1])
        continue
    n, a = S[pre, 1], S[d, 0]
    b = [*n.values(), *a.values()]
    rows.append([d, n[0][0], max(x[1] for x in b), min(x[2] for x in b), a[max(a)][3], sum(x[4] for x in b)])
    for k, night, q in ((pre, 1, n), (d, 0, a)):
        s, v = pack(q, k, night)
        m = months.setdefault(k[:7], {}).setdefault(k, {"s": [], "v": []})
        m["s"].insert(0 if not night else len(m["s"]), s)
        m["v"].insert(0 if not night else len(m["v"]), v)
os.makedirs(OUT, exist_ok=True)
tot = 0
for m, e in sorted(months.items()):
    p = os.path.join(OUT, m + ".json")
    with open(p, "w", newline="\n") as f:
        json.dump(dict(sorted(e.items())), f, separators=(",", ":"))
    tot += os.path.getsize(p)
with open(os.path.join(FR, "practice-daily.json"), "w", newline="\n") as f:
    json.dump(rows, f, separators=(",", ":"))
print(len(months), "個月", round(tot / 1e6, 2), "MB；日 K", len(rows), rows[0], rows[-1], os.path.getsize(os.path.join(FR, "practice-daily.json")) // 1024, "KB")
print("不出題", skip)
print("縮回的假影線", fixed)
print("期交所那列沒有或是別的月份、沒比到", len(other), other)
print("丟掉的星期六", sat, "結算日", len(settle))
