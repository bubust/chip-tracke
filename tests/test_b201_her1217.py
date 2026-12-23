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
              "第一層近端停靠站到前高 39,736", "第二層首波推動的終極滿足大牆看 40,408 一帶", "做法（她 12/18 結構樹）"):
        assert x in txt, x


POST_1217 = {"date": "12/17 晚", "cut": "2026-12-17T23:34", "dir": 1, "E": 37664.0, "fail": 39100.0, "side": -1, "fail_k": "波段防守",
             "t": "37,664 多單 38,888 下車；34,815 起漲的第三段（3 浪）還在走，向上 39,281～39,536，要換手才到得了",
             "act": "後段三層：近端停靠站 39,536～39,736、首波推動終極滿足大牆 39,988～40,432、母級 B-C 遠端 43,311～43,944（走完五段才看）；防守升級 39,300",
             "fail_t": "波段防守 39,100；結束要看結構有沒有失效，不是點位到了就結束"}


def test_her_post_1217():
    her = SW.her_brief(39745.0, [], POST_1217)                         # B203 起 HER_POST 換成 12/18 早，這裡照抄 12/17 晚那篇
    assert her["date"] == "12/17 晚" and her["dir"] == 1 and her["fail"] == 39100
    assert "39,281～39,536" in her["t"] and "39,988～40,432" in her["act"] and "43,311～43,944" in her["act"]


POST_1218AM = {
    "date": "12/18 早", "cut": "2026-12-18T07:07", "dir": 1, "fail": 38998.0, "side": -1, "fail_k": "3-1 高點（3-4 不能重疊）",
    "t": "日線維持 B-c-1 脈動；38,766 起漲這段保留兩種走法：第 (3) 浪內部 3-3 擴延，或已經是第 (5) 浪末段",
    "act": "3-3：先看 40,295～40,432、標準等幅 40,924～40,985、強勢擴延 41,589～42,356；第 (5) 浪：40,162 已到、40,295～40,364、上限 40,924～41,024、極限 41,351；"
           "回檔淺看 39,618～39,790、深看 39,415～39,450；B-c-1 強主升上限 41,785～42,587",
    "fail_t": "3-4 不能跟 3-1 高點 38,998 重疊；破壞就升格第 (4) 浪（不能碰 (1) 浪 37,073），持續重疊＝B-C-1 完成、進 B-C-2 修正",
}


def test_her_post_1218_overlap_warning():
    """B203 她 12/18 早：3-4 不能跟 3-1 高點 38,998 重疊；發文後跌破就另外寫事實"""
    from datetime import datetime, timedelta, timezone
    her = SW.her_brief(39229.0, [], POST_1218AM)                      # B209 起 HER_POST 換成 12/18 結構樹
    assert her["date"] == "12/18 早" and her["fail"] == 38998 and "40,924～40,985" in her["act"] and "warn" not in her
    t = datetime(2026, 12, 18, 10, 0, tzinfo=timezone(timedelta(hours=8))).timestamp()
    her2 = SW.her_brief(39100.0, [{"time": t, "high": 39300, "low": 38900, "close": 39100}], POST_1218AM)
    assert "跌破她寫的3-1 高點（3-4 不能重疊） 38,998" in her2["warn"] and "又站回" in her2["warn"]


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


POST_TREE = {
    "date": "12/18 晚", "cut": "2026-12-18T21:00", "dir": 1, "fail": 38400.0, "side": -1, "fail_k": "②整理段低點",
    "z_far": (43311.0, 43944.0), "z_low": 34815.0,                     # B202 第三層（母級 B-C 遠端）照她寫的；z_low＝她這組的 B-B 低點，結構換了就不用
    "t": "日線 B-C 發展中，B-C-1 可能還在擴延：34,815→40,111 五段＝①初升段（37,073／36,779／38,998／38,766）",
    "act": "現在是②整理段（候選）40,111→38,400→39,189；③更大主推段待驗證，之後才有 ④⑤，再來才是 B-C-2～B-C-5",
    "fail_t": "②整理段的低點 38,400（她沒寫跌破怎樣；網站拿來當看錯線）",
    "frame_lines": ["她 12/18 的結構樹：日線 B-C 發展中，B-C-1 可能還在擴延——①初升段 34,815→37,073→36,779→38,998→38,766→40,111（五段走完）、"
                    "②整理段（目前候選）40,111→38,400→39,189、③更大主推段（待驗證）、④⑤；B-C-1 走完才是 B-C-2～B-C-5"
                    "（這行價位照她寫的，網站轉折切不出她的 37,073／38,998／38,766）"],
}


def test_her_post_1218_tree():
    """B209 她 12/18 結構樹：①初升段 34,815→40,111 五段走完、②整理段候選 40,111→38,400→39,189、③待驗證"""
    her = SW.her_brief(39189.0, [], POST_TREE)                        # B222 起 HER_POST 換成 12/23 早
    assert her["dir"] == 1 and her["fail"] == 38400 and "②整理段" in her["act"] and "40,111" in her["t"]
