"""B240：審查員的獨立程式（recheck_fut.py，資料、轉折、K 棒、逐筆模擬都是它自己寫的），把 PLAN 沒寫清楚的地方逐項切換，
看跟 fut.py 的差異是不是都能解釋、結論會不會變。
刺穿：R＝碰到一半就算刺穿、那根不能當場收回（審查員讀法）；M＝低點至少刺穿 0.15 ATR 才算，當場收回也算（fut.py）
梯：R＝停利停損永遠不超過進場價（審查員讀法）；M＝照梯往上推、可以鎖住獲利（fut.py，PLAN 第 4 節的本意）
振幅：R＝高減低、在高點確認那根量；M＝含跳空的真實波幅、在高點那根量（專案同一套）"""
import io, contextlib, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import recheck_fut as R

B = R.build()
h, l, c, piv, N = (np.array([B["H"][a:b].max() for a, b in zip(B["st"], B["en"])]), np.array([B["L"][a:b].min() for a, b in zip(B["st"], B["en"])]), B["C"][B["en"] - 1], B["piv"], B["N"])
pc = np.r_[c[0], c[:-1]]
tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
atrM = pd.Series(tr).rolling(14).mean().to_numpy()


def signals(pierce, amp):
    if pierce == "R" and amp == "R":
        return B["sigs"]
    A = atrM if amp == "M" else B["atr15"]
    out = []
    for q in range(1, len(piv)):
        anc, base = piv[q], piv[q - 1]
        d = 1 if anc["t"] == "H" else -1
        a, F = abs(anc["p"] - base["p"]), (anc["p"] + base["p"]) / 2
        A0 = A[anc["i"]] if amp == "M" else A[anc["ci"]]
        if not A0 > 0 or a < 3 * A0:
            continue
        lim = piv[q + 1]["ci"] if q + 1 < len(piv) else N - 1
        x, p0 = (l if d == 1 else h), None
        ext = np.inf
        for k in range(anc["i"] + 1, lim + 1):
            ext = min(ext, d * x[k])
            if ext <= d * base["p"]:
                break
            fresh = False
            if p0 is None and d * x[k] <= d * F - (.15 * A[k] if pierce == "M" else 0):
                p0, fresh = k, True
            if p0 is None or (pierce == "R" and fresh):
                continue
            if k - p0 > 8:
                break
            if d * c[k] > d * F:
                if k >= anc["ci"] and (pierce == "M" or d * F - ext >= .15 * A[k]):
                    out.append(dict(d=d, k=k, ext=float(d * ext), anchor_p=float(anc["p"]), atr=float(A[k])))
                break
    return out


src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "recheck_fut.py"), encoding="utf-8").read()
a, b = src.index("def simulate("), src.index("def t8(")
old = "if d * (Lv - entry) < 0 and d * (Lv - new) > 0:"
assert src.count(old) == 1
ns = dict(np=np, COST=R.COST)
exec(src[a:b].replace(old, "if d * (Lv - C[j]) < 0 and d * (Lv - new) > 0:"), ns)
SIM = {"R": R.simulate, "M": ns["simulate"]}

if __name__ == "__main__":
    T = pd.read_csv(os.path.join(R.ROOT, "research/b240/data/fut_trades.csv.gz"))
    sys.path.insert(0, os.path.join(R.ROOT, "research/b240"))
    import fut as F
    ts = F.load5().t.to_numpy()
    m = T[(T.rule == "T1") & (T.ex == "梯")]
    for nm, p, amp, ld in (("審查員原本", "R", "R", "R"), ("只改停利梯", "R", "R", "M"), ("只改刺穿", "M", "R", "R"), ("只改振幅", "R", "M", "R"), ("梯＋刺穿", "M", "R", "M"), ("三項都照 PLAN 本意", "M", "M", "M")):
        S = sorted(signals(p, amp), key=lambda s: s["k"])
        for d, w in ((1, "多"), (-1, "空")):
            t = pd.DataFrame(SIM[ld](B, [s for s in S if s["d"] == d]))
            o = m[m.s == d].copy()
            o["t"] = pd.to_datetime(ts[o.i.to_numpy()])
            t["t"] = pd.to_datetime(t.entry_t, unit="s")
            j = t.merge(o, on="t")
            print(f"{nm} {w}：{len(t)} 筆 勝率 {(t.net > 0).mean() * 100:.1f}% 每筆 {t.net.mean() * 100:+.4f}% 抱 {t.hours.mean():.1f}h｜fut.py {len(o)} 筆 {(o.y > 0).mean() * 100:.1f}% {o.y.mean() * 100:+.4f}%｜同一時間進場 {len(j)}，報酬相同 {(abs(j.net - j.y) < 1e-5).sum()}")
