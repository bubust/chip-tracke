"""B222 她 12/23 早：40,074 下跌這組的 (4) 反彈三層＋40,111 起的震盪整理（舊版、引擎 R20 共用 fourth_leg）
python -m pytest tests/test_b222_her1223.py -q（不連網）"""
import stock_wave as SW
from tests.test_b185_c4 import H, L, REL, T12, _p
from tests.test_b201_her1217 import LONG
from wave import scenario as SC
from wave import service as S

# 正式站 12/23 08:54 的 60／30／15 分轉折
P60 = LONG[:-1] + _p([(40111, H), (38400, L), (39766, H), (39056, L), (40074, H), (39276, L), (39850, H), (38053, L), (38618, H)])
P30 = _p([(39056, L), (40074, H), (39514, L), (39916, H), (39276, L), (39850, H), (38053, L), (38502, H), (38123, L), (38618, H)])
P15 = _p([(39392, L), (39649, H), (38743, L), (39038, H), (38053, L), (38502, H), (38123, L), (38618, H)])


def _frame(px):
    waves = {"intra": {"pivots": P60}, "intra15": {"pivots": P15}, "intra30": {"pivots": P30}}
    return SW.bb_frame(T12, px, 37694, sub=S._bb_sub(waves, 42587.0, px, REL), mother=17015.0, ma5=38982.0)


def test_fourth_leg_is_her_levels_and_mirrors():
    r = SC.fourth_leg(P30, 1)
    assert (r["H0"], r["H2"], r["L3"]) == (40074, 39916, 38053)            # 最近的低點 38,123 只是墊高的那個，要往回走到 38,053
    assert [round(x) for x in r["z"][0.382]] == [38765, 38825] and [round(x) for x in r["z"][0.5]] == [38984, 39064]
    m = SC.fourth_leg([{"p": 90000 - q["p"], "t": H if q["t"] == L else L} for q in P30], -1)
    assert m["H0"] == 90000 - 40074 and round(m["z"][0.382][1]) == 90000 - 38765
    assert SC.fourth_leg(P30[:2], 1) is None


def test_old_version_follows_her_1223():
    fr = _frame(38800.0)
    on = fr["sub"]["five"]["bend"]["on"]
    assert on["fix"] == {"H": 40111, "a": 38400, "b": 40074, "c": 38053} and on["hh"][1] == 40111   # 不是最近的小高點 38,618
    txt = fr["status"] + "\n".join(fr["lines"])
    assert "38,765～38,825" in txt and "做法（她 12/23 早）" in txt
    assert "還在走，等幅 1 倍" not in txt and "先走 B-c-1" not in txt       # 40,111 已經過了，舊話要拿掉
    v = SW.bb_tfs(fr, 38800.0, {"15m": P15, "30m": P30, "60m": P60[-8:]})
    assert len({x["plays"][0]["t"] for x in v.values()}) == 3
    for x in v.values():
        t = x["tiles"]
        assert t["down"]["price"] == 38053 < t["stop"]["price"] < t["up"]["price"]
        assert "轉浪線" not in x["plays"][-1]["t"]
    assert "先不進" in SW.bb_tfs(_frame(37900.0), 37900.0, {"15m": P15})["15m"]["plays"][0]["t"]


def test_her_post_1223():
    her = SW.her_brief(38800.0, [])
    assert her["date"] == "12/23 早" and her["dir"] == 0 and her["fail"] == 38053 and "38,985～39,064" in her["act"]


def test_after_38053_broken():
    """B224 12/23 10:07：最低 37,833 已破 38,053，不能再講「B-c-1 推升中」「站上 38,825 進」"""
    p30 = P30[:-1] + _p([(39094, H), (38021, L)])
    waves = {"intra": {"pivots": P60[:-1] + _p([(39094, H)])}, "intra15": {"pivots": P15}, "intra30": {"pivots": p30}}
    fr = SW.bb_frame(T12, 37884.0, 37694, sub=S._bb_sub(waves, 42587.0, 37884.0, REL), mother=17015.0, ma5=38799.0)
    assert fr["sub"]["five"]["bend"]["on"]["low5"] == 37884
    v = SW.bb_tfs(fr, 37884.0, {"15m": P15, "30m": p30, "60m": P60[-8:]})
    for x in v.values():
        t, q = x["plays"][0]["t"], x["tiles"]
        assert "已跌破 38,053" in t and "推升中" not in t
        assert q["down"]["price"] < q["stop"]["price"] == 38053 < q["up"]["price"]
    assert len({x["plays"][0]["t"] for x in v.values()}) == 3
    assert "(5) 破底中" in fr["status"] and "38,765～38,825" not in fr["status"]
