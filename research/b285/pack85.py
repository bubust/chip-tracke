"""B285 跑圖練習的日 K 暖身檔：2022 起一天一列 [日期, 開, 高, 低, 收, 量]（前一晚夜盤＋當天日盤）→ regime-frontend/practice-daily.json
2024 起的開高低收用 watch_bt 的 5 分 K 合成（跟期交所一樣，而且沒有缺日子），量用 fut_daily（缺的寫 null）。
python research/b285/pack85.py <wave.db 路徑>"""
import json
import os
import sqlite3
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
FR = os.path.join(ROOT, "regime-frontend")
c = sqlite3.connect("file:" + sys.argv[1].replace("\\", "/") + "?mode=ro", uri=True)
F = {}
for d, s, *q in c.execute("SELECT date,sess,o,h,l,c,v FROM fut_daily WHERE date>='2021-12-25' ORDER BY date,sess"):
    F.setdefault(d, {})[s] = q
S = []                                                             # (日期, 夜盤, 開, 高, 低, 收)，舊→新
for fn in sorted(os.listdir(os.path.join(FR, "watch_bt"))):
    if fn == "index.json":
        continue
    for d, e in json.load(open(os.path.join(FR, "watch_bt", fn), encoding="utf-8")).items():
        for night, t0, px, v in e["s"]:
            op, hi, lo = None, -1e9, 1e9
            for i in range(0, len(v), 4):
                o = px + v[i]
                x = o + v[i + 3]
                op, hi, lo, px = o if op is None else op, max(hi, o, x, max(o, x) + v[i + 1]), min(lo, min(o, x) - v[i + 2]), x
            S.append((t0, d, night, op, hi, lo, px))
S.sort()
vol = lambda d: int(sum(q[4] or 0 for q in F[d].values())) if d in F and {"day", "night"} <= set(F[d]) else None      # noqa: E731
out = []
for d in sorted(F):
    if "2022-01-01" <= d < "2024-01-01" and "day" in F[d]:
        p = [F[d][k] for k in ("night", "day") if k in F[d]]
        out.append([d, round(p[0][0]), round(max(q[1] for q in p)), round(min(q[2] for q in p)), round(p[-1][3]), vol(d)])
pre = None
for t0, d, night, o, h, l, x in S:
    if night:
        pre = (o, h, l)
        continue
    if pre is None and "night" in F.get(d, {}):                     # 2024-01-02 的前一晚不在 watch_bt
        pre = F[d]["night"][:3]
    p = [q for q in (pre, (o, h, l)) if q]
    out.append([d, round(p[0][0]), round(max(q[1] for q in p)), round(min(q[2] for q in p)), round(x), vol(d)])
    pre = None
bad = [(r, F[r[0]]) for r in out if r[0] >= "2024" and r[0] in F and "day" in F[r[0]] and (r[4] != F[r[0]]["day"][3] or ("night" in F[r[0]] and (r[2] != max(F[r[0]]["day"][1], F[r[0]]["night"][1]) or r[3] != min(F[r[0]]["day"][2], F[r[0]]["night"][2]))))]
json.dump(out, open(os.path.join(FR, "practice-daily.json"), "w"), separators=(",", ":"))
print(len(out), out[0], out[-1], "跟期交所不同的", len(bad), bad[:2], os.path.getsize(os.path.join(FR, "practice-daily.json")) // 1024, "KB")
