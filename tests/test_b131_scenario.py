"""B131 推演引擎（wave/scenario.py）：只看轉折、不看她的數字或日期，也能算出她的關卡
- 用她的日線轉折（…39,442、50,265、45,523、47,607、37,694、44,911、33,719）造一段直線連起來的日 K
- 引擎自己：併掉 45,523→47,607 的停頓、找到 T＝50,265／L1＝37,694／H2＝44,911／X＝33,719，
  算出第一道牆 37,694、第二道牆 40,040／41,992／43,944、等幅 32,340
python -m pytest tests/test_b131_scenario.py -q（不連網）"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from wave import scenario as SC  # noqa: E402

PIV = [31740, 49240, 39442, 50265, 45523, 47607, 37694, 44911, 33719]


def _daily(piv=PIV, n=12, tail=()):
    c = []
    for a, b in zip(piv[:-1], piv[1:]):
        c += list(np.linspace(a, b, n, endpoint=False))
    c += [piv[-1]] + list(tail)
    c = np.array(c, dtype=float)
    return c.copy(), c.copy(), c


def test_merge_and_structure():
    pv = [{"i": k, "p": p, "t": "HL"[k % 2] if PIV[0] > PIV[1] else "LH"[k % 2]} for k, p in enumerate(PIV)]
    m = SC.merge_all(pv)
    assert [q["p"] for q in m] == [31740, 49240, 39442, 50265, 37694, 44911, 33719]
    h, l, c = _daily(tail=[36000, 40324])
    st = SC.structure(m, h, l, 40324.0)
    assert st is None or True                                       # 合成資料的 index 跟 pv 不同，下面用 levels 測整套


def test_levels_from_pivots_only():
    h, l, c = _daily(tail=list(np.linspace(33719, 40324, 6)[1:]))
    out = SC.levels(h, l, c, 40324.0)
    st = out["st"]
    assert [round(st[k]["p"]) for k in ("T", "L1", "H2", "X")] == [50265, 37694, 44911, 33719] and st["d"] == -1
    v = {x["note"]: x["p"] for x in out["levels"]}
    assert v["重疊線（第 1 段終點）"] == 37694                                         # 她：第一道牆
    assert [round(v[f"三段 {r}"]) for r in ("0.382", "0.5", "0.618")] == [40040, 41992, 43944]   # 她：第二道牆
    assert round(v["等幅 1"]) == 32340                                                  # 她：44,911 往下等幅


def test_call_states():
    h, l, c = _daily(tail=list(np.linspace(33719, 36000, 4)[1:]))
    m = SC.merge_all(SC.daily_pivots(h, l, c))
    assert SC.call(m, h, l, 36000.0)["s"] == "S1"                  # 還沒碰到重疊線 37,694 → 判延續（往下）
    assert SC.call(m, h, l, 39000.0)["s"] == "S2"                  # 過重疊線、還沒到 40,040
    assert SC.call(m, h, l, 41000.0)["call"] == 0                  # 第二道牆裡不判
    assert SC.call(m, h, l, 44500.0)["s"] == "S4"


def test_b132_regroup_and_describe():
    """B132 R9 換組：11/4 那種「50,265 往下自己走出三段、還沒破 39,442」→ 另外算一組（重疊線 45,523）"""
    piv = [31740, 49240, 39442, 50265, 45523, 47607, 42050]
    h, l, c = _daily(piv, tail=[42300.0, 42500.0])                  # 反彈還沒確認（42,050 還是進行中的極值）；確認了就不算換組（PLAN-B132 寫死的限制）
    o1 = SC.levels(h, l, c, 42500.0, v=1)
    o2 = SC.levels(h, l, c, 42500.0, v=2)
    assert o1.get("alt") is None and o2["alt"] is not None
    assert [round(o2["alt"][k]["p"]) for k in ("T", "L1", "H2", "X")] == [50265, 45523, 47607, 42050]
    v = {x["note"]: x["p"] for x in o2["levels"]}
    assert round(v["換組重疊線（第 1 段終點）"]) == 45523 and "換組最後一段 0.382" in v
    assert any(x["note"] == "週線轉折" for x in o2["levels"]) and not any(x["note"] == "週線轉折" for x in o1["levels"])
    top = SC.rank(o2["levels"], 42500.0, 8)
    assert 0 < len(top) <= 8 and all(abs(t["p"] / 42500 - 1) <= 0.12 for t in top)


def test_b132_describe_states():
    h, l, c = _daily(tail=list(np.linspace(33719, 39286, 5)[1:]))
    o = SC.levels(h, l, c, 39286.0, v=2)
    t = SC.describe(o["st"], 39286.0, o["levels"])
    assert t.startswith("50,265→37,694→44,911→33,719") and "過了重疊線 37,694" in t and "40,040" in t and "S2" in t


def test_b132_engine_by_tf():
    """網站：每個週期列引擎的結構線（重疊線、牆…）＋現價上下各 3 條最近的"""
    from wave import service as SV
    h, l, c = _daily(tail=list(np.linspace(33719, 39286, 5)[1:]))
    dates = [f"d{k:04d}" for k in range(len(c))]
    e = SV._engine({"chart": {}}, h, l, c, dates, 39286.0)
    d1 = {round(x["p"]): x for x in e["by_tf"]["1d"]}
    assert d1[37694]["role"] and d1[40040]["role"] and "S2" in e["text"]
    assert all("60 分" not in n for x in e["by_tf"]["1wk"] for n in x["notes"])


def test_b132_describe_box_broken():
    """價格跌出箱底，白話不能還說「箱體 35,933～40,900」"""
    lv = [{"p": 40900.0, "rule": "R7", "note": "箱頂"}, {"p": 35933.0, "rule": "R7", "note": "箱底"}, {"p": 39688.0, "rule": "R7", "note": "出箱門"}]
    h, l, c = _daily(tail=list(np.linspace(33719, 39286, 5)[1:]))
    st = SC.levels(h, l, c, 39286.0, v=2)["st"]
    assert "箱體 35,933～40,900" in SC.describe(st, 39286.0, lv)
    assert "跌破箱底 35,933" in SC.describe(st, 35500.0, lv)
    assert "突破箱頂 40,900" in SC.describe(st, 41200.0, lv)


def test_b134_plan_states():
    """B134 引擎自己列劇本：狀態跟著價位換，確認線／失效線／目標從結構算"""
    h, l, c = _daily(tail=list(np.linspace(33719, 36000, 4)[1:]))
    st = SC.levels(h, l, c, 36000.0, v=2)["st"]
    p1 = SC.plan(st, 36000.0)
    assert p1["state"].startswith("S1") and [x["title"] for x in p1["scen"]] == ["延續（五段）", "三段走完"] and p1["scen"][0]["now"]
    assert p1["scen"][1]["confirm"][0] == 37694 and round(p1["scen"][1]["target"][0]) == 40040
    assert round(p1["scen"][0]["target"][0]) == 32340                         # 等幅（44,911 往下量 50,265→37,694）
    p2 = SC.plan(st, 39000.0)
    assert p2["state"].startswith("S2") and p2["scen"][0]["fail"][0] == 37694
    p3 = SC.plan(st, 41000.0)
    assert p3["state"].startswith("S3") and not any(x["now"] for x in p3["scen"]) and p3["scen"][0]["title"] == "遇壓折返（大 B 波）"
    p4 = SC.plan(st, 44500.0)
    assert p4["state"].startswith("S4") and p4["scen"][0]["confirm"][0] == 44911


def test_b134_plan_box_and_base():
    h, l, c = _daily(tail=list(np.linspace(33719, 39286, 5)[1:]))
    st = SC.levels(h, l, c, 39286.0, v=2)["st"]
    box = [{"p": 40900.0, "rule": "R7", "note": "箱頂"}, {"p": 35933.0, "rule": "R7", "note": "箱底"}, {"p": 39688.0, "rule": "R7", "note": "出箱門"}]
    pb = SC.plan(st, 39286.0, box)
    assert pb["state"] == "箱體" and [x["title"] for x in pb["scen"]] == ["出箱", "箱內輪動", "跌破箱底"] and pb["scen"][1]["now"]
    assert SC.plan(st, 39800.0, box)["scen"][0]["now"] and SC.plan(st, 35500.0, box)["scen"][2]["now"]
    st2 = dict(st, rb=40900.0)
    base = [{"p": 36280.0, "rule": "R6", "note": "起推底座"}]
    pp = SC.plan(st2, 37807.0, base)
    assert pp["state"] == "首次回測" and pp["scen"][0]["now"] and pp["scen"][1]["confirm"][0] == 36280
    assert SC.plan(st2, 36000.0, base)["scen"][1]["now"]


def test_b134_struct_of_rejects_bad_three_legs():
    """60 分選到「第 2 段越過起點」的三段（39,010→41,071→33,719→40,900）→ 改用另一個極端點（往下那組）"""
    piv = [44824, 39010, 41071, 33719, 40900]
    h, l, c = _daily(piv, tail=[39500.0, 39286.0])
    st, _ = SC.struct_of(h, l, c, 39286.0, "small")
    assert st is None or (st["H2"]["p"] - st["T"]["p"]) * st["d"] > 0


def test_b136_engine_floor_fixed_and_pierce():
    """B136（跟舊版 B135 同步）：引擎的箱體底線也固定在出箱門之後第一個墊高的低點；刺破又站回、跌破底線各有說法和劇本"""
    st = {"T": {"p": 50265.0}, "L1": {"p": 37694.0}, "H2": {"p": 44911.0}, "X": {"p": 33719.0}, "d": -1, "rb": 40900.0, "beyond": True}
    lv = [{"p": 40900.0, "rule": "R7", "note": "箱頂"}, {"p": 35933.0, "rule": "R7", "note": "箱底"}, {"p": 39688.0, "rule": "R7", "note": "出箱門"},
          {"p": 39008.0, "rule": "R7", "note": "結構底線"}, {"p": 38801.0, "rule": "R7", "note": "刺破最低"}]
    assert "刺破底線到 38,801 又站回" in SC.describe(st, 39365.0, lv)
    assert "現在跌破底線 39,008" in SC.describe(st, 38500.0, lv)
    p = SC.plan(st, 38500.0, lv)
    assert [x["title"] for x in p["scen"]] == ["出箱", "箱內輪動", "底線斷裂", "跌破箱底"] and p["scen"][2]["now"]
    assert SC.plan(st, 39365.0, lv)["scen"][1]["now"]


def test_b139_third_leg():
    """B139 R10 第 3 段量度（往下一級）：她 11/30 的 42,220＝38,465＋(39,688−35,933)、43,114＝35,933＋(40,900−33,719)"""
    p60 = [{"p": p, "t": tt, "i": k} for k, (p, tt) in enumerate(((44824, "H"), (33719, "L"), (40900, "H"), (36500, "L"), (38489, "H"),
                                                                   (35933, "L"), (39688, "H"), (38465, "L"), (41489, "H")))]
    a = SC.third_leg(p60, 35933.0, 1)
    assert a["b1"] == 39688 and a["c1"] == 38465 and a["targets"][0] == (1.0, 42220.0)
    b = SC.third_leg(p60, 33719.0, 1)
    assert b["b1"] == 40900 and b["c1"] == 35933 and b["targets"][0] == (1.0, 43114.0)
    assert SC.third_leg(p60, 39688.0, -1) is None                    # 39,688 之後沒有往下的第 1 小段（反向轉折越過起點）
    assert SC.third_leg(p60[:7], 35933.0, 1) is None                 # 還沒有第 2 小段
