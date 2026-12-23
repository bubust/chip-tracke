"""B225 觀察清單分兩組：長線關注（long）／隔日操作（next）。python -m pytest tests/test_b225_wl_group.py -q"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from fastapi.testclient import TestClient


def test_group_default_long_and_move(tmp_path, monkeypatch):
    import chip_tracker_v2 as ct
    monkeypatch.setattr(ct, "DB_PATH", tmp_path / "t.db")
    ct.init_db()
    c = ct.get_conn()
    c.execute("INSERT INTO watchlist (stock_id, name, added_at, note) VALUES ('2330','台積電','2026-12-01','')")
    c.execute("INSERT INTO watchlist (stock_id, name, added_at, note) VALUES ('2408','南亞科','2026-12-02','')")
    c.commit(); c.close()
    import server
    client = TestClient(server.app)
    # 舊資料沒設過分組 → 一律長線
    c = ct.get_conn()
    assert [r["grp"] for r in c.execute("SELECT grp FROM watchlist ORDER BY stock_id")] == ["long", "long"]
    c.close()
    r = client.post("/api/watchlist/2408/group", json={"grp": "next"})
    assert r.status_code == 200 and r.json()["grp"] == "next"
    c = ct.get_conn()
    got = {x["stock_id"]: x["grp"] for x in c.execute("SELECT stock_id, grp FROM watchlist")}
    c.close()
    assert got == {"2330": "long", "2408": "next"}
    # 亂填的值一律當長線；不在清單的股票 404
    assert client.post("/api/watchlist/2408/group", json={"grp": "x"}).json()["grp"] == "long"
    assert client.post("/api/watchlist/9999/group", json={"grp": "next"}).status_code == 404
    assert client.post("/api/watchlist/bad!/group", json={"grp": "next"}).status_code in (400, 404, 422)
