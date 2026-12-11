"""暫時：用正式程式碼抓期交所選擇權未平倉，印原始列＋地板天花板"""
import sys, io, csv, traceback
from datetime import date
sys.path.insert(0, ".")
from wave import optoi as OI

out = []
P = lambda *a: out.append(" ".join(str(x) for x in a))   # noqa: E731
for d, px in ((date(2026, 12, 10), 36700), (date(2026, 12, 11), 36700)):
    try:
        raw = OI.httpx_post(OI.URL, {"down_type": "1", "commodity_id": "TXO", "commodity_id2": "",
                                     "queryStartDate": d.strftime("%Y/%m/%d"), "queryEndDate": d.strftime("%Y/%m/%d")})
        txt = raw.decode("big5", "ignore")
        rows = list(csv.reader(io.StringIO(txt)))
        P(f"== {d} 原始 {len(rows)} 列")
        for r in rows[:3]:
            P("  ", r)
        s = OI.parse(txt)
        P("  parse 日期：", list(s), "到期別：", {k: v["due"] for k, v in (s.get(d.isoformat()) or {}).items()})
        w = OI.walls(s, px)
        P("  text：", OI.text(w))
        for c in (w or {}).get("contracts", []):
            P("  ", c["code"], c["label"], "floor", c["floor"], "ceiling", c["ceiling"], "put_walls", c["put_walls"][:12])
    except Exception:
        P(traceback.format_exc())
open("scratch_probe/b177c_out.txt", "w").write("\n".join(out))
print("\n".join(out))
