"""B276 跳空選股：表態、中繼、回檔沒補、封閉、除權息接平
python -m pytest tests/test_b276_gap.py -q（不連網）"""
import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

import gap_scan as G

BASE = [(101., 99.)] * 3                                                         # (高, 低)
UP1, UP2 = (106., 103.), (112., 108.)


def st(bars, side=1, gap=.01):
    return G.states([b[0] for b in bars], [b[1] for b in bars], side, gap)


def mir(bars):
    return [(300 - lo, 300 - hi) for hi, lo in bars]


def test_first_second_third():
    b = BASE + [UP1, (106.5, 104.), UP2, (120., 116.)]
    s = st(b)
    assert [x and x["k"] for x in s] == [None, None, None, 1, None, 2, 3]
    assert s[3]["a"] == 101 and s[3]["b"] == 103 and s[5]["n"] == 2
    assert [x and x["k"] for x in st(mir(b), -1, .005)] == [None, None, None, 1, None, 2, 3]


def test_filled_gap_restarts_the_count():
    b = BASE + [UP1, (104., 101.), (105., 102.), (112., 108.)]                    # 最低剛好碰到 101＝補掉
    assert st(b)[4] is None and st(b)[6]["k"] == 1
    late = BASE + [UP1] + [(106., 103.)] * 21 + [(112., 108.)]                    # 超過 20 天才有第二個 → 重新算第一個
    assert st(late)[-1]["k"] == 1


def test_pullback_keeps_gap_open():
    b = BASE + [UP1, (110., 105.), (107., 104.), (106., 102.)]
    x = st(b)[-1]
    assert x["k"] == 9 and x["a"] == 101 and x["pull"] == pytest.approx(8 / 110)
    assert st(b + [(103., 100.5)])[-1] is None                                    # 補掉就不列
    assert st(b + [(105., 103.)] * 3)[-1] is None                                 # 低點已經是 3 天前 → 不算還在回檔
    assert st(mir(b), -1)[-1]["k"] == 9


def test_no_peeking():
    r = np.random.default_rng(3); c = 100 * np.exp(np.cumsum(r.normal(0, .02, 300))); h, l = c * 1.004, c * .996
    full = G.states(h, l)
    assert sum(x is not None for x in full) > 20
    for t in (50, 120, 200, 299):
        assert G.states(h[:t + 1], l[:t + 1])[-1] == full[t]


def frame(last, n=80, div=False):
    d = pd.bdate_range("2026-08-03", periods=n).strftime("%Y%m%d")
    rows = [dict(open=100, high=101, low=99, close=100, volume=2000)] * (n - 1) + [last]
    return pd.DataFrame(rows).assign(date=d)


DN = dict(open=95, high=96, low=94, close=95, volume=3000)


def test_ex_dividend_is_not_a_down_gap(monkeypatch, tmp_path):
    df = frame(DN); day = df.date.iloc[-1]
    monkeypatch.setattr(G, "EV_FILE", tmp_path / "e.json"); G._EV.update(t=0., d=None)
    r = G.screen_gap_dn({"1111": df})
    assert r[0]["gap_kind"] == "表態" and not r[0]["ex_ok"] and "除權息" in r[0]["note"]          # 名單沒抓到：照列、但提醒
    src = {k: {"day": day, "rows": []} for k in G.NEED}
    src[G.NEED[0]]["rows"] = [[day, "1111", .95]]
    G.EV_FILE.write_text(json.dumps({"src": src}), encoding="utf-8"); G._EV.update(t=0., d=None)
    assert G.screen_gap_dn({"1111": df}) == []                                                    # 除息 5% → 不是跳空
    r = G.screen_gap_dn({"2222": df})[0]
    assert r["ex_ok"] and "除權息" not in r["note"] and r["gap_new60"] and r["gap_edge"] == 99
    G._EV.update(t=0., d=None)


def test_up_row_and_filters(monkeypatch, tmp_path):
    monkeypatch.setattr(G, "EV_FILE", tmp_path / "e.json"); G._EV.update(t=0., d=None)
    up = frame(dict(open=104, high=106, low=103, close=105, volume=3000))
    r = G.screen_gap_up({"1111": up}, {"1111": "甲"})[0]
    assert (r["gap_kind"], r["gap_lo"], r["gap_hi"], r["name"], r["gap_rank"]) == ("表態", 101, 103, "甲", .5)
    assert not G.screen_gap_up({"0050": up}) and not G.screen_gap_up({"1111": up.assign(volume=100)})
    assert not G.screen_gap_up({"1111": up}, params={"min_gap": 3})
    assert not G.screen_gap_up({"1111": frame(dict(open=130, high=131, low=129, close=130, volume=3000))})   # 一天 +30%＝減資之類，不列


def test_events_fetch_keeps_old_table_when_blocked(monkeypatch, tmp_path):
    monkeypatch.setattr(G, "EV_FILE", tmp_path / "e.json")
    ok = {"stat": "OK", "data": [["115年11月02日", "6165", "浪凡", "47.90", "42.90"], ["115年11月03日", "00939", "ETF", "25", "24"]]}
    a = G.fetch_events(date(2026, 12, 28), get=lambda u, p: ok, gap=0)
    assert a["miss"] == [] and a["src"]["上市除權息"]["rows"] == [["20261102", "6165", pytest.approx(42.9 / 47.9)]]

    def bad(u, p):
        if "TWT49U" in u:
            raise ValueError("擋住")
        return ok
    b = G.fetch_events(date(2026, 12, 29), get=bad, gap=0)
    assert b["miss"] == ["上市除權息"] and b["src"]["上市除權息"]["day"] == "20261228"
    G._EV.update(t=0., d=None)
    assert G.ex_events()["_day"] == "20261228" and len(G.ex_events()["6165"]) == 5
    assert G.stale("20261230") and not G.stale("20261229")
    G._EV.update(t=0., d=None)


def test_registered():
    import scanner
    assert {"S_GAP_UP", "S_GAP_DN"} <= set(scanner.PRICE_STRATEGY_FNS) and "S_GAP_DN" in scanner.SHORT_STRATEGIES
    html = open("dashboard.html", encoding="utf-8").read()
    assert html.count('data-s="S_GAP_UP"') == html.count('data-s="S_GAP_DN"') == 1
