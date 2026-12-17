"""B201 她 12/17 晚：舊版 60 分窗口看不到 42,587 就整個退回 12/8（改用看得比較久的 60 分轉折）＋B-c-1 內部第 3 段、後段三層
python -m pytest tests/test_b201_her1217.py -q（不連網）"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import stock_wave as SW  # noqa: E402
from wave import service as S  # noqa: E402
from tests.test_b185_c4 import H, L, REL, T12, _p  # noqa: E402

# 正式站 12/18 00:25：近 40 天的 60 分轉折從 41,176 開始（看不到 42,587）
NEAR = _p([(41176, H), (38992, L), (39845, H), (38326, L), (39267, H), (38281, L), (39550, H), (38614, L), (39736, H), (38615, L),
           (39433, H), (36180, L), (37829, H), (36987, L), (37719, H), (35783, L), (36448, H), (34815, L), (37538, H), (36779, L), (39660, H)])
LONG = _p([(35933, L), (42587, H), (40408, L)]) + NEAR
P15 = _p([(36779, L), (38250, H), (37939, L), (38399, H), (38053, L), (39735, H)])
P30 = _p([(36448, H), (35730, L), (36262, H), (34815, L), (37538, H), (36779, L)])


def _sub(a60=True):
    waves = {"intra": {"pivots": NEAR}, "intra15": {"pivots": P15}, "intra30": {"pivots": P30}}
    return S._bb_sub(waves, 42587.0, 39745.0, REL, {"ok": True, "an": {"pivots": LONG}} if a60 else None)


def test_short_window_falls_back_to_long_pivots():
    assert _sub(False) is None                                          # 以前：找不到 B-b → 舊版退回 12/8「第一腿下壓還在走」
    sub = _sub()
    assert sub["a"] == 38326 and sub["b"] == 39736 and sub["five"]["c5"] == 34815


def test_old_version_follows_her_1217_night():
    sub = _sub()
    sub["ma60"] = (39400.0, 39100.0)
    fr = SW.bb_frame(T12, 39745.0, 37694, sub=sub, mother=17015.0, ma5=37920.0)
    txt = "\n".join(fr["lines"])
    assert "第一腿" not in fr["status"] and "落底確立" in fr["status"]
    for x in ("B-c-1 內部（她 12/17 晚）：34,815→37,538 第 1 段、→36,779 第 2 段，第 3 段（3 浪）還在走，等幅 1 倍 39,502",
              "第一層近端停靠站到前高 39,736", "第二層首波推動的終極滿足大牆看 40,408 一帶", "做法（她 12/17 晚）"):
        assert x in txt, x


def test_her_post_1217():
    her = SW.her_brief(39745.0, [])
    assert her["date"] == "12/17 晚" and her["dir"] == 1 and her["fail"] == 39100
    assert "39,281～39,536" in her["t"] and "39,988～40,432" in her["act"] and "43,311～43,944" in her["act"]


def test_third_layer_uses_her_numbers():
    """B202 用戶 12/18「第三層改成照她的 43,311～43,944」（我們算的月線 5T 是 44,132，對不上她的 43,311）"""
    sub = _sub()
    sub["ma60"] = (39400.0, 39100.0)
    sub["mon5"] = 44132.0
    fr = SW.bb_frame(T12, 39745.0, 37694, sub=sub, mother=17015.0, ma5=37920.0)
    on = fr["sub"]["five"]["bend"]["on"]
    assert on["Z2"] == (43311.0, 43944.0)
    txt = "\n".join(fr["lines"])
    assert "第三層母級 B-C 遠端 43,311～43,944" in txt and "第二落點 43,311～43,944" in txt and "44,132" not in txt
