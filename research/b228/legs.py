"""B228 第一部分：每段波浪多長、確認之後還剩多少（PLAN.md）：python research/b228/legs.py → results/legs.json"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lib as L  # noqa: E402

Q = (25, 50, 75, 90)


def legs(b, tf):
    x = L.daily(b) if tf == "D" else L.agg(b, tf)
    th = L.theta(x, "small" if tf == "D" else L.DEG[tf])
    i, p, t, ci = L.zz(x.h, x.l, th)
    size = np.abs(p[1:] / p[:-1] - 1) * 100
    dur = (x.end[i[1:]] - x.end[i[:-1]]) * 5 / 60                      # 交易小時
    # 第 k 個轉折在 ci[k] 收盤才看得出來 → 這一段是 k→k+1，還剩 p[k+1] 對 c[ci[k]]
    sd = -t[:-1]
    ent = x.c[ci[:-1]]
    left = sd * (p[1:] / ent - 1) * 100
    used = sd * (ent / p[:-1] - 1) * 100
    return {"size": size, "dur": dur, "left": left, "used": used, "sd": sd, "th": th[ci[:-1]] * 100, "td": (x.end[ci[:-1]]), "ratio": size[1:] / size[:-1]}


def pc(v, k=1.0):
    return [round(float(np.percentile(v, q)) * k, 2) for q in Q]


if __name__ == "__main__":
    print("轉折跟網站一致", L.check_zz())
    b = L.load()
    fk = [L.fake(b, s) for s in range(20)]
    out = {}
    for tf in (15, 30, 60, "D"):
        r = legs(b, tf)
        z = [legs(x, tf) for x in fk]
        f = lambda k, q: round(float(np.mean([np.percentile(y[k], q) for y in z])), 2)   # noqa: E731
        yrs = np.array([b.date[j][:4] for j in r["td"]])
        o = {"段數": len(r["size"]), "平均一段％[25,50,75,90]": pc(r["size"]), "點數(37,800)": [round(v * 378) for v in pc(r["size"])], "交易小時": pc(r["dur"]),
             "確認時已走％": pc(r["used"]), "確認後還剩％": pc(r["left"]), "確認後還剩點": [round(v * 378) for v in pc(r["left"])],
             "確認後平均還剩％": round(float(r["left"].mean()), 3), "假行情平均還剩％": round(float(np.mean([y["left"].mean() for y in z])), 3),
             "假行情範圍": [round(float(v), 3) for v in np.percentile([y["left"].mean() for y in z], [2.5, 97.5])],
             "剩不到0.1％的比例": round(float((r["left"] < 0.1).mean()), 3), "段長中位 假行情": f("size", 50), "還剩中位 假行情": f("left", 50),
             "上漲段中位％": round(float(np.median(r["size"][r["sd"] > 0])), 2), "下跌段中位％": round(float(np.median(r["size"][r["sd"] < 0])), 2),
             "上漲段時間": round(float(np.median(r["dur"][r["sd"] > 0])), 1), "下跌段時間": round(float(np.median(r["dur"][r["sd"] < 0])), 1),
             "這段÷上一段中位": round(float(np.median(r["ratio"])), 2), "分年中位％": {y: round(float(np.median(r["size"][yrs == y])), 2) for y in sorted(set(yrs))},
             "分年中位點(當年價不換算→換 37,800)": {y: round(float(np.median(r["size"][yrs == y])) * 378) for y in sorted(set(yrs))}}
        out[str(tf)] = o
        print("==", tf)
        for k, v in o.items():
            print("  ", k, v)
    json.dump(out, open(os.path.join(HERE, "results", "legs.json"), "w"), ensure_ascii=False, indent=1)
