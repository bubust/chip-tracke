"""B261 用戶 12/27「你做一個學習程式 開始盯盤找出更好的方式」：盯盤、記單、對答案、重學（只記錄、不通知）
python -m pytest tests/test_b261_learn.py -q（不連網）"""
import json
import math
from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest

from test_b253_futlog import _day, _db, _night, _put, _world, at, bar   # noqa: F401
from wave import data as D, futlog as F, learn as L, learnbrain as LB, learncore as LC, learnsay as LS, router as R

ROOT = Path(__file__).resolve().parent.parent
D0, NX = "2027-01-07", "2027-01-08"                                                              # 星期四、五


def _bank(n=400, signal=0., seed=1, day0="2025-01-01"):
    """假考題庫：n 個交易日，每天白天、晚上各 6 個進場點；signal＝第 0 個特徵高的時候做多多賺多少"""
    r, rows = np.random.default_rng(seed), []
    c = L.names()
    d = np.arange(np.datetime64(day0), np.datetime64(day0) + np.timedelta64(2 * n, "D"))
    d = d[np.is_busday(d)][:n]
    for i, x in enumerate(d):
        for ng in (0, 1):
            rows += [(int(str(x).replace("-", "")), ng, int(k), 2 * i + ng) for k in (LC.KN if ng else LC.KD)[:6]]
    q = np.array(rows)
    X = r.normal(size=(len(q), len(c))).astype(np.float32)
    s = r.normal(0, .005, len(q)) + signal * np.sign(X[:, 0])
    return {"X": X, "R": np.repeat(np.stack([s, -s], 1)[:, :, None], 4, 2).astype(np.float32), "B": np.full((len(q), 2, 4), 5, np.int16), "sid": q[:, 3].astype(np.int32), "day": q[:, 0], "night": q[:, 1].astype(np.int8), "k": q[:, 2].astype(np.int16), "A": np.full(len(q), .04, np.float32), "cols": np.array(c)}


@pytest.fixture(autouse=True)
def _clean(_db, monkeypatch, tmp_path):   # noqa: F811
    np.savez(tmp_path / "seed.npz", **_bank())
    monkeypatch.setattr(L, "SEED", tmp_path / "seed.npz")
    monkeypatch.setattr(L, "_SEED_LAST", None)
    L._mem.clear()
    L._cache.update(t=0.0, data=None)
    for s, v in (("VIX", 15), ("GSPC", 6000), ("SOX", 5000), ("IXIC", 20000)):
        D.save_idx(s, [(str(x), None, None, None, v + i % 3, None) for i, x in enumerate(np.arange(np.datetime64("2026-11-01"), np.datetime64("2027-01-08")))], "T")


class Always:
    """什麼都做多的假選手"""
    cols, L = L.names(), None

    def __init__(self, side=1, ex=0):
        self.s, self.e = side, ex

    def act(self, T):
        return np.full(len(T["X"]), self.s), np.full(len(T["X"]), self.e)

    def usual(self, *a):
        return .5, -.0001

    def reasons(self, T):
        return [("前段下影", 2.)]


def _play(monkeypatch, brain, now, *bars):
    monkeypatch.setattr(L, "WHO", ("line",))
    monkeypatch.setattr(L, "load", lambda now=None: [("line", brain)])
    monkeypatch.setattr(L.FD, "live_bars", lambda s, get=None: [])
    _put(*bars)
    return L.tick(now, live=[], force=True)


def _hist(ds):
    return [q for d in ds for q in (_day(d), _night(d))]


# ── 眼睛 ──
def test_every_feature_has_plain_words():
    assert set(L.names()) == set(LS.SAY) and len(L.names()) == 63
    assert LS.say("前段下影", 1) == "前一段留下長下影" and LS.say("前段下影", -1) == "前一段沒有下影"


def test_features_never_use_the_future():
    """同一個時間點，後面的 K 棒怎麼改，看到的東西都不能變"""
    r = np.random.default_rng(3)
    n = 168 * 12
    c = 40000 * np.exp(np.cumsum(r.normal(0, .0006, n)))
    C = {"c": c, "o": np.r_[c[0], c[:-1]], "sid": np.arange(n) // 168, "k": np.arange(n) % 168, "night": np.ones(n), "A": np.full(n, .04), "pc": np.full(n, 40000.)}
    C["h"], C["l"] = np.maximum(C["o"], c) * 1.0004, np.minimum(C["o"], c) * .9996
    t = np.array([168 * 11 + 60])
    cx = {q: np.zeros(1) for q in ("vix", "vixd", "spx5", "spxd", "spx5d", "soxd", "ndxd", "dow")}
    a = LC.features(C, t, cx)
    E = {k: v.copy() for k, v in C.items()}
    for k in "ohlc":
        E[k][t[0] + 1:] *= 1.05
    b = LC.features(E, t, cx)
    assert all(np.allclose(a[k], b[k], equal_nan=True) for k in a)


def test_missing_bars_are_filled_with_last_close():
    q = [bar(i * 300, 100 + i, 101 + i, 99 + i, 100 + i) for i in (0, 1, 4)]
    M, n, last = L.grid(q, [b[0] for b in q], 0, 6)
    assert n == 3 and last == 4 and M[2].tolist() == [101] * 4 and M[5].tolist() == [104] * 4
    assert L.grid(q[1:], [b[0] for b in q[1:]], 0, 6) is None


# ── 腦袋 ──
@pytest.mark.parametrize("who", list(LB.KINDS))
def test_brain_finds_a_planted_pattern_and_survives_restart(who):
    T = _bank(signal=.004)
    b = LB.Brain(who).learn(T)
    x = {k: v[-300:] for k, v in _bank(seed=9, signal=.004).items() if k != "cols"}
    g, e = b.act(x)
    assert (g != 0).sum() > 10 and ((g > 0) == (x["X"][:, 0] > 0))[g != 0].mean() > .9
    c = LB.Brain(who).restore(b.dump())
    assert all(np.array_equal(p, q) for p, q in zip(b.act(x), c.act(x))) and b.usual(1, 1, 0, 0) == c.usual(1, 1, 0, 0) and c.upto == b.upto
    i = int(np.where(g != 0)[0][0])
    assert b.reasons({k: v[i:i + 1] for k, v in x.items()})[0][0] == L.names()[0]
    assert np.abs(b.L.pull()).argmax(1).tolist() == [0, 0] and (b.L.pull()[:, 0] > 0).all()


def test_control_is_known_before_entry():
    """對照只用已經學過的考題（最近 250 個交易日），不會用到以後的"""
    T = _bank()
    w, a = LB.control(T, 250)[(0, 1)]
    d = np.unique(T["day"])[-250]
    m = (T["day"] >= d) & (T["night"] == 0) & (T["k"] == 1)
    assert w[0, 0] == pytest.approx((T["R"][m, 0, 0] > 0).mean()) and m.sum() == 250


# ── 什麼時候重學 ──
def test_when_to_study_again():
    b = lambda d, h, e: L.begin(at(d, h), e)                                                      # noqa: E731
    assert b("2027-01-07", 10, "W") == "2027-01-04" and b("2027-01-09", 4, "W") == "2027-01-04"   # 星期六凌晨夜盤還在走
    assert b("2027-01-09", 6, "W") == b("2027-01-10", 9, "W") == b("2027-01-11", 9, "W") == "2027-01-11"
    assert b("2027-01-07", 10, "M") == "2027-01-01" and b("2027-01-30", 6, "M") == "2027-02-01"


def test_study_uses_only_finished_weeks():
    now = at("2026-07-08", 6)
    r = L.study(now)
    d = L.bank()["day"]
    u = str(d[d < 20260706].max())
    assert r["line"]["upto"].replace("-", "") == u and L.stale(now) == [] and set(L.study(now)) == {"sec"}
    n = json.loads(L._rows("SELECT top FROM learn_note WHERE who='line'")[0]["top"])
    assert set(n) == {"白天", "晚上"} and len(n["白天"]) == len(n["晚上"]) == 3


# ── 盯盤 ──
def test_watch_records_one_at_a_time_and_never_overnight(monkeypatch):
    ds = _world(last=D0)
    n = _play(monkeypatch, Always(), at(D0, 23, 1), *_hist(ds[-14:-1]), _day(D0), _night(D0)[:96])
    v = L._rows("SELECT * FROM learn_rec ORDER BY t0")
    assert n == 1 and len(v) == 1 and v[0]["x"] is None and v[0]["k"] == LC.KN[0] and v[0]["why0"] == "前一段留下長下影"      # 平盤：第一筆抱著，後面的都不做
    assert v[0]["end_ts"] == F._at(NX, 5) and 200 <= v[0]["tp"] * F.NOW <= 501
    assert L.tick(at(D0, 23, 2), live=[], force=True) == 0                                         # 同一個時間點不會重複記
    _put(_night(D0))
    L.tick(at(NX, 5, 11), live=[], force=True)
    v = L._rows("SELECT * FROM learn_rec")[0]
    assert v["why"] == 0 and v["xt"] == F._at(NX, 4, 55) and v["r"] == pytest.approx(-LC.COST, abs=1e-6)
    q = L._rows("SELECT COUNT(*) n, SUM(r IS NOT NULL) a FROM learn_pt WHERE day=? AND night=1", (D0,))[0]
    assert q["n"] == q["a"] == len(LC.KN)                                                          # 收盤後每個時間點都有答案


def test_two_trades_at_most_and_stop_first(monkeypatch):
    ds = _world(last=D0)
    drop = [(40000, 40010, 39000, 40000) if i % 20 == 3 else (40000, 40010, 39990, 40000) for i in range(168)]            # 每 20 根大跌一下再回來
    _play(monkeypatch, Always(), at(NX, 5, 11), *_hist(ds[-14:-1]), _day(D0), _night(D0))
    with D.db() as c:
        c.execute("DELETE FROM learn_rec")
        c.execute("DELETE FROM learn_pt WHERE day=?", (D0,))
    _put(_night(D0, drop))
    for m in (6, 11, 21, 36, 66, 96, 126, 156, 246, 366, 636):                                   # 進場、停損、再進場、停損，之後的看盤點都不能再做
        L.tick(at(D0, 15) + timedelta(minutes=m), live=[], force=True)
    v = L._rows("SELECT * FROM learn_rec ORDER BY t0")
    assert len(v) == 2 and all(r["why"] == 1 and r["r"] < 0 for r in v) and v[1]["t0"] > v[0]["xt"]


def test_same_bar_hits_both_counts_as_stop():
    q = [np.array([100., 100.]), np.array([100.5, 103.]), np.array([99.5, 97.]), np.array([100., 100.])]
    assert L.walk(q, 1, 100., .01, .01, False)[1:] == (1, 1) and L.walk(q, -1, 100., .01, .01, False)[1:] == (1, 1)
    assert L.walk([v[:1] for v in q], 1, 100., .01, .01, False) is None and L.walk([v[:1] for v in q], 1, 100., .01, .01, True)[1] == 0


def test_answers_match_live_walk():
    """考題的答案跟實際盯盤的結果是同一套算法"""
    r = np.random.default_rng(5)
    c = 40000 * np.exp(np.cumsum(r.normal(0, .0008, 168)))
    C = {"c": c, "o": np.r_[40000., c[:-1]], "sid": np.zeros(168), "k": np.arange(168), "night": np.ones(168), "A": np.full(168, .04)}
    C["h"], C["l"] = np.maximum(C["o"], c) * 1.0005, np.minimum(C["o"], c) * .9995
    t = np.array([0, 60, 120])
    R0, B0 = L.answers(C, t)
    for z, i in enumerate(t):
        for s in (0, 1):
            for e in range(4):
                tp, sl = LC.tpsl(.04, e)
                q = [C[v][i + 1:LC.LAST[1] + 1] for v in "ohlc"]
                x, _, j = L.walk(q, 1 - 2 * s, float(q[0][0]), float(tp), float(sl), True)
                assert R0[z, s, e] == pytest.approx((1 - 2 * s) * (x / q[0][0] - 1) - LC.COST, abs=1e-6)


def test_looks_only_when_there_is_something_to_do():
    L.init()
    assert not L.due(at(D0, 14, 20)) and not L.due(at("2027-01-09", 12)) and L.due(at(D0, 8, 51)) and not L.due(at(D0, 8, 46))
    assert L.next_look(at(D0, 8, 46)) == "2027-01-07 08:50" and L.next_look(at(D0, 13)) == "2027-01-07 15:05" and L.next_look(at("2027-01-09", 12)) == "2027-01-11 08:50"


# ── 打分數 ──
def _sim(edge, n, seed):
    r = np.random.default_rng(seed)
    w = r.random(n) < .5 + edge
    return list(w - .5), list(np.where(w, .3, -.3))


def test_grade_needs_150_and_real_edge():
    g = lambda e, n, s=0: L.grade(*_sim(e, n, s), 2)["s"]                                        # noqa: E731
    assert L.grade([], [])["s"] == "trial" and L.grade([], [])["left"] == 150
    assert L.grade(*_sim(.4, 149, 1), 2) == {"s": "trial", "left": 1} and g(.4, 150) == "good" and g(-.4, 60) == "bad"
    assert sum(g(0, 400, s) != "trial" for s in range(60)) <= 6                                    # 沒用的：400 筆裡每天看，也很少誤判
    assert L.grade([math.nan] * 0, []) == {"s": "trial", "left": 150}


# ── 網站 ──
def test_block_and_schedule(monkeypatch):
    ds = _world(last=D0)
    assert L.block(at(D0, 16))["ok"] is False                                                      # 還沒學過：網頁、盤中排程都不會自己跑去學
    assert L.tick(at(D0, 15, 11), live=[]) == 0 and not L._rows("SELECT 1 FROM learn_state")
    L.study(at(D0, 16))
    _put(*_hist(ds[-14:]))
    monkeypatch.setattr(L.FD, "live_bars", lambda s, get=None: [])
    L.tick(at(D0, 15, 11), live=[], force=True)
    d = L.block(at(D0, 15, 12))
    json.dumps(d)
    assert d["ok"] and [x["key"] for x in d["who"]] == list(L.WHO) and d["look"]["at"] == "2027-01-07 15:05" and d["next"] == "2027-01-07 15:35"
    assert d["who"][0]["grade"] == {"s": "trial", "left": 150} and d["who"][0]["learn"][0]["n"] > 1000
    calls = []
    monkeypatch.setattr(L, "tick", lambda now=None, live=None, force=False: calls.append(force))
    R.scheduled("learn")
    assert calls == [False]
    monkeypatch.setattr(L, "stale", lambda now: [])
    monkeypatch.setattr(L, "study", lambda *a: calls.append("study"))
    R.scheduled("study")
    assert calls == [False, True]                                                                  # 不用重學：只收考題
    monkeypatch.setattr(L, "stale", lambda now: ["line"])
    R.scheduled("study")
    assert calls == [False, True, True, "study"]


def test_page_says_record_only():
    js, html, srv = ((ROOT / p).read_text(encoding="utf-8") for p in ("regime-frontend/wave.js", "regime-frontend/index.html", "server.py"))
    q = js[js.index("async function loadStudy"):js.index("// ── B254 波浪教學")]
    assert "只記錄，不是進場單" in q and "/api/wave/learn" in q and 'id="wv-study"' in html and 'data-row="study"' in html
    assert '_wave_job("learn")' in srv and '_wave_job("study")' in srv
    src = (ROOT / "wave" / "learn.py").read_text(encoding="utf-8")
    assert "telegram" not in src.lower() and "notify" not in src.lower()
