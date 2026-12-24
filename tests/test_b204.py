"""B204 系統盤點＋盤中掛單改版：盤前試撮匯出、盤中掛單累積紀錄、選單照時間分組（每一頁都存在）
python -m pytest tests/test_b204.py -q（不連網）"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import preopen_live  # noqa: E402
import tape_live  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_sig_hist(tmp_path):
    p = str(tmp_path / "tape.db")
    c = tape_live._db(p)
    c.execute("INSERT INTO tape_sig(day,sid,side,m,price,info,close) VALUES"
              "('20261218','2330',1,600,100,'',102),('20261218','2317',-1,610,50,'',51),('20261217','2454',1,620,10,'',9.9),"
              "('20261218','3008',1,630,20,'',NULL)")                 # 還沒收盤的不算
    c.commit()
    c.close()
    h = tape_live.sig_hist(p)
    assert h["days"] == 2 and h["long"]["n"] == 2 and h["short"]["n"] == 1
    assert h["long"]["win"] == 0.5 and abs(h["long"]["mean"] - ((0.02 - 0.0002) + (-0.01 - 0.0002)) / 2) < 1e-5
    assert h["short"]["win"] == 0.0 and abs(h["short"]["mean"] - (-0.02 - 0.0002)) < 1e-5


def test_preopen_days_export(tmp_path):
    p = str(tmp_path / "pre.db")
    c = preopen_live._db(p)
    c.execute("INSERT INTO pre_day(day,sid,name,y,open,close,surge) VALUES('20261218','4510','高鋒',100,102.7,104.1,1),('20261217','2344','華邦電',50,50,49.5,0)")
    c.commit()
    c.close()
    r = preopen_live.days_export(p)
    assert r["days"] == ["20261217", "20261218"] and [x["sid"] for x in r["rows"]] == ["2344", "4510"] and r["rows"][1]["surge"] == 1


def test_nav_groups_by_time_and_tabs_exist():
    """用戶 12/18：分成盤前、盤中、盤後、選股；沒用的放單獨頁面（實驗室）。選單裡每一頁都要有 tab-xxx"""
    s = open(os.path.join(ROOT, "dashboard.html"), encoding="utf-8").read()
    nav = s[s.index("const _NAV = ["):s.index("];", s.index("const _NAV = ["))]
    assert [g for g in re.findall(r"t: '([^']+)'", nav)] == ["今天", "觀察清單", "盤前", "盤中", "盤後", "選股", "研究", "實驗室"]   # B208 觀察清單在盤前前面；B240 最前面加「今天」
    for name in set(re.findall(r"\['([a-z]+)', '", nav)):
        assert f'id="tab-{name}"' in s, name
    lab = nav[nav.index("k: 'lab'"):]                                 # B208 用戶：尾盤追蹤、產業輪動放回原位
    assert "['tail'" not in lab and "['sector'" not in lab
    assert "['tail'" in nav[nav.index("k: 'live'"):nav.index("k: 'post'")]
    assert "['sector'" in nav[nav.index("k: 'study'"):nav.index("k: 'lab'")]
    assert "_scrLabSplit" in s and re.search(r"tail\.js\?v=2026\d{4}", s)
