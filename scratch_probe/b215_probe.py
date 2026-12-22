import httpx
B = "https://qiangni-tactics.fly.dev"
with httpx.Client(timeout=120) as c:
    for s in ("TX", "TWII"):
        r = c.get(f"{B}/api/wave/snapshot?sym={s}")
        open(f"scratch_probe/snap_{s}.json", "w").write(r.text)
