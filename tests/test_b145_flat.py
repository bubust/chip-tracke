"""B145 她 12/3（@fanny55520 台指期）：
- 60 分 (3) 到 42,343，從 42,343 起算 (4)：42,343→41,373→42,541（穿頭 b）→40,828（破底 c）＝擴張平台落底候選 → 新一輪 60 分推升
  站穩 41,685（B→C 0.5）、回吐守 41,564～41,650 頂底互換帶，往 41,887～41,992（0.618、第二道牆）、42,169 中噴位（0.786＝42,174）、42,343～42,541
- 四種候選：① (4) 換手驗 (5) ② 42,541＝(3)-2-b ③ (4) 還在箱內換手 ④ 五波 c 浪收尾（35,933→39,688、38,465→41,489、40,965→42,541 依序縮短）
- 引擎 v6 R12 exp_flat（只看轉折）；R11 遇到穿頭改用 T 之前的回檔
python -m pytest tests/test_b145_flat.py -q（不連網）"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stock_wave as W  # noqa: E402
import test_b123_two_walls as X  # noqa: E402
from test_b142_bms import _pv  # noqa: E402
from wave import scenario as SC, service as SV  # noqa: E402

P60 = [33719, 40900, 36500, 38489, 35933, 39688, 38465, 42343, 41373, 42541, 40828, 42286]
P30 = [40900, 37730, 38890, 36500, 38489, 35933, 36994, 35966, 39688, 38801, 39444, 38465, 40855, 40256, 41489, 40906, 42343, 41373, 42237,
       41656, 42541, 40954, 41462, 40828, 41564, 41130, 42088, 41660, 42295]
P15 = [39380, 39011, 40855, 40227, 41305, 40860, 41489, 40906, 41292, 40956, 41329, 40965, 42343, 41471, 41891, 41373, 42158, 41716, 42237,
       41656, 42541, 41794, 42084, 41156, 41462, 40828, 41564, 41130, 42088, 41660, 42295]


def test_r12_exp_flat_her_1203():
    fl = SC.exp_flat(_pv(P60, first="L"))
    assert (fl["T"], fl["A"], fl["B"], fl["C"], fl["d"]) == (42343, 41373, 42541, 40828, 1) and fl["after"]
    assert [abs(fl["r"][k] - x) < 1 for k, x in ((0.5, 41685), (0.618, 41887), (0.786, 42174))] == [True] * 3   # 她 41,685、41,887、42,169
    t = SC.flat_text(fl, 42200.0)
    assert "42,343→41,373→42,541（穿頭）→40,828（破底）" in t and "已經站穩 0.5 41,684" in t and "跌破 40,828＝(4) 還沒走完" in t
    assert SC.exp_flat(_pv(P60[:-1], first="L"))["after"] is False   # C 是最後一點也算
    assert SC.exp_flat(_pv(P60, first="L"), guard=40900.0) is None     # C 碰到不能碰的價＝重疊


def test_r12_not_flat():
    assert SC.exp_flat(_pv([42343, 41373, 42200, 40828, 42286], first="H")) is None    # B 沒穿頭
    assert SC.exp_flat(_pv([42343, 41373, 42900, 40828, 42286], first="H")) is None    # 穿頭太多（> 0.382 倍 a）＝新一段
    assert SC.exp_flat(_pv([42343, 41373, 42541, 41500, 42286], first="H")) is None    # C 沒破底


def test_r11_cap_skips_overthrow():
    """極值 42,541 只是穿頭：第 4 浪改用 42,343 之前的回檔 40,906（不是 41,656）"""
    bm = SC.big_mid_small(_pv(P30), 35933.0, 39688.0, 38465.0, 1, ref_len=7181.0, cap=42343.0)
    assert bm["pts"] == [35933, 39688, 38465, 41489, 40906, 42541] and bm["legs"] == [3755, 3024, 1635] and bm["shrink"] and bm["cap"] == 42343
    assert "42,343 之後只是穿頭" in SC.bms_text(bm, 42200.0)
    bm0 = SC.big_mid_small(_pv(P30), 35933.0, 39688.0, 38465.0, 1, ref_len=7181.0)
    assert bm0["legs"] == [3755, 3878, 885] and not bm0["shrink"] and bm0["cap"] is None   # 沒給 cap＝照舊（最後一個回檔 41,656）


def test_box_legs_flat_her_numbers():
    """舊版：小＝40,965→42,541（她 ④）、頂底互換帶 41,564～41,656（她 41,564～41,650）"""
    waves = {"intra30": {"pivots": _pv(P30[:-1]), "tentative": {"p": P30[-1], "t": "H"}}}
    box = {"top": 40900.0, "lo": 35933.0, "hi": 39688.0, "c3": 38465.0}
    out = SV._box_legs(waves, _pv(P15), box, 33719.0, _pv(P60, first="L"))
    f = out["flat"]
    assert (f["T"], f["B"], f["C"]) == (42343, 42541, 40828) and f["zone"] == [41564, 41656]
    assert out["bms"]["pts"] == [35933, 39688, 38465, 41489, 40965, 42541] and out["bms"]["legs"] == [3755, 3024, 1576] and out["bms"]["shrink"]
    assert out["swap"] == 40860


def _frame(price):
    t = W.structure(W.merge_pause(X.DAILY), X.H60 + [{"p": 42541, "t": "H"}], price, 41800.0, 41000.0, X.LB, full=17015.0)
    fl = SC.exp_flat(_pv(P60, first="L"))
    box = {"top": 40900.0, "lo": 35933.0, "hi": 39688.0, "floor": 38465.0, "pierce": None, "c3": 38465.0, "brk": 42541.0, "swap": 40860.0,
           "bms": {"pts": [35933.0, 39688.0, 38465.0, 41489.0, 40965.0, 42541.0], "legs": [3755.0, 3024.0, 1576.0], "shrink": True, "merged": 4076.0},
           "flat": {**fl, "zone": [41564.0, 41656.0]}}
    fr = W.big_frame(t, price, 17015.0, lows=[31740.0, 39442.0], leg=(38465.0, 42541.0), box=box)
    c = W.plan_card({**t, "frame": fr}, price)
    p60 = [{"p": p, "t": tt} for p, tt in ((44824, "H"), (33719, "L"), (40900, "H"), (35933, "L"), (39688, "H"), (38465, "L"), (42541, "H"))]
    c["tfs"] = W.frame_tfs(fr, price, {"60m": p60, "15m": _pv(P15)}, {"15m": 42160.0})
    return fr, W.frame_views(c, fr, price)


def test_old_version_1203_four_candidates():
    fr, v = _frame(42200.0)
    assert fr["box"]["state"] == "up" and "(4) 擴張平台 42,343→41,373→42,541→40,828 落底候選" in fr["status"]
    ln = next(x for x in fr["lines"] if x.startswith("60 分四種候選（她 12/3）"))
    assert "40,965→42,541（3,755／3,024／1,576 點）依序縮短" in ln and "41,564～41,656 頂底互換帶" in ln and "中噴位 42,174" in ln
    g = v["60m"]
    assert [s_["title"] for s_ in g["scen"]] == ["① (4) 換手、驗 (5)", "② 42,541＝(3)-2-b", "③ 震盪：(4) 還在走", "④ 空方：c 浪收尾"]
    assert [s_["now"] for s_ in g["scen"]] == [True, False, False, False]
    assert (g["tiles"]["up"]["price"], g["tiles"]["down"]["price"], g["tiles"]["stop"]["price"]) == (42343, 41564, 40828)
    assert v["15m"]["tiles"]["stop"]["price"] == 40828
    assert [s_["title"] for s_ in v["1d"]["scen"]] == ["① 5 波推動", "② 三段式 a-b-c"]   # 日線照 12/2


def test_old_version_1203_price_moves():
    _, v = _frame(41394.0)                                            # 她 09:42：還沒站穩 41,685 → ③
    g = v["60m"]
    assert [s_["now"] for s_ in g["scen"]] == [False, False, True, False] and abs(g["tiles"]["up"]["price"] - 41685) < 1
    _, v = _frame(40700.0)                                            # 跌破 40,828 → ④；下方、改判換成 39,688
    g = v["60m"]
    assert g["scen"][3]["now"] and g["tiles"]["down"]["price"] == 39688 and g["tiles"]["stop"]["price"] == 39688
