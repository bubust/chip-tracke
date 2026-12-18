"""B194 她 12/16 午後「34,815 確立為日線 B-B 落底；B-C 以 B-A 漲幅等幅投射，兩個落點區」：
舊版照她更新（站上日線 5T＝落底確立 → B-c-1、第一／第二落點、週線上限；價位從轉折算）、最上面「她怎麼看」換成這篇、
引擎 v14（R19 B-A × 0.786／1／1.272、R14 B-A 回撤 0.886、母段 0.786）、研究資料結算日用近月
python -m pytest tests/test_b194_bc.py -q（不連網）"""
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stock_wave as SW  # noqa: E402
from wave import scenario as SC  # noqa: E402
from wave import service as S  # noqa: E402
from tests.test_b185_c4 import H, L, REL, T12, _p  # noqa: E402
from tests.test_b190_bend import PN  # noqa: E402

# 正式站 12/16 16:29 快照（她 14:59 發文後半小時）：60 分 …37,719→35,783→36,448→34,815→37,073（暫定）
P60 = PN + _p([(36448, H), (34815, L), (37073, H)])
P30 = _p([(37719, H), (36593, L), (37093, H), (35783, L), (36448, H), (35730, L), (36262, H), (34815, L), (37073, H)])
P15 = _p([(36262, H), (34815, L), (35781, H), (35453, L), (36831, H), (36515, L), (37073, H)])
PRICE = 36958.0
D5 = 36692.0                                                          # 日線 5T（快照）


def _frame(price=PRICE, ma5=D5, mon5=43329.0, p15=P15):
    waves = {"intra": {"pivots": P60}, "intra15": {"pivots": p15}, "intra30": {"pivots": P30}}
    sub = S._bb_sub(waves, 42587.0, price, REL)
    sub["ma60"] = (36125.0, 36570.0)
    sub["mon5"] = mon5
    return SW.bb_frame(T12, price, 37694, sub=sub, mother=17015.0, ma5=ma5)


def test_her_levels_from_pivots():
    bd = _frame()["sub"]["five"]["bend"]
    assert bd["L"] == 34815 and not bd["below"]
    on = bd["on"]
    her = {"r886": 34730, "eq": 43683, "w618": 43944, "w786": 46724}
    for k, v in her.items():
        assert abs(on[k] / v - 1) <= 0.001, (k, on[k])
    assert abs(on["Z1"][0] / 41785 - 1) <= 0.001 and on["Z1"][1] == 42587   # 第一落點 41,785～42,587
    assert abs(on["Z2"][0] / 43311 - 1) <= 0.001 and abs(on["Z2"][1] / 43944 - 1) <= 0.001   # 第二落點 43,311～43,944（下緣用月線 5T）
    assert abs(on["Z3"][0] / 46095 - 1) <= 0.001 and abs(on["Z3"][1] / 46724 - 1) <= 0.001   # 46,095～46,724
    assert [round(on["c1"][k]) for k in (0.382, 0.5, 0.618)] == [37784, 38701, 39618]          # 她 60 分圖的 B-B 回撤


def test_confirmed_stays_when_dipping_below_daily_5t():
    """落底確立只看轉折（低點後反彈 37,073 越過低點前的 60 分高點 36,448），盤中跌回日線 5T 下面不會翻回 12/16 早的寫法"""
    fr = _frame(price=36500.0)
    assert fr["sub"]["five"]["bend"]["on"]["hh"] == (36448.0, 37073.0)
    assert "落底確立" in fr["status"] and "衰竭反攻目標" not in "\n".join(fr["lines"])
    p = SW.bb_card(fr, 36500.0)["plays"][0]
    assert p["t"].startswith("B-B 在 34,815 落底確立：日線收盤站上 5T 36,692 再加碼")


def test_no_higher_high_keeps_1216_morning():
    """低點後的反彈還沒越過低點前的 60 分高點 36,448：照舊是 12/16 早的寫法（沒有 on）"""
    p15 = _p([(36262, H), (34815, L), (35781, H), (35453, L), (36231, H), (36015, L)])
    bd = _frame(price=36100.0, p15=p15)["sub"]["five"]["bend"]
    assert not bd.get("on") and "T1" in bd


def test_break_low_drops_confirmation():
    """跌破 34,815：沒有 bend、也就沒有落底確立"""
    fr = _frame(price=34700.0)
    assert not (fr["sub"]["five"].get("bend") or {}).get("on")


def test_old_version_follows_her_1216_pm(monkeypatch):
    monkeypatch.setitem(SW.HER_POST, "z_far", None)                     # 測自己算的第二落點（B202 起網站照她寫的）
    fr = _frame()
    st = fr["status"]
    for x in ("日線 B-B 在 34,815 落底確立（她 12/16 午後；低點後反彈到 37,073、越過低點前的 60 分高點 36,448＝高點墊高，低點守在 B-A 回撤 0.886 34,730 之上）", "先走 B-c-1（B-B 回撤 0.382／0.5／0.618 37,784／38,701／39,618）",
              "第一落點 41,785～42,587", "第二落點 43,329～43,944", "月線 5T 43,329、B-A 等幅 43,683、日線母跌段 0.618 43,944 共振",
              "漲不回 46,095～46,724"):
        assert x in st, x
    txt = "\n".join(fr["lines"])
    assert "B-C（她 12/16 午後）：B-A 33,719→42,587 漲 8,868 點、B-B 42,587→34,815（回了 B-A 的 87.6%）" in txt
    assert "衰竭反攻目標（她 12/16 早）" not in txt and "做法（她 12/16 午後）" in txt and "除非漲過 46,095～46,724" in txt
    c = SW.bb_card(fr, PRICE)
    assert [p["tag"] for p in c["plays"]] == ["B-C 起漲", "B-c-1", "兩個落點", "不空"]
    assert c["plays"][0]["t"].startswith("B-B 在 34,815 落底確立、在日線 5T 上：續抱")
    assert (c["tiles"]["down"]["price"], round(c["tiles"]["up"]["price"])) == (34815, 41785)   # 停損 34,815、出第一落點
    assert "跌破 34,815＝B-B 沒走完" in c["flip"] and "週線升格第五波" in c["flip"]


def test_each_timeframe_1216_pm():
    fr = _frame()
    v = SW.bb_tfs(fr, PRICE, {"15m": P15, "30m": P30, "60m": P60[-6:], "1wk": _p([(33719, L), (40900, H), (35933, L), (42587, H), (34815, L)])})
    assert v["15m"]["plays"][0]["t"] == "回踩日線 5T 36,692 不破再進（不追高）｜停損 34,815 下｜出 37,784 先減碼"
    assert v["60m"]["plays"][0]["tag"] == "B-c-1" and "37,784／38,701／39,618" in v["60m"]["plays"][0]["t"]
    assert "41,785～42,587（第一落點）" in v["1wk"]["plays"][0]["t"] and "漲不回 46,095～46,724" in v["1wk"]["plays"][0]["t"]
    for tf in ("15m", "30m", "60m", "1wk"):
        t = v[tf]["tiles"]
        assert t["down"]["price"] < PRICE < t["up"]["price"], tf      # 停損在下、出場在上


def test_site_month_5t_differs_from_hers(monkeypatch):
    monkeypatch.setitem(SW.HER_POST, "z_far", None)                     # 測自己算的第二落點（B202 起網站照她寫的）
    """網站自己算的月線 5T（約 43,5xx）不是她的 43,329：第二落點下緣變成等幅以下最低的那條"""
    on = _frame(mon5=43562.2)["sub"]["five"]["bend"]["on"]
    assert on["mon5"] == 43562.2 and on["Z2"] == (43562.2, 43944.43)


def test_month_ma5():
    bars = [{"time": f"2026-{m:02d}-15", "close": c} for m, c in ((7, 43678.0), (8, 45983.0), (9, 48330.0), (10, 45301.0), (11, 41282.0), (12, 37000.0))]
    assert SW.month_ma5(bars, 36915.0) == round((45983 + 48330 + 45301 + 41282 + 36915) / 5, 2)
    assert SW.month_ma5(bars[:4], 36915.0) is None


POST_1216PM = {
    "date": "12/16 午後", "cut": "2026-12-16T14:59", "dir": 1, "fail": 34815.0, "side": -1, "fail_k": "B-B 低點",
    "t": "34,815 確立為日線 B-B 終點；B-C 以 B-A 漲幅 8,868 點等幅投射（一倍 43,683），整組日線偏大區間震盪修復",
    "act": "只做 B-C 短線套利（買 0050）、一關一關看：第一落點 41,785～42,587（前高壓力／雙頂考驗）、"
           "第二落點 43,311～43,944（月線 5T 43,329、B-A 等幅 43,683、母跌段 0.618 43,944）；先等 B-c-1 走完再看 B-C-2 回多深",
    "fail_t": "B-C 結束後接 C 波下跌，除非漲過 46,000；漲不回 46,095～46,724＝週線仍是 B 波反彈",
}


def test_her_post_1216_pm():
    """她 12/16 午後那篇（B201 起 HER_POST 換成 12/17 晚，這裡照抄當時那篇測機制）"""
    her = SW.her_brief(PRICE, [], POST_1216PM)
    assert her["date"] == "12/16 午後" and her["dir"] == 1 and her["fail"] == 34815 and "warn" not in her
    assert "41,785～42,587" in her["act"] and "46,000" in her["fail_t"]
    cut = datetime(2026, 12, 16, 15, 0, tzinfo=timezone(timedelta(hours=8))).timestamp()
    her2 = SW.her_brief(34900.0, [{"time": cut, "high": 35300, "low": 34700, "close": 34900}], POST_1216PM)
    assert "跌破她寫的B-B 低點 34,815" in her2["warn"] and "又站回" in her2["warn"]


def test_engine_v14_bc_projection_only_from_v14():
    """R19 B-A 等幅投射（0.786／1／1.272）、R14 0.886、母段 0.786 只在 v14 起出現"""
    ab = {"d": 1, "T": 33719.0, "X": 42587.0, "mT": 50265.0, "mX": 33719.0}
    assert round(ab["X"] - 0.886 * (ab["X"] - ab["T"])) == 34730
    assert round(ab["mX"] + 0.786 * (ab["mT"] - ab["mX"])) == 46724
    rng = np.random.default_rng(5)
    d = 36000 + np.cumsum(rng.normal(0, 200, 200))
    args = (d + 150, d - 150, d, float(d[-1]))
    n12 = [x for x in SC.levels(*args, v=12)["levels"] if "0.886" in x["note"] or "等幅投射" in x["note"] or "1.272" in x["note"]]
    assert not n12


def test_settle_fix_uses_expiring_month(tmp_path, monkeypatch):
    """研究資料：結算日（換月那天）有正式站快照就改用近月（她看台指近全）"""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "research", "b131"))
    import run as R
    TW = timezone(timedelta(hours=8))
    t0 = datetime(2026, 12, 15, 15, 0, tzinfo=TW).timestamp()
    live = [(int(t0 + i * 900), 35800.0, 35900.0, 35700.0 if i != 40 else 34815.0, 35850.0, 1.0) for i in range(92)]
    (tmp_path / "data").mkdir()
    pd.DataFrame(live, columns=["ts", "o", "h", "l", "c", "v"]).to_csv(tmp_path / "data" / "tx_live15.csv", index=False)
    monkeypatch.setattr(R, "HERE", str(tmp_path))
    d = pd.DataFrame({"date": ["2026-12-15", "2026-12-16"], "o": [37300.0, 36162.0], "h": [37719.0, 37080.0], "l": [35966.0, 34982.0],
                      "c": [35967.0, 36915.0], "v": [1.0, 1.0], "contract": [202612, 202701]})
    rows = [(int(t0 + i * 300), 1.0, 1.0, 34982.0, 1.0, 1.0) for i in range(276)]
    d2, rows2 = R.settle_fix(d, rows)
    assert d2.l.iloc[-1] == 34815 and d2.contract.iloc[-1] == 202612
    assert min(r[3] for r in rows2) == 34815


def test_top_slid_out_of_short_window_uses_long_60m():
    """B194 上線後 12/17 正式站：平常的 60 分轉折只看近 40 天，42,587 滑出去（只剩 41,176 起 20 個轉折）→ sub 變 None、
    舊版退回「B-b-a 下壓還在走」。改從長轉折（_a60_long，B201 也改了）只取 42,587 起的部分；更早的 33,719 不能拿來當最低點"""
    k = max(i for i, q in enumerate(PN) if q["t"] == "H" and q["p"] == 42587)
    tail = PN[k:] + _p([(36448, H), (34815, L), (37538, H), (36779, L)])
    short = tail[tail.index(next(q for q in tail if q["p"] == 41176)):]      # 12/17 正式站：42,587 已經不在
    long60 = _p([(33719, L), (40900, H), (35933, L)]) + tail                  # 長轉折：前面還有 33,719（比 34,815 低）
    tent = {"p": 38500.0, "t": "H"}
    p15 = _p([(36262, H), (34815, L), (35781, H), (35453, L), (36831, H), (36515, L), (37538, H), (37036, L), (37311, H),
              (36779, L), (38250, H), (37939, L), (38399, H), (38053, L)])
    waves = {"intra": {"pivots": short, "tentative": tent}, "intra15": {"pivots": p15, "tentative": tent},
             "intra30": {"pivots": P30[:-1] + _p([(37538, H), (36779, L)]), "tentative": tent}}
    assert S._bb_sub(waves, 42587.0, 38430.0, REL) is None                   # 沒有長轉折＝上線時的樣子
    sub = S._bb_sub(waves, 42587.0, 38430.0, REL, {"ok": True, "an": {"pivots": long60, "tentative": tent}})
    assert (sub["a"], sub["b"], sub["lo_prev"]) == (38326.0, 39736.0, 35783.0)
    assert sub["five"]["c5"] == 34815.0 and sub["reb5"] == 38500.0
    assert min(q["p"] for q in sub["p60"]) == 34815.0                       # 33,719 沒被拿進來
    sub["ma60"], sub["mon5"] = (37500.0, 37000.0), 43329.0
    fr = SW.bb_frame(T12, 38430.0, 37694, sub=sub, mother=17015.0, ma5=37000.0)
    assert fr["sub"]["five"]["bend"]["L"] == 34815 and fr["sub"]["five"]["bend"]["on"]
    assert "落底確立" in fr["status"] and "下壓還在走" not in fr["status"]
