"""B285 測試用：把 2024 年的日子搬到存檔最後一天（2026-12-22）以後，寫進 bars5，讓「上線以後才有的日子」跑得到"""
import json
from datetime import date, timedelta
from pathlib import Path

from wave import futdata as FD
from wave.bigday import _at

BT = Path(__file__).parent.parent / "regime-frontend" / "practice_bars"


def rows_of(s: list, t0: int, k: float) -> list:
    px, out = s[2], []
    for i in range(0, len(s[3]), 4):
        o = px + s[3][i]
        x = o + s[3][i + 3]
        out.append((t0 + i // 4 * 300, round(o * k), round((max(o, x) + s[3][i + 1]) * k), round((min(o, x) - s[3][i + 2]) * k), round(x * k), 100 + i % 97))
        px = x
    return out


def load(m: str) -> dict:
    return json.loads((BT / f"{m}.json").read_text(encoding="utf-8"))


def fill(until: str = "2027-02-19") -> list:
    """2026-09 起存檔的日子照抄（附量），12-22 晚上起用 2024-01～03 的日子接下去。回後來那些日子"""
    rows = []
    for m in ("2026-09", "2026-10", "2026-11", "2026-12"):
        for e in load(m).values():
            for s in e["s"]:
                rows += rows_of(s, s[1], 1)
    src = [e for m in ("2024-01", "2024-02", "2024-03") for e in load(m).values() if len(e["s"]) == 2 and len(e["s"][0][3]) == 240]
    k = 38952 / src[0]["s"][1][2]
    rows += rows_of(src[0]["s"][1], _at("2026-12-22", 15), k)
    d, days = date(2026, 12, 23), []
    while d.isoformat() <= until:
        if d.weekday() < 5:
            e = src[len(days) + 1]
            days.append(d.isoformat())
            rows += rows_of(e["s"][0], _at(days[-1], 8, 45), k) + rows_of(e["s"][1], _at(days[-1], 15), k)
        d += timedelta(days=1)
    FD.save_bars5("TX", rows, "T", now_ts=_at(until, 8) + 5 * 86400)
    return days
