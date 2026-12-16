"""B187 她 12/15「B-B 第五段（c-5）壓回、預防大中小衰竭不破底、撞牆再空」：引擎 v11（R17、R18、假破底要確認）＋舊版照她更新
python -m pytest tests/test_b187_c5.py -q（不連網）"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stock_wave as SW  # noqa: E402
from wave import scenario as SC  # noqa: E402
from tests.test_b185_c4 import H, L, REL, SITE, T12, _bars, _p  # noqa: E402

# 正式站 12/15 11:06 的 60 分轉折：c-3 36,180 → c-4 37,829 → 36,987 → 37,719 → 36,013（暫定，破 c-3）
P1215 = SITE[:-1] + _p([(37829, H), (36987, L), (37719, H), (36013, L)])
# 15 分：37,093→36,240→36,579→36,057→36,446→36,013→36,368（暫定）
P15 = _p([(37093, H), (36240, L), (36579, H), (36057, L), (36446, H), (36013, L), (36368, H)])


def test_r18_wall_her_1215():
    """她 11:00「36,285～36,365 撞牆」＝15 分最近兩個反彈高點 36,446、36,579 各回 36,013 的 0.618"""
    w = SC.wall618(P15, 1)
    assert w["L"] == 36013 and w["H"] == (36579, 36446) and tuple(round(x) for x in w["z"]) == (36281, 36363)
    assert SC.wall618(P15[:-1], 1)["z"] == w["z"]                     # 10:38 那時候（36,368 還沒出來）一樣
    assert SC.wall618(_p([(37093, H), (36240, L), (36579, H), (36057, L), (36700, H), (36013, L)]), 1) is None   # 反彈高點沒有一路降低＝不是撞牆
    up = SC.wall618(_p([(35000, L), (36000, H), (35400, L), (36200, H), (35600, L), (36500, H)]), -1)   # 做多反過來：最近高點、兩個墊高的低點回 0.618
    assert tuple(round(x) for x in up["z"]) == (35820, 35944)


def test_r17_and_strict_fake():
    fv = SC.bbc_five(P1215, 42587, 1, 36210, REL, strict=True)
    assert (fv["D"], fv["h4"], fv["c5"]) == (36180, 37829, 36013)
    assert [round(fv["tn"][k]) for k in (0.382, 0.5, 0.618)] == [38524, 39300, 40076]   # 她 60 分圖的黃金切割（42,587→36,013）
    assert fv["state"] == "c5"                                        # 36,013 還是暫定低點：她沒有說假破底，還在空
    assert SC.bbc_five(P1215, 42587, 1, 36210, REL)["state"] == "fake"    # v10 的判法：破了又站回就算
    done = P1215 + _p([(36700, H)])                                   # 36,013 被 60 分確認（彈出一段）而且回到 36,180 之上＝假破底
    assert SC.bbc_five(done, 42587, 1, 36500, REL, strict=True)["state"] == "fake"
    assert SC.bbc_five(done, 42587, 1, 36100, REL, strict=True)["state"] == "c5"   # 又跌回 36,180 下面


def _frame(price, piv=P1215, p15=P15):
    sub = SC.bb_sub_points(piv, 42587, 1, flat=True)
    sub["five"] = SC.bbc_five(piv, 42587, 1, price, REL, strict=True)
    sub["wall"] = SC.wall618(p15, 1)
    return SW.bb_frame(T12, price, 37694, sub=sub, mother=17015.0, ma5=37479.0)


def test_old_version_follows_her_1215():
    fr = _frame(36210)
    txt = "\n".join(fr["lines"])
    for x in ("B-B 第五段（c-5）壓回中", "已跌破 c-3 36,180 到 36,013", "預防走大中小、衰竭不破底", "第一目標（這一小段滿足區）36,180～35,933",
              "多方大牆 35,933", "第二目標（T2）35,617～35,475", "撞牆區 36,281～36,363", "見日線 C-3 分水嶺",
              "38,524／39,300／40,076", "做法（她 12/15）"):
        assert x in txt, x
    assert "假破底站回" not in fr["status"] and "做法（她 12/13）" not in txt
    c = SW.bb_card(fr, 36210)
    assert [p["tag"] for p in c["plays"]] == ["第一目標", "撞牆再空", "磨破大牆", "失敗 c-5"]
    assert round(c["tiles"]["up"]["price"]) == 36363 and c["tiles"]["up"]["name"] == "撞牆區"
    assert c["tiles"]["down"]["price"] == 35933 and c["tiles"]["down"]["name"] == "多方大牆"
    assert txt.count("第一目標（這一小段滿足區）") == 1                  # 現在那行講過，c-5（她 12/15）那行只補整段回撤
    c2 = SW.bb_card(_frame(35850, P1215[:-1] + _p([(35800, L)])), 35850)     # 連多方大牆 35,933 都跌破
    assert c2["plays"][0]["tag"] == "破底翻？" and "35,617～35,475" in c2["plays"][0]["t"]   # B193 她 12/16 早：壓測雙尺重疊區、看會不會破底翻
    assert "c-5" in SW.bb_tfs(fr, 36210, {"60m": [{"p": q["p"], "t": q["t"]} for q in P1215[-6:]]})["60m"]["where"]


def test_engine_v11_levels():
    """v11 才有 R18（15 分撞牆區）；v10 照舊可以重現"""
    h = l = c = np.array(list(np.linspace(50265, 37694, 12)) + list(np.linspace(37694, 44911, 12)) + list(np.linspace(44911, 33719, 12))
                         + list(np.linspace(33719, 36200, 6)), dtype=float)
    b60 = _bars([33719, 36000, 35000, 38500, 37200, 36200], 12)
    b15 = _bars([38000, 37093, 36240, 36579, 36057, 36446, 36013, 36368], 6, step=900)
    r10 = SC.levels(h, l, c, 36200.0, b60, b15=b15, v=10)["levels"]
    r11 = SC.levels(h, l, c, 36200.0, b60, b15=b15, v=11)["levels"]
    assert not any(x["rule"] == "R18" for x in r10)
    z = sorted(round(x["p"]) for x in r11 if x["rule"] == "R18" and "撞牆" in x["note"])
    assert z and all(abs(a - b) <= 10 for a, b in zip(z, (36281, 36363)))
