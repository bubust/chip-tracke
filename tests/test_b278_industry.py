"""B278 選股表點「產業」：同產業成份股的今天漲跌、近 20 天漲幅（停牌、沒資料、天數不夠都不能亂給數字）"""
import sqlite3

import chip_tracker_v2
from sector import db as SDB
from sector import router as SR


def _setup(tmp_path, monkeypatch):
    cache = tmp_path / "cache.db"
    c = sqlite3.connect(cache)
    c.execute("CREATE TABLE price_daily (date TEXT, stock_id TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, name TEXT, PRIMARY KEY (date, stock_id))")
    days = [f"202612{d:02d}" for d in range(1, 26)]
    put = lambda sid, ds, f: c.executemany("INSERT INTO price_daily VALUES (?,?,0,0,0,?,?,?)", [(d, sid, f(i), 1000 + i, sid) for i, d in enumerate(ds)])   # noqa: E731
    put("1001", days, lambda i: 100.0 + i)          # 正常：昨天 123、今天 124、20 個交易日前 104
    put("1002", days[:-2], lambda i: 50.0)          # 停牌：最後一天比大盤早
    put("1003", days[-5:], lambda i: 10.0 + i)      # 剛上市：不到 21 天
    put("1005", [days[0], days[-1]], lambda i: 10.0 + 5 * i)      # 中間缺 24 天：不能把一個月的漲幅當今天
    c.commit()
    c.close()
    monkeypatch.setattr(chip_tracker_v2, "DB_PATH", cache)
    monkeypatch.setattr(SDB, "SECTOR_DB_PATH", tmp_path / "sector.db")
    SDB.init_db()
    with SDB.db() as s:
        s.executemany("INSERT INTO stock_sector_map VALUES (?,?,?)", [(x, "測試業", "2026-12-01") for x in ("1001", "1002", "1003", "1004", "1005")] + [("2001", "別的業", "2026-12-01")])


def test_sector_stocks_today_change(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    r = SR.api_sector_stocks("測試業")
    by = {x["stock_id"]: x for x in r["stocks"]}
    assert r["date"] == "20261225" and set(by) == {"1001", "1002", "1003", "1004", "1005"}
    assert by["1001"]["change_pct"] == round((124 / 123 - 1) * 100, 2)
    assert by["1001"]["return_20d"] == round((124 / 104 - 1) * 100, 2)
    assert by["1002"]["change_pct"] is None and by["1002"]["date"] == "20261223" and by["1002"]["close"] == 50
    assert by["1003"]["change_pct"] == round((14 / 13 - 1) * 100, 2) and by["1003"]["return_20d"] is None
    assert by["1004"]["close"] is None and by["1004"]["change_pct"] is None
    assert by["1005"]["close"] == 15 and by["1005"]["change_pct"] is None


def test_unknown_sector_is_empty(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    assert SR.api_sector_stocks("沒有這個") == {"date": None, "stocks": []}
