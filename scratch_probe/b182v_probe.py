"""暫時檢查（B182 部署後）：正式站首頁是不是新版（只看有沒有新的程式碼，不存清單內容）"""
import httpx
r = httpx.get("https://qiangni-tactics.fly.dev/", timeout=60, follow_redirects=True)
out = f"/ {r.status_code} wl-tg={'_wlToggle' in r.text} wl-more={'wl-more' in r.text} lv-flag={'lv-flag' in r.text}"
open("scratch_probe/b182v_out.txt", "w").write(out)
print(out)
