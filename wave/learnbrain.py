"""B261 學習程式的「腦袋」：從考題庫學、決定要不要做。純函式，只用 numpy；研究（research/b261）和網站用同一份。
T＝考題庫：X 特徵、R 結果（扣成本，[列, 多空, 出場]）、sid 第幾個時段、day、night、k、A 一天份、cols 特徵名"""
from __future__ import annotations

import io

import numpy as np


def control(T: dict, last: int = 0) -> tuple:
    """同時段種類、同一根的平均勝率、平均報酬 → {(晚上, 根): (勝率[多空, 出場], 報酬[多空, 出場])}；last＝只看最近幾個交易日"""
    d = np.unique(T["day"])
    m = T["day"] >= d[max(0, len(d) - last)] if last else np.ones(len(T["day"]), bool)
    out = {}
    for n in (0, 1):
        for k in np.unique(T["k"][m & (T["night"] == n)]):
            r = T["R"][m & (T["night"] == n) & (T["k"] == k)]
            out[(n, int(k))] = ((r > 0).mean(0), r.mean(0))
    return out


class Line:
    """整體模型（直線）：每個特徵一個分數，加起來猜「比同時間隨便做多賺幾天份」；白天、晚上分開學，分數最高的 5% 才做。設定在練習段（2021-07～2023）挑好寫死：λ 3000、每週重學、舊資料不打折、停利 ¼／停損 ½ 天份"""
    name, every, lam, top = "整體直線", "W", 3000., .95

    def _z(self, X):
        return np.c_[np.clip(np.nan_to_num((np.asarray(X, np.float32) - self.mu) / self.sd), -4, 4), np.ones(len(X), np.float32)]

    def learn(self, T: dict):
        X = np.asarray(T["X"], np.float32)
        v = np.unique(T["day"] // 10000 * 1000 + T["night"].astype(int) * 500 + T["k"], return_inverse=True)[1]
        n = np.bincount(v)
        Y = T["R"][:, :, 0] / T["A"][:, None]
        Y = Y - np.column_stack([(np.bincount(v, Y[:, s]) / n)[v] for s in (0, 1)])         # 扣掉同一年、同時間隨便做的平均
        self.cols, self.mu, self.sd = T["cols"], np.nanmean(X, 0, dtype=np.float64).astype(np.float32), np.nanstd(X, 0, dtype=np.float64).astype(np.float32) + 1e-6
        Z = self._z(X)
        W, C = [], []
        for u in (0, 1):
            i = T["night"] == u
            w = np.linalg.solve((Z[i].T @ Z[i]).astype(float) + self.lam * np.eye(Z.shape[1]), (Z[i].T @ Y[i]).astype(float)).astype(np.float32)
            j = int(self.top * (i.sum() - 1))
            W.append(w)
            C.append(np.partition(Z[i] @ w, j, axis=0)[j])
        self.W, self.cut = np.stack(W), np.stack(C)                            # [白天／晚上, 特徵, 多空]、[白天／晚上, 多空]

    def scores(self, T: dict) -> np.ndarray:
        """分數減門檻（> 0 才做），[列, 多空]"""
        n = T["night"].astype(int)
        return np.einsum("ij,ijk->ik", self._z(T["X"]), self.W[n]) - self.cut[n]

    def act(self, T: dict) -> tuple:
        p = self.scores(T)
        return np.where(p.max(1) > 0, np.where(p[:, 0] >= p[:, 1], 1, -1), 0), np.zeros(len(p), int)

    STATE = ("mu", "sd", "W", "cut")

    def reasons(self, T: dict, side: int) -> list:
        """讓分數變高最多的三個特徵 → [(名稱, 比平常高幾個標準差)]"""
        z = self._z(T["X"])[0]
        c = z * self.W[int(T["night"][0]), :, 0 if side > 0 else 1]
        return [(str(self.cols[i]), float(z[i])) for i in np.argsort(-c[:-1])[:3] if c[i] > 0]

    def pull(self) -> np.ndarray:
        """[白天／晚上, 特徵]：這個特徵偏高時，把分數往做多（+）還是做空（−）推多少"""
        return (self.W[:, :-1, 0] - self.W[:, :-1, 1]).astype(float)


class Tree:
    """小樹加總：20 棵只切一刀的小樹接力，每一棵學前面剩下的誤差；同時猜多空 × 四種出場，挑最高的那一種。白天、晚上分開學，最高分在前 20% 才做，每月重學（研究員丙，設定在練習段挑好寫死）"""
    name, every, top, rounds, lr, nb, lam = "小樹接力", "M", .8, 20, .2, 12, 50.

    def _z(self, X):
        return np.clip(np.nan_to_num((X - self.mu) / self.sd), -4, 4)

    def learn(self, T: dict):
        X, E = T["X"], T["R"].shape[2]
        v = np.unique(T["day"] // 10000 * 1000 + T["night"].astype(int) * 500 + T["k"], return_inverse=True)[1]
        n = np.bincount(v).astype(float)
        R = T["R"].reshape(len(X), 2 * E)
        A = np.column_stack([(np.bincount(v, R[:, c]) / n)[v] for c in range(2 * E)]).astype(np.float32)
        Y = (R - A).astype(np.float64) / np.maximum(np.asarray(T["A"], float), 1e-6)[:, None]
        self.cols, self.mu, self.sd = T["cols"], np.nanmean(X, 0), np.nanstd(X, 0) + 1e-6
        Z = self._z(X)
        S, D, C = [], [], []
        for u in (0, 1):
            i = T["night"] == u
            s, d = self._fit(Z[i], Y[i])
            S.append(s)
            D.append(d)
            C.append(np.quantile(self._sum(s, d, Z[i]).max(1), self.top))
        self.S, self.D, self.cut = np.stack(S), np.stack(D), np.array(C)

    def _bins(self, d, Z):
        return np.column_stack([np.searchsorted(d[j], Z[:, j]).astype(np.int8) for j in range(Z.shape[1])])

    def _fit(self, Z, Y):
        nb, m = self.nb, Y.shape[1]
        D = np.stack([np.quantile(Z[:, j], np.linspace(0, 1, nb + 1)[1:-1]) for j in range(Z.shape[1])])
        B = self._bins(D, Z)
        nL = [np.cumsum(np.bincount(B[:, j], minlength=nb).astype(float))[:-1] for j in range(Z.shape[1])]
        F, out, N = np.zeros_like(Y), [], float(len(Z))
        for _ in range(self.rounds):
            r, best = Y - F, (-np.inf, None)
            tot = r.sum(0)
            for j in range(Z.shape[1]):
                a = np.cumsum(np.column_stack([np.bincount(B[:, j], r[:, c], nb) for c in range(m)]), 0)[:-1]
                g = (a ** 2 / (nL[j][:, None] + self.lam)).sum(1) + ((tot - a) ** 2 / ((N - nL[j])[:, None] + self.lam)).sum(1)
                q = int(np.argmax(g))
                if g[q] > best[0]:
                    best = g[q], (j, q + 1, a[q] / (nL[j][q] + self.lam) * self.lr, (tot - a[q]) / (N - nL[j][q] + self.lam) * self.lr)
            j, q, l, h = best[1]
            F += np.where((B[:, j] < q)[:, None], l, h)
            out.append(np.r_[j, q, l, h])
        return np.stack(out), D

    def _sum(self, S, D, Z):
        B, P = self._bins(D, Z), np.zeros((len(Z), (S.shape[1] - 2) // 2))
        m = P.shape[1]
        for s in S:
            P += np.where((B[:, int(s[0])] < s[1])[:, None], s[2:2 + m], s[2 + m:])
        return P

    def raw(self, T: dict) -> np.ndarray:
        """[列, 多空 × 出場] 的分數"""
        Z, n = self._z(np.asarray(T["X"])), T["night"].astype(int)
        P = np.zeros((len(Z), (self.S.shape[2] - 2) // 2))
        for u in (0, 1):
            if (n == u).any():
                P[n == u] = self._sum(self.S[u], self.D[u], Z[n == u])
        return P

    def scores(self, T: dict) -> np.ndarray:
        """分數減門檻（> 0 才做），[列, 多空]"""
        P = self.raw(T)
        E = P.shape[1] // 2
        return np.column_stack([P[:, :E].max(1), P[:, E:].max(1)]) - self.cut[T["night"].astype(int)][:, None]

    def act(self, T: dict) -> tuple:
        P = self.raw(T)
        E, j = P.shape[1] // 2, P.argmax(1)
        return np.where(P.max(1) > self.cut[T["night"].astype(int)], np.where(j < E, 1, -1), 0), j % E

    STATE = ("mu", "sd", "S", "D", "cut")

    def reasons(self, T: dict, side: int) -> list:
        """這一列讓分數變高最多的三個特徵"""
        u, P = int(T["night"][0]), self.raw(T)[0]
        z = self._z(np.asarray(T["X"]))[:1]
        B, m, c = self._bins(self.D[u], z)[0], len(P), {}
        j = int(P.argmax())
        for s in self.S[u]:
            f = int(s[0])
            c[f] = c.get(f, 0) + (s[2 + j] if B[f] < s[1] else s[2 + m + j]) - (s[2 + j] + s[2 + m + j]) / 2
        return [(str(self.cols[f]), float(z[0, f])) for f, v in sorted(c.items(), key=lambda x: -x[1])[:3] if v > 0]

    def pull(self) -> np.ndarray:
        """[白天／晚上, 特徵]：這個特徵偏高時，把分數往做多（+）還是做空（−）推多少"""
        m, out = (self.S.shape[2] - 2) // 2, np.zeros((2, len(self.cols)))
        for u in (0, 1):
            for s in self.S[u]:
                d = s[2 + m:] - s[2:2 + m]
                out[u, int(s[0])] += d[:m // 2].mean() - d[m // 2:].mean()
        return out


KINDS = {"line": Line, "tree": Tree}


class Brain:
    """一個上場的選手＝學習法＋對照表＋存檔"""
    def __init__(self, who: str):
        self.who, self.L, self.table, self.upto = who, KINDS[who](), {}, 0

    cols = property(lambda s: s.L.cols)

    def learn(self, T: dict):
        self.L.learn(T)
        self.table, self.upto = control(T, 250), int(T["day"][-1])
        return self

    def act(self, T: dict):
        return self.L.act(T)

    def usual(self, night: int, k: int, s: int, e: int) -> tuple:
        """進場前就知道的對照：最近一年同一個時間、同方向、同出場，每天都做 → (勝率, 平均報酬)"""
        w, a = self.table[(night, k)]
        return float(w[s, e]), float(a[s, e])

    def why(self, T: dict) -> str:
        return "、".join(f"{n}{'高' if z > 0 else '低'}" for n, z in self.reasons(T))

    def reasons(self, T: dict) -> list:
        """為什麼做這一筆 → [(特徵名, 比平常高幾個標準差)]"""
        return self.L.reasons(T, int(self.act(T)[0][0]))

    def dump(self) -> bytes:
        q = sorted(self.table)
        b = io.BytesIO()
        np.savez_compressed(b, cols=np.asarray(self.cols).astype(str), upto=self.upto, tk=np.array(q), tw=np.stack([self.table[k][0] for k in q]), ta=np.stack([self.table[k][1] for k in q]), **{"L_" + k: getattr(self.L, k) for k in self.L.STATE})
        return b.getvalue()

    def restore(self, blob: bytes):
        with np.load(io.BytesIO(blob), allow_pickle=False) as z:
            self.L.cols, self.upto = z["cols"], int(z["upto"])
            self.table = {tuple(int(v) for v in k): (w, a) for k, w, a in zip(z["tk"], z["tw"], z["ta"])}
            for k in self.L.STATE:
                v = z["L_" + k]
                setattr(self.L, k, v if v.ndim else v.item())
        return self
