"""B240 獨立重算（審查用）：只依 PLAN-fut.md 文字規則寫，不 import fut.py / run_fut.py。
重算：T1 多單、T1 空單（出場＝移動停利梯，一次一筆）、T8（結算日開盤空、收盤平，fut_daily sess=day，唯讀）。
另做：隨機 20 筆截斷資料重算，檢查訊號有沒有偷看未來。
轉折只用網站的 wave.engine.zigzag、wave.intraday.theta（預設 E.INTRA15）。
"""
import csv, gzip, sqlite3, datetime as dt, random, sys, json
import numpy as np

ROOT = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240"
sys.path.insert(0, ROOT)
from wave import engine as E, intraday as I  # 網站本來的函式

COST = 0.0002          # 來回 0.02%
EPOCH = dt.date(1970, 1, 1)


def read_csv(path):
    out = {}
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        r = csv.reader(fh)
        next(r)
        for row in r:
            out[int(float(row[0]))] = (float(row[1]), float(row[2]), float(row[3]), float(row[4]))
    return out


raw = read_csv("C:/Users/牆泥袋溥/Desktop/claude-files/chip-b232/research/b229/data/tx5_2020.csv.gz")
raw.update(read_csv("C:/Users/牆泥袋溥/Desktop/claude-files/chip-b232/research/b227/data/tx5.csv.gz"))
TS_ALL = np.array(sorted(raw))
OHLC_ALL = np.array([raw[t] for t in TS_ALL])


def third_wed(y, m):
    d = dt.date(y, m, 1)
    c = 0
    while True:
        if d.weekday() == 2:
            c += 1
            if c == 3:
                return d
        d += dt.timedelta(days=1)


def build(cut_ts=None):
    """依截止時間（含）建立：有效交易時段 → 換月比例接價 → 15 分 K → ZigZag → 訊號。"""
    ts = TS_ALL if cut_ts is None else TS_ALL[TS_ALL <= cut_ts]
    ohlc = OHLC_ALL[: len(ts)]
    tw = ts + 8 * 3600
    days = tw // 86400
    mins = (tw % 86400) // 60
    day = (mins >= 525) & (mins < 825)
    night = (mins >= 900) | (mins < 300)
    keep = day | night
    tw, days, mins, day, night = tw[keep], days[keep], mins[keep], day[keep], night[keep]
    ohlc = ohlc[keep]
    sessdate = np.where(night & (mins < 300), days - 1, days)
    madj = mins + np.where(night & (mins < 300), 1440, 0)
    open_adj = np.where(day, 525, 900)
    block = (madj - open_adj) // 15
    n = len(tw)

    trade_days = set(np.unique(days[day]).tolist())
    settle = set()
    for y in range(2020, 2027):
        for m in range(1, 13):
            d = third_wed(y, m)
            dd = (d - EPOCH).days
            for _ in range(7):
                if dd in trade_days:
                    break
                dd += 1
            if dd in trade_days and dd <= (days.max()):
                settle.add(dd)
    is_settle = np.array([(s in settle) for s in sessdate]) & day

    # 換月：結算日 13:25 收盤 → 13:30 開盤，用比例把之前的價格接起來
    f = np.ones(n)
    rolls = []
    for s in sorted(settle):
        idx = np.where(day & (sessdate == s) & (mins == 805))[0]
        if len(idx) and idx[0] + 1 < n and mins[idx[0] + 1] == 810 and tw[idx[0] + 1] - tw[idx[0]] == 300:
            i = idx[0]
            r = ohlc[i + 1, 0] / ohlc[i, 3]
            rolls.append(float(r))
            f[: i + 1] *= r
    O, H, L, C = (ohlc[:, k] * f for k in range(4))

    # 15 分 K：按時段＋區塊分組（每組要 3 根）
    sess_flag = np.where(day, 0, 1)
    key = sess_flag * 10**9 + (sessdate + 10**5) * 100 + block
    change = np.r_[True, key[1:] != key[:-1]]
    starts = np.where(change)[0]
    ends = np.r_[starts[1:], n]
    ok = (ends - starts == 3) & ((tw[np.minimum(ends - 1, n - 1)] - tw[starts]) == 600)
    st, en = starts[ok], ends[ok]
    o15 = O[st]
    h15 = np.array([H[a:b].max() for a, b in zip(st, en)])
    l15 = np.array([L[a:b].min() for a, b in zip(st, en)])
    c15 = C[en - 1]
    t15 = tw[st]
    N = len(st)
    if N < 20:
        return {"sig": [], "n": n}

    th = I.theta(h15, l15, c15, E.INTRA15)
    piv = E.zigzag(h15, l15, th)

    # ATR15：最近 14 根的平均振幅（高－低）
    rng = h15 - l15
    cs = np.cumsum(rng)
    atr15 = np.full(N, np.nan)
    atr15[13:] = (cs[13:] - np.r_[0.0, cs[:-14]]) / 14.0

    sigs = find_signals(piv, h15, l15, c15, atr15, N)
    return dict(n=n, N=N, tw=tw, O=O, H=H, L=L, C=C, sessdate=sessdate, day=day, mins=mins,
                st=st, en=en, t15=t15, settle=settle, is_settle=is_settle, sigs=sigs, rolls=rolls,
                piv=piv, atr15=atr15)


def find_signals(piv, h15, l15, c15, atr15, N):
    """T1：最近兩個確認轉折 base→anchor（多：L→H；空：H→L）。a≥3ATR；F＝中點；
    刺穿 F（多：低點≤F；空：高點≥F）；刺穿後 8 根內收盤站回 F（多：>F；空：<F）→ 下一根開盤進。
    base 被破（多：低≤L1；空：高≥H1）作廢；確認到下一個轉折就作廢；收回發生在 anchor 確認前＝錯過。"""
    sigs = []
    for q in range(1, len(piv)):
        anc, base = piv[q], piv[q - 1]
        d = 1 if anc["t"] == "H" else -1
        a = abs(anc["p"] - base["p"])
        A = atr15[anc["ci"]]
        if not (A > 0) or a < 3 * A:
            continue
        F = (anc["p"] + base["p"]) / 2
        void_k = piv[q + 1]["ci"] if q + 1 < len(piv) else N
        pierce, ext = None, None
        for k in range(anc["i"] + 1, min(void_k, N)):
            if d == 1:
                if l15[k] <= base["p"]:
                    break
                if pierce is None:
                    if l15[k] <= F:
                        pierce, ext = k, l15[k]
                    continue
                ext = min(ext, l15[k])
            else:
                if h15[k] >= base["p"]:
                    break
                if pierce is None:
                    if h15[k] >= F:
                        pierce, ext = k, h15[k]
                    continue
                ext = max(ext, h15[k])
            if k - pierce > 8:
                break
            recl = (c15[k] > F) if d == 1 else (c15[k] < F)
            if not recl:
                continue
            if k < anc["ci"]:
                break
            depth = (F - ext) if d == 1 else (ext - F)
            if depth >= 0.15 * atr15[k]:
                sigs.append(dict(d=d, k=k, ext=float(ext), anchor_p=float(anc["p"]), anchor_i=int(anc["i"]),
                                 anchor_ci=int(anc["ci"]), atr=float(atr15[k])))
            break
    return sigs


def simulate(B, sigs_sorted):
    """一次只抱一筆。出場：2 小時上限無；72 小時；結算日 13:30（用 13:25 收盤，舊合約價）；停損（含梯）；目標 1.618b。"""
    tw, O, H, L, C = B["tw"], B["O"], B["H"], B["L"], B["C"]
    st, en, mins = B["st"], B["en"], B["mins"]
    n = len(tw)
    trades = []
    last_exit = -1
    for sg in sigs_sorted:
        d, k = sg["d"], sg["k"]
        e5 = en[k]                      # 15 分 K 最後一根 5 分 K 的位置
        if e5 >= n or e5 <= last_exit:
            continue
        if tw[e5] != B["t15"][k] + 900:  # 下一根 5 分 K 要緊接
            continue
        m_e = mins[e5]
        if 525 <= m_e < 825:            # 日盤
            if m_e < 525 + 15:
                continue                # 開盤 15 分鐘內不進
            if B["is_settle"][e5] and m_e >= 795:
                continue                # 結算日 13:15 後不進
        entry = O[e5]
        ext, atr = sg["ext"], sg["atr"]
        b = d * (sg["anchor_p"] - ext)
        lvl = lambda x: ext + d * x * b
        stop0 = ext - d * 0.25 * atr
        stop = stop0
        target = lvl(1.618)
        t_entry = tw[e5]
        exit_p, reason, jx = None, None, None
        for j in range(e5, n):
            if tw[j] - t_entry >= 72 * 3600:
                exit_p, reason, jx = O[j], "72小時", j
                break
            if B["is_settle"][j] and mins[j] == 810:
                exit_p, reason, jx = C[j - 1], "結算日13:30", j
                break
            adv = L[j] if d == 1 else H[j]
            fav = H[j] if d == 1 else L[j]
            if d * (O[j] - stop) <= 0:
                exit_p, reason, jx = O[j], ("停損" if stop == stop0 else "梯停損"), j
                break
            if d * (adv - stop) <= 0:
                exit_p, reason, jx = stop, ("停損" if stop == stop0 else "梯停損"), j
                break
            if d * (O[j] - target) >= 0:
                exit_p, reason, jx = O[j], "目標", j
                break
            if d * (fav - target) >= 0:
                exit_p, reason, jx = target, "目標", j
                break
            new = stop
            for trig, px, sl in ((0.5, C[j], 0.382), (0.81, fav, 0.5), (1.0, fav, 0.81)):
                if d * (px - lvl(trig)) >= 0:
                    Lv = lvl(sl)
                    if d * (Lv - entry) < 0 and d * (Lv - new) > 0:
                        new = Lv
            stop = new
        if jx is None:
            exit_p, reason, jx = C[n - 1], "資料結束", n - 1
        gross = d * (exit_p - entry) / entry
        trades.append(dict(d=d, sig_t=int(B["t15"][k]), entry_t=int(t_entry), exit_t=int(tw[jx]),
                           entry=float(entry), exit=float(exit_p), reason=reason,
                           net=float(gross - COST), hours=float((tw[jx] - t_entry) / 3600.0),
                           anchor_t=None))
        last_exit = jx
    return trades


def t8(B, fut_rows):
    out = []
    for date_s, o, c in fut_rows:
        dd = (dt.date.fromisoformat(date_s) - EPOCH).days
        if dd in B["settle"]:
            out.append(dict(d=-1, entry=o, exit=c, net=(o - c) / o - COST, hours=5.0, reason="收盤平", date=date_s))
    return out


def summary(name, tr):
    if not tr:
        print(name, "n=0")
        return
    nets = np.array([t["net"] for t in tr])
    hrs = np.array([t["hours"] for t in tr])
    from collections import Counter
    rc = Counter(t["reason"] for t in tr)
    print(f"{name}: n={len(tr)} 勝率={100*np.mean(nets>0):.1f}% 扣成本每筆={100*nets.mean():.4f}% "
          f"平均抱={hrs.mean():.1f}h 出場=" + ", ".join(f"{k} {100*v/len(tr):.1f}%" for k, v in rc.items()))


if __name__ == "__main__":
    B = build()
    print("5m bars", B["n"], "15m blocks", B["N"], "rolls", len(B["rolls"]), "settle days", len(B["settle"]))
    sigs = sorted(B["sigs"], key=lambda s: s["k"])
    longs = [s for s in sigs if s["d"] == 1]
    shorts = [s for s in sigs if s["d"] == -1]
    tr_long = simulate(B, longs)
    tr_short = simulate(B, shorts)
    # 注意：simulate 內部用同一個 last_exit，多空要分開跑，所以各自獨立
    summary("T1 多", tr_long)
    summary("T1 空", tr_short)

    con = sqlite3.connect("file:C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240/chip_data/wave.db?mode=ro", uri=True)
    rows = con.execute("select date,o,c from fut_daily where sess='day' order by date").fetchall()
    tr8 = t8(B, rows)
    summary("T8 結算日空", tr8)

    all_tr = tr_long + tr_short
    json.dump({"T1_long": tr_long, "T1_short": tr_short, "T8": tr8}, open(
        "C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240/research/b240/audit/recheck_out.json", "w", encoding="utf-8"))

    # 偷看未來檢查：隨機 20 筆，截到訊號那根 15 分 K 為止重算
    random.seed(1)
    pool = [(s, t) for s in (longs + shorts) for t in [None]]
    samp = random.sample(all_tr, min(20, len(all_tr)))
    ok = 0
    bad = []
    for t in samp:
        # 找對應訊號（由 sig_t 比對）
        cands = [s for s in sigs if int(B["t15"][s["k"]]) == t["sig_t"] and s["d"] == t["d"]]
        if not cands:
            bad.append(("找不到訊號", t["sig_t"]))
            continue
        s = cands[0]
        cut = int(B["tw"][B["en"][s["k"]] - 1] - 8 * 3600)   # 截到訊號那根 15 分 K 最後一根 5 分 K（不含下一根）
        B2 = build(cut)
        hit = [x for x in B2["sigs"] if x["d"] == s["d"] and int(B2["t15"][x["k"]]) == t["sig_t"]]
        if hit:
            x = hit[0]
            same = abs(x["ext"] / x["anchor_p"] - s["ext"] / s["anchor_p"]) < 1e-6
            if same:
                ok += 1
            else:
                bad.append(("價位不同", t["sig_t"]))
        else:
            bad.append(("截斷後訊號消失", t["sig_t"]))
    print(f"偷看未來檢查：{ok}/{len(samp)} 筆截斷後訊號一致；異常：{bad}")
