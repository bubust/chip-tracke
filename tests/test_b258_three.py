"""B258 用戶 12/27「放，但是讓團隊繼續研究及開發」：緊張的晚上做多、小三重底做多、長下影隔天做空（只記錄）
python -m pytest tests/test_b258_three.py -q（不連網）"""
import json
import math
import random
from pathlib import Path

import pytest

from test_b253_futlog import _day, _db, _night, _put, _world, at, bar, rec   # noqa: F401
from wave import bigday as B, data as D, futdata as FD, futlog as F, futlog3 as T, router as R

ROOT = Path(__file__).resolve().parent.parent
D0, NX = "2027-01-07", "2027-01-08"                                                              # 星期四、五


def _us(rows, ok="2027-01-07 08:20"):
    """rows＝[(日期, 標普, VIX)]"""
    D.save_idx("GSPC", [(d, None, None, None, s, None) for d, s, _ in rows], "T")
    D.save_idx("VIX", [(d, None, None, None, v, None) for d, _, v in rows], "T")
    with D.db() as c:
        for s in ("GSPC", "VIX"):
            c.execute("INSERT OR REPLACE INTO src_status(src,last_ok,fails,last_err,last_try) VALUES(?,?,0,'',?)", (f"yahoo_{s}", ok, ok))


US = [("2026-12-29", 6000, 15), ("2026-12-30", 6000, 15), ("2026-12-31", 6000, 16), ("2027-01-04", 6000, 17), ("2027-01-05", 5990, 18)]


def test_stops_follow_volatility():
    p = lambda a: tuple(round(v * F.NOW) for v in T.stops(a / F.NOW))                             # noqa: E731
    assert [p(v) for v in (150, 600, 1666, 3000)] == [(200, 100), (200, 300), (416, 833), (500, 1000)]


def test_tense_needs_both_vix_and_index_below_five_day():
    _us(US + [("2027-01-06", 5900, 20)])
    u = T.us_state(D0)
    assert u["go"] and u["ready"] and u["date"] == "2027-01-06"
    _us([("2027-01-06", 5900, 19.9)])
    assert not T.us_state(D0)["go"]
    _us([("2027-01-06", 6100, 30)])
    assert not T.us_state(D0)["go"]


def test_us_close_of_the_same_date_is_never_used():
    """台灣 1/7 下午，美國 1/7 還沒開盤：就算資料庫裡有也不能用"""
    _us(US + [("2027-01-06", 6100, 15), ("2027-01-07", 5000, 60)])
    assert T.us_state(D0)["date"] == "2027-01-06" and not T.us_state(D0)["go"]


def test_us_holiday_versus_missing_data():
    _us(US, ok="2027-01-06 21:40")                                                                # 1/6 那天的收盤還沒抓到
    assert not T.us_state(D0)["ready"]
    _us(US, ok="2027-01-07 08:20")                                                                # 早上抓過，真的沒有 → 美國休市
    assert T.us_state(D0)["ready"] and T.us_state(D0)["date"] == "2027-01-05"
    D.save_idx("GSPC", [("2027-01-06", None, None, None, 5900, None)], "T")                       # 只到了一半
    assert T.us_state(D0) is None


def test_tense_enters_at_1505_and_is_out_by_5am():
    ds = _world()
    _us(US + [("2027-01-06", 5900, 25)])
    _put(_day(ds[-2]), _day(D0))
    q = _night(D0, path=[(40000, 40010, 39990, 40000), (40010, 40020, 40000, 40010)], px=40010)
    T.lock(at(D0, 15, 1), q[:1])
    assert rec("tense", D0) is None                                                               # 15:05 那根還沒開
    assert T.lock(at(D0, 15, 7), q[:2]) >= 1
    r = rec("tense", D0)
    assert (r["side"], r["e"], r["score"], r["x"]) == (1, 40010, 25, None) and r["t0"] == F._at(D0, 15, 5) and r["end_ts"] == F._at(NX, 5)
    k = F.block(at(D0, 15, 8))["tense"]
    assert k["now"]["at"] == "15:05" and not k["now"]["late"] and k["rec"]["n"] == 0 and k["next"]["date"] == "2027-01-11"
    _put(q[:-1] + [bar(q[-1][0], 40010, 40110, 40000, 40100)])
    T.lock(at(NX, 5, 10))
    r2 = rec("tense", D0)
    assert (r2["e"], r2["created"]) == (r["e"], r["created"]) and r2["why"] == 0 and r2["x"] == 40100 and r2["r"] == pytest.approx(90 / 40010 - F.COST)
    assert F.block(at(NX, 6))["tense"]["rec"]["n"] == 1


def test_tense_waits_until_us_data_is_there(monkeypatch):
    ds = _world()
    _us(US, ok="2027-01-06 21:40")
    _put(_day(ds[-2]), _day(D0))
    asked = []
    monkeypatch.setattr(D, "fetch_yahoo", lambda s, p, get=None: asked.append(s) or (_ for _ in ()).throw(RuntimeError("斷線")))
    T.lock(at(D0, 15, 7), _night(D0)[:2])
    assert rec("tense", D0) is None and asked == ["GSPC", "VIX"]                                  # 抓不到就先不記，不能用舊的猜
    monkeypatch.setattr(D, "fetch_yahoo", lambda s, p, get=None: [("2027-01-06", None, None, None, 5900. if s == "GSPC" else 22., None)])
    T.lock(at(D0, 15, 12), _night(D0)[:3])
    assert rec("tense", D0)["side"] == 1


def test_old_nights_are_filled_in_when_vix_arrives_later():
    """剛上線時 VIX 歷史還沒抓完：別的先記，VIX 到了再把以前的補算進來"""
    ds = _world()
    _put(*(_day(x) + _night(x) for x in ds[-28:]))
    T.lock(at(NX, 6))
    assert rec("tense", D0) is None and rec("triple", D0) is not None
    _us([((B.date.fromisoformat("2026-10-01") + B.timedelta(days=i)).isoformat(), 6000, 15) for i in range(98)])
    T.lock(at(NX, 6, 10))
    got = [r["date"] for r in F._rows("SELECT date FROM futlog_rec WHERE kind='tense' ORDER BY date")]
    assert len(got) >= 9 and got[-1] == D0


def test_tense_skips_friday():
    ds = _world(NX)
    _us(US + [("2027-01-06", 5900, 25), ("2027-01-07", 5800, 30)], ok="2027-01-08 08:20")
    _put(*(_day(x) + _night(x) for x in ds[-4:]))
    T.lock(at("2027-01-09", 6))
    assert rec("tense", NX) is None and rec("tense", D0)["side"] == 1


W3 = [40000, 40300, 39900, 40280, 39910, 40290, 39905]                                           # 高、低、高、低、高、低：三個低點差不多


def _zigzag(pts, step=4):
    out = []
    for a, b in zip(pts, pts[1:]):
        out += [(a + (b - a) * i / step, a + (b - a) * (i + 1) / step) for i in range(step)]
    return [(o, max(o, c) + 1, min(o, c) - 1, c) for o, c in out]


def test_triple_bottom_buys_the_first_close_above_the_last_high():
    ds = _world()                                                                                 # 一天份 4%＝1,600 點，轉折要回頭 160 點
    _put(*(_day(x) for x in ds[-6:]), *(_night(x) for x in ds[-6:-1]))
    up = _zigzag(W3 + [40350]) + [(40350, 40360, 40340, 40350)]
    q = _night(D0, path=up, px=40350)
    n = next(i for i, b in enumerate(up) if i > 20 and b[3] > 40291)                              # 第一次收盤站上前一個高點（含影線 40,291）
    _put(q[:n])
    T.lock(at(D0, 18), q[:n + 1])
    assert rec("triple", D0) is None                                                              # 那根還沒收完
    _put(q[:n + 1])
    T.lock(at(D0, 18), q[:n + 2])
    r = rec("triple", D0)
    assert r["side"] == 1 and r["t0"] == q[n + 1][0] and r["e"] == q[n + 1][1]
    _put(q)
    T.lock(at(NX, 5, 10))
    r = rec("triple", D0)
    assert r["why"] == 0 and r["xt"] == F._at(NX, 4, 55)


def test_uneven_lows_are_not_a_triple_bottom():
    ds = _world()
    _put(*(_day(x) for x in ds[-6:]), *(_night(x) for x in ds[-6:-1]))
    q = _night(D0, path=_zigzag([40000, 40300, 39900, 40280, 39700, 40290, 39905, 40350]), px=40350)
    _put(q)
    T.lock(at(NX, 5, 10))
    assert rec("triple", D0)["side"] == 0 and rec("triple", D0)["note"] == "沒有出現"
    assert T.is_triple((99., 110, 100, 111, 101)) and not T.is_triple((99., 110, 100, 111, math.nan)) and not T.is_triple((99., 110, 100, 116, 101))


def test_legs_never_change_after_the_fact():
    """每一根收完當時知道的，跟後面有沒有更多 K 棒無關"""
    random.seed(3)
    px, q = 40000., []
    for i in range(1500):
        o = px
        px += random.gauss(0, 40)
        q.append(bar(i * 300, o, max(o, px) + 10, min(o, px) - 10, px))
    th = [.004] * len(q)
    a = T.legs(q, th)
    assert repr(a[:700]) == repr(T.legs(q[:700], th[:700])) and len({x[2] for x in a}) > 20
    for (d, p, leg), (d2, p2, leg2) in zip(a, a[1:]):
        assert (d2 != d) == (leg2 != leg)


def test_long_shadow_definition():
    q = lambda o, h, l, c: [bar(0, o, h, l, (o + c) / 2), bar(300, (o + c) / 2, h, l, c)]          # noqa: E731
    assert T.long_shadow(q(100, 101, 90, 99))[0]
    assert not T.long_shadow(q(100, 115, 90, 99))[0]                                              # 上影更長：不到一半
    assert not T.long_shadow(q(100, 101, 90, 95))[0]                                              # 收太低：不到實體兩倍
    assert T.long_shadow(q(100, 100, 100, 100)) == (False, 0.)


def test_shadow_shorts_next_morning_and_settles_the_same_day():
    ds = _world(NX)
    with D.db() as c:
        c.execute("DELETE FROM fut_daily WHERE date=?", (NX,))
    _put(*(_day(x) for x in ds[-6:-1]), *(_night(x) for x in ds[-6:-2]))
    dip = _night(D0, path=[(40000, 40010, 39990, 40000)] * 50 + [(40000, 40000, 39300, 39400)] + [(39400, 40000, 39400, 40000)])
    _put(dip)
    k = F.block(at(NX, 6))                                                                        # 還沒有任何記錄
    T.lock(at(NX, 6))
    k = F.block(at(NX, 6))["shadow"]["next"]
    assert k["go"] is True and k["date"] == NX
    g = _day(NX, path=[(40000, 40010, 39990, 40000)] * 58 + [(40000, 40010, 39890, 39900)])
    T.lock(at(NX, 8, 47), g[:1])
    assert rec("shadow", NX) is None                                                              # 08:50 那根還沒開
    T.lock(at(NX, 8, 52), g[:2])
    r = rec("shadow", NX)
    assert r["side"] == -1 and r["t0"] == F._at(NX, 8, 50) and r["end_ts"] == F._at(NX, 13, 40)
    b = F.block(at(NX, 9))["shadow"]
    assert b["now"]["side"] == -1 and b["now"]["stop"] > r["e"] > b["now"]["target"]
    _put(g)
    T.lock(at(NX, 13, 50))
    r = rec("shadow", NX)
    assert r["why"] == 0 and r["x"] == 39900 and r["r"] == pytest.approx(100 / 40000 - F.COST)
    assert F.block(at(NX, 14))["shadow"]["next"]["go"] is None


def test_shadow_waits_for_a_complete_night():
    ds = _world(NX)
    _put(*(_day(x) for x in ds[-6:]), *(_night(x) for x in ds[-6:-2]), _night(D0)[:100])
    T.lock(at(NX, 14))
    assert rec("shadow", NX) is None and rec("shadow", D0) is not None


def test_official_close_replaces_the_last_intraday_bar():
    days = [{"date": D0, "c": 40080, "con": "202701", "ref": None}]
    q = _day(D0)
    out = T.true_close(q, [b[0] for b in q], days)
    assert out[-1][2:5] == (40080, 39990, 40080) and out[:-1] == q[:-1]
    assert T.true_close(q, [b[0] for b in q], [{**days[0], "con": ""}]) == q                       # 還沒有期交所的數字


def test_old_records_and_new_ones_do_not_mix():
    ds = _world()
    _us(US + [("2027-01-06", 5900, 25)])
    _put(*(_day(x) + _night(x) for x in ds[-8:]))
    F.lock(at(NX, 5, 10)); F.lock_move(at(NX, 5, 10)); T.lock(at(NX, 5, 10))                       # noqa: E702
    n = {r["kind"]: r["n"] for r in F._rows("SELECT kind,COUNT(*) n FROM futlog_rec GROUP BY kind")}
    assert set(T.KINDS) <= set(n) and n["night"] >= 5
    assert T.lock(at(NX, 5, 15)) == 0 and {r["kind"]: r["n"] for r in F._rows("SELECT kind,COUNT(*) n FROM futlog_rec GROUP BY kind")} == n
    assert json.dumps(F.block(at(NX, 6)), ensure_ascii=False)


def test_a_failure_in_new_rules_does_not_stop_the_old_ones(monkeypatch):
    ds = _world()
    _put(*(_day(x) + _night(x) for x in ds[-4:]))
    with D.db() as c:
        c.execute("INSERT INTO fear_in VALUES('2027-01-06',1,1,0,0,1)")
    monkeypatch.setattr(T, "lock", lambda *a, **k: 1 / 0)
    F.tick(at(NX, 6))
    assert rec("night", D0)["side"] == 1


def test_wiring(monkeypatch):
    srv, js = ((ROOT / f).read_text(encoding="utf-8") for f in ("server.py", "regime-frontend/wave.js"))
    assert "(8, 57)" in srv and "(15, 12)" in srv and "(21, 10)" in srv
    assert all(f"{k}: [" in js for k in T.KINDS) and "只記錄，不是進場單" in js and D.SYMS["VIX"] == "^VIX"
    s = F.stats()
    assert [s[k]["judge"] for k in T.KINDS] == [50, 110, 60] and "11、12 月" in s["tense"]["note"] and s["shadow"]["yr"]["2025"] < 0
    got = []
    monkeypatch.setattr(F, "tick", lambda *a, **k: got.append(1))
    monkeypatch.setattr(FD, "live_bars", lambda s: [])
    monkeypatch.setattr(FD, "in_session", lambda s, now=None: True)
    R.scheduled("night_save")
    assert got == [1]
