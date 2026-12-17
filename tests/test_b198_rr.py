"""B198 用戶 12/17「改成用 60 分或 15 分找比較近的進場點，要找比較合理的作法，符合風報比 1:3」
python -m pytest tests/test_b198_rr.py -q（不連網）"""
import json
from pathlib import Path

import numpy as np

from wave import brief as BR

FX = json.loads((Path(__file__).parent / "fixtures" / "b195_twii_1217.json").read_text(encoding="utf-8"))


def _rows(b):
    return {r["k"]: r for r in b["plan"]["rows"]}


def test_swing_entry():
    ps = [{"p": 100, "t": "L"}, {"p": 120, "t": "H"}, {"p": 105, "t": "L"}]          # 低不破低：站上 120 進、停損 105
    assert BR.swing_entry(ps, 100, 110, 1.0) == (120, 105)
    assert BR.swing_entry(ps + [{"p": 118, "t": "H"}], 100, 110, 1.0) == (118, 105)   # 最後一個低點之後的高點優先
    assert BR.swing_entry(ps, 100, 110, 30.0) == (120, 90)                              # 停損至少留 minrisk
    assert BR.swing_entry([{"p": 99, "t": "L"}, {"p": 120, "t": "H"}], 100, 110, 1.0) is None   # 分 K 低點比日線低點還低：不算


def test_twii_1217_no_entry_says_what_qualifies(monkeypatch):
    monkeypatch.setattr(BR, "RR", 3.0)                                # 1:3 時的情況（B199 起網站用 1:2）
    """加權 12/17：日線回踩 5 日線 37,016、停損 34,848 → 1:0.8；15 分前低也是 34,848 → 沒有 1:3。
    告訴你怎樣才有：15 分拉回不破 36,997 做出低點、再站上 38,411（目標 42,655）"""
    b = BR.build(FX["h"], FX["l"], FX["c"], FX["price"], FX["p60"], None, FX["p60"])
    R = _rows(b)
    assert R["進場"]["p"] is None and "沒有風報比 1:" in R["進場"]["t"]
    assert "停損" not in R and "出場" not in R
    assert round(R["等"]["p"]) == 38411 and "拉回不破 36,997" in R["等"]["t"]
    assert (42655 - 38411.45) >= 3 * (38411.45 - 36997) - 1


def test_intraday_entry_used_when_daily_too_far(monkeypatch):
    monkeypatch.setattr(BR, "RR", 3.0)
    """加權 12/17 的日線（5 日線進、停損 34,848＝1:0.8）＋假設 15 分拉回 37,900 做出低點：
    用 15 分站上前高 38,411 當進場、37,900 當停損（511 點），目標反彈高點 42,655＝1:8.3"""
    p15 = [{"p": 34847.88, "t": "L"}, {"p": 38411.45, "t": "H"}, {"p": 37900.0, "t": "L"}]
    b = BR.build(FX["h"], FX["l"], FX["c"], FX["price"], FX["p60"], None, p15)
    R = _rows(b)
    E, S, X = R["進場"]["p"], R["停損"]["p"], R["出場"]["p"]
    assert "15 分" in R["進場"]["t"] and (round(E), round(S), round(X)) == (38411, 37900, 42655)
    assert X - E >= 3 * (E - S) and E > FX["price"] > S
    assert "風報比 1:8.3" in b["plan"]["risk"]


def test_rr_is_1_to_2():
    """B199 用戶：「1:2」"""
    assert BR.RR == 2.0
