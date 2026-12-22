"""B218 S5 改成站上 5／10／20／60 日線、量 1.5 倍；盤中監測通知"""
from datetime import datetime

import numpy as np
import pandas as pd

import s5_live as L
import scanner


def _hist():
    c = [100.0] * 60 + [99, 98, 97, 96, 95]        # 回檔到均線下面
    d = pd.bdate_range("2026-01-01", periods=len(c)).strftime("%Y%m%d")
    return pd.DataFrame({"date": d, "open": c, "high": c, "low": c, "close": c, "volume": 1000.0})


def _day(close, vol):
    return pd.concat([_hist(), pd.DataFrame([{"date": "20261222", "open": 96.0, "high": close, "low": 95.0, "close": close, "volume": vol}])], ignore_index=True)


def test_s5_rules():
    run = lambda close, vol: scanner.screen_s5({"X": _day(close, vol)}, {"X": "甲"})
    assert run(101.0, 1500.0)[0]["vol_ratio"] == 1.5
    assert not run(101.0, 1400.0)                  # 量不到 1.5 倍
    assert not run(98.0, 3000.0)                   # 沒站上全部均線
    assert [f["default"] for f in scanner.STRATEGY_PARAMS_SCHEMA["S5"] if f["key"] == "vol_x"] == [1.5]
    assert scanner.screen_s5({"X": _day(101.0, 1500.0)}, params={"vol_mult": 3})     # 舊存的 3 倍不沿用


def test_candidates_drop_already_above():
    up = _hist()
    up.loc[up.index[-1], "close"] = 105.0
    assert list(L.candidates({"A": _hist(), "B": up})) == ["A"]


def test_tick_notifies_once(monkeypatch):
    sent, logged = [], set()
    monkeypatch.setattr(L, "_sent", lambda k: k in logged)
    monkeypatch.setattr(L, "_log", lambda keys, ok: logged.update(keys if ok else []))
    L._STATE["day"] = None
    kw = dict(load_hist_fn=lambda day: ({"1111": _hist()}, {"1111": "甲"}), params={},
              send_fn=lambda t: sent.append(t) or True,
              quotes_fn=lambda ids, day: {"1111": {"open": 96, "high": 101, "low": 95, "close": 101, "volume": 1600}})
    assert len(L.tick(datetime(2026, 12, 22, 10, 2), **kw)["new"]) == 1
    assert L.tick(datetime(2026, 12, 22, 10, 7), **kw)["new"] == []
    assert len(sent) == 1 and "1111 甲" in sent[0] and "昨天 1.6 倍" in sent[0]
    assert L.tick(datetime(2026, 12, 22, 14, 0), **kw)["new"] == []        # 收盤後不跑
