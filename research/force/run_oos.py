"""B186 第六版樣本外：2006～2015 年的股票（規則 research/force/PLAN-sig.md「第六版樣本外」，規則凍結在 run_sig6.py）
python research/force/run_oos.py [資料夾] → results/oos/（第六版原樣輸出）、REPORT-oos.md、results/oos_summary.json
資料：data/old/rs_stocks.csv.gz、rs_twii.csv（fetch_rs_old.py，GitHub Actions 抓）"""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_sig as S  # noqa: E402
import run_sig6 as S6  # noqa: E402

OUT = os.path.join(HERE, "results", "oos")
END, HALF = os.environ.get("OOS_END", "20160101"), os.environ.get("OOS_HALF", "20110101")   # 環境變數只給試跑用


def stat(t: pd.DataFrame, rc: str = "net", cc: str = "ctl") -> dict:
    u = t[np.isfinite(t[rc]) & np.isfinite(t[cc])]
    if not len(u):
        return {"n": 0}
    diff = (u[rc] - u[cc]).to_numpy()
    h1, h2 = u[u.date < HALF], u[u.date >= HALF]
    return {"n": int(len(u)), "win": float((u[rc] > 0).mean()), "avg": float(u[rc].mean()), "gross": float(u.gross.mean()) if rc == "net" else None,
            "ctl": float(u[cc].mean()), "beat": float((diff > 0).mean()),
            "d_h1": float((h1[rc] - h1[cc]).mean()) if len(h1) else None, "d_h2": float((h2[rc] - h2[cc]).mean()) if len(h2) else None,
            "hold_med": float(u.hold.median()), "hold_mean": float(u.hold.mean()),
            "boot": S.st_boot(diff, u.date.str[:6].to_numpy()),
            "by_year": {y: {"n": int(len(g)), "avg": float(g[rc].mean()), "diff": float((g[rc] - g[cc]).mean())} for y, g in u.groupby(u.date.str[:4])}}


def main(data):
    os.makedirs(OUT, exist_ok=True)
    S6.RES = OUT                                                     # 第六版程式原封不動，只把輸出放到 results/oos/
    S6.run_stocks(data, "20060101")
    tr = pd.read_csv(os.path.join(OUT, "sig6_stocks_trades.csv.gz"), dtype={"date": str, "sid": str})
    tr = tr[tr.date < END]                                           # 2016 年以後是之前用過的資料，不算
    res = {"plan": "research/force/PLAN-sig.md（第六版樣本外）", "data": json.load(open(os.path.join(OUT, "sig6_stocks.json")))["data"], "tests": {}, "extra": {}}
    pv, tmp = {}, {}
    for key, side in (("O1", "strong"), ("O2", "weak")):
        s = stat(tr[(tr["var"] == "main") & (tr.side == side)])
        tmp[key], pv[key] = s, (s["boot"]["p"] if s.get("boot") else None)
    qs = S.bh(pv)
    for k, s in tmp.items():
        s["q"] = qs.get(k)
        s["verdict"] = S.verdict(s.get("n"), s.get("boot"), s.get("avg"), s.get("d_h1"), s.get("d_h2"), s["q"]) if s.get("n") else "△"
        res["tests"][k] = s
    for side in ("strong", "weak"):
        m = tr[(tr["var"] == "main") & (tr.side == side)]
        res["extra"][f"{side}_dur"] = stat(m, "net", "ctl_dur")
        res["extra"][f"{side}_c"] = stat(m, "c_net", "c_ctl") if "c_net" in m else {"n": 0}
        res["extra"][f"{side}_d"] = stat(m, "d_net", "d_ctl") if "d_net" in m else {"n": 0}
        res["extra"][f"{side}_a"] = stat(tr[(tr["var"] == "a") & (tr.side == side)])
        res["extra"][f"{side}_noRT"] = stat(tr[(tr["var"] == "noRT") & (tr.side == side)])
    json.dump(res, open(os.path.join(HERE, "results", "oos_summary.json"), "w"), ensure_ascii=False, indent=1, default=float)
    report(res)


def report(res):
    pct, ci = S.pct, S.ci
    dd = res["data"]
    L = ["# 第六版樣本外回測報告：2006～2015 年的股票（B186，程式產生）", "",
         "規則完全凍結在第六版（run_sig6.py），只換資料：2006～2015 年（第一～六版都沒用過）。見 PLAN-sig.md「第六版樣本外」。",
         f"股票 {dd['stocks']} 檔（現在還在交易的上市櫃普通股，Yahoo 還原權息日 K；這段期間下市的抓不到），平均每天股票池 {dd['avg_pool']:.0f} 檔；扣來回 0.585%。",
         "做多：漲一段 → 第一次回檔 0.3～0.9 倍 → 反彈（不過前高）→ 第二次回檔不破第一個低點 → 出多方訊號、隔天最低不破訊號那天最低＝確認 → 再隔天開盤買（要在比大盤稍強清單上）；"
         "反彈出一段後出空方訊號、隔天確認 → 再隔天開盤賣。做空完全反過來（稍弱清單）。對照＝同一天、同波動組隨便一檔、同樣出場規則，每筆配 5 筆。", "",
         "## 主要檢定（2 個一起 BH）", "",
         "| 代號 | 做法 | 筆數 | 賺錢的比例 | 每筆平均（扣成本） | 不扣成本 | 隨便進場 | 差（95% 區間） | 前／後半的差（2006–10／2011–15） | 抱幾天（中位數／平均） | q | 判定 |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    nm = {"O1": "稍強做多", "O2": "稍弱做空"}
    for k, t in res["tests"].items():
        if not t.get("n"):
            L.append(f"| {k} | {nm[k]} | 0 |" + " |" * 9)
            continue
        L.append(f"| {k} | {nm[k]} | {t['n']} | {t['win']:.0%} | {pct(t['avg'], 3)} | {pct(t['gross'], 3)} | {pct(t['ctl'], 3)} | {ci(t['boot'])} "
                 f"| {pct(t['d_h1'])}／{pct(t['d_h2'])} | {t['hold_med']:.0f}／{t['hold_mean']:.1f} 天 | {'' if t['q'] is None else format(t['q'], '.3f')} | {t['verdict']} |")
    L += ["", "## 非主要（只當線索）", "", "| 做法 | 筆數 | 賺錢的比例 | 每筆平均（扣成本） | 對照 | 差（95% 區間） | 前／後半的差 |", "|---|---|---|---|---|---|---|"]
    vn = {"dur": "對照改成隨便進場抱一樣多天", "c": "出場訊號不用隔天確認", "d": "加停損：收盤破第一個低點", "a": "隔天確認改嚴（收盤過訊號那天最高）",
          "noRT": "不要二次確認（第一次回檔就進）"}
    for side, sn in (("strong", "稍強做多"), ("weak", "稍弱做空")):
        for v in ("dur", "c", "d", "a", "noRT"):
            t = res["extra"].get(f"{side}_{v}") or {}
            if not t.get("n"):
                continue
            L.append(f"| {sn}・{vn[v]} | {t['n']} | {t['win']:.0%} | {pct(t['avg'], 3)} | {pct(t['ctl'], 3)} | {ci(t['boot'])} | {pct(t['d_h1'])}／{pct(t['d_h2'])} |")
    for k, t in res["tests"].items():
        if t.get("by_year"):
            L += ["", f"### {nm[k]}每年", "", "| 年 | 筆數 | 每筆（扣成本） | 差（真 − 隨便進場） |", "|---|---|---|---|"]
            L += [f"| {y} | {v['n']} | {pct(v['avg'], 3)} | {pct(v['diff'], 3)} |" for y, v in t["by_year"].items()]
    open(os.path.join(HERE, "REPORT-oos.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "data", "old"))
