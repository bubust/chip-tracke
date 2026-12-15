"""B189 永豐 Shioaji 共用連線（用戶 12/15：「把可以連到的都改過去，現在的做法改成備用」）

- 金鑰從環境變數 SHIOAJI_API_KEY／SHIOAJI_SECRET_KEY 讀（GitHub secret 部署時同步到 Fly），不寫進程式、不印出來
- 整個網站只登入一次（背景執行緒登入，呼叫的地方不會卡住）；還沒登入好、斷線、流量快用完 → get() 回 None，呼叫的地方走原本的來源（備用）
- 每次登入大約用掉 30 MB 流量（每天上限 500 MB）→ 失敗了不會一直重登：2 分鐘、4 分鐘…最多 1 小時才再試
- 永豐回的時間（ts，奈秒）是「台灣時間當成 UTC 存」：09:00:02 存成 09:00:02 UTC → 換回真正的時間要減 8 小時（ts_epoch）
- 停用：環境變數 SHIOAJI_DISABLE=1
"""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

os.environ.setdefault("SJ_LOG_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "chip_data", "shioaji.log"))

log = logging.getLogger(__name__)
TW = timezone(timedelta(hours=8))
LOW_BYTES = 60 * 1024 * 1024        # 今天剩不到 60 MB 流量 → 停用到明天（留給登入和重要的）
USAGE_TTL = 300                     # 流量幾秒查一次
SUB_MAX = 190                       # 即時訂閱最多幾檔（永豐每個連線有上限，留一點緩衝）
SRC = "永豐"

_ST = {"api": None, "state": "off", "err": None, "login_at": None, "next_try": 0.0, "fails": 0, "thread": None,
       "usage": None, "usage_t": 0.0, "quota_day": None, "last": {}, "subs": set(), "login_sec": None}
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


def mark(feed: str, src: str, ok: bool = True, note: str = "") -> None:
    """記下每個功能這次用哪個來源（/api/sj/status 看）"""
    _ST["last"][feed] = {"src": src, "ok": ok, "at": datetime.now(TW).strftime("%m/%d %H:%M:%S"), "note": note[:120]}


def _login_worker(api_factory=None) -> None:
    t0 = time.time()
    try:
        if api_factory is None:
            import shioaji as sj
            api = sj.Shioaji()
        else:
            api = api_factory()
        api.login(api_key=os.environ["SHIOAJI_API_KEY"], secret_key=os.environ["SHIOAJI_SECRET_KEY"], subscribe_trade=False)
        try:
            api.fetch_contracts(contract_download=True)
        except TypeError:
            api.fetch_contracts()
        try:
            api.set_session_down_callback(_on_down)
        except Exception:     # noqa: BLE001
            pass
        with _LOCK:
            _ST.update(api=api, state="ok", err=None, login_at=datetime.now(TW).strftime("%m/%d %H:%M:%S"), fails=0,
                       login_sec=round(time.time() - t0, 1), subs=set())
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


def start(api_factory=None) -> None:
    """背景登入（已經在登入、還在等重試時間就不動）"""
    if not enabled():
        _ST["state"] = "off"
        return
    with _LOCK:
        if _ST["api"] is not None or _ST["thread"] is not None or time.time() < _ST["next_try"]:
            return
        _ST["state"] = "login"
        th = threading.Thread(target=_login_worker, args=(api_factory,), name="sj-login", daemon=True)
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
        except Exception as e:     # noqa: BLE001
            log.info(f"[sj] 查流量：{e}")
    u = _ST["usage"]
    if u and u["remaining"] < LOW_BYTES:
        _ST["quota_day"] = day
        _ST["state"] = "quota"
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


def status() -> dict:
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
            "usage": _ST["usage"], "subs": len(_ST["subs"]), "feeds": dict(_ST["last"]), "rss_peak_mb": rss}


def _reset_for_tests() -> None:
    with _LOCK:
        _ST.update(api=None, state="off", err=None, login_at=None, next_try=0.0, fails=0, thread=None, usage=None, usage_t=0.0,
                   quota_day=None, last={}, subs=set(), login_sec=None)
