"""B241 每個策略怎麼買賣比較好：網站讀的資料要齊、結論跟數字要一致"""
import json
import re

import crash_routes as CR


def _d():
    return json.loads(CR.api_b240_exam().body)["b241"]


def test_every_strategy_button_has_a_verdict():
    B, html = _d(), open("dashboard.html", encoding="utf-8").read()
    have = set(B["best"]) | set(B["fail"]) | set(B["exit"]) | set(B["none"])
    miss = set(re.findall(r'screen-strat-btn" data-s="(\w+)"', html)) - have
    assert not miss, miss


def test_ok_means_beats_random_in_all_periods():
    B = _d()
    assert B["rule"]["near"] == 5 and len(B["tr"]) == len(B["period"]) == 3
    for k, b in B["best"].items():
        if b["ok"]:
            assert b["lo"] > 0 and b["cagr"] > 0 and b["n"] >= 300 and b["win"] > b["cwin"], k
            assert sum(r["rec"] for r in B["rules"][k]) == 1
    assert not set(k for k, b in B["best"].items() if b["ok"]) & set(B["fail"])


def test_trust_exam_2012_to_2021():
    """投信兩個（補充三）：考卷過了才標 ✅，數字跟考試結果一致；大盤也要用同一段年份比"""
    B, J = _d(), json.load(open("research/b241/results/trust.json", encoding="utf-8"))
    a, b, o = J["S_TRUST5"], B["best"]["S_TRUST5"], B["own"]["S_TRUST5"]
    assert a["ok"] and b["ok"] and b["lo"] <= a["lo"] + .01 and b["by"][:2] == [a["acc"]["2012～2015"][0], a["acc"]["2016～2021"][0]]
    assert len(o["tr"]) == len(o["period"]) == 3 and o["tra"] > b["cagr"]                     # 還是沒贏大盤，畫面要照實寫
    e = B["exit"]["S_TRUST_DUMP"]
    assert J["S_TRUST_DUMP"]["v"] == e["v"] == "bad" and e["years"] == 14


def test_exit_warnings():
    for k, e in _d()["exit"].items():
        assert e["v"] in ("ok", "bad", "no") and (e["d"] < 0 if e["v"] == "ok" else e["d"] > 0), k
