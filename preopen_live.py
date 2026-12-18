"""B152 盤前試撮追蹤（PLAN-B152；用戶 12/4 群組看到的說法）——規則是照用戶描述轉成的，還沒回測，一律 △。
用戶原話：「08:30 看到 08:55 可以看到主力想幹嘛；像有些強勢股隔天試撮一直壓在綠燈（跌停），然後 50 分的時候快速變成平盤然後戳漲，
這種開盤都是大行情」「這是在試撮階段：本來一開始價錢壓很低，越靠近開盤價錢快速拉升的；如果開盤後又配 1:3 左右（外盤），通常會有大行情」。
做法：08:30～08:59:50 每 10 秒抓證交所 MIS（盤前會揭示試撮價），09:00:20～09:01:50 再抓幾次記開盤價，存 chip_data/preopen.db；
盯「最近 3 天漲停或 5 天漲 15% 以上」的強勢股（最多 300 檔）＋成交值前 100 ＋自己加的。
標記：🚀 低開急拉（surge）、⭐ 跌停翻平（limit_flip）、壓綠翻平（green_flip）、⏳ 壓低中（pressing）。08:59 推一次 Telegram；
被標到的股票會被 tape_live 接走，開盤後看外盤比例（1:3＝外盤 ≥ 75%）。13:36 記收盤，每天結果存 pre_day 供日後回測。
證交所不公開盤前試撮歷史，所以現在只能從今天開始錄；MIS 盤前哪個欄位是試撮價還不確定，原始欄位全存（pre_snap.j）以便校正。"""
import json
import logging
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from typing import Optional

log = logging.getLogger(__name__)
TW = timezone(timedelta(hours=8))
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chip_data", "preopen.db")

# ── 規則門檻：用戶描述轉成的規則，還沒回測 △（秒數＝當天 00:00 起算）──────────────
T_START, T_850, T_900 = 8 * 3600 + 30 * 60, 8 * 3600 + 50 * 60, 9 * 3600     # 08:30、08:50、09:00
T_OPEN_FETCH = 9 * 3600 + 20                                                  # 09:00:20 起才抓開盤價
T_END = 9 * 3600 + 2 * 60                                                     # 09:02 以後不抓
PUSH_FROM, PUSH_TO = 8 * 3600 + 59 * 60, 8 * 3600 + 59 * 60 + 30              # 08:59:00～08:59:30 推播
MIN_EARLY = 20            # 08:30～08:49 快照至少幾筆才判（10 秒一筆，滿的是 120 筆）
MIN_PRESS = 6             # 壓低中至少幾筆（1 分鐘）才算
GREEN_SHARE = 0.7         # 壓綠／跌停的時間佔 08:30～08:50 的幾成
LIMIT_TOL = 1.001         # 試撮價 ≤ 跌停價 × 這個＝算在跌停（容許一檔誤差）
SURGE_LOW = -0.03         # 🚀 08:30～08:50 最低試撮價 ≤ 昨收 −3%
SURGE_RISE = 0.03         # 🚀 從最低拉到 08:59 的最後一筆 ≥ 昨收 3%
SURGE_LATE = 0.6          # 🚀 拉升的 6 成以上發生在 08:50 以後
PRESS_NOW = -0.01         # ⏳ 現價還在昨收 −1% 以下
RATIO_OK = 0.75           # 開盤後外盤 ≥ 75%＝「1:3」
STRONG_LIMIT = 0.095      # 強勢股：最近 3 天任一天漲 ≥ 9.5%（漲停）
STRONG_5D = 0.15          # 或最近 5 天漲 ≥ 15%
STRONG_MAX = 300
KEEP_DAYS = 120
MAX_POINTS = 180
GRID = 10                 # 走勢用 10 秒一格

_STATE = {"day": None, "watch": [], "mkt": {}, "st": {}, "checked": None, "closed": False, "pushed": False, "src": {}, "error": None}
_LOCK = threading.Lock()


def _f(s) -> Optional[float]:
    try:
        return float(s) if s not in (None, "", "-") else None
    except (TypeError, ValueError):
        return None


def _first(s) -> Optional[float]:
    """b／a 欄位是「價_價_價…」→ 第一檔（> 0 才算）"""
    for x in str(s or "").split("_"):
        v = _f(x)
        if v is not None:
            return v if v > 0 else None
    return None


def trial_price(it: dict) -> tuple:
    """MIS 一筆 → (試撮價, 來源)。z 是數字用 z；否則 pz；否則買一＝賣一用它；否則買一；否則賣一；都沒有 (None, None)。
    ※ 盤前哪個欄位才是試撮價還沒親眼確認，所以先照這個順序猜，pre_snap 存全部原始欄位，上線第一天看 src_count 再校正"""
    sz = _f(it.get("sjz"))                                          # B189 永豐：交易所標成「試撮」的那幾筆＝確定的試撮價
    if sz is not None and sz > 0:
        return sz, "永豐試撮"
    z = _f(it.get("z"))
    if z is not None and z > 0:
        return z, "z"
    pz = _f(it.get("pz"))
    if pz is not None and pz > 0:
        return pz, "pz"
    b, a = _first(it.get("b")), _first(it.get("a"))
    if b is not None and a is not None and b == a:
        return b, "ba"
    if b is not None:
        return b, "b"
    if a is not None:
        return a, "a"
    return None, None


# ── 型態判斷（純函式）────────────────────────────────────────────────────────
def hms(sec) -> Optional[str]:
    return None if sec is None else f"{int(sec) // 3600:02d}:{int(sec) % 3600 // 60:02d}:{int(sec) % 60:02d}"


def classify(path: list, y: Optional[float], dn: Optional[float]) -> dict:
    """path＝[(秒數, 試撮價)]（舊→新）、y＝昨收、dn＝跌停價。回傳
    ok（08:30～08:49 夠不夠 20 筆）、n_early、green_share、limit_share、low_pct（08:30～08:50 最低／昨收−1）、p850、last（08:59:59 前最後一筆）、
    flip_ts（08:50 後第一次 ≥ 昨收）、rise（從最低拉到 last，佔昨收幾 %）、surge／limit_flip／green_flip／pressing。
    門檻都是用戶描述轉的規則，還沒回測 △。"""
    out = {"ok": False, "n_early": 0, "green_share": None, "limit_share": None, "low_pct": None, "p850": None, "last": None,
           "flip_ts": None, "rise": None, "surge": False, "limit_flip": False, "green_flip": False, "pressing": False, "cur": None}
    if not path or not y or y <= 0:
        return out
    pre = [(t, p) for t, p in path if t < T_900]
    early = [(t, p) for t, p in pre if t < T_850]
    late = [(t, p) for t, p in pre if t >= T_850]
    out["cur"] = path[-1][1]
    out["n_early"] = len(early)
    if early:
        out["green_share"] = round(sum(p < y for _, p in early) / len(early), 3)
        out["limit_share"] = round(sum(p <= dn * LIMIT_TOL for _, p in early) / len(early), 3) if dn else 0.0
        out["low_pct"] = round(min(p for _, p in early) / y - 1, 4)
        out["p850"] = early[-1][1]
    if pre:
        out["last"] = pre[-1][1]
    out["flip_ts"] = next((t for t, p in late if p >= y), None)
    if out["last"] is not None and early:
        low = min(p for _, p in early)
        out["rise"] = round((out["last"] - low) / y, 4)
    # 盤前進行中：目前為止最低 ≤ −3%、現價還在 −1% 以下
    if len(early) >= MIN_PRESS and out["low_pct"] is not None and out["low_pct"] <= SURGE_LOW and pre and pre[-1][1] / y - 1 <= PRESS_NOW:
        out["pressing"] = True
    if len(early) < MIN_EARLY:
        return out                                                    # 資料不足：不判型態
    out["ok"] = True
    flipped = out["flip_ts"] is not None and out["last"] is not None and out["last"] >= y
    out["green_flip"] = out["green_share"] >= GREEN_SHARE and flipped
    out["limit_flip"] = out["limit_share"] >= GREEN_SHARE and flipped
    if out["low_pct"] <= SURGE_LOW and out["last"] is not None and out["p850"] is not None and out["rise"] is not None:
        low = min(p for _, p in early)
        out["surge"] = out["rise"] >= SURGE_RISE and (out["last"] - out["p850"]) >= SURGE_LATE * (out["last"] - low) and out["last"] > low
    if out["surge"] or out["limit_flip"] or out["green_flip"]:
        out["pressing"] = False
    return out


def flags_of(c: dict) -> list:
    return [k for k in ("limit_flip", "surge", "green_flip", "pressing") if c.get(k)]


def _tier(c: dict) -> int:
    return 0 if c["limit_flip"] else 1 if c["surge"] else 2 if c["green_flip"] else 3 if c["pressing"] else 4


# ── 資料庫 ───────────────────────────────────────────────────────────────────
def _db(path: Optional[str] = None) -> sqlite3.Connection:
    c = sqlite3.connect(path or DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.executescript("""
CREATE TABLE IF NOT EXISTS pre_snap (day TEXT, sid TEXT, ts INTEGER, j TEXT, PRIMARY KEY (day, sid, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS pre_watch (day TEXT, sid TEXT, mkt TEXT, name TEXT, why TEXT, y REAL, dn REAL, up REAL, PRIMARY KEY (day, sid));
CREATE TABLE IF NOT EXISTS pre_flag (day TEXT, sid TEXT, mkt TEXT, name TEXT, flags TEXT, PRIMARY KEY (day, sid));
CREATE TABLE IF NOT EXISTS pre_push (day TEXT PRIMARY KEY, at TEXT);
CREATE TABLE IF NOT EXISTS pre_day (day TEXT, sid TEXT, name TEXT, why TEXT, y REAL, dn REAL, up REAL, green_share REAL, limit_share REAL,
  low_pct REAL, flip_ts INTEGER, last REAL, open REAL, high REAL, low REAL, close REAL, limit_flip INTEGER, green_flip INTEGER, pushed INTEGER,
  surge INTEGER, rise REAL, p850 REAL, tape_ratio REAL, tape_cov REAL, tape75 INTEGER, PRIMARY KEY (day, sid));
""")
    return c


def _prune(day: str, path: Optional[str] = None) -> None:
    cut = (datetime.strptime(day, "%Y%m%d") - timedelta(days=KEEP_DAYS)).strftime("%Y%m%d")
    c = _db(path)
    try:
        for t in ("pre_snap", "pre_watch", "pre_flag", "pre_push", "pre_day"):
            c.execute(f"DELETE FROM {t} WHERE day < ?", (cut,))
        c.commit()
    finally:
        c.close()


def flagged(day: str, db_path: Optional[str] = None) -> list:
    """今天盤前被標到（🚀／⭐／壓綠翻平）的股票 → [(代號, 市場, 股名)]，給 tape_live 開盤後接著盯外盤比例。讀不到就空清單"""
    p = db_path or DB_PATH
    try:
        if not os.path.exists(p):
            return []
        c = _db(p)
        try:
            return [(r["sid"], r["mkt"], r["name"]) for r in c.execute("SELECT sid, mkt, name FROM pre_flag WHERE day=? ORDER BY sid", (day,))]
        finally:
            c.close()
    except Exception as e:     # noqa: BLE001
        log.warning(f"[preopen] flagged：{e}")
        return []


# ── 盯哪些 ───────────────────────────────────────────────────────────────────
def strong_list(day: str, price_db: Optional[str] = None, stock_df=None) -> tuple:
    """強勢股：最近 3 個交易日任一天漲停（收盤／前日收盤 −1 ≥ 9.5%）或最近 5 日漲 ≥ 15%；一般股票、依前一日成交金額排序最多 300 檔。
    → (代號清單, {代號: 市場}, {代號: 股名}, {代號: 入選原因})"""
    if stock_df is None:
        from yahoo_price import get_stock_list
        stock_df = get_stock_list()
    if price_db is None:
        from price_cache import DB_PATH as PDB
        price_db = str(PDB)
    mkt = dict(zip(stock_df["stock_id"].astype(str), stock_df["type"]))
    nm = dict(zip(stock_df["stock_id"].astype(str), stock_df["stock_name"]))
    c = sqlite3.connect(price_db, timeout=30)
    try:
        ds = sorted({r[0] for r in c.execute("SELECT DISTINCT date FROM price_daily ORDER BY date DESC LIMIT 40")
                     if str(r[0]).replace("-", "") < day}, reverse=True)[:6]
        if len(ds) < 4:
            return [], {}, {}, {}
        q = ",".join("?" * len(ds))
        rows = c.execute(f"SELECT stock_id, date, close, volume FROM price_daily WHERE date IN ({q})", ds).fetchall()
    finally:
        c.close()
    cl, amt = {}, {}
    for sid, d, close, vol in rows:
        sid = str(sid)
        if close and close > 0:
            cl.setdefault(sid, {})[d] = close
            if d == ds[0]:
                amt[sid] = close * (vol or 0)
    out = []
    for sid, m in cl.items():
        if sid not in mkt:
            continue
        why = []
        lim = [ds[i] for i in range(min(3, len(ds) - 1)) if ds[i] in m and ds[i + 1] in m and m[ds[i]] / m[ds[i + 1]] - 1 >= STRONG_LIMIT]
        if lim:
            why.append("、".join(f"{str(d).replace('-', '')[4:6]}/{str(d).replace('-', '')[6:8]}" for d in sorted(lim)) + " 漲停")
        if len(ds) >= 6 and ds[0] in m and ds[5] in m and m[ds[0]] / m[ds[5]] - 1 >= STRONG_5D:
            why.append(f"5 日 +{(m[ds[0]] / m[ds[5]] - 1) * 100:.0f}%")
        if why:
            out.append((sid, amt.get(sid, 0), "；".join(why)))
    out.sort(key=lambda x: -x[1])
    out = out[:STRONG_MAX]
    ids = [x[0] for x in out]
    return ids, {s: mkt[s] for s in ids}, {s: nm.get(s, "") for s in ids}, {x[0]: x[2] for x in out}


def _watch_default(day: str) -> tuple:
    """→ (代號清單, {代號: 市場}, {代號: 股名}, {代號: 原因})：強勢股＋tape_live 前 100 檔＋自己加的"""
    import tape_live as TL
    ids, mkt, names, why = strong_list(day)
    ids = list(ids)
    try:
        i2, m2, n2 = TL._watch_default(day)
        for s in i2:
            if s not in mkt:
                ids.append(s)
                mkt[s], names[s], why[s] = m2[s], n2[s], "成交值前 100"
    except Exception as e:     # noqa: BLE001
        log.warning(f"[preopen] 前 100 名清單：{e}")
    try:
        for s in TL.extra_list():
            if s not in mkt:
                info = TL._stock_info(s)
                if info:
                    ids.append(s)
                    mkt[s], names[s] = info
            if s in mkt:
                why[s] = "自己加的" if s not in why else why[s] + "；自己加的"
    except Exception as e:     # noqa: BLE001
        log.warning(f"[preopen] 自己加的清單：{e}")
    return ids, mkt, names, why


def _new_entry(sid: str, name: str, why: str, y=None, dn=None, up=None) -> dict:
    return {"sid": sid, "name": name, "why": why, "y": y, "dn": dn, "up": up, "path": [], "open": None, "px": None, "high": None, "low": None,
            "close": None, "key": None, "known": y is not None}


def _rebuild(day: str, path: Optional[str] = None) -> dict:
    """從資料庫重建那一天每檔的走勢（pre_snap 只存有變的，這裡依 10 秒一格往後補）＋開盤／收盤"""
    c = _db(path)
    try:
        ent = {r["sid"]: _new_entry(r["sid"], r["name"] or "", r["why"] or "", r["y"], r["dn"], r["up"])
               for r in c.execute("SELECT * FROM pre_watch WHERE day=?", (day,))}
        snaps = {}
        for r in c.execute("SELECT sid, ts, j FROM pre_snap WHERE day=? ORDER BY sid, ts", (day,)):
            snaps.setdefault(r["sid"], []).append((r["ts"], json.loads(r["j"])))
        done = {r["sid"]: dict(r) for r in c.execute("SELECT * FROM pre_day WHERE day=?", (day,))}
    finally:
        c.close()
    pre_ts = [t for v in snaps.values() for t, _ in v if t < T_900]
    tmax = max(pre_ts) if pre_ts else None
    for sid, v in snaps.items():
        e = ent.setdefault(sid, _new_entry(sid, "", ""))
        pts, cur, i, pre = [], None, 0, [(t, j) for t, j in v if t < T_900]
        if pre and tmax is not None:
            for t in range(pre[0][0], tmax + 1, GRID):
                while i < len(pre) and pre[i][0] <= t:
                    p, _ = trial_price(pre[i][1])
                    cur = p if p is not None else cur
                    i += 1
                if cur is not None:
                    pts.append((t, cur))
        e["path"] = pts
        for t, j in v:
            if t >= T_900:
                z, o = _f(j.get("z")), _f(j.get("o"))
                e["open"] = e["open"] if e["open"] is not None else o
                e["px"] = z if z is not None else e["px"]
        if e["px"] is None and pts:
            e["px"] = pts[-1][1]
        d = done.get(sid)
        if d:
            e["open"] = d["open"] if d["open"] is not None else e["open"]
            e["high"], e["low"], e["close"] = d["high"], d["low"], d["close"]
    return ent


# ── 抓、判、推 ───────────────────────────────────────────────────────────────
def _send(text: str) -> bool:
    import asyncio
    try:
        from server import tg_send
        return bool(asyncio.run(tg_send(text)))
    except Exception as e:     # noqa: BLE001
        log.warning(f"[preopen] Telegram：{e}")
        return False


def _prepare(day: str, watch_fn=None, db_path: Optional[str] = None) -> None:
    ids, mkt, names, why = (watch_fn or _watch_default)(day)
    old = _rebuild(day, db_path)                                      # 機器重開：今天錄過的接回來
    st = {}
    for s in ids:
        e = old.get(s) or _new_entry(s, names.get(s, ""), why.get(s, ""))
        e["name"], e["why"] = e["name"] or names.get(s, ""), why.get(s, e["why"])
        st[s] = e
    c = _db(db_path)
    try:
        c.executemany("INSERT OR IGNORE INTO pre_watch (day, sid, mkt, name, why, y, dn, up) VALUES (?,?,?,?,?,?,?,?)",
                      [(day, s, mkt.get(s, ""), e["name"], e["why"], e["y"], e["dn"], e["up"]) for s, e in st.items()])
        pushed = c.execute("SELECT 1 FROM pre_push WHERE day=?", (day,)).fetchone() is not None
        c.commit()
    finally:
        c.close()
    _STATE.update(day=day, watch=ids, mkt=mkt, st=st, checked=None, closed=any(e["close"] is not None for e in st.values()), pushed=pushed,
                  src={}, error=None)
    try:
        _prune(day, db_path)
    except Exception as e:     # noqa: BLE001
        log.warning(f"[preopen] 清舊資料：{e}")
    log.info(f"[preopen] {day} 盯 {len(ids)} 檔")


_VOLATILE = ("t", "ts", "tlong", "d", "%")      # 只有時間在變的欄位，不算「有變」
RAW_KEYS = ("c", "n", "sjz", "sjt", "src", "z", "pz", "b", "a", "g", "f", "v", "tv", "ip", "ts", "t", "tlong", "y", "u", "w", "o", "h", "l", "d")


def _ingest(items: list, sec: int, db_path: Optional[str] = None) -> int:
    """這一輪的 MIS 資料 → 記憶體走勢＋存資料庫（跟上一筆一樣就不存）"""
    g = sec // GRID * GRID
    rows, metas, n = [], [], 0
    for it in items:
        sid = str(it.get("c") or "")
        e = _STATE["st"].get(sid)
        if not e:
            continue
        n += 1
        y, dn, up = _f(it.get("y")), _f(it.get("w")), _f(it.get("u"))
        if y and (not e["known"] or e["y"] != y):
            e.update(y=y, dn=dn, up=up, known=True)
            metas.append((_STATE["day"], sid, _STATE["mkt"].get(sid, ""), e["name"], e["why"], y, dn, up))
        e["name"] = e["name"] or str(it.get("n") or "")
        p, src = trial_price(it)
        if sec < T_900:
            if src:
                _STATE["src"][src] = _STATE["src"].get(src, 0) + 1
            if p is not None and (not e["path"] or e["path"][-1][0] < g):
                e["path"].append((g, p))
            if p is not None:
                e["px"] = p
        else:
            z, o = _f(it.get("z")), _f(it.get("o"))
            if o and e["open"] is None:
                e["open"] = o
            e["px"] = z if z else e["px"]
            for k, v in (("high", _f(it.get("h"))), ("low", _f(it.get("l")))):
                if v:
                    e[k] = v
        j = {k: it[k] for k in RAW_KEYS if k in it}
        key = json.dumps({k: v for k, v in j.items() if k not in _VOLATILE}, sort_keys=True, ensure_ascii=False)
        if key != e["key"]:
            e["key"] = key
            rows.append((_STATE["day"], sid, g, json.dumps(j, ensure_ascii=False)))
    if rows or metas:
        c = _db(db_path)
        try:
            c.executemany("INSERT OR REPLACE INTO pre_snap (day, sid, ts, j) VALUES (?,?,?,?)", rows)
            c.executemany("INSERT OR REPLACE INTO pre_watch (day, sid, mkt, name, why, y, dn, up) VALUES (?,?,?,?,?,?,?,?)", metas)
            c.commit()
        finally:
            c.close()
    return n


def _save_flags(day: str, db_path: Optional[str] = None) -> list:
    """08:50 以後每輪把被標到的存起來（tape_live 09:00 起來讀；一旦標到就留著）→ 目前被標到的 [(entry, classify)]"""
    hit = []
    for s, e in _STATE["st"].items():
        c = classify(e["path"], e["y"], e["dn"])
        if c["surge"] or c["limit_flip"] or c["green_flip"]:
            hit.append((e, c))
    if hit:
        cn = _db(db_path)
        try:
            cn.executemany("INSERT OR REPLACE INTO pre_flag (day, sid, mkt, name, flags) VALUES (?,?,?,?,?)",
                           [(day, e["sid"], _STATE["mkt"].get(e["sid"], ""), e["name"], ",".join(flags_of(c))) for e, c in hit])
            cn.commit()
        finally:
            cn.close()
    return hit


def _push_lines(hit: list) -> list:
    hit = sorted(hit, key=lambda x: (_tier(x[1]), x[1]["low_pct"] or 0))
    out = []
    for e, c in hit:
        mark = "⭐" if c["limit_flip"] else "🚀" if c["surge"] else "🔥"
        kind = "跌停翻平" if c["limit_flip"] else "低開急拉" if c["surge"] else "壓綠翻平"
        y = e["y"]
        out.append(f"{mark} <b>{e['sid']} {e['name']}</b> {kind}　最低 {c['low_pct'] * 100:+.1f}%"
                   + (f" → {hms(c['flip_ts'])[:5]} 翻平" if c["flip_ts"] else "")
                   + f" → 08:59 試撮 {c['last']:g}（{(c['last'] / y - 1) * 100:+.1f}%）　拉升 {(c['rise'] or 0) * 100:+.1f}%　<i>{e['why']}</i>")
    return out


def _maybe_push(day: str, now: datetime, hit: list, send_fn=None, db_path: Optional[str] = None) -> bool:
    if _STATE["pushed"] or not hit:
        return False
    txt = "\n".join([f"🌅 <b>盤前試撮：低開急拉／壓綠翻平</b>　{now:%H:%M}（用戶描述的規則；開盤後看外盤是否 1:3）"] + _push_lines(hit)
                    + ["盤前試撮型態，還沒回測 △；細節看網站「🔥 盤中掛單」頁"])
    if (send_fn or _send)(txt):
        _STATE["pushed"] = True
        c = _db(db_path)
        try:
            c.execute("INSERT OR REPLACE INTO pre_push (day, at) VALUES (?,?)", (day, now.isoformat()))
            c.commit()
        finally:
            c.close()
        return True
    return False


def _tape_sums(day: str, sids: list, tape_db: Optional[str] = None) -> dict:
    """tape_live 當天的外盤／內盤／總量 → {sid: (buy, sell, total)}。同一個行程裡有就用記憶體，否則讀 tape.db"""
    out = {}
    try:
        import tape_live as TL
        if TL._STATE.get("day") == day:
            for s in sids:
                st = TL._STATE["st"].get(s)
                if st and st["bars"]:
                    bs = list(st["bars"].values())
                    out[s] = (sum(b["buy"] for b in bs), sum(b["sell"] for b in bs), sum(b["v"] for b in bs))
            return out
        p = tape_db or TL.DB_PATH
        if not os.path.exists(p) or not sids:
            return out
        c = TL._db(p)
        try:
            for r in c.execute("SELECT sid, SUM(buy), SUM(sell), SUM(v) FROM tape_bar WHERE day=? GROUP BY sid", (day,)):
                if r[0] in sids:
                    out[r[0]] = (r[1] or 0, r[2] or 0, r[3] or 0)
        finally:
            c.close()
    except Exception as e:     # noqa: BLE001
        log.warning(f"[preopen] tape 外盤比例：{e}")
    return out


def tape_view(sums: Optional[tuple]) -> Optional[dict]:
    """(buy, sell, total) → {ratio, ok_ratio, buy, sell, cov, good}；good＝分得出的量夠、外盤 ≥ 75%（還沒回測 △）"""
    if not sums:
        return None
    import tape_live as TL
    B, S, tot = sums
    ratio = round(B / (B + S), 3) if B + S else None
    ok = B + S >= TL.MIN_CLS and bool(tot) and (B + S) / tot >= TL.MIN_COV
    return {"ratio": ratio, "ok_ratio": ok, "buy": B, "sell": S, "cov": round((B + S) / tot, 3) if tot else None,
            "good": bool(ok and ratio is not None and ratio >= RATIO_OK)}


def _close(day: str, fetch_fn=None, db_path: Optional[str] = None, tape_db: Optional[str] = None) -> None:
    """13:36：記收盤、最高、最低、開盤，連同型態、全天外盤比例寫進 pre_day"""
    from tape_live import _fetch
    try:
        items = (fetch_fn or _fetch)(_STATE["watch"], _STATE["mkt"])
    except Exception as e:     # noqa: BLE001
        log.warning(f"[preopen] 收盤抓取：{e}")
        items = []
    for it in items:
        e = _STATE["st"].get(str(it.get("c") or ""))
        if not e:
            continue
        z, o, h, l_ = _f(it.get("z")), _f(it.get("o")), _f(it.get("h")), _f(it.get("l"))
        e["close"] = z if z else e["close"]
        e["open"] = e["open"] if e["open"] is not None else o                     # 09:00 已記到的開盤價保留
        e["high"], e["low"] = h or e["high"], l_ or e["low"]
    ents = [e for e in _STATE["st"].values() if e["path"] and e["y"]]
    sums = _tape_sums(day, [e["sid"] for e in ents], tape_db)
    cn = _db(db_path)
    try:
        pushed = {r[0] for r in cn.execute("SELECT sid FROM pre_flag WHERE day=?", (day,))} if _STATE["pushed"] else set()
        rows = []
        for e in ents:
            c = classify(e["path"], e["y"], e["dn"])
            tv = tape_view(sums.get(e["sid"])) or {}
            rows.append((day, e["sid"], e["name"], e["why"], e["y"], e["dn"], e["up"], c["green_share"], c["limit_share"], c["low_pct"], c["flip_ts"],
                         c["last"], e["open"], e["high"], e["low"], e["close"], int(c["limit_flip"]), int(c["green_flip"]),
                         int(e["sid"] in pushed), int(c["surge"]), c["rise"], c["p850"], tv.get("ratio"), tv.get("cov"), int(bool(tv.get("good")))))
        cn.executemany("INSERT OR REPLACE INTO pre_day VALUES (" + ",".join("?" * 25) + ")", rows)
        cn.commit()
    finally:
        cn.close()
    _STATE["closed"] = True


def tick(now: Optional[datetime] = None, fetch_fn=None, watch_fn=None, send_fn=None, push: bool = True, db_path: Optional[str] = None,
         tape_db: Optional[str] = None) -> dict:
    """排程呼叫：08:30:00～08:59:50 每 10 秒抓；09:00:20～09:01:50 抓幾次記開盤價；13:36 以後記收盤一次。所有例外都接住"""
    now = now or datetime.now(TW)
    sec = now.hour * 3600 + now.minute * 60 + now.second
    is_close = now.hour == 13 and 36 <= now.minute <= 50
    if now.weekday() >= 5 or not (T_START <= sec < T_END or is_close):
        return {"skip": "時間外"}
    if T_900 <= sec < T_OPEN_FETCH:
        return {"skip": "等開盤價"}
    if not _LOCK.acquire(blocking=False):
        return {"skip": "上一次還沒跑完"}
    try:
        day = now.strftime("%Y%m%d")
        if _STATE["day"] != day:
            _prepare(day, watch_fn, db_path)
        if not _STATE["watch"]:
            return {"skip": "沒有股票可盯"}
        if is_close:
            if not _STATE["closed"]:
                _close(day, fetch_fn, db_path, tape_db)
            return {"close": _STATE["closed"]}
        from tape_live import _fetch
        items = fetch_fn(_STATE["watch"], _STATE["mkt"]) if fetch_fn else _fetch(_STATE["watch"], _STATE["mkt"], stream=True)   # B189 永豐：08:30 起就訂閱逐筆（試撮＋開盤後給盤中掛單）
        n = _ingest(items, sec, db_path)
        _STATE.update(checked=now.strftime("%H:%M:%S"), error=None if items else "MIS 沒有回資料")
        hit = _save_flags(day, db_path) if sec >= T_850 else []
        pushed = False
        if push and PUSH_FROM <= sec <= PUSH_TO:
            pushed = _maybe_push(day, now, hit, send_fn, db_path)
        return {"items": n, "hit": len(hit), "pushed": pushed}
    except Exception as e:     # noqa: BLE001
        _STATE["error"] = f"{type(e).__name__}: {e}"
        log.warning(f"[preopen] {e}")
        return {"error": str(e)}
    finally:
        _LOCK.release()


# ── 給網站 ───────────────────────────────────────────────────────────────────
def last_day(db_path: Optional[str] = None) -> Optional[str]:
    p = db_path or DB_PATH
    if not os.path.exists(p):
        return None
    c = _db(p)
    try:
        return c.execute("SELECT MAX(day) FROM pre_watch").fetchone()[0]
    finally:
        c.close()


def _view(e: dict, tape: Optional[dict]) -> dict:
    c = classify(e["path"], e["y"], e["dn"])
    path = e["path"]
    if len(path) > MAX_POINTS:
        k = -(-len(path) // MAX_POINTS)
        path = path[::k] + ([path[-1]] if (len(path) - 1) % k else [])
    return {"sid": e["sid"], "name": e["name"], "why": e["why"], "y": e["y"], "path": [[t, p] for t, p in path],
            "green_share": c["green_share"], "limit_share": c["limit_share"], "low_pct": c["low_pct"], "rise": c["rise"],
            "flip": hms(c["flip_ts"]), "last": c["last"], "open": e["open"], "close": e["close"], "px": e["px"], "high": e["high"], "low": e["low"],
            "flags": flags_of(c), "pressing": c["pressing"], "ok": c["ok"], "tape": tape, "_tier": _tier(c)}


def _rows(day: str, ents: dict, tape_db: Optional[str]) -> list:
    sel = {s: classify(e["path"], e["y"], e["dn"]) for s, e in ents.items() if e["path"]}
    sums = _tape_sums(day, [s for s, c in sel.items() if flags_of(c)], tape_db)
    rows = [_view(ents[s], tape_view(sums.get(s))) for s in sel]
    rows.sort(key=lambda r: (r["_tier"], r["low_pct"] if r["low_pct"] is not None else 9))
    for r in rows:
        r.pop("_tier")
    return rows


def days_export(db_path: Optional[str] = None) -> dict:
    """B204 給研究下載：pre_day 全部（每天盯的每一檔一列：試撮最低、拉升、標記、開盤、收盤、開盤後外盤比例；留 120 天）"""
    c = _db(db_path)
    try:
        rows = [dict(r) for r in c.execute("SELECT * FROM pre_day ORDER BY day, sid")]
    finally:
        c.close()
    return {"rows": rows, "days": sorted({r["day"] for r in rows})}


def status(db_path: Optional[str] = None, tape_db: Optional[str] = None, now: Optional[datetime] = None) -> dict:
    """給網站。今天（記憶體；沒有就從資料庫重建）；盤後／隔天／重開機顯示最後一天"""
    now = now or datetime.now(TW)
    sec = now.hour * 3600 + now.minute * 60 + now.second
    try:
        ld = last_day(db_path)
        day = _STATE["day"] if _STATE["day"] and _STATE["checked"] and (ld is None or _STATE["day"] >= ld) else ld
        out = {"day": day, "checked": None, "n_watch": 0, "live": False, "src_count": {}, "rows": [], "closed": False, "error": None}
        if not day:
            return out
        if day == _STATE["day"] and _STATE["checked"]:
            ents, checked = _STATE["st"], _STATE["checked"]
            out.update(src_count=dict(_STATE["src"]), error=_STATE["error"], closed=_STATE["closed"], n_watch=len(_STATE["watch"]))
        else:
            ents = _rebuild(day, db_path)
            ts = [p[-1][0] for p in (e["path"] for e in ents.values()) if p]
            checked = hms(max(ts)) if ts else None
            out.update(closed=any(e["close"] is not None for e in ents.values()), n_watch=len(ents))
            c = _db(db_path)
            try:
                for r in c.execute("SELECT j FROM pre_snap WHERE day=? AND ts < ?", (day, T_900)):
                    s = trial_price(json.loads(r[0]))[1]
                    if s:
                        out["src_count"][s] = out["src_count"].get(s, 0) + 1
            finally:
                c.close()
        out.update(checked=checked, live=bool(day == now.strftime("%Y%m%d") and now.weekday() < 5 and T_START <= sec <= T_END),
                   rows=_rows(day, ents, tape_db))
        return out
    except Exception as e:     # noqa: BLE001
        log.warning(f"[preopen] status：{e}")
        return {"day": None, "checked": None, "n_watch": 0, "live": False, "src_count": {}, "rows": [], "closed": False, "error": str(e)}
