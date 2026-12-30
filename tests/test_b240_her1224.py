"""B240 她 12/24：37,272 起向上脈動、三道分歧（舊版）
python -m pytest tests/test_b240_her1224.py -q（不連網）"""
import stock_wave as SW
from tests.test_b185_c4 import H, L, REL, T12, _p
from tests.test_b201_her1217 import LONG
from wave import service as S

# 正式站 12/24 12:03 的 60／30／15 分轉折
P60 = LONG[:-1] + _p([(40111, H), (38400, L), (39766, H), (39056, L), (40074, H), (39276, L), (39850, H), (38053, L), (39094, H), (37272, L), (38471, H)])
P30 = _p([(38502, H), (38123, L), (39094, H), (37503, L), (37943, H), (37305, L), (37790, H), (37272, L), (37915, H), (37515, L), (38203, H), (37777, L), (38471, H)])
P15 = _p([(37272, L), (37922, H), (37515, L), (38203, H), (37777, L), (38265, H), (37942, L), (38471, H), (38057, L)])


def _frame(px, live_lo=None):
    sub = S._bb_sub({"intra": {"pivots": P60}, "intra15": {"pivots": P15}, "intra30": {"pivots": P30}}, 42587.0, px, REL)
    if live_lo:
        sub["live_lo"] = live_lo
    return SW.bb_frame(T12, px, 37694, sub=sub, mother=17015.0, ma5=38607.0)


def test_three_forks_from_pivots():
    fr = _frame(38060.0)
    on = fr["sub"]["five"]["bend"]["on"]
    assert on["fix"] == {"H": 40111, "a": 38400, "b": 40074, "c": 37272} and "leg4" not in on
    u = on["up3"]
    assert round(u["r5"]) == 38673 and [round(x) for x in u["D1"]] == [39004, 39094]
    assert [round(x) for x in u["D2"]] == [40040, 40111] and [round(x) for x in u["D3"]] == [41992, 42587]
    txt = fr["status"] + "\n".join(fr["lines"])
    assert "37,272 起向上脈動" in txt and "核心滿足區 37,528" not in txt and "先當 (4)" not in txt


def test_each_timeframe_has_its_own_fork():
    v = SW.bb_tfs(_frame(38060.0), 38060.0, {"15m": P15, "30m": P30, "60m": P60[-8:]})
    e = {k: x["tiles"]["stop"]["price"] for k, x in v.items()}
    assert [round(e[k]) for k in ("15m", "30m", "60m")] == [38400, 39094, 40111]
    for x in v.values():
        assert x["tiles"]["down"]["price"] < x["tiles"]["stop"]["price"] < x["tiles"]["up"]["price"] and "同類進場" not in x["plays"][0]["t"]
        assert "整理走完、37,272 起往上推" in x["plays"][-1]["t"]


def test_break_37272_drops_the_view():
    on = _frame(37200.0, 37200.0)["sub"]["five"]["bend"]["on"]
    assert "up3" not in on and on["low5"] == 37200


def test_first_fork_does_not_drift_with_new_highs():
    """B274：37,272 之後創新高，第一道分歧上緣還是 39,094（以前會跟著新高跑，正式站 12/29 出現過 39,279）"""
    q = P60 + _p([(37777, L), (39279, H), (38900, L)])
    sub = S._bb_sub({"intra": {"pivots": q}, "intra15": {"pivots": P15}, "intra30": {"pivots": P30}}, 42587.0, 38950.0, REL)
    u = SW.bb_frame(T12, 38950.0, 37694, sub=sub, mother=17015.0, ma5=38607.0)["sub"]["five"]["bend"]["on"]["up3"]
    assert [round(x) for x in u["D1"]] == [39004, 39094]


def test_her_post_1230():
    her = SW.her_brief(38709.0, [])
    assert her["date"].startswith("12/30") and her["dir"] == 0 and "39,303" in her["act"] and "warn" not in her
    b = [{"time": 1798600000, "low": 38500.0, "high": 38800.0}]
    assert "跌破她寫的夜盤低點 38,613" in SW.her_brief(38550.0, b)["warn"]
