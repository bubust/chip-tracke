"""B189 永豐 Shioaji 共用連線：不連網，用假的 api 測
python -m pytest tests/test_b189_sj.py -q"""
import os
import sys
import time
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sj_client as SJ  # noqa: E402
from wave import futdata as FD, data as D  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _use_file(tmp_path, monkeypatch):
    monkeypatch.setattr(SJ, "USE_FILE", str(tmp_path / "use.jsonl"))
    monkeypatch.setattr(SJ, "CON_DIR", str(tmp_path / "con"))

LOCAL = 8 * 3600


def _ns(epoch):
    return int((epoch + LOCAL) * 1e9)                   # 永豐：台灣時間當 UTC、奈秒


class FakeCats(dict):
    def __getitem__(self, k):
        return dict.get(self, k)


class FakeApi:
    def __init__(self, snaps=None, remaining=400_000_000):
        tx = NS(code="TXFR1")
        self.Contracts = NS(Futures=NS(TXF=NS(TXFR1=tx)), Indexs=NS(TSE=NS(IX0001=NS(code="IX0001")), OTC=NS(IX0043=NS(code="IX0043"))),
                            Stocks=FakeCats({"2330": NS(code="2330")}))
        self._snaps = snaps or {}
        self.remaining = remaining
        self.logged = False

    def login(self, api_key, secret_key, subscribe_trade=True):
        assert api_key == "k" and secret_key == "s" and subscribe_trade is False
        self.logged = True

    def fetch_contracts(self, contract_download=False):
        pass

    def set_session_down_callback(self, cb):
        self.down = cb

    def snapshots(self, cons):
        return [self._snaps[c.code] for c in cons if c.code in self._snaps]

    def usage(self):
        return NS(bytes=1, limit_bytes=524288000, remaining_bytes=self.remaining, connections=1)


def _snap(code, close, chg, epoch, **kw):
    return NS(code=code, close=close, change_price=chg, change_rate=round(chg / (close - chg) * 100, 2), open=kw.get("o", close),
              high=kw.get("h", close), low=kw.get("l", close), total_volume=100, total_amount=1e6, volume=1, buy_price=close - 1,
              sell_price=close + 1, buy_volume=3, sell_volume=4, volume_ratio=1.1, yesterday_volume=90, tick_type="TickType.Buy", ts=_ns(epoch))


def _login(monkeypatch, api):
    monkeypatch.setenv("SHIOAJI_API_KEY", "k")
    monkeypatch.setenv("SHIOAJI_SECRET_KEY", "s")
    monkeypatch.delenv("SHIOAJI_DISABLE", raising=False)
    SJ._reset_for_tests()
    SJ._login_worker(lambda: api)
    assert SJ._ST["state"] == "ok" and api.logged


def test_ts_epoch_taiwan_time_stored_as_utc():
    # 2330 12/15 開盤那筆：永豐 ts＝1797325202487062000（＝09:00:02 UTC 的數字）→ 真正是台灣 09:00:02
    e = SJ.ts_epoch(1797325202487062000)
    assert time.strftime("%H:%M:%S", time.gmtime(e + LOCAL)) == "09:00:02"
    assert SJ.ts_epoch(None) is None and SJ.ts_epoch(0) is None


def test_disabled_without_keys(monkeypatch):
    monkeypatch.delenv("SHIOAJI_API_KEY", raising=False)
    SJ._reset_for_tests()
    assert SJ.get() is None and SJ._ST["thread"] is None and SJ.status()["enabled"] is False
    monkeypatch.setenv("SHIOAJI_API_KEY", "k")
    monkeypatch.setenv("SHIOAJI_SECRET_KEY", "s")
    monkeypatch.setenv("SHIOAJI_DISABLE", "1")
    assert SJ.get() is None and SJ._ST["thread"] is None


def test_login_fail_backs_off(monkeypatch):
    monkeypatch.setenv("SHIOAJI_API_KEY", "k")
    monkeypatch.setenv("SHIOAJI_SECRET_KEY", "s")
    SJ._reset_for_tests()

    def boom():
        raise RuntimeError("bad key")
    SJ._login_worker(boom)
    assert SJ._ST["state"] == "fail" and SJ._ST["next_try"] > time.time() + 100
    SJ.start()                                          # 還沒到重試時間 → 不會再開執行緒
    assert SJ._ST["thread"] is None and "bad key" in SJ.status()["err"]
    SJ._reset_for_tests()


def test_quote_and_quota_guard(monkeypatch):
    now = time.time()
    api = FakeApi({"TXFR1": _snap("TXFR1", 36280.0, 295.0, now - 5, h=36400, l=35900), "IX0001": _snap("IX0001", 27000.5, -100.5, now - 3)})
    _login(monkeypatch, api)
    q = SJ.quote("TX")
    assert q["price"] == 36280.0 and q["ref"] == 35985.0 and abs(q["ts"] - (now - 5)) < 1 and q["high"] == 36400
    t = SJ.quote("TWII")
    assert t["price"] == 27000.5 and t["ref"] == 27101.0
    assert SJ.snapshots(["2330"]) == {}                 # 沒有快照的不在裡面
    api.remaining = 10 * 1024 * 1024                    # 流量快用完 → 停用、走備用
    SJ._ST["usage_t"] = 0
    assert SJ.get() is None and SJ._ST["state"] == "quota"
    SJ._reset_for_tests()


def test_fresh_quote_official_first_then_sj(monkeypatch):
    """B189 用戶：期交所能處理的就別改 → 期交所 → 永豐 → 鉅亨"""
    now = time.time()
    tq = {"v": {"price": 36270.0, "ref": 35985.0, "ts": int(now) - 2}}
    monkeypatch.setattr(FD, "fetch_taifex_quote", lambda now=None, post=None: tq["v"])
    monkeypatch.setattr(FD, "fetch_cnyes_quote", lambda sym, get=None: None)
    monkeypatch.setattr(SJ, "quote", lambda sym, api=None: {"price": 36280.0, "ref": 35985.0, "ts": int(now) - 4, "src": "永豐"})
    q = FD.fresh_quote("TX", now=now)
    assert q["src"] == "期交所 MIS" and q["price"] == 36270.0 and not q["stale_quote"]
    tq["v"] = {"price": 36000.0, "ref": 35985.0, "ts": int(now) - 900}             # 期交所卡住 → 永豐
    q = FD.fresh_quote("TX", now=now)
    assert q["src"] == "永豐" and q["price"] == 36280.0 and not q["stale_quote"]
    tq["v"] = None                                                                 # 期交所抓不到 → 永豐
    assert FD.fresh_quote("TX", now=now)["src"] == "永豐"
    monkeypatch.setattr(SJ, "quote", lambda sym, api=None: {"price": 36100.0, "ref": 35985.0, "ts": int(now) - 600, "src": "永豐"})
    tq["v"] = {"price": 36000.0, "ref": 35985.0, "ts": int(now) - 900}             # 都舊 → 用比較新的、標卡住
    q = FD.fresh_quote("TX", now=now)
    assert q["src"] == "永豐" and q["price"] == 36100.0 and q["stale_quote"]


def test_live_taiex_mis_first_then_sj(monkeypatch):
    now = time.time()
    t = SJ.datetime.fromtimestamp(now - 5, SJ.TW).strftime("%H:%M:%S")
    mis = {"v": {"date": "2026-12-16", "o": 1, "h": 2, "l": 1, "c": 27001.0, "y": 27101.0, "time": t, "src": "證交所 MIS"}}
    monkeypatch.setattr(D, "_mis_taiex", lambda: mis["v"])
    monkeypatch.setattr(SJ, "quote", lambda sym, api=None: {"price": 27000.5, "ref": 27101.0, "open": 27100.0, "high": 27150.0,
                                                            "low": 26990.0, "ts": int(now) - 5, "src": "永豐"} if sym == "TWII" else None)
    assert D.live_taiex()["src"] == "證交所 MIS"
    mis["v"] = None                                                                # 證交所抓不到 → 永豐
    x = D.live_taiex()
    assert x["src"] == "永豐" and x["c"] == 27000.5 and x["y"] == 27101.0 and x["h"] == 27150.0 and len(x["time"]) == 8
    q = FD.fresh_quote("TWII", now=now)
    assert q["src"] == "永豐" and q["price"] == 27000.5


# ── 逐筆累計（盤中掛單、盤前試撮）──
from datetime import datetime as _dt  # noqa: E402


def _tk(code, hms, px, vol, tt, sim=False, tot=0, day="2026-12-16"):
    return NS(code=code, datetime=_dt.strptime(f"{day} {hms}", "%Y-%m-%d %H:%M:%S"), close=px, volume=vol, tick_type=tt,
              simtrade=sim, intraday_odd=False, total_volume=tot)


def test_on_tick_excludes_auctions_and_after_hours():
    SJ._reset_for_tests()
    feed = [_tk("2330", "08:45:10", 2010.0, 0, 0, sim=True, tot=300), _tk("2330", "08:59:50", 2020.0, 0, 0, sim=True, tot=900),
            _tk("2330", "09:00:02", 2000.0, 5673, 2, tot=5673),          # 開盤集合競價（永豐標內盤）
            _tk("2330", "09:00:05", 2005.0, 10, 1, tot=5683),            # 外盤
            _tk("2330", "09:01:00", 2000.0, 2, 2, tot=5685),             # 內盤（小）
            _tk("2330", "09:02:00", 2000.0, 1600, 2, tot=7285),          # 內盤大單（2000×1600×1000 ≥ 300 萬）
            _tk("2330", "09:03:00", 2001.0, 3, 0, tot=7288),             # 分不出來
            _tk("2330", "13:30:00", 1995.0, 900, 2, tot=8188),           # 收盤集合競價
            _tk("2330", "14:30:00", 1995.0, 31, 2, tot=8219)]            # 盤後定價
    for t in feed:
        SJ.on_tick(t)                                                    # 一個參數
    SJ.on_tick("exchange", _tk("2330", "09:04:00", 2002.0, 1, 1, tot=8220))   # 兩個參數也可以（版本不同）
    with SJ._TLOCK:
        s = dict(SJ._TK["2330"])
    assert (s["sim"], s["sim_t"], s["sim_vol"]) == (2020.0, "08:59:50", 900)
    assert (s["auc"], s["out"], s["in"], s["bin"], s["bout"], s["unk"], s["post"]) == (5673, 11, 1602, 1602, 10, 3, 931)   # 大單＝單筆 ≥ 300 萬：台積電 2 張就算
    assert s["close_px"] == 1995.0 and s["high"] == 2005.0 and s["open"] == 2000.0 and s["price"] == 2002.0
    SJ._reset_for_tests()


def test_classify_uses_sj_counters():
    import tape_live as TL
    prev = {"v": 100, "price": 10.0, "bid": 9.9, "ask": 10.0, "side": 0, "sj": {"out": 50, "in": 30, "bout": 0, "bin": 0, "unk": 0, "auc": 20}}
    cur = {"v": 140, "price": 9.9, "tv": 5, "sj": {"out": 80, "in": 35, "bout": 10, "bin": 0, "unk": 5, "auc": 20}}
    c = TL.classify(prev, cur)
    assert (c["buy"], c["sell"], c["bbuy"], c["bsell"], c["unk"], c["side"]) == (30, 5, 10, 0, 5, 1)   # 價格往下但其實外盤多：照交易所標的
    assert TL.classify({**prev, "sj": None}, cur)["buy"] == 0                                        # 剛換成永豐：先當基準
    back = {**cur, "sj": {k: 0 for k in cur["sj"]}}
    assert TL.classify(prev, back)["buy"] == 0                                                       # 累計歸零（重新登入）→ 跳過


def test_fetch_sj_items(monkeypatch):
    import tape_live as TL
    now = time.time()
    api = FakeApi({"2330": _snap("2330", 2005.0, -45.0, now - 1)})
    api.Contracts.Stocks["2330"].reference, api.Contracts.Stocks["2330"].limit_up, api.Contracts.Stocks["2330"].limit_down = 2050.0, 2255.0, 1845.0
    api.Contracts.Stocks["2330"].name = "台積電"
    api.subscribe = lambda k, **kw: None  # 真的 shioaji 在時會多傳 version=
    api.set_on_tick_stk_v1_callback = lambda cb: None
    _login(monkeypatch, api)
    TL._SJ_SNAP.clear()
    for t in (_tk("2330", "09:00:02", 2000.0, 5673, 2, tot=5673, day=time.strftime("%Y-%m-%d", time.gmtime(now + LOCAL))),
              _tk("2330", "09:00:05", 2005.0, 10, 1, tot=5683, day=time.strftime("%Y-%m-%d", time.gmtime(now + LOCAL)))):
        SJ.on_tick(t)
    open_t = SJ.datetime.now(SJ.TW).replace(hour=9, minute=30)
    items, miss = TL._fetch_sj(["2330", "9999"], stream=True, now=open_t)
    assert miss == ["9999"] and len(items) == 1
    it = items[0]
    assert it["z"] == 2005.0 and it["v"] == 5683 and it["_sj"]["out"] == 10 and it["_sj"]["auc"] == 5673 and it["u"] == 2255.0
    q = TL.parse_item(it)
    assert q["price"] == 2005.0 and q["bid"] == 2004.0 and q["ask"] == 2006.0 and q["sj"]["out"] == 10 and q["y"] == 2050.0
    pre = TL._fetch_sj(["2330"], stream=True, now=open_t.replace(hour=8, minute=50))[0][0]
    assert pre["z"] == "-" and pre["b"] == "-" and pre["sjz"] is None                               # 盤前：沒有試撮價就不猜
    import preopen_live as PL
    assert PL.trial_price({**pre, "sjz": 2020.0}) == (2020.0, "永豐試撮")
    SJ._reset_for_tests()


def test_stream_stale_and_quota_unsub(monkeypatch):
    import tape_live as TL
    now = time.time()
    assert TL._stream_stale({"ts": now, "vol": 900}, {"ep": now - 200, "vol": 800})                # 快照新 3 分多鐘、量多 → 卡住
    assert not TL._stream_stale({"ts": now, "vol": 800}, {"ep": now - 200, "vol": 800})            # 量一樣＝這檔真的沒成交
    assert not TL._stream_stale({"ts": now, "vol": 900}, {"ep": now - 30, "vol": 800})
    api = FakeApi({})
    unsub = []
    api.subscribe = lambda k, **kw: None
    api.unsubscribe = lambda k, **kw: unsub.append(k.code)
    api.set_on_tick_stk_v1_callback = lambda cb: None
    _login(monkeypatch, api)
    assert SJ.subscribe_ticks(["2330"]) == {"2330"}
    api.remaining = 1
    SJ._ST["usage_t"] = 0
    assert SJ.get() is None and unsub == ["2330"] and SJ._SUB["codes"] == set()                   # 流量快用完 → 訂閱也停
    SJ._reset_for_tests()


def test_stream_dead_relogin_with_cooldown(monkeypatch):
    api = FakeApi({})
    _login(monkeypatch, api)
    calls = []
    monkeypatch.setattr(SJ, "start", lambda api_factory=None, relogin=False: calls.append(relogin))
    assert SJ.stream_dead("test") is True and calls == [True]
    assert SJ.stream_dead("again") is False and calls == [True]                                   # 15 分鐘內不會再重登
    assert SJ.status()["stream_restarts"] == 1
    SJ._reset_for_tests()


def test_usage_log_says_where_it_went(monkeypatch):
    """B289：每次查流量記一行（剛登入的標 login）、附累計次數；用完標 quota"""
    api = FakeApi({"2330": _snap("2330", 100.0, 1.0, time.time())})
    _login(monkeypatch, api)
    SJ.start(lambda: api)
    for _ in range(50):
        if SJ._ST["api"]:
            break
        time.sleep(.02)
    assert SJ.get() is api
    SJ.snapshots(["2330"], api)
    SJ._ST["usage_t"], api.remaining = 0.0, 10_000_000
    assert SJ.get() is None
    rows = SJ.status(1)["use"]
    assert [r["ev"] for r in rows] == ["login", "", "quota"] and rows[0]["login"] == 1 and rows[-1]["snap_codes"] == 1 and rows[-1]["left"] == 10.0
    assert "use" not in SJ.status()
    SJ._reset_for_tests()


def test_depth_uses_ticks_we_already_have(monkeypatch):
    """B289：有訂閱而且收滿 → 五檔明細直接用，不再跟永豐抓；沒訂閱照舊另外抓"""
    from datetime import datetime
    import depth_live as DL
    SJ._reset_for_tests()
    now = datetime.now(SJ.TW).replace(hour=10, minute=0, second=0, microsecond=0)
    tk = lambda i: NS(code="2330", datetime=now, close=100 + i, volume=1, tick_type=1 + i % 2, simtrade=False, total_volume=i + 1, intraday_odd=False)   # noqa: E731
    SJ._SUB["codes"] = {"2330"}
    for i in range(59):
        SJ.on_tick(tk(i))
    assert SJ.last_ticks("2330") is None                                  # 還沒收滿 60 筆
    SJ.on_tick(tk(59)), SJ.on_tick(tk(60))
    x = SJ.last_ticks("2330")
    assert len(x) == 60 and x[0]["p"] == 160 and x[0]["s"] == 1 and x[1]["s"] == -1 and "ring" not in SJ.tick_state(["2330"])["2330"]
    api = NS(ticks=lambda *a, **k: (_ for _ in ()).throw(AssertionError("不該再抓")))
    monkeypatch.setattr(SJ, "get", lambda: api)
    monkeypatch.setattr(SJ, "contract", lambda a, c: object())
    assert DL.sj_ticks("2330", now.strftime("%Y%m%d")) == x and SJ._CNT["hist"] == 0
    SJ._SUB["codes"] = set()
    assert SJ.last_ticks("2330") is None
    SJ._reset_for_tests()


def test_contracts_downloaded_once_a_day(monkeypatch):
    """B290：下載一次約 62 MB → 同一天再登入讀硬碟；讀不出來或換日才重新下載"""
    from datetime import datetime
    api, asked = FakeApi(), []
    api.fetch_contracts = lambda contract_download=False: asked.append(contract_download)
    assert SJ._fetch_contracts(api) is False and SJ._fetch_contracts(api) is True and asked == [True, False]
    monkeypatch.setattr(SJ, "_con_day", lambda now=None: "20990101")
    assert SJ._fetch_contracts(api) is False and asked[-1] is True
    api.Contracts.Stocks = FakeCats({})                                   # 讀出來是空的 → 重新下載
    assert SJ._fetch_contracts(api) is False and asked[-2:] == [False, True]
    monkeypatch.undo()
    d = lambda h, m: SJ._con_day(datetime(2026, 12, 31, h, m))            # noqa: E731
    assert d(8, 4) == "20261230" and d(8, 5) == "20261231"
