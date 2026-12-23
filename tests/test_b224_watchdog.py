"""B224 凍住自動重開：event loop 卡死要留下紀錄並結束；正常跑不能被砍"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = """
import asyncio, sys, time
sys.path.insert(0, {root!r})
import watchdog as W
from pathlib import Path
async def main():
    t = asyncio.create_task(W.beat(Path({path!r}), every=.1, limit=.8))
    await asyncio.sleep(1.5)
    print("alive", flush=True)
    if {freeze}:
        time.sleep(10)
    t.cancel()
asyncio.run(main())
"""


def _run(tmp_path, freeze):
    p = tmp_path / "freeze_trace.txt"
    return p, subprocess.run([sys.executable, "-c", RUN.format(root=str(ROOT), path=str(p), freeze=freeze)], capture_output=True, text=True, timeout=30)


def test_freeze_dumps_and_exits(tmp_path):
    import watchdog as W
    p, r = _run(tmp_path, True)
    assert "alive" in r.stdout and r.returncode == 1
    assert "Timeout" in p.read_text() and W.last_trace(p)
    p, r = _run(tmp_path, False)                                      # 下次開機：上次的紀錄另外留著
    assert r.returncode == 0 and "Timeout" in (tmp_path / "freeze_trace_last.txt").read_text() and W.last_trace(p) is None


def test_normal_run_is_not_killed(tmp_path):
    p, r = _run(tmp_path, False)
    assert r.returncode == 0 and p.read_text() == ""
