"""B229 用戶 12/24「順勢單是轉折之後的順勢 不是突破或跌破的順勢 常常一追就反向」＋價格修正
python -m pytest tests/test_b229_turns.py -q（不連網）"""
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from wave import brief as BR, data as D, futdata as FD, intraday as I, service as S, turns as TN

ROOT = Path(__file__).resolve().parent.parent
ts = lambda y, m, d, h, mi=0: int(datetime(y, m, d, h, mi, tzinfo=FD.TW).timestamp())   # noqa: E731


@pytest.fixture(autouse=True)
def _db(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "DB_PATH", tmp_path / "w.db")
    D.init_db()
    I.set_params(json.loads((ROOT / "wave" / "stats.json").read_text(encoding="utf-8")))


def _rows(seed=12, days=45, start=(2026, 9, 1)):
    """假的台指期 5 分 K（日盤＋夜盤）：大方向走一段、拉回一段，幾次之後反轉"""
    rd, p, out, d = random.Random(seed), 38000.0, [], datetime(*start, tzinfo=FD.TW)
    main, left, leg, dr = 1, 5, 1, 0.0
    goal = p
    for _ in range(days):
        if d.weekday() < 5:
            for h, m, n in ((8, 45, 60), (15, 0, 168)):
                t = d.replace(hour=h, minute=m)
                for i in range(n):
                    if dr == 0 or dr * (p - goal) >= 0:
                        leg = -leg
                        if leg > 0:
                            left -= 1
                            if left <= 0:
                                main, left = -main, rd.randint(3, 6)
                        goal = p + main * leg * (rd.uniform(500, 900) if leg > 0 else rd.uniform(230, 420))
                        dr = (1 if goal > p else -1) * rd.uniform(9, 22)
                    o = p
                    p = p + dr + rd.gauss(0, 12)
                    out.append((int((t + timedelta(minutes=5 * i)).timestamp()), round(o), round(max(o, p) + rd.uniform(0, 10)), round(min(o, p) - rd.uniform(0, 10)), round(p), 100.0))
        d += timedelta(days=1)
    return out


@pytest.fixture(scope="module")
def rows():
    return _rows()


def _all(rows):
    return TN.replay(rows, rows[-1][0] + 301)["trades"]


def test_enter_after_turn_not_breakout(rows):
    """每一筆：進場前 30 分先往反方向走一段；從低點回升剛好過 1U；還沒越過那段的起點（不是突破）；只在日盤；停損 1U"""
    b = TN.prep(rows, rows[-1][0] + 301)
    s30, s60 = TN.tf_state(b, 30, I.E.INTRA30), TN.tf_state(b, 60, I.E.INTRA)
    sg, _ = TN.signals(b, s30, s60)
    assert len(sg) >= 8 and {(x["side"], x["rel"]) for x in sg} == {(1, 1), (1, -1), (-1, 1), (-1, -1)}   # B231 多空、順逆都有
    for x in sg:
        q, s = x["i"], x["side"]
        c = b["c"][q]
        k = int((s30["at"] <= q).sum()) - 1
        assert s * int(s30["t"][k]) > 0 and s * (s30["p"][k] - c) > 0                 # 反向段的起點還在前面＝沒有突破
        assert s * (c - x["ext"]) / x["ext"] >= x["u"] - 1e-12
        assert b["day"][q] and TN._dir60(s60, q) * s == x["rel"]
    tr = _all(rows)
    assert len(tr) >= 5
    for t in tr:
        assert abs(t["s"] - t["e"] * (1 - t["side"] * t["u"])) < 0.2
        assert t["x_ts"] - t["ts"] <= 3600 or FD.session_of("TX", t["ts"])[1] != FD.session_of("TX", t["x_ts"] - 300)[1]


def test_no_lookahead(rows):
    """只給到某一刻的資料，算出來的單跟事後重播一樣（已經收完的那幾筆）"""
    full = _all(rows)
    for n in (6000, 6900, 7300):
        cut = rows[:n]
        part = TN.replay(cut, cut[-1][0] + 301)["trades"]
        a = [t for t in part if t["st"] in ("stop", "time")]
        assert a and a == full[:len(a)]


def test_ticket_states_and_memory(rows):
    """進場那刻起：進場價不變；點數跟著現價；時間到就換成結果"""
    t = next(t for t in _all(rows)[2:] if t["st"] == "time" and t["x_ts"] - t["ts"] == 3600)
    k = next(i for i, r in enumerate(rows) if r[0] == t["ts"])
    sd = t["side"]
    seen = []
    for j in (k - 1, k, k + 3, k + 10):
        now = rows[j][0] + 301 if j < k else rows[j][0] + 120                       # k 之後的那根還沒收完
        r = TN.block(rows[:j + 1], now)
        x = next(y for y in r["tickets"] if y["side"] == sd)
        seen.append((x["st"], x.get("E")))
    assert seen[0][0] == "go" and [q[0] for q in seen[1:]] == ["go", "in", "in"]
    assert {q[1] for q in seen[1:]} == {t["e"]}
    done = TN.block(rows[:k + 12], rows[k + 11][0] + 301)
    assert done["log"][0]["pts"] == t["pts"] and done["log"][0]["live"] == 1 and done["rec"][str(t["rel"])]["n"] == 1
    # 後來 5 分 K 被修正：已經鎖住的進場價不改
    fix = [(r[0], r[1] + 40, r[2] + 40, r[3], r[4], r[5]) if r[0] == t["ts"] else r for r in rows[:k + 13]]
    assert TN.block(fix, rows[k + 12][0] + 301)["log"][0]["e"] == t["e"]


def test_tickets_always_explain(rows):
    for n in range(5200, len(rows), 160):
        r = TN.replay(rows[:n], rows[n - 1][0] + 301)
        assert r["ok"] and [t["side"] for t in r["tickets"]] == [1, -1] and r["dir60"] * r["turn60"]
        for t in r["tickets"]:
            assert t["now"] and "突破" not in t["now"] and t["st"] != "no" and t["rel"] in (1, -1)
            assert t.get("E") or (t["pre"] > 0 and t["need"] > 0 and t["sp"] > 0)      # B231「多空都要」：兩張都有價位
            if t.get("E"):
                assert t["side"] * (t["E"] - t["S"]) > 0 and t["sp"] == round(abs(t["E"] - t["S"])) or abs(t["sp"] - abs(t["E"] - t["S"])) <= 1
            else:
                assert t.get("why")
        for g in r["legs"]:
            assert g["gone"] > 0 and g["typ"] > 0 and g["left"] >= 0
    assert "轉折" in "".join(TN.text({"ok": True, "tickets": [{"name": "做多", "now": "x", "why": "轉折"}]}))
    assert TN.replay(rows[:50], rows[50][0])["ok"] is False


def test_settlement_gap_removed(rows):
    """結算日 13:30 換月的跳空不算波動：之前的價位乘上比例，單子上的價還是當時真正的價"""
    st = [r for r in rows if FD.tw_dt(r[0]).strftime("%m-%d %H:%M") == "09-16 13:30"][0]
    g = [(r[0], r[1] + 300, r[2] + 300, r[3] + 300, r[4] + 300, r[5]) if r[0] >= st[0] else r for r in rows[:3500]]
    b = TN.prep(g, g[-1][0] + 301)
    i = list(b["ts"]).index(st[0])
    assert b["f"][-1] == 1 and b["f"][0] > 1.005 and abs(b["o"][i] / b["c"][i - 1] - 1) < 1e-9


def test_brief_text_uses_turns():
    fx = json.loads((Path(__file__).parent / "fixtures" / "b195_twii_1217.json").read_text(encoding="utf-8"))
    b = BR.build(fx["h"], fx["l"], fx["c"], fx["price"], fx["p60"], None)
    b["turns"] = {"ok": True, "tickets": [{"side": 1, "name": "做多", "now": "等 5 分 K 收盤站上 100", "E": 100, "S": 90, "sp": 10}]}
    t = "\n".join(BR.text(b))
    assert "大方向的單：做多" in t and "抱 1 小時" in t and "進場單：" not in t


# ── 價格修正 ────────────────────────────────────────────────────────────────
NS = ts(2026, 12, 23, 15)


def _night(miss=()):
    return [(NS + i * 300, 37600.0, 37650.0, 37550.0, 37610.0, 10.0) for i in range(168) if i not in miss]


def test_fix_session_missing_bar_and_close():
    """12/23 夜盤：鉅亨少了 23:05 那根（最高在裡面）；收盤前 40 秒沒收到"""
    r = _night(miss=(97,))
    q = {"price": 37640.0, "high": 37922.0, "low": 37550.0, "ts": NS + 14 * 3600 - 1}
    out, ch = FD.fix_session(r, q)
    m = {x[0]: x for x in out}
    assert m[NS + 97 * 300][2] == 37922.0 and m[NS + 97 * 300][3] == 37600.0 and len(out) == 168
    assert m[NS + 167 * 300][4] == 37640.0 and ch == {NS + 97 * 300, NS + 167 * 300}
    assert FD.fix_session(_night(), {"price": 37610.0, "high": 37650.0, "low": 37550.0, "ts": NS + 9000})[1] == set()
    o2, c2 = FD.fix_session([*_night()[:50], (NS + 50 * 300, 37600.0, 37700.0, 37500.0, 37600.0, 1.0)], {"price": 37600.0, "high": 37720.0, "low": 37480.0, "ts": NS + 50 * 300 + 60})
    assert c2 == {NS + 50 * 300} and o2[-1][2:4] == (37720.0, 37480.0)               # 沒有缺：放寬最接近的那根
    assert FD.fix_session(_night(), {"price": 37600.0, "high": 45000.0, "low": 37550.0, "ts": NS + 9000})[1] == set()   # 差太多＝報價怪，不動
    assert FD.fix_session(_night(), {"price": 37600.0, "high": 37999.0, "low": 1.0, "ts": NS - 9 * 3600})[1] == set()    # 不是同一盤


def test_official_bars_not_overwritten():
    a, now = [(NS, 1.0, 4.0, 1.0, 3.0, 1.0)], NS + 9999
    FD.save_bars5("TX", [(NS, 1.0, 2.0, 1.0, 1.5, 1.0)], "CNYES", now)
    FD.save_bars5("TX", a, "FIX", now)
    FD.save_bars5("TX", [(NS, 9.0, 9.0, 9.0, 9.0, 9.0)], "CNYES", now)
    assert FD.load_bars5("TX", NS)[0][4] == 3.0
    FD.save_bars5("TX", [(NS, 5.0, 5.0, 5.0, 5.0, 5.0)], "TAIFEX", now)
    FD.save_bars5("TX", a, "FIX", now)
    assert FD.load_bars5("TX", NS)[0][4] == 5.0 and FD.locked_bars5("TX", NS)[NS][1] == 5.0


def test_mismatch_days():
    """根數夠、收盤跟日 K 對不上 → 重抓逐筆檔；已經是逐筆檔就不再抓"""
    d0 = ts(2026, 12, 23, 8, 45)
    day = [(d0 + i * 300, 100.0, 110.0, 90.0, 100.0, 1.0) for i in range(60)]
    FD.save_bars5("TX", day, "CNYES", d0 + 99999)
    fd = pd.DataFrame([{"date": "2026-12-23", "sess": "day", "h": 110.0, "l": 90.0, "c": 133.0}])
    assert FD.mismatch_tx_days(["2026-12-23"], {}, fd) == ["2026-12-23"]
    assert FD.mismatch_tx_days(["2026-12-23"], {}, fd.assign(c=100.0)) == []
    FD.save_bars5("TX", day, "TAIFEX", d0 + 99999)
    assert FD.mismatch_tx_days(["2026-12-23"], {}, fd) == []


def test_settlement_day_ticks_keep_near_month():
    s0 = ts(2026, 12, 15, 15)
    d0 = ts(2026, 12, 16, 8, 45)
    ks = [s0 + i * 300 for i in range(168)] + [d0 + i * 300 for i in range(60)]
    end = ts(2026, 12, 16, 13, 30)
    agg = {"202612": {k: [100, 100, 100, 100, 1] for k in ks if k < end}, "202701": {k: [130, 130, 130, 130, 9] for k in ks}}
    r = {x[0]: x[4] for x in FD.select_tick_month(agg)}
    assert r[s0] == 100 and r[end - 300] == 100 and r[end] == 130 and len(r) == 228
    assert {x[4] for x in FD.select_tick_month({"202612": agg["202701"], "202701": {k: [1, 1, 1, 1, 1] for k in ks}})} == {130}


def test_price_same_source_and_basis():
    x = {"c": 37778.0, "h": 37890.0, "l": 37300.0}
    q = {"price": 37825.0, "high": 37922.0, "low": 37272.0, "ts": ts(2026, 12, 23, 23, 17) + 16}
    y, when = S._use_quote(x, q, "23:17:40")
    assert (y["c"], y["h"], y["l"], when) == (37825.0, 37922.0, 37272.0, "23:17:16")
    assert S._use_quote(x, {**q, "stale_quote": True}, "a") == (x, "a") and S._use_quote(x, {**q, "price": 45000.0}, "a") == (x, "a")
    FD.save_bars5("TX", [(ts(2026, 12, 23, 13, 25), 1.0, 1.0, 1.0, 37337.0, 1.0)], "CNYES")
    assert S._tx_at_1330("2026-12-23") == 37337.0 and S._tx_at_1330("2026-12-22") is None


def test_bt_numbers_and_page():
    m, v = TN.stats()["fwd"], TN.stats()["rev"]
    assert m["n"] > 400 and v["n"] > 1000 and len(m["parts"]) == len(v["parts"]) == 3 and set(TN.stats()["legs"]) == {"15", "30", "60"}
    js = (ROOT / "regime-frontend" / "wave.js").read_text(encoding="utf-8")
    assert "還沒過統計門檻" in js and "逆大方向" in js and "順大方向" in js and "不追突破" in js and "美股開盤突破" not in js
