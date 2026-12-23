"""暫時：盯反應時間、記憶體（只讀）；用完刪掉"""
import time
import httpx
U = "https://qiangni-tactics.fly.dev"
out = []
end = time.time() + 60
while time.time() < end:
    for p in ("/healthz", "/api/system/health"):
        a = time.time()
        try:
            r = httpx.get(U + p, timeout=12)
            out.append(f"{time.strftime('%H:%M:%S')} {p} {r.status_code} {time.time() - a:.1f}s {r.text[:1500] if 'system' in p else ''}")
        except Exception as e:
            out.append(f"{time.strftime('%H:%M:%S')} {p} {type(e).__name__} {time.time() - a:.1f}s")
    time.sleep(5)
open("scratch_probe/b223c.txt", "w").write("\n".join(out))
