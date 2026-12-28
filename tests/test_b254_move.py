"""B254 用戶 12/27「加上去，順著大動做也一起放網站記錄」：白天順著大動做（只記錄）、波浪教學頁
python -m pytest tests/test_b254_move.py -q（不連網）"""
from pathlib import Path

import pytest

from test_b253_futlog import _day, _db, _world, at, bar, rec   # noqa: F401
from wave import bigday as B, data as D, futdata as FD, futlog as F, router as R

ROOT = Path(__file__).resolve().parent.parent
PX, D0 = 40000, "2027-01-07"
flat = (PX, PX + 10, PX - 10, PX)


def _usual(ds, off=100):
    """前面每天都離昨收 off 點，最後一根回到 PX（昨收都一樣）"""
    q = (PX + off, PX + off + 10, PX + off - 10, PX + off)
    return [b for d in ds for b in _day(d, path=[q] * 59 + [flat])]


def _today(path, d=D0):
    return [bar(F._at(d, 8, 45) + i * 300, *p) for i, p in enumerate(path)]


def _move(at_, to, n=60):
    """第 at_ 根收盤走到 to，之後停在那裡"""
    return [flat] * at_ + [(PX, max(PX, to), min(PX, to), to)] + [(to, to + 5, to - 5, to)] * (n - at_ - 1)


def _save(q, now=9e10):
    FD.save_bars5("TX", q, "CNYES", now)


@pytest.fixture
def ds():
    x = _world(D0)
    with D.db() as c:                                                                             # 今天的日資料還沒進來
        c.execute("DELETE FROM fut_daily WHERE date=?", (D0,))
    _save(_usual(x[:-1]))
    return x


def test_signal_needs_more_than_usual_and_only_in_window():
    u = {s: .0025 for s in F.SLOTS}
    g = lambda **k: {int(m[1:]): (0, 0, 0, 0, 40000 * (1 + v)) for m, v in k.items()}              # noqa: E731
    assert F.signal(g(m100=.02, m105=.0037, m110=.0038), u, 40000)[:2] == (110, 1)                # 10:25 走很遠不算；1.5 倍剛好不到也不算
    assert F.signal(g(m225=-.01), u, 40000) == (225, -1, pytest.approx(4)) and F.signal(g(m230=.02), u, 40000) is None


def test_live_entry_next_bar_then_exit_before_close(ds):
    """11:00 那根收盤離昨收 200 點（平常 100）→ 11:05 開盤做空，13:40 出"""
    q = _today(_move(27, PX - 200))
    _save(q[:27])
    F.lock_move(at(D0, 11, 1), q[:28])
    assert rec("move", D0) is None                    # 那根還沒收完，不能先記
    _save(q[:28])
    assert F.lock_move(at(D0, 11, 6), q[:29]) >= 1
    r = rec("move", D0)
    assert r["side"] == -1 and r["e"] == PX - 200 and r["t0"] == F._at(D0, 11, 5) and r["end_ts"] == F._at(D0, 13, 40) and r["score"] == pytest.approx(2) and r["x"] is None
    assert r["tp"] == pytest.approx(.25 * r["atr"]) and r["sl"] == pytest.approx(.5 * r["atr"]) and F.LO <= r["tp"] <= F.HI
    m = F.block(at(D0, 11, 7))["move"]
    assert m["now"]["at"] == "11:05" and m["now"]["stop"] > m["now"]["e"] > m["now"]["target"] and m["today"] == -1 and not m["now"]["late"]
    q[58] = bar(q[58][0], PX - 200, PX - 195, PX - 260, PX - 250)                                 # 13:35 那根收在 −250，13:40 那根不算
    _save(q)
    F.lock_move(at(D0, 13, 50))
    r2 = rec("move", D0)
    assert (r2["why"], r2["x"], r2["e"], r2["created"]) == (0, PX - 250, r["e"], r["created"]) and r2["r"] == pytest.approx(50 / (PX - 200) - F.COST)
    assert F.block(at(D0, 14))["move"]["rec"]["n"] == 1 and F.block(at(D0, 14))["move"]["next"]["date"] == "2027-01-08"


def test_short_stop_is_checked_first():
    q = [bar(0, 100, 103, 98, 100)]
    assert F.walk(q, 100., .01, .02, False, -1)[:2] == (102., 1) and F.walk([bar(0, 104, 105, 103, 104)], 100., .01, .02, False, -1)[:2] == (104, 1)
    assert F.walk([bar(0, 100, 101, 98.5, 99)], 100., .01, .02, False, -1)[:2] == (99., 2)


def test_quiet_day_recorded_as_none_only_after_window(ds):
    q = _today([(PX + 120, PX + 130, PX + 110, PX + 120)] * 60)                                    # 走 120 點，不到 1.5 倍
    _save(q[:45])                                                                                 # 到 12:25 那根
    F.lock_move(at(D0, 12, 31), q[:46])
    assert rec("move", D0) is None                                                                # 12:30 那根還沒收完，不能先說沒有
    _save(q[:46])
    F.lock_move(at(D0, 12, 36), q[:47])
    r = rec("move", D0)
    assert r["side"] == 0 and r["note"] == "走得不夠大" and F.block(at(D0, 12, 37))["move"]["today"] == 0 and F.block(at(D0, 12, 37))["move"]["next"]["date"] == "2027-01-08"


def test_not_guessed_when_data_missing(ds):
    q = _today(_move(27, PX - 200))
    _save(q[:22] + q[27:])                                                                        # 10:35～10:55 少了 5 根
    F.lock_move(at(D0, 14))
    assert rec("move", D0) is None
    with D.db() as c:                                                                             # 前面 14 天少了 3 天
        for d in ds[-8:-5]:
            c.execute("DELETE FROM bars5 WHERE ts BETWEEN ? AND ?", (F._at(d, 8, 45), F._at(d, 13, 45)))
    _save(q)
    F.lock_move(at(D0, 14))
    assert rec("move", D0) is None


def test_official_close_beats_last_bar(ds):
    """昨天 13:40 那根比期交所收盤高 100 點：昨收要用期交所的"""
    B5 = {ds[-2]: {m: bar(F._at(ds[-2], 8, 45) + m * 60, PX, PX, PX, PX + 100) for m in range(0, 300, 5)}}
    day = [{"date": d, "c": PX, "con": "202701", "ref": None} for d in ds[:-1]]
    assert F.base_close(day, len(day) - 1, D0, B5) == PX
    day[-1]["con"] = "202702"                                                                     # 月份不對才退回用 K 棒
    assert F.base_close(day, len(day) - 1, D0, B5) == PX + 100


def test_result_waits_when_bars_missing_in_the_middle(ds):
    """11:30～11:40 漏了 3 根（真的有碰到停利）→ 先不定結果，期交所檔補齊後才算停利"""
    q = _today(_move(27, PX - 200))
    r = q[34]
    q[34] = bar(r[0], PX - 200, PX - 195, PX - 900, PX - 220)
    _save(q[:33] + q[36:])
    F.lock_move(at(D0, 13, 50))
    assert rec("move", D0)["side"] == -1 and rec("move", D0)["x"] is None and FD.day_gap(D0) and D0 in FD.incomplete_tx_days([D0], {})
    k = F.block(at(D0, 14, 5))["move"]
    assert k["now"] is None and k["wait"] == 1 and F.block(at(D0, 13, 30))["move"]["now"]["date"] == D0      # 收盤後在等資料，不能寫成進行中
    FD.save_bars5("TX", q, "TAIFEX", 9e10)
    F.lock_move(at(D0, 16, 31))
    assert F.block(at(D0, 16, 32))["move"]["wait"] == 0
    assert rec("move", D0)["why"] == 2 and rec("move", D0)["xt"] == q[34][0] and not FD.day_gap(D0)
    FD.save_bars5("TX", q[:50], "TAIFEX", 9e10)
    assert not FD.day_gap(D0) and not FD.day_gap("2027-01-10")


def test_after_settlement_waits_for_new_month_price():
    """1/20 結算、新月份便宜 1,000 點：1/21 沒走，不能算成跌 1,000 點"""
    z, s = "2027-01-21", "2027-01-20"
    ds = _world(z, con=lambda d: "202701" if d <= s else "202702")
    with D.db() as c:
        c.execute("DELETE FROM fut_daily WHERE date=?", (z,))
    _save(_usual(ds[:-1]))
    q = _day(z, px=39000)
    _save(q[:46])
    F.lock_move(at(z, 12, 36), q[:47])
    assert rec("move", z) is None                                                                 # 新月份的昨收還沒到 → 先不記
    F.lock_move(at(z, 12, 41), q[:48], 39000)
    assert rec("move", z)["side"] == 0
    assert F.base_close([{"date": s, "c": 40000, "con": "202701"}], 0, z, {}, None, 39000) == 39000


def test_watch_stops_after_recorded_and_wiring(ds, monkeypatch):
    n = []
    q = _today(_move(22, PX + 300))
    _save(q[:23])
    monkeypatch.setattr(FD, "live_bars", lambda *a, **k: n.append(1) or q[:24])
    assert F.watch(at(D0, 10, 41)) >= 1 and rec("move", D0)["side"] == 1
    assert F.watch(at(D0, 10, 46)) == 0 and len(n) == 1                                           # 記過了就不再抓報價
    got = []
    monkeypatch.setattr(F, "watch", lambda *a: got.append(1))
    for d in (D0, "2027-01-09"):
        monkeypatch.setattr(D, "tw_now", lambda d=d: at(d, 10, 36))
        R.scheduled("futmove")
    assert got == [1]
    srv = (ROOT / "server.py").read_text(encoding="utf-8")
    assert '_wave_job("futmove")' in srv and '(10, "36-59/5"), (11, "1-59/5"), (12, "1-41/5")' in srv
    s = F.stats()["move"]
    assert s["pts"] < 0 and s["judge"] == 160 and s["old"][0][1] == 1424


def test_first_time_fills_even_if_other_kinds_exist(ds):
    F._add("night", ds[-3], at(D0, 6), 0, "波動太小", atr=.01)
    F._cache.update(t=0.0, data=None)
    now = at("2027-01-09", 9)
    import wave.data as WD
    old = WD.tw_now
    WD.tw_now = lambda: now
    try:
        assert F.cached()["ok"] and F._rows("SELECT COUNT(*) n FROM futlog_rec WHERE kind='move'")[0]["n"] > 5
    finally:
        WD.tw_now = old


def test_school_page():
    p = (ROOT / "regime-frontend/wave-school.html").read_text(encoding="utf-8")
    html, js = ((ROOT / f).read_text(encoding="utf-8") for f in ("regime-frontend/index.html", "regime-frontend/wave.js"))
    assert "小鴨數浪學堂" in p and "/theme.js" in p and "claude" not in p.lower() and "閉著眼睛挑一天" in p
    assert 'id="wv-school-btn"' in html and "wave-school.html" in js
    assert B.START == F.START


def test_school_walk():
    """B268 教學頁「拿真的大盤數一次」：畫的是算出來的真資料，規則、認錯線、文字裡的數字都要成立"""
    import json
    import re
    p = (ROOT / "regime-frontend/wave-school.html").read_text(encoding="utf-8")
    d = json.loads((ROOT / "research/b268/results/real_waves.json").read_text(encoding="utf-8"))
    wx = p[p.index("const WX="):p.index("let E=st.E")]
    raw = {k: (json.loads(b), json.loads(q)) for k, b, q in re.findall(r"(good|bad):\{t:'[^']+',b:(\[[\d,]+\]),p:(\[\[.+?\]\]),ax", wx)}
    step = {k: [(int(t), int(v) if v else None) for t, v in re.findall(r"\{to:(\d+),ln:(?:\[(\d+),|null)", part)]
            for k, part in zip(("good", "bad"), wx.split("\nbad:"))}
    for k in ("good", "bad"):
        b, q = raw[k]
        assert b == [v for r in d[k]["b"] for v in r] and q == [x[:4] for x in d[k]["p"]]
        for j, (i, v, _, ci) in enumerate(q):                                  # 轉折＝那根的最高或最低，而且要晚一點才確認
            top = v > q[j - 1][1] if j else False
            assert b[i * 4 + (1 if top else 2)] == v and ci > i
        for to, ln in step[k]:                                                 # 認錯線只能用那時候已經確認的轉折
            assert ln is None or ln in [x[1] for x in q if x[3] <= to]
            assert to < len(b) // 4
        assert [t for t, _ in step[k]] == sorted(t for t, _ in step[k])
    x = [v[1] for v in raw["good"][1]]
    assert [v[2] for v in raw["good"][1]] == ["起點", *"12345ABC"]
    assert x[2] > x[0] and x[4] - x[1] == 33 and x[3] - x[2] > min(x[1] - x[0], x[5] - x[4]) and x[5] > x[3] and x[8] < x[6]
    assert [v for _, v in step["good"]] == [x[0], x[0], x[2], x[1], x[4], None, None]      # 跟 wave/engine.py 的失效價同一套
    low = lambda i: raw["bad"][0][i * 4 + 2]                                   # noqa: E731
    line = raw["bad"][1][1][1]
    n = len(raw["bad"][0]) // 4
    assert line == 40180 and min(i for i in range(13, n) if low(i) < line) == 15 and d["bad"]["days"][15] == "2026-12-07"
    assert low(15) - min(low(i) for i in range(16, n)) == 4038 and max(raw["bad"][0][i * 4 + 1] for i in range(16, n)) == 39621
    assert d["starts"] == 83 and d["full"] == 1 and "起步 83 次" in p
    assert p.index('id="true"') < p.index('id="more"')                         # 「準不準」不可以收進「想多學」
    m = json.loads((ROOT / "wave/stats.json").read_text(encoding="utf-8"))["hold"]["multi"]      # 壓、撐擋不擋得住：照考試結果寫
    assert f"考過 {m['n']:,} 次，每 100 次擋住 {m['rate'] * 100:.0f} 次，隨便畫一條線也有 {m['placebo'] * 100:.0f} 次（△" in p and not m["pass"]
