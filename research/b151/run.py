"""B151 產業輪動四象限回測（規則見 PLAN.md，跑完不改）
python research/b151/run.py [資料夾]  → REPORT.md、results/b151.json"""
import csv
import gzip
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
from sector.engine import calc_sector_index  # noqa: E402

DATA = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "data")
COST = 0.001425 * 2 + 0.003 + 0.001 * 2          # 來回約 0.785%（同 research/best）
BAD, IPO_SKIP, MIN_MEM, COOL, MIN_N, NB, NCTRL = 0.11, 5, 5, 10, 30, 2000, 5
H_MAIN, HS = 10, (5, 10, 20)
IS_END = 2023
QN = {"UR": "右上 強勢加速", "UL": "左上 反彈修復", "LR": "右下 短多長弱", "LL": "左下 雙弱"}
rng = np.random.default_rng(151)


# ── 資料 ────────────────────────────────────────────────────────────────
def load():
    adj = pd.read_csv(os.path.join(DATA, "adj.csv.gz"), dtype={"date": str}).set_index("date").sort_index()
    adj.columns = [str(c) for c in adj.columns]
    sec = {}
    with open(os.path.join(DATA, "sectors.csv"), encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["stock_id"] in adj.columns:
                sec.setdefault(r["sector_id"], []).append(r["stock_id"])
    return adj, sec


def clean_returns(adj):
    pct = adj.pct_change()
    pct[pct.abs() > BAD] = np.nan                                       # 減資、恢復交易造成的跳點
    first = adj.notna().idxmax()
    pos = {d: i for i, d in enumerate(adj.index)}
    for s, d in first.items():                                          # 上市後前 5 天不算
        i = pos[d]
        pct.iloc[i:i + IPO_SKIP + 1, pct.columns.get_loc(s)] = np.nan
    return pct


def sector_index(pct, sec):
    """等權平均（同網站 calc_sector_index）；有資料的成份股 < 5 檔那天＝無效"""
    ret, ok = {}, {}
    for s, ids in sec.items():
        sub = pct[ids]
        ret[s] = sub.mean(axis=1, skipna=True)
        ok[s] = sub.notna().sum(axis=1) >= MIN_MEM
    R, OK = pd.DataFrame(ret), pd.DataFrame(ok)
    R = R.where(OK)
    idx = (1 + R.fillna(0)).cumprod()
    return R, OK, idx


def check_site(adj, sec):
    """拿一個產業、沒有被清掉的那段，跟網站 calc_sector_index 的每日報酬比"""
    s = max(sec, key=lambda k: len(sec[k]))
    ids = sec[s][:20]
    sub = adj[ids].dropna(how="any").iloc[-120:]
    if len(sub) < 30:
        return None
    pd_ = {i: pd.DataFrame({"date": sub.index, "close": sub[i].values}) for i in ids}
    site = calc_sector_index(pd_, lookback=10_000).set_index("date")["return_1d"].iloc[1:]
    mine = sub.pct_change().mean(axis=1).iloc[1:]
    return float((site - mine).abs().max())


# ── 狀態 ────────────────────────────────────────────────────────────────
def window_ok(OK, n):
    return OK.astype(float).rolling(n).min().fillna(0).astype(bool)


def states(idx, OK):
    r5 = (idx / idx.shift(5) - 1).where(window_ok(OK, 5))
    r20 = (idx / idx.shift(20) - 1).where(window_ok(OK, 20))
    q = pd.DataFrame(np.where(r5 > 0, np.where(r20 > 0, "UR", "LR"), np.where(r20 > 0, "UL", "LL")), index=idx.index, columns=idx.columns)
    q = q.where(r5.notna() & r20.notna())
    return r5, r20, q


def forward(idx, OK, H):
    """第 t 天訊號 → t+1 收盤買、t+1+H 收盤賣"""
    f = idx.shift(-(1 + H)) / idx.shift(-1) - 1
    good = window_ok(OK, H).shift(-(1 + H)).fillna(False).astype(bool)
    return f.where(good)


def events(cond):
    """第一天符合、同產業 10 個交易日內不重複 → [(t 位置, 產業)]"""
    out = []
    C = cond.fillna(False).values.astype(bool)
    for j, s in enumerate(cond.columns):
        last = -10 ** 9
        prev = False
        for i in range(len(C)):
            c = C[i, j]
            if c and not prev and i - last >= COOL:
                out.append((i, s))
                last = i
            prev = c
    return out


# ── 對照、統計 ──────────────────────────────────────────────────────────
def measure(ev, F, years):
    """每筆：真報酬、隨機 5 個其他產業（同一天）、同產業同一年隨機 5 天"""
    cols = list(F.columns)
    Fv = F.values
    rows = []
    for i, s in ev:
        j = cols.index(s)
        f = Fv[i, j]
        if np.isnan(f):
            continue
        others = [k for k in range(len(cols)) if k != j and not np.isnan(Fv[i, k])]
        if len(others) < NCTRL:
            continue
        cs = Fv[i, rng.choice(others, NCTRL, replace=False)].mean()
        same = np.where((years == years[i]) & ~np.isnan(Fv[:, j]))[0]
        ct = Fv[rng.choice(same, NCTRL), j].mean() if len(same) else np.nan
        rows.append({"i": int(i), "s": s, "f": float(f), "xs": float(f - cs), "xt": float(f - ct)})
    return rows


def boot(rows, key, months):
    if not rows:
        return None
    by = {}
    for r in rows:
        by.setdefault(months[r["i"]], []).append(r[key])
    ks = list(by)
    arr = [np.array(by[k]) for k in ks]
    means = []
    for _ in range(NB):
        pick = rng.integers(0, len(ks), len(ks))
        v = np.concatenate([arr[p] for p in pick])
        means.append(v.mean())
    m = np.array(means)
    mean = float(np.mean([r[key] for r in rows]))
    p = float(min(1.0, 2 * min((m <= 0).mean(), (m >= 0).mean())))
    return {"mean": mean, "lo": float(np.percentile(m, 2.5)), "hi": float(np.percentile(m, 97.5)), "p": max(p, 1 / NB)}


def bh(ps):
    n = len(ps)
    order = np.argsort(ps)
    q = np.empty(n)
    prev = 1.0
    for rank, k in reversed(list(enumerate(order, 1))):
        prev = min(prev, ps[k] * n / rank)
        q[k] = prev
    return q.tolist()


def summ(rows, months, years, want=+1):
    if not rows:
        return {"n": 0}
    xs, xt = boot(rows, "xs", months), boot(rows, "xt", months)
    f = np.array([r["f"] for r in rows])
    yr = {}
    for r in rows:
        yr.setdefault(int(years[r["i"]]), []).append(r["xs"])
    yr = {y: {"n": len(v), "xs": float(np.mean(v))} for y, v in sorted(yr.items())}
    agree = sum(1 for v in yr.values() if np.sign(v["xs"]) == want)
    return {"n": len(rows), "f": float(f.mean()), "net": float(f.mean() - COST), "win": float((f > 0).mean()),
            "xs": xs, "xt": xt, "years": yr, "agree": agree, "nyears": len(yr)}


def verdict(s, want, q):
    if s.get("n", 0) < MIN_N:
        return "樣本太少"
    x = s["xs"]
    good = (x["mean"] * want > 0 and (x["lo"] > 0 if want > 0 else x["hi"] < 0) and q < 0.05 and s["agree"] * 2 > s["nyears"]
            and (s["net"] > 0 if want > 0 else True))
    bad = x["mean"] * want < 0 and (x["hi"] < 0 if want > 0 else x["lo"] > 0) and q < 0.05
    return "✅" if good else "✗" if bad else "△"


# ── 主程式 ──────────────────────────────────────────────────────────────
def main():
    adj, sec = load()
    pct = clean_returns(adj)
    R, OK, idx = sector_index(pct, sec)
    diff = check_site(adj, sec)
    r5, r20, q = states(idx, OK)
    q5 = q.shift(5)
    d5, d20 = r5 - r5.shift(5), r20 - r20.shift(5)
    dates = list(idx.index)
    years = np.array([int(d[:4]) for d in dates])
    months = np.array([d[:6] for d in dates])
    F = {H: forward(idx, OK, H) for H in HS}
    first_ok = q.notna().any(axis=1).idxmax()

    hyp = {"H1": ("5 天前右下 → 現在右上", (q5 == "LR") & (q == "UR"), +1),
           "H2": ("5 天前左上 → 現在右上", (q5 == "UL") & (q == "UR"), +1),
           "H3": ("剛進左下（5 天前不在左下）", (q5.notna()) & (q5 != "LL") & (q == "LL"), -1),
           "H4": ("5 天前右上 → 現在左上", (q5 == "UR") & (q == "UL"), -1)}
    out = {"data": {"days": len(dates), "from": dates[0], "to": dates[-1], "first_state": first_ok, "stocks": int(adj.shape[1]),
                    "sectors": len(sec), "site_check_maxdiff": diff, "cost": COST}, "primary": {}, "secondary_H": {}}
    prim = {}
    for k, (nm, cond, want) in hyp.items():
        ev = events(cond)
        for H in HS:
            rows = measure(ev, F[H], years)
            s = summ(rows, months, years, want)
            s.update(name=nm, want=want)
            if H == H_MAIN:
                prim[k] = s
            else:
                out["secondary_H"][f"{k}_H{H}"] = s
    qs = bh([prim[k]["xs"]["p"] if prim[k].get("n") else 1.0 for k in hyp])
    for (k, s), qq in zip(prim.items(), qs):
        s["q"] = qq
        s["verdict"] = verdict(s, s["want"], qq)
    out["primary"] = prim

    # 探索：樣本內兩張表
    ins = years <= IS_END
    def tbl(conds):
        res = {}
        for name, cond in conds.items():
            ev = [e for e in events(cond) if ins[e[0]]]
            rows = measure(ev, F[H_MAIN], years)
            res[name] = summ(rows, months, years, +1) if rows else {"n": 0}
        return res
    QS = ["UR", "UL", "LR", "LL"]
    tA = tbl({f"{a}>{b}": (q5 == a) & (q == b) for a in QS for b in QS})
    tB = tbl({f"{b}|r5{'↑' if u else '↓'}r20{'↑' if v else '↓'}": (q == b) & ((d5 > 0) == u) & ((d20 > 0) == v) & d5.notna() & d20.notna()
              for b in QS for u in (True, False) for v in (True, False)})
    out["explore"] = {"A": tA, "B": tB}
    cand = [(k, s) for t in (tA, tB) for k, s in t.items() if s.get("n", 0) >= MIN_N and s["xs"]["lo"] > 0]
    cand.sort(key=lambda x: -x[1]["xs"]["mean"])
    picks = [k for k, _ in cand[:2]]
    out["picks"] = picks

    # 樣本外：只跑一次
    oos = {}
    def cond_of(k):
        if ">" in k:
            a, b = k.split(">")
            return (q5 == a) & (q == b)
        b, rest = k.split("|")
        u, v = rest[2] == "↑", rest[6] == "↑"
        return (q == b) & ((d5 > 0) == u) & ((d20 > 0) == v) & d5.notna() & d20.notna()
    for k in picks:
        ev = [e for e in events(cond_of(k)) if not ins[e[0]]]
        rows = measure(ev, F[H_MAIN], years)
        oos[k] = summ(rows, months, years, +1)
    qs = bh([oos[k]["xs"]["p"] if oos[k].get("n") else 1.0 for k in picks]) if picks else []
    for k, qq in zip(picks, qs):
        oos[k]["q"] = qq
        oos[k]["verdict"] = verdict(oos[k], +1, qq)
    out["oos"] = oos

    # 現在每個象限的平均（全期間，給網站說明參考，非主要）
    base = {}
    for b in QS:
        ev = events(q == b)
        rows = measure(ev, F[H_MAIN], years)
        base[b] = summ(rows, months, years, +1)
    out["by_quadrant"] = base
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    json.dump(out, open(os.path.join(HERE, "results", "b151.json"), "w"), ensure_ascii=False, indent=1, default=float)
    report(out)
    return out


def pc(x):
    return "—" if x is None else f"{x * 100:+.2f}%"


def line(k, s):
    if not s.get("n"):
        return f"| {k} | 0 | — | — | — | — | — | — |"
    x, t = s["xs"], s["xt"]
    return (f"| {k} | {s['n']} | {pc(s['f'])} | {pc(s['net'])} | {pc(x['mean'])}（{pc(x['lo'])}～{pc(x['hi'])}） | "
            f"{pc(t['mean'])}（{pc(t['lo'])}～{pc(t['hi'])}） | {s['agree']}/{s['nyears']} | {s.get('verdict', '')} |")


def qname(k):
    if ">" in k:
        a, b = k.split(">")
        return f"{QN[a][:2]}→{QN[b][:2]}"
    b, rest = k.split("|")
    return f"{QN[b][:2]} 5日{rest[2]} 20日{rest[6]}"


def report(o):
    d = o["data"]
    L = [f"# B151 產業輪動四象限回測報告（程式產生）", "",
         f"資料：{d['from']}～{d['to']}（{d['days']} 天，象限從 {d['first_state']} 起有值）、{d['stocks']} 檔、{d['sectors']} 個產業；"
         f"跟網站 calc_sector_index 每日報酬最大差 {d['site_check_maxdiff']}；成本來回 {d['cost'] * 100:.3f}%。", "",
         "欄位：筆數｜之後 10 天平均報酬｜扣成本｜**贏同一天隨機 5 個產業多少（主要，95% 區間）**｜贏同產業同一年隨機 5 天多少（次要）｜跟預期同方向的年數｜判定", "",
         "## 主要檢定（H＝10，四個一起 BH）", "", "| 代號 | 筆數 | 10 天報酬 | 扣成本 | 贏隨機產業 | 贏隨機時點 | 年份 | 判定 |", "|---|---|---|---|---|---|---|---|"]
    for k, s in o["primary"].items():
        L.append(line(f"{k} {s['name']}（預期{'贏' if s['want'] > 0 else '輸'}）q={s['q']:.3f}", s))
    L += ["", "## 持有 5、20 天（非主要）", "", "| 代號 | 筆數 | 報酬 | 扣成本 | 贏隨機產業 | 贏隨機時點 | 年份 | |", "|---|---|---|---|---|---|---|---|"]
    for k, s in o["secondary_H"].items():
        L.append(line(k, s))
    for t, nm in (("A", "表 A：5 天前象限 → 現在象限（樣本內 2019～2023，H＝10）"), ("B", "表 B：現在象限 × 移動方向（樣本內）")):
        L += ["", f"## {nm}", "", "| 狀態 | 筆數 | 10 天報酬 | 扣成本 | 贏隨機產業 | 贏隨機時點 | 年份 | |", "|---|---|---|---|---|---|---|---|"]
        for k, s in sorted(o["explore"][t].items(), key=lambda kv: -(kv[1]["xs"]["mean"] if kv[1].get("n") else -9)):
            L.append(line(qname(k), s))
    L += ["", f"## 樣本內挑出的規則：{('、'.join(qname(k) for k in o['picks'])) or '沒有任何一格過關'}", ""]
    if o["oos"]:
        L += ["## 樣本外（2024 起，只跑一次）", "", "| 規則 | 筆數 | 10 天報酬 | 扣成本 | 贏隨機產業 | 贏隨機時點 | 年份 | 判定 |", "|---|---|---|---|---|---|---|---|"]
        for k, s in o["oos"].items():
            L.append(line(qname(k) + (f" q={s['q']:.3f}" if s.get("q") is not None else ""), s))
    L += ["", "## 各象限（剛進去那天，全期間，非主要）", "", "| 象限 | 筆數 | 10 天報酬 | 扣成本 | 贏隨機產業 | 贏隨機時點 | 年份 | |", "|---|---|---|---|---|---|---|---|"]
    for k, s in o["by_quadrant"].items():
        L.append(line(QN[k], s))
    open(os.path.join(HERE, "REPORT.md"), "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
