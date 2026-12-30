"""B281 圖上每個轉折都要有浪名：併段時被併掉的，補更細一層的名字；數法本身不變"""
import datetime as dt

from wave import nest as N

LIVE = [(34815, "L", 330), (37538, "H", 341), (36779, "L", 343), (40111, "H", 366), (38400, "L", 370), (39766, "H", 373), (39056, "L", 375),
        (40074, "H", 393), (39276, "L", 397), (39850, "H", 400), (38053, "L", 416), (39094, "H", 424), (37272, "L", 436), (38746, "H", 456),
        (37309, "L", 462), (38270, "H", 463), (37490, "L", 467), (39303, "H", 486), (38580, "L", 500), (39358, "H", 510)]     # 用戶 12/30 截圖那時的 60 分轉折


def _build(rows, n=512, price=38619.0, start=None):
    pts = [{"i": i, "p": float(p), "t": t, "ci": i + 1} for p, t, i in rows]
    pts[-1]["ci"] = None
    times = [1796000000 + 3600 * k for k in range(n)]
    return N.build({"pivots": pts[:-1], "tentative": pts[-1]}, times, price, "60 分", tdate=lambda i: dt.date(2026, 12, 1) + dt.timedelta(days=i // 19),
                   tlabel=lambda i: f"#{i}", parent_seg=start and {"t0": times[start] - 1, "t1": times[start] + 1, "typ": "L"}), pts


def test_user_screenshot_points_are_named():
    out, _ = _build(LIVE, start=330)
    P = out["primary"]
    fine = {m["p"]: m["text"] for m in P["fine"]}
    main = {m["p"]: m["text"] for m in P["marks"]}
    assert out["merged"] == 6 and not set(fine) & set(main)
    assert main[37490].endswith("-2") and main[39358] == "3?"
    base = main[37490][:-1] + "3"                                             # 第 3 段裡面的兩個轉折（用戶問的那兩個）
    assert fine[39303] == base + "-a" and fine[38580] == base + "-b"


def test_every_drawn_turn_has_a_name():
    out, pts = _build(LIVE, start=330)
    for v in ("primary", "alternate", "third"):
        c = out.get(v)
        if c:
            named = {m["i"] for m in c["marks"]} | {m["i"] for m in c["fine"]}
            assert {q["i"] for q in pts if q["i"] > out["anchor"]["i"]} == named, v


def test_equal_price_legs_do_not_break():
    """起點、終點同價的段以前會除以零 → 整張圖的浪名不見"""
    rows = [(100, "L", 0), (120, "H", 5), (110, "L", 9), (120, "H", 14), (105, "L", 20), (118, "H", 25), (105, "L", 30), (125, "H", 36), (112, "L", 40), (120, "H", 44)]
    out, _ = _build(rows, 60, 118.0)
    assert isinstance(out, dict) and "ok" in out
    P = N._Parser([{"p": p, "t": t, "i": i} for p, t, i in rows])
    assert P._rules("zz", [1, 3, 4, 5], -1, 3, False) is None                  # 120 → 120：沒有這一段
