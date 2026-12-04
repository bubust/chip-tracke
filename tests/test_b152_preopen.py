"""B152 盤前試撮追蹤（低開急拉／跌停翻平／壓綠翻平＋開盤 1:3）：合成 MIS 資料、tmp_path 資料庫，不連網
python -m pytest tests/test_b152_preopen.py -q"""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import preopen_live as P  # noqa: E402
import tape_live as T  # noqa: E402

Y, DN = 100.0, 90.0
S0, S850, S900 = P.T_START, P.T_850, P.T_900


def _path(f, a=S0, b=S900):
    return [(t, round(f(t), 2)) for t in range(a, b, 10)]


def test_trial_price_sources():
    assert P.trial_price({"z": "101.5", "pz": "99"}) == (101.5, "z")
    assert P.trial_price({"z": "-", "pz": "99.5"}) == (99.5, "pz")
    assert P.trial_price({"z": "-", "b": "98_97", "a": "98_99"}) == (98.0, "ba")
    assert P.trial_price({"z": "-", "b": "98_97", "a": "99_100"}) == (98.0, "b")
    assert P.trial_price({"z": "-", "b": "0_0", "a": "99_100"}) == (99.0, "a")
    assert P.trial_price({"z": "-", "b": "-", "a": "-"}) == (None, None)


def test_limit_flip():
    """跌停壓到 08:50、之後翻到昨收以上 → ⭐ 跌停翻平＋壓綠翻平＋低開急拉"""
    c = P.classify(_path(lambda t: 90 if t < S850 else 100 + (t - S850) * 0.01), Y, DN)
    assert c["ok"] and c["limit_flip"] and c["green_flip"] and c["surge"]
    assert c["limit_share"] == 1 and P.hms(c["flip_ts"]) == "08:50:00" and c["low_pct"] == -0.1


def test_green_flip_not_limit():
    c = P.classify(_path(lambda t: 97 if t < S850 else 101), Y, DN)
    assert c["green_flip"] and not c["limit_flip"] and c["limit_share"] == 0
    assert c["surge"]                                                              # 低 3%、08:50 後拉 4%
    assert not P.classify(_path(lambda t: 99 if t < S850 else 101), Y, DN)["surge"]   # 只低 1%：不算低開急拉，壓綠翻平照標
    assert P.classify(_path(lambda t: 99 if t < S850 else 101), Y, DN)["green_flip"]


def test_green_no_flip_and_pressing():
    c = P.classify(_path(lambda t: 95), Y, DN)
    assert c["ok"] and not (c["green_flip"] or c["limit_flip"] or c["surge"]) and c["pressing"]
    c = P.classify(_path(lambda t: 95, b=S0 + 150), Y, DN)                            # 盤前進行中、2.5 分鐘：壓低中
    assert not c["ok"] and c["pressing"]


def test_surge_requires_late_rise():
    early = P.classify(_path(lambda t: 95 + min(t - S0, 600) * 0.01), Y, DN)       # 08:40 就拉回 101，拉升在 08:50 前
    assert early["rise"] > 0.03 and not early["surge"]
    late = P.classify(_path(lambda t: 96 if t < S850 else 96 + (t - S850) * 0.03), Y, DN)
    assert late["surge"] and late["last"] >= 100


def test_not_enough_data():
    c = P.classify(_path(lambda t: 90, b=S0 + 150), Y, DN)                           # 15 筆
    assert not c["ok"] and c["n_early"] == 15 and not (c["surge"] or c["limit_flip"] or c["green_flip"])
    assert P.classify([], Y, DN)["ok"] is False and P.classify(_path(lambda t: 90), None, DN)["ok"] is False


def _it(sid, name, z, y=100.0, dn=90.0, up=110.0, o="-", v=0):
    return {"c": sid, "n": name, "z": z, "pz": "-", "b": "-", "a": "-", "y": str(y), "w": str(dn), "u": str(up), "o": o, "h": "-", "l": "-", "v": str(v),
            "tv": "0", "ts": "0", "t": "08:30:00"}


def _sim(sid, t):
    """2408：壓跌停到 08:50 後翻平拉到 +3%；1101：一直在平盤附近"""
    if sid == "2408":
        return 90 if t < S850 else min(90 + (t - S850) * 0.25, 103)
    return 100.0 + (t % 20) * 0.01


def test_pipeline_push_status_restart(tmp_path, monkeypatch):
    db, tdb = str(tmp_path / "pre.db"), str(tmp_path / "tape.db")
    P._STATE.update(day=None, checked=None)
    T._STATE.update(day=None, checked=None, st={}, watch=[], pre=set())
    sent, pt = [], {"sec": 0}

    def fetch(codes, mkt):
        t = pt["sec"]
        if t < S900:                                                  # 盤前：z 是 "-"，試撮價在 pz
            return [_it(s, n, "-") | {"pz": f"{_sim(s, t):.2f}"} for s, n in (("2408", "南亞科"), ("1101", "台泥"))]
        return [_it(s, n, f"{_sim(s, S900 - 10):.2f}", o="98.5") for s, n in (("2408", "南亞科"), ("1101", "台泥"))]

    watch = lambda d: (["2408", "1101"], {"2408": "twse", "1101": "twse"}, {"2408": "南亞科", "1101": "台泥"},     # noqa: E731
                       {"2408": "12/02、12/03 漲停", "1101": "成交值前 100"})
    send = lambda txt: sent.append(txt) or True                                                                   # noqa: E731
    res = []
    for sec in list(range(S0, S900, 10)) + [S900, S900 + 10, S900 + 20, S900 + 60, S900 + 100, S900 + 110]:
        pt["sec"] = sec
        now = datetime(2026, 12, 4, sec // 3600, sec % 3600 // 60, sec % 60, tzinfo=P.TW)
        res.append(P.tick(now, fetch_fn=fetch, watch_fn=watch, send_fn=send, db_path=db, tape_db=tdb))
    assert len(sent) == 1 and "2408 南亞科" in sent[0] and "1101" not in sent[0] and "△" in sent[0] and "還沒回測" in sent[0]
    assert P._STATE["pushed"]
    s = P.status(db, tdb, now=datetime(2026, 12, 4, 9, 1, 0, tzinfo=P.TW))
    assert s["day"] == "20261204" and s["live"] and s["n_watch"] == 2 and s["src_count"].get("pz", 0) > 100
    r = s["rows"][0]
    assert r["sid"] == "2408" and "limit_flip" in r["flags"] and r["flip"] and r["open"] == 98.5 and len(r["path"]) <= P.MAX_POINTS
    assert s["rows"][1]["flags"] == []
    # 標到的會被 tape_live 接走
    assert P.flagged("20261204", db) == [("2408", "twse", "南亞科")]
    T._STATE.update(day=None)
    T._prepare("20261204", lambda d: (["1101"], {"1101": "twse"}, {"1101": "台泥"}), tdb, pre_fn=lambda d: P.flagged(d, db))
    assert "2408" in T._STATE["watch"] and "2408" in T._STATE["pre"] and T._STATE["mkt"]["2408"] == "twse"
    # 外盤 1:3 顯示：tape 有資料
    T._STATE["st"]["2408"]["bars"] = {570: {"buy": 800, "sell": 200, "v": 1000}}
    r = P.status(db, tdb)["rows"][0]
    assert r["tape"]["good"] and r["tape"]["ratio"] == 0.8
    # 收盤
    cl = lambda codes, mkt: [dict(_it("2408", "南亞科", "104"), h="105", l="98", o="99"), dict(_it("1101", "台泥", "100.5"), h="101", l="99.5", o="100")]  # noqa: E731
    P.tick(datetime(2026, 12, 4, 13, 36, 0, tzinfo=P.TW), fetch_fn=cl, watch_fn=watch, db_path=db, tape_db=tdb)
    import sqlite3
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    d = {x["sid"]: dict(x) for x in c.execute("SELECT * FROM pre_day")}
    assert d["2408"]["close"] == 104 and d["2408"]["open"] == 98.5 and d["2408"]["high"] == 105 and d["2408"]["limit_flip"] == 1
    assert d["2408"]["tape_ratio"] == 0.8 and d["2408"]["tape75"] == 1 and d["2408"]["pushed"] == 1 and d["1101"]["surge"] == 0
    assert c.execute("SELECT COUNT(*) FROM pre_snap").fetchone()[0] > 0
    c.close()
    # 重開機：記憶體清掉，從資料庫重建
    P._STATE.update(day=None, checked=None, st={}, watch=[])
    T._STATE.update(day=None, checked=None, st={}, watch=[], pre=set())
    s2 = P.status(db, tdb, now=datetime(2026, 12, 5, 10, 0, 0, tzinfo=P.TW))
    assert s2["day"] == "20261204" and not s2["live"] and s2["closed"] and s2["rows"][0]["sid"] == "2408"
    r2 = s2["rows"][0]
    assert "limit_flip" in r2["flags"] and r2["close"] == 104 and r2["open"] == 98.5 and r2["flip"] == r["flip"]
    assert P.status(str(tmp_path / "none.db"))["rows"] == []


def test_tick_outside_hours_and_errors(tmp_path):
    assert P.tick(datetime(2026, 12, 5, 8, 40, tzinfo=P.TW))["skip"] == "時間外"        # 週六
    assert P.tick(datetime(2026, 12, 4, 8, 29, 50, tzinfo=P.TW))["skip"] == "時間外"
    assert P.tick(datetime(2026, 12, 4, 9, 0, 10, tzinfo=P.TW))["skip"] == "等開盤價"
    P._STATE.update(day=None)

    def boom(codes, mkt):
        raise RuntimeError("MIS 掛了")
    r = P.tick(datetime(2026, 12, 4, 8, 40, tzinfo=P.TW), fetch_fn=boom, watch_fn=lambda d: (["2408"], {"2408": "twse"}, {"2408": ""}, {"2408": "x"}),
               db_path=str(tmp_path / "p.db"))
    assert "error" in r and P._STATE["error"]
    assert P.flagged("20261204", str(tmp_path / "nope.db")) == []


def test_strong_list(tmp_path):
    import sqlite3
    import pandas as pd
    db = str(tmp_path / "px.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE price_daily (date TEXT, stock_id TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, name TEXT)")
    days = ["20261125", "20261126", "20261127", "20261130", "20261201", "20261202", "20261203"]
    for sid, cl in {"2408": [100, 100, 100, 100, 100, 110, 110], "1101": [100, 103, 106, 109, 112, 115, 121], "2330": [100] * 7, "9999": [100, 100, 100, 100, 100, 110, 110]}.items():
        for d, p in zip(days, cl):
            c.execute("INSERT INTO price_daily VALUES (?,?,?,?,?,?,?,?)", (d, sid, p, p, p, p, 1000, ""))
    c.commit()
    c.close()
    df = pd.DataFrame({"stock_id": ["2408", "1101", "2330"], "stock_name": ["南亞科", "台泥", "台積電"], "type": ["twse"] * 3})
    ids, mkt, names, why = P.strong_list("20261204", db, df)
    assert ids == ["2408", "1101"] or ids == ["1101", "2408"]
    assert why["2408"] == "12/02 漲停" and why["1101"].startswith("5 日 +17%") and "9999" not in ids and "2330" not in ids
