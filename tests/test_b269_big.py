"""B269 大級：走回這一段的起點以外就要重新數（只有大級）；母尺改白話、反過來的說明改對"""
import json
from pathlib import Path

import numpy as np

from wave import engine as E, levelmap as LM, service as SV

BARS = json.loads((Path(__file__).parent / "fixtures/b269_twii.json").read_text(encoding="utf-8"))   # 加權日 K 2025-10～2026-12-28
D = [b[0] for b in BARS]
O, H, L, C = (np.array([b[i] for b in BARS], dtype=float) for i in (1, 2, 3, 4))


def test_real_1216():
    """12/16 跌破 11/23 的低點：那天收盤後就要換數法，不能還掛著「跌破 35,442 才作廢」"""
    t = D.index("2026-12-16")
    before, after = (E.analyze(O, H, L, C, "big", t=k) for k in (t - 1, t))
    assert round(before["pivots"][-1]["p"]) == 35442 and before["primary"]["invalid_side"] == "below"
    assert [(D[p["i"]], round(p["p"]), p["t"]) for p in after["pivots"][-2:]] == [("2026-11-23", 35442, "L"), ("2026-12-02", 42655, "H")]
    assert round(after["tentative"]["p"]) == 34848 and after["primary"]["dir"] == -1
    assert after["primary"]["invalid_side"] == "above" and round(after["primary"]["invalid"]) == 42655
    old = E.zigzag(H, L, E.thresholds(H, L, C, "big"))                  # 沒有這條規則時：還停在 35,442
    assert round(old[-1]["p"]) == 35442


def test_never_keeps_broken_count():
    """每一天的主要、替代劇本：失效價在最後一個轉折之後都還沒被碰過；而且不偷看"""
    piv = E.pivots(H, L, C, "big")
    for t in range(80, len(C)):
        assert E.pivots(H[: t + 1], L[: t + 1], C[: t + 1], "big") == [p for p in piv if p["ci"] <= t]
        a = E.analyze(O, H, L, C, "big", t=t, piv=piv)
        last = a["tentative"] or (a["pivots"][-1] if a["pivots"] else None)
        for q in (a["primary"], a["alternate"]):
            if q and q["invalid"] is not None:
                i = last["i"] + 1
                assert not ((L[i:t + 1] < q["invalid"] - .01).any() if q["invalid_side"] == "below" else (H[i:t + 1] > q["invalid"] + .01).any()), D[t]


def test_only_big_level():
    assert [k for k, v in E.DEGREES.items() if v.get("full")] == ["big"]
    assert not any(E.deg_cfg(k).get("full") for k in ("intra", "intra30", "intra15"))
    for deg in ("small", "mid"):
        assert E.pivots(H, L, C, deg) == E.zigzag(H, L, E.thresholds(H, L, C, deg))


def test_full_rule_both_ways():
    """門檻大到 50%：往上、往下都一樣，走回起點以外才算；剛好碰到起點不算"""
    p = [100, 100, 60, 90, 70, 60, 59, 65]
    h, l = np.array(p, float) + .5, np.array(p, float) - .5
    th = np.array([.05] * 4 + [.5] * 4)                                 # 後面波動變大 → 門檻比整段還長
    a, b = E.zigzag(h, l, th), E.zigzag(h, l, th, full=True)
    assert [q["t"] for q in b] == [q["t"] for q in a] + ["H"] and b[-1]["i"] == 3 and b[-1]["ci"] == 6
    up = E.zigzag(200 - l, 200 - h, th, full=True)
    assert up[-1]["t"] == "L" and up[-1]["i"] == 3 and up[-1]["ci"] == 6


def test_live_hint():
    t = D.index("2026-12-15")
    an = E.analyze(O, H, L, C, "big", t=t)
    m = SV.maybe_pivot(an, {"h": 36947, "l": 34848}, H[: t + 1], L[: t + 1], C[: t + 1], "big")
    assert m.startswith("大級") and "35,442" in m and "重新數" in m


def _items(ruler, levels, iron, px):
    ctx = {"price": px, "win": .2, "leg_dir": 0, "nest": None, "wave": {}, "levels": {}, "zones": [], "key": None,
           "positioning": {"ruler": ruler, "levels": levels, "iron": iron}}
    return {it["price"]: it for it in LM.build(ctx)["items"]}


def test_ruler_words():
    """用戶問的那張圖：42,587→34,982 大跌，現在 37,940。38% 已經走過、50% 還沒到"""
    it = _items([42587, 34982], {"0.382": 37887.11, "0.5": 38784.5, "0.618": 39681.89}, 42587, 37940)
    assert [it[k]["tag"] for k in (37887.11, 38784.5, 39681.89)] == ["彈 38%", "彈 50%", "彈 62%"]
    assert "縮到" in it[37887.11]["act"] and "跌破" in it[37887.11]["act"] and "回檔" not in it[37887.11]["act"]
    assert "站上 → 反彈來到 50%" in it[38784.5]["act"]
    dn = _items([34982, 42587], {"0.382": 39681.89, "0.5": 38784.5, "0.618": 37887.11}, 34982, 38900)
    assert [dn[k]["tag"] for k in (39681.89, 38784.5, 37887.11)] == ["退 38%", "退 50%", "退 62%"]
    assert "縮到" in dn[39681.89]["act"] and "跌破 → 回檔來到 50%" in dn[38784.5]["act"]
    assert not any("母尺" in x["name"] for x in (*it.values(), *dn.values()))
    js = (Path(__file__).resolve().parent.parent / "regime-frontend/wave.js").read_text(encoding="utf-8")
    assert "it.t || it.tag ||" in js
