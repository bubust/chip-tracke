"""B282 用戶 12/30「上面的做法要都放進去程式裡面學習跟測試」：教練聽八種做法＋兩個學習腦袋喊單，決定要不要跟（只記錄）
python -m pytest tests/test_b282_coach.py -q（不連網）。跟研究的 K4 逐筆對過：2024～2026 一樣 1,078 筆、0 差異（research/b282/seed82.py）"""
import json
from datetime import timedelta
from pathlib import Path

import numpy as np

from test_b253_futlog import _day, _db, _night, _put, _world, at   # noqa: F401
from test_b261_learn import D0, _bank, _clean, _hist   # noqa: F401
from test_b263_team import _ctx, _fresh, _path, _walk   # noqa: F401
from wave import data as D, learn as L, learncoach as CO, learncore as LC, learnteam as TM

ROOT = Path(__file__).resolve().parent.parent


def _q(*bars):
    return [np.array(v, float) for v in zip(*bars)]


def test_two_contracts():
    """第一張 200 點走、第二張守成本、反向訊號下一根出；同一根都碰到算停損"""
    n0 = np.zeros((9, 2), bool)
    P = CO.NOW
    f = lambda *b, g=1, sig=n0, last=9, closed=True, sl=300 / P: CO.two(_q(*b), sig, 0, g, sl, last, closed)      # noqa: E731
    pt = lambda v: round(v * P)                                                                                    # noqa: E731
    x = f((P, P + 250, P - 350, P))
    assert x["why"] == 1 and pt(x["r1"]) == pt(x["r2"]) == -300                                                     # 同一根兩邊都碰到
    x = f((P, P + 210, P, P + 150), (P + 150, P + 160, P - 5, P + 10))
    assert x["why"] == 2 and pt(x["r1"]) == 200 and x["r2"] == 0 and x["j"] == 1                                     # 第二張回到成本
    s = n0.copy()
    s[1, 0] = True
    x = f((P, P + 210, P, P + 190), (P + 190, P + 400, P + 180, P + 380), (P + 370, P + 380, P + 300, P + 310), sig=s)
    assert x["why"] == 3 and pt(x["r2"]) == 370 and x["j"] == 2                                                     # 反向訊號收完，下一根開盤出
    x = f((P, P + 100, P - 100, P + 60), last=0)
    assert x["why"] == 0 and pt(x["r1"]) == 60 and abs(x["r"] - (60 / P - LC.COST)) < 1e-9                          # 時間到
    assert f((P, P + 100, P - 100, P), closed=False) is None                                                       # 還沒走完
    y = f((P, P, P - 210, P - 150), (P - 150, P + 5, P - 160, P - 10), g=-1)
    assert y["why"] == 2 and pt(y["r1"]) == 200


def _all(C, s, ctx, H, fear=.9, seed=0):
    """第 s 個時段到現在的喊單、線索、跟的單"""
    R = TM.Rules(C, ctx)
    big, sig = CO.turns(C)
    m = int(R.b[s] - R.a[s])
    r = np.random.default_rng(seed)
    br = [(k, w, int(r.choice([-1, 1]))) for k, w in ((7, "tree"), (13, "line"), (25, "tree"))]
    sg = [x for x in CO.calls(R, s, [b for b in br if b[0] <= m], fear) if x[0] <= m]
    F, ok = CO.facts(R, s, sg, big)
    pm = CO.past(H)
    p = CO.guess(CO.learn(H, 202701), F, np.array([pm[w] for _, w, _ in sg])) + .5                                    # 加 0.5＝讓每一筆都會跟，比較好測
    return sg, F, ok, CO.follow(R, s, sg, p, ok, sig)


def test_nobody_sees_the_future():
    """走到一半看到的喊單、線索、跟的單，跟整段走完再回頭看的一樣"""
    C, got, z = _walk(), 0, CO.seed()
    ctx, H = _ctx(C), {k: z[k] for k in ("F", "pm", "y", "w", "day")}
    n = len(C["days"])
    a0, b0 = np.searchsorted(C["sid"], np.arange(n)), np.searchsorted(C["sid"], np.arange(n), side="right")
    for s in range(34, n, 3):
        sg, F, _, fo = _all({**C, "done": [True] * n}, s, ctx, H, seed=s)
        for m in (2, 9, 26, 40, (b0[s] - a0[s]) // 2):
            Z = {k: (v[:a0[s] + m] if k != "days" else v[:s + 1]) for k, v in C.items()}
            sg2, F2, ok2, fo2 = _all({**Z, "done": [True] * s + [False]}, s, {k: v[:s + 1] for k, v in ctx.items()}, H, seed=s)
            keep = [i for i, x in enumerate(sg) if x[0] < m]                                                         # 已經開盤的那些
            assert [sg[i] for i in keep] == [x for x in sg2 if x[0] < m]
            assert np.allclose(F[keep], F2[[i for i, x in enumerate(sg2) if x[0] < m]])
            assert [(x["k"], x["side"], x["who"]) for x in fo if x["k"] < m] == [(x["k"], x["side"], x["who"]) for x in fo2 if x["k"] < m]
            got += len(keep)
        ks = [x["k"] for x in fo]
        assert len(fo) <= 2 and all(b > x["res"]["j"] for b, x in zip(ks[1:], fo)) and all(x["res"]["j"] <= LC.LAST[C["days"][s][1]] for x in fo)      # 一次一筆、不留倉
    assert got > 60


def test_seed_is_whole():
    z = CO.seed()
    n = len(z["y"])
    assert n > 4500 and z["F"].shape == (n, len(CO.WHO) + 8) and np.isfinite(z["F"]).all() and np.isfinite(z["y"]).all() and int(z["day"].max()) <= 20261222
    assert (np.diff(z["day"]) >= 0).all() and (z["F"][np.arange(n), z["w"]] == 1).all() and z["ctl"].shape == (2, 168, 2, 2)
    M = CO.learn({k: z[k] for k in ("F", "pm", "y", "w", "day")}, 202612)
    assert M["upto"] < 20261201 and (z["day"] // 100 < 202612).sum() == M["n"]                                       # 只讀這個月以前的


def _watch(monkeypatch, coach=True, boom=False):
    """盯一個晚上＋收盤後，回原本每個人的單、教練的單"""
    f = Path(D.DB_PATH).parent / "s2.npz"
    np.savez(f, **_bank(signal=.004))
    monkeypatch.setattr(L, "SEED", f)
    path, ds = _path(), _world(last=D0)
    if boom:
        monkeypatch.setattr(CO, "calls", lambda *a: 1 / 0)
    elif not coach:
        monkeypatch.setattr(CO, "step", lambda *a: 0)
    else:
        monkeypatch.setattr(CO, "guess", lambda M, F, pm: np.full(len(F), .1))                                       # 每一筆都跟
    _put(*_hist(ds[-15:-1]), _day(D0))
    for i in range(1, 140, 6):                                                                                       # 剛好是晚上每次看盤的時間
        _put(_night(D0, path)[:i])
        L.tick(at(D0, 15) + timedelta(minutes=5 * i + 1), live=[(L._at(D0, 15) + i * 300, *path[i][:1] * 4, 1)], force=True)
    _put(_night(D0, path))
    L.tick(at("2027-01-08", 5, 11), live=[], force=True)
    return L._rows("SELECT * FROM learn_rec ORDER BY who,t0")


def test_live_night(monkeypatch):
    v = _watch(monkeypatch)
    c = L._rows("SELECT * FROM coach_rec ORDER BY t0")
    assert 1 <= len(c) <= 2 and v
    for r in c:
        assert r["r"] is not None and r["end_ts"] <= L._at("2027-01-08", 5) + 300 and "喊" in r["why0"] and 0 < r["cw"] < 1
        assert L._at(D0, 15) <= r["t0"] < r["end_ts"] and r["xt"] >= r["t0"]
        assert r["created"] <= L.FD.tw_dt(r["t0"] + 2100).strftime("%Y-%m-%d %H:%M:%S")                              # 當下記的，不是事後補
    s = L._rows("SELECT * FROM coach_sig")
    assert s and all(r["y"] is not None and "2027-01-05" <= r["day"] <= D0 for r in s) and any(r["day"] == D0 and r["night"] for r in s) and L._rows("SELECT 1 FROM coach_seen WHERE day=? AND night=1", (D0,))
    n = len(CO.history()["y"])
    assert n == len(CO.seed()["y"]) + len(s)                                                                         # 走完的收進歷史，下個月重學會讀到
    L.tick(at("2027-01-08", 5, 21), live=[], force=True)
    assert len(L._rows("SELECT * FROM coach_rec")) == len(c) and len(CO.history()["y"]) == n                         # 重跑不會重複
    b = json.loads(json.dumps(CO.block(at("2027-01-08", 8), 40000.)))
    assert b["rec"]["n"] == len(c) and b["log"][0]["why"] and len(b["ear"]) >= 8 and b["grade"]["s"] == "trial"


def test_never_touches_the_others(monkeypatch, tmp_path):
    """有教練、沒教練、教練壞掉，其他人的單都一樣"""
    from wave import futlog as F
    out = []
    for i, k in enumerate((dict(), dict(coach=False), dict(boom=True))):
        with monkeypatch.context() as m:
            m.setattr(D, "DB_PATH", tmp_path / f"x{i}.db")
            D.init_db()
            F.init()
            for t, v in (("VIX", 15), ("GSPC", 6000), ("SOX", 5000), ("IXIC", 20000)):
                D.save_idx(t, [(str(x), None, None, None, v + j % 3, None) for j, x in enumerate(np.arange(np.datetime64("2026-11-01"), np.datetime64("2027-01-08")))], "T")
            L._mem.clear()
            CO._mem.clear()
            out.append([{a: b for a, b in r.items() if a != "created"} for r in _watch(m, **k)])
    assert out[0] and out[0] == out[1] == out[2]


def test_page_says_it_failed():
    js = (ROOT / "regime-frontend" / "wave.js").read_text(encoding="utf-8")
    assert "考試沒過，只記錄" in js and "沒過" in CO.BT[1]
