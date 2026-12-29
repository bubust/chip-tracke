"""B273 用戶 12/29「我預計是做兩張單……紀錄」：一張賺 200 點先走、一張守成本續抱（只記錄）
python -m pytest tests/test_b273_pair.py -q（不連網）"""
import json
import math
import random
from pathlib import Path

import pytest

from test_b253_futlog import _day, _db, _night, _put, _world, at, bar   # noqa: F401
from test_b258_three import US, _us, _zigzag
from wave import data as D, futlog as F, futlog3 as T, futpair as G

ROOT = Path(__file__).resolve().parent.parent
D0, NX = "2027-01-07", "2027-01-08"                                                              # 星期四、五
E, UP = 40000., 40000 * (1 + G.TP)


@pytest.fixture(autouse=True)
def _off(monkeypatch):
    def no(*a, **k):
        raise RuntimeError("測試不連網")
    monkeypatch.setattr(G, "fetch_nq", no)
    monkeypatch.setattr(G, "WARM", 0)


def got(d, ses="night", stop="k"):
    return (F._rows("SELECT * FROM futpair_rec WHERE date=? AND ses=? AND stop=?", (d, ses, stop)) or [None])[0]


def B(*ohlc):
    return [bar(i * 300, *v) for i, v in enumerate(ohlc)]


def run(bars, sig=None, side=1, sl=.005, closed=True):
    r = G.pair(bars, sig or [False] * len(bars), E, side, sl, closed)
    return r and (r.get("why1"), r.get("x1"), r.get("why2"), r.get("x2"))


def test_two_contracts_exit_rules():
    flat, hit = (E, E + 5, E - 5, E), (E, UP + 5, E, UP)
    assert run(B(flat, (E, UP + 5, E - 300, E))) == (1, E * .995, 1, E * .995)                     # 同一根兩邊都碰到：算停損
    assert run(B((E, E, 39700, 39750), flat)) == (1, 39800, 1, 39800) and run(B((39700, E, 39600, E)))[1] == 39700   # 跳空用開盤價
    assert run(B(flat, hit, (UP, UP, E - 1, E))) == (2, pytest.approx(UP), 3, E)                    # 第二張打平
    assert run(B(flat, (E, UP + 5, E - 5, E - 1))) == (2, pytest.approx(UP), 3, E)                  # 走的那根收盤就跌回成本
    up = B(flat, hit, (UP, UP + 90, UP, UP + 80), (UP + 70, UP + 90, UP + 60, UP + 65))
    assert run(up, [True, False, True, True]) == (2, pytest.approx(UP), 4, UP + 70)                 # 訊號要在第一張走了以後才看，下一根開盤出
    assert run(up) == (2, pytest.approx(UP), 0, UP + 65) and run(up, closed=False) == (2, pytest.approx(UP), None, None)
    assert run(B(flat, flat), closed=False) == {} and run(B(flat, flat)) == (0, E, 0, E)
    dn = 40000 * (1 - G.TP)
    assert run(B((E, E, dn - 5, dn), (dn, E + 1, dn, dn)), side=-1) == (2, pytest.approx(dn), 3, E)  # 做空反過來


def test_stop_uses_last_hour_low():
    q = B(*[(E, E + 10, E - 900, E)] * 3, *[(E, E + 150, E - 100, E)] * 12)
    p = lambda v: round(v * G.NOW)                                                                 # noqa: E731
    assert p(G.near_stop(q, E, 1)) == round(100 / E * G.NOW + 10) and p(G.near_stop(q, E, -1)) == round(150 / E * G.NOW + 10)
    assert p(G.near_stop(q[-12:-9] + q[:3], E, 1)) == 400 and p(G.near_stop(B((E, E, E, E)), E, 1)) == 50   # 夾 50～400 點


def test_swing_is_the_same_as_the_recorded_rules():
    random.seed(5)
    px, q = 40000., []
    for i in range(2500):
        o = px
        px += random.gauss(0, 40)
        q.append(bar(i * 300, o, max(o, px) + 10, min(o, px) - 10, px))
    th = [.004] * len(q)
    a, b = G.swing(q, th), T.legs(q, th)
    assert repr([(x[0], x[1], x[2], x[3]) for x in a]) == repr([(d, p[0], p[1], leg) for d, p, leg in b])
    assert repr(a[:900]) == repr(G.swing(q[:900], th[:900]))                                      # 後面的 K 棒不會改掉前面的
    assert not G.broke(a[0], 1., 1) and G.up_force(a[0]) == (False, False)                        # 還沒有轉折


def test_force_compares_the_last_two_legs():
    s = lambda d, p0, p1, x, a, b: (d, p0, p1, 10, 10 - b, x, 10 + a)                              # noqa: E731
    assert G.up_force(s(1, 100, 200, 220, 5, 10)) == (True, True) and G.up_force(s(1, 100, 200, 205, 20, 5)) == (False, False)
    assert G.up_force(s(-1, 200, 100, 150, 10, 10)) == (True, True) and G.up_force(s(-1, 200, 100, 150, 2, 10)) == (True, False)
    assert G.broke((1, 100, 200, 0, 0, 0, 0), 99, 1) and not G.broke((-1, 200, 100, 0, 0, 0, 0), 101, 1) and G.broke((-1, 200, 100, 0, 0, 0, 0), 201, -1)


def test_fake_breakdown_needs_a_closed_30_minute_bar():
    t0 = F._at(D0, 15)
    lo = lambda i, c: bar(t0 + i * 300, 39995, 40010, 39900 if i == 7 else 39990, c)               # noqa: E731
    q = [lo(i, 39950 if 6 <= i < 14 else 40005) for i in range(24)]                                # 第 2 根跌破收在下面、第 3 根站回
    assert G.fakes(q, 39980, t0) == [t0 + 17 * 300]
    assert G.fakes(q[:17], 39980, t0) == [] and G.fakes(q[:18], 39980, t0) == [t0 + 17 * 300]      # 那根收完才算
    assert G.fakes([lo(i, 39950 if 6 <= i < 20 else 40005) for i in range(24)], 39980, t0) == []   # 超過兩根才站回


def test_nasdaq_is_never_used_before_the_hour_is_done():
    t0 = F._at(D0, 15)
    nq = {t0 - 3600: 100., t0: 99.9, t0 + 3600: 99.}
    assert G.nq_move(nq, t0, t0 + 3300, t0 + 9e5) == pytest.approx(-.1) and G.nq_move(nq, t0, t0 + 6600, t0 + 9e5) == pytest.approx(-.1)
    assert G.nq_move(nq, t0, t0 + 3300, t0 + 3700) is None and G.nq_move({}, t0, t0 + 3300, t0 + 9e5) is None


def tense(path, px=40000):
    ds = _world()
    _us(US + [("2027-01-06", 5900, 25)])
    _put(*(_day(x) for x in ds[-8:]), *(_night(x) for x in ds[-8:-1]))
    return _night(D0, path=[(40000, 40010, 39990, 40000)] * 2 + path, px=px)


def go(now, live=()):
    T.lock(now, list(live))
    return G.lock(now, list(live))


def test_tense_night_from_entry_to_both_exits():
    big = 40000 * (1 + G.TP) + 100
    q = tense([(40000, big, 40000, big)] + [(big, big + 10, big - 10, big)] * 3 + [(big, big, 39000, 39100)], px=39100)
    go(at(D0, 15, 7), q[:2])
    r, w = got(D0), got(D0, stop="w")
    assert (r["kind"], r["side"], r["e"], r["t0"], r["x1"]) == ("tense", 1, 40000, F._at(D0, 15, 5), None)
    assert round(r["sl"] * G.NOW) == 50 and round(w["sl"] * G.NOW) == round(.04 * .5 * G.NOW)
    _put(q[:4])
    go(at(D0, 15, 22), q[:5])
    b = G.block(at(D0, 15, 22), 40300.)["k"]["now"]
    assert b["x"] == [round(UP), None] and b["why"] == [2, None] and b["each"] == [201, 292] and b["pts"] == 493 and b["live"] and not b["late"]
    _put(q)
    go(at(NX, 5, 10))
    r = got(D0)
    assert (r["why1"], r["why2"], r["x2"]) == (2, 3, 40000) and r["r"] == pytest.approx(G.TP - 2 * G.COST)
    k = G.block(at(NX, 6))["k"]
    assert k["now"] is None and k["log"][0]["date"] == D0 and k["log"][0]["pts"] == 193 and k["rec"]["n"] == len(k["log"]) and k["rec"]["sum"] == sum(t["pts"] for t in k["log"])
    with D.db() as c:                                                                             # 上線以前的（回算）不算成績
        c.execute("UPDATE futpair_rec SET t0=? WHERE date<>? OR ses='day'", (G.START - 300, D0))
    k = G.block(at(NX, 6))["k"]
    assert k["rec"] == {"n": 1, "win": 1.0, "pts": 193, "sum": 193} and len(k["log"]) > 1 and not k["log"][1]["live"]
    assert go(at(NX, 6)) == 0


def test_one_night_only_takes_the_first_signal():
    """緊張的晚上先做了，後面的小三重底就不再做；不緊張的晚上才輪到它"""
    W3 = _zigzag([40000, 40300, 39900, 40280, 39910, 40290, 39905, 40350])
    ds = _world()
    _us(US + [("2027-01-06", 5900, 25)])
    _put(*(_day(x) for x in ds[-6:]), *(_night(x) for x in ds[-6:-1]), _night(D0, path=W3, px=40350))
    go(at(NX, 5, 10))
    assert F._rows("SELECT side FROM futlog_rec WHERE kind='triple' AND date=?", (D0,))[0]["side"] == 1 and got(D0)["kind"] == "tense"
    with D.db() as c:
        c.execute("DELETE FROM futpair_rec")
        c.execute("UPDATE futlog_rec SET side=0 WHERE kind='tense'")
    go(at(NX, 5, 15))
    assert got(D0)["kind"] == "triple" and got(ds[-2])["side"] == 0                               # 沒訊號的晚上也記一筆，不會一直重算
    with D.db() as c:
        c.execute("DELETE FROM futpair_rec")
        c.execute("DELETE FROM futlog_rec WHERE kind='tense' AND date=?", (D0,))
    _us([], ok="2027-01-01 08:20")
    G.lock(at(NX, 5, 20), [])
    assert got(D0) is None                                                                        # 不知道緊不緊張：先等，不能直接拿後面的


def _fake_night():
    ds = _world()
    _us(US + [("2027-01-06", 6100, 15)])
    _put(*(_day(x) for x in ds[-6:]), *(_night(x) for x in ds[-6:-1]))
    return _night(D0, path=[(40000, 40010, 39990, 40000)] * 12 + [(39985, 39985, 39900, 39950)] * 6 + [(39950, 40005, 39950, 40002)] * 6 + [(40002, 40010, 39990, 40005)], px=40005)


def test_fake_breakdown_waits_for_nasdaq(monkeypatch):
    q = _fake_night()
    monkeypatch.setattr(G, "up_force", lambda s: (True, False))
    _put(q[:24])
    go(at(D0, 17, 2), q[:25])
    assert got(D0) is None                                                                        # 抓不到那斯達克：先等
    t0 = F._at(D0, 15)
    monkeypatch.setattr(G, "fetch_nq", lambda since, get=None: {t0 - 3600: 100., t0 + 3600: 99.9})
    go(at(D0, 17, 10), q[:25])
    assert got(D0) is None                                                                        # 整點那根還沒定案
    go(at(D0, 17, 25), q[:25])
    r = got(D0)
    assert (r["kind"], r["t0"], r["e"]) == ("fake", t0 + 24 * 300, 40002)


def test_fake_breakdown_is_skipped_when_nasdaq_falls(monkeypatch):
    q = _fake_night()
    t0 = F._at(D0, 15)
    monkeypatch.setattr(G, "up_force", lambda s: (True, False))
    monkeypatch.setattr(G, "fetch_nq", lambda since, get=None: {t0 - 3600: 100., t0 + 3600: 99.})
    _put(q)
    go(at(NX, 5, 10))
    assert got(D0)["side"] == 0


def test_us_holiday_with_only_a_vix_bar():
    """12/29 抓到：美國休市那天 VIX 還是有一筆、標普沒有，以前那晚會一直等下去"""
    _us(US, ok="2027-01-07 08:20")
    D.save_idx("VIX", [("2027-01-06", None, None, None, 26., None)], "T")
    u = T.us_state(D0)
    assert u["ready"] and u["date"] == "2027-01-05" and u["vix"] == 26 and u["go"]


def test_wiring_and_isolation(monkeypatch):
    js = (ROOT / "regime-frontend/wave.js").read_text(encoding="utf-8")
    assert "你的兩張單" in js and "P.bt.judge" in js and all(f"{k}: '" in js for k in ("tense", "triple", "fake", "shadow"))
    s = G.stats()
    assert s["judge"] == 290 and s["k"]["now"]["yr"]["2024"] < 0 and "滿 290 次" in (ROOT / "PLAN-B273.md").read_text(encoding="utf-8")
    ds = _world()
    _us(US + [("2027-01-06", 5900, 25)])
    _put(*(_day(x) + _night(x) for x in ds[-4:]))
    n = len(F._rows("SELECT * FROM futlog_rec"))
    F.tick(at(NX, 6))
    assert got(D0)["kind"] == "tense" and len(F._rows("SELECT * FROM futlog_rec")) > n
    b = F.block(at(NX, 6))
    assert json.dumps(b, ensure_ascii=False) and b["pair"]["k"]["log"] and not math.isnan(b["pair"]["k"]["log"][0]["pts"])
    with D.db() as c:
        c.execute("DELETE FROM futpair_rec")
        c.execute("DELETE FROM futlog_rec")
    monkeypatch.setattr(G, "lock", lambda *a, **k: 1 / 0)
    F.tick(at(NX, 6))
    assert F._rows("SELECT * FROM futlog_rec WHERE kind='night'")                                 # 新的壞了，舊的照記
