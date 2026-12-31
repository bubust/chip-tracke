"""B289 跑圖練習的波浪對照：regime-frontend/practice-wave.js（用 node 跑）跟 wave/engine.py、wave/wave3.py 逐點對答案。
Python 這邊每次只拿「走到那一根」為止的 K 棒重算 → 一樣就代表網頁沒有偷看後面。規則見 PLAN-B289.md"""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from wave import engine as E, force as FO, intraday as I, wave3 as W3

ROOT = Path(__file__).parent.parent
FR = ROOT / "regime-frontend"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="這台沒有 node")
ST = json.loads((ROOT / "wave" / "stats.json").read_text(encoding="utf-8"))
CFG = {"15": ST["intraday15"], "30": ST["intraday30"], "60": ST["intraday"], "5": ST["intraday15"], "D": FO.LEG}


def js(body: str, data=None):
    src = (f"const PX=require({json.dumps(str(FR / 'practice-core.js'))}),PW=require({json.dumps(str(FR / 'practice-wave.js'))});"
           f"const D=JSON.parse(require('fs').readFileSync(0,'utf8'));const out=(()=>{{{body}}})();process.stdout.write(JSON.stringify(out===undefined?null:out));")
    r = subprocess.run(["node", "-e", src], input=json.dumps(data), capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout)


def test_thresholds_same_as_site():
    c = js("return PW.CFG")
    assert {k: tuple(v) for k, v in c.items()} == {k: (v["m"], v["floor"]) for k, v in CFG.items()}
    assert js("return [PW.STRONG,PW.SHALLOW,PW.PAD,PW.LO,PW.HI,PW.FIRST]") == [FO.STRONG, W3.SHALLOW, W3.PAD, W3.LO, W3.HI, W3.FIRST]


def _arr(bars: list) -> tuple:
    return tuple(np.array([b[k] for b in bars], float) for k in ("high", "low", "close"))


def _py(hlc: tuple, th, t: int, price: float) -> dict:
    h, l = hlc[0][:t + 1], hlc[1][:t + 1]                          # 轉折只用到第 t 根
    piv = E.zigzag(h, l, th[:t + 1])
    conf, tent = E.state_at(piv, h, l, t)
    p, a = E.primary_alternate(E.count_waves(conf + ([tent] if tent else [])))

    def one(q):
        return q and {"kind": q["kind"], "d": q["dir"], "cur": q["current"], "ck": q["corr_kind"], "score": q["score"], "fit": q["fit"], "inv": q["invalid"], "side": q["invalid_side"],
                      "pts": [[x["i"], x["p"], x["label"], x["disp"], x["tentative"]] for x in q["labels"]], "tg": [[x["label"], x["price"], x["kind"]] for x in q["targets"]]}
    s = W3.read(h, l, piv, price=price)
    w = s and {"wave": s["wave"], "g": s["g"], "force": s["force"], "broken": bool(s["broken"]), "r1": s.get("r1"), "r2": s.get("r2"), "ref": s.get("ref"), "age": s.get("age"), "passed": s.get("passed"), "full": s.get("full")}
    act = {"觀察": "weak" if s and s["wave"] == 3 and not s["broken"] else "wait", "不追": "late", "條件符合": "go"}[W3.words(s)["act"]]
    return {"t": t, "p": one(p), "a": one(a), "w": w, "act": act}


def _same(a, b, where):
    if isinstance(b, dict):
        assert isinstance(a, dict) and set(a) == set(b), (where, a, b)
        for k in b:
            _same(a[k], b[k], (*where, k))
    elif isinstance(b, (list, tuple)):
        assert isinstance(a, list) and len(a) == len(b), (where, a, b)
        for i, (x, y) in enumerate(zip(a, b)):
            _same(x, y, (*where, i))
    elif isinstance(b, float) and not isinstance(a, (str, type(None))):
        assert abs(a - b) <= 0.0101 * (1 if abs(b) > 100 else .01), (where, a, b)
    else:
        assert a == b, (where, a, b)


@pytest.mark.parametrize("m", ["2020-07", "2021-05", "2024-08", "2026-11"])
def test_same_as_python_and_no_peeking(m):
    """5／15／30／60 分、日 K：每隔一段走到的地方都比（主要數法、另一種、作廢價、目標、第 3 浪規則）"""
    y, mm = int(m[:4]), int(m[5:])
    prev = f"{y - (mm == 1)}-{(mm - 2) % 12 + 1:02d}"
    days = {**json.loads((FR / "practice_bars" / f"{prev}.json").read_text(encoding="utf-8")), **json.loads((FR / "practice_bars" / f"{m}.json").read_text(encoding="utf-8"))}
    rows = [r for r in json.loads((FR / "practice-daily.json").read_text(encoding="utf-8"))]
    out = js("""const raw=PX.unpack(D.days),k=PX.BASE/raw[3000].c,B=PX.scale(raw,k),off=500,W=PW.build(B,D.rows,k,off),R=[],bars={};
      const one=q=>q&&({kind:q.kind,d:q.d,cur:q.cur,ck:q.ck,score:q.score,fit:q.fit,inv:q.inv,side:q.side,pts:q.pts.map(x=>[x.i,x.p,x.lab,x.disp,x.tent]),tg:q.tg});
      for(const tf of PW.TFS){bars[tf]=W[tf].bars.map(b=>({high:b.high,low:b.low,close:b.close}));
        for(let n=2600;n<=B.length-off;n+=tf===5?607:tf==='D'?419:97){const v=PW.look(W,tf,n),s=v.w3,N=n+off;
          const live=PX.agg(B,N,tf==='D'?'D':tf),full=N===B.length||PX.keyOf(B[N],tf)!==PX.keyOf(B[N-1],tf);
          R.push({tf:String(tf),n,price:v.price,stop:[PW.stop(v,1),PW.stop(v,-1)],tag:[PW.tag(v,1),PW.tag(v,-1)],leg:v.leg,voids:v.p?PW.voids(v):[],title:PW.title(v),done:tf==='D'?W.D.bars[v.t].td:live.length-(full?0:1),today:B[N-1].td,full,
            got:{t:v.t,p:one(v.p),a:one(v.alt),w:s&&{wave:s.wave,g:s.g,force:s.force,broken:s.broken,r1:s.r1??null,r2:s.r2??null,ref:s.ref??null,age:s.age??null,passed:s.passed??null,full:s.full??null},act:v.act}})}}
      return {bars,R}""", {"days": days, "rows": rows})
    two = {1: 0, 2: 0}
    seen, hlc = {}, {k: _arr(v) for k, v in out["bars"].items()}
    th = {k: I.theta(*v, CFG[k]) for k, v in hlc.items()}
    for k, v in hlc.items():                                      # 門檻也只看以前的：切短再算要一樣
        n = len(v[0]) * 2 // 3
        assert np.array_equal(I.theta(*(a[:n] for a in v), CFG[k]), th[k][:n])
    for x in out["R"]:
        g = x["got"]
        if x["tf"] == "D":                                        # 今天那根還沒走完就不能算進去
            assert x["done"] <= x["today"] and (x["done"] == x["today"]) == x["full"], x
        else:
            assert g["t"] + 1 == x["done"], (x["tf"], x["n"], g["t"], x["done"])                    # 只用收完的 K 棒
        _same(g, _py(hlc[x["tf"]], th[x["tf"]], g["t"], x["price"]), (m, x["tf"], x["n"]))
        s = g["w"]
        for side, stop, tag in zip((1, -1), x["stop"], x["tag"]):
            ok3 = s and s["wave"] == 3 and not s["broken"] and s["g"] == side
            assert stop is None or side * (x["price"] - stop) > 0, x                              # 停損一定在對的那一邊
            if ok3:
                assert abs(stop - (x["price"] - side * W3.risk(x["price"], side, s["ref"]))) <= 1, x
            assert tag == (g["p"] and {"n": g["p"]["cur"], "d": 1 if x["leg"] == side else -1, "r": (2 if g["act"] == "go" else 1) if ok3 else 0}), x
        if s and s["wave"] == 3 and not s["broken"]:                                              # 寫著第 3 浪，就一定要有第 3 浪自己的作廢價，而且在對的那一邊
            assert "第 3 浪" in x["title"] and [z for z in x["voids"] if z[1] == ("below" if s["g"] > 0 else "above") and abs(z[2] - s["ref"]) < .01], x
            two[len(x["voids"])] += 1
        seen[x["tf"]] = seen.get(x["tf"], 0) + 1
    assert two[1] > 5 and (two[2] or m != "2024-08"), two
    assert set(seen) == {"5", "15", "30", "60", "D"} and sum(seen.values()) > 100, seen


def test_trade_keeps_wave_and_score_unchanged(tmp_path, monkeypatch):
    """下單時的浪跟著單子走、存得進去；有沒有記浪，成交和點數都一樣"""
    from wave import practice as PR
    run = lambda w: js("""const B=[];let c=20000;for(let i=0;i<60;i++){const o=c,x=o+(i%7<4?9:-8);B.push({t:1722818700+i*300,s:1722818700,night:false,o,h:Math.max(o,x)+3,l:Math.min(o,x)-3,c:x,v:1,td:'2024-08-05',last:i===59});c=x}
      const q={start:1,end:60,days:['2024-08-05'],dayOnly:true,hold:false,settle:[]},S=PX.fresh(q);PX.tick(S,B,q);
      PX.order(S,B,q,{side:1,dist:50,tp:40,lots:2,why:'',tf:5,...(D?{w:D}:{})});while(!PX.over(S,q))PX.tick(S,B,q);return S.trades""", w)      # noqa: E731
    a, b = run(None), run({"n": "3", "d": 1, "r": 2})
    assert b[0].pop("w") == {"n": "3", "d": 1, "r": 2} and "w" not in a[0] and a == b
    monkeypatch.setattr(PR, "DB_PATH", tmp_path / "practice.db")
    b[0]["w"] = {"n": "3", "d": 1, "r": 2}
    PR.save({"id": "abc123-x", "at": "2026-12-31 11:00", "d0": "2024-08-05", "n": 1, "rnd": 1, "trades": b})
    assert PR.runs()[0]["trades"][0]["w"]["r"] == 2
