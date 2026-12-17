"""B199 回測資料（GitHub Actions 抓）：加權指數 15 分 K／60 分 K（證交所每 5 秒指數，2023-10 起），同 research/b94/fetch15.py，存到 research/b199/data/"""
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.argv = [os.path.join(HERE, "..", "b94", "fetch15.py")]
g = runpy.run_path(sys.argv[0], run_name="b199")                # 先載入函式（不跑 __main__）
g["OUT"] = os.path.join(HERE, "data")
src = open(sys.argv[0], encoding="utf-8").read().split('if __name__ == "__main__":', 1)[1]
exec(compile("\n".join(line[4:] if line.startswith("    ") else line for line in src.splitlines()), "fetch15_main", "exec"), g)
