"""B286 看盤圖的回測存檔（regime-frontend/watch_bt/）有五盤的價位跟當時的近月台指期不同，改成跟跑圖練習（practice_bars/）一樣。
原因：當初一盤只用「期交所那盤的開盤價」換算，結算前一晚期交所那列是下個月份（2026-12-15 晚上、12-16 白天），另外三盤是開盤價差幾點。
K 棒直接換掉，進場、停利、停損、出場、賺賠點數照同一個比例換；第幾根進出、賺賠的比例都不變，所以 index.json（成績）不用動。
python research/b286/fix86.py → 印出改了什麼；再跑一次什麼都不會改"""
import json
import os

FR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "regime-frontend")


def bars(s):
    x, out = s[2], []
    for i in range(0, len(s[3]), 4):
        o = x + s[3][i]
        x = o + s[3][i + 3]
        out += [o, max(o, x) + s[3][i + 1], min(o, x) - s[3][i + 2], x]
    return out


for fn in sorted(os.listdir(os.path.join(FR, "watch_bt"))):
    if fn == "index.json":
        continue
    p = os.path.join(FR, "watch_bt", fn)
    w = json.load(open(p, encoding="utf-8"))
    q = {(d, s[0]): s for d, e in json.load(open(os.path.join(FR, "practice_bars", fn), encoding="utf-8")).items() for s in e["s"]}
    hit = 0
    for d, e in w.items():
        for i, s in enumerate(e["s"]):
            n = q.get((d, s[0]))
            if n is None or n == s:
                continue
            a, b = bars(s), bars(n)
            assert s[1] == n[1] and len(a) == len(b), (d, s[0])
            k = sum(b) / sum(a)
            assert max(abs(x * k - y) for x, y in zip(a, b)) < 1.6, (d, s[0])          # 真的只差一個倍數
            e["s"][i] = n
            for t in e["t"]:
                if t[1] == s[0]:
                    was = t[4:7] + [t[8], t[10]]
                    for j in (4, 5, 6, 8, 10):
                        if t[j] is not None:
                            t[j] = round(t[j] * k)
                    print("  ", d, "晚上" if s[0] else "白天", t[0], was, "→", t[4:7] + [t[8], t[10]])
            hit += 1
            print(d, "晚上" if s[0] else "白天", f"乘 {k:.5f}：開 {a[0]} → {b[0]}、低 {min(a)} → {min(b)}")
    if hit:
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump(w, f, ensure_ascii=False, separators=(",", ":"))
