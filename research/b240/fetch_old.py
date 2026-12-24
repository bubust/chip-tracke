"""B240 研究資料：沒看過的舊年份（2010～2021-07）＋把 b82 的資料補到今天。證交所、櫃買各一條執行緒，新的先抓、可中斷續抓。
用法：python fetch_old.py START END [px|inst|margin,…] [秒數上限]；存 research/b240/data/{px,inst,margin}/（格式同 research/b82/fetch_all.py）"""
import datetime, importlib.util, os, sys, threading, time
import httpx

HERE = os.path.dirname(os.path.abspath(__file__))
S, E = (datetime.date.fromisoformat(x) for x in sys.argv[1:3])
KINDS = (sys.argv[3] if len(sys.argv) > 3 else "px").split(",")
LIMIT = float(sys.argv[4]) if len(sys.argv) > 4 else 6900
sys.argv = [sys.argv[0], "2000-01-01", "1999-01-01"]                     # 只借用函式：給一個空的日期範圍
D = os.path.join(HERE, "data")
src = open(os.path.join(HERE, "..", "b82", "fetch_all.py"), encoding="utf-8").read().split("def worker(mkt):")[0]
ns = {"__file__": os.path.join(HERE, "..", "b82", "fetch_all.py"), "__name__": "b82f"}
src = src.replace("D = os.path.join(HERE, 'data')", f"D = {D!r}")
exec(compile(src, "fetch_all", "exec"), ns)
# 補行交易的星期六（證交所每月交易日表查的；一開始漏抓，開考前補上）
SAT = set("20100206 20120204 20120303 20121222 20130223 20130914 20141227 20160130 20160604 20160910 20170218 20170603 20170930 20180331 20181222".split())
T0, GAP, FAIL = time.time(), {"tw": 2.2, "tp": 1.6}, {"tw": 0, "tp": 0}


def one(cl, mkt, kind, d8):
    if kind == "px" and mkt == "tw":
        st, rows, tx = ns["px_tw"](cl, d8)
        if st == "closed":
            return None
        if tx:
            with ns["LOCK"], open(os.path.join(D, "taiex.csv"), "a", encoding="utf-8") as fh:
                fh.write(f"{d8},{tx}\n")
        return ns["PX_H"], rows
    if kind == "px":
        rows = ns["px_tp"](cl, d8)
        return (ns["PX_H"], rows) if rows else None
    y = f"{d8[:4]}/{d8[4:6]}/{d8[6:]}"
    if kind == "inst":
        if mkt == "tw":
            m = ns["parse_t86_inst"](cl.get("https://www.twse.com.tw/rwd/zh/fund/T86", params={"date": d8, "selectType": "ALLBUT0999", "response": "json"}).json())
        else:
            dd, m = ns["parse_tpex_insti_daily"](cl.get("https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade", params={"type": "Daily", "sect": "EW", "date": y, "response": "json"}).json())
            if dd != f"{d8[:4]}-{d8[4:6]}-{d8[6:]}":
                raise RuntimeError(f"櫃買法人日期不符 {dd}")
        if not m:
            raise RuntimeError("法人空")
        return "inst", m
    raise ValueError(kind)


def worker(mkt):
    cl = httpx.Client(headers=ns["H"], timeout=60, follow_redirects=True)
    for kind in KINDS:
        d, n = E, 0
        while d >= S and time.time() - T0 < LIMIT:
            d8 = d.strftime("%Y%m%d")
            d -= datetime.timedelta(days=1)
            closed, path = os.path.join(D, "px", f"{d8}.{mkt}.closed"), os.path.join(D, kind, f"{d8}.{mkt}.csv.gz")
            if (datetime.date(int(d8[:4]), int(d8[4:6]), int(d8[6:])).weekday() >= 5 and d8 not in SAT) or os.path.exists(path) or os.path.exists(closed):
                continue
            for a in range(4):
                try:
                    r = one(cl, mkt, kind, d8)
                    if r is None:
                        open(closed, "w").close()
                    elif r[0] == "inst":
                        ns["wgz"](path, ["stock_id", "foreign", "trust", "dealer"], [[k, *(v if isinstance(v, (list, tuple)) else (v.get("foreign"), v.get("trust"), v.get("dealer")))] for k, v in r[1].items()])
                    else:
                        ns["wgz"](path, r[0], r[1])
                    n += 1; FAIL[mkt] = 0
                    if n % 100 == 0:
                        ns["log"](mkt, kind, d8, n)
                    break
                except Exception as e:                                    # noqa: BLE001
                    FAIL[mkt] += 1
                    ns["log"](mkt, kind, d8, "失敗", a, type(e).__name__, str(e)[:70])
                    time.sleep(30 * (a + 1))
            if FAIL[mkt] >= 12:
                ns["log"](mkt, "連續失敗太多，停"); return
            time.sleep(GAP[mkt])
    ns["log"](mkt, "結束", round(time.time() - T0), "秒")


ts = [threading.Thread(target=worker, args=(m,)) for m in ("tw", "tp")]
[t.start() for t in ts]; [t.join() for t in ts]
