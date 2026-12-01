"""B142 她 12/2（@fanny55520 台指期）：
- 日線兩種數法：① 5 波推動（35,933 起第 3 段主推、守 40,900）② 三段式 a-b-c（c 進 41,992～43,944 後無力、跌破 40,900／收破 39,688＝三折結束）
- 60 分：① 第 3 浪擴延（(3)-1 38,465→41,489、(3)-2 40,965、(3)-3 主升，站穩 42,343 → 43,114～43,944；38,465→42,343＝3,878 > 3,755）
         ② 大中小收斂（3,755／3,024／1,378 一段比一段短；42,343 受阻、跌破換題線 40,860、收破 39,688 重疊）
- 引擎 v5 R11 big_mid_small（30 分轉折，只看轉折）
python -m pytest tests/test_b142_bms.py -q（不連網）"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stock_wave as W  # noqa: E402
import test_b123_two_walls as X  # noqa: E402
from wave import scenario as SC, service as SV  # noqa: E402

P30 = [40900, 37730, 38890, 36500, 38489, 35933, 36994, 35966, 39688, 38801, 39444, 38465, 40855, 40256, 41489, 40906, 42343, 41373, 42237, 41656, 42274]
P15 = [39380, 39011, 40855, 40227, 41305, 40860, 41489, 40906, 41292, 40956, 41329, 40965, 42343, 41471, 41891, 41373, 42158, 41716, 42237, 41656, 42274]


def _pv(ps, first="H"):
    t = first
    out = []
    for p in ps:
        out.append({"p": float(p), "t": t})
        t = "L" if t == "H" else "H"
    return out


def test_r11_big_mid_small_her_1202():
    """她的 30 分轉折：大 35,933→39,688、中 38,465→41,489、小 40,906→42,343（30 分；她用 15 分的 40,965）"""
    bm = SC.big_mid_small(_pv(P30), 35933.0, 39688.0, 38465.0, 1, ref_len=7181.0)
    assert bm["pts"] == [35933, 39688, 38465, 41489, 40906, 42343]
    assert bm["legs"] == [3755, 3024, 1437] and bm["shrink"] and bm["shorter"] and bm["total"] == 6410
    assert (bm["last_lo"], bm["first_hi"], bm["top"]) == (40906, 39688, 42343)
    t = SC.bms_text(bm, 42247.0)
    assert "3,755／3,024／1,437 一段比一段短" in t and "突破 42,343" in t and "跌破 40,906、收破 39,688" in t


def test_r11_not_five_when_overlap_or_short():
    """第 4 浪碰到第 1 段終點（39,688）＝不是五段；c1 之後轉折不夠也不算"""
    ov = _pv([35933, 39688, 38465, 40855, 39500, 42343])
    assert SC.big_mid_small(ov, 35933.0, 39688.0, 38465.0, 1) is None
    assert SC.big_mid_small(_pv([35933, 39688, 38465, 40855]), 35933.0, 39688.0, 38465.0, 1) is None
    assert SC.big_mid_small(_pv(P30), 35933.0, 39688.0, 38000.0, 1) is None   # 找不到第 2 段終點


def test_r11_down_wording():
    """往下的那一種：突破／跌破反過來"""
    pv = _pv([20000, 16000, 17000, 14000, 14600, 13000], first="H")
    bm = SC.big_mid_small(pv, 20000.0, 16000.0, 17000.0, -1)
    assert bm["legs"] == [4000, 3000, 1600] and bm["shrink"] and bm["d"] == -1
    t = SC.bms_text(bm, 13200.0)
    assert "跌破 13,000＝打破縮水" in t and "突破 14,600" in t


def test_box_legs_her_numbers():
    """舊版：小從 15 分最後一個回檔低點算（40,965）→ 3,755／3,024／1,378；換題線＝15 分第一次站上 40,900 之後的回測低點 40,860"""
    waves = {"intra30": {"pivots": _pv(P30[:-1]), "tentative": {"p": P30[-1], "t": "H"}}}
    box = {"top": 40900.0, "lo": 35933.0, "hi": 39688.0, "c3": 38465.0}
    out = SV._box_legs(waves, _pv(P15), box, 33719.0)
    assert out["bms"]["pts"] == [35933, 39688, 38465, 41489, 40965, 42343]
    assert out["bms"]["legs"] == [3755, 3024, 1378] and out["bms"]["shrink"] and out["bms"]["merged"] == 3878
    assert out["swap"] == 40860
    out2 = SV._box_legs(waves, _pv(P15[6:]), box, 33719.0)        # 15 分窗口看不到突破那一段 → 不給換題線
    assert "swap" not in out2 and out2["bms"]["legs"][2] == 1378


def _frame(price):
    t = W.structure(W.merge_pause(X.DAILY), X.H60 + [{"p": 42343, "t": "H"}], price, 41800.0, 41000.0, X.LB, full=17015.0)
    box = {"top": 40900.0, "lo": 35933.0, "hi": 39688.0, "floor": 38465.0, "pierce": None, "c3": 38465.0, "brk": 42343.0, "swap": 40860.0,
           "bms": {"pts": [35933.0, 39688.0, 38465.0, 41489.0, 40965.0, 42343.0], "legs": [3755.0, 3024.0, 1378.0], "shrink": True, "merged": 3878.0}}
    fr = W.big_frame(t, price, 17015.0, lows=[31740.0, 39442.0], leg=(38465.0, 42343.0), box=box)
    c = W.plan_card({**t, "frame": fr}, price)
    p60 = [{"p": p, "t": tt} for p, tt in ((44824, "H"), (33719, "L"), (40900, "H"), (35933, "L"), (39688, "H"), (38465, "L"), (42343, "H"))]
    c["tfs"] = W.frame_tfs(fr, price, {"60m": p60, "15m": _pv(P15)}, {"15m": 42168.0})
    return fr, W.frame_views(c, fr, price)


def test_old_version_1202_views():
    fr, v = _frame(42247.0)
    assert fr["box"]["state"] == "up" and fr["pull"] is None
    assert "5 波推動的第 3 段主推，還是 a-b-c 的 c 段" in fr["status"]
    ln = next(x for x in fr["lines"] if x.startswith("兩種數法（她 12/2）"))
    assert "3,755／中 3,024／小 1,378" in ln and "40,860" in ln and "43,114～43,944" in ln and "3,878 點，比第 1 浪 3,755 點長" in ln
    d = v["1d"]
    assert [s_["title"] for s_ in d["scen"]] == ["① 5 波推動", "② 三段式 a-b-c"] and d["scen"][0]["now"] and not d["scen"][1]["now"]
    assert (d["tiles"]["up"]["price"], d["tiles"]["down"]["price"], d["tiles"]["stop"]["price"]) == (42343, 40900, 39688)
    g = v["60m"]
    assert [s_["title"] for s_ in g["scen"]] == ["① 第 3 浪擴延", "② 大中小收斂"] and g["scen"][0]["now"]
    assert (g["tiles"]["up"]["price"], g["tiles"]["down"]["price"], g["tiles"]["stop"]["price"]) == (42343, 40860, 39688)
    assert v["15m"]["tiles"]["stop"]["price"] == 40860


def test_old_version_1202_fall_back():
    """跌回 40,900 下：日線換成 a-b-c（三折結束警訊）；跌破換題線 40,860：60 分換成大中小收斂；收破 39,688 以前不掉回「首次壓回」"""
    fr, v = _frame(40880.0)
    assert fr["box"]["state"] == "up" and "三折結束的警訊" in fr["status"]
    assert v["1d"]["scen"][1]["now"] and v["60m"]["scen"][0]["now"]
    fr, v = _frame(39900.0)
    assert fr["box"]["state"] == "up" and fr["pull"] is None
    assert v["60m"]["scen"][1]["now"] and v["60m"]["tiles"]["down"]["price"] == 39688
    assert v["15m"]["tiles"]["stop"]["price"] == 39688              # 換題線已經在上面 → 改判看 39,688
