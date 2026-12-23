"""B229 合成一條公式：每個轉折訊號算 18 個數字 → 岭回歸／淺樹，預測之後賺賠幾 U。
練習段用「留一段月份」交叉驗證挑模型，複選段（2024）看前 10%／20%。python research/b229/ml.py → results/ml.json"""
import json
import os
import sys

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import turn as T  # noqa: E402

KEYS = ["leg", "d60", "dd", "dma", "hl", "near", "rs", "rsi", "vr", "tail", "sess", "us", "vol", "dur", "so", "wait", "off", "slot"]
SIGS = ["早抓0.5U", "早抓1U", "等拉回0.5轉向", "拉回0.5就進", "假跌破站回"]
EXITS = {"1小時": (99., 12), "4小時": (99., 48)}


def mat(F):
    X = np.column_stack([np.asarray(F[k], float) for k in KEYS])
    return np.clip(np.nan_to_num(X), -50, 200)


def models():
    return {"岭回歸": lambda: make_pipeline(StandardScaler(), Ridge(alpha=300.)),
            "淺樹": lambda: HistGradientBoostingRegressor(max_depth=3, max_iter=80, learning_rate=.04, min_samples_leaf=150, l2_regularization=10., random_state=0)}


def target(cx, s, tg, tm):
    """停損轉折點外、不設停利、固定時間出場的報酬（扣成本），換算成幾 U"""
    b = cx["b"]
    x, _, _ = T.sim(b.o, b.h, b.l, b.c, cx["send"], s["i"], s["sd"], s["u"], s["ext"], tg, 0, tm, 0, False)
    return (x - T.COST) / s["u"]


def run(b, verbose=True):
    cx = T.ctx(b)
    sg = T.signals(cx)
    rows, keep = [], {}
    for tf in (5, 15, 30):
        for kd in SIGS:
            s = sg[f"{tf}分{kd}"]
            X, dt = mat(s["F"]), b.date[s["i"]]
            for en, (tg, tm) in EXITS.items():
                y = target(cx, s, tg, tm)
                tr = (dt >= "2021-07-01") & (dt < "2024") & ~np.isnan(y)
                if tr.sum() < 600:
                    continue
                mon = np.array([d[:7] for d in dt[tr]])
                um = np.unique(mon)
                fold = np.searchsorted(um, mon) * 6 // len(um)          # 6 段連續月份輪流留出來
                yt = np.clip(y[tr], -5, 5)
                for mn, mk in models().items():
                    cv = np.full(tr.sum(), np.nan)
                    for f in range(6):
                        a = fold != f
                        cv[~a] = mk().fit(X[tr][a], yt[a]).predict(X[tr][~a])
                    r = y[tr] * s["u"][tr] * T.L.P0
                    o = {"sig": f"{tf}分{kd}", "exit": en, "model": mn, "n": int(tr.sum()), "corr": float(np.corrcoef(cv, yt)[0, 1]), "all": float(r.mean())}
                    for q in (.8, .9):
                        k = cv >= np.quantile(cv, q)
                        z = r[k]
                        o[f"top{round((1 - q) * 100)}"] = [int(k.sum()), float(z.mean()), float((z > 0).mean()), float(z.mean() / z.std() * np.sqrt(len(z)))]
                    rows.append(o)
                    keep[(o["sig"], en, mn)] = (s, X, tr, yt, mk, tg, tm)
    rows.sort(key=lambda o: -o["top20"][3])
    return cx, sg, rows, keep


if __name__ == "__main__":
    b = T.L.load()
    cx, sg, rows, keep = run(b)
    print("模型數", len(rows), "相關中位", round(float(np.median([o["corr"] for o in rows])), 4), "最強 20% 每筆點數中位", round(float(np.median([o["top20"][1] for o in rows])), 1))
    fin = []
    for o in rows[:3]:                                                # 練習段最好的 3 個拿去 2024 看
        s, X, tr, yt, mk, tg, tm = keep[(o["sig"], o["exit"], o["model"])]
        m = mk().fit(X[tr], yt)
        ph = m.predict(X)
        cut = float(np.quantile(m.predict(X[tr]), .8))
        v = T.score(cx, s, {"tg": tg, "st": 0, "tm": tm, "md": 0}, "2024-01-01", "2025-01-01", mask=ph >= cut)
        print(o["sig"], o["exit"], o["model"], "相關", round(o["corr"], 3), "練習最強20%", [round(z, 2) for z in o["top20"]], "｜複選", {k: round(float(z), 3) for k, z in v.items() if k in ("n", "pts", "win", "be", "t", "pret")})
        fin.append({**o, "cut": cut, "val": v})
    for o in rows[-3:]:
        print("最差", o["sig"], o["exit"], o["model"], round(o["corr"], 3), [round(z, 2) for z in o["top20"]])
    json.dump({"rows": rows, "top": fin}, open(os.path.join(HERE, "results", "ml.json"), "w"), ensure_ascii=False, indent=0, default=float)
