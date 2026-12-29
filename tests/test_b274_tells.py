"""B274 盤面判讀（她 12/28～29 的看盤方法）：只說明現況
python -m pytest tests/test_b274_tells.py -q（不連網）"""
from wave import brief as BR, tells as T

H0 = 3600
PIV = [{"time": i * 4 * H0, "p": float(p), "t": t} for i, (p, t) in enumerate([(39094, "H"), (37309, "L"), (38746, "H"), (37490, "L")])]
T0 = PIV[-1]["time"]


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
