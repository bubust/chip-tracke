"""B238 深度分析四個分頁的加強資料：判斷規則（PLAN-B238.md）跟網站用同一份函式，不連網"""
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import deep_more as M  # noqa: E402


@pytest.fixture(autouse=True)
def _tmp(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "DB", tmp_path / "m.db")
    M._neg.clear()
    M._mem.clear()


def _per(n=260, pe=lambda i: 10 + i / 26, pb=lambda i: 1 + i / 260):
    d0 = date(2021, 1, 8)
    return M.compact_per([{"date": (d0 + timedelta(weeks=i)).isoformat(), "PER": pe(i), "PBR": pb(i), "dividend_yield": 3} for i in range(n)])


def test_per_weekly_and_band():
    p = _per()
    assert len(p["weeks"]) == 260 and p["last"][0] == p["weeks"][-1][0]
    b = M.valuation_band(p, 200.0)
    assert b["kind"] == "per" and b["tag"] == "rich" and b["pos"] >= 99
    # 價格＝現價 ÷ 現在倍數 × 該百分位倍數
    assert b["price"]["mid"] == pytest.approx(200 / b["now"] * b["band"]["mid"], rel=.01)
    assert b["band"]["low"] < b["band"]["mid"] < b["band"]["high"]


def test_band_uses_live_price():
    """倍數是收盤算的，盤中漲 10% 倍數也要跟著 +10%"""
    p = _per(pe=lambda i: 10.0 if i % 2 else 20.0)
    d = p["last"][0]
    assert M.valuation_band(p, 110.0, {d: 100.0})["now"] == pytest.approx(p["last"][1] * 1.1)


def test_band_loss_company_uses_book_value():
    b = M.valuation_band(_per(pe=lambda i: 0 if i % 2 else 12), 30.0)
    assert b["kind"] == "pbr" and b["loss_weeks"] == 50
    now_loss = _per(pe=lambda i: 0 if i == 259 else 12)                     # 平常賺錢、現在虧損 → 也看淨值比
    assert M.valuation_band(now_loss, 30.0)["kind"] == "pbr"


def test_band_needs_a_year():
    assert M.valuation_band(_per(40), 100.0) is None
    assert M.valuation_band(None, 100.0) is None and M.valuation_band(_per(), None) is None


def test_fill_days():
    px = [("2025-07-01", 100.0), ("2025-07-02", 96.0), ("2025-07-03", 98.0), ("2025-07-04", 100.0)]
    assert M.fill_days(px, "2025-07-02", 100.0) == 3
    assert M.fill_days(px[:3], "2025-07-02", 100.0) == 0                    # 還沒填
    assert M.fill_days(px, "2025-08-01", 100.0) is None                     # 還沒除息
    split = [("2025-07-02", 96.0), ("2025-07-03", 24.0), ("2025-07-04", 25.0)]
    assert M.fill_days(split, "2025-07-02", 100.0) is None                  # 中間分割 → 不算


def test_dividend_years():
    div = [{"CashEarningsDistribution": 1.0, "CashStatutorySurplus": .5, "CashExDividendTradingDate": f"{y}-07-10"} for y in (2022, 2024, 2025)]
    div += [{"CashEarningsDistribution": 2.0, "CashExDividendTradingDate": "2026-07-10"}, {"CashEarningsDistribution": 2.0, "CashExDividendTradingDate": "2027-01-10"},
            {"CashEarningsDistribution": 9.0, "CashExDividendTradingDate": ""}]
    res = [{"date": "2025-07-10", "before_price": 50}, {"date": "2026-07-10", "before_price": 40}]
    px = [("2025-07-10", 48.0), ("2025-07-11", 50.0), ("2026-07-10", 38.0)]
    r = M.dividend_years(div, res, px, "2026-12-24")
    assert [y["y"] for y in r["years"]] == [2022, 2024, 2025, 2026] and r["streak"] == 3
    assert r["years"][2]["cash"] == 1.5 and r["years"][2]["yld"] == 3.0 and r["years"][2]["fill"] == 2
    assert r["years"][3]["fill"] == 0 and r["next"]["ex"] == "2027-01-10"
    assert (r["filled"], r["fill_n"]) == (1, 2)
    assert M.dividend_years([], [], [], "2026-12-24") is None


def _fin(q, **k):
    return [{"date": q, "type": t, "value": v} for t, v in k.items()]


def test_quarters_cashflow_is_cumulative():
    inc = _fin("2026-03-31", Revenue=100e8, OperatingIncome=10e8, GrossProfit=30e8, EPS=1) + _fin("2026-06-30", Revenue=100e8, OperatingIncome=10e8, GrossProfit=30e8, EPS=1)
    cf = _fin("2026-03-31", CashFlowsFromOperatingActivities=20e8, PropertyAndPlantAndEquipment=-5e8) + _fin("2026-06-30", CashFlowsFromOperatingActivities=50e8, PropertyAndPlantAndEquipment=-45e8)
    q = M.quarters(inc, [], cf)
    assert [x["ocf"] for x in q] == [20, 30] and [x["fcf"] for x in q] == [15, -10] and q[0]["gm"] == 30
    assert "ocf" not in M.quarters(inc, [], cf[2:])[1]                      # 少了上一季 → 不能硬算


def _q(**k):
    return {"q": "2026Q3", "gm": 20, "op": 10, "non": 1, "pre": 11, "ni": 8, "eq": 200, "debt": 40, "cur": 180, "ocf": 12, "fcf": 5, "inv_days": 50, "eps": 1, **k}


def _st(qs, yoy=0.0, fin=False):
    return {h["k"]: h["st"] for h in M.health(qs, yoy, fin)}


def test_health_good_company():
    st = _st([_q()] * 4 + [_q(gm=22, op=12)], 20)
    assert len(st) == 9 and st["營收有沒有成長"] == st["毛利率變好還是變差"] == st["本業有沒有賺錢"] == "good"
    assert st["用股東的錢賺得好不好"] == "good"                              # 32 ÷ 200＝16%


def test_health_flags_one_off_profit():
    """群創 2026Q3 那種：稅前 113 億裡 103 億是業外 → 一定要標要注意"""
    hs = M.health([_q()] * 4 + [_q(op=9.8, non=103.3, pre=113.1, inv_days=96)], 1.5)
    st = {h["k"]: h["st"] for h in hs}
    assert st["賺的錢是不是靠業外"] == "bad" and st["東西有沒有賣不掉"] == "bad" and st["營收有沒有成長"] == "mid"
    assert "91%" in M.say_fin(hs, [])


@pytest.mark.parametrize("k,v,name,want", [("debt", 50, "欠的錢多不多", "mid"), ("debt", 66, "欠的錢多不多", "bad"), ("cur", 99, "一年內要還的錢夠不夠", "bad"),
                                           ("op", -1, "本業有沒有賺錢", "bad"), ("gm", 19, "毛利率變好還是變差", "bad"), ("gm", 19.5, "毛利率變好還是變差", "mid")])
def test_health_thresholds(k, v, name, want):
    assert _st([_q()] * 4 + [_q(**{k: v})])[name] == want


def test_health_cash_and_financial():
    assert _st([_q(ocf=-3, fcf=-9)] * 5)["真的有現金進來嗎"] == "bad" and _st([_q(fcf=-1)] * 5)["真的有現金進來嗎"] == "mid"
    bank = [_q(op=None, gm=None, inv_days=None, cur=None, eps=e) for e in (1, 1, 1, 1, 1.2)]
    assert set(_st(bank, 3, True)) == {"用股東的錢賺得好不好", "每股賺的有沒有變多"}
    assert M.health([], 5) == []


@pytest.mark.parametrize("t,cat,tone", [
    ("群創11月營收月減5%寫近1年新低", "營收財報", "dn"), ("面板雙虎遭外資砍目標價！群創盤中失守30元", "法人看法", "dn"),
    ("三大法人買賣超排行 群創居冠", "盤勢", None), ("群創接單報捷 擴產新廠", "訂單產品", "up"), ("群創營收創高 外資卻調降評等", "法人看法", None),
    ("群創11月營收創新低 明年首季成長動能有限", "營收財報", "dn")])
def test_news_cat_tone(t, cat, tone):
    assert M.news_cat(t) == cat and M.news_tone(t) == tone


def test_tidy_news_merges_same_story():
    it = [{"title": "群創11月營收175億元 年增逾2%", "ts": "2026-12-10 09:00"}, {"title": "群創11月營收175億元，年增逾2%！", "ts": "2026-12-10 08:00"},
          {"title": "群創卡位光通訊 傳打入輝達供應鏈", "ts": "2026-12-22 16:00"}]
    r = M.tidy_news(it)
    assert [x["ts"][:10] for x in r] == ["2026-12-22", "2026-12-10"] and r[1]["more"] == 1 and "_g" not in r[0]


def test_reaction_day():
    days, chg = ["2026-12-17", "2026-12-18", "2026-12-21"], {"2026-12-17": 1.0, "2026-12-18": -2.0, "2026-12-21": 3.0}
    assert M.reaction("2026-12-18 10:00", days, chg) == {"day": "2026-12-18", "pct": -2.0, "next": False}
    assert M.reaction("2026-12-18 14:10", days, chg)["day"] == "2026-12-21"      # 收盤後 → 下一個交易日
    assert M.reaction("2026-12-19 09:00", days, chg)["day"] == "2026-12-21"      # 星期六
    assert M.reaction("2026-12-17", days, chg)["day"] == "2026-12-18"            # Google 只給日期＝那天 16:00 以後 → 下一個交易日
    assert M.reaction("2026-12-21 15:00", days, chg) is None                     # 下一個交易日還沒到


def test_missing_days_are_not_one_day_change():
    """10/20 跳到 12/24（中間缺資料）的 −35% 不能說成 12/24 一天跌 35%"""
    ds = ["2026-10-19", "2026-10-20", "2026-12-24", "2026-12-25", "2026-12-28"]
    assert M.day_changes(ds, [100, 101, 65, 66, 40]) == {"2026-10-20": 1.0, "2026-12-25": 1.54}
    assert M.last_run(ds) == 2 and M.last_run([d.replace("-", "") for d in ds]) == 2 and M.last_run(ds[:2]) == 0
    assert M._gap("20260213", "20260224") <= M.GAP                              # 過年不算缺


def test_say_skips_stale_rank_and_routine_notice():
    sec = {"name": "光電業", "total": 34, "hist": [{"d": "20261020", "r20": 2, "r5": 1}], "peers": []}
    assert "第 2" in M.say_sec(sec) and M.say_sec({**sec, "stale": True}) == ""
    r = {"day": "2026-11-16", "pct": -9.1, "next": True}
    assert M.say_news({"items": [], "ann": [{"title": "受邀參加外資論壇", "cat": "其他", "re": r}]}) == ""
    assert "11/16（-9.1%）" in M.say_news({"items": [], "ann": [{"title": "第三季財務報告", "cat": "財報", "re": r}]})


def test_parse_announce():
    row = lambda d, t: ["3481", "群創", d, "17:44:59", t, {"parameters": {"enterDate": "1151215", "serialNumber": "1", "marketKind": "sii"}}]     # noqa: E731
    r = M.parse_announce({"data": [row("115/12/15", "向關係人取得\r\n不動產"), row("115/01/02", "太舊"), row("115/12/20", "本公司召開法人說明會")]}, "2026-09-25")
    assert [x["cat"] for x in r] == ["法說會", "買賣資產"] and r[1]["ts"] == "2026-12-15 17:44" and r[1]["title"] == "向關係人取得 不動產"
    assert M.parse_announce(None, "2026-01-01") == []


def test_peer_table_and_line():
    ds = [f"202612{i:02d}" for i in range(1, 26)]
    cl = pd.DataFrame({"A": [100 + i for i in range(25)], "B": [50.0] * 25, "C": [100.0] * 12 + [25.0] * 13}, index=ds)
    t = M.peer_table(cl, "B", {"B": {"name": "乙"}})
    assert [r["id"] for r in t] == ["A", "B", "C"] and t[1]["me"] and t[1]["rk"] == 2 and t[1]["name"] == "乙" and t[1]["d20"] == 0
    ln = M.ew_line(cl)
    assert M.above_ma20(cl) == pytest.approx(1 / 3, abs=.001) and M.above_ma20(cl.iloc[:10]) is None      # 只有 A 在月線上
    assert ln[0] == 100 and min(ln) >= 100                                      # C 那天 −75%（分割）不能把同業平均拉下來


def test_cache_keeps_old_when_fetch_fails():
    calls = []
    assert M.cached("k", 0, lambda: calls.append(1) or {"a": 1}) == {"a": 1}

    def boom():
        calls.append(2)
        raise RuntimeError("額度用完")
    assert M.cached("k", 0, boom) == {"a": 1} and M.cached("k", 0, boom) == {"a": 1}
    assert calls == [1, 2]                                                      # 失敗後 10 分鐘內不重抓
    assert M.cached("none", 0, lambda: None) is None


def test_endpoint_rejects_bad_input():
    from fastapi.testclient import TestClient
    import server
    c = TestClient(server.app)
    assert c.get("/api/stock/3481/deep-more?part=xx").status_code == 400
    assert c.get("/api/stock/3481/announce?d=1&n=1&m=sii").status_code == 400
    assert c.get("/deep/static/deep_more.js").status_code == 200
