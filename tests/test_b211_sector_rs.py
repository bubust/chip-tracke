"""B211 類股強弱：類股等權重指數、跟大盤最近 4 段比（力道邏輯同 rs_scan）"""
import numpy as np
import pandas as pd

import rs_scan as RS
from sector import rs as SR


def _idx():
    # 加權：上下來回 4 段以上（每段約 8%）
    n = 260
    t = np.arange(n)
    c = 100 * (1 + 0.08 * np.sin(t / 14.0)) * (1 + 0.0004 * t)
    d = pd.DataFrame({"date": pd.bdate_range("2026-01-01", periods=n).strftime("%Y%m%d"), "o": c, "h": c * 1.003, "l": c * 0.997, "c": c})
    return d


def test_ew_index_equal_weight():
    a = pd.DataFrame({"date": ["20260101", "20260102", "20260105"], "close": [10.0, 11.0, 11.0]})
    b = pd.DataFrame({"date": ["20260101", "20260102", "20260105"], "close": [20.0, 20.0, 22.0]})
    ds, lvl = SR.ew_index([a, b])
    assert list(ds) == ["20260101", "20260102", "20260105"]
    assert np.allclose(lvl, [100, 105, 110.25])


def test_judge_strong_weak_and_same():
    d = _idx()
    ix = RS._prep(d)
    ds = d.date.to_numpy(str)
    base = d.c.to_numpy(float)
    ret = np.r_[0, base[1:] / base[:-1] - 1]
    strong = 100 * np.cumprod(1 + np.where(ret > 0, ret * 1.3, ret * 0.7))   # 漲多跌少
    weak = 100 * np.cumprod(1 + np.where(ret > 0, ret * 0.7, ret * 1.3))
    rs = SR.judge(ix, ds, strong, strong, strong)
    rw = SR.judge(ix, ds, weak, weak, weak)
    r0 = SR.judge(ix, ds, base, base, base)
    assert len(rs["legs"]) == 4
    assert rs["cls"] == "strong" and rs["excess"] > 0
    assert rw["cls"] == "weak" and rw["excess"] < 0
    assert r0["cls"] is None


def test_compute_end_to_end(monkeypatch):
    d = _idx()
    ix = RS._prep(d)
    base = d.c.to_numpy(float)
    ret = np.r_[0, base[1:] / base[:-1] - 1]

    def stock(k):
        c = 50 * np.cumprod(1 + np.where(ret > 0, ret * k, ret * (2 - k)))
        return pd.DataFrame({"date": d.date, "high": c * 1.002, "low": c * 0.998, "close": c, "volume": 1000.0})
    px = {"1101": stock(1.3), "1102": stock(1.25), "1103": stock(1.35), "2881": stock(0.7), "2882": stock(0.75), "2883": stock(0.72), "6488": stock(1.3)}
    sec = {"水泥": ["1101", "1102", "1103"], "金融": ["2881", "2882", "2883"], "半導體": ["6488"]}
    mk = {s: "twse" for s in px} | {"6488": "tpex"}
    monkeypatch.setattr(SR, "_prices", lambda cut: px)
    monkeypatch.setattr(SR, "_members", lambda: (sec, mk, {s: s for s in px}, {k: k for k in sec}))
    monkeypatch.setattr(SR, "_index", lambda m: ix)
    out = SR.compute()
    tw = {r["sector_id"]: r for r in out["markets"]["twse"]["rows"]}
    assert tw["水泥"]["cls"] == "strong" and tw["水泥"]["n_s"] == 3
    assert tw["金融"]["cls"] == "weak" and tw["金融"]["n_w"] == 3
    assert out["markets"]["tpex"]["rows"] == []                         # 上櫃只有 1 檔：不到 3 檔不算類股
    assert [r["cls"] for r in out["stocks"]["tpex"]["半導體"]] == ["strong"]   # 點進去個股照樣分
