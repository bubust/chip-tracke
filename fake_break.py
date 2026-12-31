"""B285 假跌破、假突破（純函式；通知 fbd_live、選股 scanner.screen_sfbd、研究 research/b285 同一份）。用戶 12/31：「站上去掉下來叫做假突破，不是假跌破」。
- 假跌破：本來在 10 日線上 → 掉到線下 → 又站回（今天收紅）；假突破：本來在線下 → 站上 → 又掉回（今天收黑）。
- 「掉到線下」有兩種：最近 window 天內才收到線下（之前收在線上）；或昨天還在線上、今天盤中穿過 1% 以上。線下躺太久才站回的不算。"""
from __future__ import annotations

from typing import Optional

import numpy as np

POKE = 0.01


def detect(o, h, l, c, ma, side: int = 1, window: int = 4) -> Optional[dict]:
    """最後一根是不是假跌破（side=1）／假突破（side=-1）→ None 或 {i 跌破（站上）那根, days 幾天前（0＝今天盤中）, ext 那段最低（最高）}"""
    n = len(c)
    if n < 3 or not all(np.isfinite(x[-1]) for x in (o, h, l, c, ma)):
        return None
    X = lambda k: side * (c[k] - ma[k])                                    # noqa: E731  >0＝在「對的那邊」
    if not (X(n - 1) > 0 and side * (c[-1] - o[-1]) > 0) or not np.isfinite(ma[-2]):
        return None
    far = l if side > 0 else h
    if X(n - 2) >= 0:                                                      # 昨天還在原本那邊：看今天盤中有沒有穿過 1%
        return {"i": n - 1, "days": 0, "ext": float(far[-1])} if side * (far[-1] - ma[-1] * (1 - side * POKE)) <= 0 else None
    for k in range(1, max(1, int(window)) + 1):
        j = n - 1 - k                                                      # 昨天往回數第 k 天收在線的另一邊；再前一天要在原本那邊
        if j < 1 or not np.isfinite(ma[j - 1]):
            return None
        if X(j - 1) >= 0:
            seg = far[j:n]
            return {"i": j, "days": k, "ext": float(np.min(seg) if side > 0 else np.max(seg))}
    return None
