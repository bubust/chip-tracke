"""B286 看盤圖的回測存檔（watch_bt/）跟跑圖練習的 5 分 K（practice_bars/）是同一份價位，進出場價都在那根 K 棒裡"""
import json
from pathlib import Path

import pytest

FR = Path(__file__).parent.parent / "regime-frontend"


def bars(s):
    x, out = s[2], []
    for i in range(0, len(s[3]), 4):
        o = x + s[3][i]
        x = o + s[3][i + 3]
        out.append((o, max(o, x) + s[3][i + 1], min(o, x) - s[3][i + 2], x))
    return out


@pytest.fixture(scope="module")
def both():
    def load(k):
        return {d: e for p in sorted((FR / k).glob("20*.json")) for d, e in json.loads(p.read_text(encoding="utf-8")).items()}
    return load("watch_bt"), load("practice_bars")


def test_same_prices(both):
    w, q = both
    skip = {r[0] for r in json.loads((FR / "practice-daily.json").read_text()) if len(r) > 6}
    n, alone = 0, []
    for d, e in w.items():
        for s in e["s"]:
            p = next((x for x in q.get(d, {"s": []})["s"] if x[0] == s[0]), None)
            if p is None:
                alone.append((d, s[0]))
                continue
            assert s == p, (d, s[0])
            n += 1
    days = sorted(set(w) | skip)
    assert n > 1420 and all(d in skip or (night and days[days.index(d) + 1] in skip) for d, night in alone), alone      # 只有缺半盤、整天鎖死的日子沒得比
    low = {k: min(b[2] for b in bars(next(s for s in w[k[0]]["s"] if s[0] == k[1]))) for k in (("2026-12-15", 1), ("2026-12-16", 0))}
    assert list(low.values()) == [35730, 34815]                      # 她貼文寫的低點


def test_entries_and_exits_inside_the_bar(both):
    """每一筆的進場價在進場那根、出場價在出場那根裡（四捨五入差 1 點；跳空出場用開盤價也在裡面）"""
    n = 0
    for d, e in both[0].items():
        q = {s[0]: bars(s) for s in e["s"]}
        for t in e["t"]:
            for k, px in ((t[2], t[4]), (t[7], t[8])):
                if k is not None and px is not None:
                    b = q[t[1]][k]
                    assert b[2] - 2 <= px <= b[1] + 2, (d, t)
                    n += 1
            assert abs(q[t[1]][t[2]][0] - t[4]) <= 1, (d, t)          # 進場＝那根開盤
    assert n > 5000
