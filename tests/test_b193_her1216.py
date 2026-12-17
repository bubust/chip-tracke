"""B193 她 12/16 早（結算日）「維持空手；35,730 攻防：①破底翻 ②收復均線；T1／T2／T3；35,617～35,475 放量貫穿＝C-3」：
舊版照她更新（價位從轉折、均線算）、最上面「她怎麼看」換成這篇、引擎 v13 的 30 分轉折
python -m pytest tests/test_b193_her1216.py -q（不連網）"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stock_wave as SW  # noqa: E402
from wave import brief as BR  # noqa: E402
from wave import scenario as SC  # noqa: E402
from wave import service as S  # noqa: E402
from tests.test_b185_c4 import H, L, REL, T12, _p  # noqa: E402
from tests.test_b190_bend import PN  # noqa: E402

# 正式站 12/16 08:33 快照（她發文時看得到的）：60 分 …37,719→35,783→36,448→35,730；30 分、15 分轉折
P60 = PN + _p([(36448, H), (35730, L)])
P30 = _p([(37829, H), (36987, L), (37550, H), (37023, L), (37719, H), (36593, L), (37093, H), (35783, L), (36448, H), (35730, L)])
P15 = _p([(36057, L), (36446, H), (36013, L), (36368, H), (35783, L), (36448, H), (35730, L), (36208, H), (35923, L), (36262, H), (35827, L)])
PRICE = 35827.0


def _sub(p60=P60, price=PRICE, p15=P15):
    waves = {"intra": {"pivots": p60}, "intra15": {"pivots": p15}, "intra30": {"pivots": P30}}
    sub = S._bb_sub(waves, 42587.0, price, REL)
    sub["ma60"] = (35978.0, 36004.0)                                  # 60 分 5T／12T（04:00 那根收完）
    return sub


def _frame(price=PRICE, p60=P60, p15=P15):
    return SW.bb_frame(T12, price, 37694, sub=_sub(p60, price, p15), mother=17015.0, ma5=36869.0)


def test_service_sub_points():
    sub = _sub()
    assert sub["reb5"] == 36262                                        # 低點後的 15 分反彈高（T2 下緣）
    assert sub["h30"] == 37093 == SC.h30_before_low(P30)              # 30 分：緊貼低點的是 36,448，再往前第一個更高的反彈高點
    assert sub["lo_prev"] == 35783                                     # 最低點之前最低的低點（被跌破的「失土」）


def test_her_levels_from_pivots():
    bd = _frame()["sub"]["five"]["bend"]
    assert bd["L"] == 35730 and bd["below"]
    assert tuple(round(x) for x in bd["dz"]) == (35617, 35475)         # 雙尺重疊區
    assert bd["T1"] == (35978.0, 36089.0)                              # 她 35,970～36,089（60 分 5T～最後一段 60 分跌 36,448→35,730 的 0.5）
    assert bd["T2"] == (36262.0, 36448.0)                              # 她 36,262～36,448
    assert bd["T3"] == (36869.0, 37093.0)                              # 她 36,873～37,093（日線 5T～30 分前高；她的 5T 多 4 點）
    her = [(35970, 36089), (36262, 36448), (36873, 37093)]
    for (a, b), (x, y) in zip(her, (bd["T1"], bd["T2"], bd["T3"])):
        assert abs(x / a - 1) <= 0.001 and abs(y / b - 1) <= 0.001


def test_old_version_follows_her_1216():
    fr = _frame()
    for x in ("B-B 最後一段路（末段測底、下跌動能鈍化）", "看 35,730 攻防", "①跌破 35,730 壓測雙尺重疊區 35,617～35,475",
              "15 分 K 收腳並站回 35,730＝破底翻", "②守住 35,730 拉升、收復頸線 35,933、站上 60 分 5T／12T 35,978～36,004",
              "35,617～35,475 被放量貫穿、日量回 13 萬口以上＝日線 C-3 主跌，往 33,719"):
        assert x in fr["status"], x
    txt = "\n".join(fr["lines"])
    assert "衰竭反攻目標（她 12/16 早）：T1 35,978～36,089、T2 36,262～36,448（站穩才否定擴延威脅）、T3 36,869～37,093（才確認日線 B-B 落底）" in txt
    assert "做法（她 12/16 早，結算日）：維持空手" in txt and "B-C（她 12/15 晚" in txt
    c = SW.bb_card(fr, PRICE)
    assert [p["tag"] for p in c["plays"]] == ["35,730 攻防", "① 破底翻", "② 收復均線", "C-3"]
    assert (c["tiles"]["stop"]["price"], c["tiles"]["down"]["price"]) == (36869, 35730)   # 日線：收盤站上 5T 才進、停損 35,730
    assert "T3 36,869～37,093" in c["flip"] and "會不會破底翻" in c["flip"]


def test_each_timeframe_1216():
    fr = _frame()
    v = SW.bb_tfs(fr, PRICE, {"15m": P15, "60m": P60[-6:]})
    assert v["15m"]["plays"][0]["t"] == "收復頸線 35,933 再進多（不在低點接）｜停損 35,730 下｜出 36,089 先減碼"   # 先出 T1 上緣
    assert v["60m"]["plays"][0]["tag"] == "站上 60 分均線"
    assert v["60m"]["plays"][0]["t"] == "站上 60 分 5T／12T 35,978～36,004 再進｜停損 35,730 下｜出 36,262"
    for tf in ("15m", "60m"):
        t = v[tf]["tiles"]
        assert t["down"]["price"] < PRICE < t["up"]["price"]          # 停損在下、出場在上
        assert "破底翻" in v[tf]["plays"][1]["t"]                      # 不空：跌破先看破底翻


def test_new_low_below_35730_is_bottom_reversal_watch():
    """再破新低 35,600（還沒彈回大牆）：照她 12/16 早①——壓測雙尺重疊區、收腳收復失土 35,730＝破底翻"""
    p60 = P60 + _p([(35950, H), (35600, L)])
    fr = _frame(35620, p60, P15 + _p([(35950, H), (35600, L)]))
    st = fr["status"]
    assert "已跌破 c-3 36,180 跟多方大牆 35,933 到 35,600" in st
    assert "壓測雙尺重疊區 35,617～35,475" in st and "收復失土（站回 35,730）＝破底翻" in st and "日線 C-3 主跌" in st
    assert SW.bb_card(fr, 35620)["plays"][0]["tag"] == "破底翻？"


# 她 12/16 早那篇（B193 上線時的 HER_POST；B194 換成 12/16 午後，這裡留一份原文測機制）
POST_1216 = {
    "date": "12/16 早", "cut": "2026-12-16T08:01", "dir": 0, "fail": 35475.0, "side": -1, "fail_k": "C-3 線",
    "t": "維持空手；仍視為 B-B 最後一段路（下跌動能末段鈍化、有衰竭跡象），結算日早盤看 35,730 攻防",
    "act": "①跌破 35,730 測 35,617～35,475、15 分 K 收腳收復＝破底翻 ②守住拉升、收復頸線 35,933＋60 分 5T／12T 35,970～36,001＝確認支撐；"
           "目標 T1 35,970～36,089、T2 36,262～36,448、T3 36,873～37,093（才確認 B-B 落底）",
    "fail_t": "35,617～35,475 被放量貫穿、日量回 13 萬口以上＝日線 C-3 主跌，指向 33,719",
}


def test_her_post_1216_and_badge():
    her = SW.her_brief(PRICE, [], POST_1216)
    assert her["date"] == "12/16 早" and her["dir"] == 0 and "35,730 攻防" in her["t"]
    assert "36,873～37,093" in her["act"] and her["fail_k"] == "C-3 線" and "warn" not in her
    cut = datetime(2026, 12, 16, 9, 0, tzinfo=timezone(timedelta(hours=8))).timestamp()
    her2 = SW.her_brief(35500.0, [{"time": cut, "high": 35800, "low": 35400, "close": 35500}], POST_1216)
    assert "跌破她寫的C-3 線 35,475" in her2["warn"] and "又站回" in her2["warn"]
    fx = json.loads((Path(__file__).parent / "fixtures" / "b192_tx_1216.json").read_text(encoding="utf-8"))
    b = BR.build(fx["h"], fx["l"], fx["c"], fx["price"], fx["p60"], her)
    assert b["badge"]["t"] == "✅ 都在等" and b["sys"]["dir"] == 0        # 她維持空手、系統也在等


def test_engine_v13_30m_pivots_only_from_v13():
    import numpy as np
    rng = np.random.default_rng(3)
    c = 36000 + np.cumsum(rng.normal(0, 60, 400))
    bars = [{"time": 1797000000 + i * 1800, "open": x, "high": x + 40, "low": x - 40, "close": x, "volume": 1} for i, x in enumerate(c)]
    b60 = bars[::2]
    d = np.array([36000 + 300 * np.sin(i / 7) for i in range(120)])
    args = (d + 150, d - 150, d, float(c[-1]), b60, [min(119, 60 + i // 8) for i in range(len(b60))])
    n12 = [x for x in SC.levels(*args, v=12, b15=bars, b30=bars)["levels"] if x["note"] == "30 分轉折"]
    n13 = [x for x in SC.levels(*args, v=13, b15=bars, b30=bars)["levels"] if x["note"] == "30 分轉折"]
    assert not n12 and 0 < len(n13) <= 8


def test_live_new_low_before_pivots_update():
    """正式站 12/16 08:48：開盤跌到 35,509（60 分轉折還停在 35,730）——新低用現價、失土＝35,730；
    各週期改成破底翻的進場／停損／出場，不能退回「反彈先看 37,538」那種 12/13 的舊關卡"""
    px = 35509.0
    fr = SW.bb_frame(T12, px, 37694, sub=_sub(P60, px), mother=17015.0, ma5=36800.0)
    fv = fr["sub"]["five"]
    assert fv["brk"] and fv["lo_now"] == px and fv["lost"] == 35730 and not fv.get("bend")
    assert "到 35,509" in fr["status"] and "收復失土（站回 35,730）＝破底翻" in fr["status"]
    assert "做法（她 12/16 早，結算日）：維持空手；跌破 35,730" in "\n".join(fr["lines"])
    c = SW.bb_card(fr, px)
    assert [p["tag"] for p in c["plays"]] == ["破底翻？", "收腳收復", "確認落底", "C-3"]
    assert "磨破多方大牆" not in str(c["plays"]) and "35,933 守住不破" not in str(c["plays"])
    v = SW.bb_tfs(fr, px, {"15m": P15, "30m": P30, "60m": P60[-6:]})
    assert v["15m"]["plays"][0]["t"] == "15 分 K 收腳、站回 35,730（收復失土）＝破底翻才進（不在低點接）｜停損 35,509 下｜出 35,933 先減碼"
    assert v["60m"]["plays"][0]["t"] == "收復頸線 35,933 再進｜停損 35,509 下｜出 36,448"
    for tf in ("15m", "30m", "60m"):
        t = v[tf]["tiles"]
        assert t["down"]["price"] <= px < t["stop"]["price"] < t["up"]["price"]   # 停損＝新低（現價就在低點）、進場是站回、出場在進場上面
        assert "37,538" not in str(v[tf]["plays"])


def test_live_low_from_daily_bar():
    """正式站 08:54：現價 35,587，但盤中最低 35,456（刺破 35,475）——新低、停損要用盤中最低，不是現價"""
    px = 35587.0
    sub = _sub(P60, px)
    sub["live_lo"] = 35456.0
    fr = SW.bb_frame(T12, px, 37694, sub=sub, mother=17015.0, ma5=36821.0)
    fv = fr["sub"]["five"]
    assert fv["lo_now"] == 35456 and fv["lost"] == 35730
    assert "到 35,456" in fr["status"] and "盤中已刺破 35,475" in fr["status"]
    v = SW.bb_tfs(fr, px, {"15m": P15})
    assert "停損 35,456 下" in v["15m"]["plays"][0]["t"] and v["15m"]["tiles"]["down"]["price"] == 35456

