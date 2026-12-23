"""暫時：網站反應時間；用完刪掉"""
import time
import httpx
U = "https://qiangni-tactics.fly.dev"
out = []
for k in range(3):
    for p in ("/healthz", "/theme.css", "/api/s5-live/status", "/api/sj/status", "/api/tape/status", "/api/wave/quote?sym=TX", "/api/wave/snapshot?sym=TX"):
        a = time.time()
        try:
            r = httpx.get(U + p, timeout=25)
            t = r.text
            out.append(f"{time.strftime('%H:%M:%S')} {p} {r.status_code} {time.time() - a:.1f}s {len(t)} {t[:700] if k == 2 and ('status' in p) or r.status_code >= 400 else ''}")
        except Exception as e:
            out.append(f"{time.strftime('%H:%M:%S')} {p} {type(e).__name__} {time.time() - a:.1f}s")
        print(out[-1], flush=True)
open("scratch_probe/b223c.txt", "w").write("\n".join(out))
