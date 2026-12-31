"""B146 盤中掛單「尾盤偷吃」（PLAN-B146）：MIS 快照 → 外盤／內盤、大單、1 分 K；四個條件＋1 分 K MACD；排程（合成資料，不連網）
python -m pytest tests/test_b146_tape.py -q"""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tape_live as T  # noqa: E402


def _it(sid="9999", z="100", v=1000, tv=10, b="99.9_99.8", a="100_100.1", g="50_60", f="200_300"):
    return {"c": sid, "n": "測試", "z": z, "v": str(v), "tv": str(tv), "b": b, "a": a, "g": g, "f": f, "u": "110", "w": "90", "y": "100", "h": "101", "l": "99"}


def test_parse_item():
    q = T.parse_item(_it())
    assert (q["price"], q["v"], q["tv"], q["bid"], q["ask"], q["bid5"], q["ask5"], q["up"]) == (100, 1000, 10, 99.9, 100, 110, 500, 110)
    assert T.parse_item(_it(z="-"))["price"] is None and T.parse_item({}) is None


def test_classify_outside_inside_big():
    p = T.parse_item(_it())
    assert T.classify(p, T.parse_item(_it(z="100", v=1010)))["buy"] == 10            # 碰到前一次賣價 100＝外盤
    c = T.classify(p, T.parse_item(_it(z="99.9", v=1010)))
    assert c["sell"] == 10 and c["side"] == -1                                       # 碰到買價＝內盤
    big = T.classify(p, T.parse_item(_it(z="100", v=1040, tv=30)))                  # 30 張 × 100 × 1000＝300 萬＝大單
    assert big["buy"] == 40 and big["bbuy"] == 30
    assert T.classify(p, T.parse_item(_it(z="100", v=1040, tv=29)))["bbuy"] == 0
    assert T.classify(p, T.parse_item(_it(z="-", v=1010)))["unk"] == 10               # 沒有成交價＝未分類
    assert T.classify(None, p)["buy"] == 0 and T.classify(p, p)["buy"] == 0


def test_macd_state():
    assert T.macd_state([100.0] * 20) is None
    down = [100 - 0.05 * k for k in range(40)]
    assert T.macd_state(down + [98.05 + 0.08]) == "pre_golden"                        # 還是負的、連 3 根變大
    assert T.macd_state(down + [98.05 + 0.08 * k for k in range(1, 3)]) == "golden"  # 剛翻正
    assert T.macd_state(down + [98.05 + 0.08 * k for k in range(1, 8)]) == "up"      # 翻正超過 3 根
    up = [100 + 0.05 * k for k in range(40)]
    assert T.macd_state(up + [101.95 - 0.08 * k for k in range(1, 3)]) == "dead"


def _bars(n=40, buy=30, sell=10, bbuy=10, bsell=0, p0=100.0, step=0.0):
    return [{"m": 570 + k, "o": p0 + step * k, "h": p0 + step * k, "l": p0 + step * k, "c": p0 + step * k, "v": buy + sell, "buy": buy, "sell": sell,
             "bbuy": bbuy, "bsell": bsell, "unk": 0, "bid5": 100, "ask5": 300} for k in range(n)]


def test_evaluate_conditions():
    e = T.evaluate(_bars(), 100.0, up=110.0)
    assert e["ratio"] == 0.75 and all(e["long"].values()) and not any(e["short"][k] for k in ("c1", "c2", "c3"))   # ④ 壓著兩邊共用
    assert e["big_net"] == 400 and e["rng"] == 0
    e = T.evaluate(_bars(buy=10, sell=30, bbuy=0, bsell=10), 100.0, dn=90.0)
    assert all(e["short"].values()) and not e["long"]["c1"]
    assert not T.evaluate(_bars(), 110.0, up=110.0)["long"]["c4"]                      # 漲停了＝不是「壓著」
    assert not T.evaluate(_bars(step=0.1), 104.0)["long"]["c4"]                       # 30 分鐘漲 3%＝不是壓著
    assert not T.evaluate(_bars(n=20), 100.0)["long"]["c2"]                           # 不到 30 分鐘
    assert T.evaluate(_bars(buy=26, sell=14), 100.0)["long"]["c1"] and not T.evaluate(_bars(buy=25, sell=15), 100.0)["long"]["c1"]      # B288：65% 過、62.5% 不過
    assert not T.evaluate(_bars(buy=11, sell=29), 100.0)["short"]["c1"]               # 做空照舊要內盤 75%
    assert T.evaluate([], 100.0) == {"ok": False}


def test_tick_pipeline(tmp_path):
    """09:00 起每 6 秒：價格先慢慢往下再往上（都在 1.5% 內）、成交大多在賣價（外盤）、每次 40 張大單 → 出訊號、推一次；13:31 記收盤"""
    db = str(tmp_path / "tape.db")
    T._STATE["day"] = None
    sent, st = [], {"v": 0}

    def price_at(m):                                                   # 09:00＝540
        k = m - 540
        return round(100 - 0.02 * k if k < 45 else 99.1 + 0.03 * (k - 45), 2)

    def fetch(codes, mkt, now=None):
        m = st["m"]
        st["v"] += 40
        p = price_at(m)
        return [_it(z=f"{p}", v=st["v"], tv=40, b=f"{p - 0.1:.2f}_{p - 0.2:.2f}", a=f"{p:.2f}_{p + 0.1:.2f}")]

    def watch(day):
        return ["9999"], {"9999": "twse"}, {"9999": "測試"}

    for m in range(540, 600):
        for sec in range(0, 60, 6):
            st["m"] = m
            now = datetime(2026, 12, 3, m // 60, m % 60, sec, tzinfo=T.TW)
            T.tick(now, fetch_fn=fetch, watch_fn=watch, send_fn=lambda t: sent.append(t) or True, db_path=db)
    s = T.live_status(db)
    assert s["n_watch"] == 1 and s["rows"] and s["rows"][0]["ratio"] > 0.9
    assert [x["side"] for x in s["sigs"]] == [1] and len(sent) == 1 and "9999 測試" in sent[0] and "△" in sent[0]
    T.tick(datetime(2026, 12, 3, 13, 31, 0, tzinfo=T.TW), fetch_fn=lambda c, m: [_it(z="105", v=st["v"])], watch_fn=watch, db_path=db)
    s = T.live_status(db)
    assert s["closed"] and s["sigs"][0]["close"] == 105 and s["sigs"][0]["ret"] > 0
    ex = T.bars_export("20261203", db)
    assert ex["days"] == ["20261203"] and len(ex["bars"]) >= 59 and ex["sigs"][0]["pushed"] == 1 and ex["close"][0]["close"] == 105
    T._STATE["day"] = None                                             # 機器重開：今天錄過的接回來
    T._prepare("20261203", watch, db)
    assert len(T._STATE["st"]["9999"]["bars"]) >= 59


def test_tick_outside_hours(tmp_path):
    assert T.tick(datetime(2026, 12, 5, 10, 0, tzinfo=T.TW))["skip"] == "時間外"        # 週六
    assert T.tick(datetime(2026, 12, 3, 8, 59, tzinfo=T.TW))["skip"] == "時間外"


def test_add_own_stock_live(tmp_path):
    """用戶「我想要看即時的」：自己加的股票盤中馬上開始錄；外盤比、大單每 6 秒更新（不用等每分鐘的判斷）"""
    db = str(tmp_path / "tape.db")
    T._STATE["day"] = None
    watch = lambda d: (["9999"], {"9999": "twse"}, {"9999": "測試"})   # noqa: E731
    info = lambda sid: ("tpex", "富喬") if sid == "1815" else None      # noqa: E731
    assert not T.add_extra("0000", db, info)["ok"]
    assert T.add_extra("1815", db, info)["ok"] and T.extra_list(db) == ["1815"]
    st = {"v": 0}

    def fetch(codes, mkt):
        st["v"] += 40
        return [_it(sid=s, z="100", v=st["v"], tv=40) for s in codes]
    for sec in range(0, 30, 6):
        T.tick(datetime(2026, 12, 4, 10, 0, sec, tzinfo=T.TW), fetch_fn=fetch, watch_fn=watch, send_fn=lambda t: True, db_path=db)
    s = T.live_status(db)
    r = {x["sid"]: x for x in s["rows"]}
    assert s["rows"][0]["sid"] == "1815" and r["1815"]["mine"] and T._STATE["mkt"]["1815"] == "tpex"
    assert r["1815"]["ratio"] == 1.0 and r["1815"]["buy"] == 160 and r["1815"]["big_net"] == 160
    T.del_extra("1815", db)
    assert T.extra_list(db) == []


def test_replay_last_day_after_restart(tmp_path):
    """B147 用戶「可以顯示最後一盤的資料嗎」：伺服器重開（記憶體清空）後，從資料庫把最後一盤重算出來，訊號和收盤都在"""
    db = str(tmp_path / "tape.db")
    T._STATE["day"] = None
    st = {"v": 0}
    watch = lambda d: (["9999"], {"9999": "twse"}, {"9999": "測試"})   # noqa: E731

    def fetch(codes, mkt):
        st["v"] += 40
        p = 100 - 0.02 * (st["m"] - 540) if st["m"] < 585 else 99.1 + 0.03 * (st["m"] - 585)
        return [_it(z=f"{p:.2f}", v=st["v"], tv=40, b=f"{p - 0.1:.2f}_{p - 0.2:.2f}", a=f"{p:.2f}_{p + 0.1:.2f}")]
    for m in range(540, 600):
        for sec in range(0, 60, 6):
            st["m"] = m
            T.tick(datetime(2026, 12, 4, m // 60, m % 60, sec, tzinfo=T.TW), fetch_fn=fetch, watch_fn=watch, send_fn=lambda t: True, db_path=db)
    T.tick(datetime(2026, 12, 4, 13, 31, tzinfo=T.TW), fetch_fn=lambda c, m: [_it(z="105", v=st["v"])], watch_fn=watch, db_path=db)
    live = T.live_status(db)
    T._STATE.update(day=None, checked=None, st={}, sigs={}, watch=[])  # 重開
    s = T.live_status(db)
    assert s["replay"] and s["day"] == "20261204" and s["closed"] and s["checked"] == "09:59"
    r = s["rows"][0]
    assert r["sid"] == "9999" and r["name"] == "測試" and r["price"] == 105 and r["ratio"] == live["rows"][0]["ratio"] and r["ratio"] > 0.9
    assert [x["side"] for x in s["sigs"]] == [1] and s["sigs"][0]["close"] == 105 and s["sigs"][0]["ret"] > 0 and s["sigs"][0]["name"] == "測試"
    assert T.replay_status(db_path=str(tmp_path / "empty.db"))["rows"] == []      # 還沒錄過：空的、不會壞


def test_wide_check():
    """B147 第二層：每分鐘一次快照，價格壓著＋量突然放大才升級"""
    sn = [(m, 100.0, 1000 + 10 * (m - 570)) for m in range(570, 611)]           # 每分鐘 10 張
    assert T.wide_check(sn, 610, 100.0) is None                                     # 量沒放大
    hot = sn[:31] + [(m, 100.2, sn[30][2] + 40 * (m - 600)) for m in range(601, 611)]   # 最近 10 分鐘每分鐘 40 張＝4 倍、400 張
    w = T.wide_check(hot, 610, 100.2, up=110.0)
    assert w and w["vx"] == 4.0 and w["vol10"] == 400 and w["rng"] < 0.01
    assert T.wide_check(hot, 610, 110.0, up=110.0) is None                          # 漲停了
    assert T.wide_check([(m, 100 + 0.1 * max(0, m - 580), v) for m, p, v in hot], 610, 103.0) is None   # 30 分鐘漲 3%＝沒壓著
    assert T.wide_check(hot[25:], 610, 100.2) is None                               # 不到 30 分鐘的資料
    small = sn[:31] + [(m, 100.0, sn[30][2] + 15 * (m - 600)) for m in range(601, 611)]  # 1.5 倍 → 不夠
    assert T.wide_check(small, 610, 100.0) is None


def test_wide_promote_pipeline(tmp_path):
    """B147 兩層：第二層每 6 秒輪一組（每檔每分鐘一次）；8888 10:00 起量放大、價格壓著 → 升到第一層開始錄；重開接回來、最後一盤標升級"""
    db = str(tmp_path / "tape.db")
    T._STATE["day"] = None
    watch = lambda d: (["9999"], {"9999": "twse"}, {"9999": "測試"})            # noqa: E731
    wide = lambda d: (["8888", "7777"], {"8888": "twse", "7777": "tpex"}, {"8888": "爆量", "7777": "安靜"})   # noqa: E731
    vol = {"9999": 0, "8888": 0, "7777": 0}
    asked = []

    def fetch(codes, mkt):
        asked.append(list(codes))
        out = []
        for s in codes:
            vol[s] += (60 if s == "8888" and cur["m"] >= 600 else 2)
            out.append(_it(sid=s, z="100", v=vol[s], tv=1))
        return out
    cur = {}
    for m in range(540, 620):
        for sec in range(0, 60, 6):
            cur["m"] = m
            T.tick(datetime(2026, 12, 7, m // 60, m % 60, sec, tzinfo=T.TW), fetch_fn=fetch, watch_fn=watch, send_fn=lambda t: True, db_path=db, wide_fn=wide)
    assert "8888" in T._STATE["promo"] and "7777" not in T._STATE["promo"] and "8888" in T._STATE["watch"]
    pm = T._STATE["promo"]["8888"]["m"]
    assert 601 <= pm <= 612                                                        # 量放大幾分鐘內就升
    s = T.live_status(db)
    r = {x["sid"]: x for x in s["rows"]}
    assert r["8888"]["promo"]["time"] == f"{pm // 60:02d}:{pm % 60:02d}" and r["9999"]["promo"] is None and s["n_promo"] == 1 and s["n_wide"] == 2
    assert all(len(a) <= 2 for a in asked)                                         # 第二層每次只問一組
    T._STATE["day"] = None                                                         # 重開：升上來的接回來
    T._prepare("20261207", watch, db, wide)
    assert "8888" in T._STATE["watch"] and "8888" not in T._STATE["wide"]["ids"]
    T._STATE.update(day=None, checked=None)
    rp = T.replay_status("20261207", db)
    assert {x["sid"]: x for x in rp["rows"]}["8888"]["promo"]["vx"] >= 3 and rp["n_promo"] == 1


def test_b149_book_side_without_price():
    """B149：證交所常常不給成交價（第一天只有 14% 有）→ 用五檔怎麼變推外盤／內盤"""
    p = T.parse_item(_it(z="-", v=1000, f="200_300", g="50_60"))
    assert p["mid"] == 99.95 and p["ask1v"] == 200 and p["bid1v"] == 50
    up = T.parse_item(_it(z="-", v=1010, b="100_99.9", a="100.1_100.2"))            # 買價跳到上一次賣價 100 以上
    assert T.classify(p, up)["buy"] == 10
    dn = T.parse_item(_it(z="-", v=1010, b="99.7_99.6", a="99.9_100"))              # 賣價掉到上一次買價 99.9 以下
    assert T.classify(p, dn)["sell"] == 10
    eat = T.parse_item(_it(z="-", v=1010, f="150_300", g="50_60"))                  # 價格沒動、賣價那檔少 50 張＝被買走
    assert T.classify(p, eat)["buy"] == 10
    hit = T.parse_item(_it(z="-", v=1010, f="200_300", g="20_60"))
    assert T.classify(p, hit)["sell"] == 10
    same = T.parse_item(_it(z="-", v=1010))
    assert T.classify(p, same)["unk"] == 10
    b = {}
    T.add_bar(b, 600, same, T.classify(p, same))
    assert b[600]["c"] == 99.95                                                     # 沒有成交價用買賣中間價


def test_low_coverage_not_counted():
    """B150：分得出外盤／內盤的量不到總量 5 成 → ① 不判、網站比例標「資料不足」（不會再出現一堆 100%／0%）"""
    bs = _bars()
    for b in bs:
        b["unk"] = 60                                                  # 每分鐘 40 張分得出、60 張分不出＝4 成
        b["v"] += 60
    e = T.evaluate(bs, 100.0, up=110.0)
    assert e["ratio"] == 0.75 and not e["long"]["c1"] and e["cov"] == 0.4
    r = T._row("9999", "測試", False, {"price": 100.0, "y": 99.0}, bs, e)
    assert r["ok_ratio"] is False and r["ratio"] == 0.75
    r = T._row("9999", "測試", False, {"price": 100.0, "y": 99.0}, _bars(), T.evaluate(_bars(), 100.0))
    assert r["ok_ratio"] is True
    r = T._row("9999", "測試", False, {"price": 100.0}, _bars(n=2), {})  # 量太少（80 張 < 200）
    assert r["ok_ratio"] is False


def test_fetch_even_batches(monkeypatch):
    """B150：101 檔平均切成 34＋34＋33（不是 50＋50＋1）；每次請求都記時間"""
    calls = []

    class C:
        def get(self, url, params=None, headers=None, timeout=None):
            calls.append(params["ex_ch"].count("|") + 1)

            class R:
                def json(self):
                    return {"msgArray": []}
            return R()
    monkeypatch.setattr(T, "_client", lambda: C())
    from warrant import mis_proxy as MP
    monkeypatch.setattr(MP, "MIN_INTERVAL", 0)
    T._perf_reset()
    T._fetch([str(1000 + i) for i in range(101)], {})
    assert sorted(calls) == [33, 34, 34] and T._STATE["perf"]["n_req"] == 3


def test_perf_in_status(tmp_path):
    """B150：/api/tape/status 帶每輪花幾秒、沒有成交價幾成"""
    db = str(tmp_path / "tape.db")
    T._STATE["day"] = None
    st = {"v": 0}

    def fetch(codes, mkt):
        st["v"] += 10
        return [_it(z="-" if st["v"] % 20 else "100", v=st["v"])]

    watch = lambda d: (["9999"], {"9999": "twse"}, {"9999": "測試"})   # noqa: E731
    for sec in range(0, 60, 6):
        T.tick(datetime(2026, 12, 3, 9, 31, sec, tzinfo=T.TW), fetch_fn=fetch, watch_fn=watch, db_path=db, push=False)
    p = T.live_status(db)["perf"]
    assert p["ticks"] == 10 and p["no_px_pct"] == 0.5 and p["avg_sec"] < 6 and p["last"]["at"] == "09:31:54"


def test_fetch_parallel_paced(monkeypatch):
    """B154：一輪幾批同時送（不再一批等一批），但全站送出間隔照樣守住（每 MIN_INTERVAL 一個）"""
    import threading
    import time as _t
    from warrant import mis_proxy as MP
    starts, lk = [], threading.Lock()

    class C:
        def get(self, url, params=None, headers=None, timeout=None):
            with lk:
                starts.append(_t.time())
            _t.sleep(0.3)                                                  # 證交所回應要 0.3 秒

            class R:
                def json(self):
                    return {"msgArray": [{"c": "x"}]}
            return R()
    monkeypatch.setattr(T, "_client", lambda: C())
    monkeypatch.setattr(MP, "MIN_INTERVAL", 0.1)
    MP._last_request = 0.0
    T._perf_reset()
    t0 = _t.time()
    out = T._fetch([str(1000 + i) for i in range(150)], {})
    took = _t.time() - t0
    assert len(out) == 3 and took < 0.75                                   # 一批一批要 ≥ 0.9 秒
    gaps = [b - a for a, b in zip(sorted(starts), sorted(starts)[1:])]
    assert min(gaps) >= 0.09 and MP._prio[0] == 0


def test_pace_priority(monkeypatch):
    """B154：盤中掛單等名額時，權證掃描（沒有 prio）先讓"""
    import threading
    import time as _t
    from warrant import mis_proxy as MP
    monkeypatch.setattr(MP, "MIN_INTERVAL", 0.2)
    MP._last_request = _t.time()
    order = []
    hi = threading.Thread(target=lambda: (MP.pace(prio=True), order.append("tape")))
    lo = threading.Thread(target=lambda: (MP.pace(), order.append("warrant")))
    hi.start()
    _t.sleep(0.02)
    lo.start()
    hi.join()
    lo.join()
    assert order == ["tape", "warrant"] and MP._prio[0] == 0


def test_b168_opening_auction_not_counted():
    """用戶 12/9 天品：開盤前累計量 0、開盤一次跳 716 張＝集合競價，不能整筆算外盤"""
    p0 = T.parse_item(_it(z="-", v=0))
    op = T.parse_item(_it(z="100", v=716))
    c = T.classify(p0, op)
    assert c["buy"] == 0 and c["sell"] == 0 and c["unk"] == 0 and c["auc"] == 716
    bars = {}
    T.add_bar(bars, 540, op, c)
    assert bars[540]["v"] == 0
    assert T.classify(op, T.parse_item(_it(z="100", v=726)))["buy"] == 10              # 開盤以後照常分


def test_short_side_is_recorded_but_not_pushed(tmp_path, monkeypatch):
    """B288 用戶 12/31（貼 🧊 2886 外盤 22%）：這種不用通知"""
    db, sent = str(tmp_path / "t.db"), []
    bad = {**T.evaluate(_bars(buy=10, sell=30, bbuy=0, bsell=10), 100.0), "sig_short": True, "sig_long": False, "macd": "pre_dead"}
    monkeypatch.setattr(T, "evaluate", lambda *a, **k: bad)
    monkeypatch.setitem(T._STATE, "st", {"2886": {"q": {"price": 42.15}, "bars": {}}})
    monkeypatch.setitem(T._STATE, "sigs", {})
    monkeypatch.setitem(T._STATE, "names", {"2886": "兆豐金"})
    new = T._evaluate_all("20261231", 656, datetime(2026, 12, 31, 10, 56), lambda t: sent.append(t) or True, True, db)
    assert [s for s, _ in new] == [-1] and not sent and ("2886", -1) in T._STATE["sigs"]
    good = {**bad, "sig_short": False, "sig_long": True, "ratio": .67, "big_net": 5, "macd": "golden"}
    monkeypatch.setattr(T, "evaluate", lambda *a, **k: good)
    T._evaluate_all("20261231", 657, datetime(2026, 12, 31, 10, 57), lambda t: sent.append(t) or True, True, db)
    assert len(sent) == 1 and "🔥 <b>2886" in sent[0] and "外盤 67%" in sent[0] and "🧊" not in sent[0]
