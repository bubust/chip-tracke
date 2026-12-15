"""B190 她 12/15 晚「B-B 有機會在 35,783 走完、35,933 試多卡位 B-C」：舊版照她更新（刺破多方大牆又站回）＋B-C 三層目標
python -m pytest tests/test_b190_bend.py -q（不連網）"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stock_wave as SW  # noqa: E402
from wave import scenario as SC  # noqa: E402
from tests.test_b185_c4 import H, L, REL, SITE, T12, _p  # noqa: E402

# 正式站 12/15 21:35 的 60 分轉折：c-4 37,829 → 36,987 → 37,719 → 35,783（暫定；刺破底線 35,933）
PN = SITE[:-1] + _p([(37829, H), (36987, L), (37719, H), (35783, L)])


def _frame(price, piv=PN, ma5=36913.0):
    sub = SC.bb_sub_points(piv, 42587, 1, flat=True)
    sub["five"] = SC.bbc_five(piv, 42587, 1, price, REL, strict=True)
    return SW.bb_frame(T12, price, 37694, sub=sub, mother=17015.0, ma5=ma5)


def test_bbc_five_hc5_and_r17():
    fv = SC.bbc_five(PN, 42587, 1, 36226, REL, strict=True)
    assert fv["c5"] == 35783 and fv["hc5"] == 37719
    assert round(fv["tn"][0.382]) == 38382                            # 她：B-B 回撤 0.382（38,382）


def test_old_version_follows_her_1215_night():
    fr = _frame(36226)
    txt = "\n".join(fr["lines"])
    for x in ("B-B 有機會在 35,783 走完（c-5 刺破多方大牆 35,933 又站回）", "防守拉回 35,933", "突破 60 分 36,523 一帶", "收復日線 5T 36,913",
              "B-B 回撤 0.382 38,382", "日線站回 5T 36,913 之上，才更確認 35,783＝B-B 終點",
              "B-A 33,719→42,587、B-B 42,587→35,783", "前置檢驗帶 39,171～40,217", "保守滿足／弱 C 警戒帶 41,131～41,992",
              "平台等高至微穿頭）42,587～43,944", "做法（她 12/15 晚）"):
        assert x in txt, x
    assert "做法（她 12/15）：" not in txt
    c = SW.bb_card(fr, 36226)
    assert [p["tag"] for p in c["plays"]] == ["卡位 B-C", "B-c-1", "B-B 確認", "B-C 三層"]
    assert round(c["tiles"]["up"]["price"]) == 36523 and c["tiles"]["down"]["price"] == 35933
    assert "日線站回 5T 36,913 之上＝更確認 35,783 是 B-B 終點" in c["flip"]


def test_pierce_then_back_below():
    """刺破底線又跌回下面：照 B187 的「已跌破多方大牆，往 T2」"""
    fr = _frame(35850)
    assert "已跌破 c-3 36,180 跟多方大牆 35,933 到 35,783" in fr["status"] and "B-B 有機會" not in fr["status"]


def test_back_below_wall_keeps_view_until_new_low():
    """12/15 23:48 跌回 35,904（她的成本 35,933 下面）：多單先保本，但 35,783 不破、B-B 終點的看法還在（不要在 35,933 上下來回翻）"""
    sub = SC.bb_sub_points(PN, 42587, 1, flat=True)
    sub["five"] = SC.bbc_five(PN, 42587, 1, 35904, REL, strict=True)
    sub["reb5"] = 36338.0                                             # 35,783 之後彈到 36,338（站回過 35,933）
    fr = SW.bb_frame(T12, 35904, 37694, sub=sub, mother=17015.0, ma5=36913.0)
    assert "回到多方大牆 35,933 下面（她的多單成本）：多單先保本" in fr["status"] and "35,783 不破" in fr["status"]
    c = SW.bb_card(fr, 35904)
    assert c["plays"][0]["tag"] == "卡位 B-C" and "先保本" in c["plays"][0]["t"]
    assert c["tiles"]["down"]["price"] == 35783 and c["tiles"]["down"]["name"] == "B-B 終點候選"
    v = SW.bb_tfs(fr, 35904, {"15m": _p([(36446, H), (36013, L), (36368, H), (35783, L), (36338, H), (35880, L)])})
    assert "反彈先看 B-c-1 36,523" in v["15m"]["plays"][0]["t"] and v["15m"]["tiles"]["stop"]["price"] == 35783
    v2 = SW.bb_tfs(fr, 35904, {"15m": _p([(36446, H), (36013, L), (36368, H), (35783, L), (36338, H)])})
    assert "跌破前低 35,783＝續弱，往 T2 35,617～35,475（跌破 35,783＝刺破失敗）" in v2["15m"]["plays"][1]["t"]


def test_frame_15m_targets_bc1():
    fr = _frame(36226)
    v = SW.bb_tfs(fr, 36226, {"15m": _p([(36446, H), (36013, L), (36368, H), (35783, L), (36338, H)])})
    assert "日線 B-B 有機會在 35,783 走完，反彈先看 B-c-1" in v["15m"]["plays"][0]["t"] and "37,538" not in v["15m"]["plays"][0]["t"]
