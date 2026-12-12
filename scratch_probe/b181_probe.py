"""暫時檢查（B179～B181 部署後）：正式站首頁、上課筆記是不是新版"""
import httpx
B = "https://qiangni-tactics.fly.dev"
out = []
for u, keys in (("/", ["ap-tabbar", "function renderNav", "notes.js?v=20261212b180", "mc-tg"]), ("/notes/static/notes.js?v=20261212b180", ["_notesRowsHtml", "nt-row"])):
    try:
        r = httpx.get(B + u, timeout=60, follow_redirects=True)
        out.append(f"{u} {r.status_code} len={len(r.text)} " + " ".join(f"{k}={k in r.text}" for k in keys))
    except Exception as e:  # noqa: BLE001
        out.append(f"{u} err {e}")
open("scratch_probe/b181_out.txt", "w").write("\n".join(out))
print("\n".join(out))
