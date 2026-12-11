"""B177 台指選擇權未平倉（千口地板／天花板）：解析期交所 CSV、挑合約、地板天花板、抓檔存檔。不連網"""
from datetime import datetime

from wave import optoi as OI

HD = "交易日期,契約,到期月份(週別),履約價,買賣權,開盤價,最高價,最低價,收盤價,成交量,結算價,未沖銷契約數,最後最佳買價,最後最佳賣價,歷史最高價,歷史最低價,是否因訊息面暫停交易,交易時段,漲跌價,漲跌%,契約到期日,"


def row(exp, k, side, oi, sess="一般", due="2026/12/11", d="2026/12/10"):
    return f"{d},TXO,{exp}  ,{k},{side},1,1,1,1,10,1,{oi},1,1,1,1,,{sess},0,0%,{due},"


# 12/10 收盤的樣子（她說「36,600～36,500 是破千口結算的地板」：F2 Put 36,500 有 1,016 口，36,600 只有 382 口）
SAMPLE = "\n".join([HD,
    row("202612F2", 36000, "賣權", 1595), row("202612F2", 36500, "賣權", 1016), row("202612F2", 36600, "賣權", 382),
    row("202612F2", 37000, "賣權", 2086), row("202612F2", 36500, "賣權", "-", sess="盤後"),
    row("202612F2", 37900, "買權", 3601), row("202612F2", 38100, "買權", 3606), row("202612F2", 37500, "買權", 600),
    row("202612", 36000, "賣權", 1087, due="2026/12/16"), row("202612", 36500, "賣權", 568, due="2026/12/16"),
    row("202612", 37900, "買權", 3603, due="2026/12/16"),
    row("202612F1", 36000, "賣權", 9999, due="2026/12/04"),   # 已經結算的不算
])


def test_parse_keeps_regular_session_only():
    s = OI.parse(SAMPLE)
    c = s["2026-12-10"]["202612F2"]
    assert c["due"] == "2026-12-11"
    assert c["put"][36500] == 1016 and c["put"][36600] == 382          # 盤後那列（「-」）不會蓋掉一般時段
    assert c["call"][38100] == 3606
    assert s["2026-12-10"]["202612"]["due"] == "2026-12-16"


def test_parse_date_formats():
    for d, due in (("20261210", "20261211"), ("115/12/10", "115/12/11"), ("2026-12-10", "2026-12-11")):
        s = OI.parse("\n".join([HD, row("202612F2", 36500, "賣權", 1016, due=due, d=d)]))
        assert s["2026-12-10"]["202612F2"]["due"] == "2026-12-11"
    s = OI.parse("\n".join([HD, row("202612F2", 36500, "賣權", 1016, due="")]))
    assert OI.walls(s, 36700) is None                                  # 沒有到期日就不挑（不會把結算掉的算進來）


def test_parse_bad_text():
    assert OI.parse("") == {} and OI.parse("a,b,c\n1,2,3") == {}


def test_walls_floor_ceiling_nearest_contract():
    w = OI.walls(OI.parse(SAMPLE), 36700)
    assert w["date"] == "2026-12-10" and w["min_oi"] == 1000
    near, mon = w["contracts"]
    assert near["code"] == "202612F2" and "週五選" in near["label"] and "12/11" in near["label"]
    assert near["floor"] == {"k": 36500, "oi": 1016}                 # 她說的地板
    assert near["ceiling"] == {"k": 37900, "oi": 3601}               # 37,500 只有 600 口不算
    assert [k for k, _ in near["put_walls"]] == [36000, 36500, 37000]
    assert mon["code"] == "202612" and mon["label"].startswith("月選")
    assert mon["floor"] == {"k": 36000, "oi": 1087}                 # 月選 36,500 只有 568 口
    assert all(c["code"] != "202612F1" for c in w["contracts"])


def test_walls_after_expiry_moves_to_next_contract():
    s = OI.parse(SAMPLE.replace("2026/12/10", "2026/12/11"))         # 12/11 收盤：F2 當天結算掉了 → 改看月選
    w = OI.walls(s, 36700)
    assert [c["code"] for c in w["contracts"]] == ["202612"]


def test_walls_none_and_text():
    assert OI.walls({}, 36700) is None and OI.text(None) == ""
    w = OI.walls(OI.parse(SAMPLE), 35000)
    t = OI.text(w)
    assert "下方沒有千口 Put" in t and "天花板 Call 36,000" not in t and "Put" in t
    t2 = OI.text(OI.walls(OI.parse(SAMPLE), 36700))
    assert "地板 Put 36,500（1,016 口）" in t2 and "天花板 Call 37,900（3,601 口）" in t2


def test_update_fetches_saves_and_caches(tmp_path):
    p = str(tmp_path / "opt_oi.json")
    calls = []

    def post(url, data):
        calls.append(data["queryStartDate"])
        return SAMPLE.encode("big5") if data["queryStartDate"] == "2026/12/10" else b""

    # 12/11 中午：今天還沒有 → 抓 12/10
    assert OI.update(datetime(2026, 12, 11, 12, 0), post, p) == "2026-12-10"
    assert calls == ["2026/12/10"]
    # 12/11 收盤後：先試 12/11（還沒公布）→ 12/10 已經有了，不再抓
    assert OI.update(datetime(2026, 12, 11, 16, 30), post, p) == "2026-12-10"
    assert calls == ["2026/12/10", "2026/12/11"]
    assert OI.load(p)["2026-12-10"]["202612F2"]["put"]["36500"] == 1016   # 存檔後 key 是字串
    assert OI.walls(OI.load(p), 36700)["contracts"][0]["floor"]["k"] == 36500


def test_update_skips_weekend_and_handles_errors(tmp_path):
    p = str(tmp_path / "o.json")
    seen = []

    def post(url, data):
        seen.append(data["queryStartDate"])
        raise RuntimeError("連不上")

    assert OI.update(datetime(2026, 12, 14, 9, 0), post, p) is None   # 週一早上：往回找，跳過週六日
    assert "2026/12/13" not in seen and "2026/12/12" not in seen and seen[0] == "2026/12/11"
