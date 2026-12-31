"""B146 盤中掛單／成交「尾盤偷吃」（PLAN-B146；用戶 12/3 貼的 LINE 群組看法）——還沒回測，一律 △。
盯前一個交易日成交金額前 100 名的一般股票，交易日 09:00～13:25 每 6 秒抓證交所 MIS（五檔＋最新成交），組成 1 分 K：
外盤量（成交價碰到前一次的賣價＝主動買）、內盤量、大單（單筆 ≥ 300 萬）、五檔委買／委賣總量 → chip_data/tape.db。
每分鐘看四個條件（09:30～13:10）：① 今天累計外盤 ≥ 65%（B288；原本 1:3＝75%）② 大單淨買 30 分鐘一路增加 ③ 最近三個 10 分鐘外盤都 > 內盤
④ 最近 30 分鐘高低差 ≤ 1.5%、還沒漲停 ＋ 1 分 K MACD 金叉／準備金叉 → 尾盤候選（Telegram 同一檔一天一次）；做空反過來（內盤 ≥ 75%），只記錄、不通知。
13:31 以後記收盤價，訊號價 → 收盤的漲跌留給之後回測。
B147 兩層：第 101～600 名每分鐘查一次（分 10 組、每 6 秒輪一組），價格壓著＋量突然放大就升到 6 秒那層（一天最多 30 檔，存 tape_promo）。外盤／內盤是 6 秒快照推的，不是逐筆，會有誤差（網站顯示分類比例）。"""
import json
import logging
import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

log = logging.getLogger(__name__)
TW = timezone(timedelta(hours=8))
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chip_data", "tape.db")
MIS = "https://mis.twse.com.tw"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
TOP_N = 100               # 盯前一天成交金額前幾名
BATCH = 50
BIG_NTD = 3_000_000       # 大單：單筆成交金額 ≥ 300 萬
RATIO_L = 0.65            # ① 做多：外盤 ≥ 65%（用戶 12/31「我要的通知是外盤65%以上的」，B288；原本 75%）
RATIO = 0.75              # ① 做空：內盤 ≥ 75%（只記錄、不通知）
MIN_CLS = 200             # ① 分類過的量至少幾張才判
MIN_COV = 0.5             # B150：分得出外盤／內盤的量至少佔總量幾成，比例才算數（不到＝網站顯示「資料不足」、① 不判）
BOX = 0.015               # ④ 30 分鐘高低差 ≤ 1.5%
SIG_START, SIG_END = 9 * 60 + 30, 13 * 60 + 10
POLL_END = 13 * 60 + 25   # 13:25～13:30 收盤集合競價不抓
CLOSE_START, CLOSE_END = 13 * 60 + 31, 13 * 60 + 45
KEEP_DAYS = 45
# B147 兩層（用戶：「不要查得太頻繁…放寬檔數」→ 選兩層）：前 100 檔每 6 秒；第 101～600 名每分鐘查一次（分 10 組、每 6 秒輪一組＝只多 1 次請求），
# 只看「價格壓著＋量突然放大」，符合就升到 6 秒那層開始判四個條件
WIDE_N = 500              # 第二層幾檔
WIDE_GROUPS = 10          # 分幾組輪（10 組 × 6 秒＝每檔每分鐘一次）
WIDE_VOL_X = 3.0          # 最近 10 分鐘量 ≥ 今天前面平均（每 10 分鐘）幾倍
WIDE_MIN_LOTS = 200       # 最近 10 分鐘至少幾張
PROMO_MAX = 30            # 一天最多升幾檔
PROMO_START, PROMO_END = 9 * 60 + 40, 12 * 60 + 40   # 升上來至少要 30 分鐘資料才能判 ②，12:40 以後不升
_STATE = {"day": None, "watch": [], "mkt": {}, "names": {}, "st": {}, "res": {}, "sigs": {}, "checked": None, "sec": None,
          "error": None, "closed": False, "last_m": None, "n_items": 0,
          "wide": {"ids": [], "mkt": {}, "names": {}, "snap": {}, "i": 0}, "promo": {}, "perf": {}, "pre": set()}
_LOCK = threading.Lock()
_CLIENT = {"c": None, "t": 0.0, "cookie": False}


def _perf_reset() -> None:
    """B150：記這一天每一輪花多久、卡在哪（網站 /api/tape/status 的 perf）"""
    _STATE["perf"] = {"ticks": 0, "sum_sec": 0.0, "max_sec": 0.0, "slow": 0, "lock_wait": 0.0, "req": 0.0, "n_req": 0, "err": 0,
                      "rebuild": 0, "cookie_fail": 0, "snaps": 0, "no_px": 0, "sj": 0, "wide": 0.0, "eval": 0.0, "last": {}, "last_err": None}


def _perf_add(k: str, v) -> None:
    p = _STATE.get("perf")
    if p is not None and k in p:
        p[k] += v


# ── 純函式（測試用合成資料）────────────────────────────────────────────────
def _f(s) -> Optional[float]:
    try:
        return float(s) if s not in (None, "", "-") else None
    except (TypeError, ValueError):
        return None


def parse_item(it: dict) -> Optional[dict]:
    """MIS 一筆 → {sid, name, price（成交價，沒有＝None）, v（累計張）, tv（最新一筆張）, bid, ask, bid5, ask5, up, dn, y}"""
    sid = str(it.get("c") or "")
    if not sid:
        return None
    lv = lambda k: [x for x in (_f(t) for t in str(it.get(k) or "").split("_")) if x is not None]   # noqa: E731
    b, a, g, fv = lv("b"), lv("a"), lv("g"), lv("f")
    bid, ask = (b[0] if b and b[0] > 0 else None), (a[0] if a and a[0] > 0 else None)
    return {"sid": sid, "name": it.get("n", ""), "price": _f(it.get("z")), "v": int(_f(it.get("v")) or 0), "tv": int(_f(it.get("tv")) or 0),
            "bid": bid, "ask": ask, "bid5": int(sum(g)), "ask5": int(sum(fv)),
            "bid1v": int(g[0]) if g else 0, "ask1v": int(fv[0]) if fv else 0,          # B149：成交價回「-」時用五檔變化推方向
            "book_lv": 1 if it.get("src") == "sj" else 5,                              # B189：永豐快照只有最佳一檔
            "mid": round((bid + ask) / 2, 4) if bid and ask else (bid or ask),
            "up": _f(it.get("u")), "dn": _f(it.get("w")), "y": _f(it.get("y")),
            "sj": it.get("_sj")}                                       # B189：永豐逐筆累計（外盤、內盤、大單…），有就照它分


def classify(prev: Optional[dict], cur: dict, big_ntd: float = BIG_NTD) -> dict:
    """這 6 秒的量算外盤（主動買）還是內盤（主動賣）→ {buy, sell, bbuy, bsell, unk, side}（PLAN-B146 §2）"""
    out = {"buy": 0, "sell": 0, "bbuy": 0, "bsell": 0, "unk": 0, "side": (prev or {}).get("side", 0)}
    if not prev:
        return out
    if cur.get("sj") is not None:                                     # B189 永豐：每筆成交交易所就標好外盤／內盤 → 直接用累計差
        if prev.get("sj") is None:                                    # 剛開始有永豐的（或剛從 MIS 換過來）：這一輪先當基準
            return out
        d = {k: cur["sj"].get(k, 0) - prev["sj"].get(k, 0) for k in ("out", "in", "bout", "bin", "unk", "auc")}
        if any(v < 0 for v in d.values()):                            # 重新登入、換日 → 累計歸零，這一輪跳過
            return out
        out.update(buy=d["out"], sell=d["in"], bbuy=d["bout"], bsell=d["bin"], unk=d["unk"])
        if d["auc"]:
            out["auc"] = d["auc"]
        out["side"] = 1 if d["out"] > d["in"] else -1 if d["in"] > d["out"] else out["side"]
        return out
    dv = cur["v"] - prev["v"]
    if dv <= 0:
        return out
    if not prev["v"]:                                                 # B168 用戶 12/9 天品：累計量從 0 跳上來＝開盤集合競價那一筆（716 張），
        out["auc"] = dv                                               # 不是主動買也不是主動賣 → 不算外盤／內盤、也不算進 1 分 K 的量（券商 App 也不算）
        return out
    p, side = cur["price"], 0
    if p is not None:
        pa, pb = prev.get("ask"), prev.get("bid")
        if pa and p >= pa:
            side = 1
        elif pb and p <= pb:
            side = -1
        elif pa and pb:
            mid = (pa + pb) / 2
            side = 1 if p > mid else -1 if p < mid else 0
        if side == 0 and prev.get("price") is not None:
            side = 1 if p > prev["price"] else -1 if p < prev["price"] else prev.get("side", 0)
    if side == 0 and p is None:
        side = book_side(prev, cur)                                   # B149：證交所常常不給成交價（14% 才有）→ 用五檔怎麼變推
    if side == 0:
        out["unk"] = dv
        return out
    big = min(dv, cur["tv"]) if cur["tv"] and p and cur["tv"] * p * 1000 >= big_ntd else 0
    k = "buy" if side > 0 else "sell"
    out[k], out["b" + k], out["side"] = dv, big, side
    return out


def book_side(prev: dict, cur: dict) -> int:
    """B149 沒有成交價時，有量的這段時間五檔怎麼變 → +1 外盤（買方吃上去）／−1 內盤（賣方砸下來）／0 判不出來：
    ① 買價跳到上一次的賣價以上＝買方往上吃；賣價掉到上一次的買價以下＝賣方往下砸
    ② 最好賣價往上移（賣價被吃掉）＝外盤；最好買價往下移（買價被砸掉）＝內盤（兩個同時發生＝判不出來）
    ③ 價格都沒動：最好賣價那檔少掉的張數 vs 最好買價那檔少掉的張數，少比較多的那邊被吃＝那邊的對手主動（撤單也會讓它變少，所以是近似）"""
    pa, pb, ca, cb = prev.get("ask"), prev.get("bid"), cur.get("ask"), cur.get("bid")
    if pa and cb and cb >= pa:
        return 1
    if pb and ca and ca <= pb:
        return -1
    up = bool(pa and ca and ca > pa)
    dn = bool(pb and cb and cb < pb)
    if up != dn:
        return 1 if up else -1
    if up or not (pa and pb and ca == pa and cb == pb):
        return 0
    da, db = prev.get("ask1v", 0) - cur.get("ask1v", 0), prev.get("bid1v", 0) - cur.get("bid1v", 0)
    return 1 if da > db and da > 0 else -1 if db > da and db > 0 else 0


def add_bar(bars: dict, m: int, cur: dict, cls: dict) -> None:
    """把這 6 秒加進第 m 分鐘（00:00 起算的分鐘數）的 1 分 K"""
    b = bars.get(m)
    if b is None:
        b = bars[m] = {"m": m, "o": None, "h": None, "l": None, "c": None, "v": 0, "buy": 0, "sell": 0, "bbuy": 0, "bsell": 0, "unk": 0,
                       "bid5": 0, "ask5": 0}
    p = cur.get("price") if cur.get("price") is not None else cur.get("mid")   # B149：沒有成交價用買賣中間價
    if p is not None:
        b["o"] = p if b["o"] is None else b["o"]
        b["h"] = p if b["h"] is None else max(b["h"], p)
        b["l"] = p if b["l"] is None else min(b["l"], p)
        b["c"] = p
    for k in ("buy", "sell", "bbuy", "bsell", "unk"):
        b[k] += cls.get(k, 0)
    b["v"] += cls.get("buy", 0) + cls.get("sell", 0) + cls.get("unk", 0)
    b["bid5"], b["ask5"] = cur.get("bid5", 0), cur.get("ask5", 0)


def _ema(xs: list, n: int) -> list:
    k, out = 2 / (n + 1), []
    for x in xs:
        out.append(x if not out else out[-1] + k * (x - out[-1]))
    return out


def macd_state(closes: list) -> Optional[str]:
    """1 分 K MACD(12,26,9) 柱子：golden（最近 3 根內由負翻正）、pre_golden（負的、連 3 根變大）、dead、pre_dead、up、down；不夠 35 根回 None"""
    if len(closes) < 35:
        return None
    dif = [a - b for a, b in zip(_ema(closes, 12), _ema(closes, 26))]
    h = [a - b for a, b in zip(dif, _ema(dif, 9))]
    if h[-1] > 0 and min(h[-3:]) <= 0:
        return "golden"
    if h[-1] < 0 and max(h[-3:]) >= 0:
        return "dead"
    if h[-1] <= 0 and h[-3] < h[-2] < h[-1]:
        return "pre_golden"
    if h[-1] >= 0 and h[-3] > h[-2] > h[-1]:
        return "pre_dead"
    return "up" if h[-1] > 0 else "down"


def evaluate(bars: list, price: Optional[float], up: Optional[float] = None, dn: Optional[float] = None, now_m: Optional[int] = None) -> dict:
    """四個條件＋MACD（PLAN-B146 §3）。bars＝1 分 K（舊→新，只放到 now_m 為止）"""
    if not bars or price is None:
        return {"ok": False}
    now_m = bars[-1]["m"] if now_m is None else now_m
    B, S = sum(x["buy"] for x in bars), sum(x["sell"] for x in bars)
    cls, tot = B + S, sum(x["v"] for x in bars)
    ratio = B / cls if cls else None
    big = lambda t: sum(x["bbuy"] - x["bsell"] for x in bars if x["m"] <= t)   # noqa: E731
    n0, n15, n30 = big(now_m), big(now_m - 15), big(now_m - 30)
    wins = [(sum(x["buy"] for x in bars if now_m - 10 * (k + 1) < x["m"] <= now_m - 10 * k),
             sum(x["sell"] for x in bars if now_m - 10 * (k + 1) < x["m"] <= now_m - 10 * k)) for k in range(3)]
    span = bars[0]["m"] <= now_m - 30
    rec = [x for x in bars if x["m"] > now_m - 30 and x["h"] is not None]
    rng = (max(x["h"] for x in rec) - min(x["l"] for x in rec)) / price if rec else None
    box = span and rng is not None and rng <= BOX
    enough = ratio is not None and cls >= MIN_CLS and tot > 0 and cls / tot >= MIN_COV
    L = {"c1": enough and ratio >= RATIO_L, "c2": span and n0 > n15 > n30 and n0 > 0, "c3": all(b > s for b, s in wins),
         "c4": box and (up is None or price < up)}
    Sh = {"c1": enough and ratio <= 1 - RATIO, "c2": span and n0 < n15 < n30 and n0 < 0, "c3": all(s > b for b, s in wins),
          "c4": box and (dn is None or price > dn)}
    mc = macd_state([x["c"] for x in bars if x["c"] is not None])
    return {"ok": True, "ratio": None if ratio is None else round(ratio, 3), "cls": cls, "cov": round(cls / tot, 3) if tot else None,
            "big_net": n0, "big_15": n15, "big_30": n30, "wins": wins, "rng": None if rng is None else round(rng, 4), "macd": mc,
            "long": L, "short": Sh, "n_long": sum(L.values()), "n_short": sum(Sh.values()),
            "sig_long": all(L.values()) and mc in ("golden", "pre_golden"), "sig_short": all(Sh.values()) and mc in ("dead", "pre_dead"),
            "bid5": bars[-1]["bid5"], "ask5": bars[-1]["ask5"]}


# ── 資料庫 ───────────────────────────────────────────────────────────────────
def _db(path: Optional[str] = None) -> sqlite3.Connection:
    c = sqlite3.connect(path or DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.executescript("""
CREATE TABLE IF NOT EXISTS tape_bar (day TEXT, sid TEXT, m INTEGER, o REAL, h REAL, l REAL, c REAL, v INTEGER, buy INTEGER, sell INTEGER,
  bbuy INTEGER, bsell INTEGER, unk INTEGER, bid5 INTEGER, ask5 INTEGER, PRIMARY KEY (day, sid, m)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tape_sig (day TEXT, sid TEXT, side INTEGER, m INTEGER, price REAL, info TEXT, pushed INTEGER DEFAULT 0, close REAL,
  PRIMARY KEY (day, sid, side));
CREATE TABLE IF NOT EXISTS tape_extra (sid TEXT PRIMARY KEY, added TEXT);
CREATE TABLE IF NOT EXISTS tape_promo (day TEXT, sid TEXT, m INTEGER, name TEXT, vx REAL, rng REAL, PRIMARY KEY (day, sid));
CREATE TABLE IF NOT EXISTS tape_day (day TEXT, sid TEXT, name TEXT, close REAL, high REAL, low REAL, prev REAL, up REAL, PRIMARY KEY (day, sid));
""")
    return c


BAR_COLS = ("m", "o", "h", "l", "c", "v", "buy", "sell", "bbuy", "bsell", "unk", "bid5", "ask5")


def _save_bars(day: str, rows: list, path: Optional[str] = None) -> None:
    if not rows:
        return
    c = _db(path)
    try:
        c.executemany(f"INSERT OR REPLACE INTO tape_bar (day, sid, {', '.join(BAR_COLS)}) VALUES (?, ?, {', '.join('?' * len(BAR_COLS))})",
                      [(day, sid) + tuple(b[k] for k in BAR_COLS) for sid, b in rows])
        c.commit()
    finally:
        c.close()


def _load_bars(day: str, path: Optional[str] = None) -> dict:
    c = _db(path)
    try:
        out = {}
        for r in c.execute("SELECT * FROM tape_bar WHERE day=? ORDER BY sid, m", (day,)):
            out.setdefault(r["sid"], {})[r["m"]] = {k: r[k] for k in BAR_COLS}
        return out
    finally:
        c.close()


def _prune(day: str, path: Optional[str] = None) -> None:
    cut = (datetime.strptime(day, "%Y%m%d") - timedelta(days=KEEP_DAYS)).strftime("%Y%m%d")
    c = _db(path)
    try:
        for t in ("tape_bar", "tape_sig", "tape_day", "tape_promo"):
            c.execute(f"DELETE FROM {t} WHERE day < ?", (cut,))
        c.commit()
    finally:
        c.close()


# ── 盯哪些、抓 MIS ───────────────────────────────────────────────────────────
def _watch_default(day: str) -> tuple:
    """前一個交易日成交金額（收盤 × 張數）前 TOP_N 名的一般股票（stocks.csv）→ (代號清單, {代號: twse/tpex}, {代號: 股名})"""
    return _ranked(day, 0, TOP_N)


def _watch_wide(day: str) -> tuple:
    """B147 第二層：第 TOP_N+1～TOP_N+WIDE_N 名"""
    return _ranked(day, TOP_N, TOP_N + WIDE_N)


def _ranked(day: str, lo: int, hi: int) -> tuple:
    from price_cache import DB_PATH as PDB
    from yahoo_price import get_stock_list
    st = get_stock_list()
    mkt = dict(zip(st["stock_id"].astype(str), st["type"]))
    names = dict(zip(st["stock_id"].astype(str), st["stock_name"]))
    c = sqlite3.connect(str(PDB), timeout=30)
    try:
        last = c.execute("SELECT MAX(date) FROM price_daily WHERE date < ?", (day,)).fetchone()[0]
        rows = c.execute("SELECT stock_id, close * volume AS amt FROM price_daily WHERE date = ? AND close > 0 AND volume > 0 "
                         "ORDER BY amt DESC", (last,)).fetchall() if last else []
    finally:
        c.close()
    ids = [str(r[0]) for r in rows if str(r[0]) in mkt][lo:hi]
    return ids, {s: mkt[s] for s in ids}, {s: names.get(s, "") for s in ids}


def _client():
    import httpx
    c = _CLIENT["c"]
    if c is not None and not _CLIENT["cookie"]:                     # B150：上次沒拿到 cookie（成交價 z 會變 "-"）→ 這次再試
        try:
            c.get(f"{MIS}/stock/index.jsp", timeout=4)
            _CLIENT["cookie"] = True
        except Exception as e:     # noqa: BLE001
            _perf_add("cookie_fail", 1)
            log.info(f"[tape] index.jsp 重試：{e}")
    if c is None or time.time() - _CLIENT["t"] > 3600:
        _perf_add("rebuild", 1)
        if c is not None:
            try:
                c.close()
            except Exception:     # noqa: BLE001
                pass
        c = httpx.Client(timeout=8, follow_redirects=True, headers={"User-Agent": UA, "Accept-Language": "zh-TW,zh;q=0.9"})
        ok = False
        try:                                                          # 先建 session cookie，成交價 z 才準（server._fetch_mis_prices 同一招）
            c.get(f"{MIS}/stock/index.jsp", timeout=8)
            ok = True
        except Exception as e:     # noqa: BLE001
            _perf_add("cookie_fail", 1)
            log.info(f"[tape] index.jsp：{e}")
        _CLIENT.update(c=c, t=time.time(), cookie=ok)
    return c


SJ_SNAP_TTL = 60          # B189：有訂閱逐筆的股票，快照（買賣一檔、漲跌停）一分鐘更新一次就好（省流量）
_SJ_SNAP: dict = {}


def _fetch_sj(codes: list, stream: bool = False, now: Optional[datetime] = None) -> tuple:
    """B189 永豐：回 (MIS 格式的 items, 永豐抓不到的代號)。沒登入／流量不夠 → (None, codes)
    stream＝這批要訂閱逐筆（第一層、盤前）；第二層只用快照"""
    import sj_client as SJ
    api = SJ.get()
    if api is None or not codes:
        return None, list(codes)
    now = now or datetime.now(TW)
    pre = now.hour * 60 + now.minute < 9 * 60
    subs = SJ.subscribe_ticks(codes, api) if stream else set()
    tk = SJ.tick_state([c for c in codes if c in subs])
    t = time.time()
    need = [c for c in codes if c not in subs or c not in _SJ_SNAP or t - _SJ_SNAP[c][0] >= SJ_SNAP_TTL]
    if need:
        for c, q in SJ.snapshots(need, api).items():
            _SJ_SNAP[c] = (t, q)
    items, miss, stale = [], [], []
    for c in codes:
        sq = _SJ_SNAP.get(c)
        if not sq or (c not in subs and t - sq[0] > 5):
            miss.append(c)
            continue
        q, k, tk_c = sq[1], SJ.contract(api, c), tk.get(c)
        if tk_c and tk_c["n"] and not pre and _stream_stale(q, tk_c):
            stale.append(c)
            tk_c = None                                               # 這檔逐筆落後快照 → 這一輪改用快照（舊的推算方法）
        it = {"c": c, "n": getattr(k, "name", "") or "", "y": getattr(k, "reference", None) or q["ref"],
              "u": getattr(k, "limit_up", None), "w": getattr(k, "limit_down", None),
              "b": q["bid"] or "-", "a": q["ask"] or "-", "g": q["bidv"] or 0, "f": q["askv"] or 0, "src": "sj"}
        if pre:                                                       # 盤前：只有試撮價（simtrade），沒有成交
            sim = (tk_c or {}).get("sim")
            it.update(z="-", v=0, tv=0, b="-", a="-", g=0, f=0, sjz=sim, sjt=(tk_c or {}).get("sim_t"))   # 盤前快照的買賣價是昨天的，不能當試撮價
        elif tk_c and tk_c["n"]:
            it.update(z=tk_c["price"], v=tk_c["vol"], tv=tk_c["tv"], o=tk_c["open"], h=tk_c["high"], l=tk_c["low"],
                      _sj={x: tk_c[x] for x in ("out", "in", "bout", "bin", "unk", "auc")})
        else:
            it.update(z=q["price"] if q["price"] else "-", v=q["vol"] or 0, tv=q["tv"] or 0, o=q["open"], h=q["high"], l=q["low"])
        items.append(it)
    hm = now.hour * 60 + now.minute
    if stream and len(subs) >= 5 and 9 * 60 + 5 <= hm < POLL_END and len(stale) >= len(subs) * 0.5:
        SJ.stream_dead(f"{len(stale)}/{len(subs)} 檔逐筆落後快照")     # 整個訂閱像是卡住 → 重新登入（這段時間走 MIS）
    SJ.mark("tape", "永豐" if not miss else f"永豐＋MIS {len(miss)} 檔",
            note=f"訂閱 {len(subs)} 檔" + (f"、{len(stale)} 檔逐筆落後改用快照" if stale else ""))
    return items, miss


def sj_warmup(subscribe: bool = True, now: Optional[datetime] = None, watch_fn=None) -> dict:
    """B189 開盤前暖機：08:10 先登入（每天換新的商品資料），08:28／08:55 先訂閱前 100 檔的逐筆（開盤集合競價那一筆才分得出來）"""
    import sj_client as SJ
    api = SJ.get()
    if api is None or not subscribe:
        return {"ok": api is not None, "state": SJ._ST["state"]}
    now = now or datetime.now(TW)
    ids = list((watch_fn or _watch_default)(now.strftime("%Y%m%d"))[0])
    subs = SJ.subscribe_ticks(ids, api)
    return {"ok": True, "subs": len(subs), "want": len(ids)}


def _stream_stale(q: dict, tk_c: dict) -> bool:
    """快照（一分鐘更新）比逐筆新超過 2 分鐘、而且成交量比逐筆多 → 這檔的逐筆卡住了"""
    return bool(q.get("ts") and tk_c.get("ep") and q["ts"] - tk_c["ep"] > 120 and (q.get("vol") or 0) > (tk_c.get("vol") or 0))


def _fetch(codes: list, mkt: dict, stream: bool = False) -> list:
    """B189：永豐先（逐筆外盤／內盤），抓不到的走 MIS（下面原本的做法＝備用）"""
    try:
        items, miss = _fetch_sj(codes, stream)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[tape] 永豐：{type(e).__name__}: {e}")
        items, miss = None, list(codes)
    if items is None:
        return _fetch_mis(codes, mkt)
    if miss:
        items += _fetch_mis(miss, mkt)
    _perf_add("sj", len(items) - len(miss) if miss else len(items))
    return items


def _fetch_mis(codes: list, mkt: dict) -> list:
    """MIS 批次（每批最多 50），跟網站其他功能共用 warrant/mis_proxy 的送出間隔（每 0.5 秒一個）。
    B154：幾批同時送（優先拿名額，權證掃描先讓），一輪從 20 秒以上縮回幾秒內"""
    from concurrent.futures import ThreadPoolExecutor
    from warrant import mis_proxy as MP
    if not codes:
        return []
    nb = -(-len(codes) // BATCH) or 1
    sz = -(-len(codes) // nb) or 1                                    # B150：平均切（101 檔＝34＋34＋33，不會有一批只查 1 檔）
    exs = ["|".join(f"{'otc' if mkt.get(s) == 'tpex' else 'tse'}_{s}.tw" for s in codes[i:i + sz]) for i in range(0, len(codes), sz)]
    client = _client()

    def one(ex):
        _perf_add("lock_wait", MP.pace(prio=True))
        t_r = time.time()
        try:
            r = client.get(f"{MIS}/stock/api/getStockInfo.jsp",
                           params={"ex_ch": ex, "json": "1", "delay": "0", "_": str(int(time.time() * 1000))},
                           headers={"Accept": "application/json, text/javascript, */*; q=0.01", "Referer": f"{MIS}/stock/index.jsp",
                                    "X-Requested-With": "XMLHttpRequest"})
            return r.json().get("msgArray", []) or []
        except Exception as e:     # noqa: BLE001
            log.warning(f"[tape] MIS：{e}")
            _perf_add("err", 1)
            if _STATE.get("perf"):
                _STATE["perf"]["last_err"] = f"{datetime.now(TW):%H:%M:%S} {type(e).__name__}: {str(e)[:80]}"
            _CLIENT["c"] = None
            return []
        finally:
            _perf_add("req", time.time() - t_r)
            _perf_add("n_req", 1)

    if len(exs) == 1:
        return one(exs[0])
    with ThreadPoolExecutor(min(len(exs), 4)) as ex_:
        return [x for part in ex_.map(one, exs) for x in part]


def _send(text: str) -> bool:
    import asyncio
    try:
        from server import tg_send
        return bool(asyncio.run(tg_send(text)))
    except Exception as e:     # noqa: BLE001
        log.warning(f"[tape] Telegram：{e}")
        return False


# ── 排程 ─────────────────────────────────────────────────────────────────────
def extra_list(db_path: Optional[str] = None) -> list:
    c = _db(db_path)
    try:
        return [r[0] for r in c.execute("SELECT sid FROM tape_extra ORDER BY added")]
    finally:
        c.close()


def _stock_info(sid: str) -> Optional[tuple]:
    try:
        from yahoo_price import get_stock_list
        st = get_stock_list()
        r = st[st["stock_id"].astype(str) == sid]
        return (str(r["type"].iloc[0]), str(r["stock_name"].iloc[0])) if len(r) else None
    except Exception:     # noqa: BLE001
        return None


def add_extra(sid: str, db_path: Optional[str] = None, info_fn=None) -> dict:
    """B146 用戶「我想要看即時的」：自己加要盯的股票（一直保留，每天都盯），盤中加了馬上開始錄"""
    sid = str(sid).strip()
    info = (info_fn or _stock_info)(sid)
    if not info:
        return {"ok": False, "msg": f"找不到 {sid}（只收上市櫃一般股票）"}
    c = _db(db_path)
    try:
        c.execute("INSERT OR IGNORE INTO tape_extra (sid, added) VALUES (?, ?)", (sid, datetime.now(TW).isoformat()))
        c.commit()
    finally:
        c.close()
    with _LOCK:
        if _STATE["day"] and sid not in _STATE["st"]:
            _STATE["watch"].append(sid)
            _STATE["mkt"][sid], _STATE["names"][sid] = info
            _STATE["st"][sid] = {"prev": None, "bars": {}, "saved": set(), "q": None}
        _STATE.setdefault("extra", set()).add(sid)
    return {"ok": True, "sid": sid, "name": info[1]}


def del_extra(sid: str, db_path: Optional[str] = None) -> dict:
    c = _db(db_path)
    try:
        c.execute("DELETE FROM tape_extra WHERE sid=?", (str(sid),))
        c.commit()
    finally:
        c.close()
    _STATE.setdefault("extra", set()).discard(str(sid))
    return {"ok": True}


def _prepare(day: str, watch_fn=None, db_path: Optional[str] = None, wide_fn=None, pre_fn=None) -> None:
    ids, mkt, names = (watch_fn or _watch_default)(day)
    ids = list(ids)
    pre = set()
    try:                                                             # B152：盤前試撮標到的（低開急拉等）接著盯，開盤後看外盤是否 1:3
        if pre_fn is None:
            from preopen_live import flagged as pre_fn
        for sid, pm, pn in pre_fn(day):
            pre.add(sid)
            if sid not in mkt:
                mkt[sid], names[sid] = pm, pn
            if sid not in ids:
                ids.append(sid)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[tape] 盤前標記：{e}")
    if wide_fn is None and watch_fn is not None:                     # 測試只給第一層：第二層空的
        wide_fn = lambda d: ([], {}, {})                             # noqa: E731
    try:
        wids, wmkt, wnames = (wide_fn or _watch_wide)(day)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[tape] 第二層清單：{e}")
        wids, wmkt, wnames = [], {}, {}
    promo = {}
    c = _db(db_path)
    try:                                                             # 機器重開：今天升上來的接回來
        for r in c.execute("SELECT sid, m, name, vx, rng FROM tape_promo WHERE day=?", (day,)):
            promo[r["sid"]] = {"m": r["m"], "vx": r["vx"], "rng": r["rng"]}
            if r["sid"] not in ids and r["sid"] in wmkt:
                ids.append(r["sid"])
                mkt[r["sid"]], names[r["sid"]] = wmkt[r["sid"]], r["name"] or wnames.get(r["sid"], "")
    finally:
        c.close()
    ext = extra_list(db_path)
    for sid in ext:                                                  # 自己加的排前面
        if sid not in mkt:
            info = _stock_info(sid)
            if info:
                mkt[sid], names[sid] = info
        if sid in mkt and sid not in ids:
            ids = [sid] + ids
    _STATE["extra"] = set(ext)
    old = _load_bars(day, db_path)                                   # 機器重開：今天錄過的接回來
    st = {s: {"prev": None, "bars": old.get(s, {}), "saved": set(old.get(s, {})), "q": None} for s in ids}
    wids = [x for x in wids if x not in st]
    _STATE.update(day=day, watch=ids, mkt=mkt, names=names, st=st, res={}, sigs={}, checked=None, sec=None, error=None,
                  closed=False, last_m=None, n_items=0, promo=promo, pre=pre,
                  wide={"ids": wids, "mkt": wmkt, "names": wnames, "snap": {}, "i": 0})
    _perf_reset()
    try:
        _prune(day, db_path)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[tape] 清舊資料：{e}")
    log.info(f"[tape] {day} 盯 {len(ids)} 檔、第二層 {len(wids)} 檔")


def wide_check(snaps: list, m: int, price: Optional[float], up: Optional[float] = None) -> Optional[dict]:
    """B147 第二層（每分鐘一次快照）：價格壓著＋量突然放大 → {vx, rng, vol10}；不符合回 None。
    snaps＝[(分鐘, 成交價, 今天累計張數)]（舊→新）。壓著＝最近 30 分鐘高低差 ≤ BOX、還沒漲停；
    量放大＝最近 10 分鐘的量 ≥ WIDE_VOL_X × 今天前面平均每 10 分鐘的量，而且 ≥ WIDE_MIN_LOTS 張"""
    if price is None or not snaps or snaps[0][0] > m - 30 or (up and price >= up):
        return None
    ps = [p for t, p, v in snaps if t >= m - 30 and p is not None] + [price]
    rng = (max(ps) - min(ps)) / price
    if rng > BOX:
        return None
    base = [x for x in snaps if x[0] <= m - 10]
    if not base:
        return None
    t10, v10 = base[-1][0], base[-1][2]
    t0, v0 = snaps[0][0], snaps[0][2]
    vol10 = snaps[-1][2] - v10
    if t10 - t0 < 10 or vol10 < WIDE_MIN_LOTS:
        return None
    avg = (v10 - v0) / (t10 - t0) * 10
    vx = vol10 / avg if avg > 0 else 99.0
    return {"vx": round(vx, 1), "rng": round(rng, 4), "vol10": vol10} if vx >= WIDE_VOL_X else None


def _wide_step(day: str, m: int, fetch_fn=None, db_path: Optional[str] = None) -> int:
    """每次 tick 輪一組（約 50 檔＝1 次請求）；符合就升到第一層。回傳這次升了幾檔"""
    W = _STATE["wide"]
    if not W["ids"]:
        return 0
    g = W["i"] % WIDE_GROUPS
    W["i"] += 1
    codes = [x for x in W["ids"][g::WIDE_GROUPS] if x not in _STATE["st"]]
    if not codes:
        return 0
    items = (fetch_fn or _fetch)(codes, W["mkt"])
    new = 0
    for it in items:
        q = parse_item(it)
        if not q or q["sid"] not in W["mkt"] or q["sid"] in _STATE["st"]:
            continue
        sn = W["snap"].setdefault(q["sid"], [])
        if q["price"] is None and sn:
            q["price"] = sn[-1][1]
        if sn and sn[-1][0] == m:
            sn[-1] = (m, q["price"], q["v"])
        else:
            sn.append((m, q["price"], q["v"]))
        if len(sn) > 400:
            del sn[1:len(sn) - 60]                                   # 留第一筆（算今天平均）＋最近 60 分鐘
        if not (PROMO_START <= m <= PROMO_END) or len(_STATE["promo"]) >= PROMO_MAX:
            continue
        w = wide_check(sn, m, q["price"], q["up"])
        if w:
            sid = q["sid"]
            name = W["names"].get(sid) or q["name"]
            _STATE["watch"].append(sid)
            _STATE["mkt"][sid], _STATE["names"][sid] = W["mkt"][sid], name
            _STATE["st"][sid] = {"prev": None, "bars": {}, "saved": set(), "q": None}
            _STATE["promo"][sid] = {"m": m, "vx": w["vx"], "rng": w["rng"]}
            new += 1
            c = _db(db_path)
            try:
                c.execute("INSERT OR IGNORE INTO tape_promo (day, sid, m, name, vx, rng) VALUES (?,?,?,?,?,?)", (day, sid, m, name, w["vx"], w["rng"]))
                c.commit()
            finally:
                c.close()
            log.info(f"[tape] 升級 {sid} {name}：量 {w['vx']} 倍、30 分高低差 {w['rng'] * 100:.1f}%")
    return new


def _ingest(items: list, m: int) -> None:
    for it in items:
        cur = parse_item(it)
        if not cur or cur["sid"] not in _STATE["st"]:
            continue
        s = _STATE["st"][cur["sid"]]
        cls = classify(s["prev"], cur)
        cur["side"] = cls["side"]
        _perf_add("snaps", 1)
        if cur["price"] is None:
            _perf_add("no_px", 1)
        if s["prev"] is not None:
            add_bar(s["bars"], m, cur, cls)
        if cur["price"] is None and s["prev"] is not None:
            cur["price"] = s["prev"].get("price")                    # 這一刻沒有成交價：沿用上一次（只拿來比較）
        if cur["price"] is None:
            cur["price"] = cur.get("mid")                             # B149：連上一次都沒有（常態）→ 買賣中間價，四個條件才判得了
        s["prev"], s["q"] = cur, cur


def _flush(day: str, upto_m: int, db_path: Optional[str] = None) -> None:
    rows = []
    for sid, s in _STATE["st"].items():
        for m, b in s["bars"].items():
            if m < upto_m and m not in s["saved"]:
                rows.append((sid, b))
                s["saved"].add(m)
    _save_bars(day, rows, db_path)


def _lines(xs: list, side: int) -> list:
    out = []
    for x in xs:
        e = x["eval"]
        out.append(f"{'🔥' if side > 0 else '🧊'} <b>{x['sid']} {x['name']}</b> {x['price']:g}　外盤 {e['ratio'] * 100:.0f}%"
                   f"、大單淨{'買' if e['big_net'] >= 0 else '賣'} {abs(e['big_net']):,} 張、30 分鐘高低差 {e['rng'] * 100:.1f}%、MACD {MACD_TXT.get(e['macd'], e['macd'])}")
    return out


MACD_TXT = {"golden": "金叉", "pre_golden": "準備金叉", "dead": "死叉", "pre_dead": "準備死叉", "up": "多", "down": "空", None: "—"}


def _evaluate_all(day: str, m: int, now: datetime, send_fn=None, push: bool = True, db_path: Optional[str] = None) -> list:
    res, new = {}, []
    for sid, s in _STATE["st"].items():
        q = s["q"] or {}
        bars = [s["bars"][k] for k in sorted(s["bars"]) if k < m]
        e = evaluate(bars, q.get("price"), q.get("up"), q.get("dn"), m - 1)
        if not e.get("ok"):
            continue
        x = {"sid": sid, "name": _STATE["names"].get(sid, ""), "price": q.get("price"), "y": q.get("y"), "eval": e}
        res[sid] = x
        if SIG_START <= m <= SIG_END:
            for side, key in ((1, "sig_long"), (-1, "sig_short")):
                if e[key] and (sid, side) not in _STATE["sigs"]:
                    _STATE["sigs"][(sid, side)] = {"sid": sid, "name": x["name"], "side": side, "m": m - 1, "price": x["price"], "close": None}
                    new.append((side, x))
    _STATE["res"] = res
    found = list(new)
    if new:
        c = _db(db_path)
        try:
            c.executemany("INSERT OR IGNORE INTO tape_sig (day, sid, side, m, price, info) VALUES (?,?,?,?,?,?)",
                          [(day, x["sid"], side, m - 1, x["price"], json.dumps({k: v for k, v in x["eval"].items() if k != "wins"}, ensure_ascii=False))
                           for side, x in new])
            c.commit()
        finally:
            c.close()
        new = [(sd, x) for sd, x in new if sd > 0]                        # B288 用戶 12/31：偏空的不用通知（上面照樣記錄）
        if push and new:
            txt = "\n".join([f"🔥 <b>盤中掛單：尾盤候選</b>　{now:%H:%M}（外盤 65% 以上＋大單買、壓著、MACD 金叉；還沒回測 △）"]
                            + _lines([x for _, x in new], 1)
                            + ["外盤／內盤是 6 秒快照推的，不是逐筆；細節看網站「🔥 盤中掛單」頁。"])
            ok = (send_fn or _send)(txt)
            if ok:
                c = _db(db_path)
                try:
                    c.executemany("UPDATE tape_sig SET pushed=1 WHERE day=? AND sid=? AND side=?", [(day, x["sid"], sd) for sd, x in new])
                    c.commit()
                finally:
                    c.close()
    return found


def _close(day: str, fetch_fn=None, db_path: Optional[str] = None) -> None:
    items = (fetch_fn or _fetch)(_STATE["watch"], _STATE["mkt"])
    rows = []
    for it in items:
        q = parse_item(it)
        if not q or q["sid"] not in _STATE["st"] or q["price"] is None:
            continue
        rows.append((day, q["sid"], _STATE["names"].get(q["sid"], ""), q["price"], _f(it.get("h")), _f(it.get("l")), q["y"], q["up"]))
        for side in (1, -1):
            sg = _STATE["sigs"].get((q["sid"], side))
            if sg:
                sg["close"] = q["price"]
    if not rows:
        return
    c = _db(db_path)
    try:
        c.executemany("INSERT OR REPLACE INTO tape_day (day, sid, name, close, high, low, prev, up) VALUES (?,?,?,?,?,?,?,?)", rows)
        c.executemany("UPDATE tape_sig SET close=? WHERE day=? AND sid=?", [(r[3], day, r[1]) for r in rows])
        c.commit()
    finally:
        c.close()
    _STATE["closed"] = True


def tick(now: Optional[datetime] = None, fetch_fn=None, watch_fn=None, send_fn=None, push: bool = True, db_path: Optional[str] = None,
         wide_fn=None) -> dict:
    """排程每 6 秒呼叫：09:00～13:25 抓、每分鐘判一次；13:31～13:45 記收盤一次"""
    now = now or datetime.now(TW)
    m = now.hour * 60 + now.minute
    if now.weekday() >= 5 or not (9 * 60 <= m <= CLOSE_END):
        return {"skip": "時間外"}
    if not _LOCK.acquire(blocking=False):
        return {"skip": "上一次還沒跑完"}
    t0 = time.time()
    try:
        day = now.strftime("%Y%m%d")
        if _STATE["day"] != day:
            _prepare(day, watch_fn, db_path, wide_fn)
        if not _STATE["watch"]:
            return {"skip": "沒有股票可盯"}
        if m >= CLOSE_START:
            if not _STATE["closed"]:
                _flush(day, 24 * 60, db_path)
                _close(day, fetch_fn, db_path)
            return {"close": _STATE["closed"]}
        if m >= POLL_END:
            return {"skip": "收盤集合競價"}
        items = fetch_fn(_STATE["watch"], _STATE["mkt"]) if fetch_fn else _fetch(_STATE["watch"], _STATE["mkt"], stream=True)
        t1 = time.time()
        _ingest(items, m)
        _STATE["n_items"] = len(items)
        try:
            _wide_step(day, m, fetch_fn, db_path)                    # 第二層：這 6 秒輪一組
        except Exception as e:     # noqa: BLE001
            log.warning(f"[tape] 第二層：{e}")
        t2 = time.time()
        new = []
        if _STATE["last_m"] != m:
            _flush(day, m, db_path)
            new = _evaluate_all(day, m, now, send_fn, push, db_path)
            _STATE["last_m"] = m
        t3 = time.time()
        sec = t3 - t0
        P = _STATE.get("perf")
        if P is not None:                                            # B150：每一輪花多久（抓前 100 檔／第二層／判條件）
            P["ticks"] += 1
            P["sum_sec"] += sec
            P["max_sec"] = max(P["max_sec"], sec)
            P["slow"] += sec > 6
            P["wide"] += t2 - t1
            P["eval"] += t3 - t2
            P["last"] = {"at": now.strftime("%H:%M:%S"), "fetch": round(t1 - t0, 2), "wide": round(t2 - t1, 2), "eval": round(t3 - t2, 2)}
        _STATE.update(checked=now.strftime("%H:%M:%S"), sec=round(sec, 1), error=None if items else "MIS 沒有回資料")
        return {"items": len(items), "new": len(new)}
    except Exception as e:     # noqa: BLE001
        _STATE["error"] = f"{type(e).__name__}: {e}"
        log.warning(f"[tape] {e}")
        return {"error": str(e)}
    finally:
        _LOCK.release()


def _row(sid: str, name: str, mine: bool, q: dict, bs: list, e: dict) -> dict:
    """一檔的顯示資料：即時（_STATE）和最後一盤（資料庫重算）共用"""
    B, S_ = sum(b["buy"] for b in bs), sum(b["sell"] for b in bs)
    tot = sum(b["v"] for b in bs)
    no = {"c1": False, "c2": False, "c3": False, "c4": False}
    p, y = q.get("price"), q.get("y")
    return {"sid": sid, "name": name, "mine": mine, "price": p,
            "chg": round(p / y - 1, 4) if p and y else None, "ratio": round(B / (B + S_), 3) if B + S_ else None, "buy": B, "sell": S_,
            "cov": round((B + S_) / tot, 3) if tot else None, "ok_ratio": B + S_ >= MIN_CLS and bool(tot) and (B + S_) / tot >= MIN_COV,
            "big_net": sum(b["bbuy"] - b["bsell"] for b in bs),
            "bid5": q.get("bid5"), "ask5": q.get("ask5"), "book_lv": q.get("book_lv"), "rng": e.get("rng"), "macd": e.get("macd"),
            # B207 用戶 12/18「要看得出內外盤掛單數量跟即時的成交」：總量、最新一筆、最佳一檔買賣價／張、最近 1 分鐘外盤／內盤
            "vol": q.get("v") if q.get("v") is not None else (tot or None), "tv": q.get("tv"), "bid": q.get("bid"), "ask": q.get("ask"),
            "bid1v": q.get("bid1v"), "ask1v": q.get("ask1v"),
            "m_buy": bs[-1]["buy"] if bs else None, "m_sell": bs[-1]["sell"] if bs else None,
            "long": e.get("long") or no, "short": e.get("short") or no, "n_long": e.get("n_long", 0), "n_short": e.get("n_short", 0),
            "sig_long": e.get("sig_long", False), "sig_short": e.get("sig_short", False)}


def _hm(m) -> Optional[str]:
    return None if m is None else f"{m // 60:02d}:{m % 60:02d}"


def _mark_promo(rows: list, promo: dict) -> None:
    for r in rows:
        p = promo.get(r["sid"])
        r["promo"] = {"time": _hm(p["m"]), "vx": p["vx"], "rng": p["rng"]} if p else None


def _finish(rows: list, sigs: list) -> tuple:
    rows.sort(key=lambda r: (not r["mine"], -((r["ratio"] or 0) if r.get("ok_ratio") else -1)))   # B159 用戶：外盤多的排上面
    rows = [r for r in rows if r["price"] is not None or r["mine"]]
    cl = sum(r["cov"] or 0 for r in rows) / len(rows) if rows else None
    sigs = sorted(sigs, key=lambda s: s["m"])
    for s_ in sigs:
        s_["time"] = f"{s_['m'] // 60:02d}:{s_['m'] % 60:02d}"
        s_["ret"] = round(s_["close"] / s_["price"] - 1, 4) if s_.get("close") and s_.get("price") else None
    return rows, sigs, (None if cl is None else round(cl, 3))


_META = {"rule": {"ratio": RATIO, "big_ntd": BIG_NTD, "box": BOX, "min_cls": MIN_CLS, "min_cov": MIN_COV},
         "window": "交易日 09:00～13:25 每 6 秒；09:30～13:10 每分鐘判一次；還沒回測 △"}


def last_day(db_path: Optional[str] = None) -> Optional[str]:
    c = _db(db_path)
    try:
        return c.execute("SELECT MAX(day) FROM tape_bar").fetchone()[0]
    finally:
        c.close()


def replay_status(day: Optional[str] = None, db_path: Optional[str] = None, names_fn=None) -> dict:
    """B147 用戶「可以顯示最後一盤的資料嗎」：從 tape.db 把最後一個錄過的交易日重算成收盤那一刻的樣子
    （伺服器重開、收盤後、隔天開盤前都看得到）。四個條件用最後一根 1 分 K 判；價格用收盤價（沒記到收盤就用最後一根）。"""
    day = day or last_day(db_path)
    ext = set(extra_list(db_path))
    out = {"day": day, "replay": True, "checked": None, "sec": None, "n_watch": 0, "n_wide": 0, "n_promo": 0, "n_items": 0, "cov": None, "error": None,
           "closed": False, "rows": [], "sigs": [], "extra": sorted(ext), **_META}
    if not day:
        return out
    bars = _load_bars(day, db_path)
    c = _db(db_path)
    try:
        close = {r["sid"]: dict(r) for r in c.execute("SELECT * FROM tape_day WHERE day=?", (day,))}
        sigs = [dict(r) for r in c.execute("SELECT sid, side, m, price, close, info FROM tape_sig WHERE day=?", (day,))]
        promo = {r["sid"]: dict(r) for r in c.execute("SELECT sid, m, name, vx, rng FROM tape_promo WHERE day=?", (day,))}
    finally:
        c.close()
    names = {s: (close.get(s) or {}).get("name") or (promo.get(s) or {}).get("name") or "" for s in bars}
    if any(not v for v in names.values()):
        try:
            names.update({k: v for k, v in (names_fn or _names_all)().items() if k in names and not names[k]})
        except Exception:     # noqa: BLE001
            pass
    rows, last_m = [], 0
    for sid, bd in bars.items():
        bs = [bd[k] for k in sorted(bd)]
        cl = close.get(sid) or {}
        p = cl.get("close") or next((b["c"] for b in reversed(bs) if b["c"] is not None), None)
        q = {"price": p, "y": cl.get("prev"), "bid5": bs[-1]["bid5"], "ask5": bs[-1]["ask5"]}
        e = evaluate(bs, p, cl.get("up"), None, bs[-1]["m"])
        rows.append(_row(sid, names.get(sid, ""), sid in ext, q, bs, e if e.get("ok") else {}))
        last_m = max(last_m, bs[-1]["m"])
    for s_ in sigs:
        s_["name"] = names.get(s_["sid"], "")
        s_.pop("info", None)
    _mark_promo(rows, promo)
    try:
        from preopen_live import flagged as _pf
        _ps = {x[0] for x in _pf(day)}
    except Exception:     # noqa: BLE001
        _ps = set()
    for r in rows:
        r["pre"] = r["sid"] in _ps
    rows, sigs, cov = _finish(rows, sigs)
    out.update(checked=f"{last_m // 60:02d}:{last_m % 60:02d}", n_watch=len(bars), cov=cov, closed=bool(close), rows=rows, sigs=sigs,
               n_promo=len(promo))
    return out


def _names_all() -> dict:
    from yahoo_price import get_stock_list
    st = get_stock_list()
    return dict(zip(st["stock_id"].astype(str), st["stock_name"]))


def _perf_view() -> Optional[dict]:
    """B150：給網站看的摘要（每輪平均幾秒、超過 6 秒幾成、MIS 錯幾次、沒有成交價幾成）"""
    P = _STATE.get("perf") or {}
    n = P.get("ticks") or 0
    if not n:
        return None
    nr = P.get("n_req") or 0
    return {"ticks": n, "avg_sec": round(P["sum_sec"] / n, 2), "max_sec": round(P["max_sec"], 1), "slow_pct": round(P["slow"] / n, 3),
            "avg_lock_wait": round(P["lock_wait"] / nr, 2) if nr else None, "avg_req": round(P["req"] / nr, 2) if nr else None,
            "avg_wide": round(P["wide"] / n, 2), "avg_eval": round(P["eval"] / n, 2), "n_req": nr, "err": P["err"], "rebuild": P["rebuild"],
            "cookie_fail": P["cookie_fail"], "no_px_pct": round(P["no_px"] / P["snaps"], 3) if P.get("snaps") else None,
            "last": P.get("last"), "last_err": P.get("last_err")}


def live_status(db_path: Optional[str] = None) -> dict:
    """給網站：今天盯幾檔、最後抓的時間、分類比例、每檔四個條件（照符合數排序）、今天的訊號（13:31 以後有收盤價）。
    B147：記憶體裡沒有（伺服器重開）或資料庫有更新的一天 → 改給最後一盤（replay_status）"""
    try:
        ld = last_day(db_path)
    except Exception:     # noqa: BLE001
        ld = None
    if ld and (_STATE["day"] is None or ld > _STATE["day"] or not _STATE["checked"]):
        return replay_status(ld, db_path)
    ext = _STATE.get("extra") or set()
    rows = []
    for sid, s in list(_STATE["st"].items()):                        # 即時（每 6 秒）：價格、外盤比、大單淨買、五檔；四個條件每分鐘判一次
        e = (_STATE["res"].get(sid) or {}).get("eval") or {}
        rows.append(_row(sid, _STATE["names"].get(sid, ""), sid in ext, s.get("q") or {}, list(s["bars"].values()), e))
    if _STATE["day"] is None:
        try:
            ext = set(extra_list(db_path))
        except Exception:     # noqa: BLE001
            pass
    _mark_promo(rows, _STATE["promo"])
    for r in rows:
        r["pre"] = r["sid"] in _STATE.get("pre", ())
    rows, sigs, cov = _finish(rows, [dict(v) for v in _STATE["sigs"].values()])
    return {"day": _STATE["day"], "replay": False, "checked": _STATE["checked"], "sec": _STATE["sec"], "n_watch": len(_STATE["watch"]),
            "n_wide": len(_STATE["wide"]["ids"]), "n_promo": len(_STATE["promo"]),
            "n_items": _STATE["n_items"], "cov": cov, "error": _STATE["error"], "closed": _STATE["closed"], "rows": rows, "sigs": sigs,
            "perf": _perf_view(),
            "extra": sorted(ext), **_META}


def sig_hist(db_path: Optional[str] = None, cost: float = 0.0002) -> dict:
    """B204 ④ 怎麼做的「累積成績」：有收盤價的訊號，訊號價 → 當天收盤（做空反過來、扣來回 0.02%）。只是紀錄，不是回測"""
    c = _db(db_path)
    try:
        rows = [dict(r) for r in c.execute("SELECT day, side, price, close FROM tape_sig WHERE close IS NOT NULL AND price > 0")]
    finally:
        c.close()
    out = {"days": len({r["day"] for r in rows})}
    for k, side in (("long", 1), ("short", -1)):
        rs = [side * (r["close"] / r["price"] - 1) - cost for r in rows if r["side"] == side]
        out[k] = {"n": len(rs), "win": round(sum(x > 0 for x in rs) / len(rs), 3) if rs else None,
                  "mean": round(sum(rs) / len(rs), 5) if rs else None}
    return out


def bars_export(day: str, db_path: Optional[str] = None) -> dict:
    """給研究下載：那一天全部 1 分 K＋訊號＋收盤"""
    c = _db(db_path)
    try:
        bars = [dict(r) for r in c.execute("SELECT * FROM tape_bar WHERE day=? ORDER BY sid, m", (day,))]
        sigs = [dict(r) for r in c.execute("SELECT * FROM tape_sig WHERE day=?", (day,))]
        days = [dict(r) for r in c.execute("SELECT * FROM tape_day WHERE day=?", (day,))]
        have = [r[0] for r in c.execute("SELECT DISTINCT day FROM tape_bar ORDER BY day")]
    finally:
        c.close()
    return {"day": day, "days": have, "bars": bars, "sigs": sigs, "close": days}
