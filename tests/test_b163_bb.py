"""B163 她 12/8「日線雙軌：B 波反覆震盪 vs C-3 主跌」：舊版 bb_frame／bb_card、引擎 v8 R14 abc_pull"""
import stock_wave as SW
from wave import scenario as SC

# 她 12/8 那一刻的日線結構：33,719→40,900→35,933→42,587，更大一段從 50,265 下來；T 之前最後一個日線低點 37,694
T12 = {"dir": 1, "case": "3", "full": 50265.0, "big": {"T": 33719.0, "L1": 40900.0, "H2": 35933.0, "ext": 42587.0}, "rebound": 38326.0}


def test_bb_frame_her_levels():
    fr = SW.bb_frame(T12, 38534, 37694)
    assert fr and fr["kind"] == "bb"
    assert round(fr["z5"]) == 38153 and round(fr["z618"]) == 37107          # 核心區 38,153～37,107
    assert fr["sup"] == 37694 and fr["neck"] == 37694                       # 含 37,694 支撐；反抽要站回 37,694
    assert fr["H2"] == 35933                                                # 前波內部起漲底線
    assert round(fr["w"][0.382]) == 40040                                   # 站回 40,040＝空方威脅大降
    assert fr["state"] == "first"                                           # 38,534 還在核心區上面
    txt = "\n".join(fr["lines"])
    for s in ("38,153～37,107", "35,933", "37,694", "40,040", "C-3", "B-b"):
        assert s in txt


def test_bb_states():
    assert SW.bb_frame(T12, 37800, 37694)["state"] == "core"
    assert SW.bb_frame(T12, 36500, 37694)["state"] == "deep"
    assert SW.bb_frame(T12, 35500, 37694)["state"] == "break"
    assert SW.bb_frame(T12, 40500, 37694) is None                          # 壓回不到 0.236 倍，還不用這套
    assert SW.bb_frame({**T12, "full": 42000.0}, 38534, 37694) is None      # 上面沒有更大一段的高點
    assert SW.bb_frame(T12, 38534, 39500)["sup"] is None                    # 前低不在核心區附近就不列


def test_bb_card_views():
    fr = SW.bb_frame(T12, 38534, 37694)
    c = SW.bb_card(fr, 38534)
    assert c["tiles"]["down"]["price"] == 38153 and c["tiles"]["stop"]["price"] == 35933
    assert round(c["tiles"]["up"]["price"]) == 40040
    v = c["views"]["1d"]
    assert [s["now"] for s in v["scen"]] == [True, False]
    assert "35,933" in c["flip"] and "37,694" in c["flip"]
    assert SW.plan_card({**T12, "bb": fr}, 38534)["views"]["1d"]["where"] == v["where"]


def _q(p, t, i):
    return {"p": p, "t": t, "i": i}


def test_r14_abc_pull_reverse_leg():
    st = {"T": _q(50265, "H", 0), "L1": _q(37694, "L", 1), "H2": _q(44911, "H", 2), "X": _q(33719, "L", 3), "d": -1, "rb": 42587.0, "beyond": True}
    ab = SC.abc_pull(st, None, 38887, base=35933)
    assert ab and ab["d"] == 1 and ab["T"] == 33719 and ab["X"] == 42587
    assert round(ab["z5"]) == 38153 and round(ab["z618"]) == 37107 and ab["neck"] == 37694 and round(ab["relief"]) == 40040
    assert ab["state"] == "first"
    t = SC.abc_text(ab, 38887)
    assert "B-b" in t and "C-3" in t and "35,933" in t
    assert SC.abc_pull(st, None, 38887, base=None) is None                  # 沒有內部起漲底線不判
    assert SC.abc_pull(st, None, 41500, base=35933) is None                 # 壓回不到 0.236 倍
    sc = SC.abc_scen(ab, 35000)
    assert [s["now"] for s in sc] == [False, True]


def test_r14_with_alt():
    st = {"T": _q(50265, "H", 0), "L1": _q(37694, "L", 1), "H2": _q(44911, "H", 2), "X": _q(33719, "L", 3), "d": -1, "rb": 42587.0, "beyond": True}
    alt = {"T": _q(33719, "L", 3), "L1": _q(40900, "H", 4), "H2": _q(35933, "L", 5), "X": _q(42587, "H", 6), "d": 1}
    ab = SC.abc_pull(st, alt, 37800)
    assert ab["A"] == 40900 and ab["base"] == 35933 and ab["state"] == "core"


def test_box_gone_drops_stale_box_cards():
    """用戶 12/8「失效就拿掉」：反向段衝出過箱頂（42,587 ＞ 40,900）又跌回箱內，箱體卡不再列"""
    r7 = {"箱頂": 40900.0, "箱底": 35933.0, "出箱門": 39688.0, "結構底線": 38465.0}
    assert SC.box_gone(r7, 42587)
    assert not SC.box_gone(r7, 40950)                                       # 只刺過一點點不算
    st = {"T": _q(50265, "H", 0), "L1": _q(37694, "L", 1), "H2": _q(44911, "H", 2), "X": _q(33719, "L", 3), "d": -1, "rb": 42587.0, "beyond": True}
    lv = [{"p": v, "rule": "R7", "note": k} for k, v in r7.items()]
    pl = SC.plan(st, 39052, lv)
    assert pl["state"] != "箱體" and not any(s["title"] in ("出箱", "箱內輪動", "底線斷裂", "跌破箱底") for s in pl["scen"])
    assert SC.plan({**st, "rb": 40500.0}, 39052, lv)["state"] == "箱體"     # 還沒突破過：箱體照樣列
    assert "箱體" not in SC.describe(st, 39052, lv)


def test_b174_each_timeframe_its_own_view():
    """用戶 12/10「每個時間的分析好像都一樣？」：15／30／60 分、週 K 用自己的轉折，不再全部退回日 K"""
    fr = SW.bb_frame(T12, 38983, 37694)
    piv = {"15m": [{"p": 38600, "t": "L"}, {"p": 39100, "t": "H"}, {"p": 38700, "t": "L"}, {"p": 39050, "t": "H"}, {"p": 38800, "t": "L"}],
           "60m": [{"p": 42587, "t": "H"}, {"p": 38326, "t": "L"}, {"p": 39845, "t": "H"}, {"p": 38500, "t": "L"}]}
    v = SW.bb_tfs(fr, 38983, piv, {"15m": 38900})
    assert set(v) == {"15m", "60m"}
    assert v["15m"]["where"].startswith("15 分") and v["15m"]["where"] != v["60m"]["where"]
    assert v["15m"]["tiles"]["up"]["price"] == 39050 and v["15m"]["tiles"]["down"]["price"] == 38800
    assert v["60m"]["tiles"]["up"]["price"] == 39845 and v["60m"]["tiles"]["down"]["price"] == 38500
    assert v["60m"]["tiles"]["stop"]["price"] == round(fr["z5"], 2)                 # 改判照日線（現價在核心區上面＝核心區上緣）
    assert "反彈" in v["60m"]["where"] and "B-b-a" in v["60m"]["where"]


def test_b176_bb_c_running():
    """她 12/11：B-b-a 42,587→38,281、B-b-b →39,736，跌破 38,281＝B-b-c 進行中；破位區＝核心區 0.618 37,107 跟 B-b-c＝0.618 倍 B-b-a 37,075"""
    fr = SW.bb_frame(T12, 36898, 37694, sub={"a": 38281, "b": 39736})
    sb = fr["sub"]
    assert sb["run"] and round(sb["c618"]) == 37075 and round(sb["dz"][0]) == 37107
    txt = "\n".join(fr["lines"])
    assert "B-b-c 進行中" in txt and "37,075" in txt and "空單續抱" in txt and "頸線 37,694" in txt
    c = SW.bb_card(fr, 36898)
    assert c["plays"][0]["tag"] == "空單續抱"
    assert round(c["tiles"]["up"]["price"]) == 37107 and c["tiles"]["down"]["price"] == 35933 and c["tiles"]["stop"]["price"] == 37694
    assert SW.bb_frame(T12, 38900, 37694, sub={"a": 38281, "b": 39736})["sub"]["run"] is False      # 還沒破 B-b-a
    v = SW.bb_tfs(fr, 36898, {"15m": [{"p": 37650, "t": "L"}, {"p": 37978, "t": "H"}, {"p": 36554, "t": "L"}, {"p": 36917, "t": "H"}, {"p": 36610, "t": "L"}]})
    assert "B-b-c 進行中" in v["15m"]["plays"][2]["t"]


def test_b176_sub_points_ignore_small_first_swing():
    """正式站 60 分轉折比較細：42,587 之後先有 40,408→41,176 小波，B-b-a 要取主要的那段 38,281、B-b-b＝39,736"""
    from wave import scenario as SC
    H, L = "H", "L"
    fine = [{"p": 35933, "t": L}, {"p": 42587, "t": H}, {"p": 40408, "t": L}, {"p": 41176, "t": H}, {"p": 38326, "t": L}, {"p": 39391, "t": H},
            {"p": 38281, "t": L}, {"p": 39736, "t": H}, {"p": 38615, "t": L}, {"p": 39433, "t": H}, {"p": 36554, "t": L}]
    assert SC.bb_sub_points(fine, 42587) == {"a": 38281, "b": 39736, "broke": True}
    coarse = [{"p": 35933, "t": L}, {"p": 42587, "t": H}, {"p": 38281, "t": L}, {"p": 39736, "t": H}, {"p": 36554, "t": L}]
    assert SC.bb_sub_points(coarse, 42587) == {"a": 38281, "b": 39736, "broke": True}
    on_1210 = fine[:8]                                                        # 12/10：還在 B-b-b（最低還是 38,281）
    assert SC.bb_sub_points(on_1210, 42587) == {"a": 38281, "b": 39736, "broke": False}
    on_1209 = fine[:7]                                                        # 12/9：剛做 38,281，還沒有 b
    assert SC.bb_sub_points(on_1209, 42587) == {"a": 38281, "b": None, "broke": False}
