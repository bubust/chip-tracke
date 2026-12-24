"""B227 掃描命中：最後一根日 K 不是最新交易日的不算。python -m pytest tests/test_b227_stale_rows.py -q"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from yahoo_price import drop_stale_rows


def _r(sid, d):
    return {"stock_id": sid, "last_date": d}


def test_drops_previous_day_rows():
    res = {"S5": [_r("6472", "20261223"), _r("6829", "20261222"), _r("5353", "20261222")],
           "S10": [_r("6841", "20261223"), _r("4174", "20261222"), _r("3447", "20261223"), _r("1", "20261223")]}
    out = drop_stale_rows(res)
    assert [x["stock_id"] for x in out["S5"]] == ["6472"]
    assert [x["stock_id"] for x in out["S10"]] == ["6841", "3447", "1"]
    assert len(res["S5"]) == 3                    # 讀取時不改原本的
    drop_stale_rows(res, mutate=True)
    assert len(res["S5"]) == 1


def test_keeps_all_when_most_rows_are_old():
    res = {"S5": [_r("a", "20261222"), _r("b", "20261222"), _r("c", "20261223")]}   # 只有 1/3 是最新那天 → 不動手
    assert len(drop_stale_rows(res)["S5"]) == 3


def test_rows_without_date_kept():
    res = {"S_WARRANT_TOP": [{"stock_id": "x"}], "S5": [_r("a", "20261223")]}
    out = drop_stale_rows(res)
    assert len(out["S_WARRANT_TOP"]) == 1 and len(out["S5"]) == 1
