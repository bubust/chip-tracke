"""
Regime Engine — 資料抓取
Sprint 1: Yahoo Finance TAIEX/OTC/SOX/VIX/US10Y/USDTWD/TSM_ADR/SP500/NASDAQ
Sprint 2: 市場廣度(>50MA%) + A/D線 + TAIFEX外資期貨 + 中位數漲跌幅
Sprint 3: TWSE MI_INDEX 直接抓漲跌家數（不依賴 price_daily）
Sprint 4: MI_5MINS 過熱/恐慌指數，MI_MARGN 更健壯解析
"""
import logging
import os
import sqlite3
from datetime import datetime, date, timedelta
from pathlib import Path
import httpx

from .db import db, upsert_series

log = logging.getLogger(__name__)

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"

YAHOO_TICKERS = {
    "TAIEX":   "^TWII",
    "OTC":     ("^TWOII", "^TWOTC"),   # Yahoo 上櫃指數正確代號是 ^TWOII，依序嘗試
    "SOX":     "^SOX",
    "VIX":     "^VIX",
    "US10Y":   "^TNX",
    "USDTWD":  "TWD=X",
    "TSM_ADR": "TSM",
    "SP500":   "^GSPC",
    "NASDAQ":  "^IXIC",
}

def _yahoo_close(ticker: str, days: int = 30) -> list[tuple[str, float]]:
    """回傳 [(date_str, close), ...] 最近 days 天"""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
    params = {"interval": "1d", "range": f"{days}d"}
    try:
        with httpx.Client(timeout=12, headers={"User-Agent": _UA}) as c:
            r = c.get(url, params=params)
            data = r.json()
        result = data.get("chart", {}).get("result") or []
        if not result:
            return []
        r0 = result[0]
        timestamps = r0.get("timestamp", [])
        closes = r0["indicators"]["quote"][0].get("close", [])
        out = []
        import pandas as pd
        tw_offset = pd.Timedelta(hours=8)
        for ts, close in zip(timestamps, closes):
            if close is None:
                continue
            dt = (pd.Timestamp(ts, unit="s", tz="UTC") + tw_offset).strftime("%Y-%m-%d")
            out.append((dt, round(float(close), 6)))
        return out
    except Exception as e:
        log.warning(f"[fetcher] {ticker} 失敗: {e}")
        return []


def fetch_taiex_twse(days: int = 60):
    """
    TWSE OpenAPI 備援：加權指數收盤（補 Yahoo ^TWII 失效時）。
    API: https://openapi.twse.com.tw/v1/exchangeReport/MI_INDEX
    回傳每日的「發行量加權股價指數」。
    """
    url = "https://openapi.twse.com.tw/v1/exchangeReport/MI_INDEX"
    try:
        with httpx.Client(timeout=20, headers={"User-Agent": _UA}) as c:
            r = c.get(url)
            r.raise_for_status()
            rows = r.json()
        if not isinstance(rows, list) or not rows:
            log.warning("[fetcher] TWSE MI_INDEX: 無資料")
            return
        inserted = 0
        with db() as conn:
            for row in rows[-days:]:
                date_raw = str(row.get("Date", "")).strip()
                if not date_raw or len(date_raw) < 7:
                    continue
                # 日期格式：民國年 "1131010" 或 "113/10/10"
                try:
                    if "/" in date_raw:
                        parts = date_raw.split("/")
                        yr = int(parts[0]) + 1911
                        dt = f"{yr}-{parts[1].zfill(2)}-{parts[2].zfill(2)}"
                    else:
                        yr = int(date_raw[:3]) + 1911
                        dt = f"{yr}-{date_raw[3:5]}-{date_raw[5:7]}"
                except Exception:
                    continue
                # 找加權指數欄位
                val = None
                for key in ["Index", "發行量加權股價指數", "ClosingIndex", "CloseIndex"]:
                    raw_v = str(row.get(key, "")).replace(",", "").strip()
                    if raw_v and raw_v not in ("", "-", "--"):
                        try:
                            v = float(raw_v)
                            if v > 0:
                                val = v
                                break
                        except Exception:
                            pass
                if val is None:
                    continue
                existing = conn.execute(
                    "SELECT 1 FROM market_daily WHERE series='TAIEX' AND date=?", (dt,)
                ).fetchone()
                if not existing:
                    upsert_series(conn, dt, "TAIEX", val, "TWSE_API")
                    inserted += 1
        log.info(f"[fetcher] TWSE TAIEX index: 補充 {inserted} 筆")
    except Exception as e:
        log.warning(f"[fetcher] TWSE TAIEX index 失敗（非致命）: {e}")


def fetch_all(days: int = 60):
    """抓取所有 Yahoo Finance 系列並寫入 DB"""
    inserted = 0
    otc_count = 0
    taiex_count = 0
    with db() as conn:
        for series, ticker in YAHOO_TICKERS.items():
            rows = []
            for tk in (ticker if isinstance(ticker, tuple) else (ticker,)):
                rows = _yahoo_close(tk, days)
                if rows:
                    ticker = tk
                    break
            for dt, val in rows:
                upsert_series(conn, dt, series, val, "YAHOO")
                inserted += 1
                if series == "OTC":
                    otc_count += 1
                if series == "TAIEX":
                    taiex_count += 1
            log.info(f"[fetcher] {series}({ticker}): {len(rows)} 筆")
    log.info(f"[fetcher] 共寫入 {inserted} 筆")
    # OTC 無資料時嘗試 TPEx API 補充，再不行用 MIS 當日收盤（至少每天累積一筆）
    if otc_count == 0:
        log.info("[fetcher] Yahoo ^TWOII 無資料，嘗試 TPEx API 補充 OTC 指數")
        fetch_tpex_otc_index(days=days)
        fetch_mis_index_today()
    # TAIEX 無資料時嘗試 TWSE OpenAPI 補充（divergence 計算需要）
    if taiex_count == 0:
        log.info("[fetcher] Yahoo ^TWII 無資料，嘗試 TWSE OpenAPI 補充 TAIEX 指數")
        fetch_taiex_twse(days=days)
    return inserted


def fetch_tpex_otc_index(days: int = 30):
    """
    TPEx 上櫃加權指數備用資料源（補 Yahoo ^TWOII 失效時）。
    API: https://www.tpex.org.tw/openapi/v1/TPEX_Indexes
    日期為民國年格式（如 "113/09/28"），需轉 YYYY-MM-DD。
    """
    url = "https://www.tpex.org.tw/openapi/v1/TPEX_Indexes"
    try:
        with httpx.Client(timeout=20, headers={"User-Agent": _UA}) as c:
            r = c.get(url)
            r.raise_for_status()
            rows = r.json()
        if not isinstance(rows, list) or not rows:
            log.warning("[fetcher] TPEx Indexes: 無資料")
            return

        # 找最近 days 筆有上櫃加權指數的記錄
        inserted = 0
        with db() as conn:
            for row in rows[-days:]:
                # 日期欄位：民國年 "113/09/28" → 2024-09-28
                date_raw = str(row.get("Date", row.get("date", ""))).strip()
                if not date_raw or "/" not in date_raw:
                    continue
                parts = date_raw.split("/")
                if len(parts) != 3:
                    continue
                try:
                    yr = int(parts[0]) + 1911
                    dt = f"{yr}-{parts[1].zfill(2)}-{parts[2].zfill(2)}"
                except Exception:
                    continue

                # 嘗試多個欄位名稱取上櫃加權指數收盤
                val = None
                for key in ["CloseIndex", "WeightedIndex", "上市(OTC)加權指數",
                            "OtcWeightedIndex", "Index", "Close"]:
                    raw_v = str(row.get(key, "")).replace(",", "").strip()
                    if raw_v and raw_v not in ("", "-", "--"):
                        try:
                            v = float(raw_v)
                            if v > 0:
                                val = v
                                break
                        except Exception:
                            pass
                if val is None:
                    continue

                # 只在 OTC series 今日無 Yahoo 資料時才補充
                existing = conn.execute(
                    "SELECT 1 FROM market_daily WHERE series='OTC' AND date=?", (dt,)
                ).fetchone()
                if not existing:
                    upsert_series(conn, dt, "OTC", val, "TPEX_API")
                    inserted += 1

        log.info(f"[fetcher] TPEx OTC index: 補充 {inserted} 筆")
    except Exception as e:
        log.warning(f"[fetcher] TPEx OTC index 失敗（非致命）: {e}")


def fetch_mis_index_today():
    """MIS 即時/收盤指數（雲端 IP 通常可用）：寫入當天 TAIEX / OTC。只寫有成交價(z)的那天。"""
    try:
        base = "https://mis.twse.com.tw"
        with httpx.Client(timeout=12, verify=False, follow_redirects=True,
                          headers={"User-Agent": _UA, "Accept-Language": "zh-TW,zh;q=0.9"}) as c:
            try:
                c.get(f"{base}/stock/index.jsp", timeout=8)
            except Exception:
                pass
            r = c.get(f"{base}/stock/api/getStockInfo.jsp",
                      headers={"Referer": f"{base}/stock/index.jsp", "X-Requested-With": "XMLHttpRequest"},
                      params={"ex_ch": "tse_t00.tw|otc_o00.tw", "json": "1", "delay": "0"})
            items = r.json().get("msgArray", [])
        n = 0
        with db() as conn:
            for it in items:
                series = {"t00": "TAIEX", "o00": "OTC"}.get(it.get("c", ""))
                d = str(it.get("d") or "")
                try:
                    z = float(it.get("z"))
                except (TypeError, ValueError):
                    z = None
                if series and z and z > 0 and len(d) == 8:
                    dt = f"{d[:4]}-{d[4:6]}-{d[6:]}"
                    exists = conn.execute("SELECT 1 FROM market_daily WHERE series=? AND date=?",
                                          (series, dt)).fetchone()
                    if not exists:
                        upsert_series(conn, dt, series, z, "MIS")
                        n += 1
        log.info(f"[fetcher] MIS 指數補 {n} 筆")
    except Exception as e:
        log.warning(f"[fetcher] MIS 指數失敗（非致命）: {e}")


def _parse_mi_margn_rwd(jdata: dict):
    """TWSE rwd MI_MARGN（含 date 參數的歷史查詢同格式）→ (YYYY-MM-DD, 融資餘額張, 融券餘額張) 或 None"""
    if not isinstance(jdata, dict) or jdata.get("stat") != "OK":
        return None
    date_str = str(jdata.get("date", ""))
    tables = jdata.get("tables") or []
    if len(date_str) != 8 or not tables:
        return None
    fields = tables[0].get("fields", [])
    rows = tables[0].get("data", [])
    idx = len(fields) - 1
    for i, f in enumerate(fields):
        if "今日餘額" in str(f):
            idx = i
            break
    m = sh = None
    for row in rows:
        if not row or len(row) <= idx:
            continue
        label = str(row[0])
        try:
            v = float(str(row[idx]).replace(",", "").strip())
        except ValueError:
            continue
        if "融資" in label and ("交易" in label or "單位" in label) and v > 0:
            m = v
        elif "融券" in label and ("交易" in label or "單位" in label) and v > 0:
            sh = v
    if m is None and sh is None:
        return None
    return f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}", m, sh


def fetch_twse_margin_history(days: int = 60, pause: float = 1.5) -> int:
    """回補融資餘額歷史（Leverage 需要至少 20 個交易日）。只補缺的日子；連續 3 次連不上就停。"""
    import time as _t
    from datetime import date as _date, timedelta as _td
    with db() as conn:
        have = {r[0] for r in conn.execute(
            "SELECT date FROM market_daily WHERE series='MARGIN_BALANCE'").fetchall()}
    d = _date.today()
    fails = inserted = 0
    checked = 0
    while checked < days and fails < 3:
        d -= _td(days=1)
        if d.weekday() >= 5:
            continue
        checked += 1
        if d.isoformat() in have:
            continue
        try:
            with httpx.Client(timeout=15, headers={"User-Agent": _UA}, verify=False) as c:
                r = c.get("https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN",
                          params={"date": d.strftime("%Y%m%d"), "selectType": "MS", "response": "json"})
            parsed = _parse_mi_margn_rwd(r.json())
            fails = 0
            if parsed:
                dt, m, sh = parsed
                with db() as conn:
                    if m:
                        upsert_series(conn, dt, "MARGIN_BALANCE", m, "TWSE_RWD")
                        inserted += 1
                    if sh:
                        upsert_series(conn, dt, "SHORT_BALANCE", sh, "TWSE_RWD")
                    if m and sh:
                        upsert_series(conn, dt, "SHORT_MARGIN_RATIO", round(sh / m * 100, 2), "TWSE_RWD")
        except Exception as e:
            fails += 1
            log.warning(f"[fetcher] 融資歷史 {d} 失敗: {e}")
        _t.sleep(pause)
    log.info(f"[fetcher] 融資餘額歷史回補 {inserted} 天")
    return inserted


def fetch_twse_margin(days: int = 5):
    """TWSE MI_MARGN — 融資餘額 (市場合計) → series: MARGIN_BALANCE
    嘗試多個端點，更健壯的解析邏輯。
    """
    # 嘗試 openapi 端點（回傳 JSON array）
    urls_to_try = [
        ("openapi", "https://openapi.twse.com.tw/v1/exchangeReport/MI_MARGN"),
        ("twse_json", "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?response=json"),
        ("twse_json", "https://www.twse.com.tw/exchangeReport/MI_MARGN?response=json"),
    ]

    for source_tag, url in urls_to_try:
        try:
            with httpx.Client(timeout=20, headers={"User-Agent": _UA}, verify=False) as c:
                r = c.get(url)
                r.raise_for_status()
                content_type = r.headers.get("content-type", "")

            # openapi 回傳 JSON array（欄位可能是中文或英文）
            if source_tag == "openapi":
                rows = r.json()
                if not isinstance(rows, list):
                    log.warning(f"[fetcher] MI_MARGN openapi 非陣列格式: {type(rows)}")
                    continue
                if rows:
                    log.info(f"[fetcher] MI_MARGN openapi 欄位: {list(rows[0].keys())[:10]}")
                inserted = 0
                with db() as conn:
                    for row in rows:
                        # 日期欄位嘗試多種名稱和格式
                        dt = None
                        for date_key in ["Date", "date", "日期", "交易日期"]:
                            date_str = str(row.get(date_key, "")).strip()
                            if not date_str:
                                continue
                            # YYYYMMDD
                            if len(date_str) == 8 and date_str.isdigit():
                                dt = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"
                                break
                            # 民國年 "1151002"
                            if len(date_str) == 7 and date_str.isdigit():
                                yr = int(date_str[:3]) + 1911
                                dt = f"{yr}-{date_str[3:5]}-{date_str[5:7]}"
                                break
                            # "115/09/13"
                            if "/" in date_str:
                                parts = date_str.split("/")
                                if len(parts) == 3:
                                    try:
                                        yr = int(parts[0]) + (1911 if int(parts[0]) < 200 else 0)
                                        dt = f"{yr}-{parts[1].zfill(2)}-{parts[2].zfill(2)}"
                                        break
                                    except Exception:
                                        pass
                        if not dt:
                            continue
                        # 融資餘額欄位嘗試：英文/中文/自動偵測
                        val = None
                        for field in [
                            "MarginPurchaseTodayBalance",
                            "MarginPurchaseBalance",
                            "MarginBalance",
                            "MarginPurchaseAmount",
                            "融資(今日餘額)",
                            "融資今日餘額",
                            "融資餘額",
                            "今日餘額",
                        ]:
                            raw = str(row.get(field, "")).replace(",", "").strip()
                            if raw and raw not in ("", "-", "--", "0"):
                                try:
                                    fv = float(raw)
                                    if fv > 0:
                                        val = fv
                                        break
                                except Exception:
                                    pass
                        # 自動偵測：任意欄位值 > 10000（融資餘額通常數億股）
                        if val is None:
                            for k, v in row.items():
                                raw = str(v).replace(",", "").strip()
                                try:
                                    fv = float(raw)
                                    if fv > 10000:
                                        val = fv
                                        log.info(f"[fetcher] MI_MARGN auto-detect: {k}={fv}")
                                        break
                                except Exception:
                                    pass
                        if val is None:
                            continue
                        upsert_series(conn, dt, "MARGIN_BALANCE", val, "TWSE_OPENAPI")
                        # 嘗試提取融券餘額（openapi 格式）
                        short_val_oa = None
                        for sfield in ["ShortSaleTodayBalance", "ShortSaleBalance",
                                       "融券(今日餘額)", "融券今日餘額", "融券餘額"]:
                            raw_s = str(row.get(sfield, "")).replace(",", "").strip()
                            if raw_s and raw_s not in ("", "-", "--", "0"):
                                try:
                                    sv = float(raw_s)
                                    if sv > 0:
                                        short_val_oa = sv
                                        break
                                except Exception:
                                    pass
                        if short_val_oa is not None:
                            upsert_series(conn, dt, "SHORT_BALANCE", short_val_oa, "TWSE_OPENAPI")
                            if val > 0:
                                ratio = round(short_val_oa / val * 100, 2)
                                upsert_series(conn, dt, "SHORT_MARGIN_RATIO", ratio, "TWSE_OPENAPI")
                        inserted += 1
                log.info(f"[fetcher] MARGIN_BALANCE (openapi): {inserted} 筆")
                if inserted > 0:
                    return

            # twse_json 端點：rwd 格式 {"stat":"OK","date":"YYYYMMDD","tables":[...]}
            elif source_tag == "twse_json":
                jdata = r.json()
                if jdata.get("stat") != "OK":
                    continue

                # rwd 格式：date 在頂層，資料在 tables[0]
                date_str = jdata.get("date", "")
                tables = jdata.get("tables", [])

                if tables and date_str and len(date_str) == 8:
                    try:
                        dt = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"
                        table0 = tables[0]
                        fields = table0.get("fields", [])
                        data_rows = table0.get("data", [])
                        # fields 通常: ["項目","買進","賣出","現金(券)償還","前日餘額","今日餘額"]
                        # data[0]: ["融資(交易單位)", "314,089", ..., "9,130,044"]
                        today_idx = len(fields) - 1  # 最後一欄 = 今日餘額
                        for i, f in enumerate(fields):
                            if "今日餘額" in str(f) or "今日" in str(f):
                                today_idx = i
                                break
                        margin_val = None
                        short_val  = None
                        for row in data_rows:
                            if not row:
                                continue
                            label = str(row[0]).strip()
                            # 融資(交易單位) 列
                            if "融資" in label and ("交易" in label or "單位" in label):
                                try:
                                    v = float(str(row[today_idx]).replace(",", "").strip())
                                    if v > 0:
                                        margin_val = v
                                except Exception:
                                    pass
                            # 融券(交易單位) 列
                            elif "融券" in label and ("交易" in label or "單位" in label):
                                try:
                                    v = float(str(row[today_idx]).replace(",", "").strip())
                                    if v > 0:
                                        short_val = v
                                except Exception:
                                    pass
                        if margin_val is not None or short_val is not None:
                            with db() as conn:
                                if margin_val is not None:
                                    upsert_series(conn, dt, "MARGIN_BALANCE", margin_val, "TWSE_RWD")
                                    log.info(f"[fetcher] MARGIN_BALANCE (rwd): {margin_val:,.0f} 張 ({dt})")
                                if short_val is not None:
                                    upsert_series(conn, dt, "SHORT_BALANCE", short_val, "TWSE_RWD")
                                    log.info(f"[fetcher] SHORT_BALANCE (rwd): {short_val:,.0f} 張 ({dt})")
                                if margin_val and short_val:
                                    ratio = round(short_val / margin_val * 100, 2)
                                    upsert_series(conn, dt, "SHORT_MARGIN_RATIO", ratio, "TWSE_RWD")
                                    log.info(f"[fetcher] SHORT_MARGIN_RATIO (rwd): {ratio}% ({dt})")
                            return
                    except Exception as e:
                        log.warning(f"[fetcher] MI_MARGN rwd parse: {e}")
                    continue

                # 舊格式 fallback：data/fields 在頂層
                fields = jdata.get("fields", [])
                data_rows = jdata.get("data", [])
                if not data_rows:
                    continue
                margin_idx = None
                short_idx  = None
                for i, f in enumerate(fields):
                    fs = str(f)
                    if "融資" in fs and ("餘額" in fs or "買進" in fs):
                        margin_idx = i
                    if "融券" in fs and ("餘額" in fs or "賣出" in fs):
                        short_idx = i
                if margin_idx is None and len(fields) >= 3:
                    margin_idx = 2
                inserted = 0
                with db() as conn:
                    for row in data_rows[-days:]:
                        try:
                            date_raw = str(row[0]).strip()
                            if "/" in date_raw:
                                parts = date_raw.split("/")
                                year = int(parts[0]) + 1911
                                dt = f"{year}-{parts[1].zfill(2)}-{parts[2].zfill(2)}"
                            elif len(date_raw) == 8 and date_raw.isdigit():
                                dt = f"{date_raw[:4]}-{date_raw[4:6]}-{date_raw[6:]}"
                            else:
                                continue
                            mval = None
                            sval = None
                            if margin_idx is not None:
                                try:
                                    mval = float(str(row[margin_idx]).replace(",", "").strip())
                                    upsert_series(conn, dt, "MARGIN_BALANCE", mval, "TWSE_JSON")
                                except Exception:
                                    pass
                            if short_idx is not None:
                                try:
                                    sval = float(str(row[short_idx]).replace(",", "").strip())
                                    upsert_series(conn, dt, "SHORT_BALANCE", sval, "TWSE_JSON")
                                except Exception:
                                    pass
                            if mval and sval:
                                ratio = round(sval / mval * 100, 2)
                                upsert_series(conn, dt, "SHORT_MARGIN_RATIO", ratio, "TWSE_JSON")
                            if mval is not None:
                                inserted += 1
                        except Exception:
                            continue
                log.info(f"[fetcher] MARGIN_BALANCE (twse_json): {inserted} 筆")
                if inserted > 0:
                    return

        except Exception as e:
            log.warning(f"[fetcher] MI_MARGN ({source_tag}) 失敗: {e}")

    log.warning("[fetcher] MARGIN_BALANCE: 所有端點均失敗")


MI5_URL = "https://www.twse.com.tw/exchangeReport/MI_5MINS"


def parse_mi5mins(data: dict):
    """MI_5MINS JSON → (YYYY-MM-DD, 過熱, 恐慌) 或 None。
    欄位：時間, 累積委託買進筆數, 累積委託買進數量, 累積委託賣出筆數, 累積委託賣出數量, 累積成交筆數, 累積成交數量, 累積成交金額
    （2026-12 實測）；每列是累積值，取最後一列。日期用回傳的 date（B140：以前用伺服器的今天，週末、開盤前抓到前一天的資料會標錯日期）"""
    if not isinstance(data, dict) or data.get("stat") != "OK":
        return None
    rows, fields, d = data.get("data") or [], data.get("fields") or [], str(data.get("date") or "")
    if not rows or len(d) != 8 or not d.isdigit():
        return None
    if len(fields) >= 7 and ("委託買進數量" not in fields[2] or "委託賣出數量" not in fields[4] or "成交數量" not in fields[6]):
        log.warning(f"[fetcher] MI_5MINS 欄位變了：{fields}")
        return None
    last = rows[-1]
    if len(last) < 7:
        return None
    try:
        buy, sell, vol = (int(str(last[i]).replace(",", "").strip() or "0") for i in (2, 4, 6))
    except ValueError:
        return None
    if buy == 0 or sell == 0:
        return None
    return f"{d[:4]}-{d[4:6]}-{d[6:]}", round(vol / buy, 4), round(vol / sell, 4)


def fetch_mi5mins(day: date = None, get=None):
    """
    TWSE MI_5MINS 收盤後的累積值：
    - 過熱指數 OVERHEATING_INDEX = 成交股數 / 委買股數 (threshold: 0.5)
    - 恐慌指數 PANIC_INDEX       = 成交股數 / 委賣股數 (threshold: 0.75)
    day＝要抓哪天（None＝證交所最新一天）；存在資料本身的日期底下。回傳 (overheating_ratio, panic_ratio) 或 (None, None)
    """
    params = {"response": "json"}
    if day:
        params["date"] = day.strftime("%Y%m%d")
    try:
        if get:
            data = get(params)
        else:
            with httpx.Client(timeout=15, headers={"User-Agent": _UA, "Referer": "https://www.twse.com.tw/"}, verify=False) as c:
                data = c.get(MI5_URL, params=params).json()
        p = parse_mi5mins(data)
        if not p:
            log.info(f"[fetcher] MI_5MINS {params.get('date', '最新')}：沒有資料（{data.get('stat') if isinstance(data, dict) else '格式不對'}）")
            return None, None
        dt, overheating, panic = p
        if not day and dt == date.today().strftime("%Y-%m-%d") and datetime.now().strftime("%H:%M") < "13:31":
            return None, None                          # 盤中只有累積到現在的，收盤後才存
        log.info(f"[fetcher] MI_5MINS {dt}：過熱={overheating:.4f} 恐慌={panic:.4f}")
        with db() as conn:
            upsert_series(conn, dt, "OVERHEATING_INDEX", overheating, "TWSE_MI5MINS")
            upsert_series(conn, dt, "PANIC_INDEX", panic, "TWSE_MI5MINS")
        return overheating, panic
    except Exception as e:
        log.warning(f"[fetcher] MI_5MINS 失敗: {e}")
        return None, None


def fill_mi5mins(days: int = 14, today: date = None, get=None, pause: float = 2.0) -> dict:
    """B140 補過熱／恐慌：刪掉週末的（以前標錯日期的），近 days 天的平日裡 沒有的、或跟前一天一模一樣的（以前開盤前抓到前一天的）
    用日期重抓（假日證交所回沒資料，跳過）。今天 13:31 前不抓今天。回傳 {deleted, fetched, tried}"""
    import time as _t
    today = today or date.today()
    with db() as conn:
        deleted = conn.execute("DELETE FROM market_daily WHERE series IN ('OVERHEATING_INDEX','PANIC_INDEX') "
                               "AND strftime('%w', date) IN ('0','6')").rowcount
        start = today - timedelta(days=days)
        vals = {}
        for d, ser, v in conn.execute("SELECT date, series, value FROM market_daily WHERE series IN ('OVERHEATING_INDEX','PANIC_INDEX') "
                                      "AND date>=? AND value IS NOT NULL ORDER BY date", ((start - timedelta(days=10)).isoformat(),)):
            vals.setdefault(d, {})[ser] = v
    ds = sorted(vals)
    dup = {ds[i] for i in range(1, len(ds)) if any(vals[ds[i]].get(k) is not None and vals[ds[i]].get(k) == vals[ds[i - 1]].get(k)
                                                     for k in ("OVERHEATING_INDEX", "PANIC_INDEX"))}
    todo = []
    for i in range(days, -1, -1):
        d = today - timedelta(days=i)
        if d.weekday() >= 5 or (d == today and datetime.now().strftime("%H:%M") < "13:31" and get is None):
            continue
        iso = d.isoformat()
        if iso not in vals or len(vals[iso]) < 2 or iso in dup:
            todo.append(d)
    fetched = 0
    for d in todo:
        if fetch_mi5mins(d, get=get)[0] is not None:
            fetched += 1
        if pause:
            _t.sleep(pause)
    if deleted or todo:
        log.info(f"[fetcher] 過熱／恐慌補資料：刪週末 {deleted} 筆、試 {len(todo)} 天、補到 {fetched} 天")
    return {"deleted": deleted, "fetched": fetched, "tried": len(todo)}


def fetch_twse_foreign_spot():
    """TWSE T86 外資現貨買賣超 → series: FOREIGN_NET_LOT (張)
    假日/休市時自動往前找最近一個交易日。"""
    url = "https://www.twse.com.tw/rwd/zh/fund/T86"
    try:
        with httpx.Client(timeout=20, headers={"User-Agent": _UA, "Referer": "https://www.twse.com.tw/"}, verify=False) as c:
            t86 = None
            for offset in range(5):
                candidate = date.today() - timedelta(days=offset)
                if candidate.weekday() >= 5:  # 跳過週末
                    continue
                dt_str = candidate.strftime("%Y%m%d")
                r = c.get(url, params={"date": dt_str, "selectType": "ALL", "response": "json"})
                data = r.json()
                if data.get("stat") == "OK" and data.get("data"):
                    t86 = data
                    break
        if not t86:
            log.info("[fetcher] T86: 近期無資料")
            return
        total_foreign_net = 0
        for row in t86.get("data", []):
            try:
                total_foreign_net += float(str(row[4]).replace(",", "")) / 1000
            except Exception:
                pass
        dt = f"{dt_str[:4]}-{dt_str[4:6]}-{dt_str[6:]}"
        with db() as conn:
            upsert_series(conn, dt, "FOREIGN_NET_LOT", round(total_foreign_net), "TWSE_T86")
        log.info(f"[fetcher] FOREIGN_NET_LOT: {round(total_foreign_net)} 張 ({dt})")
    except Exception as e:
        log.warning(f"[fetcher] T86 失敗: {e}")


# ── Sprint 2 ──────────────────────────────────────────────────────────────────

# 主 DB 路徑（cache.db 有 price_daily）
_MAIN_DB = Path(__file__).parent.parent / "chip_data" / "cache.db"


def _open_main_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(_MAIN_DB), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def fetch_breadth_ad(lookback: int = 90):
    """
    從 price_daily 計算並寫入:
    - BREADTH_50MA: 全市場站上50日均線比例(0~100)
    - AD_LINE     : 漲家數 - 跌家數（每日）
    - MEDIAN_RET  : 全市場中位數漲跌幅(%)
    lookback: 計算最近幾天的資料
    """
    if not _MAIN_DB.exists():
        log.warning("[fetcher] cache.db 不存在，跳過 breadth 計算")
        return

    try:
        conn = _open_main_db()
        # 取最近 (lookback + 60) 天資料，多抓 60 天供 50MA 計算
        cutoff = (date.today() - timedelta(days=lookback + 65)).strftime("%Y-%m-%d")
        rows = conn.execute(
            "SELECT date, stock_id, close FROM price_daily WHERE date >= ? AND close IS NOT NULL ORDER BY stock_id, date",
            (cutoff,),
        ).fetchall()
        conn.close()
    except Exception as e:
        log.warning(f"[fetcher] 讀取 price_daily 失敗: {e}")
        return

    if not rows:
        return

    # 按股票分組取收盤序列
    from collections import defaultdict
    stock_closes: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for r in rows:
        stock_closes[r["stock_id"]].append((r["date"], float(r["close"])))

    # 取所有需計算的日期（最近 lookback 天）
    cutoff_target = (date.today() - timedelta(days=lookback)).strftime("%Y-%m-%d")
    all_dates_in_range: set[str] = set()
    for closes in stock_closes.values():
        for dt, _ in closes:
            if dt >= cutoff_target:
                all_dates_in_range.add(dt)
    sorted_dates = sorted(all_dates_in_range)

    # 對每個日期計算廣度指標
    date_above50: dict[str, list[int]] = defaultdict(list)
    date_changes:  dict[str, list[float]] = defaultdict(list)
    date_ad:       dict[str, int] = defaultdict(int)

    for sid, closes in stock_closes.items():
        if len(closes) < 2:
            continue
        prices_arr = [c for _, c in closes]
        dates_arr  = [d for d, _ in closes]

        for i, (dt, px) in enumerate(closes):
            if dt < cutoff_target:
                continue
            # 50MA: 使用到當日為止的最多50筆
            # 至少需 40 筆才算真正的 50MA（若只有 10~20 筆，計算的是短期均線，
            # 牛市下幾乎全部站上，會得到虛假的 100%）
            start = max(0, i - 49)
            window = prices_arr[start:i + 1]
            if len(window) >= 40:
                ma50 = sum(window) / len(window)
                date_above50[dt].append(1 if px > ma50 else 0)

            # A/D + 中位數漲跌幅：比前一日
            if i > 0:
                prev_px = prices_arr[i - 1]
                if prev_px > 0:
                    chg_pct = (px - prev_px) / prev_px * 100
                    date_changes[dt].append(chg_pct)
                    date_ad[dt] += (1 if chg_pct > 0 else (-1 if chg_pct < 0 else 0))

    with db() as conn:
        for dt in sorted_dates:
            # BREADTH_50MA
            above50 = date_above50.get(dt, [])
            if above50:
                pct = round(sum(above50) / len(above50) * 100, 2)
                upsert_series(conn, dt, "BREADTH_50MA", pct, "PRICE_DAILY")

            # AD_LINE
            ad = date_ad.get(dt)
            if ad is not None:
                upsert_series(conn, dt, "AD_LINE", ad, "PRICE_DAILY")

            # MEDIAN_RET
            changes = date_changes.get(dt, [])
            if changes:
                sorted_chgs = sorted(changes)
                n = len(sorted_chgs)
                med = (sorted_chgs[n // 2] if n % 2 == 1
                       else (sorted_chgs[n // 2 - 1] + sorted_chgs[n // 2]) / 2)
                upsert_series(conn, dt, "MEDIAN_RET", round(med, 4), "PRICE_DAILY")

    log.info(f"[fetcher] Breadth/AD/MedianRet: {len(sorted_dates)} 天 寫入完成")


def _parse_mi_index_ad(data: dict):
    """
    解析 TWSE MI_INDEX 漲跌家數。
    支援兩種格式：
      - type=MS 格式：data["data"] 直接含行資料（全體市場欄）
      - 舊格式：data["tables"] 是巢狀表格陣列
    回傳 (上漲全體市場, 下跌全體市場, 持平全體市場) 或 (None, None, None)
    """

    def _parse(s):
        """'6,805(58)' → 6805"""
        s = str(s).split("(")[0].replace(",", "").strip()
        try:
            return int(s)
        except Exception:
            return None

    def _scan_rows(rows, col=1):
        up = down = flat = None
        for row in rows:
            if len(row) <= col:
                continue
            # 2026-09 起標籤變成「上漲(漲停)」「下跌(跌停)」→ 先去掉括號再比對（以前看到「停」就跳過，9/24 後全部抓不到）
            label = str(row[0]).strip().split("(")[0].split("（")[0]
            v1 = _parse(row[col])
            if "上漲" in label and up is None and v1 is not None:
                up = v1
            elif "下跌" in label and down is None and v1 is not None:
                down = v1
            elif ("持平" in label or "平盤" in label) and flat is None and v1 is not None:
                flat = v1
        return up, down, flat

    def _col(fields):
        # PLAN-B74：只算「股票」（整體市場含上千檔權證，會蓋過真正的漲跌）；沒有股票欄才用第 2 欄
        fs = [str(f) for f in (fields or [])]
        return fs.index("股票") if "股票" in fs else 1

    # ── type=MS 格式：直接有 fields + data ──
    if "data" in data and "fields" in data:
        up, down, flat = _scan_rows(data.get("data", []), _col(data.get("fields")))
        if up is not None and down is not None:
            return up, down, flat or 0

    # ── 舊格式：tables 巢狀陣列 ──
    for table in data.get("tables", []):
        rows = table.get("data", [])
        if not rows:
            continue
        up, down, flat = _scan_rows(rows, _col(table.get("fields")))
        if up is not None and down is not None:
            # 舊格式可能有 TSE + OTC 兩欄，嘗試加總
            up2 = down2 = flat2 = None
            for row in rows:
                label = str(row[0]).strip()
                v1 = _parse(row[1]) if len(row) > 1 else None
                v2 = _parse(row[2]) if len(row) > 2 else 0
                if "上漲" in label and "停" not in label and up2 is None and v1 is not None:
                    up2 = v1 + (v2 or 0)
                elif "下跌" in label and "停" not in label and down2 is None and v1 is not None:
                    down2 = v1 + (v2 or 0)
                elif ("持平" in label or "平盤" in label) and flat2 is None and v1 is not None:
                    flat2 = v1 + (v2 or 0)
            if up2 is not None and down2 is not None:
                return up2, down2, flat2 or 0
            return up, down, flat or 0

    return None, None, None


def fetch_twse_market_breadth(lookback: int = 90):
    """
    Sprint 3: 從 TWSE MI_INDEX 抓歷史漲跌家數，不依賴 price_daily。
    寫入:
    - AD_LINE: 上漲家數(TSE+OTC) - 下跌家數(TSE+OTC)
    - BREADTH_50MA: 上漲/(上漲+下跌+持平)*100（當 price_daily 無資料時的代理指標）
    - MEDIAN_RET_PROXY: 若 MEDIAN_RET 缺失，使用 (up-down)/total*2 作為代理
    """
    import time as _time

    today = date.today()

    # 找出哪些日期已有正確的 AD_LINE（跳過）
    # BREADTH_50MA = 100 視為解析錯誤，強制重算
    with db() as conn:
        all_ad = set(
            r[0] for r in conn.execute(
                "SELECT date FROM market_daily WHERE series='AD_LINE'"
            ).fetchall()
        )
        # 清除錯誤資料：只刪「精確等於 100.0 或 0.0」的解析失敗值
        # 不用 >= 99.5 避免誤刪極端行情日
        conn.execute(
            "DELETE FROM market_daily WHERE series='BREADTH_50MA' AND (value = 100.0 OR value = 0.0)"
        )
        wrong_breadth = set(
            r[0] for r in conn.execute(
                "SELECT date FROM market_daily WHERE series='BREADTH_50MA' AND (value >= 99.9 OR value <= 0.1)"
            ).fetchall()
        )
        # 已經有淨廣度（股票家數版）的日子才跳過；只有 AD_LINE 沒有廣度的要重抓（PLAN-B74）
        have_breadth = set(r[0] for r in conn.execute(
            "SELECT date FROM market_daily WHERE series='BREADTH_50MA' AND source IN ('TWSE_MI','FINMIND_MI')").fetchall())
        existing_ad = (all_ad & have_breadth) - wrong_breadth
        existing_median = set(
            r[0] for r in conn.execute(
                "SELECT date FROM market_daily WHERE series='MEDIAN_RET'"
            ).fetchall()
        )

    # 過去 lookback 天的工作日（週一~週五），最新在後
    targets = []
    for i in range(lookback, -1, -1):
        d = today - timedelta(days=i)
        if d.weekday() < 5:
            ds = d.strftime("%Y-%m-%d")
            if ds not in existing_ad:
                targets.append(d)

    if not targets:
        log.info("[fetcher] TWSE breadth: 無需補充資料")
        return

    log.info(f"[fetcher] TWSE breadth: 待補 {len(targets)} 天")
    inserted = 0
    _MI_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"

    for d in targets:
        dt_param = d.strftime("%Y%m%d")
        dt_iso   = d.strftime("%Y-%m-%d")
        try:
            with httpx.Client(timeout=12, headers={
                "User-Agent": _UA, "Referer": "https://www.twse.com.tw/"
            }) as c:
                r = c.get(_MI_URL, params={"date": dt_param, "response": "json", "type": "MS"})
                data = r.json()

            if data.get("stat") != "OK":
                continue  # 假日/無資料 → 跳過

            up, down, flat = _parse_mi_index_ad(data)
            if up is None:
                log.debug(f"[fetcher] MI_INDEX {dt_param}: 解析失敗")
                continue

            ad_val = up - down
            total  = max(up + down + (flat or 0), 1)
            # 淨廣度 Net Breadth = (上漲-下跌)/總家數×100，範圍 -100~+100
            # 避免舊公式在 down=0 時輸出 100%
            net_breadth = round((up - down) / total * 100, 2)

            with db() as conn:
                upsert_series(conn, dt_iso, "AD_LINE", ad_val, "TWSE_MI")
                upsert_series(conn, dt_iso, "BREADTH_50MA", net_breadth, "TWSE_MI")

                # MEDIAN_RET 代理：若 price_daily 無資料時補充
                if dt_iso not in existing_median:
                    # (上漲-下跌) / 總家數 * 2 → 粗估中位數方向 (-1 ~ +1 之間)
                    median_proxy = round((up - down) / total * 2, 4)
                    has_m = conn.execute(
                        "SELECT 1 FROM market_daily WHERE date=? AND series='MEDIAN_RET'",
                        (dt_iso,)
                    ).fetchone()
                    if not has_m:
                        upsert_series(conn, dt_iso, "MEDIAN_RET", median_proxy, "TWSE_MI_PROXY")

            inserted += 1
            log.debug(f"[fetcher] {dt_iso} 上漲:{up} 下跌:{down} 持平:{flat} "
                      f"→ AD:{ad_val} net_breadth:{net_breadth}%")

        except Exception as e:
            log.warning(f"[fetcher] MI_INDEX {dt_param}: {e}")

        _time.sleep(0.4)   # 避免被 TWSE 封鎖

    log.info(f"[fetcher] TWSE breadth 完成: 寫入 {inserted} 天")

    # 若 TWSE 完全取不到（inserted=0 且 targets 不為空）→ 改用 FinMind TaiwanStockMarketInfo
    if inserted == 0 and targets:
        _fetch_breadth_finmind(targets)


_FINMIND_TOKEN = os.environ.get("FINMIND_TOKEN", "").strip()  # 沒設＝用 FinMind 免費額度


def _fetch_breadth_finmind(targets: list):
    """
    FinMind TaiwanStockMarketInfo 作為市場廣度備用來源。
    寫入 AD_LINE / BREADTH_50MA / MEDIAN_RET（代理值）。
    """
    if not targets:
        return
    start_date = min(d.strftime("%Y-%m-%d") for d in targets)
    try:
        with httpx.Client(timeout=20, headers={"User-Agent": _UA}) as c:
            r = c.get(
                "https://api.finmindtrade.com/api/v4/data",
                params={
                    "dataset": "TaiwanStockMarketInfo",
                    "start_date": start_date,
                    "token": _FINMIND_TOKEN,
                },
            )
            r.raise_for_status()
            rows = r.json().get("data", [])
    except Exception as e:
        log.warning(f"[fetcher] FinMind TaiwanStockMarketInfo 失敗: {e}")
        return

    if not rows:
        log.warning("[fetcher] FinMind TaiwanStockMarketInfo 無資料")
        return

    # 按日期聚合（可能有多列，TSE+OTC）
    from collections import defaultdict
    day_up: dict[str, int] = defaultdict(int)
    day_down: dict[str, int] = defaultdict(int)
    day_flat: dict[str, int] = defaultdict(int)

    for row in rows:
        dt = str(row.get("date", "")).strip()
        if not dt:
            continue
        # FinMind 漲跌家數欄位
        for up_key in ("漲", "up_count", "漲家數", "上漲家數", "rise_count", "up"):
            if up_key in row:
                try:
                    day_up[dt] += int(str(row[up_key]).replace(",", "") or 0)
                except Exception:
                    pass
                break
        for dn_key in ("跌", "down_count", "跌家數", "下跌家數", "fall_count", "down"):
            if dn_key in row:
                try:
                    day_down[dt] += int(str(row[dn_key]).replace(",", "") or 0)
                except Exception:
                    pass
                break
        for fl_key in ("平", "flat_count", "持平家數", "未變家數", "unchanged", "flat"):
            if fl_key in row:
                try:
                    day_flat[dt] += int(str(row[fl_key]).replace(",", "") or 0)
                except Exception:
                    pass
                break

    # 也嘗試直接從欄位名稱中偵測
    if rows and not any(day_up.values()):
        sample_keys = list(rows[0].keys())
        log.info(f"[fetcher] FinMind TaiwanStockMarketInfo 欄位: {sample_keys[:15]}")
        # 找含「漲」的欄位
        up_col = next((k for k in sample_keys if "漲" in k and "跌" not in k), None)
        dn_col = next((k for k in sample_keys if "跌" in k and "漲" not in k), None)
        fl_col = next((k for k in sample_keys if "平" in k or "unchanged" in k.lower()), None)
        if up_col and dn_col:
            for row in rows:
                dt = str(row.get("date", "")).strip()
                if not dt:
                    continue
                try:
                    day_up[dt] += int(str(row.get(up_col, 0)).replace(",", "") or 0)
                    day_down[dt] += int(str(row.get(dn_col, 0)).replace(",", "") or 0)
                    if fl_col:
                        day_flat[dt] += int(str(row.get(fl_col, 0)).replace(",", "") or 0)
                except Exception:
                    pass

    inserted = 0
    with db() as conn:
        for dt, up in sorted(day_up.items()):
            down = day_down.get(dt, 0)
            flat = day_flat.get(dt, 0)
            if up == 0 and down == 0:
                continue
            total = max(up + down + flat, 1)
            ad_val = up - down
            breadth_pct = round(up / total * 100, 2)
            median_proxy = round((up - down) / total * 2, 4)
            upsert_series(conn, dt, "AD_LINE", ad_val, "FINMIND_MI")
            # BREADTH_50MA: 直接用 FinMind 上漲家數占比，無條件覆蓋
            upsert_series(conn, dt, "BREADTH_50MA", breadth_pct, "FINMIND_MI")
            has_m = conn.execute(
                "SELECT 1 FROM market_daily WHERE date=? AND series='MEDIAN_RET'",
                (dt,)
            ).fetchone()
            if not has_m:
                upsert_series(conn, dt, "MEDIAN_RET", median_proxy, "FINMIND_MI")
            inserted += 1

    log.info(f"[fetcher] FinMind breadth 寫入 {inserted} 天")


def fetch_taifex_foreign_futures():
    """
    TAIFEX 外資期貨未平倉淨部位 → series: FOREIGN_FUTURES_NET (張)
    回傳 MS950 編碼 CSV，取「外資及陸資」列的多空未平倉淨額口數(col 13)。
    假日/休市時自動往前找最近一個交易日。
    """
    url = "https://www.taifex.com.tw/cht/3/futContractsDateDown"
    try:
        with httpx.Client(timeout=20, verify=False, headers={
            "User-Agent": _UA,
            "Referer": "https://www.taifex.com.tw/cht/3/futContractsDate",
            "Content-Type": "application/x-www-form-urlencoded",
        }) as c:
            for offset in range(5):
                candidate = date.today() - timedelta(days=offset)
                if candidate.weekday() >= 5:
                    continue
                today_str = candidate.strftime("%Y/%m/%d")
                r = c.post(url, data={
                    "queryStartDate": today_str,
                    "queryEndDate": today_str,
                    "commodityId": "TXF",
                })
                # TAIFEX 回傳 MS950 編碼 CSV
                text = r.content.decode("ms950", errors="replace")
                lines = text.strip().split("\n")
                net_lot = None
                for line in lines:
                    if "外資" in line:
                        parts = line.replace('"', '').split(",")
                        try:
                            # col 13 = 多空未平倉淨額口數
                            net_lot = int(parts[13].replace(",", "").strip())
                            break
                        except Exception:
                            continue
                if net_lot is not None:
                    dt = candidate.strftime("%Y-%m-%d")
                    with db() as conn:
                        upsert_series(conn, dt, "FOREIGN_FUTURES_NET", net_lot, "TAIFEX")
                    log.info(f"[fetcher] FOREIGN_FUTURES_NET: {net_lot} 張 ({dt})")
                    return
        log.info("[fetcher] TAIFEX 外資期貨: 近期無資料")
    except Exception as e:
        log.warning(f"[fetcher] TAIFEX 外資期貨 失敗: {e}")
