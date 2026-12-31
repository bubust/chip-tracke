"""B189 永豐 Shioaji 共用連線（用戶 12/15：「把可以連到的都改過去，現在的做法改成備用」）

- 金鑰從環境變數 SHIOAJI_API_KEY／SHIOAJI_SECRET_KEY 讀（GitHub secret 部署時同步到 Fly），不寫進程式、不印出來
- 整個網站只登入一次（背景執行緒登入，呼叫的地方不會卡住）；還沒登入好、斷線、流量快用完 → get() 回 None，呼叫的地方走原本的來源（備用）
- 每次下載商品資料大約 62 MB（12/31 實測；每天上限 500 MB）→ B290 一天只下載一次，其他次登入用存在硬碟的→ 失敗了不會一直重登：2 分鐘、4 分鐘…最多 1 小時才再試
- 永豐回的時間（ts，奈秒）是「台灣時間當成 UTC 存」：09:00:02 存成 09:00:02 UTC → 換回真正的時間要減 8 小時（ts_epoch）
- 停用：環境變數 SHIOAJI_DISABLE=1
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Optional

os.environ.setdefault("SJ_LOG_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "chip_data", "shioaji.log"))

CON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chip_data", "sj_contracts")   # B290 商品資料存在硬碟，重開不用重新下載
os.environ.setdefault("SJ_CONTRACTS_PATH", CON_DIR)

log = logging.getLogger(__name__)
TW = timezone(timedelta(hours=8))
LOW_BYTES = 60 * 1024 * 1024        # 今天剩不到 60 MB 流量 → 停用到明天（留給登入和重要的）
USAGE_TTL = 300                     # 流量幾秒查一次
SUB_MAX = 190                       # 即時訂閱最多幾檔（永豐每個連線有上限，留一點緩衝）
SRC = "永豐"

_ST = {"api": None, "state": "off", "err": None, "login_at": None, "next_try": 0.0, "fails": 0, "thread": None,
       "usage": None, "usage_t": 0.0, "quota_day": None, "last": {}, "subs": set(), "login_sec": None, "login_day": None}
# B289 流量花在哪（12/29 起中午前就用完，查不出原因）：每次查流量記一行，連同這次開機到現在各用了幾次 → chip_data/sj_usage.jsonl
USE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chip_data", "sj_usage.jsonl")
USE_KEEP = 3000                     # 檔案最多留幾行（一天約 70 行）
_CNT = {"login": 0, "snap": 0, "snap_codes": 0, "tick": 0, "hist": 0}   # 登入、快照次數、快照檔數、收到的逐筆、另外抓成交明細
RELOGIN_HM = 8 * 60 + 5             # 每天 08:05 以後重新登入一次：商品資料（參考價、漲跌停）是登入時抓的，隔天要換新的
_LOCK = threading.Lock()


def enabled() -> bool:
    if str(os.environ.get("SHIOAJI_DISABLE", "")).lower() in ("1", "true", "yes"):
        return False
    return bool(os.environ.get("SHIOAJI_API_KEY") and os.environ.get("SHIOAJI_SECRET_KEY"))


def ts_epoch(ts) -> Optional[float]:
    """永豐的 ts（奈秒、台灣時間當 UTC）→ 真正的 epoch 秒"""
    try:
        v = float(ts)
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    if v > 1e17:                    # 奈秒
        v /= 1e9
    elif v > 1e14:                  # 微秒
        v /= 1e6
    elif v > 1e11:                  # 毫秒
        v /= 1e3
    return v - 8 * 3600


def _use_log(ev: str = "") -> None:
    """記一行：時間、已用／剩下幾 MB、連線數、累計次數；ev＝login（剛登入，跟前一行相減＝登入花多少）、quota（用完停掉）"""
    u = _ST["usage"] or {}
    row = {"t": datetime.now(TW).strftime("%Y%m%d %H:%M:%S"), "ev": ev, "mb": round(u.get("bytes", 0) / 1e6, 1), "left": round(u.get("remaining", 0) / 1e6, 1),
           "conn": u.get("connections"), "subs": len(_SUB["codes"]), "restart": _STREAM["restarts"], **_CNT}
    try:
        with open(USE_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        if ev.startswith("login"):
            with open(USE_FILE, encoding="utf-8") as f:
                rows = f.readlines()
            if len(rows) > USE_KEEP:
                with open(USE_FILE + ".tmp", "w", encoding="utf-8") as f:
                    f.writelines(rows[-USE_KEEP:])
                os.replace(USE_FILE + ".tmp", USE_FILE)
    except OSError as e:
        log.info(f"[sj] 流量紀錄：{e}")


def use_rows(days: int = 1) -> list:
    """最近幾天的流量紀錄（給 /api/sj/status?days=）"""
    try:
        with open(USE_FILE, encoding="utf-8") as f:
            rows = [json.loads(x) for x in f if x.strip()]
    except (OSError, ValueError):
        return []
    have = sorted({r["t"][:8] for r in rows})[-max(1, days):]
    return [r for r in rows if r["t"][:8] in have]


def mark(feed: str, src: str, ok: bool = True, note: str = "") -> None:
    """記下每個功能這次用哪個來源（/api/sj/status 看）"""
    _ST["last"][feed] = {"src": src, "ok": ok, "at": datetime.now(TW).strftime("%m/%d %H:%M:%S"), "note": note[:120]}


def _con_day(now: Optional[datetime] = None) -> str:
    """現在該用哪一天的商品資料：08:05 以前還算前一天（參考價、漲跌停早上才換新）"""
    now = now or datetime.now(TW)
    return (now if now.hour * 60 + now.minute >= RELOGIN_HM else now - timedelta(days=1)).strftime("%Y%m%d")


def _fetch_contracts(api) -> bool:
    """今天下載過 → 讀硬碟的（回 True）；沒有、讀不出來 → 重新下載並記下日期（回 False）"""
    mark_f, day = os.path.join(CON_DIR, "day.txt"), _con_day()
    try:
        os.makedirs(CON_DIR, exist_ok=True)
        with open(mark_f, encoding="utf-8") as f:
            have = f.read().strip()
    except OSError:
        have = ""
    if have == day:
        try:
            api.fetch_contracts(contract_download=False)
            if contract(api, "2330") is not None and contract(api, "TX") is not None:
                return True
            log.info("[sj] 硬碟的商品資料不完整 → 重新下載")
        except Exception as e:     # noqa: BLE001
            log.info(f"[sj] 硬碟的商品資料讀不出來 → 重新下載：{type(e).__name__}: {str(e)[:120]}")
    try:
        api.fetch_contracts(contract_download=True)
    except TypeError:
        api.fetch_contracts()
    try:
        with open(mark_f, "w", encoding="utf-8") as f:
            f.write(day)
    except OSError as e:
        log.info(f"[sj] 商品資料日期記不下來：{e}")
    return False


def _login_worker(api_factory=None, old=None) -> None:
    t0 = time.time()
    if old is not None:                                               # 每天換新：先登出舊的（連線數有上限）
        try:
            old.logout()
        except Exception:     # noqa: BLE001
            pass
    try:
        os.makedirs(CON_DIR, exist_ok=True)
    except OSError:
        pass
    try:
        if api_factory is None:
            import shioaji as sj
            api = sj.Shioaji()
        else:
            api = api_factory()
        api.login(api_key=os.environ["SHIOAJI_API_KEY"], secret_key=os.environ["SHIOAJI_SECRET_KEY"], subscribe_trade=False)
        cached = _fetch_contracts(api)
        try:
            api.set_session_down_callback(_on_down)
        except Exception:     # noqa: BLE001
            pass
        with _LOCK:
            _ST.update(api=api, state="ok", err=None, login_at=datetime.now(TW).strftime("%m/%d %H:%M:%S"), fails=0,
                       login_sec=round(time.time() - t0, 1), subs=set(), login_day=datetime.now(TW).strftime("%Y%m%d"))
            _SUB.update(day=None, codes=set(), cb=False)
            _CNT["login"] += 1
            _ST["usage_t"], _ST["use_ev"] = 0.0, "login-cache" if cached else "login"              # 馬上查一次流量＝這次登入花多少
        log.info(f"[sj] 永豐登入成功（{time.time() - t0:.1f} 秒）")
    except Exception as e:     # noqa: BLE001
        with _LOCK:
            _ST["fails"] += 1
            wait = min(3600, 120 * 2 ** (_ST["fails"] - 1))
            _ST.update(api=None, state="fail", err=f"{type(e).__name__}: {str(e)[:200]}", next_try=time.time() + wait)
        log.warning(f"[sj] 永豐登入失敗（{wait} 秒後再試）：{type(e).__name__}: {str(e)[:200]}")
    finally:
        _ST["thread"] = None


def _on_down(*a) -> None:
    log.warning("[sj] 永豐 session down，1 分鐘後重新登入")
    with _LOCK:
        _ST.update(api=None, state="down", err="session down", next_try=time.time() + 60, subs=set())
        _SUB.update(day=None, codes=set(), cb=False)


def start(api_factory=None, relogin: bool = False) -> None:
    """背景登入（已經在登入、還在等重試時間就不動）；relogin＝把現在的登出、重新登入"""
    if not enabled():
        _ST["state"] = "off"
        return
    with _LOCK:
        if _ST["thread"] is not None or time.time() < _ST["next_try"] or (_ST["api"] is not None and not relogin):
            return
        old = _ST["api"] if relogin else None
        _ST.update(api=None, state="login")
        th = threading.Thread(target=_login_worker, args=(api_factory, old), name="sj-login", daemon=True)
        _ST["thread"] = th
    th.start()


def _quota_ok(api) -> bool:
    day = datetime.now(TW).strftime("%Y%m%d")
    if _ST["quota_day"] and _ST["quota_day"] != day:
        _ST["quota_day"] = None
        _ST["state"] = "ok"
    if _ST["quota_day"] == day:
        return False
    if time.time() - _ST["usage_t"] >= USAGE_TTL:
        _ST["usage_t"] = time.time()
        try:
            u = api.usage()
            _ST["usage"] = {"bytes": int(u.bytes), "limit": int(u.limit_bytes), "remaining": int(u.remaining_bytes),
                            "connections": int(u.connections), "at": datetime.now(TW).strftime("%H:%M:%S")}
            _use_log(_ST.pop("use_ev", None) or "")
        except Exception as e:     # noqa: BLE001
            log.info(f"[sj] 查流量：{e}")
    u = _ST["usage"]
    if u and u["remaining"] < LOW_BYTES:
        _ST["quota_day"] = day
        _ST["state"] = "quota"
        _use_log("quota")
        try:
            _unsub_all(api)                                           # 訂閱也停掉，不然流量還是一直用
        except Exception:     # noqa: BLE001
            pass
        log.warning(f"[sj] 今天流量只剩 {u['remaining'] / 1e6:.0f} MB → 停用到明天，改走原本的來源")
        return False
    return True


def get():
    """登入好、流量夠 → 回 api；否則回 None（呼叫的地方改走原本的來源），順便在背景開始登入"""
    if not enabled():
        return None
    api = _ST["api"]
    if api is None:
        start()
        return None
    now = datetime.now(TW)
    if _ST["login_day"] != now.strftime("%Y%m%d") and now.hour * 60 + now.minute >= RELOGIN_HM:
        start(relogin=True)                                           # 每天一次換新的商品資料；換好之前走備用
        return None
    return api if _quota_ok(api) else None


# ── 商品 ──────────────────────────────────────────────────────────────────
def contract(api, code: str):
    """'TX'＝台指期近月連續（TXFR1，換月自動跟）、'TWII'＝加權指數、'OTC'＝櫃買指數、其他＝股票代號"""
    C = api.Contracts
    if code in _IDX:
        ex, names = _IDX[code]
        for path in ((("Futures", "TXF"),) if code == "TX" else (("Indexs", ex),)):
            grp = C
            for k in path:
                grp = _pick(grp, k)
            for n in names:
                x = _pick(grp, n)
                if x is not None:
                    return x
        return None
    return _pick(C.Stocks, code)


# 版本不同商品名稱寫法不一樣（1.8 沒有 Indexs.TSE.TSE001）→ 幾種都試
_IDX = {"TX": (None, ("TXFR1",)), "TWII": ("TSE", ("IX0001", "TSE001", "001")), "OTC": ("OTC", ("IX0043", "OTC101", "101"))}   # 1.8.1 實測：加權 IX0001、櫃買 IX0043


def _pick(grp, k):
    if grp is None:
        return None
    for fn in (lambda: getattr(grp, k), lambda: grp[k]):
        try:
            x = fn()
            if x is not None:
                return x
        except Exception:     # noqa: BLE001
            pass
    return None


def _f(v) -> Optional[float]:
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def norm_snapshot(s) -> dict:
    """永豐 Snapshot → 網站用的格式（價格、漲跌基準 ref、量、最佳一檔買賣、真正的成交時間）"""
    g = lambda k: getattr(s, k, None)     # noqa: E731
    c, chg = _f(g("close")), _f(g("change_price"))
    tt = str(g("tick_type") or "")
    return {"code": str(g("code") or ""), "price": c, "open": _f(g("open")), "high": _f(g("high")), "low": _f(g("low")),
            "ref": round(c - chg, 4) if c is not None and chg is not None else None, "chg": chg, "pct": _f(g("change_rate")),
            "vol": _f(g("total_volume")), "amount": _f(g("total_amount")), "tv": _f(g("volume")),
            "bid": _f(g("buy_price")), "ask": _f(g("sell_price")), "bidv": _f(g("buy_volume")), "askv": _f(g("sell_volume")),
            "vr": _f(g("volume_ratio")), "yvol": _f(g("yesterday_volume")),
            "side": 1 if tt.endswith("Buy") or tt == "1" else -1 if tt.endswith("Sell") or tt == "2" else 0,
            "ts": ts_epoch(g("ts"))}


def snapshots(codes: list, api=None) -> dict:
    """{code: 快照}；一次最多 500 檔（永豐上限），抓不到的不在裡面。沒登入回 {}"""
    api = api or get()
    if api is None or not codes:
        return {}
    out = {}
    cons = []
    for c in codes:
        k = contract(api, c)
        if k is not None:
            cons.append((c, k))
    for i in range(0, len(cons), 500):
        part = cons[i:i + 500]
        _CNT["snap"] += 1
        _CNT["snap_codes"] += len(part)
        try:
            res = api.snapshots([k for _, k in part])
        except Exception as e:     # noqa: BLE001
            log.info(f"[sj] 快照：{type(e).__name__}: {str(e)[:120]}")
            continue
        by = {str(getattr(k, "code", "")): c for c, k in part}
        for s in res or []:
            n = norm_snapshot(s)
            key = by.get(n["code"], n["code"])
            out[key] = n
    return out


def quote(sym: str, api=None) -> Optional[dict]:
    """台指期／加權即時價（futdata.fresh_quote 的格式）：{price, ref, chg, high, low, open, ts, src}"""
    s = snapshots([sym], api).get(sym)
    if not s or not s["price"] or not s["ts"]:
        return None
    return {"price": s["price"], "ref": s["ref"], "chg": s["chg"], "high": s["high"], "low": s["low"], "open": s["open"],
            "vol": s["vol"], "ts": int(s["ts"]), "src": SRC}


# ── 逐筆成交即時訂閱（盤中掛單、盤前試撮）────────────────────────────────
# 永豐每一筆成交都標外盤（1）／內盤（2）。累計時扣掉：開盤集合競價那一筆（09:00 第一筆）、13:25 以後（收盤集合競價、盤後定價 14:30）、
# 試撮（simtrade，另外記最新試撮價給盤前用）、零股。回呼在永豐自己的執行緒跑 → 只動 _TK（自己的鎖），網站每 6 秒來拿
BIG_NTD = 3_000_000                 # 大單：單筆 ≥ 300 萬（跟 tape_live 一樣）
RING = 60                           # 每檔留最後幾筆成交給五檔明細用（B289：不用再跟永豐重抓一次）
_TK: dict = {}
_TLOCK = threading.Lock()
_SUB = {"day": None, "codes": set(), "cb": False}


def _new_tk(day: str) -> dict:
    return {"day": day, "n": 0, "price": None, "t": None, "vol": 0, "tv": 0, "high": None, "low": None, "open": None,
            "out": 0, "in": 0, "bout": 0, "bin": 0, "unk": 0, "auc": 0, "post": 0, "close_px": None,
            "sim": None, "sim_t": None, "sim_vol": None, "sim_n": 0, "ep": None, "ring": deque(maxlen=RING)}


def on_tick(*a) -> None:
    """永豐 TickSTKv1 回呼（參數個數各版本不同 → 取最後一個）"""
    t = a[-1] if a else None
    _CNT["tick"] += 1
    try:
        if getattr(t, "intraday_odd", False):
            return
        code, dt = str(t.code), t.datetime
        px, vol = float(t.close), int(t.volume)
        tt, sim = int(getattr(t, "tick_type", 0) or 0), bool(getattr(t, "simtrade", False))
        tot = int(getattr(t, "total_volume", 0) or 0)
    except Exception:     # noqa: BLE001
        return
    day, hm = dt.strftime("%Y%m%d"), dt.hour * 60 + dt.minute
    with _TLOCK:
        s = _TK.get(code)
        if s is None or s["day"] != day:
            s = _TK[code] = _new_tk(day)
        if sim:
            s.update(sim=px, sim_t=dt.strftime("%H:%M:%S"), sim_vol=tot or vol, sim_n=s["sim_n"] + 1)
            return
        first = s["n"] == 0
        s["n"] += 1
        s["price"], s["t"], s["tv"], s["ep"] = px, dt.strftime("%H:%M:%S"), vol, time.time()
        s["vol"] = tot if tot else s["vol"] + vol
        s["ring"].append({"t": s["t"], "p": px, "v": vol, "s": {1: 1, 2: -1}.get(tt, 0)})
        if hm >= 13 * 60 + 25:                                        # 收盤集合競價、盤後定價：不算外盤／內盤
            s["post"] += vol
            if hm < 14 * 60:
                s["close_px"] = px
            return
        s["open"] = s["open"] if s["open"] is not None else px
        s["high"] = px if s["high"] is None else max(s["high"], px)
        s["low"] = px if s["low"] is None else min(s["low"], px)
        if first and hm == 9 * 60:                                    # 開盤集合競價那一筆（2330 12/15：5,673 張被標成內盤）
            s["auc"] += vol
            return
        big = px * vol * 1000 >= BIG_NTD
        if tt == 1:
            s["out"] += vol
            s["bout"] += vol if big else 0
        elif tt == 2:
            s["in"] += vol
            s["bin"] += vol if big else 0
        else:
            s["unk"] += vol


def subscribe_ticks(codes: list, api=None) -> set:
    """訂閱這些股票的逐筆成交（照順序，最多 SUB_MAX 檔；換日先全部退訂）→ 回現在有訂閱的代號"""
    api = api or get()
    if api is None:
        return set()
    day = datetime.now(TW).strftime("%Y%m%d")
    with _LOCK:
        try:
            if not _SUB["cb"]:
                api.set_on_tick_stk_v1_callback(on_tick)
                _SUB["cb"] = True
            if _SUB["day"] != day:
                for c in list(_SUB["codes"]):
                    try:
                        api.unsubscribe(contract(api, c), **_sub_kw())
                    except Exception:     # noqa: BLE001
                        pass
                _SUB.update(day=day, codes=set())
            for c in codes:
                if c in _SUB["codes"]:
                    continue
                if len(_SUB["codes"]) >= SUB_MAX:
                    break
                k = contract(api, c)
                if k is None:
                    continue
                api.subscribe(k, **_sub_kw())
                _SUB["codes"].add(c)
        except Exception as e:     # noqa: BLE001
            log.warning(f"[sj] 訂閱：{type(e).__name__}: {str(e)[:150]}")
        _ST["subs"] = set(_SUB["codes"])
        return set(_SUB["codes"])


def _qt():
    try:
        import shioaji as sj
        return sj.constant.QuoteType.Tick
    except Exception:     # noqa: BLE001
        return "tick"


def _qv():
    try:
        import shioaji as sj
        return sj.constant.QuoteVersion.v1
    except Exception:     # noqa: BLE001
        return None


def _sub_kw() -> dict:
    v = _qv()
    return {"quote_type": _qt(), **({"version": v} if v is not None else {})}


def _unsub_all(api) -> None:
    for c in list(_SUB["codes"]):
        try:
            api.unsubscribe(contract(api, c), **_sub_kw())
        except Exception:     # noqa: BLE001
            pass
    _SUB["codes"] = set()
    _ST["subs"] = set()


STREAM_RESTART_GAP = 15 * 60        # 逐筆像是卡住 → 重新登入，最快 15 分鐘一次（用硬碟的商品資料，B290）
_STREAM = {"restart_t": 0.0, "restarts": 0}


def stream_dead(note: str = "") -> bool:
    """盤中訂閱的股票都沒有新的逐筆、快照卻一直有成交 → 重新登入（有冷卻時間）。回 True＝這次有重登"""
    if time.time() - _STREAM["restart_t"] < STREAM_RESTART_GAP or _ST["api"] is None:
        return False
    _STREAM["restart_t"] = time.time()
    _STREAM["restarts"] += 1
    log.warning(f"[sj] 逐筆好像卡住了（{note}）→ 重新登入")
    mark("stream", "重新登入", ok=False, note=note)
    start(relogin=True)
    return True


def last_ticks(code: str, n: int = RING) -> Optional[list]:
    """有訂閱的股票：最後 n 筆成交（新的在前）；沒訂閱、剛重開還沒收滿 n 筆 → None（呼叫的地方跟永豐另外抓）"""
    if code not in _SUB["codes"]:
        return None
    with _TLOCK:
        s = _TK.get(code)
        if not s or s["day"] != datetime.now(TW).strftime("%Y%m%d") or len(s["ring"]) < min(n, RING):
            return None
        return [dict(x) for x in list(s["ring"])[-n:]][::-1]


def tick_state(codes: list) -> dict:
    """{代號: 今天累計（外盤、內盤、大單、開盤集合競價、最新試撮價…）} 的複本"""
    day = datetime.now(TW).strftime("%Y%m%d")
    with _TLOCK:
        return {c: {k: v for k, v in _TK[c].items() if k != "ring"} for c in codes if c in _TK and _TK[c]["day"] == day}


def status(days: int = 0) -> dict:
    """給 /api/sj/status：連線狀態、流量、各功能這次用哪個來源（不含金鑰）"""
    rss = None
    try:
        import resource
        rss = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except Exception:     # noqa: BLE001
        pass
    nt = _ST["next_try"]
    return {"enabled": enabled(), "state": _ST["state"], "err": _ST["err"], "login_at": _ST["login_at"], "login_sec": _ST["login_sec"],
            "fails": _ST["fails"], "next_try": datetime.fromtimestamp(nt, TW).strftime("%H:%M:%S") if nt > time.time() else None,
            "usage": _ST["usage"], "subs": len(_ST["subs"]), "feeds": dict(_ST["last"]), "rss_peak_mb": rss,
            "stream_restarts": _STREAM["restarts"], "count": dict(_CNT), **({"use": use_rows(days)} if days else {})}


def _reset_for_tests() -> None:
    with _LOCK:
        _ST.update(api=None, state="off", err=None, login_at=None, next_try=0.0, fails=0, thread=None, usage=None, usage_t=0.0,
                   quota_day=None, last={}, subs=set(), login_sec=None, login_day=None)
        _SUB.update(day=None, codes=set(), cb=False)
        _STREAM.update(restart_t=0.0, restarts=0)
        _CNT.update(dict.fromkeys(_CNT, 0))
        _ST.pop("use_ev", None)
    with _TLOCK:
        _TK.clear()
