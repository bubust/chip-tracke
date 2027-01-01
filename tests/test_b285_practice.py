"""B285 跑圖練習：計算核心（regime-frontend/practice-core.js，用 node 跑）跟 futdata.agg_bars、pandas 對答案；成交規則一條一個例子（PLAN-B285.md）"""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from wave import bigday as BD, futdata as FD

ROOT = Path(__file__).parent.parent
FR = ROOT / "regime-frontend"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="這台沒有 node")


def js(body: str, data=None):
    src = f"const PX=require({json.dumps(str(FR / 'practice-core.js'))});const D=JSON.parse(require('fs').readFileSync(0,'utf8'));const out=(()=>{{{body}}})();process.stdout.write(JSON.stringify(out));"
    r = subprocess.run(["node", "-e", src], input=json.dumps(data), capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout)


@pytest.fixture(scope="module")
def month():
    return json.loads((FR / "practice_bars" / "2024-08.json").read_text(encoding="utf-8"))


def test_agg_same_as_site_at_every_cut(month):
    """每一個停下來的地方，合成的 K 棒都跟網站用同一段資料算的一樣，最後一根沒有用到還沒走到的"""
    cuts = [700, 701, 713, 760, 827, 828, 829, 1000, 1337, 2000]
    r = js("const B=PX.unpack(D.m);return {b:B.map(x=>[x.t,x.o,x.h,x.l,x.c,x.v]),a:D.cuts.map(n=>[5,15,30,60].map(f=>PX.agg(B,n,f).map(q=>[q.timestamp/1000,q.open,q.high,q.low,q.close])))}", {"m": month, "cuts": cuts})
    for n, a in zip(cuts, r["a"]):
        for tf, got in zip((5, 15, 30, 60), a):
            want = [[b["time"], b["open"], b["high"], b["low"], b["close"]] for b in FD.agg_bars(r["b"][:n], "TX", tf)]
            assert got == want, (n, tf)


def test_night_belongs_to_next_day_and_daily_matches_file(month):
    rows = json.loads((FR / "practice-daily.json").read_text())
    r = js("""const B=PX.unpack(D.m),out=[];for(const n of [900,1500,B.length]){const d=PX.daily(D.rows,B,n,1);out.push({now:B[n-1].td,n:d.length,last:d.slice(-9),t:d.map(x=>x.timestamp)})}
              return {out,nights:B.filter(b=>b.night).slice(0,1).map(b=>[b.t,b.td])}""", {"m": month, "rows": rows})
    assert r["nights"][0][1] == "2024-08-02"                       # 8/1 晚上算 8/2
    q = {x[0]: x for x in rows}
    for o in r["out"]:
        assert o["last"][-1]["td"] == o["now"] and o["t"] == sorted(set(o["t"]))
        for b in o["last"][:-1]:
            assert [b["open"], b["high"], b["low"], b["close"]] == q[b["td"]][1:5]
    e = r["out"][-1]["last"][-1]
    assert [e["open"], e["high"], e["low"], e["close"]] == q[e["td"]][1:5]


def test_settle_days_same_as_site():
    days = [x[0] for x in json.loads((FR / "practice-daily.json").read_text())]
    assert js("return PX.settles(D)", days) == [d for i, d in enumerate(days) if BD.is_settle(d, days[:i])]


# ── 存檔的資料（research/b285/pack85.py）──────────────────────────────────
@pytest.fixture(scope="module")
def files():
    """(日 K, 每盤 {(日期, 晚上?): (s, v)})"""
    q = {}
    for p in sorted((FR / "practice_bars").glob("*.json")):
        for d, e in json.loads(p.read_text()).items():
            assert d[:7] == p.stem and [s[0] for s in e["s"]] == sorted(s[0] for s in e["s"]) and len(e["s"]) == len(e["v"])
            for s, v in zip(e["s"], e["v"]):
                assert len(s[3]) == 4 * len(v) and s[1] == BD._at(d, *((15, 0) if s[0] else (8, 45)))
                q[d, s[0]] = (s, v)
    return json.loads((FR / "practice-daily.json").read_text()), q


def test_files_complete_with_volume(files):
    """2020-03 起每個能出題的日子：前一晚＋白天都有、每盤都有量、日 K 就是這兩盤合起來的；不出題的日子沒有 5 分 K"""
    from wave import practice as PR, watch as WT
    rows, q = files
    days = [r for r in rows if r[0] >= "2020-03-02"]
    bad = {r[0] for r in days if len(r) > 6}
    assert rows[0][0] < "2019-02" and days[-1][0] == WT.bt_last() and len(days) > 1650 and len(bad) == 13 and all(None not in r for r in rows)
    settle = {r[0] for i, r in enumerate(days) if BD.is_settle(r[0], [x[0] for x in days[max(0, i - 25):i]])}
    for pre, r in zip([None] + days, days):
        a, n = q.get((r[0], 0)), q.get((pre[0], 1)) if pre else None
        if r[0] in bad:
            assert a is None and n is None, r[0]
            continue
        a, n = [PR._bar(s, v) for s, v in (a, n)]
        assert PR._join(n, a) == r[1:], r[0]
        assert min(len(q[r[0], 0][1]), 55) == 55 and len(q[r[0], 0][1]) <= (57 if r[0] in settle else 60) and len(q[pre[0], 1][1]) >= 150
        assert sum(x > 0 for x in q[r[0], 0][1]) >= 50 and r[5] > 20000, r[0]
    assert (days[-1][0], 1) not in q                                # 最後一晚讓伺服器補
    # 2026-12 結算：12/15 晚上接著 12/15 白天，是同一個月份（看盤圖的存檔這兩盤換成了下個月）
    assert PR._bar(*q["2026-12-15", 0])[3] == 35967 and PR._bar(*q["2026-12-15", 1])[0] == 36034


def test_files_no_fake_wick(files):
    """2021 年那幾根價差單留下的長影線縮回去了（原本會害停損），縮完的最高最低＝期交所公布的"""
    from wave import practice as PR
    q = files[1]
    assert [PR._bar(*q[k])[i] for k, i in ((("2021-01-12", 0), 1), (("2021-01-27", 0), 2), (("2021-02-01", 0), 1), (("2021-03-31", 1), 1))] == [15605, 15585, 15398, 16543]


def test_old_questions_and_pool(files):
    """2020、2022 年的題目：起點是前一晚、有量、日 K 一天不少；碰到不完整的日子一定不出"""
    rows, q = files
    days = {}
    for (d, n), (s, v) in q.items():
        if d[:7] in ("2020-05", "2020-06", "2022-02", "2022-03"):
            e = days.setdefault(d, {"s": [], "v": []})
            e["s"].append(s), e["v"].append(v)
    bad = [r[0] for r in rows if len(r) > 6]
    r = js("""const all=PX.unpack(D.days),o={};for(const d0 of ['2020-06-15','2022-03-07']){const B=all.filter(b=>b.td>=(d0<'2021'?'2020-05-25':'2022-02-14')),q=PX.question(B,d0,3,false,false,[]),x=PX.daily(D.rows,B,q.end,1);
        o[d0]={night:B[q.start].night,vol:B.every(b=>b.v!=null),x:x.map(b=>[b.td,b.open,b.high,b.low,b.close,b.volume]),ts:x.every((b,i)=>!i||b.timestamp>x[i-1].timestamp)}}
      const days=D.rows.map(r=>r[0]).filter(d=>d>='2020-03-02'),skip=new Set(D.bad);return {o,pool:[1,3,5].map(n=>PX.pool(days,skip,n)),days,st:PX.settles(days)}""", {"days": days, "rows": rows, "bad": bad})
    for d0, o in r["o"].items():
        assert o["night"] and o["vol"] and o["ts"] and o["x"] == [x[:6] for x in rows if x[0] <= o["x"][-1][0]], d0
    D = r["days"]
    for n, p in zip((1, 3, 5), r["pool"]):
        assert len(p) > 1500 and p[0] == "2020-04-01" and not any(set(D[D.index(d):D.index(d) + n]) & set(bad) for d in p)
    assert r["st"] == [d for i, d in enumerate(D) if BD.is_settle(d, D[:i])]


# ── 成交規則 ──────────────────────────────────────────────────────────────
def run(bars, side=1, stop=950, tp=None, lots=1, q=None, script="", at=1):
    """bars：[(開, 高, 低, 收)]，一盤；第 at 根之後下單，跑到底。回 {trades, pos, i}"""
    n = len(bars)
    B = [{"t": i * 300, "s": 0, "td": "2024-08-01", "night": False, "o": o, "h": h, "l": lo, "c": c, "v": None, "last": i == n - 1} for i, (o, h, lo, c) in enumerate(bars)]
    q = {"start": 0, "end": n, "dayOnly": True, "hold": False, "settle": [], **(q or {})}
    return js(f"""const {{B,q,o}}=D,S=PX.fresh(q);for(let i=0;i<{at};i++)PX.tick(S,B,q);const ok=PX.order(S,B,q,o);const act={{{script}}};
                 while(!PX.over(S,q)){{if(act[S.i])act[S.i](S,B,q);PX.tick(S,B,q)}}return {{ok,trades:S.trades,pos:S.pos}}""",
              {"B": B, "q": q, "o": {"side": side, "stop": stop, "tp": tp, "lots": lots, "why": "", "tf": 5}})


F = (1000, 1005, 995, 1000)
cost = lambda ep, lots=1: ep * 0.0002 * lots                       # noqa: E731


def one(r):
    assert r["pos"] is None and len(r["trades"]) == 1
    t = r["trades"][0]
    return t, [(f["px"], f["lots"], f["kind"]) for f in t["fills"]]


def test_enter_next_open_and_flat_at_close():
    t, f = one(run([F, (1010, 1020, 1008, 1015), (1015, 1030, 1012, 1025)]))
    assert t["ep"] == 1010 and f == [(1025, 1, "close")] and t["pts"] == round(15 - cost(1010), 1)


def test_same_bar_both_hit_is_stop():
    t, f = one(run([F, F, (1000, 1200, 900, 1100), F], tp=100))
    assert f == [(950, 1, "stop")] and t["pts"] == round(-50 - cost(1000), 1)


def test_gap_past_stop_uses_open_and_gap_past_target_uses_open():
    assert one(run([F, F, (930, 940, 920, 935), F]))[1] == [(930, 1, "stop")]
    assert one(run([F, F, (1130, 1140, 1120, 1135), F], tp=100))[1] == [(1130, 1, "tp")]
    assert one(run([F, F, (1070, 1080, 1060, 1065), F], side=-1, stop=1050))[1] == [(1070, 1, "stop")]


def test_two_lots_first_target_then_cost():
    t, f = one(run([F, F, (1000, 1110, 998, 1090), (1090, 1095, 990, 1010), F], tp=100, lots=2))
    assert f == [(1100, 1, "tp"), (1000, 1, "cost")] and t["pts"] == round(100 - cost(1000, 2), 1) and t["risk"] == 100
    # 到停利那一根收盤已經回到成本以外：第二張同一根在成本出場
    assert one(run([F, F, (1000, 1110, 990, 995), F, F], tp=100, lots=2))[1] == [(1100, 1, "tp"), (1000, 1, "cost")]
    # 收盤還在成本之上就留著
    assert one(run([F, F, (1000, 1110, 990, 1001), (1001, 1050, 1001, 1040)], tp=100, lots=2))[1] == [(1100, 1, "tp"), (1040, 1, "close")]


def test_stop_too_near_becomes_20_and_short_side():
    assert one(run([F, F, F, F], stop=999))[0]["sl0"] == 980
    t, f = one(run([F, F, (1000, 1021, 990, 1000), F], side=-1, stop=1001))
    assert t["sl0"] == 1020 and f == [(1020, 1, "stop")]


def test_flat_by_hand_next_open_and_half():
    r = run([F, F, (1030, 1040, 1025, 1035), (1050, 1060, 1045, 1055), (1055, 1056, 999, 1001)], lots=2, script="3:(S,B,q)=>PX.flat(S,B,q,1)")
    t, f = one(r)
    assert f == [(1050, 1, "hand"), (1000, 1, "cost")]             # 先平一張有賺：另一張拉到成本


def test_move_stop_rules():
    r = run([F, F, (1030, 1040, 1025, 1035), (1035, 1036, 1005, 1010), F], script="3:(S,B,q)=>{if(PX.moveStop(S,B,1040))throw 1;PX.moveStop(S,B,900);PX.moveStop(S,B,1020)}")
    t, f = one(r)
    assert f == [(1020, 1, "trail")] and t["loosen"] == 1          # 不能放在現價另一邊；往後拉有記


def test_no_order_across_session_and_no_hold_over_settle(month):
    r = js("""const B=PX.unpack(D),all=PX.dates(B),st=PX.settles(all);
      const q=PX.question(B,'2024-08-20',3,true,true,st),S=PX.fresh(q),first=PX.canOrder(S,B,q);PX.toNext(S,B,q);const ok=PX.canOrder(S,B,q);
      PX.order(S,B,q,{side:1,stop:1,tp:null,lots:1});let g=0;while(!S.trades.length&&g++<2000)PX.advance(S,B,q,5);
      const q2=PX.question(B,'2024-08-20',3,true,false,st),S2=PX.fresh(q2);PX.toNext(S2,B,q2);PX.toNext(S2,B,q2);const end=B[S2.i-1],no=PX.canOrder(S2,B,q2);PX.advance(S2,B,q2,60);
      return {st,first,ok,out:S.trades[0].fills[0],end,no,after:[B[S2.i-1].td,B[S2.i-1].t],days:q.days}""", month)
    assert r["st"] == ["2024-08-21"] and not r["first"] and r["ok"] and r["days"] == ["2024-08-20", "2024-08-21", "2024-08-22"]
    tm = pd.Timestamp(r["out"]["t"], unit="s") + pd.Timedelta(hours=8)
    assert (str(tm), r["out"]["kind"]) == ("2024-08-21 13:25:00", "close")          # 抱過夜也在結算日白天收盤平掉（結算日只到 13:30）
    assert r["end"]["last"] and not r["no"]                       # 收盤了不能下單
    a = pd.Timestamp(r["after"][1], unit="s") + pd.Timedelta(hours=8)
    assert r["after"][0] == "2024-08-21" and str(a) == "2024-08-21 09:40:00"        # 只跑白天：晚上整段帶過，再走完一根 60 分


def test_step_never_passes_clock_and_event_order_same_for_any_timeframe(month):
    """一次走一根 60 分或日 K，成交結果跟一根一根 5 分走一樣（停損先到就停下來）"""
    r = js("""const B=PX.unpack(D),q0=PX.question(B,'2024-08-06',3,false,false,[]);const run=(tf)=>{const S=PX.fresh(q0);PX.tick(S,B,q0);PX.order(S,B,q0,{side:1,stop:PX.lastPx(S,B)-120,tp:200,lots:2});
      const n=[];let g=0;while(!PX.over(S,q0)&&g++<5000){PX.advance(S,B,q0,tf);const a=tf==='D'?PX.agg(B,S.i,'D'):PX.agg(B,S.i,tf);n.push(a[a.length-1].close===B[S.i-1].c)}return {t:S.trades,ok:n.every(Boolean),steps:n.length}};
      return [5,15,60,'D'].map(run)""", month)
    assert all(x["ok"] for x in r) and all(x["t"] == r[0]["t"] for x in r) and r[0]["steps"] > r[1]["steps"] > r[2]["steps"] > r[3]["steps"]


def test_random_base_and_stat(month):
    r = js("""const B=PX.unpack(D),q=PX.question(B,'2024-08-06',3,true,false,[]),t={side:1,ep:21000,sl0:20900,tp0:200,lots:2};
      const a=PX.randomBase(t,B,q,7),b=PX.randomBase(t,B,q,7),rows=[];for(let i=0;i<40;i++)rows.push({pts:i%2?60:20,base:-10,g:i>>1});
      return {a,b,s:PX.stat(rows),few:PX.stat(rows.slice(0,10)),bad:PX.stat(rows.map((x,i)=>({...x,pts:i%2?300:-300}))),none:PX.stat([])}""", month)
    assert r["a"] == r["b"] and isinstance(r["a"], (int, float))
    assert r["s"]["ok"] == 1 and r["s"]["avg"] == 40 and r["s"]["win"] == 100 and r["few"]["ok"] is None and r["bad"]["ok"] in (0, 1) and r["none"] == {"n": 0}


# ── 指標 ──────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
def ind(month):
    return js("""const B=PX.agg(PX.unpack(D),1500,15).map((b,i)=>({...b,volume:100+(i*37)%91})),I=PX.ind,c=B.map(x=>x.close);
      return {b:B,ma:I.sma(c,20),ema:I.ema(c,20),boll:I.boll(B,20,2),macd:I.macd(B,12,26,9),kd:I.kd(B,9,3,3),rsi:I.rsi(B,14),atr:I.atr(B,14),dmi:I.dmi(B,14),cci:I.cci(B,20),wr:I.wr(B,14),bias:I.bias(B,20),
        mom:I.mom(B,10),roc:I.roc(B,10),psy:I.psy(B,12),ao:I.ao(B,5,34),ch:I.channel(B,20),kel:I.keltner(B,20,2),st:I.supertrend(B,10,3),sar:I.sar(B,0.02,0.2),ichi:I.ichimoku(B,9,26,52),zz:I.zigzag(B,3),
        prev:I.prevDay(B),or:I.openRange(B,30),vwap:I.vwap(B),obv:I.obv(B),mfi:I.mfi(B,14)}""", month)


def eq(got, want, key=None, skip=0, tol=1e-6):
    g = np.array([np.nan if (x if key is None else x.get(key)) is None else float(x if key is None else x[key]) for x in got])
    w = np.asarray(want, dtype=float)
    assert len(g) == len(w)
    m = ~np.isnan(g[skip:]) & ~np.isnan(w[skip:])
    assert m.sum() > 200 and np.allclose(g[skip:][m], w[skip:][m], atol=tol), key


def test_indicators_match_pandas_and_site(ind):
    import scanner_course as SC
    df = pd.DataFrame(ind["b"])
    c, h, l, v = df["close"], df["high"], df["low"], df["volume"]
    E = lambda s, n: s.ewm(span=n, adjust=False).mean()           # noqa: E731
    W = lambda s, n: s.ewm(alpha=1 / n, adjust=False).mean()      # noqa: E731
    eq(ind["ma"], c.rolling(20).mean())
    eq(ind["ema"], E(c, 20))
    m, sd = c.rolling(20).mean(), c.rolling(20).std(ddof=0)
    eq(ind["boll"], m + 2 * sd, "up")
    eq(ind["boll"], m - 2 * sd, "dn")
    dif = E(c, 12) - E(c, 26)
    eq(ind["macd"], dif, "dif")
    eq(ind["macd"], dif - E(dif, 9), "osc")                        # 柱＝DIF−DEA，不乘 2
    k, d, _ = SC.kdj(df)
    eq(ind["kd"], k, "k")
    eq(ind["kd"], d, "d")
    eq(ind["rsi"], SC.rsi(c, 14))
    pc = c.shift()
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    eq(ind["atr"], W(tr, 14))
    up, dn = h.diff(), -l.diff()
    p, q = up.where((up > dn) & (up > 0), 0.0), dn.where((dn > up) & (dn > 0), 0.0)
    pdi, mdi = 100 * W(p, 14) / W(tr, 14), 100 * W(q, 14) / W(tr, 14)
    eq(ind["dmi"], pdi, "pdi")
    eq(ind["dmi"], W((100 * (pdi - mdi).abs() / (pdi + mdi)).fillna(0), 14), "adx")
    t = (h + l + c) / 3
    eq(ind["cci"], (t - t.rolling(20).mean()) / (0.015 * t.rolling(20).apply(lambda x: np.abs(x - x.mean()).mean(), raw=True)))
    eq(ind["wr"], -100 * (h.rolling(14).max() - c) / (h.rolling(14).max() - l.rolling(14).min()))
    eq(ind["bias"], (c / m - 1) * 100)
    eq(ind["mom"], c.diff(10))
    eq(ind["roc"], c.pct_change(10) * 100)
    eq(ind["psy"], (c.diff() > 0).astype(float).where(c.diff().notna()).rolling(12).mean() * 100)
    mid = (h + l) / 2
    eq(ind["ao"], mid.rolling(5).mean() - mid.rolling(34).mean())
    eq(ind["ch"], h.rolling(20).max(), "up")
    eq(ind["kel"], E(c, 20) + 2 * W(tr, 20), "up")
    kj = (h.rolling(26).max() + l.rolling(26).min()) / 2
    tk = (h.rolling(9).max() + l.rolling(9).min()) / 2
    eq(ind["ichi"], ((tk + kj) / 2).shift(26), "a")
    eq(ind["ichi"], ((h.rolling(52).max() + l.rolling(52).min()) / 2).shift(26), "b")
    s = df["s"]
    eq(ind["vwap"], (t * v).groupby(s).cumsum() / v.groupby(s).cumsum())
    eq(ind["obv"], (np.sign(c.diff()).fillna(0) * v).cumsum())
    f = np.sign(t.diff()) * t * v
    eq(ind["mfi"], 100 - 100 / (1 + f.clip(lower=0).rolling(14).sum() / (-f.clip(upper=0)).rolling(14).sum()))
    g = df.groupby("td", sort=False).agg(h=("high", "max"), l=("low", "min"), c=("close", "last")).shift()
    eq(ind["prev"], df["td"].map(g["h"]), "h")
    eq(ind["prev"], df["td"].map(g["c"]), "c")
    first = df["timestamp"] / 1000 < s + 1800
    eq(ind["or"], s.map(h[first].groupby(s[first]).max()), "h")
    for x, b in zip(ind["st"][30:], ind["b"][30:]):                # 超級趨勢、SAR：線一定在價格對的那一邊
        assert (b["close"] >= x["long"]) if "long" in x else (b["close"] <= x["short"])
    assert all(not (b["low"] < x < b["high"]) or i < 3 for i, (x, b) in enumerate(zip(ind["sar"], ind["b"])) if x is not None)


def test_indicators_never_change_past_values(month):
    """多走一根，前面畫好的值不能變（轉折線的最後一段例外）"""
    r = js("""const A=PX.agg(PX.unpack(D),1500,15).map((b,i)=>({...b,volume:100+(i*37)%91})),I=PX.ind,F={ema:b=>I.ema(b.map(x=>x.close),20),boll:b=>I.boll(b,20,2),macd:b=>I.macd(b,12,26,9),kd:b=>I.kd(b,9,3,3),rsi:b=>I.rsi(b,14),dmi:b=>I.dmi(b,14),
      st:b=>I.supertrend(b,10,3),sar:b=>I.sar(b,.02,.2),ichi:b=>I.ichimoku(b,9,26,52),prev:I.prevDay,or:b=>I.openRange(b,30),vwap:I.vwap,mfi:b=>I.mfi(b,14),kel:b=>I.keltner(b,20,2),ch:b=>I.channel(b,20)};
      return Object.entries(F).map(([k,f])=>[k,[200,301,350].every(n=>JSON.stringify(f(A).slice(0,n))===JSON.stringify(f(A.slice(0,n))))])""", month)
    assert all(ok for _, ok in r), r


# ── 伺服器：成績和有成交量的日子 ──────────────────────────────────────────
@pytest.fixture
def srv(tmp_path, monkeypatch):
    from wave import data as D, practice as PR, watch as WT
    monkeypatch.setattr(D, "DB_PATH", tmp_path / "wave.db")
    monkeypatch.setattr(PR, "DB_PATH", tmp_path / "practice.db")
    monkeypatch.setattr(WT, "_mem", {})
    D.init_db()
    return PR


def test_save_runs_and_reject_bad(srv):
    ok = {"id": "abc-123", "at": "2027-01-02 10:00", "d0": "2024-08-05", "n": 3, "k": 1.8, "rnd": 1, "trades": [{"pts": 12.5}], "壞": 1}
    assert srv.save(ok)["ok"] and srv.save({**ok, "trades": []})["ok"]
    assert srv.save({**ok, "n": 20})["ok"] and srv.save({**ok, "trades": []})["ok"]      # B292 一題最多 20 天
    r = srv.runs()
    assert len(r) == 1 and r[0]["trades"] == [] and "壞" not in r[0]
    for bad in ({**ok, "id": "x"}, {**ok, "d0": "8/5"}, {**ok, "n": 21}, {**ok, "n": 0}, {**ok, "n": True}, {**ok, "trades": "x"}, {**ok, "trades": [{"pts": "a"}]}, {**ok, "trades": [{"pts": 1, "why": "x" * 260000}]}, {**ok, "k": float("nan")}):
        with pytest.raises(ValueError):
            srv.save(bad)
    assert srv.remove("abc-123")["ok"] and not srv.remove("abc-123")["ok"] and srv.runs() == []


def test_month_same_format_only_finished_days(srv, month, monkeypatch):
    from datetime import datetime
    from wave import data as D
    s = month["2024-08-01"]["s"] + month["2024-08-02"]["s"]
    rows = js("return PX.unpack({a:{s:D}}).map(b=>[b.t+66614400+86400*30,b.o,b.h,b.l,b.c,5+b.t%7])", s)      # 搬到 2026-10 的日子，附量
    rows = [r for r in rows]
    FD.save_bars5("TX", [tuple(r) for r in rows], "T", now_ts=rows[-1][0] + 9e5)
    now = datetime.fromtimestamp(rows[-1][0] + 9e5, D.TW)
    days = {}
    for m in {pd.Timestamp(r[0] + 28800, unit="s").strftime("%Y-%m") for r in rows}:
        days.update(srv.month(m, now)["days"])
    k = sorted(days)[0]
    assert days[k]["s"][0][3] == s[0][3] and len(days[k]["v"][0]) == 60 and all(5 <= v < 12 for v in days[k]["v"][0])
    early = datetime.fromtimestamp(rows[30][0], D.TW)
    srv.WT._mem.clear()
    assert srv.month(k[:7], early)["days"] == {}                   # 盤還沒收完就不給
    srv.WT._mem.clear()
    monkeypatch.setattr(srv, "_vol", {})
    assert srv.index(now)["vol"] == [sorted(days)[1]] and srv.index(datetime(2027, 3, 1, tzinfo=D.TW))["vol"] == [sorted(days)[1]] and "2026-10" in srv._vol      # 前一晚也要有量才算


def test_api_needs_login_to_write(monkeypatch, srv):
    from fastapi.testclient import TestClient
    import auth
    import server
    c = TestClient(server.app)
    run = {"id": "abc-123", "d0": "2024-08-05", "n": 1, "trades": []}
    monkeypatch.setattr(auth, "password_configured", lambda: True)
    assert c.post("/api/wave/practice", json=run).status_code == 401 and c.delete("/api/wave/practice/abc-123").status_code == 401
    monkeypatch.setattr(auth, "password_configured", lambda: False)
    assert c.post("/api/wave/practice", json=run).json()["ok"] and c.get("/api/wave/practice").json()["runs"][0]["d0"] == "2024-08-05"
    # 走過沒進場的題目（網頁送出來的樣子）、存檔以後的日子
    q = {"id": "mjt0abcd-x1y2z3", "at": "2027-02-10 09:30", "d0": "2026-12-23", "n": 3, "k": 1.0123, "rnd": 1, "seen": 0, "opt": {"day": 0, "hold": 0}, "trades": []}
    assert c.post("/api/wave/practice", json=q).json()["ok"] and {k: v for k, v in c.get("/api/wave/practice").json()["runs"][0].items()} == q
    assert c.post("/api/wave/practice", json=[1]).status_code == 400 and c.get("/api/wave/practice/bars?m=2026-13").status_code == 400


def test_days_after_archive_no_gap(srv, monkeypatch):
    """存檔最後一天（12-22）以後：那晚補得上、日 K 一天不少、跟 5 分 K 合成的一樣；哪天 5 分 K 缺了用期交所日 K 補"""
    from datetime import datetime
    import practice_fake as PF
    from wave import data as D
    monkeypatch.setattr(srv, "_vol", {})
    after = PF.fill()
    now = datetime(2027, 2, 24, 12, tzinfo=D.TW)
    x = srv.index(now)
    assert x["last"] == "2026-12-22" and [r[0] for r in x["daily"]] == after and set(after) <= set(x["vol"])
    rows = json.loads((FR / "practice-daily.json").read_text()) + x["daily"]
    # 前端的接法（practice.js loadMonth）：存檔有的盤用存檔，缺的盤用伺服器的
    days = {}
    for m in ("2026-11", "2026-12", "2027-01", "2027-02"):
        api = srv.month(m, now)["days"]
        old = PF.load(m) if m <= "2026-12" else {}
        for d, e in {**api, **old}.items():
            s = list(e["s"])
            s += [y for y in api.get(d, {"s": []})["s"] if y[0] not in [z[0] for z in s]]
            days[d] = {"s": s}
    r = js("""const all=PX.unpack(D.days),out={};
      for(const [from,d0] of [['2026-12-01','2026-12-23'],['2027-01-20','2027-02-15']]){const B=all.filter(b=>b.td>=from),q=PX.question(B,d0,3,false,false,[]);const x=PX.daily(D.rows,B,q.end,1);
        out[d0]={start:[B[q.start].t,B[q.start].night],days:x.map(b=>b.td),rows:x.slice(-30).map(b=>[b.td,b.open,b.high,b.low,b.close]),ts:x.every((b,i)=>!i||b.timestamp>x[i-1].timestamp)}}
      return out""", {"days": days, "rows": rows})
    q = {a[0]: a[:5] for a in rows}
    for d0, o in r.items():
        assert o["days"] == [a[0] for a in rows if a[0] <= o["days"][-1]] and o["ts"], d0
        assert all(a == q[a[0]] for a in o["rows"]), d0
    assert r["2026-12-23"]["start"] == [BD._at("2026-12-22", 15), True]
    # 2027-01-06 的 5 分 K 整天不見：不出那天的題，但日 K 用期交所的補上
    with D.db() as c:
        c.execute("DELETE FROM bars5 WHERE ts>=? AND ts<?", (BD._at("2027-01-05", 15), BD._at("2027-01-06", 14)))
        for s, v in (("night", (1, 5, 1, 2, 7)), ("day", (2, 9, 2, 3, 8))):
            c.execute("INSERT INTO fut_daily(date,sess,o,h,l,c,v) VALUES('2027-01-06',?,?,?,?,?,?)", (s, *v))
    srv.WT._mem.clear()
    monkeypatch.setattr(srv, "_vol", {})
    x = srv.index(now)
    assert "2027-01-06" not in x["vol"] and [r[0] for r in x["daily"]] == after and ["2027-01-06", 1, 9, 1, 3, 15] in x["daily"]
    # 2027-01-13 只有白天不夠（整天鎖死）：那天和隔天都不出題（隔天不能接到 1/12 那晚），日 K 都用期交所的
    with D.db() as c:
        c.execute("DELETE FROM bars5 WHERE ts>=? AND ts<?", (BD._at("2027-01-13", 10), BD._at("2027-01-13", 14)))
        for d in ("2027-01-13", "2027-01-14"):
            for s, v in (("night", (1, 5, 1, 2, 7)), ("day", (2, 9, 2, 3, 8))):
                c.execute("INSERT INTO fut_daily(date,sess,o,h,l,c,v) VALUES(?,?,?,?,?,?,?)", (d, s, *v))
    srv.WT._mem.clear()
    monkeypatch.setattr(srv, "_vol", {})
    x = srv.index(now)
    assert not {"2027-01-13", "2027-01-14"} & set(x["vol"]) and {"2027-01-12", "2027-01-15"} <= set(x["vol"]) and [r[0] for r in x["daily"]] == after
    assert [r for r in x["daily"] if r[0] in ("2027-01-13", "2027-01-14")] == [["2027-01-13", 1, 9, 1, 3, 15], ["2027-01-14", 1, 9, 1, 3, 15]]


def test_verdict_needs_enough_questions():
    """滿 30 筆但都在 9 題裡 → 還不判斷；10 題才判斷"""
    r = js("const f=q=>PX.stat(Array.from({length:40},(_,i)=>({pts:50+i%3,base:0,g:i%q})));return [f(9),f(10),PX.stat([])]")
    assert (r[0]["n"], r[0]["g"], r[0]["ok"]) == (40, 9, None) and (r[1]["g"], r[1]["ok"]) == (10, 1) and r[2] == {"n": 0}


def test_settle_days_after_archive():
    """存檔以後的結算日算得出來（這幾天不出題）"""
    d = [x.strftime("%Y-%m-%d") for x in pd.bdate_range("2026-11-02", "2027-03-31") if x.strftime("%m-%d") != "02-17"]
    assert js("return PX.settles(D)", d) == ["2026-11-18", "2026-12-16", "2027-01-20", "2027-02-18", "2027-03-17"]


def test_auto_stop_room(month):
    """B292 停損「自動」：最近 14 根 5 分 K 平均波幅的 2 倍，只用走過的 K 棒，最少 20 點；進場那一根就停損的比「最近 3 根低點」少很多"""
    r = js("""const B=PX.unpack(D),q={start:10,end:B.length,hold:false,settle:[]};
      const a=PX.room(B,300),b=PX.room(B.slice(0,300),300),t=PX.ind.atr(PX.agg(B,300,5,220),14).at(-1);
      let n=0,k=0,z=0;
      for(let i=100;i<B.length;i+=7){if(B[i].s!==B[i-1].s)continue;const w=B[i-1].c,lo=Math.min(...B.slice(i-3,i).map(x=>x.l))-1;
        const go=stop=>{const S={i,pos:null,ord:null,out:0,trades:[]};PX.order(S,B,q,{side:1,stop,tp:200,lots:2});PX.tick(S,B,q);return S.pos?0:1};
        n++;k+=go(lo);z+=go(w-Math.max(w-lo,PX.room(B,i)));}
      return {a,b,t,n,k,z}""", month)
    assert r["a"] == r["b"] == max(20, round(2 * r["t"])) and r["n"] > 200 and r["z"] * 2 < r["k"], r
