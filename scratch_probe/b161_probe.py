"""暫時檢查：正式站 /api/wave/brief"""
import httpx
r = httpx.get("https://qiangni-tactics.fly.dev/api/wave/brief?sym=TX&tf=1d", timeout=120)
open("scratch_probe/brief.txt", "w").write(f"{r.status_code}\n{r.text[:1500]}")
