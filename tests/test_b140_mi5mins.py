"""B140 過熱／恐慌（證交所 MI_5MINS）：照資料本身的日期存、補缺的日子、刪週末、重抓跟前一天一模一樣的
數字照 2026-12-01 實測（GitHub Actions）：成交 12,488,900、委買 27,513,948、委賣 15,912,321 → 45.39%、78.49%
python -m pytest tests/test_b140_mi5mins.py -q（不連網）"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import regime.db as rdb  # noqa: E402
import regime.fetcher as RF  # noqa: E402
import regime.router as rr  # noqa: E402

FIELDS = ["時間", "累積委託買進筆數", "累積委託買進數量", "累積委託賣出筆數", "累積委託賣出數量", "累積成交筆數", "累積成交數量", "累積成交金額"]


def mi5(d, buy, sell, vol):
    return {"stat": "OK", "date": d, "fields": FIELDS,
            "data": [["09:00:00", "1", "1", "1", "1", "0", "0", "0"], ["13:30:00", "1", f"{buy:,}", "1", f"{sell:,}", "1", f"{vol:,}", "1"]]}


DEC1 = mi5("20261201", 27_513_948, 15_912_321, 12_488_900)
NOV30 = mi5("20261130", 26_000_000, 15_157_000, 12_033_000)


def _db(tmp_path, monkeypatch, rows=()):
    monkeypatch.setattr(rdb, "DB_PATH", tmp_path / "regime.db")
    with rdb.db() as c:
        c.executescript(rdb.SCHEMA)
        c.executemany("INSERT INTO market_daily (date, series, value) VALUES (?,?,?)", rows)


def _vals(series):
    with rdb.db() as c:
        return {r[0]: r[1] for r in c.execute("SELECT date, value FROM market_daily WHERE series=? ORDER BY date", (series,))}


def test_parse_real_numbers():
    assert RF.parse_mi5mins(DEC1) == ("2026-12-01", 0.4539, 0.7849)          # 網站顯示 45.4%、78.5%，對
    assert RF.parse_mi5mins({"stat": "很抱歉，沒有符合條件的資料!"}) is None   # 假日
    bad = dict(DEC1, fields=["時間", "a", "b", "c", "d", "e", "f", "g"])
    assert RF.parse_mi5mins(bad) is None                                       # 欄位變了就不收


def test_saved_under_data_date_not_today(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    RF.fetch_mi5mins(date(2026, 12, 1), get=lambda p: DEC1)
    assert _vals("OVERHEATING_INDEX") == {"2026-12-01": 0.4539}


def test_fill_fixes_history_and_arrow(tmp_path, monkeypatch):
    # 線上 12/01 實際的狀況：11/27、11/30 沒有，11/07（週六）有一筆，10/23 跟 10/22 一模一樣
    _db(tmp_path, monkeypatch, [
        ("2026-11-26", "OVERHEATING_INDEX", 0.4418), ("2026-11-26", "PANIC_INDEX", 0.799),
        ("2026-11-28", "OVERHEATING_INDEX", 0.4418), ("2026-11-28", "PANIC_INDEX", 0.799),     # 週六、標錯日期
        ("2026-12-01", "OVERHEATING_INDEX", 0.4539), ("2026-12-01", "PANIC_INDEX", 0.7849)])
    data = {"20261127": mi5("20261127", 22_843_785, 11_905_926, 8_575_783), "20261130": NOV30, "20261201": DEC1}
    calls = []

    def get(p):
        calls.append(p.get("date"))
        return data.get(p.get("date"), {"stat": "很抱歉，沒有符合條件的資料!"})

    r = RF.fill_mi5mins(days=6, today=date(2026, 12, 1), get=get, pause=0)
    assert r["deleted"] == 2 and sorted(calls) == ["20261125", "20261127", "20261130"] and r["fetched"] == 2
    oh = _vals("OVERHEATING_INDEX")
    assert "2026-11-28" not in oh and oh["2026-11-30"] == round(12_033_000 / 26_000_000, 4)
    d = rr._get_overheating_today()
    assert d["overheating_date"] == "2026-12-01" and d["overheating_prev"] == oh["2026-11-30"]   # 箭頭跟 11/30 比，不是 11/26


def test_fill_refetches_copied_day(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch, [("2026-11-30", "OVERHEATING_INDEX", 0.4539), ("2026-11-30", "PANIC_INDEX", 0.7849),
                                ("2026-12-01", "OVERHEATING_INDEX", 0.4539), ("2026-12-01", "PANIC_INDEX", 0.7849)])   # 12/01 開盤前抓到 11/30 的
    calls = []
    r = RF.fill_mi5mins(days=1, today=date(2026, 12, 1), get=lambda p: calls.append(p["date"]) or DEC1, pause=0)
    assert calls == ["20261201"] and r["fetched"] == 1
