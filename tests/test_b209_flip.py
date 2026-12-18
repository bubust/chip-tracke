"""B209：反向段走掉大段 0.786 倍以上 → 大段換成反向段（加權 12/18：33,719→42,587→34,982→40,111）"""
import numpy as np

from wave import brief as BR


def _st():
    # 0..9：大漲到 i=5 的 42,587；i=8 的 34,982；之後反彈到 i=11 的 40,111，現在 39,406
    h = np.array([34000, 35000, 37000, 39000, 41000, 42587, 40000, 37000, 35500, 37000, 39000, 40111, 39600], float)
    l = h - 400
    l[8] = 34982
    st = {"T": {"p": 33719.0, "i": 0, "t": "L"}, "L1": {"p": 0.0}, "H2": {"p": 0.0}, "X": {"p": 42587.0, "i": 5, "t": "H"},
          "d": 1, "rb": 34982.0, "rb_i": 8}
    return st, h, l


def test_flip_deep_pullback():
    st, h, l = _st()
    f = BR.flip(st, h, l, 39406.0)
    assert f["flip"] and f["d"] == -1
    assert f["T"]["p"] == 42587 and f["X"]["p"] == 34982 and f["X"]["t"] == "L"
    assert f["rb"] == 40111 and f["rb_i"] == 11


def test_no_flip_when_shallow():
    st, h, l = _st()
    st = dict(st, rb=38000.0)                                         # 只回 52%
    assert BR.flip(st, h, l, 39406.0) is st


def test_old_rule_switch():
    st, h, l = _st()
    old = BR.FLIP
    try:
        BR.FLIP = None
        assert BR.flip(st, h, l, 39406.0) is st
    finally:
        BR.FLIP = old


def test_build_end_to_end_goes_long():
    """整套 build：大漲 33,719→42,587、回 86% 到 34,982、反彈到 40,111、現在 39,406 → 換手後是「大跌後的反彈」、找多"""
    rng = np.random.default_rng(1)
    knots = [(0, 38000), (20, 33719), (40, 38500), (55, 36000), (100, 42587), (140, 34982), (158, 40111), (163, 39406)]
    xs = np.concatenate([np.linspace(a[1], b[1], b[0] - a[0], endpoint=False) for a, b in zip(knots[:-1], knots[1:])] + [[knots[-1][1]]])
    c = xs + rng.normal(0, 60, len(xs))
    h, l = c + 150, c - 150
    old = BR.FLIP
    try:
        BR.FLIP = None
        a = BR.build(h, l, c, float(c[-1]))
        BR.FLIP = 0.786
        b = BR.build(h, l, c, float(c[-1]))
    finally:
        BR.FLIP = old
    assert a["plan"]["side"] == -1 and not a["flip"]                    # 舊版：大漲後的回檔 → 找空
    assert b["flip"] and b["plan"]["side"] == 1 and "大跌" in b["pos"]["title"]
