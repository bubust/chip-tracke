"""B239 櫃買指數改抓櫃買中心官方＋兩檔對比可以選加權／櫃買（不連網）"""
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from wave import data as D  # noqa: E402

INX = {"tables": [{"data": [["2026/12/01", "305.59", "321.41", "305.59", "317.46", "14.37"], ["2026/12/02", "320.28", "329.05", "307.84", "310.92", "-6.54"], ["壞", "x"]]}]}
AMT = {"tables": [{"data": [["115/12/01", "848,673", "186,850,043", "785,490", 317.46, 14.37]]}]}
HTML = (ROOT / "dashboard.html").read_text(encoding="utf-8")


class R:
    def __init__(self, j):
        self.j = j

    def json(self):
        return self.j


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "DB_PATH", tmp_path / "w.db")
    D.init_db()


def test_parse_tpex():
    rows = D.parse_tpex_hist(INX, D.parse_tpex_amt(AMT))
    assert rows == [("2026-12-01", 305.59, 321.41, 305.59, 317.46, 186850043000.0), ("2026-12-02", 320.28, 329.05, 307.84, 310.92, None)]
    assert D.parse_tpex_hist({}) == [] and D.parse_tpex_amt({"tables": []}) == {}


def test_tpex_month_drops_other_month_and_survives_no_amount():
    def get(url, p):
        if "tradingIndex" in url:
            raise RuntimeError("擋")
        return R(INX)
    assert [r[0] for r in D.fetch_tpex_month(date(2026, 12, 1), get)] == ["2026-12-01", "2026-12-02"]
    assert D.fetch_tpex_month(date(2026, 11, 1), get) == []                 # 官方回錯月份 → 不收


def test_index_bars(db):
    D.save_idx("TWOII", D.parse_tpex_hist(INX, D.parse_tpex_amt(AMT)), "TPEX")
    live = {"date": "2026-12-03", "o": 311, "h": 325, "l": 311, "c": 324.9}
    b = D.index_bars("TWOII", "1d", live)
    assert [x["date"] for x in b] == ["20261201", "20261202", "20261203"] and b[0]["volume"] == 1869 and b[-1]["close"] == 324.9
    assert len(D.index_bars("TWOII", "1d", {**live, "date": "2026-12-02"})) == 2          # 官方已經有那天 → 不重複
    w = D.index_bars("TWOII", "1wk", live)
    assert len(w) == 1 and (w[0]["open"], w[0]["high"], w[0]["low"], w[0]["close"]) == (305.59, 329.05, 305.59, 324.9) and w[0]["date"] == "20261206"
    y = D.index_bars("TWII", "1wk", None, rows=[("2026-12-21", 1, 3, 1, 2, 9), ("2026-12-22", 2, 5, 2, 4, 9), ("2026-12-23", None, None, None, 4, 9)])
    assert [(x["date"], x["high"], x["volume"]) for x in y] == [("20261227", 5, 0)]            # Yahoo 備援：週的日期跟個股一樣是週日；成交金額沒有就 0
    assert D.index_bars("TWII") == [] and D.last_date("TWOII") == "2026-12-02"


def test_update_indices_uses_official_for_twoii(db, monkeypatch):
    asked, got = [], []
    monkeypatch.setattr(D, "fetch_yahoo", lambda s, p: asked.append(s) or [])
    monkeypatch.setattr(D, "update_twse_official", lambda m: got.append("twse"))
    monkeypatch.setattr(D, "update_tpex_official", lambda m: got.append("tpex"))
    monkeypatch.setattr(D.time, "sleep", lambda s: None)
    D.update_indices()
    assert "TWOII" not in asked and "TWII" in asked and got == ["twse", "tpex"]


def test_endpoint(monkeypatch):
    from fastapi.testclient import TestClient
    import server
    monkeypatch.setattr(server, "_index_official", lambda k, i: [{"date": "20261201", "close": 1}] if i == "1d" else [])
    c = TestClient(server.app)
    assert c.get("/api/index/otc/ohlcv?interval=1d").json()[0]["date"] == "20261201"
    r = c.get("/api/index/otc/ohlcv?interval=5m")
    assert r.status_code == 404 and "只有日、週、月" in r.json()["detail"]


def test_compare_ui():
    assert "cmpIdx('TWII')" in HTML and "cmpIdx('TWOII')" in HTML and "h.type === 'tpex' ? 'TWOII' : 'TWII'" in HTML
