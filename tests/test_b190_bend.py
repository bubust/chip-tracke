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
    """站回大牆上面：B-C 三層（她 12/15 晚）照舊；現在那句、做法、改判 B193 起照她 12/16 早"""
    fr = _frame(36226)
    txt = "\n".join(fr["lines"])
    for x in ("收復頸線 35,933（她 12/16 早②）", "35,783 是 B-B 末段的低點", "35,617～35,475 被放量貫穿、日量回 13 萬口以上＝日線 C-3 主跌",
              "B-A 33,719→42,587、B-B 42,587→35,783", "前置檢驗帶 39,171～40,217", "保守滿足／弱 C 警戒帶 41,131～41,992",
              "平台等高至微穿頭）42,587～43,944", "做法（她 12/16 早，結算日）：維持空手"):
        assert x in txt, x
    assert "做法（她 12/15）：" not in txt and "做法（她 12/15 晚）" not in txt
    c = SW.bb_card(fr, 36226)
    assert [p["tag"] for p in c["plays"]] == ["確認 B-B 終點", "三個目標", "不空", "B-C 三層"]
    assert c["plays"][0]["t"] == "收盤站上 5T 36,913 再進（確認 35,783＝B-B 終點）｜停損 35,783 下｜出 39,171～40,217"
    t = c["tiles"]                                                    # 三格＝進場／停損／出場
    assert t["lab"] == {"up": "出場", "down": "停損", "stop": "進場"}
    assert (t["stop"]["price"], t["down"]["price"], round(t["up"]["price"])) == (36913, 35783, 39171)
    assert "日線站回 5T 36,913＝確認 35,783 是日線 B-B 落底" in c["flip"]


def test_pierce_then_back_below():
    """刺破底線又跌回下面：照 B187 的「已跌破多方大牆，往 T2」"""
    fr = _frame(35850)
    assert "已跌破 c-3 36,180 跟多方大牆 35,933 到 35,783" in fr["status"] and "B-B 有機會" not in fr["status"]


def test_back_below_wall_keeps_view_until_new_low():
    """12/15 23:48 跌回 35,904（大牆 35,933 下面）：35,783 還沒破＝B-B 最後一段路、看 35,783 攻防（B193 起照她 12/16 早：①破底翻 ②收復均線）"""
    sub = SC.bb_sub_points(PN, 42587, 1, flat=True)
    sub["five"] = SC.bbc_five(PN, 42587, 1, 35904, REL, strict=True)
    sub["reb5"] = 36338.0                                             # 35,783 之後彈到 36,338（站回過 35,933）
    fr = SW.bb_frame(T12, 35904, 37694, sub=sub, mother=17015.0, ma5=36913.0)
    assert "看 35,783 攻防" in fr["status"] and "①跌破 35,783 壓測雙尺重疊區 35,617～35,475" in fr["status"]
    c = SW.bb_card(fr, 35904)
    assert [p["tag"] for p in c["plays"]] == ["35,783 攻防", "① 破底翻", "② 收復均線", "C-3"]
    assert c["tiles"]["down"]["price"] == 35783
    v = SW.bb_tfs(fr, 35904, {"15m": _p([(36446, H), (36013, L), (36368, H), (35783, L), (36338, H), (35880, L)])})
    assert v["15m"]["plays"][0]["t"] == "收復頸線 35,933 再進多（不在低點接）｜停損 35,783 下｜出 36,523 先減碼"   # 沒有 60 分均線（T1）時照舊先看 60 分 0.382
    assert v["15m"]["tiles"]["stop"]["price"] == 35933 and v["15m"]["tiles"]["down"]["price"] == 35783
    assert "跌破 35,783 先看 35,617～35,475 會不會破底翻" in v["15m"]["plays"][1]["t"]


def test_each_timeframe_has_its_own_job():
    """用戶 12/15：「每個週期的看法怎麼會都一樣，說明要怎麼進出場、簡單扼要」——15 分進場、30 分加碼、60 分 B-c-1、週 K 波段，各自的進場／停損／出場"""
    fr = _frame(36226)
    piv = {"15m": _p([(36446, H), (36013, L), (36368, H), (35783, L), (36338, H)]),
           "30m": _p([(37719, H), (36593, L), (37093, H), (35783, L), (36338, H)]),
           "60m": _p([(37829, H), (36987, L), (37719, H), (35783, L)]),
           "1wk": _p([(33719, L), (40900, H), (35933, L), (42587, H), (35783, L)])}
    v = SW.bb_tfs(fr, 36226, piv)
    want = {"15m": ("收復頸線", "已收復頸線 35,933：縮量回踩不破再進｜停損 35,783 下｜出 36,523 先減碼"),
            "30m": ("確認加碼", "站上 36,338（低點後的第一個高點）再加碼｜停損 35,783 下｜出 36,913"),
            "60m": ("B-c-1 突破", "突破 36,523 再進｜停損：跌回 35,933 下｜出 38,382（B-c-1 完成）"),
            "1wk": ("波段", "35,783 不破就抱｜站上 39,171 確認 B-C｜出 41,131～41,992、42,587～43,944")}
    for tf, (tag, t) in want.items():
        assert (v[tf]["plays"][0]["tag"], v[tf]["plays"][0]["t"]) == (tag, t), tf
        assert v[tf]["tiles"]["lab"] == {"up": "出場", "down": "停損", "stop": "進場"} and "37,538" not in v[tf]["plays"][0]["t"]
    assert len({v[tf]["plays"][0]["t"] for tf in want}) == 4          # 每個週期不一樣


def test_exit_always_above_price():
    """正式站 12/16 00:20：新低 35,730、60 分 0.382 只有 36,004，現價 36,111 已經過了 → 15 分出場跳下一關（日線 5T），不能比現價低"""
    fr = _frame(36111)
    fr["sub"]["five"]["bend"]["h60"] = 36004.28
    v = SW.bb_tfs(fr, 36111, {"15m": _p([(36446, H), (36013, L), (36368, H), (35783, L), (36338, H)])})
    assert v["15m"]["tiles"]["up"]["price"] == 36913 and "出 36,913 先減碼" in v["15m"]["plays"][0]["t"]
