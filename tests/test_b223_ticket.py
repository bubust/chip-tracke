"""B223 用戶 12/23「多空都做」「我在最好的時機進場 停損多少 目標多少」：兩個方向各一張進場單＋15／30／60 分進場的回測
python -m pytest tests/test_b223_ticket.py -q（不連網）"""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

import stock_wave as SW
from tests.test_b222_her1223 import P15, P30, P60, _frame
from wave import brief as BR
from wave import engine as E
from wave import intraday as I

ROOT = Path(__file__).resolve().parent.parent
FX = {k: json.loads((ROOT / "tests" / "fixtures" / f"{k}.json").read_text(encoding="utf-8")) for k in ("b192_tx_1216", "b195_twii_1217")}


def _build(k, price=None, **kw):
    d = FX[k]
    return BR.build(d["h"], d["l"], d["c"], price or d["price"], d["p60"], None, **kw)


@pytest.mark.parametrize("k", list(FX))
def test_two_tickets_make_sense(k):
    tk = _build(k)["plan"]["tickets"]
    assert [t["side"] for t in tk] == [1, -1]                             # 做多、做空都有
    for t in tk:
        s = t["side"]
        if t["st"] == "no":
            assert "E" not in t and t["now"]
        else:
            assert s * (t["E"] - t["S"]) > 0 and s * (t["T"] - t["E"]) > 0
            assert (t["T"] - t["E"]) / (t["E"] - t["S"]) >= BR.RR - 1e-6   # 至少 1:2
            assert t["sp"] == round(abs(t["E"] - t["S"])) and t["tp"] == round(abs(t["T"] - t["E"]))
        assert t["bt"]["n"] >= 20 and t["bt"]["v"] == "△"


def test_main_ticket_is_the_backtested_plan():
    """反向段那張跟 plan.rows（B200／B209 回測的那套）同一組數字"""
    b = _build("b192_tx_1216")
    R = {r["k"]: r["p"] for r in b["plan"]["rows"]}
    t = next(x for x in b["plan"]["tickets"] if x["side"] == b["plan"]["side"])
    assert (t["E"], t["S"], t["T"]) == (R["進場"], R["停損"], R["出場"])
    o = b["plan"]["other"]
    u = next(x for x in b["plan"]["tickets"] if x["side"] == o["side"])
    assert (u["E"], u["S"], u["T"]) == (o["E"], o["S"], o["T"]) == (35730, 36448, 33719)


def test_mirror():
    """價格上下顛倒 → 兩張單互換、價位也顛倒"""
    d, K = FX["b192_tx_1216"], 100000.0
    f = lambda a: [K - v for v in a]                                      # noqa: E731
    p60 = [{"p": K - q["p"], "t": "L" if q["t"] == "H" else "H"} for q in d["p60"]]
    a, b = _build("b192_tx_1216")["plan"]["tickets"], BR.build(f(d["l"]), f(d["h"]), f(d["c"]), K - d["price"], p60, None)["plan"]["tickets"]
    for x, y in ((a[0], b[1]), (a[1], b[0])):
        assert x["st"] == y["st"] and (x["E"], x["S"], x["T"]) == pytest.approx((K - y["E"], K - y["S"], K - y["T"]), abs=0.02)


def test_impossible_condition_is_not_shown():
    """加權 12/17：現價 38,267 早就在 37,325 上面，不能寫「反彈不過 37,325 再跌破…就可以進」"""
    for t in _build("b195_twii_1217")["plan"]["tickets"]:
        assert "37,325" not in t.get("next", "")


def test_ask_text_has_both_sides():
    tx = "\n".join(BR.text(_build("b192_tx_1216")))
    assert "【進場單：做多" in tx and "【進場單：做空" in tx and "只給一套" not in tx and "一套，日 K" not in tx


def test_her_three_entries_show_rr_and_backtest():
    v = SW.bb_tfs(_frame(38569.0), 38569.0, {"15m": P15, "30m": P30, "60m": P60[-8:]})
    t = {k: x["plays"][0]["t"] for k, x in v.items()}
    assert "風報比 1:0.3，停損比目標遠" in t["15m"] and "回測 96 筆勝率 76%（打平要 80%）△" in t["15m"]
    assert "風報比 1:0.8" in t["30m"] and "風報比 1:0.8" in t["60m"]


def test_site_numbers_come_from_research():
    bt = json.loads((ROOT / "wave" / "entry_bt.json").read_text(encoding="utf-8"))
    r = json.loads((ROOT / "research" / "b223" / "results" / "b223b.json").read_text(encoding="utf-8"))["res"]
    for k, nm in (("s", "④ 現在（s）"), ("o", "反方向（−s）")):
        for s, d in (("1", "做多"), ("-1", "做空")):
            assert (bt[k][s]["n"], bt[k][s]["win"], bt[k][s]["be"]) == (r[nm][d]["n"], r[nm][d]["win"], r[nm][d]["be"])


def test_entry_scan_does_not_peek():
    """把後面的價格改掉，前面的訊號不能變"""
    sp = importlib.util.spec_from_file_location("b223entry", ROOT / "research" / "b223" / "entry.py")
    EN = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(EN)
    rng = np.random.default_rng(3)
    n, k = 18 * 120, 18 * 90
    c = 20000 * np.exp(np.cumsum(rng.normal(0, 0.0025, n)))
    o = np.r_[c[0], c[:-1]]
    h, l = np.maximum(o, c) * 1.0008, np.minimum(o, c) * 0.9992
    day = np.arange(n) // 18
    th = lambda a, b, d, deg: I.theta(a, b, d, E.deg_cfg(deg))            # noqa: E731
    cut = lambda x: np.r_[x[:k], x[k:] * 0.8]                             # noqa: E731
    A, B = EN.bars(o, h, l, c, day, th), EN.bars(cut(o), cut(h), cut(l), cut(c), day, th)
    tot = 0
    for s in (1, -1):
        x = [t for t in EN.scan(EN.side_view(A, s))[0] if t["i"] < k]
        assert x == [t for t in EN.scan(EN.side_view(B, s))[0] if t["i"] < k]
        tot += len(x)
    assert tot > 10
