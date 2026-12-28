"""教學頁有兩份：網站版 regime-frontend/wave-school.html 是正本，Claude 頁面版由這支產生（只差三處）
python research/b268/make_claude_page.py 輸出.html"""
import sys
from pathlib import Path

s = (Path(__file__).resolve().parents[2] / "regime-frontend" / "wave-school.html").read_text(encoding="utf-8")
SEARCH = ("給小朋友也看得懂的波浪理論互動教學，用一隻坐在海浪上的黃色小鴨帶路。拿真的加權指數一步一步數：2009 年數對的一次、2026 年數錯的一次，"
          "看認錯線怎麼跟著搬。還有小法官規則、翻開未來遊戲、小測驗、怎麼看大盤解析的圖。艾略特波浪、數浪入門、股票圖解教材。")
for a, b in (('<script src="/theme.js?v=20261218b208"></script>', f'<meta name="claude:search" content="{SEARCH}">'),
             ("const st={};", "const st=window.claude?.hot?.data||{};"),
             ("\n}</script>", "\nwindow.claude?.hot?.snapshot?.(()=>({T,lv,J,R,W,q,sc,an,G,E,K}));\n}</script>")):
    assert s.count(a) == 1, a
    s = s.replace(a, b)
Path(sys.argv[1]).write_text(s, encoding="utf-8", newline="\n")
print("好了", len(s))
