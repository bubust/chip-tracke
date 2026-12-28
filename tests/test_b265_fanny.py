"""B265 用戶 12/28 把 FANNY 也放進看盤圖，看到貼文當下就記、賺賠都留
python -m pytest tests/test_b265_fanny.py -q（不連網）"""
import json
from datetime import datetime
from pathlib import Path

import pytest

from test_b253_futlog import _day, _db, _night, _put, at   # noqa: F401
from wave import fanny as F, futdata as FD, watch as WT

ROOT = Path(__file__).resolve().parent.parent
DS = ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"]
FLAT = (40000, 40010, 39990, 40000)
END = at("2027-01-05", 12).timestamp()


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    WT._mem.clear(), F._done.clear()
    monkeypatch.setattr(FD, "live_bars", lambda s, get=None: [])


def bars(day=(), night=(), ds=DS, d0="2026-12-29"):
    """每天都平盤，只有 d0 的白天、晚上照給的走"""
    f = lambda p: [*p, *[FLAT] * 200]                                          # noqa: E731
    return F.Bars([b for d in ds for b in (*_day(d, path=f(day if d == d0 else ())), *_night(d, path=f(night if d == d0 else ())))])


def post(**k):
    return {"id": "F01", "post": "2026-12-29 09:12", "log": "2026-12-29 09:30", "side": 1, "how": "now", "sl": 39800, "tp": 40300, "y": "測試", **k}


def go(tr, B, now=END):
    q = F.run(tr, B, now)
    return q and (q["i"] - B.first[q["day"]], q["e"], q["her"]["x"], q["her"]["why"])


UP, DN = (40000, 40310, 39990, 40300), (40000, 40010, 39790, 39800)
BOTH = (40000, 40400, 39700, 40000)


def test_only_bars_after_the_post_count():
    assert go(post(), bars([UP] * 6 + [FLAT, FLAT, UP])) == (6, 40000, 40300, 2)          # 09:12 貼 → 09:15 那根（第 6 根）才進；之前的 UP 不算
    assert go(post(post="2026-12-29 09:15"), bars())[0] == 6                              # 剛好整點＝那根開盤
    assert go(post(post="2026-12-29 14:20"), bars())[0] == 60                             # 收盤後貼＝晚上第一根
    assert F.run(post(post="2026-12-29 07:00"), bars(), END)["i"] == bars().first["2026-12-29"]


def test_stop_first_and_gap():
    assert go(post(), bars([FLAT] * 8 + [BOTH]))[2:] == (39800, 1)                        # 同一根都碰到＝停損
    assert go(post(), bars([FLAT] * 8 + [(39700, 39710, 39650, 39700)]))[2:] == (39700, 1)      # 跳空跳過停損＝用開盤價
    assert go(post(side=-1, sl=40200, tp=39850), bars([FLAT] * 8 + [DN]))[2:] == (39850, 2)


def test_touch_waits_for_her_price():
    dip = (40000, 40010, 39890, 39950)
    assert go(post(how="touch", e=39900), bars([dip] * 6 + [FLAT, FLAT, dip])) == (8, 39900, 40000, 0)
    wild = (40000, 40400, 39890, 40000)
    assert go(post(how="touch", e=39900), bars([FLAT] * 8 + [wild]))[2:] == (40000, 0)          # 碰價進的那根不算停利
    assert go(post(how="touch", e=39900), bars([FLAT] * 8 + [(39850, 40010, 39840, 40000)]))[1] == 39850      # 開盤就過了＝開盤價
    assert go(post(how="touch", e=39500), bars()) is None                                 # 當天沒碰到＝沒成交
    assert go(post(how="touch", e=39900, upd=[{"post": "2026-12-29 09:21", "out": True}]), bars([FLAT] * 8 + [dip])) is None      # 還沒成交就說不做


def test_close_needs_a_closed_bar():
    brk = (40000, 40120, 39990, 40110)
    B = bars([FLAT] * 8 + [brk, (40115, 40120, 40100, 40110)])
    assert go(post(how="close", e=40100), B)[:2] == (9, 40115)                            # 收過去的下一根開盤進
    assert go(post(how="close", e=40100), bars([FLAT] * 8 + [(40000, 40120, 39990, 40090)])) is None      # 只刺過去、沒收過去


def test_updates_start_after_their_post():
    u = lambda **k: [{"post": "2026-12-29 10:01", **k}]                                    # noqa: E731
    assert go(post(upd=u(out=True)), bars([FLAT] * 16 + [(40050, 40060, 40040, 40050)]))[2:] == (40050, 3)      # 10:05 那根開盤出
    assert go(post(upd=u(sl=39995)), bars())[2:] == (39995, 1) and go(post(upd=u(tp=40005)), bars())[2:] == (40005, 2)
    lo = (40000, 40010, 39990, 40000)
    q = F.run(post(upd=u(sl=39995)), bars([lo] * 60), END)
    assert q["her"]["xt"] == F._ts("2026-12-29 10:05")                                    # 前面早就碰過 39,995，不能回頭算


def test_three_days_day_trade_and_settlement():
    q = F.run(post(), bars(), END)
    assert q["her"]["why"] == 0 and F.day_of(q["her"]["xt"]) == "2026-12-31" and q["her"]["xt"] == F._at("2027-01-01", 4, 55)
    assert q["dt"]["xt"] == F._at("2026-12-30", 4, 55) and q["her"]["r"] == pytest.approx(-F.COST)
    short = F.Bars([b for b in bars().b if b[0] < F._ts("2026-12-30 12:00")])
    q = F.run(post(), short, F._ts("2026-12-30 12:00"))
    assert q["her"]["x"] is None and q["dt"]["why"] == 0 and "ca" not in q                # 還抱著
    ds = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21"]
    assert F.is_settle("2026-12-16", ds[:2])
    B = bars(ds=ds, d0="x")
    assert F.run(post(post="2026-12-15 09:12"), B, END)["her"]["xt"] == F._at("2026-12-16", 13, 25)      # 結算日 13:30 前出
    assert F.day_of(F.run(post(post="2026-12-16 15:01"), B, END)["her"]["xt"]) == "2026-12-18"            # 結算日晚上已經是新月份


def test_missing_stop_is_filled_and_marked():
    q = F.run(post(sl=None), bars(), END)
    assert not q["own"] and F.NOW * (1 - q["sl"] / q["e"]) == pytest.approx(100)           # 平盤＝夾在 100 點
    assert F.run(post(), bars(), END)["own"] and not F.run(post(sl=40100), bars(), END)["own"]      # 進場時已經過了她的停損


def test_control_is_same_time_every_day():
    ds = [d.strftime("%Y-%m-%d") for d in __import__("pandas").bdate_range("2026-11-02", "2026-12-31")]
    rise = [(40000 + 10 * i, 40010 + 10 * i, 39990 + 10 * i, 40010 + 10 * i) for i in range(60)]
    B = F.Bars([b for d in ds for b in (*_day(d, path=rise), *_night(d, px=40000))])
    q = F.run(post(), B, END)
    assert q["cw"] > .9 and q["ca"] == pytest.approx(300 / 40060, rel=.35)                  # 每天那個時間買都賺 → 對照也很好，她這筆不算厲害


def test_grade_only_looks_at_30_60_90():
    g = lambda r, n, c=0.: F.grade([(r + (.004 if i % 2 else -.004), c) for i in range(n)])      # noqa: E731
    assert g(.02, 29) == "trial" and g(.02, 30) == "good" and g(-.001, 30) == "bad" and g(.0005, 45) == "trial"
    assert g(.02, 30, .02) == "trial"                                                      # 跟對照一樣好＝不算


def test_site_shows_new_and_old(monkeypatch, tmp_path):
    p = tmp_path / "f.json"
    b = {"old": [{"id": "T", "day": "2026-12-28", "night": 0, "k": 3, "side": -1, "e": 40000, "ahead": 0, "y": "舊", "x": 39900, "xn": 1, "j": 2}], "new": [post(), post(id="F02", how="touch", e=39500), post(id="F03", sl=None, tp=None)]}
    p.write_text(json.dumps(b, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(F, "FILE", p)
    _put([r for r in bars([FLAT] * 8 + [UP]).b if r[0] < F._ts("2026-12-29 12:00")])
    now = datetime.fromisoformat("2026-12-29T12:01").replace(tzinfo=at("2026-12-29", 1).tzinfo)
    t = [x for x in WT.trades("2026-12-29", now, 40000.) if x[0] == "fanny"]
    assert t[0][:11] == ["fanny", 0, 6, 1, 40000, 40300, 39800, 8, 40300, 2, 292] and t[0][12] == "12/29 09:12 貼文" and t[0][14] == 0
    assert t[1][5] is None and t[1][7:10] == [None] * 3 and "停損是補的" in t[1][12] and t[1][10] == -8
    x = WT.trades("2026-12-28", now)[0]
    assert x[:11] == ["fanny", 0, 3, -1, 40000, None, None, 2, 39900, 3, 100] and x[13:] == [1, 1] and "事後才貼" in x[12]
    who = WT.index(now)["who"]["fanny"]
    assert who["n"] == 1 and who["left"] == 29 and who["wait"] == 1 and who["pts"] == 292 and who["old"] == {"n": 1, "out": 1, "win": 1, "flat": 0, "pts": 100} and who["s"] == "trial"


def test_her_errors_never_hurt_the_others(monkeypatch):
    monkeypatch.setattr(F, "book", lambda: 1 / 0)
    _put(_day("2026-12-28"))
    now = at("2026-12-28", 12)
    x = WT.index(now)
    assert x["ok"] and "fanny" not in x["who"] and WT.day("2026-12-28", now)["ok"]


def test_book_is_well_formed():
    b = F.book()
    assert len(b["old"]) == 20 and sum("x" in o for o in b["old"]) == 13
    bt = {}
    for m in ("2026-11", "2026-12"):
        bt.update(json.loads((ROOT / "regime-frontend" / "watch_bt" / f"{m}.json").read_text(encoding="utf-8")))
    from test_b263_team import _open
    for o in b["old"]:
        assert o["day"] < F.START and o["side"] in (1, -1) and o["y"]
        if o["day"] in bt:
            q = {s[0]: _open(s) for s in bt[o["day"]]["s"]}[o["night"]][o["k"]]
            assert q[2] - 1 <= o["e"] <= q[1] + 1, o["id"]                                  # 她寫的進場價真的在那根 K 棒裡
    ids = [t["id"] for t in b["new"]]
    assert len(ids) == len(set(ids))
    for t in b["new"]:
        assert t["post"] >= F.START and t["log"] >= t["post"] and t["side"] in (1, -1) and t["how"] in ("now", "touch", "close") and t["y"]
        assert t["how"] == "now" or t["e"] > 0
        assert all(u["post"] >= t["post"] and (u.get("sl") or u.get("tp") or u.get("out")) for u in t.get("upd", ()))
