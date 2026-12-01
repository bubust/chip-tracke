"""B141 個股頁的借券增減欄：/api/stock/{id} 每天附上借券賣出餘額增減、餘額（張），只給看、不改訊號
python -m pytest tests/test_b141_sbl_detail.py -q（不連網）"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from wave import data as D  # noqa: E402


def test_attach(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "DB_PATH", tmp_path / "wave.db")
    D.init_db()
    with D.db() as c:
        c.executemany("INSERT INTO sbl_stock(date,sid,mkt,name,prev,sell,ret,adj,bal) VALUES (?,?,?,?,?,?,?,?,?)",
                      [("2026-11-13", "2409", "twse", "友達", 764_868_000, 0, 0, 0, 754_403_000),     # 11/16 那種大量還券：−10,465 張
                       ("2026-11-14", "2330", "twse", "台積電", 1, 0, 0, 0, 2)])
    assert D.sbl_by_stock("2409") == {"20261113": {"chg": -10_465_000, "bal": 754_403_000}}
    import server
    recs = [{"date": 20261112, "signal_title": "法人出貨", "whale_flow_lots": -100},
            {"date": 20261113, "signal_title": "法人出貨", "whale_flow_lots": -3522}]
    out = server.attach_sbl("2409", recs)
    assert out[0]["sbl_lots"] is None and out[0]["sbl_bal_lots"] is None          # 沒資料的那天
    assert out[1]["sbl_lots"] == -10_465 and out[1]["sbl_bal_lots"] == 754_403
    assert out[1]["signal_title"] == "法人出貨" and out[1]["whale_flow_lots"] == -3522   # 訊號、大戶流向不動
    assert "sbl_lots" not in recs[1]                                                 # 不改到原本的資料
    assert server.attach_sbl("9999", recs)[1]["sbl_lots"] is None
