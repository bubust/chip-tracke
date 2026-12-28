"""B263 用戶 12/28「把學習程式圖像化……把之前的團隊都丟進去盯盤……盯盤跟回測的進出點都標示出來」
python -m pytest tests/test_b263_team.py -q（不連網）"""
import json
import re
from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest

from test_b253_futlog import _day, _db, _night, _put, _world, at   # noqa: F401
from test_b261_learn import D0, _bank, _clean, _hist   # noqa: F401
from wave import data as D, learn as L, learncore as LC, learnteam as TM, watch as WT

ROOT = Path(__file__).resolve().parent.parent
BT = ROOT / "regime-frontend" / "watch_bt"


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    WT._mem.clear()
    monkeypatch.setattr(L.FD, "live_bars", lambda s, get=None: [])
    monkeypatch.setattr(L.FD, "fresh_quote", lambda s, **k: {})


def _walk(days=24, seed=3, vol=.0016):
    """隨機走勢的連續 5 分 K（白天、晚上輪流）"""
    r = np.random.default_rng(seed)
    d0, C, ds, px = np.datetime64("2026-11-02"), {k: [] for k in ("ts", "o", "h", "l", "c", "A", "pc", "sid", "k", "night")}, [], 40000.
    ok = [str(d) for d in np.arange(d0, d0 + np.timedelta64(60, "D")) if np.is_busday(d)][:days]
    for d in ok:
        for night in (0, 1):
            n, pc = L.SIZE[night], px
            c = px * np.exp(np.cumsum(r.normal(0, vol, n)))
            o = np.r_[px, c[:-1]]
            w = np.abs(r.normal(0, vol / 2, (2, n))) * px
            for k, v in (("ts", L._at(d, *L.T0[night]) + np.arange(n) * 300), ("o", o), ("h", np.maximum(o, c) + w[0]), ("l", np.minimum(o, c) - w[1]), ("c", c), ("A", np.full(n, .03)), ("pc", np.full(n, pc)), ("sid", np.full(n, len(ds))), ("k", np.arange(n)), ("night", np.full(n, night))):
                C[k].append(v)
            ds.append((d, night))
            px = c[-1]
    return {**{k: np.concatenate(v) for k, v in C.items()}, "days": ds}


def _ctx(C, vix=25., spx=-.01):
    n = len(C["days"])
    return {"vix": np.full(n, vix), "spx5": np.full(n, spx), "dow": np.array([np.datetime64(d).astype("datetime64[D]").astype(int) % 7 for d, _ in C["days"]]) * 0 + 1}


def _looks(night, seed):
    r = np.random.default_rng(seed)
    return {k: (int(r.integers(-1, 2)), int(r.integers(0, 4)), int(r.integers(-1, 2))) for k in (LC.KN if night else LC.KD)}


def test_nobody_sees_the_future():
    """走到一半看到的單，跟整段走完再回頭看的一樣（每個人、每一種規則）"""
    C, got = _walk(), 0
    ctx, full = _ctx(C), TM.Rules(C, _ctx(C))
    for s in range(34, len(C["days"]), 3):
        a, n = full.a[s], full.b[s] - full.a[s]
        lk = _looks(C["days"][s][1], s)
        for m in (1, 5, 26, 40, n // 2, n - 9):
            Z = {k: (v[:a + m] if k != "days" else v[:s + 1]) for k, v in C.items()}
            R = TM.Rules(Z, {k: v[:s + 1] for k, v in ctx.items()})
            key = lambda x: (x["who"], x["k"], x["side"], round(x["tp"], 9), round(x["sl"], 9), x["why"])   # noqa: E731
            now, end = [key(x) for x in TM.crew(R, s, {k: v for k, v in lk.items() if k <= m})], [key(x) for x in TM.crew(full, s, lk) if x["k"] <= m]
            assert now == end, (s, m)
            assert [x for x in R.at(s) if x[1] <= m] == [x for x in full.at(s) if x[1] <= m]
            got += len(end)
    assert got > 60


def test_team_rules():
    C = _walk()
    R, seen = TM.Rules(C, _ctx(C)), {}
    for s in range(30, len(C["days"])):
        night, lk = C["days"][s][1], _looks(C["days"][s][1], s)
        out, q = TM.crew(R, s, lk), R.q(s)
        for w in TM.CREW:
            v = [x for x in out if x["who"] == w]
            assert len(v) <= TM.LIMIT[w]
            ends = [TM.end_of(q, x["k"], x["side"], x["tp"], x["sl"], LC.LAST[night]) for x in v]
            assert all(b["k"] > e for b, e in zip(v[1:], ends)) and all(e <= LC.LAST[night] for e in ends)      # 一次一筆、不留倉
            seen[w] = seen.get(w, 0) + len(v)
            for x in v:
                assert 199.9 <= x["tp"] * TM.NOW <= 500.1 and 99.9 <= x["sl"] * TM.NOW <= 1000.1 and x["why"]
                g = lk.get(x["k"])
                if w == "both":
                    assert g[0] == g[2] == x["side"]
                if w == "dusk":
                    assert night and x["k"] <= 25 and g[0] == x["side"]
                if w == "tight":
                    assert np.sign((q[3][x["k"] - 3:x["k"]] - q[0][x["k"] - 3:x["k"]]).sum()) == x["side"] == g[0]
                if w == "vote":
                    assert "、" in x["why"]
                if w == "fake":
                    assert night and x["side"] == 1 and x["k"] >= 6 and q[3][x["k"] - 1] > R.q(s - 1)[2].min()
    assert all(seen[w] for w in TM.CREW), seen


def test_shapes():
    f = lambda l, c, **k: TM.fake_break(np.array(l, float), np.array(c, float), 100., **k)                    # noqa: E731
    assert f([99] + [98] * 7, [99] * 7 + [101]) == 8                                                           # 收盤站回的下一根進
    assert f([99, 101, 101, 101, 101, 101, 101], [101] * 7) is None                                            # 15:30 以前站回的不算
    assert f([99] * 13 + [101], [99] * 13 + [101]) is None or f([99] * 13 + [101], [99] * 13 + [101]) == 14
    assert TM.long_shadow(*(np.array(x, float) for x in ([100, 99], [100.5, 100], [99, 95], [99, 99.8]))) and not TM.long_shadow(*(np.array(x, float) for x in ([100, 99], [105, 100], [99, 98], [99, 99.8])))
    assert TM.is_triple([100, 110, 101, 111, 100.5]) and not TM.is_triple([100, 110, 95, 111, 100.5]) and not TM.is_triple([np.nan] * 5)


def _run(monkeypatch, team, path):
    """同一段行情盯一個晚上，有團隊、沒團隊各一次 → (原本兩個的單, 團隊的單)"""
    ds = _world(last=D0)
    if not team:
        monkeypatch.setattr(TM, "step", lambda *a, **k: 0)
        monkeypatch.setattr(TM, "due", lambda now: False)
    _put(*_hist(ds[-15:-1]), _day(D0))
    for i in range(1, 140, 3):
        _put(_night(D0, path)[:i])
        now = at(D0, 15) + timedelta(minutes=5 * i + 1)
        L.tick(now, live=[(L._at(D0, 15) + i * 300, *path[i][:1] * 4, 1)], force=True)
    _put(_night(D0, path))
    L.tick(at("2027-01-08", 5, 11), live=[], force=True)
    v = L._rows("SELECT * FROM learn_rec ORDER BY who,t0")
    return [r for r in v if r["who"] in L.WHO], [r for r in v if r["who"] in TM.CREW]


def _path():
    r, px, out = np.random.default_rng(8), 40000., []
    for i in range(168):
        c = px + r.normal(0, 60)
        out.append((round(px), round(max(px, c) + 20), round(min(px, c) - 20), round(c)))
        px = round(c)
    return out


def test_team_never_changes_the_first_two(monkeypatch, tmp_path):
    p = _path()
    monkeypatch.setattr(L, "SEED", tmp_path / "s2.npz")
    np.savez(tmp_path / "s2.npz", **_bank(signal=.004))
    with monkeypatch.context() as m:
        old, none = _run(m, False, p)
    with D.db() as c:
        for t in ("learn_rec", "learn_pt", "learn_look"):
            c.execute(f"DELETE FROM {t}" if t != "learn_look" else TM.DDL)
    new, crew = _run(monkeypatch, True, p)
    cut = lambda v: [{k: x for k, x in r.items() if k != "created"} for r in v]                                # noqa: E731
    assert not none and cut(old) == cut(new) and len(new) >= 1
    assert crew and all(r["x"] is not None and r["cw"] is not None and r["day"] == D0 for r in crew)             # 團隊有記、有對照、收盤前都出場
    q = L._rows("SELECT * FROM learn_look WHERE day=?", (D0,))
    assert len(q) == len(LC.KN) and all(abs(r["tree"]) == 1 and r["tree_go"] in (0, 1) for r in q)               # 每次看盤說了什麼都有存


def test_team_error_is_contained(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("壞了")
    monkeypatch.setattr(TM, "step", boom)
    ds = _world(last=D0)
    _put(*_hist(ds[-15:-1]), _day(D0), _night(D0)[:30])
    L.tick(at(D0, 17, 32), live=[], force=True)
    assert L._rows("SELECT COUNT(*) n FROM learn_pt WHERE day=? AND night=1", (D0,))[0]["n"] > 0                  # 原本的照樣看盤、記考題


def test_due_only_when_price_comes_back():
    ds = _world(last=D0)
    L.init()
    up, dn = (40000, 40010, 39995, 40000), (39980, 39985, 39950, 39960)
    _put(*_hist(ds[-3:-1]), _day(D0))
    now = lambda i: at(D0, 15) + timedelta(minutes=5 * i + 1)                                                  # noqa: E731
    _put(_night(D0, [up] * 8 + [dn] * 4)[:12])
    assert not TM.due(now(12))                                                                                 # 跌破還沒站回
    _put(_night(D0, [up] * 8 + [dn] * 4 + [up])[:13])
    assert TM.due(now(13)) and not TM.due(at(D0, 10, 1))
    with D.db() as c:
        c.execute("INSERT INTO learn_rec(who,day,night,k) VALUES('fake',?,1,13)", (D0,))
    assert not TM.due(now(13))                                                                                 # 今晚記過就不用再看


def test_day_after_settlement_needs_new_month_reference(monkeypatch):
    """結算日隔天的白天：期交所日資料還是舊月份 → 要問報價帶的昨日結算價，不然整個白天看不了盤"""
    monkeypatch.setattr(L.FD, "fresh_quote", lambda s, **k: {"ref": 40100.})
    ds = _world(last="2026-12-16")
    assert L.is_settle("2026-12-16", ds[:-1])
    assert L.roll_ref(at("2026-12-17", 9, 1)) == 40100. and L.roll_ref(at("2026-12-17", 15, 6)) is None and L.roll_ref(at("2026-12-16", 9, 1)) is None
    _put(*_hist(ds[-14:]), _day("2026-12-17")[:6])
    now = at("2026-12-17", 9, 16)
    L.tick(now, live=[], force=True)
    assert L._rows("SELECT COUNT(*) n FROM learn_pt WHERE day='2026-12-17' AND night=0")[0]["n"] > 0


def _open(s):
    c, out = s[2], []
    v = s[3]
    for i in range(0, len(v), 4):
        o = c + v[i]
        x = o + v[i + 3]
        out.append((o, max(o, x) + v[i + 1], min(o, x) - v[i + 2], x))
        c = x
    return out


def test_backtest_files_every_mark_sits_on_a_real_bar():
    ix, n, who = json.loads((BT / "index.json").read_text(encoding="utf-8")), 0, {}
    days = []
    for p in sorted(BT.glob("20*.json")):
        for d, e in json.loads(p.read_text(encoding="utf-8")).items():
            days.append(d)
            B = {s[0]: _open(s) for s in e["s"]}
            assert all(l <= min(o, c) and h >= max(o, c) for b in B.values() for o, h, l, c in b)
            for w, night, k, side, en, tp, sl, j, x, why, pts, y in e["t"]:
                b = B[night]
                assert k <= j < len(b) and abs(b[k][0] - en) <= 1 and b[j][2] - 1 <= x <= b[j][1] + 1, (d, w)
                assert (tp - en) * side > 0 > (sl - en) * side and abs(side * (x - en) - en * LC.COST - pts) <= 2
                assert abs(x - (tp if why == 2 else sl)) <= 1 if why else j in (len(b) - 1, *LC.LAST, 59)
                who[w] = who.get(w, 0) + 1
                n += 1
            assert e["t"] == sorted(e["t"], key=lambda t: (t[1], t[2])) and len(e["k"]) <= len(LC.KD) + len(LC.KN)
    assert days == ix["days"] and n == 3813 and who == {k: v["n"] for k, v in ix["stat"].items()} == {k: len(v) for k, v in ix["log"].items()}
    assert who["tree"] == 533 and who["line"] == 671                                                           # 跟 B261 考試一筆不差


def test_live_day_has_the_same_shape(monkeypatch):
    ds = _world(last=D0)
    p = _path()
    _put(*_hist(ds[-15:-1]), _day(D0), _night(D0, p)[:31])
    now = at(D0, 17, 36)
    L.tick(now, live=[], force=True)
    e = WT.day(D0, now)
    assert e["ok"] and e["open"] and [len(s[3]) // 4 for s in e["s"]] == [60, 31]
    assert _open(e["s"][1]) == [tuple(v) for v in p[:31]] and e["s"][1][1] == L._at(D0, 15)                       # 還原回來的 K 棒一模一樣
    assert len(e["k"]) == sum(k < 31 for k in LC.KN) and all(abs(v) in (1, 2) for r in e["k"] for v in r[2:])
    x = WT.index(now)
    assert x["ok"] and x["days"][-1] == D0 and set(x["who"]) == {*L.WHO, *TM.CREW, "night", "tense", "triple", "shadow", "move", "fear", "bigday", "fanny"}
    assert {k: v["need"] for k, v in x["who"].items()} == {**{w: 150 for w in (*L.WHO, *TM.CREW)}, "night": 200, "fear": 60, "tense": 50, "triple": 110, "shadow": 60, "move": 160, "bigday": 60, "fanny": 30}      # 各自 PLAN 寫死的筆數


def test_live_trade_open_then_closed():
    _world(last=D0)
    L.init()
    rec = dict(who="both", day=D0, night=1, k=7, side=-1, ex=0, a=.04, why0="兩個腦袋都說做空", cw=.5, ca=0., e=40000., tp=.0125, sl=.025, t0=L._at(D0, 15) + 2100, end_ts=L._at("2027-01-08", 5), created=f"{D0} 15:36:00")
    with D.db() as c:
        c.execute(f"INSERT INTO learn_rec({','.join(rec)}) VALUES({','.join('?' * len(rec))})", tuple(rec.values()))
    _put(_day(D0), _night(D0)[:20])
    now = at(D0, 16, 41)
    t = WT.trades(D0, now, 39800.)[0]
    assert t[:7] == ["both", 1, 7, -1, 40000, 39500, 41000] and t[7:10] == [None, None, None] and t[10] == 192 and t[11] == "兩個腦袋都說做空" and t[12] == ""
    with D.db() as c:
        c.execute("UPDATE learn_rec SET x=39500,why=2,xt=?,r=?", (L._at(D0, 15) + 30 * 300, 500 / 40000 - LC.COST))
    t = WT.trades(D0, now, 39800.)[0]
    assert t[7:11] == [30, 39500, 2, 492]


def test_endpoints_and_page(monkeypatch):
    from fastapi import HTTPException
    from wave import router as R
    assert R.api_watch()["ok"]
    with pytest.raises(HTTPException):
        R.api_watch_day("2026-13-99")
    assert R.api_watch_day("2027-01-07")["s"] == []
    html, js, idx = ((ROOT / "regime-frontend" / f).read_text(encoding="utf-8") for f in ("watch.html", "wave.js", "index.html"))
    assert 'id="rec">△ 只記錄，不是進場單</span>' in html and "用以前的 K 棒重跑，不是當時真的做的" in html
    assert 'id="wv-watch-btn">看盤圖' in idx and 'id="wv-watch-in"' in js and "watch.html?v=" in js and "wave.js?v=2026" in idx
    ctl = json.loads(TM.CTL.read_text(encoding="utf-8"))
    assert {int(k) for k in ctl["tight"]["1多"]} == set(LC.KN) and {int(k) for k in ctl["tight"]["0空"]} == set(LC.KD)
    for a in (("tight", 0, 4, 1), ("fake", 1, 77, 1)):
        w, r = TM.usual(*a)
        assert .3 < w < .7 and abs(r) < .005


def test_lesson_examples_exist():
    """B267 看圖教學用的三筆單：回測檔裡真的有，而且教學裡寫的話（先賺、隔天同一招賠兩倍多、做空賺）還成立"""
    html = (ROOT / "regime-frontend" / "watch.html").read_text(encoding="utf-8")
    ex = dict((k, (d, w)) for k, d, w in re.findall(r"(win|loss|short): \['([\d-]+)', '(\w+)'\]", html))
    assert set(ex) == {"win", "loss", "short"}
    got = {}
    for k, (d, who) in ex.items():
        day = json.loads((ROOT / "regime-frontend" / "watch_bt" / f"{d[:7]}.json").read_text(encoding="utf-8"))[d]
        one = [t for t in day["t"] if t[0] == who]
        assert len(one) == 1 and one[0][7] is not None, (k, one)
        got[k] = one[0]
    win, loss, short = got["win"], got["loss"], got["short"]
    assert ex["win"][1] == ex["loss"][1] and ex["win"][0] < ex["loss"][0]
    assert win[3] == loss[3] == 1 and win[9] == 2 and loss[9] == 1 and win[10] > 0 and 2 * win[10] < -loss[10] < 3 * win[10]
    assert short[3] == -1 and short[9] == 2 and short[10] > 0
