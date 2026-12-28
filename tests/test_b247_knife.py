"""B247 處置股雙刀：買點、出場、連著被關、除權息、跟研究同一個算法"""
import numpy as np
import pytest

import disposal
import disposal_knife as K

T, I0 = 90, 80                                             # 90 天，第 80 天開始處置


def panel(drop=.12, back=None):
    """0＝處置股、1＝很像的同伴、2＝不像的。處置股被關後跌 drop，back＝第幾天漲回來"""
    rng = np.random.default_rng(3)
    m = rng.normal(.002, .02, T)
    r = np.c_[m + rng.normal(0, .002, T), m + rng.normal(0, .002, T), rng.normal(0, .02, T)]
    r[I0:, :2] = 0
    r[I0 + 1, 0] = -drop
    if back:
        r[back, 0] = drop * 1.3
    C = 100 * np.cumprod(1 + r, 0)
    O = np.vstack([C[0], C[:-1]])
    return O, np.maximum(O, C) * 1.001, C, K.returns(C), np.full(C.shape, 2000.)


def go(n, i1, no=lambda x, t: False, V=None, **kw):
    O, H, C, R, v = panel(**kw)
    v = v if V is None else V
    return K.track(O[:n], H[:n], C[:n], R[:n], v[:n], 0, I0, i1, [1, 2], no)


def test_buy_signal_second_day_and_peer():
    g = go(I0 + 2, 99)                                     # 第 2 天收盤剛跌 12%
    assert g["now"]["pair"] and g["now"]["peer"] == 1 and g["now"]["dev"] < -.08
    assert g["since"]["t"] == I0 + 1 and "trade" not in g
    assert g["fall"] == pytest.approx(-.12, abs=.01)
    assert not go(I0 + 1, 99)["now"]["pair"]               # 第 1 天不買
    assert not go(I0 + 2, I0 + 1)["now"]["pair"]           # 今天就是最後一天，明天出關：不買


def test_no_pair_when_peer_also_locked_or_thin():
    assert go(I0 + 2, 99, no=lambda x, t: x == 1)["now"]["peer"] is None
    V = np.full((T, 3), 2000.)
    V[:, 0] = 100
    assert go(I0 + 2, 99, V=V) is None                     # 處置前就沒量，不做


def test_trade_tracks_entry_next_open_and_exit():
    g = go(I0 + 5, 99)
    O, H, C, R, V = panel()
    t = g["trade"]
    assert t["t"] == I0 + 2 and t["px"] == pytest.approx(O[I0 + 2, 0]) and t["back"] is None
    assert t["both"] == pytest.approx(.6 * (C[I0 + 4, 0] / O[I0 + 2, 0] - 1) - .4 * (C[I0 + 4, 1] / O[I0 + 2, 1] - 1))
    g = go(I0 + 6, 99, back=I0 + 5)
    assert g["trade"]["back"] == I0 + 5 and g["trade"]["hit"] == I0 + 5


def test_future_prices_do_not_change_signal():
    O, H, C, R, V = panel()
    a = K.track(O[:I0 + 3], H[:I0 + 3], C[:I0 + 3], R[:I0 + 3], V[:I0 + 3], 0, I0, 99, [1, 2], lambda x, t: False)
    C2 = C.copy(); C2[I0 + 3:] *= 2
    b = K.look(C2, K.returns(C2), K.in_pool(C2, V, I0 + 1), 0, I0 + 1, [1, 2], lambda x, t: False)
    assert a["since"]["dev"] == pytest.approx(b["dev"]) and a["since"]["peer"] == b["peer"]


def test_place_matches_course_calculator():
    c = np.r_[np.full(10, 100.), np.linspace(100, 120, 20)]
    pos, slope = K.place(c, 29)
    w = c[10:30]
    assert pos == pytest.approx((120 - w.mean()) / (2 * w.std()) * 10)
    assert slope == pytest.approx((w.mean() - c[9:29].mean()) / 120 * 100)


D = lambda s, a, b, n="第一次處置": {"stock_id": s, "name": s, "start": a, "end": b, "times": n, "freq": "", "market": "上櫃"}   # noqa: E731


def test_chains_relocked_is_not_released():
    td = ["20261222", "20261223", "20261224"]
    x = disposal.chains([D("6241", "20261218", "20261224"), D("6241", "20261223", "20261230", "第二次處置"), D("1795", "20261218", "20261224"),
                         D("9999", "20261228", "20270104"), D("1111", "20261201", "20261210")], "20261224", td)
    st = {r["stock_id"]: (r["status"], r["end"]) for r in x}
    assert st == {"6241": ("處置中", "20261230"), "1795": ("今天出關", "20261224"), "9999": ("明天開始", "20270104")}
    r = next(r for r in x if r["stock_id"] == "6241")
    assert r["again"] and not r["first"] and len(r["spans"]) == 2


def test_chains_across_weekend_counts_as_one():
    x = disposal.chains([D("6241", "20261214", "20261218"), D("6241", "20261221", "20261228")], "20261224", ["20261218", "20261221", "20261224"])
    assert len(x) == 1 and x[0]["again"]


@pytest.mark.parametrize("status,k,want", [
    ("處置中", {"pair": True, "since": {"date": "20261224"}}, "buy"),
    ("處置中", {"pair": False, "since": None}, "wait"),
    ("處置中", {"pair": True, "since": {}, "trade": {"back": None, "hit": None}}, "hold"),
    ("今天出關", {"pair": False, "since": {}, "trade": {"back": None, "hit": None}}, "sell"),
    ("處置中", {"pair": False, "since": {}, "trade": {"back": "20261224", "hit": None}}, "sell"),
    ("處置中", {"pair": False, "since": {}, "trade": {"back": "20261222", "hit": None}}, "done")])
def test_act(status, k, want):
    assert disposal.act(status, k, "20261224") == want


def test_add_knife_end_to_end(monkeypatch):
    import linkage
    O, H, C, R, V = panel(drop=.09)                         # 超過 10.5% 會被當成除權息
    n = I0 + 2
    ds = [f"2026{1000 + i}" for i in range(n)]             # 只要照順序就好
    si = {"1101": 0, "1102": 1, "1103": 2}
    monkeypatch.setattr(linkage, "sector_map", lambda: {k: "a" for k in si})
    monkeypatch.setattr(disposal, "_panel", lambda ids, mem, days: (ds, si, {"1102": "同伴"}, {"O": O[:n], "H": H[:n], "C": C[:n], "V": V[:n]}))
    row = {"stock_id": "1101", "status": "處置中", "spans": [(ds[I0], "20269999")]}
    near = {"stock_id": "1103"}
    assert disposal.add_knife([row], [near]) == ds[-1]
    assert row["k"]["act"] == "buy" and row["k"]["peer"]["name"] == "同伴" and row["k"]["day"] == 2
    assert near["k"]["pair"] is False


def test_like_is_reference_only(monkeypatch):
    """B266：找不到夠像的同伴 → 用最新股價列最像的 3 檔；在處置的、量太少的不列、同產業多算 0.1、絕不變成買點"""
    import linkage
    g, T = np.random.default_rng(1), 95
    base = g.normal(0, .02, T)
    mix = lambda w: w * base + (1 - w ** 2) ** .5 * g.normal(0, .02, T)   # noqa: E731
    ids = ["1101", "1106", "2001", "2002", "2003", "2004", "2005", "2006"]
    ws = [1, 0, .62, .66, .95, .4, .9, .05]                                # 2003 自己被關、2005 量太少
    C = 50 * np.cumprod(1 + np.stack([mix(w) for w in ws], 1), 0)
    C[-1, 0] *= .8                                                         # 突然便宜兩成
    V = np.full(C.shape, 900.)
    V[:, 6] = 100
    si, ask = {x: i for i, x in enumerate(ids)}, []
    monkeypatch.setattr(linkage, "sector_map", lambda: {"1101": "軟體", "2001": "軟體", "2002": "電子", "2004": "軟體"})
    monkeypatch.setattr(linkage, "peers_of", lambda s: ask.append(s) or {"1101": {"peers": [{"id": x, "dev": None} for x in ids[2:]]}}.get(s))
    monkeypatch.setattr(disposal, "_panel", lambda i, mem, days: ([str(k) for k in range(T)], si, {"2001": "甲"}, {"C": C, "V": V}))
    no = lambda: {"peer": None, "pair": False, "long": False, "dev": None}   # noqa: E731
    rows = [{"stock_id": "1101", "k": {**no(), "act": "wait"}}, {"stock_id": "1102", "k": {**no(), "peer": {"id": "9"}}}, {"stock_id": "1103", "k": {"why": "量少"}},
            {"stock_id": "1104", "k": None}, {"stock_id": "1105"}, {"stock_id": "1106", "k": no()}, {"stock_id": "1101", "k": no()}]
    disposal.add_like(rows, {"2003"})
    k, R = rows[0]["k"], K.returns(C)
    assert {p["id"] for p in k["like"]} == {"2001", "2002", "2004"}
    sc = [p["corr"] + .1 * p["same"] for p in k["like"]]
    assert sc == sorted(sc, reverse=True) and [p["same"] for p in sorted(k["like"], key=lambda p: p["id"])] == [True, False, True]
    p = next(p for p in k["like"] if p["id"] == "2001")
    assert (p["name"], p["sector"]) == ("甲", "軟體") and abs(p["corr"] - np.corrcoef(R[-60:, 0], R[-60:, 2])[0, 1]) < .001
    assert p["dev"] < -.1 and k["peer"] is None and k["pair"] is False and k["act"] == "wait"                    # 便宜一成以上也不是買點
    assert ask == ["1101", "1106"] and rows[5]["k"]["like"] == [] and "like" not in rows[1]["k"] and "like" not in rows[2]["k"]
    assert rows[6]["k"]["like"] == k["like"]                                                                      # 同一檔在兩個名單，兩筆都要有
    disposal.add_like([{"stock_id": "1", "k": None}], set())                                                      # 沒有要找的就什麼都不做
