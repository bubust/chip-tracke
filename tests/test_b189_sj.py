"""B189 永豐 Shioaji 共用連線：不連網，用假的 api 測
python -m pytest tests/test_b189_sj.py -q"""
import os
import sys
import time
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sj_client as SJ  # noqa: E402
from wave import futdata as FD, data as D  # noqa: E402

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


def test_fresh_quote_prefers_sj_then_falls_back(monkeypatch):
    now = time.time()
    monkeypatch.setattr(FD, "fetch_taifex_quote", lambda now=None, post=None: {"price": 36270.0, "ref": 35985.0, "ts": int(now) - 2})
    monkeypatch.setattr(FD, "fetch_cnyes_quote", lambda sym, get=None: None)
    monkeypatch.setattr(SJ, "quote", lambda sym, api=None: {"price": 36280.0, "ref": 35985.0, "ts": int(now) - 4, "src": "永豐"})
    q = FD.fresh_quote("TX", now=now)
    assert q["src"] == "永豐" and q["price"] == 36280.0 and not q["stale_quote"]
    monkeypatch.setattr(SJ, "quote", lambda sym, api=None: {"price": 36000.0, "ref": 35985.0, "ts": int(now) - 900, "src": "永豐"})
    q = FD.fresh_quote("TX", now=now)                   # 永豐的舊了 → 期交所
    assert q["src"] == "期交所 MIS" and q["price"] == 36270.0
    monkeypatch.setattr(SJ, "quote", lambda sym, api=None: None)
    assert FD.fresh_quote("TX", now=now)["src"] == "期交所 MIS"


def test_live_taiex_sj_first(monkeypatch):
    now = time.time()
    monkeypatch.setattr(SJ, "quote", lambda sym, api=None: {"price": 27000.5, "ref": 27101.0, "open": 27100.0, "high": 27150.0,
                                                            "low": 26990.0, "ts": int(now) - 5, "src": "永豐"} if sym == "TWII" else None)
    x = D.live_taiex()
    assert x["c"] == 27000.5 and x["y"] == 27101.0 and x["h"] == 27150.0 and len(x["time"]) == 8
