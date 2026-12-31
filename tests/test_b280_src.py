"""B280 資料來源警告：停用的、收盤後沒再試的不亮；盤中真的壞掉要亮，而且寫白話；證交所、永豐都斷 → 鉅亨"""
import time
from datetime import datetime

import sj_client as SJ
from wave import data as D, futdata as FD


def _db(monkeypatch, tmp_path):
    monkeypatch.setattr(D, "DB_PATH", tmp_path / "wave.db")
    D.init_db()


def _row(src, fails, last_try):
    with D.db() as c:
        c.execute("INSERT OR REPLACE INTO src_status(src,last_ok,fails,last_err,last_try) VALUES(?,?,?,?,?)", (src, "2026-12-30 10:26", fails, "x", last_try))


def test_old_failures_do_not_warn(monkeypatch, tmp_path):
    _db(monkeypatch, tmp_path)
    _row("yahoo_TWOII", 59, "2026-12-24 18:25")
    _row("mis", 2, "2026-12-30 13:15")
    assert [p["src"] for p in D.problems(datetime(2026, 12, 30, 23, 30, tzinfo=D.TW))] == []         # 用戶截圖那時：兩個都不該亮
    D.init_db()
    assert "yahoo_TWOII" not in [s["src"] for s in D.status()]                                       # 重開機就清掉


def test_real_failures_still_warn(monkeypatch, tmp_path):
    _db(monkeypatch, tmp_path)
    _row("mis", 2, "2026-12-30 13:15")
    _row("cnyes_tx5", 1, "2026-12-30 13:15")
    _row("yahoo_GSPC", 3, "2026-12-29 21:40")
    _row("新來的", 4, "2026-12-30 13:00")
    ps = {p["src"]: p for p in D.problems(datetime(2026, 12, 30, 13, 20, tzinfo=D.TW))}
    assert set(ps) == {"mis", "yahoo_GSPC", "新來的"}                                                # 盤中連續兩次就亮；只失敗一次不亮
    assert ps["mis"]["name"] == "證交所加權即時報價" and ps["mis"]["spare"] and ps["yahoo_GSPC"]["name"].endswith("（Yahoo）") and ps["yahoo_GSPC"]["hit"] == "國外指數"


def test_every_marked_source_has_plain_name():
    import re
    from pathlib import Path
    root = Path(D.__file__).parent
    keys = {k for f in ("data.py", "futdata.py", "voldata.py") for k in re.findall(r'\bmark\("([a-z0-9_A-Z]+)"', (root / f).read_text(encoding="utf-8"))}
    keys |= {f"cnyes_{s}5" for s in ("tx", "twii")}
    assert keys - {"taiex_day"} <= set(D.SRC_INFO), keys - set(D.SRC_INFO)


def test_taiex_third_source_and_reason(monkeypatch, tmp_path):
    _db(monkeypatch, tmp_path)
    monkeypatch.setattr(D, "is_tw_session", lambda now=None: True)
    monkeypatch.setattr(D, "_mis_taiex", lambda: None)
    monkeypatch.setattr(SJ, "enabled", lambda: True)
    monkeypatch.setattr(SJ, "quote", lambda sym, api=None: None)
    monkeypatch.setattr(FD, "fetch_cnyes_quote", lambda sym, get=None: {"price": 39000.0, "ref": 38900.0, "open": 38950.0, "high": 39100.0, "low": 38800.0, "ts": int(time.time()) - 5})
    x = D.live_taiex()
    assert x["src"] == "鉅亨" and x["c"] == 39000.0 and x["y"] == 38900.0 and len(x["time"]) == 8
    s = {r["src"]: r for r in D.status()}["sj"]
    assert s["fails"] == 1 and "沒有報價" in s["last_err"]                                            # 備援沒接上要留下原因
    monkeypatch.setattr(FD, "fetch_cnyes_quote", lambda sym, get=None: {"price": 1.0, "ts": int(time.time()) - 900})
    assert D.live_taiex() is None                                                                     # 太舊的不用
    monkeypatch.setattr(D, "is_tw_session", lambda now=None: False)
    D.live_taiex()
    assert {r["src"]: r for r in D.status()}["sj"]["fails"] == 2                                      # 收盤後不再記失敗


def test_twii_and_otc_counted_apart(monkeypatch, tmp_path):
    _db(monkeypatch, tmp_path)

    class Boom:
        def __init__(self, *a, **k): raise RuntimeError("斷線")
    monkeypatch.setattr(D.httpx, "Client", Boom)
    D._mis_taiex(), D._mis_taiex("otc_o00.tw"), D._mis_taiex("otc_o00.tw")
    assert {r["src"]: r["fails"] for r in D.status()} == {"mis": 1, "mis_otc": 2}
