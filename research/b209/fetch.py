"""B209／B210 回測資料（GitHub Actions 抓；雲端 session 連不到 Yahoo、正式站）
- research/force/data/twii_d.csv：加權日 K 2000 起（Yahoo，同 research/force/fetch.py 的 twii()）
- research/b204/data/pre_day.json、daily_pre.json：正式站盤前試撮全部天數＋Yahoo 日 K（research/b204/fetch_pre.py）"""
import os
import runpy
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "research", "force"))
sys.path.insert(0, os.path.join(ROOT, "research", "b94"))
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location("force_fetch", os.path.join(ROOT, "research", "force", "fetch.py"))
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)
os.makedirs(F.OUT, exist_ok=True)
d = F.twii()
d.to_csv(os.path.join(F.OUT, "twii_d.csv"), index=False)
print("twii", len(d), d.date.iloc[0], d.date.iloc[-1], flush=True)
runpy.run_path(os.path.join(ROOT, "research", "b204", "fetch_pre.py"), run_name="__main__")
