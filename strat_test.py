"""B213 用戶 12/19「調整參數的這頁……再做一個功能 掃描，我調整完要單獨測試該策略，每一格都要」

設定頁每個策略方塊的「🔍 掃描」：用畫面上（還沒儲存）的參數，只跑這一個策略、全市場掃一次。
- 只用價格快取（price_cache.price_daily 最近 520 天），不打 Yahoo；所以結果是「最近一次收盤更新」那天的。
- 只支援純價格策略（scanner.PRICE_STRATEGY_FNS）；籌碼類、權證要完整的全市場掃描。
- 同一時間只跑一個（jobs.heavy 排隊，512MB 不能跟全市場掃描同時跑）；前端每 2 秒問一次進度。
"""
from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger(__name__)
_st: dict = {"running": False, "key": None, "done": 0, "total": 0, "results": None, "error": None, "t0": None, "t1": None,
             "params": None, "data_date": None, "diag": None}
_lk = threading.Lock()


def status() -> dict:
    with _lk:
        return dict(_st)


def start(key: str, params: dict) -> dict:
    from scanner import PRICE_STRATEGY_FNS
    if key not in PRICE_STRATEGY_FNS:
        return {"ok": False, "error": "這個策略要用籌碼或權證資料，只能跑完整的全市場掃描"}
    with _lk:
        if _st["running"]:
            return {"ok": False, "error": f"{_st['key']} 還在掃（{_st['done']}/{_st['total']}），等它跑完", "busy": True}
        _st.update(running=True, key=key, done=0, total=0, results=None, error=None, t0=time.time(), t1=None, params=params, data_date=None, diag=None)
    threading.Thread(target=_run, args=(key, params), daemon=True, name="strat_test").start()
    return {"ok": True}


def _run(key: str, params: dict) -> None:
    import jobs
    try:
        with jobs.heavy(f"strat_test_{key}", wait_limit=600):
            _scan(key, params)
    except Exception as e:      # noqa: BLE001
        log.exception("[strat_test] %s", key)
        with _lk:
            _st["error"] = f"{type(e).__name__}: {e}"
    finally:
        with _lk:
            _st.update(running=False, t1=time.time())


def _scan(key: str, params: dict) -> None:
    from price_cache import get_stock_ohlcv
    from scanner import PRICE_STRATEGY_FNS
    from yahoo_price import get_stock_list
    fn = PRICE_STRATEGY_FNS[key]
    st = get_stock_list()
    ids, names = list(st["stock_id"]), dict(zip(st["stock_id"], st["stock_name"]))
    with _lk:
        _st["total"] = len(ids)
    out, last = [], ""
    dg = {"loaded": 0, "short": 0, "empty": 0, "stale": 0, "err": 0, "err_msg": "", "last_scan": _last_scan_count(key)}
    rows = {}
    for n, sid in enumerate(ids, 1):
        try:
            df = get_stock_ohlcv(sid, days=520)
            if df.empty:
                dg["empty"] += 1
            elif len(df) < 30:
                dg["short"] += 1
            else:
                dg["loaded"] += 1
                rows[sid] = str(df.iloc[-1]["date"])
                last = max(last, rows[sid])
                r = fn({sid: df}, {sid: names.get(sid, "")}, params=dict(params))
                if r:
                    x = dict(r[0])
                    x.pop("broke_low", None)
                    x["last_date"] = rows[sid]
                    out.append(x)
        except Exception as e:  # noqa: BLE001  一檔出錯不拖累整個掃描，但要記下來（B213 補：正式站全部 0 檔查不出原因）
            dg["err"] += 1
            if not dg["err_msg"]:
                dg["err_msg"] = f"{sid} {type(e).__name__}: {e}"[:200]
            log.debug("[strat_test] %s %s %s", key, sid, e)
        if n % 50 == 0:
            with _lk:
                _st["done"] = n
    dg["stale"] = sum(1 for d in rows.values() if d < last)     # 最後一根不是最新那天的（停牌或快取沒更新）
    with _lk:
        _st.update(done=len(ids), results=out, data_date=last, diag=dg)


def _last_scan_count(key: str):
    """上次全市場掃描這個策略找到幾檔（對照用；沒掃過＝None）"""
    try:
        from yahoo_price import get_scan_results
        r = get_scan_results()
        return len(r[key]) if r and key in r and r[key] is not None else None
    except Exception:   # noqa: BLE001
        return None
