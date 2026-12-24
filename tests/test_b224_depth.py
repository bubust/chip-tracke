"""B224 用戶 12/23：盤中站上均線提早通知＋量大於 300 張；K 線圖右邊五檔＋成交明細、版面整理
python -m pytest tests/test_b224_depth.py -q（不連網）"""
import re
import sys
import types
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

import depth_live as D
import s5_live as L
import scanner
from tests.test_b218_s5_live import _day, _hist

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "dashboard.html").read_text(encoding="utf-8")


def _mis(v=1000, z="83.0", t="09:25:03", **k):
    return {"c": "6588", "n": "東典光電", "d": "20261223", "t": t, "z": z, "v": str(v), "tv": "3", "y": "82.2", "u": "90.4", "w": "74.0",
            "a": "83.1_83.2_83.3_83.4_83.5_", "f": "5_6_7_8_9_", "b": "83.0_82.9_82.8_82.7_82.6_", "g": "11_12_13_14_15_", **k}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    D._MEM.clear()
    monkeypatch.setattr(D.T, "_stock_info", lambda s: ("tpex", "東典光電") if s == "6588" else None)


# ── 站上均線：提早 ─────────────────────────────────────────────────────────
def _setup(monkeypatch):
    sent, logged = [], set()
    monkeypatch.setattr(L, "_sent", lambda k: k in logged)
    monkeypatch.setattr(L, "_log", lambda keys, ok: logged.update(keys if ok else []))
    L._STATE.update(day=None)
    asked = []

    def run(hms, quotes):
        kw = dict(load_hist_fn=lambda day: ({"1111": _hist(), "2222": _hist()}, {"1111": "甲", "2222": "乙"}), params={},
                  send_fn=lambda t: sent.append(t) or True, quotes_fn=lambda ids, day: asked.append(list(ids)) or {s: quotes[s] for s in ids if s in quotes})
        return L.tick(datetime(2026, 12, 22, *hms), **kw)
    return sent, asked, run


def _q(c, v):
    return {"open": 96, "high": max(96, c), "low": 95, "close": c, "volume": v}


def test_near_stock_is_checked_again_in_20_seconds(monkeypatch):
    sent, asked, run = _setup(monkeypatch)
    assert run((8, 55, 3), {}) == {"new": [], "hits": 0} and not asked      # 先準備日 K，不問價
    run((9, 25, 3), {"1111": _q(99.0, 1200), "2222": _q(90.0, 100)})
    assert asked[-1] == ["1111", "2222"] and not sent
    r = run((9, 25, 23), {"1111": _q(101.0, 1600), "2222": _q(101.0, 1600)})   # 20 秒後只看快到了的那檔
    assert asked[-1] == ["1111"] and [x["stock_id"] for x in r["new"]] == ["1111"]
    run((9, 25, 43), {"1111": _q(101.0, 1700)})
    assert len(sent) == 1 and len(asked) == 2                               # 通知過就不再問、不再推
    r = run((9, 26, 3), {"1111": _q(101.0, 1700), "2222": _q(101.0, 1600)})
    assert [x["stock_id"] for x in r["new"]] == ["2222"] and L.live_status()["hits"][0]["stock_id"] == "1111"


def test_quote_failure_retries_same_minute(monkeypatch):
    _, asked, run = _setup(monkeypatch)
    run((9, 25, 3), {})
    run((9, 25, 23), {"1111": _q(99.0, 1200)})
    assert asked == [["1111", "2222"]] * 2                                   # 沒拿到報價 → 20 秒後再看全部


def test_prefilter_agrees_with_screen_s5():
    need, v0 = L.thresholds(_hist())
    for c in (need - 0.01, need + 0.01):
        assert bool(scanner.screen_s5({"X": _day(c, v0 * 1.5)})) == (c > need)


def test_volume_must_be_over_300_lots():
    h = _hist().assign(volume=100.0)
    f = lambda v, **p: scanner.screen_s5({"X": pd.concat([h, _day(101.0, v).tail(1)], ignore_index=True)}, params=p)   # noqa: E731
    assert not f(300.0) and f(301.0) and f(200.0, min_lots=0)
    assert not f(200.0, min_vol_lots=0)                                      # 以前存過的 0 不沿用
    assert [x["default"] for x in scanner.STRATEGY_PARAMS_SCHEMA["S5"] if x["key"] == "min_lots"] == [300]


# ── 五檔＋明細 ─────────────────────────────────────────────────────────────
def test_depth_five_levels_and_ticks():
    tk = [{"t": "09:25:03", "p": 83.0, "v": 50, "s": 1}, {"t": "09:25:01", "p": 82.9, "v": 2, "s": -1}]
    r = D.depth("6588", fetch_fn=lambda c, m: [_mis()], ticks_fn=lambda s, d: tk)
    assert r["bids"][0] == [83.0, 11] and r["asks"][0] == [83.1, 5] and len(r["bids"]) == len(r["asks"]) == 5
    assert r["src"] == "永豐逐筆" and r["sum"] == {"n": 2, "buy": 50, "sell": 2} and [k["big"] for k in r["ticks"]] == [True, False]
    assert D.depth("9999") is None


def test_depth_caches_and_falls_back_to_mis():
    n = []
    f = lambda v, t: lambda c, m: n.append(1) or [_mis(v=v, t=t, z="83.1")]   # noqa: E731
    none = lambda s, d: None                                                 # noqa: E731
    D.depth("6588", fetch_fn=f(1000, "09:25:03"), ticks_fn=none)
    D.depth("6588", fetch_fn=f(1007, "09:25:08"), ticks_fn=none)
    assert len(n) == 1                                                       # 4 秒內不重抓
    D._MEM["6588"]["t"] = 0
    r = D.depth("6588", fetch_fn=f(1007, "09:25:08"), ticks_fn=none)
    assert [(k["t"], k["v"], k["s"]) for k in r["ticks"]] == [("09:25:08", 7, 1)] and "證交所" in r["src"]
    D._MEM["6588"]["t"] = 0
    r = D.depth("6588", fetch_fn=lambda c, m: [], ticks_fn=none)
    assert r["err"] and r["bids"]                                            # 沒回應：留上一次的


def test_market_order_and_empty_book():
    b = D.book(_mis(b="0.0000_83.0_", g="99_5_", a="-", f="-"))
    assert b["bids"] == [[None, 99], [83.0, 5]] and b["asks"] == []


def test_sj_ticks_last_count_newest_first(monkeypatch):
    got = {}

    class Api:
        def ticks(self, k, **kw):
            got.update(kw)
            ns = lambda h, m, s: (h * 3600 + m * 60 + s) * 10 ** 9            # noqa: E731
            return types.SimpleNamespace(ts=[ns(9, 0, 1), ns(9, 0, 2)], close=[82.0, 83.0], volume=[1, 2], tick_type=[2, 1])
    import sj_client as SJ
    monkeypatch.setattr(SJ, "get", lambda: Api())
    monkeypatch.setattr(SJ, "contract", lambda a, s: object())
    monkeypatch.setitem(sys.modules, "shioaji", types.SimpleNamespace(constant=types.SimpleNamespace(TicksQueryType=types.SimpleNamespace(LastCount="LastCount"))))
    assert D.sj_ticks("6588", "20261223") == [{"t": "09:00:02", "p": 83.0, "v": 2, "s": 1}, {"t": "09:00:01", "p": 82.0, "v": 1, "s": -1}]
    assert got["date"] == "2026-12-23" and got["query_type"] == "LastCount" and got["last_cnt"] == D.N_TICKS


# ── 版面 ───────────────────────────────────────────────────────────────────
def test_chart_layout():
    body = HTML[HTML.index('<div id="chart-body">'):][:3000]
    assert body.index("chart-tv-container") < body.index("chart-depth")       # 左 K 線、右五檔明細
    assert re.search(r"_CV_DEF = \{ fbd: null, pivot: false, swings: true, chip: false, maint: false, depth: true \}", HTML)
    assert "smart: false, gap: false, vp: false" in HTML
    for i in ("chart-bt-btn", "chart-cmp-btn", "chart-link-btn", "draw-btn-fib", "smart-btn-vp", "fbd-ma-btn-ma10", "swing-btn", "chart-legend-btn", "maint-btn"):
        assert HTML.count(f'id="{i}"') == 1                                  # 收進選單，按鈕一顆都沒少
