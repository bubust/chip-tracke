"""B184 Kronos 台指期回測資料（在 GitHub Actions 抓）：台指期近月連續日 K 2017 起
（FinMind TaiwanFuturesDaily TX；夜盤＋日盤合成一根，跟網站、research/b94 同一套）→ research/kronos/data/tx_d.csv"""
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("b94fetch", os.path.join(HERE, "..", "b94", "fetch.py"))
F94 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F94)                     # 沿用 B94 的 finmind_tx()（有 __main__ 保護，不會順便抓加權）

if __name__ == "__main__":
    os.makedirs(os.path.join(HERE, "data"), exist_ok=True)
    tx = F94.finmind_tx()
    tx.to_csv(os.path.join(HERE, "data", "tx_d.csv"), index=False)
    print("tx_d", len(tx), tx.date.iloc[0], tx.date.iloc[-1])
