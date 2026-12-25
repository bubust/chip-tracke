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


# ── B243（用戶 12/25「新的選股法用新的選項 不要覆蓋舊的」）──
def _func(html, name):
    i = html.index(f"function {name}(")
    return html[i:html.index("\n}\n", i)]


def test_old_strategies_keep_their_rules():
    """舊策略的 ⭐ 條件只看以前研究通過的；「離一年高點」只給 N_ 開頭的新選項用"""
    html = open("dashboard.html", encoding="utf-8").read()
    f = _func(html, "_starRules")
    assert f.count("near: true") == 1 and "if (_isNew(strategy)) return [{ near: true" in f
    v = _func(html, "_renderStratVerdict")
    assert "if (_isNew(s))" in v and "5 年回測（停損 8%／停利 25%）" in v
    old = set(re.findall(r'screen-strat-btn" data-s="(\w+)"', html))
    assert not [k for k in old if k.startswith("N_")]                                      # 原本的按鈕一顆不少，新的另外長出來
    assert {"S1", "S2", "S5", "S10", "S_FBD", "S_TRUST5"} <= old
    ok = [k for k, b in _d()["best"].items() if b["ok"] and k != "ANY"]
    assert len(ok) == 14 and set(ok) <= old


def test_fill_near_high_same_as_scan():
    """開機補的「離一年高點」要跟掃描時算的一樣；已經有的、對不到日期的不動"""
    import sqlite3
    import numpy as np
    import pandas as pd
    import quality as Q
    days = pd.bdate_range("2025-01-01", periods=280).strftime("%Y%m%d")
    c = 50 + np.sin(np.arange(280) / 9) * 6 + np.arange(280) * .05
    df = pd.DataFrame({"date": days, "open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 3000.0})
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE price_daily(stock_id, date, open, high, low, close, volume)")
    con.executemany("INSERT INTO price_daily VALUES('1101',?,?,?,?,?,?)", df.values.tolist())
    q = lambda **k: {"flags": [], "date": days[-1], **k}
    res = {"S1": [{"stock_id": "1101", "q": q()}, {"stock_id": "1101", "q": q(hi=-1.0)}, {"stock_id": "9999", "q": q()}, {"stock_id": "1101"}],
           "S2": [{"stock_id": "1101", "q": q()}]}
    out = Q.fill_near_high(res, con)
    want = round(float(Q.stock_metrics(df)["hi250"].iloc[-1]), 1)
    assert out == {"filled": 1, "todo": 2} and res["S1"][0]["q"]["hi"] == want == res["S2"][0]["q"]["hi"]
    assert res["S1"][1]["q"]["hi"] == -1.0 and "hi" not in res["S1"][2]["q"] and "q" not in res["S1"][3]
