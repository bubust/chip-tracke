"""B274 盤面判讀（她 12/28～29 的看盤方法）：只說明現況
python -m pytest tests/test_b274_tells.py -q（不連網）"""
from wave import brief as BR, tells as T

H0 = 3600
PIV = [{"time": i * 4 * H0, "p": float(p), "t": t} for i, (p, t) in enumerate([(39094, "H"), (37309, "L"), (38746, "H"), (37490, "L")])]
T0 = PIV[-1]["time"] + H0                                                         # 最後一個轉折那根收完之後


def _b(n, step, o, h, l, c, partial=False):
    return {"time": T0 + n * step, "open": o, "high": h, "low": l, "close": c, **({"partial": True} if partial else {})}


def _k(b15, b30, px, piv=PIV, **k):
    return {x["k"]: x for x in T.read(piv, None, b15, b30, px, **k)}


BOX = [PIV[0] | {"p": 38700.0}, *PIV[1:]]                                        # 箱子 37,309～38,746


def test_box_same_rule_as_research():
    assert T.box(BOX) == (37309, 38746)
    assert T.box(BOX[1:]) is None and T.box([q | {"p": 40000.0 if q["t"] == "H" else 37000.0} for q in BOX]) is None


def test_inside_touch_close_retest():
    inn = [_b(1, 900, 38000, 38100, 37900, 38050)]
    assert "在箱內 37,309～38,746" in _k(inn, inn, 38050, BOX)["箱子"]["t"]
    up = [_b(2, 900, 38700, 38800, 38650, 38780)]
    t = _k(up, [_b(0, 1800, 38000, 38100, 37900, 38050)], 38780, BOX)
    assert "還不算突破" in t["箱子"]["t"] and t["兩層停損"]["v"] == "線索"
    assert "15 分收破 38,552" in t["兩層停損"]["t"] and "碰到 38,514" in t["兩層停損"]["t"]
    c30 = [_b(1, 1800, 38700, 38820, 38650, 38800)]
    t = _k(up, c30, 38850, BOX)
    assert t["箱子"]["s"] == 1 and "還沒回踩" in t["箱子"]["t"] and t["兩層停損"]["v"] == "△"       # 等收上才進的回測只有 △
    t = _k(up + [_b(5, 900, 38800, 38820, 38720, 38790)], c30, 38850, BOX)
    assert "回踩過而且守住" in t["箱子"]["t"]
    assert "先當假突破" in _k(up, c30, 38600, BOX)["箱子"]["t"]


def test_down_side_is_mirrored():
    dn = [_b(2, 900, 37400, 37420, 37200, 37250)]
    t = _k(dn, [_b(1, 1800, 37400, 37420, 37200, 37250)], 37200, BOX)
    assert t["箱子"]["s"] == -1 and "收下箱底 37,309" in t["箱子"]["t"] and "收過 37,496" in t["兩層停損"]["t"]


def test_bar_that_made_the_top_is_not_a_breakout():
    """最後一個轉折就是箱頂：造出那個高點的 K 棒不能算「衝過」"""
    p = [*BOX[1:], {"time": T0 + 3 * H0, "p": 39000.0, "t": "H", "confirmed": T0 + 5 * H0}]
    k15 = [_b(12, 900, 38900, 39000, 38880, 38950), _b(26, 900, 38600, 38650, 38500, 38550)]
    assert "在箱內 37,309～39,000" in _k(k15, [_b(12, 1800, 38600, 38650, 38500, 38550)], 38550, p)["箱子"]["t"]


def test_latest_side_wins():
    top, bot = (38700, 38800, 38650, 38780), (37400, 37420, 37200, 37250)
    t = _k([_b(2, 900, *top), _b(20, 900, *bot)], [_b(1, 1800, *top), _b(10, 1800, *bot)], 37200, BOX)
    assert t["箱子"]["s"] == -1 and "箱底 37,309" in t["箱子"]["t"] and "箱底" in t["兩層停損"]["t"]
    t = _k([_b(2, 900, *bot), _b(20, 900, *top)], [_b(1, 1800, *bot), _b(10, 1800, *top)], 38800, BOX)
    assert t["箱子"]["s"] == 1 and "箱頂 38,746" in t["箱子"]["t"] and "箱頂" in t["兩層停損"]["t"]


def test_partial_bars_do_not_count():
    up = [_b(1, 900, 38000, 38100, 37900, 38050), _b(2, 900, 38700, 38800, 38650, 38780, True)]
    assert "在箱內" in _k(up, up[:1], 38700, BOX)["箱子"]["t"]


def test_basis_who_leads():
    f = lambda **k: _k([], [], 38000, BOX, basis=k)["期現貨"]["t"]              # noqa: E731
    assert "現貨跟上來" in f(now=100, prev=400, spot=600, fut=300)
    assert "期貨往下找現貨" in f(now=100, prev=400, spot=-50, fut=-350)
    assert "期貨自己先跑" in f(now=400, prev=100, spot=300, fut=600)
    assert "期現貨" not in _k([], [], 38000, BOX)


def test_all_labelled_and_in_ai_text():
    v = T.read(BOX, None, [_b(1, 900, 38000, 38100, 37900, 38050)], [_b(0, 1800, 38000, 38100, 37900, 38050)], 38050)
    assert v and all(x["v"] in ("△", "線索", "沒用", "沒測", "分不出來") for x in v)
    assert "tells" in open(BR.__file__, encoding="utf-8").read()


def test_breakout_that_came_back_keeps_old_box():
    """B277 她 12/30：衝過 38,746 到 39,303、夜盤又跌回 → 還是看原來的箱子，不是把 39,303 當新箱頂"""
    p = [*BOX, {"time": T0 + 9 * H0, "p": 39303.0, "t": "H", "confirmed": T0 + 11 * H0}]
    p[1]["p"] = 37309.0
    k = [_b(60, 900, 38700, 38750, 38650, 38709)]
    t = _k(k, [_b(30, 1800, 38700, 38750, 38650, 38709)], 38709, p)["箱子"]
    assert "箱頂 38,746（最高 39,303）又回到箱內 37,309～38,746" in t["t"] and t["s"] == 0
    assert "箱內 37,309～39,303" not in t["t"]


def test_squeeze_needs_three_lower_highs_and_higher_lows():
    def days(v):
        out = []
        for a, b in zip(v, v[1:]):
            out += [{"high": a + (b - a) * i / 6 + 10, "low": a + (b - a) * i / 6 - 10} for i in range(6)]
        return out
    hs, ls = T.squeeze(days([50000, 33700, 42600, 34800, 40100, 37300, 39300, 38700]))
    assert [round(x, -2) for x in hs] == [42600, 40100, 39300] and [round(x, -2) for x in ls] == [33700, 34800, 37300]
    assert T.squeeze(days([30000, 36000, 34000, 40000, 38000, 44000])) is None                    # 一路往上不是收斂
    assert T.squeeze([]) is None
