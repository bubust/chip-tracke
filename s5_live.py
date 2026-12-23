"""盤中監測 S5 站上均線做多（B218 用戶 12/22「然後在盤中要監測通知」），09:01～13:30。
- B224 用戶 12/23「晚了兩分鐘推薦 有辦法在提早嗎」：從每 5 分鐘改成每 20 秒——整分鐘看全部候選，另外兩次只看快到了的（_near）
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
PREP, START, END = 855, 901, 1330   # 08:55 先準備日 K，09:01 開始看
NEAR_PX, NEAR_VOL = 0.98, 0.6         # 快到了：價格到門檻的 98%、量到門檻的 6 成
MAX_LINES = 40
KEEP_BARS = 80
_STATE = {"day": None, "hist": {}, "names": {}, "checked": None, "hits": {}, "error": None, "need": {}, "near": set(), "last_m": None}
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
        out[sid] = df.tail(KEEP_BARS).reset_index(drop=True)   # 只留算得出 60 日線的長度，省記憶體
    return out


def thresholds(df: pd.DataFrame) -> tuple:
    """(今天收盤要超過多少才站上全部均線, 昨天的量)——只看歷史就能算，先用它擋掉大部分股票，過了才跑 screen_s5"""
    from scanner import S5_MAS
    c = df["close"].to_numpy(float)
    return max(c[-(n - 1):].mean() for n in S5_MAS), float(df["volume"].iloc[-1])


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
    """排程每 20 秒呼叫；回傳 {new, hits}"""
    from scanner import screen_s5
    now = now or datetime.now(F.TW)
    hm = now.hour * 100 + now.minute
    none = {"new": [], "hits": 0}
    if now.weekday() >= 5 or not (PREP <= hm <= END):
        return none
    day = now.strftime("%Y%m%d")
    if not _LOCK.acquire(blocking=False):
        return none
    try:
        if _STATE["day"] != day:
            hist, names = (load_hist_fn or F._load_hist)(day)
            cands = candidates(hist)
            _STATE.update(day=day, hist=cands, names=names, checked=None, hits={}, error=None, near=set(), last_m=None,
                          need={s: thresholds(df) for s, df in cands.items()})
            log.info(f"[s5-live] {day} 候選 {len(cands)} 檔（全部 {len(hist)} 檔）")
        if not _STATE["hist"] or hm < START:
            return none
        full = _STATE["last_m"] != hm                                 # 這一分鐘第一次＝看全部；其他次只看快到了、還沒通知的
        ids = list(_STATE["hist"]) if full else sorted(_STATE["near"] - set(_STATE["hits"]))
        if not ids:
            return none
        try:                                                          # 失敗不原地重試：20 秒後下一次就會再看全部
            if quotes_fn is None:
                from yahoo_price import _prefetch_rt_for_scan as quotes_fn
            q = dict(quotes_fn(ids, day) or {})
        except Exception as e:     # noqa: BLE001
            log.warning(f"[s5-live] 報價：{e}")
            q = {}
        if full and q:
            _STATE["last_m"] = hm
        p = params if params is not None else _params()
        vx = float(p.get("vol_x", 1.5))
        hits = {} if full and q else dict(_STATE["hits"])
        near = set() if full and q else set(_STATE["near"])
        for sid, b in q.items():
            hist = _STATE["hist"].get(sid)
            if hist is None:
                continue
            need, v0 = _STATE["need"][sid]
            px, vol = float(b["close"]), float(b.get("volume") or 0)
            if px >= need * NEAR_PX and vol >= v0 * vx * NEAR_VOL:
                near.add(sid)
            if px <= need or vol < v0 * vx:                           # 便宜的檢查先擋掉，過了才跑完整的 screen_s5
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
        _STATE.update(checked=now.strftime("%H:%M:%S"), hits=hits, near=near, error=None if q else "報價抓不到")
        new = [x for sid, x in hits.items() if sid in q and not _sent(_sent_key(day, sid))]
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
    return {"day": _STATE["day"], "checked": _STATE["checked"], "candidates": len(_STATE["hist"]), "near": len(_STATE["near"]),
            "hits": [x for _, x in sorted(_STATE["hits"].items())], "error": _STATE["error"]}
