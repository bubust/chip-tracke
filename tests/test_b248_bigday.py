"""B248 用戶 12/26「大漲大跌日順著做也放網站記錄」：只記錄、不當進場單
python -m pytest tests/test_b248_bigday.py -q（不連網）"""
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from wave import bigday as B, data as D, futdata as FD, router as R

ROOT = Path(__file__).resolve().parent.parent
at = lambda d, h, m=0: datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=D.TW, hour=h, minute=m)   # noqa: E731


@pytest.fixture(autouse=True)
def _db(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "DB_PATH", tmp_path / "w.db")
    D.init_db()
    B._cache.update(t=0.0, data=None)


def _days(start="2026-11-20", n=32):
    out, d = [], datetime.strptime(start, "%Y-%m-%d")
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.strftime("%Y-%m-%d"))
        d += timedelta(days=1)
    return out


def _bars(d, p, base, jump=0.0, after=None):
    """一天的 5 分 K：前一天 15:00 起夜盤 168 根、日盤 60 根；高低差約 1%；jump＝日盤開盤就跳到離 base 多遠；after＝10:45 以後每根 (o,h,l,c)"""
    out = []
    for i in range(168):
        out.append((B._at(p, 15) + i * 300, base, base * 1.005, base * .995, base, 1))
    q = base * (1 + jump)
    for i in range(60):
        t = B._at(d, 8, 45) + i * 300
        o, h, l, c = after[min(i - 24, len(after) - 1)] if after and i >= 24 else (q, q * 1.0002, q * .9998, q)
        out.append((t, o, h, l, c, 1))
    return out


def _put(days, bars, finmind=None):
    FD.save_bars5("TX", bars, "CNYES", 9e9)
    rows = []
    for i, d in enumerate(days[1:], 1):
        if finmind is not None and d not in finmind:
            continue
        a, m, z = B._at(days[i - 1], 15), B._at(d, 8, 45), B._at(d, 13, 45)
        for s, q in (("night", [b for b in bars if a <= b[0] < m]), ("day", [b for b in bars if m <= b[0] < z])):
            if q:
                rows.append({"date": d, "sess": s, "contract": B.near(d, days[:i]), "o": q[0][1], "h": max(b[2] for b in q), "l": min(b[3] for b in q), "c": q[-1][4], "v": 1, "oi": None, "ref_close": None})
    import pandas as pd
    FD.save_fut_daily(pd.DataFrame(rows), "FINMIND")


def _world(jump=0.02, after=None, n=32):
    """前面每天平盤（一天份＝1%），最後一天跳 jump"""
    ds = _days(n=n)
    bars = []
    for i in range(1, n):
        bars += _bars(ds[i], ds[i - 1], 40000, jump if i == n - 1 else 0, after if i == n - 1 else None)
    return ds, bars


def test_settle_and_near_month():
    ds = _days("2026-12-01", 25)
    assert B.is_settle("2026-12-16", ds) and not B.is_settle("2026-12-17", ds)
    assert [B.near(d, ds) for d in ("2026-12-15", "2026-12-16", "2026-12-17")] == ["202612", "202612", "202701"]
    late = [d for d in _days("2026-02-02", 20) if not "2026-02-14" <= d <= "2026-02-22"]      # 過年休市 → 順延到開市第一天
    assert B.is_settle("2026-02-23", late) and B.near("2026-02-23", late) == "202602" and B.near("2026-02-24", late) == "202603"


def test_walk_is_conservative():
    t, z = 0, 3600
    e, a = 100., .02                                                                          # 停損 1%、停利 0.5%
    bar = lambda i, o, h, l, c: (i * 300, o, h, l, c, 1)                                      # noqa: E731
    assert B.walk([bar(0, 100, 101, 98.5, 100)], 1, a, t, z, e, False)[:2] == (99., 1)         # 同一根兩邊都碰到算停損
    assert B.walk([bar(0, 100, 100, 100, 100), bar(1, 98, 98, 97, 98)], 1, a, t, z, e, False)[:2] == (98, 1)   # 跳空用開盤價
    assert B.walk([bar(0, 100, 100.4, 99.6, 100), bar(1, 100, 100.6, 100, 100)], 1, a, t, z, e, False) == (pytest.approx(100.5), 2, 300)
    assert B.walk([bar(0, 100, 100.1, 99.4, 99.5)], -1, a, t, z, e, False)[:2] == (pytest.approx(99.5), 2)
    q = [bar(i, 100, 100.1, 99.9, 100.1) for i in range(12)]
    assert B.walk(q, 1, a, t, z, e, False) is None and B.walk(q, 1, a, t, z, e, True)[:2] == (100.1, 0)
    assert B.walk(q[:5], 1, a, t, z, e, True) is None                                          # K 棒缺一大段：不硬算收盤


def test_signal_only_when_past_one_day():
    for j, side in ((.005, 0), (.02, 1), (-.02, -1)):
        ds, bars = _world(j)
        days = B.daily([])
        days = B.fill([{"date": ds[1], "h": 40200, "l": 39800, "c": 40000, "con": "", "ref": None}], [b for b in bars], B._at(ds[-2], 14))
        x = B.day_info(ds[-1], days, len(days) - 1, bars)
        assert x["side"] == side and x["atr"] == pytest.approx(.01, rel=.02) and x["mv"] == pytest.approx(j / .01, rel=.03)


def test_limit_locked_is_not_a_trade():
    q = 40000 * 1.098
    ds, bars = _world(.098, [(q, q, q, q)])
    bars = [(t, o, o, o, c, v) if t >= B._at(ds[-1], 8, 45) else (t, o, h, l, c, v) for t, o, h, l, c, v in bars]
    days = B.fill([{"date": ds[1], "h": 40200, "l": 39800, "c": 40000, "con": "", "ref": None}], bars, B._at(ds[-2], 14))
    x = B.day_info(ds[-1], days, len(days) - 1, bars)
    assert x["lk"] == 1 and x["side"] == 0 and x["mv"] > 5


def test_missing_day_is_skipped_not_guessed():
    """中間少一個交易日：昨收會拿錯天（B246 踩過）→ 不記"""
    ds, bars = _world(.02)
    days = B.fill([{"date": ds[1], "h": 40200, "l": 39800, "c": 40000, "con": "", "ref": None}], bars, B._at(ds[-2], 14))
    assert B.day_info(ds[-1], days, len(days) - 1, bars)
    assert B.day_info(ds[-1], days[:-1], len(days) - 2, bars) is None
    far = [{**x, "date": f"2026-01-{i + 1:02d}"} for i, x in enumerate(days)]
    assert B.day_info(ds[-1], far, len(far) - 1, bars) is None


def test_record_live_then_result(monkeypatch):
    """10:46 記進場（那根還沒收完）→ 重跑不變 → 收盤補結果"""
    up = [(40800, 40810, 40790, 40800), (40800, 40850, 40795, 40840), (40840, 41000, 40830, 40990)]
    ds, bars = _world(.02, up)
    d = ds[-1]
    monkeypatch.setattr(B, "START", d)
    t = B._at(d, 10, 45)
    _put(ds[:-1], [b for b in bars if b[0] < B._at(ds[-2], 14)])
    FD.save_bars5("TX", [b for b in bars if b[0] < t], "CNYES", 9e9)
    assert B.lock(at(d, 10, 46), [b for b in bars if b[0] <= t]) >= 1
    r = B._rows("SELECT * FROM bigday_rec WHERE date=?", (d,))[0]
    assert r["side"] == 1 and r["e"] == 40800 and r["done"] == 0
    k = B.block(at(d, 10, 47))
    assert k["asof"] == d and k["last"]["x"] is None and k["last"]["live"] and not k["last"]["late"] and k["rec"]["n"] == 0
    FD.save_bars5("TX", bars, "TAIFEX", 9e9)
    assert B.lock(at(d, 13, 50)) == 0
    r2 = B._rows("SELECT * FROM bigday_rec WHERE date=?", (d,))[0]
    assert (r2["e"], r2["atr"], r2["created"]) == (r["e"], r["atr"], r["created"]) and r2["done"] == 1
    assert r2["why"] == 2 and r2["x"] == pytest.approx(40800 * (1 + .25 * r["atr"]))
    k = json.loads(json.dumps(B.block(at(d, 14)), ensure_ascii=False))
    assert k["rec"]["n"] == 1 and k["rec"]["win"] == 1 and k["last"]["why"] == 2 and k["last"]["pts"] > 0
    assert k["next"]["dn"] < k["next"]["base"] < k["next"]["up"] and k["next"]["from"] == d


def test_missed_day_is_filled_later(monkeypatch):
    """當天沒記到（當機）→ 之後用同一條規則補上、標補記，一樣算成績"""
    ds, bars = _world(-.02)
    monkeypatch.setattr(B, "START", ds[-1])
    _put(ds[:-1], [b for b in bars if b[0] < B._at(ds[-2], 14)])
    B.lock(at(ds[-2], 17))
    FD.save_bars5("TX", bars, "TAIFEX", 9e9)
    assert B.lock(at(ds[-1], 16, 40)) == 1
    k = B.block(at(ds[-1], 16, 41))
    assert k["last"]["side"] == -1 and k["last"]["late"] and k["rec"]["n"] == 1


def test_only_after_start_counts():
    flat, up, dn = ([[1.0001] * 36, [.9999] * 36, [1.0] * 36], [[1.02] * 36, [1.0] * 36, [1.01] * 36], [[1.0] * 36, [.98] * 36, [.99] * 36])
    row = lambda d, side, x, p, lk=0: {"date": d, "side": side, "e": 100., "atr": .02, "mv": 1.2 * side, "x": x, "why": 0, "xt": 0, "path": json.dumps(p), "done": 1, "lk": lk, "created": d + " 10:46:00"}   # noqa: E731
    r = B.record([row("2026-12-24", 1, 101, up), row("2026-12-28", 1, 100.5, up), row("2026-12-29", 0, None, dn), row("2026-12-30", 0, None, flat), row("2026-12-31", 0, None, up), row("2027-01-04", 0, None, up, 1)])
    assert r["n"] == 1 and r["days"] == 4 and r["win"] == 1 and r["ctl"] == .5                  # 4 天裡 2 天照做會賺；鎖住那天、上線前不算
    assert B.record([row("2026-12-24", 1, 101, up)]) == {"n": 0, "days": 0}


def test_control_uses_same_rule_as_trade():
    """對照的輸贏跟真的記一筆用同一套規則：隨機走勢 400 組，結果都一樣"""
    import random
    g = random.Random(8)
    for _ in range(400):
        p, q, e = 1.0, [], 40000.0
        for i in range(36):
            o = p
            p *= 1 + g.gauss(0, .002)
            q.append((i * 300, o * e, max(o, p) * (1 + abs(g.gauss(0, .001))) * e, min(o, p) * (1 - abs(g.gauss(0, .001))) * e, p * e, 1))
        for side in (1, -1):
            x, _, _ = B.walk(q, side, .02, 0, 36 * 300, e, True)
            assert (B.ret(side, e, x) > 0) == B._wins([[b[k] / e for b in q] for k in (2, 3, 4)], side, .02)


def test_wiring(monkeypatch):
    html, js, srv = ((ROOT / f).read_text(encoding="utf-8") for f in ("regime-frontend/index.html", "regime-frontend/wave.js", "server.py"))
    assert 'data-row="bigday"' in html and "只記錄，不是進場單" in js and '_wave_job("bigday")' in srv
    got = []
    monkeypatch.setattr(B, "tick", lambda *a: got.append(1))
    monkeypatch.setattr(D, "tw_now", lambda: at("2026-12-28", 10, 46))
    R.scheduled("bigday")
    monkeypatch.setattr(D, "tw_now", lambda: at("2026-12-26", 10, 46))
    R.scheduled("bigday")
    assert got == [1]
    s = B.stats()
    assert s["exam"]["n"] == 88 and s["judge"] == 60
    assert B.block()["ok"] is False
