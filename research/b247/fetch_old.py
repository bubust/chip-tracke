"""2012～2020 處置公告（證交所、櫃買各一條線，互不影響）→ data/disp_old_twse.csv、disp_old_tpex.csv。一次抓一季、每次停 3 秒。
用法：python fetch_old.py twse|tpex [起年] [迄年]"""
import csv
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "link"))
from fetch_disposal import get, roc  # noqa: E402

mk, y0, y1 = sys.argv[1], int((sys.argv + ["2012"] * 2)[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 2020
out = []
for y in range(y0, y1 + 1):
    for a, b in (("0101", "0331"), ("0401", "0630"), ("0701", "0930"), ("1001", "1231")):
        n = len(out)
        if mk == "twse":
            j = get("https://www.twse.com.tw/rwd/zh/announcement/punish", {"startDate": f"{y}{a}", "endDate": f"{y}{b}", "response": "json"})
            for r in j.get("data") or []:
                se = re.split(r"[~～]", str(r[6]))
                out.append([roc(r[1]), str(r[2]).strip(), str(r[3]).strip(), roc(se[0]), roc(se[1]) if len(se) > 1 else "", r[4], str(r[5]).strip(), str(r[7]).strip(), mk])
        else:
            f = lambda x: f"{y}/{x[:2]}/{x[2:]}"                       # noqa: E731
            j = get("https://www.tpex.org.tw/www/zh-tw/bulletin/disposal", {"startDate": f(a), "endDate": f(b), "response": "json"})
            for t in j.get("tables") or []:
                for r in t.get("data") or []:
                    if str(r[2]).strip():
                        se = re.split(r"[~～]", str(r[5]))
                        out.append([roc(r[1]), str(r[2]).strip(), re.sub(r"\(.*", "", str(r[3])).strip(), roc(se[0]), roc(se[1]) if len(se) > 1 else "", r[4], str(r[6]).strip(), str(r[7]).strip(), mk])
        print(mk, y, a, len(out) - n, flush=True)
        time.sleep(3)
with open(os.path.join(HERE, "data", f"disp_old_{mk}.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow("date_pub,stock_id,name,start,end,times,cond,measure,market".split(","))
    w.writerows(out)
print("DONE", len(out))
