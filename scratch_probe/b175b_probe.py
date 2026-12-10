"""暫時檢查（B175 部署後）：正式站指數列"""
import httpx
i = httpx.get("https://qiangni-tactics.fly.dev/api/indices", timeout=60).json()
out = [f"{k}: {i.get(k)}" for k in ("taiex", "otc", "tx", "tf", "te")]
open("scratch_probe/b175b_out.txt", "w").write("\n".join(out))
print("\n".join(out))
