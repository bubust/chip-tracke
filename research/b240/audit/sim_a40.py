"""B240 審計：獨立寫的簡單回測（不 import 舊 engine）。
規則（固定，跟用戶指定一致）：
- 訊號日 t 收盤後出現 → 隔天（t+1）開盤買；買價 = 開盤 × (1+0.2425%)
- 一價漲停（開＝高＝低 且 ≥ 漲停價）買不到，不算訊號；漲停價 = 前收（ex 日用參考價）×1.10 依 tick 無條件捨去
- 停損 −8%、停利 +25%（以買價 E 計）；同一天同時碰到 → 停損（保守）；跳空：開盤已過線就用開盤價
- 每檔同時只持一筆（同一檔不重疊）；最長持有 250 個交易日（同舊引擎 CAP）；超過就用那天開盤賣
- 賣出 ×(1−0.5425%)；除權息：模式 adj＝停損／停利比較用還原價（G 累積）；模式 raw＝直接用原始價比較（＝網站現在的做法）
- 固定天數：買 t+1 開盤，賣 t+1+H 開盤（H=5/10/20/60），不設停損停利
- 對照（同日全體股票池）：同一天所有「買得到」的股票在同樣固定天數的平均報酬
輸出：函式 run(sig_ts_s, mode) 回傳交易表（DataFrame）與固定天數表。"""
import numpy as np
import pandas as pd

PX = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-b240/research/b240/audit/px_a40.npz"
EV = "C:/Users/牆泥袋溥/Desktop/claude-files/chip-tracker-b81/research/best/data/events.csv"
BUY, SELL = 0.002425, 0.005425
STP, TGT, CAP = 0.08, 0.25, 250


def tick(p):
    p = np.asarray(p, float)
    return np.select([p < 10, p < 50, p < 100, p < 500, p < 1000], [0.01, 0.05, 0.1, 0.5, 1.0], 5.0)


class Panel:
    def __init__(self):
        z = np.load(PX, allow_pickle=False)
        self.dates = z["dates"]
        self.sids = z["sids"]
        self.names = z["names"]
        self.O, self.H, self.L, self.C = z["open"], z["high"], z["low"], z["close"]
        self.T, self.S = self.C.shape
        di = {d: i for i, d in enumerate(self.dates)}
        si = {s: i for i, s in enumerate(self.sids)}
        ev = pd.read_csv(EV, dtype={"stock_id": str, "date": str})
        ev = ev[ev.date.isin(di) & ev.stock_id.isin(si) & (ev.ref > 0) & (ev.prev_close > 0)]
        self.jump = np.ones((self.T, self.S))            # prev/ref（除權息當天的跳動倍數）
        self.refbase = np.full((self.T, self.S), np.nan)  # ex 日漲跌停計算的基準價＝參考價
        ii = ev.date.map(di).to_numpy()
        jj = ev.stock_id.map(si).to_numpy()
        self.jump[ii, jj] = (ev.prev_close / ev.ref).to_numpy()
        self.refbase[ii, jj] = ev.ref.to_numpy()
        self.G = np.cumprod(self.jump, axis=0)            # 累積：P_adj[t] = P_raw[t] * G[t]
        prev = np.vstack([np.full((1, self.S), np.nan), self.C[:-1]])
        self.base = np.where(np.isfinite(self.refbase), self.refbase, prev)   # 漲停計算基準
        raw = self.base * 1.10
        tk = tick(raw)
        self.limit = np.floor(raw / tk + 1e-9) * tk
        with np.errstate(invalid="ignore"):
            self.onep = (self.O == self.H) & (self.O == self.L) & (self.O >= self.limit - tick(self.limit) * 0.1)
        self.buyable = np.isfinite(self.O) & ~self.onep & (self.O > 0)

    def date_idx(self, d8):
        return int(np.searchsorted(self.dates, d8))


def simulate(P, t_arr, s_arr, mode="adj", stp=STP, tgt=TGT, cap=CAP):
    """t_arr：訊號日索引；s_arr：股票索引。回傳交易表（已套不重疊）。"""
    e = t_arr + 1
    ok = (e < P.T) & P.buyable[np.minimum(e, P.T - 1), s_arr]
    t_arr, s_arr, e = t_arr[ok], s_arr[ok], e[ok]
    order = np.lexsort((e, s_arr))
    t_arr, s_arr, e = t_arr[order], s_arr[order], e[order]
    E = P.O[e, s_arr]
    G = P.G
    gb = G[e, s_arr]
    stop = E * (1 - stp)
    tp = E * (1 + tgt)
    n = len(e)
    x = np.full(n, -1, np.int64)
    px = np.full(n, np.nan)
    why = np.zeros(n, np.int8)
    done = np.zeros(n, bool)
    for k in range(cap):
        j = e + k
        alive = ~done & (j < P.T)
        if not alive.any():
            break
        jj = np.minimum(j, P.T - 1)
        o, h, l = P.O[jj, s_arr], P.H[jj, s_arr], P.L[jj, s_arr]
        if mode == "adj":
            f = G[jj, s_arr] / gb          # 把第 j 天價格換算成買價那天的基準
            o, h, l = o * f, h * f, l * f
        fin = alive & np.isfinite(o) & np.isfinite(h) & np.isfinite(l)
        with np.errstate(invalid="ignore"):
            gap_sl = fin & (o <= stop)
            touch_sl = fin & ~gap_sl & (l <= stop)
            sl = gap_sl | touch_sl
            gap_tp = fin & ~sl & (o >= tp)
            touch_tp = fin & ~sl & ~gap_tp & (h >= tp)
            tq = gap_tp | touch_tp
        p_hit = np.where(gap_sl, o, np.where(touch_sl, stop, np.where(gap_tp, o, np.where(touch_tp, tp, np.nan))))
        hit = sl | tq
        x = np.where(hit, jj, x)
        px = np.where(hit, p_hit, px)
        why = np.where(sl, 2, np.where(tq, 1, why))
        done |= hit
    # 撐到上限仍沒出場：用上限當天開盤賣（若沒資料就找之後第一根）
    rest = ~done
    cap_day = e + cap
    for i in np.nonzero(rest)[0]:
        j = min(cap_day[i] if np.ndim(cap_day) else cap_day, P.T - 1)
        while j < P.T and not np.isfinite(P.O[j, s_arr[i]]):
            j += 1
        if j < P.T:
            x[i], px[i], why[i] = j, P.O[j, s_arr[i]] * (G[j, s_arr[i]] / gb[i] if mode == "adj" else 1.0), 3
        else:
            last = np.nonzero(np.isfinite(P.C[:, s_arr[i]]))[0]
            last = last[-1]
            x[i], px[i], why[i] = last, P.C[last, s_arr[i]] * (G[last, s_arr[i]] / gb[i] if mode == "adj" else 1.0), 5
    # 不重疊：同一檔前一筆出場日之後才能再進
    keep = np.zeros(n, bool)
    last_s, last_x = -1, -1
    for i in range(n):
        if s_arr[i] != last_s:
            last_s, last_x = s_arr[i], -1
        if e[i] > last_x:
            keep[i] = True
            last_x = x[i]
    # raw 模式：停損停利用原始價判斷，但報酬要把除權息加回來（＝舊引擎做法，G[x]/G[e]）；adj 模式 px 已經換算過
    if mode == "raw":
        xx = np.where(x >= 0, x, 0)
        px = px * (G[xx, s_arr] / gb)
    ret = px / E * (1 - SELL) / (1 + BUY) - 1
    # 注意：mode=adj 時 px 已乘過 G[x]/G[e]，raw 模式 px 是原始價
    df = pd.DataFrame({"t": t_arr, "s": s_arr, "e": e, "x": x, "ret": ret, "why": why,
                       "date": P.dates[t_arr], "sid": P.sids[s_arr], "entry_date": P.dates[e], "exit_date": P.dates[np.minimum(x, P.T - 1)]})
    df = df[keep].reset_index(drop=True)
    df["days"] = df.x - df.e
    return df


def fixed_hold(P, H):
    """固定 H 天（買 e 開盤、賣 e+H 開盤，還原價）的每日全體股票池淨報酬矩陣 R[e,s]（只保留買得到的）"""
    T, S = P.T, P.S
    R = np.full((T, S), np.nan)
    e = np.arange(T - H)
    o = P.O[e]
    x = P.O[e + H]
    with np.errstate(invalid="ignore", divide="ignore"):
        g = P.G[e + H] / P.G[e]
        r = x * g / o * (1 - SELL) / (1 + BUY) - 1
    r = np.where(P.buyable[e] & np.isfinite(x), r, np.nan)
    R[:T - H] = r
    return R


def b82_pool(P):
    """b82 回測的股票池（best/engine.py features）：流動（收盤≥10、20 日均量≥500 張、≥120 根）且 近 60 根沒有 >10.5% 的缺口（除權息／減資）。
    回傳 T×S bool（訊號日用，當天的指標）。"""
    C, Vv = P.C, None
    z = np.load(PX)
    V = z["volume"]
    vol20 = pd.DataFrame(V).rolling(20, min_periods=20).mean().to_numpy()
    bars = np.cumsum(np.isfinite(C), axis=0)
    liquid = (C >= 10) & (vol20 >= 500) & (bars >= 120) & np.isfinite(C)
    prevc = np.vstack([np.full((1, P.S), np.nan), C[:-1]])
    with np.errstate(invalid="ignore"):
        jump = ((np.abs(C / prevc - 1) > 0.105) | (np.abs(P.O / prevc - 1) > 0.105)) & np.isfinite(C)
    gap60 = pd.DataFrame(jump.astype(float)).rolling(60, min_periods=1).max().fillna(0).to_numpy() > 0
    return liquid & ~gap60
