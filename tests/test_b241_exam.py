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


def test_exit_warnings():
    for k, e in _d()["exit"].items():
        assert e["v"] in ("ok", "bad", "no") and (e["d"] < 0 if e["v"] == "ok" else e["d"] > 0), k
