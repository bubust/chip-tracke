"""B195 用戶 12/17「電腦版格式有問題」：最上面四塊電腦版排成 2×2（前端），順便修系統那塊的「假跌破」判斷
python -m pytest tests/test_b195_layout.py -q（不連網）"""
import json
import re
from pathlib import Path

from wave import brief as BR

ROOT = Path(__file__).resolve().parent.parent
FX = json.loads((Path(__file__).parent / "fixtures" / "b195_twii_1217.json").read_text(encoding="utf-8"))


def test_false_break_is_not_continuation():
    """加權 12/17：回檔跌破反彈起點 35,442 到 34,848，之後站回 38,267、三個條件都成立——不能再說「大跌段延續、偏空、不進場」"""
    b = BR.build(FX["h"], FX["l"], FX["c"], FX["price"], FX["p60"], None)
    assert b["st"]["low"] < b["st"]["X"] < FX["price"]
    assert "延續" not in b["pos"]["title"] and "超過起點" in b["pos"]["title"]
    assert b["sys"]["state"] == "ok" and b["sys"]["dir"] == 1 and all(c["ok"] for c in b["sys"]["checks"])
    R = {r["k"]: r for r in b["plan"]["rows"]}
    assert R["不做"]["t"] == "不做空" and R["停損"]["p"] < FX["price"] < R["出場"]["p"]   # B199（1:2）：回踩 5 日線 37,016、停損 34,848、目標 42,655＝1:2.6
    assert b["plan"]["risk"].startswith(f"從 {R['進場']['p']:,.0f} 進") and "1:2.6" in b["plan"]["risk"]


def test_desktop_grid_css_and_version():
    html = (ROOT / "regime-frontend" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "regime-frontend" / "wave.js").read_text(encoding="utf-8")
    assert re.search(r"@media \(min-width: 900px\)\s*\{[^}]*\.bf-grid \{ grid-template-columns: repeat\(10", html)
    for c in ("bf-pos", "bf-her", "bf-sys", "bf-plan"):
        assert f".{c} {{ grid-column:" in html and f'class="bf-card {c}"' in js
    assert 'class="bf-grid"' in js and "bf-two" not in js                 # 四塊放同一個格子（電腦版 2×2、手機一欄）
    assert '<b class="bf-rp">${r.p != null ? fmt(r.p) : \'\'}</b>' in js     # 沒有價位的那列也留一格，文字才會對齊
    assert re.search(r"wave\.js\?v=2026\d{4}", html)                         # B215 版本號跨月，只看年份
