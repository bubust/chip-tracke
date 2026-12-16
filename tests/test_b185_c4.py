"""B185 她 12/13「B-b-c 第四段（c-4）三道關」：引擎 v10（R15 只低不到 0.3% 不算新低、R16 B-b-c 內部五段）＋舊版照她更新
python -m pytest tests/test_b185_c4.py -q（不連網）"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stock_wave as SW  # noqa: E402
from wave import scenario as SC  # noqa: E402

H, L = "H", "L"


def _p(xs):
    return [{"p": float(p), "t": t} for p, t in xs]


# 正式站 12/12 06:00 的 60 分轉折（42,587 之後；38,992→39,845 是網站細轉折才有的小波）
SITE = _p([(35933, L), (42587, H), (40408, L), (41176, H), (38992, L), (39845, H), (38326, L), (39267, H), (38281, L), (39550, H),
           (38614, L), (39736, H), (38615, L), (39433, H), (36180, L), (37490, H)])
FINE = _p([(35933, L), (42587, H), (40408, L), (41176, H), (38326, L), (39391, H), (38281, L), (39736, H), (38615, L), (39433, H), (36554, L)])
REL = 33719 + 0.382 * (50265 - 33719)                                  # 降溫線 40,040
T12 = {"dir": 1, "case": "3", "full": 50265.0, "big": {"T": 33719.0, "L1": 40900.0, "H2": 35933.0, "ext": 42587.0}, "rebound": 36180.0}


def _after(extra):
    """把 37,490（暫定高點）換成後面的走法"""
    return SITE[:-1] + _p(extra)


def test_flat_bb_a_is_first_low():
    """她：B-b-a＝38,326，12/9 的 38,281 只低 45 點（0.12%）算在橫盤穿頭的 B-b-b 裡面；v9（預設）照舊 38,281"""
    for piv in (SITE, FINE):
        assert SC.bb_sub_points(piv, 42587, 1, flat=True) == {"a": 38326, "b": 39736, "broke": True}
        assert SC.bb_sub_points(piv, 42587, 1)["a"] == 38281
    # c-4 反彈（36,180→38,100）比 B-b-b 大、c-5 又破底：B-b-b 已經定案，不能被 c-4 換掉（v9 的挑法會換）
    c5 = _after([(38100, H), (35800, L)])
    assert SC.bb_sub_points(c5, 42587, 1, flat=True) == {"a": 38326, "b": 39736, "broke": True}
    assert SC.bb_sub_points(c5, 42587, 1) == {"a": 36180, "b": 38100, "broke": True}
    # 12/9、12/10 那時候（B-b-c 還沒出現）：一路跌下來的小波 40,408→41,176 不會被當成 B-b-a
    assert SC.bb_sub_points(FINE[:7], 42587, 1, flat=True) == {"a": 38326, "b": 39391, "broke": False}
    assert SC.bb_sub_points(FINE[:8], 42587, 1, flat=True) == {"a": 38326, "b": 39736, "broke": False}


def test_bbc_five_her_levels():
    fv = SC.bbc_five(SITE, 42587, 1, 37313, REL)
    assert (fv["a"], fv["b"], fv["c1"], fv["c2"], fv["D"]) == (38326, 39736, 38615, 39433, 36180) and fv["five"]
    r = lambda d: [round(d[k]) for k in (0.382, 0.5, 0.618)]          # noqa: E731
    assert r(fv["g3"]) == [37423, 37806, 38190]                       # 第一／二／三關（c-3 那段 39,433→36,180；0.5＝37,806.5，她寫 37,807）
    assert r(fv["gc"]) == [37538, 37958, 38378]                       # 第一／二／三關（整段 B-b-c 39,736→36,180）
    assert r(fv["t"]) == [38627, 39384, 40140]                        # 轉浪線、B-b-d 目標、提前進 B-C（42,587→36,180）
    assert (fv["turn"][0], round(fv["turn"][1])) == (38615, 38627)
    assert fv["state"] == "c4"


def test_bbc_five_states():
    s = lambda piv, p: SC.bbc_five(piv, 42587, 1, p, REL)["state"]    # noqa: E731
    assert s(SITE[:-1], 36300) == "c3"                                # 36,180 之後還沒有高點、彈不到 0.236 倍＝還在低點附近
    assert s(SITE, 37313) == "c4"
    assert s(SITE, 36400) == "c5"                                     # 37,490 彈完又回落 ≥ 0.382 倍
    assert s(SITE, 38700) == "turned"                                 # 站上轉浪線 38,627
    assert s(SITE, 40200) == "bc"                                     # 連 40,040～40,140 都站上
    assert s(_after([(38100, H), (36700, L)]), 36800) == "c5"         # c-4 在 38,100 彈完、c-5 壓回
    c5 = _after([(38100, H), (35800, L)])
    assert SC.bbc_five(c5, 42587, 1, 36000, REL)["D"] == 36180        # c-3 定在 36,180（c-4 出現以後不會被 c-5 的新低換掉）
    assert s(c5, 36000) == "c5" and SC.bbc_five(c5, 42587, 1, 36000, REL)["c5"] == 35800
    assert s(c5, 36500) == "fake"                                     # c-5 破 36,180 又站回＝假破底
    assert SC.bbc_five(FINE[:8], 42587, 1, 38500, REL) is None        # B-b-c 還沒穿過 B-b-a 就沒有五段


def _frame(price, piv=SITE):
    sub = SC.bb_sub_points(piv, 42587, 1, flat=True)
    sub["five"] = SC.bbc_five(piv, 42587, 1, price, REL)
    return SW.bb_frame(T12, price, 37694, sub=sub, mother=17015.0, ma5=38091.0)


def test_old_version_follows_her_1213():
    fr = _frame(37313)
    txt = "\n".join(fr["lines"])
    for x in ("B-b-a 42,587→38,326", "c-1 →38,615、c-2 →39,433、c-3 →36,180", "第一關 0.382 基本修復區 37,423～37,538（緊貼週線 0.618 37,564）",
              "第二關 0.5 37,807～37,958（＋日 5T 38,091", "第三關 0.618 C-4 極限區 38,190～38,378", "轉浪線 38,615～38,627",
              "35,617～35,475", "39,384～39,736", "40,040～40,140", "做法（她 12/13）"):
        assert x in txt, x
    assert "正在破位區" not in txt and "做法（她 12/11）" not in txt and "做法（她 12/8）" not in txt
    assert "c-4" in fr["status"]
    c = SW.bb_card(fr, 37313)
    assert [p["tag"] for p in c["plays"]] == ["第一關", "站穩才推進", "提防 C-3", "轉浪線"]
    assert round(c["tiles"]["up"]["price"]) == 37538 and c["tiles"]["down"]["price"] == 36180 and round(c["tiles"]["stop"]["price"]) == 38627
    assert "38,615～38,627" in c["flip"] and "站回 37,694＝B-b-c 結束" not in c["flip"]
    assert [s["now"] for s in c["views"]["1d"]["scen"]] == [True, False, False]
    assert [s["now"] for s in SW.bb_card(_frame(37900), 37900)["views"]["1d"]["scen"]] == [False, True, False]
    assert "已過第一關" in _frame(37700)["status"]


def test_old_version_other_states():
    assert "站上轉浪線" in _frame(38700)["status"]                    # 漲過 B-b-a 低點也還是用五段（之前會整個消失）
    c5 = _after([(38100, H), (35800, L)])
    assert "B-B 第五段（c-5）壓回中" in _frame(35850, c5)["status"]     # B187 她 12/15 起，c-5 破 c-3 改寫成「B-B 第五段壓回」
    assert "35,800 是 B-B 末段的低點" in _frame(36000, c5)["status"]   # B190 她 12/15 晚：刺破底線 35,933 又站回（B193 起照她 12/16 早的寫法）
    assert "35,800 是 B-B 末段的低點" in _frame(36500, c5)["status"]   # 刺破底線又站回（B190 起取代「假破底」那句）
    assert "假破底" in _frame(36500, _after([(38100, H), (36050, L)]))["status"]   # 只破 c-3、沒碰底線：照舊是假破底


def test_old_version_timeframes():
    fr = _frame(37313)
    v = SW.bb_tfs(fr, 37313, {"60m": [{"p": q["p"], "t": q["t"]} for q in SITE[-6:]],
                              "15m": _p([(36923, H), (36180, L), (37036, H), (36668, L), (37490, H)])})
    assert "c-4" in v["60m"]["where"] and "37,423～37,538" in v["60m"]["where"]
    assert "反彈先看 37,538" in v["15m"]["plays"][0]["t"]
    assert "c-4" in v["15m"]["plays"][2]["t"] and "B-b-b 的開始" not in v["15m"]["where"]


def _bars(path, n, t0=1_700_000_000, step=3600):
    c = []
    for a, b in zip(path[:-1], path[1:]):
        c += list(np.linspace(a, b, n, endpoint=False))
    c.append(path[-1])
    return [{"time": t0 + i * step, "open": x, "high": x + 5, "low": x - 5, "close": x, "volume": 100} for i, x in enumerate(c)]


def test_version_switch_not_overwritten():
    """B185 修：levels() 以前在 60 分那段用 v 當迴圈變數，之後的「v≥N 才算」全部失效（v＝1 也會跑 15 分轉折等新規則）"""
    h = l = c = np.array(list(np.linspace(50265, 37694, 12)) + list(np.linspace(37694, 44911, 12)) + list(np.linspace(44911, 33719, 12))
                         + list(np.linspace(33719, 40000, 6)), dtype=float)
    b60 = _bars([33719, 36000, 35000, 38500, 37200, 40000], 12)
    b15 = _bars([37000, 38500, 37800, 39500, 38900, 40000], 10, step=900)
    r1 = {x["rule"] + x["note"] for x in SC.levels(h, l, c, 40000.0, b60, b15=b15, v=1)["levels"]}
    r2 = {x["rule"] + x["note"] for x in SC.levels(h, l, c, 40000.0, b60, b15=b15, v=2)["levels"]}
    assert any("60 分" in x for x in r1)                               # 60 分那段有跑到
    assert not any("15 分轉折" in x for x in r1) and any("15 分轉折" in x for x in r2)


def test_coarse_pivots_without_c1_c2():
    """60 分轉折比較粗（42,587→38,281→39,736→36,180→37,490）：沒有 c-1、c-2 也要畫得出來（只用整段 B-b-c）"""
    coarse = _p([(35933, L), (42587, H), (38281, L), (39736, H), (36180, L), (37490, H)])
    fv = SC.bbc_five(coarse, 42587, 1, 37313, REL)
    assert fv and fv["five"] is False and fv["g3"] is None and fv["c1"] is None
    assert round(fv["gc"][0.382]) == 37538 and fv["turn"][0] == fv["turn"][1] and fv["state"] == "c4"
    fr = _frame(37313, coarse)
    c = SW.bb_card(fr, 37313)
    assert "c-4 三道關" in "\n".join(fr["lines"]) and c["plays"][0]["tag"] == "第一關" and round(c["tiles"]["stop"]["price"]) == 38627
    assert SW.bb_tfs(fr, 37313, {"60m": [{"p": q["p"], "t": q["t"]} for q in coarse]})["60m"]["where"]
