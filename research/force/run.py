"""B186 力道分析回測（規則見 research/force/PLAN.md，跑之前 commit 07902c9）
python research/force/run.py → research/force/REPORT.md、results/summary.json、results/trades.csv（要先有 data/twii_d.csv、tx_d.csv）"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
from wave import force as F  # noqa: E402

DATA, RES = os.path.join(HERE, "data"), os.path.join(HERE, "results")
COST, N_BOOT, NCTRL, MAXH, START = 0.0002, 2000, 5, 20, 60
RNG = np.random.default_rng(20261214)
EXITS = ("E5", "E20", "ET")
EXN = {"E5": "抱 5 天", "E20": "抱 20 天", "ET": "到等幅目標（最多 20 天）"}
HALF = "2013-01-01"


def load(name: str) -> dict:
    d = pd.read_csv(os.path.join(DATA, name)).dropna(subset=["o", "h", "l", "c"])
    d = d[(d.h >= d.l) & (d.c > 0)].reset_index(drop=True)
    x = {k: d[k].to_numpy(float) for k in ("o", "h", "l", "c")}
    x["v"] = d["v"].to_numpy(float) if "v" in d else None
    x["dates"] = d.date.astype(str).str[:10].to_numpy()
    x["n"] = len(d)
    return x


def scan(x: dict, gap: float = F.GAP) -> dict:
    """每天收盤後：在不在「B 的位置」、出了哪些訊號 → {t: (setup, signals)}"""
    o, h, l, c, v = x["o"], x["h"], x["l"], x["c"], x["v"]
    piv = F.pivots(h, l, c)
    out = {}
    for t in range(START, x["n"] - 1):
        st = F.setup_at(piv, h, l, t, lo=0.382)                      # 第一、二版研究用 0.382（網站 12/14 起照用戶改成 0.3）
        if st:
            out[t] = (st, F.signals(o, h, l, c, v, t, st["s"], gap))
    return out


def exit_at(x: dict, t: int, s: int, rule: str, target: float):
    o, h, l, c, n = x["o"], x["h"], x["l"], x["c"], x["n"]
    if rule in ("E5", "E20"):
        j = t + (5 if rule == "E5" else 20)
        return (j, c[j]) if j < n else None
    for j in range(t + 1, min(t + MAXH, n - 1) + 1):
        if s < 0:
            if o[j] <= target:
                return j, o[j]
            if l[j] <= target:
                return j, target
        else:
            if o[j] >= target:
                return j, o[j]
            if h[j] >= target:
                return j, target
    j = t + MAXH
    return (j, c[j]) if j < n else None


def trades(x: dict, cand: dict, pick, rule: str, side: int) -> pd.DataFrame:
    rows, busy = [], -1
    for t in sorted(cand):
        st, sg = cand[t]
        if t < busy or st["s"] != side or not pick(sg):
            continue
        e = x["o"][t + 1]
        r = exit_at(x, t, side, rule, st["target"])
        if r is None:
            continue
        j, px = r
        rows.append({"t": t, "date": x["dates"][t], "s": side, "entry": e, "exit": px, "j": j, "sigs": "+".join(sg),
                     "A": st["A"], "L": st["L"], "B": st["B"], "ratio": st["ratio"], "target": st["target"],
                     "dist": side * (st["target"] - e) / e, "ret": side * (px - e) / e - COST, "pts": side * (px - e)})
        busy = j
    df = pd.DataFrame(rows)
    if len(df):
        df["year"] = df.date.str[:4]
        df["month"] = df.date.str[:7]
    return df


def controls(x: dict, tr: pd.DataFrame, rule: str) -> pd.DataFrame:
    dates, n = x["dates"], x["n"]
    years = np.array([d_[:4] for d_ in dates])
    rows = []
    for _, r in tr.iterrows():
        pool = np.where((years == r.year) & (np.arange(n) >= START) & (np.arange(n) < n - MAXH - 1))[0]
        if not len(pool):
            continue
        for t in RNG.choice(pool, size=NCTRL, replace=True):
            e = x["o"][t + 1]
            res = exit_at(x, int(t), int(r.s), rule, e * (1 + r.s * r.dist))
            if res is None:
                continue
            j, px = res
            rows.append({"ret": r.s * (px - e) / e - COST, "month": dates[t][:7]})
    return pd.DataFrame(rows)


def boot(real, plac, mr, mp):
    real, plac = np.asarray(real), np.asarray(plac)
    if len(real) < 10 or len(plac) < 10:
        return None
    ug = np.unique(np.r_[mr, mp])
    ir = {g: np.where(mr == g)[0] for g in ug}
    ip = {g: np.where(mp == g)[0] for g in ug}
    vals = []
    for _ in range(N_BOOT):
        pk = RNG.choice(ug, size=len(ug), replace=True)
        a = np.concatenate([ir[g] for g in pk])
        b = np.concatenate([ip[g] for g in pk])
        if len(a) and len(b):
            vals.append(real[a].mean() - plac[b].mean())
    vals = np.array(vals)
    lo, hi = np.quantile(vals, [0.025, 0.975])
    return {"est": float(real.mean() - plac.mean()), "lo": float(lo), "hi": float(hi),
            "p": float(max(2 * min((vals <= 0).mean(), (vals >= 0).mean()), 1 / N_BOOT))}


def bh(pv: dict) -> dict:
    ks = [k for k, v in pv.items() if v is not None]
    ps = np.array([pv[k] for k in ks])
    if not len(ps):
        return {}
    order = np.argsort(ps)
    q, prev, m = np.empty(len(ps)), 1.0, len(ps)
    for rank, i in reversed(list(enumerate(order, 1))):
        prev = min(prev, ps[i] * m / rank)
        q[i] = prev
    return {k: float(q[j]) for j, k in enumerate(ks)}


def summ(tr: pd.DataFrame) -> dict:
    if not len(tr):
        return {"n": 0}
    cum = tr.pts.cumsum().to_numpy()
    mdd = float(np.max(np.maximum.accumulate(np.r_[0, cum]) - np.r_[0, cum]))
    h1, h2 = tr[tr.date < HALF], tr[tr.date >= HALF]
    return {"n": int(len(tr)), "win": float((tr.ret > 0).mean()), "avg": float(tr.ret.mean()), "avg_pts": float(tr.pts.mean()),
            "sum_pts": float(tr.pts.sum()), "mdd_pts": mdd, "h1": float(h1.ret.mean()) if len(h1) else None, "n1": int(len(h1)),
            "h2": float(h2.ret.mean()) if len(h2) else None, "n2": int(len(h2))}


def evaluate(x: dict, cand: dict, pick, rule: str, side: int, with_ctrl: bool = True) -> tuple:
    tr = trades(x, cand, pick, rule, side)
    s = summ(tr)
    b = None
    if with_ctrl and len(tr):
        ct = controls(x, tr, rule)
        s["rand"] = float(ct.ret.mean()) if len(ct) else None
        # 隨機對照的前後兩段
        b = boot(tr.ret.to_numpy(), ct.ret.to_numpy(), tr.month.to_numpy(), ct.month.to_numpy()) if len(ct) else None
    return tr, s, b


def verdict(s: dict, b, q) -> str:
    if not s.get("n") or s["n"] < 15 or not b:
        return "△"
    if b["hi"] < 0:
        return "✗"
    halves_ok = all(v is not None and v > 0 for v in (s.get("h1"), s.get("h2")))
    if b["est"] > 0 and b["lo"] > 0 and q is not None and q < 0.05 and s["avg"] > 0 and halves_ok:
        return "✅"
    return "△"


def hers(sg):
    return any(k in sg for k in F.SIG_HERS)


def describe_legs(x: dict) -> dict:
    """描述：A→L→B（跌、彈）彈的比跌的少／多／相等，下一段跌破 L 的比例（事後看，不判 ✅）；上漲反過來"""
    piv = F.pivots(x["h"], x["l"], x["c"])
    out = {}
    for side, (ta, tb) in (("bear", ("H", "L")), ("bull", ("L", "H"))):
        cnt = {k: [0, 0] for k in ("prev", "flat", "cur")}
        for k in range(len(piv) - 3):
            A, Lp, B, N = piv[k], piv[k + 1], piv[k + 2], piv[k + 3]
            if A["t"] != ta:
                continue
            j = F.judge(abs(A["p"] - Lp["p"]), abs(B["p"] - Lp["p"]))
            brk = N["p"] < Lp["p"] if side == "bear" else N["p"] > Lp["p"]
            cnt[j][0] += 1
            cnt[j][1] += int(brk)
        out[side] = {k: {"n": v[0], "break": (v[1] / v[0]) if v[0] else None} for k, v in cnt.items()}
    return out


def shuffled_legs(x: dict, reps: int = 30) -> dict:
    """補充（看到結果才加的）：把每天的漲跌順序打亂（沒有任何規律的假資料），同樣算「下一段跌破前低」的比例＝純幾何會有多少"""
    rng = np.random.default_rng(1214)
    o, h, l, c = x["o"], x["h"], x["l"], x["c"]
    ret, hi, lo, op = np.diff(np.log(c)), np.log(h[1:] / c[1:]), np.log(l[1:] / c[1:]), np.log(o[1:] / c[:-1])
    agg = {s_: {k: [0, 0] for k in ("prev", "flat", "cur")} for s_ in ("bear", "bull")}
    for _ in range(reps):
        idx = rng.permutation(len(ret))
        lc = np.log(c[0]) + np.cumsum(ret[idx])
        cc = np.exp(np.r_[np.log(c[0]), lc])
        oo = np.r_[o[0], np.exp(np.log(cc[:-1]) + op[idx])]
        hh = np.maximum.reduce([np.r_[h[0], np.exp(lc + hi[idx])], cc, oo])
        ll = np.minimum.reduce([np.r_[l[0], np.exp(lc + lo[idx])], cc, oo])
        z = describe_legs({"h": hh, "l": ll, "c": cc})
        for s_ in z:
            for k in z[s_]:
                agg[s_][k][0] += z[s_][k]["n"]
                agg[s_][k][1] += round((z[s_][k]["break"] or 0) * z[s_][k]["n"])
    return {s_: {k: {"n": v[0] // reps, "break": v[1] / v[0] if v[0] else None} for k, v in d_.items()} for s_, d_ in agg.items()}


def main():
    os.makedirs(RES, exist_ok=True)
    res = {"plan": "research/force/PLAN.md", "leg": F.LEG, "tests": {}, "extra": {}}
    mk = {"twii": load("twii_d.csv"), "tx": load("tx_d.csv")}
    res["data"] = {k: {"first": v["dates"][0], "last": v["dates"][-1], "bars": v["n"]} for k, v in mk.items()}
    cands = {k: scan(v) for k, v in mk.items()}
    # 主要：加權、①②③任一、做空／做多 × 三種出場
    pv, tmp, all_tr = {}, {}, []
    for side in (-1, 1):
        for rule in EXITS:
            key = f"{'short' if side < 0 else 'long'}_{rule}"
            tr, s, b = evaluate(mk["twii"], cands["twii"], hers, rule, side)
            tmp[key], pv[key] = (s, b), (b["p"] if b else None)
            if len(tr):
                all_tr.append(tr.assign(test=key))
    qs = bh(pv)
    for k, (s, b) in tmp.items():
        res["tests"][k] = {**s, "boot": b, "q": qs.get(k), "verdict": verdict(s, b, qs.get(k))}
    if all_tr:
        pd.concat(all_tr).to_csv(os.path.join(RES, "trades.csv"), index=False)
    # 非主要
    ex = res["extra"]
    for sig in F.SIG_ALL:                                             # 每個訊號單獨（抱 20 天）
        for side in (-1, 1):
            _, s, b = evaluate(mk["twii"], cands["twii"], lambda sg, k=sig: k in sg, "E20", side)
            ex[f"sig_{sig}_{'short' if side < 0 else 'long'}"] = {**s, "boot": b}
    for g in (0.005, 0.02):                                           # 跳空門檻
        cg = scan(mk["twii"], gap=g)
        for side in (-1, 1):
            _, s, b = evaluate(mk["twii"], cg, hers, "E20", side)
            ex[f"gap{g:g}_{'short' if side < 0 else 'long'}"] = {**s, "boot": b}
    for side in (-1, 1):                                              # 台指期同樣 6 個
        for rule in EXITS:
            _, s, b = evaluate(mk["tx"], cands["tx"], hers, rule, side)
            ex[f"tx_{'short' if side < 0 else 'long'}_{rule}"] = {**s, "boot": b}
    for side in (-1, 1):                                              # 只看位置、不看訊號（B 的位置隨便哪天都進）
        _, s, b = evaluate(mk["twii"], cands["twii"], lambda sg: True, "E20", side)
        ex[f"nosig_{'short' if side < 0 else 'long'}"] = {**s, "boot": b}
    res["legs"] = {k: describe_legs(v) for k, v in mk.items()}
    res["legs_shuffled"] = {"twii": shuffled_legs(mk["twii"])}
    json.dump(res, open(os.path.join(RES, "summary.json"), "w"), ensure_ascii=False, indent=1, default=float)
    report(res)


def pct(v, nd=2):
    return "—" if v is None else f"{v * 100:+.{nd}f}%"


def row(name, s, b, q=None, vd=None):
    if not s.get("n"):
        return f"| {name} | 0 | | | | | | | | |" + (" |" if vd is not None else "")
    ci = f"{pct(b['est'])}（{pct(b['lo'])}～{pct(b['hi'])}）" if b else "筆數太少"
    tail = f" | {'' if q is None else f'{q:.3f}'} | {vd} |" if vd is not None else " |"
    return (f"| {name} | {s['n']} | {s['win']:.0%} | {pct(s['avg'])} | {s['avg_pts']:+,.0f} | {s['sum_pts']:+,.0f} | {s['mdd_pts']:,.0f} "
            f"| {pct(s.get('rand'))} | {ci} | {pct(s.get('h1'))}／{pct(s.get('h2'))}" + tail)


def report(res: dict):
    L = ["# 力道分析回測報告（B186，程式產生）", "",
         f"加權日 K {res['data']['twii']['first']}～{res['data']['twii']['last']}；台指期 {res['data']['tx']['first']}～{res['data']['tx']['last']}。規則見 PLAN.md（跑之前 commit）。",
         "點數＝加權指數點（台指期那幾列是台指期點）。扣來回 0.02%。「前／後半」＝2000–2012／2013–2026 每筆平均。", "",
         "## 主要檢定：加權、用戶的訊號（跳空、長紅／長黑、錘子線任一）", "",
         "| 做法 | 筆數 | 勝率 | 每筆 | 每筆點數 | 總點數 | 最大回落（點） | 隨便挑一天 | 差（95% 區間） | 前／後半 | q | 判定 |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, t in res["tests"].items():
        side, rule = k.split("_")
        L.append(row(f"{'做空' if side == 'short' else '做多'}・{EXN[rule]}", t, t["boot"], t["q"], t["verdict"]))
    ex = res["extra"]
    hdr = ["| 做法 | 筆數 | 勝率 | 每筆 | 每筆點數 | 總點數 | 最大回落（點） | 隨便挑一天 | 差（95% 區間） | 前／後半 |", "|---|---|---|---|---|---|---|---|---|---|"]
    L += ["", "## 非主要（只當線索）", "", "### 每個訊號單獨（加權、抱 20 天）", ""] + hdr
    for sig in F.SIG_ALL:
        for side in ("short", "long"):
            t = ex[f"sig_{sig}_{side}"]
            L.append(row(f"{F.SIG_NAME[sig]}・{'做空' if side == 'short' else '做多'}", t, t["boot"]))
    L += ["", "### 只看位置、不看訊號（加權、抱 20 天）", ""] + hdr
    for side in ("short", "long"):
        t = ex[f"nosig_{side}"]
        L.append(row(f"B 的位置就進・{'做空' if side == 'short' else '做多'}", t, t["boot"]))
    L += ["", "### 跳空門檻（加權、三個訊號任一、抱 20 天）", ""] + hdr
    for g in ("0.005", "0.02"):
        for side in ("short", "long"):
            t = ex[f"gap{g}_{side}"]
            L.append(row(f"跳空 {float(g):.1%}・{'做空' if side == 'short' else '做多'}", t, t["boot"]))
    L += ["", "### 台指期（三個訊號任一）", ""] + hdr
    for side in ("short", "long"):
        for rule in EXITS:
            t = ex[f"tx_{side}_{rule}"]
            L.append(row(f"台指期・{'做空' if side == 'short' else '做多'}・{EXN[rule]}", t, t["boot"]))
    L += ["", "## 描述：「彈的少＝空強」之後，下一段跌破前低的比例（事後看，不判 ✅）", "",
          "| 市場 | 方向 | 後一段 < 0.9 倍（前一段強） | 相等 | 後一段 > 1.1 倍（後一段強） |", "|---|---|---|---|---|"]
    for mk_, v in res["legs"].items():
        for side, nm in (("bear", "跌→彈→下一段跌破前低"), ("bull", "漲→拉回→下一段突破前高")):
            z = v[side]
            f = lambda k: f"{z[k]['break']:.0%}（{z[k]['n']} 次）" if z[k]["n"] else "—"   # noqa: E731
            L.append(f"| {'加權' if mk_ == 'twii' else '台指期'} | {nm} | {f('prev')} | {f('flat')} | {f('cur')} |")
    for side, nm in (("bear", "跌→彈→下一段跌破前低"), ("bull", "漲→拉回→下一段突破前高")):
        z = res["legs_shuffled"]["twii"][side]
        f = lambda k: f"{z[k]['break']:.0%}（平均 {z[k]['n']} 次）" if z[k]["n"] else "—"   # noqa: E731
        L.append(f"| 加權打亂順序的假資料（30 次平均，補充） | {nm} | {f('prev')} | {f('flat')} | {f('cur')} |")
    L += ["", "（補充，看到結果才加的）把加權每天的漲跌順序打亂、沒有任何規律的假資料，也有六成多：彈得少本來就離前低近、比較容易跌破，"
          "大部分是幾何，真的資料只多 5～7 個百分點。"]
    open(os.path.join(HERE, "REPORT.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
