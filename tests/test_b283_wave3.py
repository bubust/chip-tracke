"""B283 用戶 12/31「12345 的話 12 不做，純觀察，看力道，強就 3 的時候進場」：每個週期現在走到第幾浪
python -m pytest tests/test_b283_wave3.py -q（不連網）。跟研究的 base83.waves 逐組對過（research/b283/check_site.py，五個週期 4,740 組 0 差異）"""
import numpy as np
import pytest

from wave import force as FO, wave3 as W


def _p(*ps, ci=1):
    """價位一串 → 轉折（高低輪流；每個轉折隔 10 根，ci＝幾根後確認）"""
    up = ps[1] > ps[0]
    return [{"i": 10 * k, "p": float(v), "t": "L" if (k % 2 == 0) == up else "H", "ci": 10 * k + ci} for k, v in enumerate(ps)]


def _bars(piv, tail):
    """把轉折連成 K 棒，最後再接 tail 這幾根的 (高, 低)"""
    x = np.interp(np.arange(piv[-1]["i"] + 1), [p["i"] for p in piv], [p["p"] for p in piv])
    return np.r_[x, [t[0] for t in tail]], np.r_[x, [t[1] for t in tail]]


UP = (1050, 1100, 1000, 1150, 1090)          # 前一段跌 100、第 1 浪漲 150（1.5 倍）、第 2 浪回 60（40%）


@pytest.mark.parametrize("flip", [False, True])
def test_strong_pair_is_ready_and_weak_is_not(flip):
    f = (lambda v: tuple(2200 - x for x in v)) if flip else (lambda v: v)
    s = W.pair(_p(*f(UP)))
    assert s and s["g"] == (-1 if flip else 1) and s["force"] == 2 and round(s["r1"], 2) == 1.5 and round(s["r2"], 2) == .4
    assert W.pair(_p(*f((1050, 1100, 1000, 1150, 1060))))["force"] == 1           # 回了 60%：太深
    assert W.pair(_p(*f((1050, 1100, 1000, 1080, 1060))))["force"] == 1           # 只有 0.8 倍：不夠長
    assert W.pair(_p(*f((1050, 1100, 1000, 1080, 1010))))["force"] == 0
    assert W.pair(_p(*f((1050, 1100, 1000, 1150, 990)))) is None                  # 第 2 浪破了起點
    assert W.pair(_p(*f((990, 1100, 1000, 1150, 1090)))) is None                  # 沒有創新低＝不是新的起點


def test_wave_one_and_two_only_watch():
    """第 1、2 浪還在走：只觀察，不給停損和目標"""
    old = lambda v, t, *ps: [{"i": -10, "p": float(v), "t": t, "ci": -9}, *_p(*ps)]      # noqa: E731
    a = [{"i": -20, "p": 1008., "t": "L", "ci": -19}, *old(1120, "H", 1005, 1100, 1000)]
    h, l = _bars(_p(1005, 1100, 1000), [(1030, 1010), (1050, 1020)])
    s = W.read(h, l, a)
    assert s["wave"] == 1 and s["g"] == 1 and W.words(s)["act"] == "觀察" and round(s["r1"], 2) == .5
    b = old(1090, "H", 1050, 1100, 1000, 1150)
    h, l = _bars(_p(1050, 1100, 1000, 1150), [(1140, 1110), (1120, 1090)])
    s = W.read(h, l, b)
    assert s["wave"] == 2 and s["force"] == 2 and W.words(s)["act"] == "觀察" and "第 2 浪" in W.words(s)["now"]
    t = W.table({"15": (s, str)}, 1095.)
    assert t["ok"] == [] and "stop" not in t["rows"][0] and t["rows"][0]["ref"] == 1000


def test_wave_three_states():
    p = _p(*UP)
    late = W.words(W.read(*_bars(p, [(1110, 1092), (1112, 1095), (1111, 1096)]), p))
    assert late["act"] == "不追" and "2 根 K 棒以前" in late["why"]                                    # 只有剛確認那一根才算符合（測的就是下一根開盤進）
    h, l = _bars(p, [(1110, 1092)])
    s = W.read(h, l, p)
    assert s["wave"] == 3 and not s["broken"] and not s["passed"] and W.words(s)["act"] == "條件符合"
    r = W.table({"60": (s, str)}, 1105.)["rows"][0]
    assert r["stop"] == 1055 and r["risk"] == 50 and r["first"] == 1305 and r["full"] == 1240      # 停損最少 50 點；目標＝第 2 浪終點＋第 1 浪長度
    assert W.words(W.read(h, l, p, price=1089.))["act"] == "觀察" and "沒走成" in W.words(W.read(h, l, p, price=1089.))["now"]      # 現價破第 2 浪終點
    assert W.words(W.read(h, l, p, price=1160.))["act"] == "不追"                                    # 已經過第 1 浪終點


def test_no_peeking():
    """第 t 根看到的，跟後面還有沒有 K 棒無關"""
    r = np.random.default_rng(5)
    c = 20000 * np.exp(np.cumsum(r.normal(0, .004, 900)))
    h, l = c * (1 + np.abs(r.normal(0, .002, 900))), c * (1 - np.abs(r.normal(0, .002, 900)))
    full, seen = FO.pivots(h, l, c), set()
    for t in range(200, 900, 7):
        a = W.read(h, l, full, t)
        b = W.read(h[:t + 1], l[:t + 1], FO.pivots(h[:t + 1], l[:t + 1], c[:t + 1]))
        assert a == b
        seen.add(a["wave"] if a else None)
    assert {1, 2, 3} <= seen


def test_says_it_did_not_work():
    """沒通過測試的東西，網頁上一定要寫清楚"""
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "regime-frontend" / "wave.js").read_text(encoding="utf-8")
    assert "測過沒賺，先不要照這個下單" in js and all(v is None or v["pts"] < 0 for v in W.BT.values())


def test_too_short_is_quiet():
    assert W.read([1, 2, 3], [1, 2, 3], []) is None and W.words(None)["act"] == "觀察"
