"""B253 用戶 12/27「記錄下來……當沖為主 一天不留倉」：台指期晚上單（不留倉）、恐慌單，只記錄、不當進場單
python -m pytest tests/test_b253_futlog.py -q（不連網）"""
import json
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from wave import bigday as B, data as D, futdata as FD, futlog as F, router as R

ROOT = Path(__file__).resolve().parent.parent
at = lambda d, h, m=0: datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=D.TW, hour=h, minute=m)   # noqa: E731
bar = lambda t, o, h, l, c: (t, o, h, l, c, 1)                                                   # noqa: E731


@pytest.fixture(autouse=True)
def _db(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "DB_PATH", tmp_path / "w.db")
    D.init_db()
    F.init()
    F._cache.update(t=0.0, data=None)


def _days(start, n):
    out, d = [], datetime.strptime(start, "%Y-%m-%d")
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.strftime("%Y-%m-%d"))
        d += timedelta(days=1)
    return out


def _world(last="2027-01-07", n=30, px=40000, rng=.04, con=None):
    """n 個交易日（最後一天＝last），日資料平盤、一天份＝rng；回日期"""
    ds = [d for d in _days("2026-11-02", 80) if d <= last][-n:]
    rows = []
    for i, d in enumerate(ds):
        c = con(d) if con else B.near(d, ds[:i])
        rows += [{"date": d, "sess": s, "contract": c, "o": px, "h": px * (1 + rng / 2), "l": px * (1 - rng / 2), "c": px, "v": 1, "oi": None, "ref_close": px if s == "night" else None} for s in ("night", "day")]
    FD.save_fut_daily(pd.DataFrame(rows), "FINMIND")
    return ds


def _night(d, path=None, px=40000, n=168):
    return [bar(F._at(d, 15) + i * 300, *((px, px + 10, px - 10, px) if not path or i >= len(path) else path[i])) for i in range(n)]


def _day(d, px=40000, path=None):
    return [bar(F._at(d, 8, 45) + i * 300, *((px, px + 10, px - 10, px) if not path or i >= len(path) else path[i])) for i in range(60)]


def _fear(ds, hot):
    """分數資料：平常都一樣，hot 那天期貨便宜很多、賣權貴"""
    old = [(datetime.strptime(ds[0], "%Y-%m-%d") - timedelta(days=700 - i)).strftime("%Y-%m-%d") for i in range(690)]
    with D.db() as c:
        for i, d in enumerate(old + list(ds)):
            w = (i * 37 % 101) / 101
            c.execute("INSERT OR REPLACE INTO fear_in VALUES(?,?,?,?,?,?)", (d, 40000 * (.97 if d in hot else 1 + w / 1000), 40000, 0, .5 if d in hot else .2 + w / 100, 2 if d in hot else 1 + w / 10))


def _put(*bars):
    FD.save_bars5("TX", [b for q in bars for b in q], "CNYES", 9e10)


def rec(kind, d):
    return (F._rows("SELECT * FROM futlog_rec WHERE kind=? AND date=?", (kind, d)) or [None])[0]


def test_goal_is_200_to_500_points():
    p = lambda a: round(F.goal(a / F.NOW) * F.NOW)                                                # noqa: E731
    assert [p(v) for v in (100, 400, 600, 1000, 1690)] == [200, 200, 300, 500, 500]


def test_walk_is_conservative():
    q = [bar(0, 100, 102, 97, 100)]
    assert F.walk(q, 100., .01, .02, False)[:2] == (98., 1)                                       # 同一根兩邊都碰到算停損
    assert F.walk([bar(0, 100, 100, 100, 100), bar(300, 97, 97, 96, 97)], 100., .01, .02, False) == (97, 1, 300)
    assert F.walk([bar(0, 100, 101.5, 99, 101)], 100., .01, .02, False)[:2] == (101., 2)
    flat = [bar(i * 300, 100, 100.5, 99.5, 100.2) for i in range(5)]
    assert F.walk(flat, 100., .01, .02, False) is None and F.walk(flat, 100., .01, .02, True) == (100.2, 0, 1200)


def test_night_recorded_live_and_never_held_past_5am():
    """15:01 記進場（那根還沒收完）→ 重跑不變 → 05:10 一定出場"""
    ds = _world()
    d = "2027-01-07"                                                                              # 星期四
    _put(_day(ds[-2]), _day(d))
    q = _night(d)
    assert F.lock(at(d, 15, 1), q[:1]) >= 1
    r = rec("night", d)
    assert r["side"] == 1 and r["e"] == 40000 and r["x"] is None and r["end_ts"] == F._at("2027-01-08", 5)
    k = F.block(at(d, 15, 2))
    assert k["night"]["now"]["date"] == d and k["night"]["rec"]["n"] == 0 and k["night"]["now"]["target"] == round(40000 * (1 + F.HI))
    _put(q[:-1] + [bar(q[-1][0], 40000, 40100, 40000, 40080)])
    F.lock(at("2027-01-08", 5, 10))
    r2 = rec("night", d)
    assert (r2["e"], r2["atr"], r2["created"]) == (r["e"], r["atr"], r["created"])
    assert r2["why"] == 0 and r2["x"] == 40080 and r2["xt"] == F._at("2027-01-08", 4, 55) and r2["r"] == pytest.approx(80 / 40000 - F.COST)
    k = F.block(at("2027-01-08", 6))
    assert k["night"]["now"] is None and k["night"]["last"]["pts"] == 72 and k["night"]["rec"] == {"n": 1, "win": 1.0, "pts": 72, "sum": 72} and not k["night"]["last"]["late"]
    assert k["night"]["next"]["date"] == "2027-01-11"                                             # 星期五不做，跳到星期一


def test_no_friday_and_no_quiet_nights():
    ds = _world("2027-01-08")
    _put(*(_day(x) + _night(x) for x in ds[-6:]))
    F.lock(at("2027-01-09", 6))
    got = {r["date"]: r["side"] for r in F._rows("SELECT * FROM futlog_rec WHERE kind='night'")}
    assert "2027-01-08" not in got and "2027-01-01" not in got and got["2027-01-07"] == 1
    with D.db() as c:
        c.execute("DELETE FROM futlog_rec")
    _world("2027-01-08", rng=.02)                                                                 # 一天份 766 點
    F.lock(at("2027-01-09", 6))
    r = rec("night", "2027-01-07")
    assert r["side"] == 0 and r["note"] == "波動太小" and not F.block(at("2027-01-09", 6))["night"]["next"]["go"]


def test_missing_days_are_not_guessed():
    ds = _world()
    with D.db() as c:
        c.execute("DELETE FROM fut_daily WHERE date BETWEEN ? AND ?", (ds[-13], ds[-5]))
    _put(_day(ds[-1]), _night(ds[-1]))
    F.lock(at("2027-01-08", 6))
    assert rec("night", ds[-1]) is None


def test_fear_order_waits_for_score_then_holds_three_days():
    ds = _world("2027-01-08")
    a, b, c3 = "2027-01-05", "2027-01-06", "2027-01-07"
    p = ds[ds.index(a) - 1]
    _put(_day(ds[ds.index(p) - 1]), _day(p))
    with D.db() as c:
        c.execute("DELETE FROM fut_daily WHERE date>=?", (a,))
    F.lock(at(a, 8, 46), _day(a)[:1])
    assert rec("fear", a) is None                                                                 # 前一天的分數還沒到：先不判斷
    _fear(ds[:ds.index(b) + 1], (p, a))
    F.lock(at(a, 8, 52), _day(a)[:2])
    r = rec("fear", a)
    assert r["side"] == 1 and r["score"] > .8 and r["sl"] == pytest.approx(r["atr"]) and r["tp"] == pytest.approx(F.HI)
    _put(_day(a), _night(a), _day(b), _night(b))
    F.lock(at(b, 8, 46))
    assert rec("fear", b)["side"] == 0 and rec("fear", b)["note"] == "抱著上一筆"
    assert rec("fear", a)["x"] is None and F.block(at(b, 9))["fear"]["now"]["date"] == a
    _put(_day(c3, path=[(40000, 40010, 39990, 40000)] * 59 + [(40000, 40060, 39990, 40050)]))
    F.lock(at(c3, 13, 50))
    r = rec("fear", a)
    assert r["why"] == 0 and r["x"] == 40050 and r["xt"] == F._at(c3, 13, 40) and r["r"] == pytest.approx(50 / 40000 - F.COST)


def test_fear_order_across_settlement_is_not_fooled_by_new_month():
    """1/20 結算，新月份便宜 1,000 點：不能算成跌 1,000 點；新月份的價還沒到就先不判定"""
    ds = _world("2027-01-21", con=lambda d: "202701" if d <= "2027-01-20" else "202702")
    a, s, z = "2027-01-19", "2027-01-20", "2027-01-21"
    p = "2027-01-18"
    _fear(ds, (p,))
    with D.db() as c:
        c.execute("DELETE FROM fut_daily WHERE date=?", (z,))
    _put(_day(p), _day(a), _night(a), _day(s)[:57], _night(s, px=39000), _day(z, px=39000))
    F.lock(at(z, 9))
    assert rec("fear", a)["side"] == 1 and rec("fear", a)["x"] is None
    row = {"o": 39000, "h": 39010, "l": 38990, "c": 39000, "v": 1, "oi": None, "contract": "202702", "date": z}
    FD.save_fut_daily(pd.DataFrame([{**row, "sess": "night", "ref_close": 39000}, {**row, "sess": "day", "ref_close": None}]), "FINMIND")
    F.lock(at(z, 16, 40))
    r = rec("fear", a)
    assert r["why"] == 0 and r["x"] == pytest.approx(39000) and r["r"] == pytest.approx(-2 * F.COST)


def test_roll_uses_1330_bars_when_already_new_month():
    days = [{"date": d, "c": 39000, "con": "", "ref": None} for d in ("2027-01-19", "2027-01-20", "2027-01-21")]
    q = _day("2027-01-20", path=[(40000, 40010, 39990, 40000)] * 57 + [(39000, 39010, 38990, 39000)] * 3)
    assert F.roll_factor(days, 1, q) == pytest.approx(.975)
    assert F.roll_factor(days, 1, q[:57]) is None


def _opt(day, oi=1000):
    """造一天選擇權（三個到期別，賣權未平倉是買權兩倍）"""
    rows = []
    for con in ("202701", "202702", "202612W4"):
        for k in range(36000, 44200, 200):
            for cp in ("call", "put"):
                v = max((40000 - k) * (1 if cp == "call" else -1), 0) + 900 * 2.718 ** (-((k - 40000) / 2300) ** 2)
                rows.append({"date": day, "contract_date": con, "strike_price": k, "call_put": cp, "close": v, "settlement_price": v, "volume": 1, "open_interest": oi * (2 if cp == "put" else 1), "trading_session": "position"})
    return pd.DataFrame(rows)


def test_option_numbers_and_daily_update():
    o = F.option_day(_opt("2026-12-28"), "2026-12-28")
    assert o["pcr"] == 2 and -1 < o["skew"] < 1
    assert F.option_day(_opt("2026-12-28", 0), "2026-12-28") is None and F.option_day(pd.DataFrame(), "2026-12-28") is None   # 未平倉還沒公布
    for d in ("2026-12-28", "2026-12-29"):
        FD.save_fut_daily(pd.DataFrame([{"date": d, "sess": "day", "contract": "202701", "o": 1, "h": 1, "l": 1, "c": 38000, "v": 1, "oi": None, "ref_close": None}]), "FINMIND")
    with D.db() as c:
        c.execute("INSERT INTO idx_daily(sym,date,c) VALUES('TWII','2026-12-28',38100)")
    asked = []
    get = lambda ds, d, **k: asked.append(d) or _opt(d)                                          # noqa: E731
    assert F.update_inputs(at("2026-12-29", 16, 30), get) == 1 and asked == ["2026-12-28"]        # 加權還沒有 12/29 → 等
    n = F._rows("SELECT COUNT(*) n FROM fear_in")[0]["n"]
    assert n == 561 and F.update_inputs(at("2026-12-29", 16, 31), get) == 0
    s = F.scores(F._rows("SELECT * FROM fear_in ORDER BY date"))
    assert s["2026-12-24"] == pytest.approx(.097, abs=.002) and s["2026-12-23"] == pytest.approx(.245, abs=.002) and s["2026-12-16"] is None   # 跟研究一樣；結算日不算


def test_wiring(monkeypatch):
    html, js, srv = ((ROOT / f).read_text(encoding="utf-8") for f in ("regime-frontend/index.html", "regime-frontend/wave.js", "server.py"))
    assert 'data-row="futlog"' in html and html.index('data-row="futlog"') < html.index('data-row="bigday"')
    assert "不留倉" in js and "要抱過夜" in js and '_wave_job("futlog")' in srv
    got = []
    monkeypatch.setattr(F, "tick", lambda *a, **k: got.append(k))
    monkeypatch.setattr(D, "tw_now", lambda: at("2026-12-28", 15, 1))
    R.scheduled("futlog")
    monkeypatch.setattr(D, "tw_now", lambda: at("2026-12-27", 15, 1))
    R.scheduled("futlog")
    assert got == [{"inputs": False}]
    s = F.stats()
    assert s["night"]["n"] == 313 and s["fear"]["yr"]["2026"] < 0 and s["night"]["judge"] == 200
    assert F.block()["ok"] is False and json.dumps(F.block(), ensure_ascii=False)
