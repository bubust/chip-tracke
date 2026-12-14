"""B186 用戶 12/14「力道分析」：wave/force.py（每段跟前一段比、B 的位置、訊號、等幅測距）＋大盤解析 _force
python -m pytest tests/test_b186_force.py -q（不連網）"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from wave import force as F  # noqa: E402


def _path(pts, n=8):
    x = []
    for a, b in zip(pts[:-1], pts[1:]):
        x += list(np.linspace(a, b, n, endpoint=False))
    x.append(pts[-1])
    x = np.array(x, dtype=float)
    return x.copy(), x * 1.001, x * 0.999, x.copy()                 # o, h, l, c（很小的上下影）


def test_judge():
    assert F.judge(9000, 6000) == "prev"                              # 彈的少＝前一段（跌）那方強
    assert F.judge(9000, 9500) == "flat"                              # 差不到一成＝相等
    assert F.judge(4000, 6000) == "cur"                               # 這一段那方強


def test_setup_her_example():
    """她 12/14 的圖：1＝47,060 → 2＝37,837 跌很多 → 3＝44,525 彈得少（0.72 倍）→ 在 3 等空方訊號；等幅目標 44,525 − 9,223"""
    o, h, l, c = _path([40000, 47060, 37837, 44525])
    h[-1] = 44525.0
    piv = F.pivots(h, l, c)
    st = F.setup_at(piv, h, l, len(c) - 1)
    assert st and st["s"] == -1
    assert round(st["A"]) == round(47060 * 1.001) and round(st["L"]) == round(37837 * 0.999) and round(st["B"]) == 44525
    assert 0.7 < st["ratio"] < 0.75 and abs(st["target"] - (st["B"] - (st["A"] - st["L"]))) < 1
    o2, h2, l2, c2 = _path([40000, 47060, 37837, 46900])            # 彈回超過 9 成＝多方變強，不是做空位置
    assert F.setup_at(F.pivots(h2, l2, c2), h2, l2, len(c2) - 1) is None


def test_signals():
    o = np.array([100, 100, 100, 100.0]); h = np.array([101, 101, 101, 101.0]); l = np.array([99, 99, 99, 99.0]); c = np.array([100, 100, 100.5, 99.5])
    o[3], h[3], l[3], c[3] = 98.0, 98.5, 96.0, 96.5                   # 開盤 98 < 前收 100.5 × 0.99＝跳空向下；收 96.5 跌破前一根實體、最低＝長黑
    sg = F.signals(o, h, l, c, None, 3, -1)
    assert "gap" in sg and "long" in sg and "long_x" in sg
    o[3], h[3], l[3], c[3] = 100.5, 100.9, 97.0, 100.6                # 下影線 3.5、實體 0.1＝錘子（做多）
    assert "hammer" in F.signals(o, h, l, c, None, 3, 1)
    o[2], c[2], o[3], c[3], h[3], l[3] = 101.0, 99.0, 98.8, 101.5, 101.6, 98.7   # 前一根黑 K、今天紅 K 包住＝吞噬
    assert "engulf" in F.signals(o, h, l, c, None, 3, 1)


def test_neckline_target():
    """破底翻：前高 45,000 → 前低 40,000 → 頸線 42,000 → 破底 38,000；第二目標＝42,000＋4,000；站上頸線＝翻成功"""
    o, h, l, c = _path([43000, 45000, 40000, 42000, 38000, 42500])
    h[-1] = c[-1] = 42500.0
    piv = F.pivots(h, l, c)
    nk = F.neckline_target(piv, h, l, len(c) - 1, 42500.0)
    assert nk and nk["kind"] == "破底翻" and round(nk["neck"], -2) == 42000 and round(nk["extreme"], -2) == 38000
    assert abs(nk["t2"] - (nk["neck"] + nk["neck"] - nk["extreme"])) < 1 and round(nk["t1"], -2) == 45000
    assert nk["ok"] and "翻成功" in nk["state"]


def test_service_force_json():
    from wave import service as S
    o, h, l, c = _path([30000, 40000, 37000, 47060, 37837, 44525, 40000])
    dates = np.array([f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(len(c))])
    r = S._force(dates, o, h, l, c, float(c[-1]))
    assert r and r["legs"] and r["bt"].startswith("B186") and {"who", "pts", "ratio", "d_from", "d_to"} <= set(r["legs"][-1])
    json.dumps(r)


def _rs_data():
    import pandas as pd
    o, h, l, c = _path([10000, 11000, 10000, 11200, 10100, 11500, 10600], n=10)
    dates = pd.bdate_range("2026-01-05", periods=len(c)).strftime("%Y%m%d")
    idx = pd.DataFrame({"date": dates, "o": o, "h": h, "l": l, "c": c})
    r = np.r_[0, np.diff(np.log(c))]

    def stock(up, dn, base=50.0):
        sc = base * np.exp(np.cumsum(np.where(r > 0, up * r, dn * r)))
        return pd.DataFrame({"date": dates, "open": sc, "high": sc * 1.002, "low": sc * 0.998, "close": sc, "volume": 1000.0})
    return idx, {"STR": stock(1.4, 0.4), "WEK": stock(0.4, 1.5), "OPP": stock(-1.0, -1.0), "SAME": stock(1.0, 1.0)}


def test_rs_scan_strong_weak():
    import rs_scan as RS
    idx, prices = _rs_data()
    RS.set_index(idx)
    try:
        ix = RS._index()
        legs = RS.index_legs(ix, prices["STR"].date.iloc[-1])
        assert len(legs) == 4 and [g["d"] for g in legs] == [1, -1, 1, -1]  # 11,200→10,100→11,500→10,600 那幾段
        assert RS.classify(RS.compare(prices["STR"], legs)) == "strong"
        assert RS.classify(RS.compare(prices["WEK"], legs)) == "weak"
        assert RS.classify(RS.compare(prices["OPP"], legs)) is None          # 大盤跌它大漲＝走勢不一樣，不列
        assert RS.classify(RS.compare(prices["SAME"], legs)) is None         # 跟大盤一樣，不強也不弱
        s = RS.screen_rs_strong(prices, {"STR": "強"}, {"min_vol_lots": 0})
        w = RS.screen_rs_weak(prices, {}, {"min_vol_lots": 0})
        assert [x["stock_id"] for x in s] == ["STR"] and [x["stock_id"] for x in w] == ["WEK"]
        assert s[0]["excess"] > 0 and s[0]["beat"].endswith("/4") and "加權" in s[0]["note"]
    finally:
        RS.set_index(None)


def test_price_levels_neck():
    """觀察清單：compute_levels 多一個 neck（破底翻等幅測距），原本的目標價規則不動"""
    import pandas as pd
    from price_levels import compute_levels
    o, h, l, c = _path([43, 45, 40, 42, 38, 42.5], n=10)
    df = pd.DataFrame({"date": pd.bdate_range("2026-06-01", periods=len(c)).strftime("%Y%m%d"), "open": o, "high": h, "low": l, "close": c,
                       "volume": 1000.0})
    lv = compute_levels(df)
    nk = lv["neck"]
    assert nk and nk["kind"] == "破底翻" and abs(nk["t2"] - (nk["neck"] * 2 - nk["extreme"])) < 0.02 and len(nk["neck_date"]) == 8
    assert "target" in lv and lv["target_kind"]                       # 原本的目標價還在


def test_rs_scan_v2_rules():
    """第二版（research/force/PLAN-rs.md）：飆股＝不像、最新那段要贏、分割整檔不列、ETF 不列、要跟大盤很像（相關 ≥ 0.5）"""
    import pandas as pd
    import rs_scan as RS
    idx, prices = _rs_data()
    RS.set_index(idx)
    try:
        legs = RS.index_legs(RS._index(), prices["STR"].date.iloc[-1])
        assert all(abs(g["pct"]) >= 0.02 for g in legs)
        assert RS._judge(0.10, 0.25, "strong") == "odd"                 # 大盤漲 10%、它漲 25%（超過一倍）＝不像
        assert RS._judge(0.10, 0.15, "strong") == "ok" and RS._judge(-0.10, 0.02, "strong") == "ok"   # 漲多一點；大盤跌它小漲 2%（不太跌）
        assert RS._judge(-0.10, 0.05, "strong") == "odd"                # 大盤跌、它大漲＝錯
        assert RS._judge(0.10, 0.20, "weak") == "no" and RS._judge(-0.10, -0.25, "weak") == "odd"
        hot = prices["STR"].copy()                                      # 飆股：漲段漲 3 倍
        r = np.r_[0, np.diff(np.log(idx.c.to_numpy()))]
        sc = 50 * np.exp(np.cumsum(np.where(r > 0, 3.0 * r, 0.4 * r)))
        hot["open"], hot["high"], hot["low"], hot["close"] = sc, sc * 1.002, sc * 0.998, sc
        assert RS.classify(RS.compare(hot, legs)) is None
        sp = prices["STR"].copy()                                       # 分割：某一天收盤少一半
        k = len(sp) - 15
        for col in ("open", "high", "low", "close"):
            sp.loc[k:, col] = sp.loc[k:, col] / 2
        assert RS.compare(sp, legs)["split"] and RS.classify(RS.compare(sp, legs)) is None
        etf = {"0050": prices["STR"], "STR": prices["STR"]}
        assert [x["stock_id"] for x in RS.screen_rs_strong(etf, {}, {"min_vol_lots": 0})] == ["STR"]
        noisy = prices["STR"].copy()                                    # 每段結果一樣、但每天亂跳（不像大盤）
        rng = np.random.default_rng(1)
        z = noisy["close"].to_numpy() * np.exp(rng.normal(0, 0.03, len(noisy)))
        noisy["open"], noisy["high"], noisy["low"], noisy["close"] = z, z * 1.002, z * 0.998, z
        assert RS.corr_index(RS._index(), noisy) < 0.5 and RS.corr_index(RS._index(), prices["STR"]) > 0.9
    finally:
        RS.set_index(None)


def test_hers_arr_matches_signals():
    """研究用向量版 hers_arr 要跟網站的 signals()（跳空、長紅／長黑、錘子線任一）逐天一樣"""
    rng = np.random.default_rng(7)
    n = 400
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.015, n)))
    o = c * np.exp(rng.normal(0, 0.012, n))
    h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, 0.008, n)))
    l = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, 0.008, n)))
    o[50], c[50], h[50], l[50] = 100.0, 100.0, 101.0, 98.0               # 十字線：兩個方向的錘子線都可能
    for s in (1, -1):
        a = F.hers_arr(o, h, l, c, s)
        b = np.array([any(k in F.SIG_HERS for k in F.signals(o, h, l, c, None, t, s)) for t in range(n)])
        assert (a == b).all()
        assert 0.2 < a.mean() < 0.9


def test_retest_low_not_break_low():
    """用戶 12/14 第五版（二次確認：低不破低）：漲一段 → 第一次回檔 B1 → 反彈 → 第二次回檔 B2 比 B1 高、今天在 B2 附近＝做多的位置；破了 B1 就不算；做空反過來"""
    o, h, l, c = _path([30000, 40000, 36000, 39000, 37000])           # 回檔 0.4 倍、B2 37,000 > B1 36,000、回了反彈的 0.67 倍
    piv = F.pivots(h, l, c)
    st = F.retest_at(piv, h, l, len(c) - 1, 1)
    assert st and st["s"] == 1 and st["B2"] > st["B1"] and 0.35 < st["r1"] < 0.45 and 0.6 < st["r2"] < 0.75
    assert F.retest_at(piv, h, l, len(c) - 1, -1) is None
    o, h, l, c = _path([30000, 40000, 36000, 39000, 35500])           # 第二次回檔破了第一個低點＝不算
    assert F.retest_at(F.pivots(h, l, c), h, l, len(c) - 1, 1) is None
    o, h, l, c = _path([40000, 30000, 34000, 31000, 33000])           # 做空：跌一段 → 反彈 → 再跌 → 第二次反彈不過第一次（高不過高）
    piv = F.pivots(h, l, c)
    st = F.retest_at(piv, h, l, len(c) - 1, -1)
    assert st and st["s"] == -1 and st["B2"] < st["B1"] and abs(st["B1"] - 34000) < 100 and abs(st["B2"] - 33000) < 100


def test_retest_cap_h2():
    """第六版：中間反彈不能超過前高（做空＝下跌不能跌破前低）"""
    o, h, l, c = _path([30000, 40000, 36000, 39000, 37000])           # 反彈 39,000 < 前高 40,000：算
    piv = F.pivots(h, l, c)
    assert F.retest_at(piv, h, l, len(c) - 1, 1, cap_h2=True)
    o, h, l, c = _path([30000, 40000, 36000, 42000, 38500])           # 反彈 42,000 超過前高：不算（不加條件時算）
    piv = F.pivots(h, l, c)
    assert F.retest_at(piv, h, l, len(c) - 1, 1) and F.retest_at(piv, h, l, len(c) - 1, 1, cap_h2=True) is None
    o, h, l, c = _path([40000, 30000, 34000, 28000, 32000])           # 做空：下跌 28,000 跌破前低 30,000：不算
    piv = F.pivots(h, l, c)
    assert F.retest_at(piv, h, l, len(c) - 1, -1) and F.retest_at(piv, h, l, len(c) - 1, -1, cap_h2=True) is None
