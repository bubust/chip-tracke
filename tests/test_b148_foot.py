"""B148 她 12/3 晚、12/4 早（@fanny55520）：擴張平台走完後右腳 41,033 墊高、再攻 42,440；40,828 跟 40,900 重疊＝還在 35,933 起這段內部；日線三種切法
python -m pytest tests/test_b148_foot.py -q（不連網）"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stock_wave as W  # noqa: E402
import test_b123_two_walls as X  # noqa: E402
from test_b142_bms import _pv  # noqa: E402
from wave import scenario as SC  # noqa: E402

P60 = [33719, 40900, 36500, 38489, 35933, 39688, 38465, 42343, 41373, 42541, 40828, 42295, 41033, 42440]


def test_r12_scan_keeps_flat_after_more_pivots():
    pv = _pv(P60, first="L")
    assert SC.exp_flat(pv) is None                                     # 舊寫法只看最後五點＝認不得
    fl = SC.exp_flat(pv, scan=True)
    assert (fl["T"], fl["B"], fl["C"], fl["foot"], fl["hi_after"]) == (42343, 42541, 40828, 41033, 42440)
    t = SC.flat_text(fl, 42252.0)
    assert "右腳 41,033 墊高 205 點、彈到 42,440，再攻前高 42,541" in t
    assert SC.exp_flat(_pv(P60 + [40700], first="L"), scan=True) is None or \
        SC.exp_flat(_pv(P60 + [40700], first="L"), scan=True)["C"] != 40828   # 破了 C＝這個平台不算了


def test_r13_grp_check():
    g = SC.grp_check(33719.0, 40900.0, 35933.0, 42541.0, _pv(P60, first="L"))
    assert (g["drop"], g["w2"], g["frac"], g["overlap"], g["inside"]) == (1713, 4967, 0.345, True, True)
    t = SC.grp_text(g)
    assert "只有第 2 段 40,900→35,933（4,967 點）的 34%、而且跌進第 1 段頂 40,900（重疊）＝還在 35,933 起這一段裡面" in t
    assert SC.grp_check(33719.0, 40900.0, 35933.0, 42541.0, _pv(P60[:10] + [39500, 41000], first="L"))["inside"]   # 跌進 40,900＝重疊
    g2 = SC.grp_check(100.0, 150.0, 130.0, 200.0, _pv([100, 150, 130, 200, 170, 190], first="L"))   # 回落 30 點＝第 2 段 1.5 倍、沒重疊
    assert g2["frac"] == 1.5 and not g2["overlap"] and not g2["inside"] and "可以當大一級的第 4 段" in SC.grp_text(g2)


def _views(price):
    t = W.structure(W.merge_pause(X.DAILY), X.H60 + [{"p": 42541, "t": "H"}], price, 41800.0, 41000.0, X.LB, full=17015.0)
    fl = SC.exp_flat(_pv(P60, first="L"), scan=True)
    box = {"top": 40900.0, "lo": 35933.0, "hi": 39688.0, "floor": 38465.0, "pierce": None, "c3": 38465.0, "brk": 42541.0, "swap": 40860.0,
           "bms": {"pts": [35933.0, 39688.0, 38465.0, 41489.0, 40965.0, 42541.0], "legs": [3755.0, 3024.0, 1576.0], "shrink": True, "merged": 4076.0},
           "flat": {**fl, "zone": [41564.0, 41656.0]}}
    fr = W.big_frame(t, price, 17015.0, lows=[31740.0, 39442.0], leg=(38465.0, 42541.0), box=box)
    c = W.plan_card({**t, "frame": fr}, price)
    p60 = [{"p": p, "t": tt} for p, tt in ((44824, "H"), (33719, "L"), (40900, "H"), (35933, "L"), (39688, "H"), (38465, "L"), (42541, "H"))]
    c["tfs"] = W.frame_tfs(fr, price, {"60m": p60, "15m": p60[-3:]}, {"15m": 42177.0})
    return fr, W.frame_views(c, fr, price)


def test_old_version_1204():
    fr, v = _views(42252.0)
    assert "右腳 41,033 墊高、再攻箱頂 42,541" in fr["status"]
    assert any(x.startswith("日線三種切法（她 12/4）") for x in fr["lines"]) and any(x.startswith("60 分（她 12/4）") for x in fr["lines"])
    d = v["1d"]
    assert [s_["title"] for s_ in d["scen"]] == ["① 主追蹤：5-1-3", "② 保留：5-1-2-B 穿頭", "③ 並存：整組 5-1-1"]
    assert (d["tiles"]["up"]["price"], d["tiles"]["down"]["price"]) == (42541, 40828)
    g = v["60m"]
    assert [s_["title"] for s_ in g["scen"]] == ["① 小 (4) 完、補小 (5)", "② (3) 延伸、(3)-3", "③ 高檔箱內洗"] and g["scen"][0]["now"]
    assert (g["tiles"]["up"]["price"], g["tiles"]["down"]["price"], g["tiles"]["stop"]["price"]) == (42541, 41033, 40828)
    _, v = _views(40950.0)                                            # 跌破右腳、還在箱底上＝③
    assert v["60m"]["scen"][2]["now"] and v["60m"]["tiles"]["down"]["price"] == 40828
