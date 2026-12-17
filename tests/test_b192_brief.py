"""B192 大盤解析最上面五塊（位階、她怎麼看、系統怎麼看、怎麼做）：系統只看日 K＋60 分轉折自己算。
用正式站台指期 12/16 00:35 快照（夜盤新低 35,730、現價 35,988）＋幾組假資料（往上的結構、跌破、還沒反彈）。"""
import json
from pathlib import Path

import numpy as np

import stock_wave as SW
from wave import ask as AK
from wave import brief as BR

FX = json.loads((Path(__file__).parent / "fixtures" / "b192_tx_1216.json").read_text(encoding="utf-8"))


def _tx(her=None):
    return BR.build(FX["h"], FX["l"], FX["c"], FX["price"], FX["p60"], her)


def _path(pts):
    out = []
    for (a, n), (b, _) in zip(pts, pts[1:]):
        out += list(np.linspace(a, b, n, endpoint=False))
    out.append(pts[-1][0])
    c = np.array(out, float)
    return c * 1.006, c * 0.994, c


DOWN = [(300, 25), (500, 12), (380, 8), (450, 15), (300, 6), (360, 5), (330, 6), (400, 8), (335, 3), (345, 1)]


def _rows(b):
    return {r["k"]: r for r in b["plan"]["rows"]}


def test_tx_structure_same_as_engine():
    b = _tx()
    st = b["st"]
    e = FX["engine_st"]
    for k in ("T", "L1", "H2", "X", "rb"):
        assert abs(st[k] - e[k]) < 0.01, k                           # 跟引擎同一套結構（50,265／37,694／44,911／33,719／42,587）
    assert b["d"] == -1
    assert st["low"] == 35730 and st["ks"] == 35933                   # 回檔低點（夜盤新低）、反彈途中的低點（系統自己從轉折找的）
    assert st["ma5"] == 36901 and st["e60"] == 36448
    assert abs(b["pos"]["ratio"] - (42587 - 35730) / (42587 - 33719)) < 0.001   # 回掉反彈的 77%
    assert "77%" in b["pos"]["title"] and "深" in b["pos"]["title"]


def test_tx_system_view_and_checks():
    b = _tx()
    sy = b["sys"]
    assert sy["state"] == "early" and sy["dir"] == 0                  # 有止跌跡象（假跌破 35,933 又站回）、日線還沒站上 5 日線＝等
    ok = [c["ok"] for c in sy["checks"]]
    assert ok == [False, False, True]
    assert sy["checks"][0]["main"] and "5 日線" in sy["checks"][0]["t"]


def test_tx_plan_one_set_rules():
    """B198 起出場挑第一個達到最低風報比的目標；B199 用戶改 1:2（12/16 夜盤：從 36,901 進、停損 35,730 → 收回 0.618 39,968＝1:2.6）"""
    b = _tx()
    R = _rows(b)
    price, low = FX["price"], 35730
    assert R["進場"]["p"] == 36901 and R["進場"]["p"] > price          # 確認單：站上才進，不在低點接
    assert R["停損"]["p"] == low and R["停損"]["p"] < price             # 停損在回檔低點下
    assert round(R["出場"]["p"]) == 39968                              # 第一個 ≥ 2 倍風險的目標
    assert (R["出場"]["p"] - R["進場"]["p"]) >= 2 * (R["進場"]["p"] - R["停損"]["p"])
    assert "空" not in R["進場"]["t"] and "不追空" in R["不做"]["t"]   # 方向不是偏空就不列空單
    assert "1,171" in b["plan"]["risk"] and "1:2.6" in b["plan"]["risk"]


# 她 12/15 晚那篇（B192 上線時的 HER_POST）：發文後跌破看錯線的機制用它測
POST_1215 = {
    "date": "12/15 晚", "cut": "2026-12-15T21:12", "dir": 1, "E": 35933.0, "fail": 35783.0,
    "t": "B-B 有機會在 35,783 走完（刺破多方大牆 35,933 又站回），接著走 B-C 反彈",
    "act": "大牆 35,933 先試多、防守拉回成本；先看 60 分 36,520、日線 5T 36,913、B-B 回撤 0.382 38,382；日線站回 5T 才更確認",
    "fail_t": "跌破 35,783＝刺破失敗，往 T2 35,654～35,520",
}


def test_her_brief_is_her_post_not_recomputed():
    her = SW.her_brief(FX["price"], FX["i60"], POST_1215)
    assert her["date"] == "12/15 晚" and her["dir"] == 1
    assert her["E"] == 35933 and her["fail"] == 35783                 # 她寫的數字（不是網站從夜盤新低 35,730 重算的）
    assert "35,783" in her["t"] and "38,382" in her["act"] and "36,913" in her["act"]
    assert "35,730" not in her["t"] + her["act"]
    assert "35,730" in her["warn"] and "35,783" in her["warn"] and "又站回" in her["warn"]   # 發文後跌破她的看錯線：另外講事實
    b = _tx(her)
    assert b["badge"]["k"] == "wait" and "她偏多" in b["badge"]["t"] and "看錯線" in b["badge"]["t"]
    assert "35,933" in b["badge"]["diff"] and "36,901" in b["badge"]["diff"]
    # 她的看法不會被系統拿來用：有沒有她，系統的結論、做法都一樣
    b0 = _tx(None)
    assert b0["sys"] == b["sys"] and b0["plan"] == b["plan"] and b0["badge"] is None


def test_her_brief_after_another_new_low():
    """再破新低（35,600、現價 35,650）：她那篇照樣顯示她寫的，事實那行講跌破、沒有站回"""
    bars = [dict(b) for b in FX["i60"]]
    bars[-1]["low"] = 35600.0
    her = SW.her_brief(35650.0, bars, POST_1215)
    assert "35,783" in her["t"] and her["dir"] == 1
    assert "35,600" in her["warn"] and "又站回" not in her["warn"]
    assert "T2 35,654～35,520" in her["fail_t"]


def test_her_brief_before_break_has_no_warning():
    bars = [b for b in FX["i60"] if b["low"] >= 35783]
    her = SW.her_brief(36000.0, bars, POST_1215)
    assert "warn" not in her


def test_no_her_on_twii():
    b = _tx({"none": True, "t": "她只寫台指期"})
    assert b["badge"] is None and b["her"]["none"]


def test_up_structure_mirrors():
    K = 900
    h, l, c = _path([(K - p, n) for p, n in DOWN])
    b = BR.build(h, l, c, float(c[-1]), None, None)
    assert b["d"] == 1 and "大漲" in b["pos"]["title"]
    R = _rows(b)
    price = float(c[-1])
    assert b["sys"]["dir"] == -1                                      # 確認止漲＝偏空：出場在下面、停損在上面
    assert R["停損"]["p"] > price and R["出場"]["p"] < price
    assert R["不做"]["t"] == "不做多"
    assert all("收回反彈" not in r["t"] for r in b["plan"]["rows"])


def test_down_structure_confirmed():
    h, l, c = _path(DOWN)
    b = BR.build(h, l, c, float(c[-1]), None, None)
    assert b["d"] == -1 and b["sys"]["state"] == "ok" and b["sys"]["dir"] == 1
    R = _rows(b)
    price = float(c[-1])
    assert R["停損"]["p"] < price < R["出場"]["p"]
    assert R["不做"]["t"] == "不做空"


def test_falling_has_no_entry_below_price():
    pts = DOWN[:-2] + [(335, 3), (334, 1)]                            # 還在跌、沒站回任何線
    h, l, c = _path(pts)
    b = BR.build(h, l, c, float(c[-1]), None, None)
    assert b["sys"]["dir"] == 0
    for r in b["plan"]["rows"]:
        if r["k"] in ("進場", "提早", "出場") and r["p"] is not None:
            assert r["p"] > float(c[-1])


def test_trend_no_counter_trade():
    pts = [(480, 8), (350, 10), (500, 12), (380, 8), (450, 15), (300, 2), (303, 1)]   # 剛創新低、還沒有反彈
    h, l, c = _path(pts)
    b = BR.build(h, l, c, float(c[-1]), None, None)
    assert b["sys"]["state"] == "trend" and b["sys"]["dir"] == -1
    assert all(r["p"] is None for r in b["plan"]["rows"])              # 不進場、不列價位
    assert "還在走" in b["pos"]["title"]


def test_short_data_returns_none():
    assert BR.build([1] * 10, [1] * 10, [1] * 10, 1.0) is None


def test_ask_context_starts_with_brief():
    b = _tx(SW.her_brief(FX["price"], FX["i60"], POST_1215))
    ctx = AK.build_context({"name": "台指期", "price": FX["price"], "brief": b}, "1d")
    first = ctx.splitlines()[1]
    assert first.startswith("【最上面：現在位階】")
    assert "進場 36,901" in ctx and "停損 35,730" in ctx
