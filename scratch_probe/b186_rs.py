"""暫時（B186）：用戶 12/14「你先執行策略一次」→ 在 Actions 跑「比大盤稍強／稍弱」一次（rs_scan 同一份函式），結果存 scratch_probe/b186_rs_out.md
- 股票清單：證交所／櫃買每日收盤表（收盤 ≥ 10、成交量 ≥ 500 張先篩）；日 K：Yahoo（今天盤中那根不要，跟加權一致用 12/11 收盤）"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pandas as pd

sys.path.insert(0, ".")
import rs_scan as RS  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0"}
TW = timezone(timedelta(hours=8))
TODAY = datetime.now(TW).strftime("%Y%m%d")
CUT_TODAY = datetime.now(TW).hour < 14


def num(x):
    try:
        return float(str(x).replace(",", "").strip())
    except Exception:          # noqa: BLE001
        return None


def universe():
    out = {}
    j = httpx.get("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL", timeout=60, verify=False).json()
    for r in j:
        sid, c, v = str(r.get("Code", "")).strip(), num(r.get("ClosingPrice")), num(r.get("TradeVolume"))
        if len(sid) == 4 and sid.isdigit() and c and v and c >= 10 and v >= 500_000:
            out[sid] = (str(r.get("Name", "")).strip(), "TW")
    j = httpx.get("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes", timeout=60, verify=False).json()
    keys = list(j[0].keys()) if j else []
    vk = next((k for k in ("TradingShares", "TradeVolume", "Volume") if k in keys), None)
    ck = next((k for k in ("Close", "ClosingPrice") if k in keys), None)
    print("tpex keys", keys[:12], vk, ck, flush=True)
    for r in j:
        sid, c, v = str(r.get("SecuritiesCompanyCode", "")).strip(), num(r.get(ck)), num(r.get(vk))
        if len(sid) == 4 and sid.isdigit() and c and v and c >= 10 and v >= 500_000:
            out[sid] = (str(r.get("CompanyName", "")).strip(), "TWO")
    return out


def yahoo(sym: str):
    for k in range(4):
        host = ("query1", "query2")[k % 2]
        try:
            r = httpx.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}", params={"range": "1y", "interval": "1d"}, headers=UA, timeout=30)
            if r.status_code == 429:
                time.sleep(3 + 3 * k)
                continue
            res = r.json()["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            off = int(res["meta"].get("gmtoffset") or 0)
            df = pd.DataFrame({"ts": res["timestamp"], "open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"], "volume": q["volume"]})
            df = df.dropna(subset=["open", "high", "low", "close"])
            df["date"] = pd.to_datetime(df.ts + off, unit="s").dt.strftime("%Y%m%d")
            df = df.drop_duplicates("date", keep="last")
            if CUT_TODAY:
                df = df[df.date < TODAY]
            df["volume"] = df["volume"].fillna(0) / 1000.0           # 股 → 張
            return df[["date", "open", "high", "low", "close", "volume"]].reset_index(drop=True)
        except Exception:      # noqa: BLE001
            time.sleep(1 + k)
    return None


def main():
    lines = []
    idx = yahoo("%5ETWII")
    idx = idx.rename(columns={"open": "o", "high": "h", "low": "l", "close": "c"})
    lines.append(f"加權日 K 到 {idx.date.iloc[-1]}（{len(idx)} 根）")
    RS.set_index(idx)
    uni = universe()
    lines.append(f"股票池：收盤 ≥ 10、成交量 ≥ 500 張 → {len(uni)} 檔")
    prices, names, fail = {}, {}, []

    def one(item):
        sid, (nm, sfx) = item
        df = yahoo(f"{sid}.{sfx}")
        if (df is None or len(df) < 60) and sfx == "TWO":
            df = yahoo(f"{sid}.TW")
        return sid, nm, df
    with ThreadPoolExecutor(6) as ex:
        for sid, nm, df in ex.map(one, list(uni.items())):
            if df is None or len(df) < 60:
                fail.append(sid)
            else:
                prices[sid], names[sid] = df, nm
    lines.append(f"抓到日 K {len(prices)} 檔、失敗 {len(fail)} 檔")
    legs = RS.index_legs(RS._index(), idx.date.iloc[-1].replace("-", ""))
    lines.append("加權最近 4 段：" + "；".join(f"{g['d_from'][4:6]}/{g['d_from'][6:]}→{g['d_to'][4:6]}/{g['d_to'][6:]} {'漲' if g['d'] > 0 else '跌'} {abs(g['pct']) * 100:.1f}%" for g in legs))
    for key, fn, title in (("S_RS_STRONG", RS.screen_rs_strong, "💪 比大盤稍強"), ("S_RS_WEAK", RS.screen_rs_weak, "🥀 比大盤稍弱")):
        res = fn(prices, names, {})
        lines += ["", f"## {title}：{len(res)} 檔", "",
                  "| 代號 | 股名 | 收盤 | 贏／輸幾段 | 每段平均 | 每段（它）| 等幅測距 |", "|---|---|---|---|---|---|---|"]
        for r in res:
            per = "／".join(x.split("它")[1].strip() if "它" in x else "" for x in r["legs_txt"].split("；"))
            nk = f"{r['neck_kind']} 頸 {r['neck']}→{r['t2']}（{r['neck_state']}）" if r.get("neck_kind") else "—"
            lines.append(f"| {r['stock_id']} | {r['name']} | {r['close']} | {r['beat']} | {r['excess']:+.1f}% | {per} | {nk} |")
    open("scratch_probe/b186_rs_out.md", "w").write("\n".join(lines) + "\n")
    print("\n".join(lines[:12]))


if __name__ == "__main__":
    main()
