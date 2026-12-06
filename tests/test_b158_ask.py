"""B158 大盤解析「問問題」：快照 → 給 AI 的資料、提示、檢查 AI 有沒有編價位（不連網，AI 用假的）
python -m pytest tests/test_b158_ask.py -q"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from wave import ask as A  # noqa: E402

SNAP = {"name": "台指期", "generated": "2026-12-04 16:05:03", "price": 40465.0,
        "sess": {"cur": {"label": "夜盤", "date": "12/04", "chg": -217, "chg_pct": -0.53}},
        "ladder_text": "15 分↓、30 分↓、60 分↓、日 K↑、週 K↑ → 大方向往上、短線回檔",
        "ladder": [{"label": "30 分", "title": "下跌波", "key": {"kind": "轉強點", "price": 41627}, "s1": {"price": 40300}, "r1": {"price": 40828}}],
        "advice": {"headline": "建議持股 40～50%", "lines": [{"k": "大方向", "t": "週 K 上漲"}]},
        "nest": {"60m": {"tiers": {"card": {"views": {"30m": {"where": "30 分：38,465→42,587 這段短線，現在 40,449——已跌破鎖利線",
                                                              "plays": [{"tag": "已鎖利", "t": "等壓回止穩再接"}],
                                                              "tiles": {"up": {"price": 41033, "name": "右腳", "act": "站回"}},
                                                              "scen": [{"title": "跌破鎖利線", "tag": "先下車", "notes": ["壓回 0.382～0.5"], "now": True}]},
                                                      "1d": {"where": "日線三種切法", "tiles": {"stop": {"price": 39688, "name": "第一推高點", "act": "收破＝重疊"}}}}}}}},
        "engine": {"texts": {"30m": "30 分：41,033→42,440→42,003→42,587（三段漲）", "1d": "日線：S3"},
                   "plans": {"30m": {"scen": [{"title": "轉勢", "tag": "守住 41,627", "now": True}]}},
                   "by_tf": {"30m": [{"p": 40828, "notes": ["(4) 擴張平台低點"]}]}}}


def test_context_has_both_sides():
    c = A.build_context(SNAP, "30m")
    for s in ("現價 40,465", "各週期方向", "舊版（她 @fanny55520 的看法）30 分 位置", "上方：41,033", "舊版（她 @fanny55520 的看法）日 K 改判：39,688",
              "🤖 引擎（只看轉折自己算）30 分", "🤖 引擎價位 40,828", "持股建議（回測 △）"):
        assert s in c, s
    p = A.build_prompt(c, "現在可以做多嗎？", "30m", [{"q": "停損？", "a": "40,828"}])
    assert "只准用【系統資料】" in p and "現在可以做多嗎？" in p and "用戶先前問：停損？" in p


def test_unknown_levels():
    c = A.build_context(SNAP, "30m")
    assert A.unknown_levels("跌破 40,828 停損，站回 41,033 再做多，目標 43,000", c, 40465.0) == [43000.0]
    assert A.unknown_levels("持股 40～50%，2026 年", c, 40465.0) == []          # 不是價位


def test_ask_with_fake_ai():
    calls = []

    def fake(p, prompt):
        calls.append(p["name"])
        if p["name"] == "壞的":
            raise RuntimeError("429 quota")
        return {"model": "m1", "json": {"answer": "先別追多：站回 41,033 再說，停損 40,828。\n只是依網站資料整理，不是投資建議", "levels": [41033, 40828]}}
    r = A.ask(SNAP, "可以做多嗎", "30m", providers=[{"name": "壞的"}, {"name": "好的"}], ask_fn=fake)
    assert r["ok"] and r["who"] == "好的" and r["warn"] == [] and calls == ["壞的", "好的"]
    assert not A.ask(SNAP, "  ", providers=[{"name": "x"}], ask_fn=fake)["ok"]
    assert "金鑰" in A.ask(SNAP, "q", providers=[], ask_fn=fake)["msg"]


def test_b160_history_saved(tmp_path):
    """B160 用戶「我上次問的問題要幫我保留下來」：問答存在伺服器、新的在前、可以刪"""
    db = str(tmp_path / "ask.db")
    r = {"answer": "站回 41,033 再說", "who": "Gemini", "model": "m1", "sec": 12.0, "warn": [43000.0], "asof": "2026-12-04 16:12:02"}
    i1 = A.save("TX", "30m", "可以做多嗎", r, db, now="2026-12-04 16:12")
    i2 = A.save("TWII", "1d", "大方向？", {**r, "warn": []}, db, now="2026-12-04 16:20")
    h = A.history_list(10, path=db)
    assert [x["id"] for x in h] == [i2, i1] and h[1]["q"] == "可以做多嗎" and h[1]["warn"] == [43000.0] and h[1]["ts"] == "2026-12-04 16:12"
    assert [x["sym"] for x in A.history_list(10, "TX", db)] == ["TX"]
    A.delete(i1, db)
    assert [x["id"] for x in A.history_list(10, path=db)] == [i2]


def test_b161_brief_endpoint(monkeypatch):
    """B161 GET /api/wave/brief：純文字大盤解析摘要（每日深度研究讀）"""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from wave import router as R, service as S
    monkeypatch.setattr(S, "snapshot", lambda sym="TX", force=False: SNAP)
    app = FastAPI()
    app.include_router(R.router)
    r = TestClient(app).get("/api/wave/brief?sym=TX&tf=30m")
    assert r.status_code == 200 and "現價 40,465" in r.text and "🤖 引擎" in r.text and r.headers["content-type"].startswith("text/plain")
    assert TestClient(app).get("/api/wave/brief?sym=XX").status_code == 400
