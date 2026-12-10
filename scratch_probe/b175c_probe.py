"""暫時檢查（B175 夜盤修正後）：正式站指數列、大盤解析報價來源"""
import time
import httpx
time.sleep(20)
i = httpx.get("https://qiangni-tactics.fly.dev/api/indices", timeout=60).json()
out = [f"{k}: {i.get(k)}" for k in ("taiex", "otc", "tx", "tf", "te")]
q = httpx.get("https://qiangni-tactics.fly.dev/api/wave/quote", params={"sym": "TX"}, timeout=60).json()
out.append(f"大盤解析即時價：{q}")
open("scratch_probe/b175c_out.txt", "w").write("\n".join(out))
print("\n".join(out))
