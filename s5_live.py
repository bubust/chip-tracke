"""盤中監測 S5 站上均線做多（B218 用戶 12/22「然後在盤中要監測通知」），09:05～13:25 每 5 分鐘。
- 每天第一次跑：price_cache 到昨天的日 K → 候選＝昨天還沒站上全部均線、而且今天漲停以內站得上的
- 每次：鉅亨即時報價補今天那根 → scanner.screen_s5（跟收盤後掃描同一個函式、使用者 ⚙️ 參數）
  今日量＝到現在的累計量（不推估）：量真的到昨天的倍數才通知
- 新出現的合併一則 Telegram；同一檔一天一次（push_log S5LIVE，推失敗下次再推）。△ 沒回測，收盤確認以 18:00 掃描為準。"""
import html
import logging
import threading
from datetime import datetime

import pandas as pd

import fbd_live as F

log = logging.getLogger(__name__)
START, END = 905, 1330
MAX_LINES = 40
_STATE = {"day": None, "hist": {}, "names": {}, "checked": None, "hits": {}, "error": None}
_LOCK = threading.Lock()


def _params() -> dict:
    try:
        from server import _load_strategy_params
        return _load_strategy_params().get("S5", {}) or {}
    except Exception:
        return {}


def candidates(hist: dict) -> dict:
    """昨天沒有站上全部均線、今天漲到漲停以內就站得上的 → {sid: df}。
    今天收盤 c > 含今天的 n 日均 ⇔ c > 前 n−1 天平均，所以門檻只看歷史就能算"""
    from scanner import S5_MAS
    out = {}
    for sid, df in hist.items():
        if len(df) < 61:
            continue
        c = df["close"].to_numpy(float)
        v = df["volume"].to_numpy(float)
        if pd.isna(c[-61:]).any() or not v[-1] > 0:
            continue
        if all(c[-1] > c[-n:].mean() for n in S5_MAS):        # 昨天就已經站上了
            continue
        if max(c[-(n - 1):].mean() for n in S5_MAS) >= c[-1] * 1.1:
            continue
        out[sid] = df
    return out


def _sent_key(day: str, sid: str) -> str:
    return f"s5live:{day}:{sid}"


def _sent(key: str) -> bool:
    c = F._conn()
    try:
        r = c.execute("SELECT 1 FROM push_log WHERE stock_id='S5LIVE' AND signal_title=? AND ok=1 LIMIT 1", (key,)).fetchone()
    finally:
        c.close()
    return r is not None


def _log(keys: list, ok: bool) -> None:
    c = F._conn()
    try:
        now = datetime.now(F.TW).isoformat()
        c.executemany("INSERT INTO push_log (stock_id, signal_emoji, signal_title, pushed_at, ok) VALUES (?,?,?,?,?)",
                      [("S5LIVE", "📈", k, now, 1 if ok else 0) for k in keys])
        c.commit()
    finally:
        c.close()


def message(new: list, hm: str) -> str:
    new = sorted(new, key=lambda x: -x["volume"])              # 量大的排前面
    body = [f"📈 <b>盤中站上均線</b>　{hm}（5／10／20／60 日線全部站上、量已到昨天的倍數；即時價，△ 沒回測）"]
    for x in new[:MAX_LINES]:
        chg = f"（{x['change_pct']:+.2f}%）" if x.get("change_pct") is not None else ""
        body.append(f"• {x['stock_id']} {html.escape(x['name'] or '')} {x['close']}{chg}　量 {x['volume']:,} 張＝昨天 {x['vol_ratio']} 倍")
    if len(new) > MAX_LINES:
        body.append("其他：" + "、".join(f"{x['stock_id']} {html.escape(x['name'] or '')}" for x in new[MAX_LINES:]))
    body.append("收盤確認以 18:00 掃描為準。")
    return "\n".join(body)


def tick(now: datetime | None = None, quotes_fn=None, load_hist_fn=None, params=None, send_fn=None) -> dict:
    """排程每 5 分鐘呼叫；回傳 {new, hits}"""
    from scanner import screen_s5
    now = now or datetime.now(F.TW)
    hm = now.hour * 100 + now.minute
    none = {"new": [], "hits": 0}
    if now.weekday() >= 5 or not (START <= hm <= END):
        return none
    day = now.strftime("%Y%m%d")
    if not _LOCK.acquire(blocking=False):
        return none
    try:
        if _STATE["day"] != day:
            hist, names = (load_hist_fn or F._load_hist)(day)
            cands = candidates(hist)
            _STATE.update(day=day, hist=cands, names=names, checked=None, hits={}, error=None)
            log.info(f"[s5-live] {day} 候選 {len(cands)} 檔（全部 {len(hist)} 檔）")
        if not _STATE["hist"]:
            return none
        q = F._quotes(list(_STATE["hist"]), day, quotes_fn)
        p = params if params is not None else _params()
        hits = {}
        for sid, b in q.items():
            hist = _STATE["hist"].get(sid)
            if hist is None:
                continue
            row = {"date": day, "open": b["open"], "high": b["high"], "low": b["low"], "close": b["close"],
                   "volume": float(b.get("volume") or 0)}
            name = _STATE["names"].get(sid, "")
            try:
                r = screen_s5({sid: pd.concat([hist, pd.DataFrame([row])], ignore_index=True)}, {sid: name}, params=p)
            except Exception as e:     # noqa: BLE001
                log.warning(f"[s5-live] {sid}: {e}")
                continue
            if r:
                hits[sid] = r[0]
        _STATE.update(checked=now.strftime("%H:%M"), hits=hits, error=None if q else "報價抓不到")
        new = [x for sid, x in hits.items() if not _sent(_sent_key(day, sid))]
        if new:
            ok = F._send_long(send_fn or F._send, message(new, now.strftime("%H:%M")))
            _log([_sent_key(day, x["stock_id"]) for x in new], ok)
        return {"new": new, "hits": len(hits)}
    except Exception as e:             # noqa: BLE001
        _STATE["error"] = f"{type(e).__name__}: {e}"
        log.warning(f"[s5-live] {e}")
        return none
    finally:
        _LOCK.release()


def live_status() -> dict:
    return {"day": _STATE["day"], "checked": _STATE["checked"], "candidates": len(_STATE["hist"]),
            "hits": [x for _, x in sorted(_STATE["hits"].items())], "error": _STATE["error"]}
