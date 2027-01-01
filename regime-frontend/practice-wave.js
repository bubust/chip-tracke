/* B291 跑圖練習的數浪（純函式）：wave/engine.py 的轉折和數法、wave/wave3.py 的「1、2 浪只看，3 才做」搬到瀏覽器算。
   改 Python 那邊要一起改這裡；tests/test_b291_practice_wave.py 用 node 跑、逐點對答案。只用收完的 K 棒，規則見 PLAN-B291.md */
(function (root, make) { if (typeof module === 'object' && module.exports) module.exports = make(require('./practice-core.js')); else root.PW = make(root.PX); })(typeof self !== 'undefined' ? self : this, function (PX) {
  'use strict';
  const { max, min, abs, log, round } = Math, r2 = (x, n) => Number(x.toFixed(n == null ? 2 : n));
  // 門檻：5 分用 15 分的設定、日 K 用力道分析的（跟網站 wave3.at 一樣）；數字來自 wave/stats.json 和 wave/force.py
  const CFG = { 5: [2, .003], 15: [2, .003], 30: [2, .004], 60: [2, .005], D: [1.5, .025] }, TFS = [5, 15, 30, 60, 'D'];
  const STRONG = 1.1, SHALLOW = .5, PAD = 10, LO = 50, HI = 1000, FIRST = 200;
  const G = { r2: [.5, .618], r3: [1.618, 2.618], r4: [.236, .382], r5: [.618, 1, 1.618], rBz: [.5, .618], rBf: [1], rX: [.5, .618], rYW: [.618, 1, 1.618], rTri: [.618, .786], rTriX: [1.272, 1.618], rDia: [.66, .81] };
  const PEN0 = .35, FMIN = .9, FMAX = 1.38, XMAX = 1, CSHORT = .1, YWMAX = 1.618, LEGMAX = 2.618;
  const PRIOR = { impulse: 0, correction: 0, combo: .08, triangle: .08, diagonal: .08 }, HARD = ['combo', 'triangle', 'diagonal'];

  /* ── 轉折 ── */
  // 門檻＝max(下限, m × 近 60 根「14 根平均波幅 ÷ 收盤」的中位數)。這裡的波幅是簡單平均，跟指標 ATR（Wilder）不同
  function theta(b, m, floor) {
    const n = b.length, a = [], out = new Array(n);
    let s = 0;
    const tr = i => { const x = b[i], pc = i ? b[i - 1].close : x.close; return max(x.high - x.low, abs(x.high - pc), abs(x.low - pc)); };
    for (let t = 0; t < n; t++) {
      s += tr(t); if (t >= 14) s -= tr(t - 14);
      if (t >= 13) a.push(s / 14 / b[t].close);
      const w = a.slice(max(0, a.length - min(60, t - 12))).sort((x, y) => x - y), k = w.length;
      out[t] = k ? max(floor, m * (k % 2 ? w[k >> 1] : (w[k / 2 - 1] + w[k / 2]) / 2)) : floor;
    }
    return out;
  }
  // 轉折 [{i, p, t: 'H'|'L', ci}]，ci＝第幾根收完才確認。每一步只用到那一根以前的資料
  function zigzag(b, th) {
    const P = [], n = b.length, far = (a, z, up) => { let j = a; for (let k = a + 1; k <= z; k++) if (up ? b[k].high > b[j].high : b[k].low < b[j].low) j = k; return j; };
    let d = 0, hi = 0, lo = 0;
    const top = t => { P.push({ i: hi, p: b[hi].high, t: 'H', ci: t }); lo = far(hi + 1, t, false); d = -1; }, bot = t => { P.push({ i: lo, p: b[lo].low, t: 'L', ci: t }); hi = far(lo + 1, t, true); d = 1; };
    for (let t = 1; t < n; t++) {
      const x = b[t];
      if (!d) {
        if (x.high > b[hi].high) hi = t;
        if (x.low < b[lo].low) lo = t;
        const up = lo < t && x.high >= b[lo].low * (1 + th[t]), dn = hi < t && x.low <= b[hi].high * (1 - th[t]);
        if (up && (!dn || lo < hi)) bot(t); else if (dn) top(t);
      } else if (d > 0) { if (x.high > b[hi].high) hi = t; else if (x.low <= b[hi].high * (1 - th[t])) top(t); }
      else if (x.low < b[lo].low) lo = t; else if (x.high >= b[lo].low * (1 + th[t])) bot(t);
    }
    return P;
  }
  // 第 t 根收完看得到的：確認過的轉折＋之後到現在的最高（低）點（還沒確認，ci＝null）
  function stateAt(piv, b, t) {
    let n = piv.length;
    while (n && piv[n - 1].ci > t) n--;
    const conf = piv.slice(0, n), z = conf[n - 1];
    if (!z || z.i >= t) return [conf, null];
    const up = z.t === 'L';
    let j = z.i + 1;
    for (let k = j + 1; k <= t; k++) if (up ? b[k].high > b[j].high : b[k].low < b[j].low) j = k;
    return [conf, { i: j, p: up ? b[j].high : b[j].low, t: up ? 'H' : 'L', ci: null }];
  }

  /* ── 完整數法：x＝方向 × 價格，推動方向一律往上；不合規則回 null ── */
  const pen = (r, g) => !(r > 0) || !isFinite(r) ? 1 : min(...g.map(v => abs(log(r / v))));
  const rB = (r, p, k) => { p[k] = pen(r, r >= FMIN ? G.rBf : G.rBz); };
  const LAB = { impulse: ['0', '1', '2', '3', '4', '5', 'A', 'B', 'C'], correction: ['0', 'A', 'B', 'C'], combo: ['0', 'Wa', 'Wb', 'W', 'X', 'Ya', 'Yb', 'Y', 'X2', 'Za', 'Zb', 'Z'], triangle: ['0', 'A', 'B', 'C', 'D', 'E'], diagonal: ['0', '1', '2', '3', '4', '5'] };
  const DISP = { Wa: 'a', Wb: 'b', Ya: 'a', Yb: 'b', Za: 'a', Zb: 'b', X2: 'X' };
  function impulse(x) {
    const k = x.length - 1, L = x.map((v, i) => i ? abs(v - x[i - 1]) : 0), p = {}, o = { p };
    for (let i = 1; i < k; i++) if (!L[i]) return null;
    if (k >= 2 && !(x[2] > x[0])) return null;                              // 第 2 浪破起點
    if (k >= 4 && !(x[3] > x[1] && x[4] > x[1])) return null;               // 第 3 浪沒過第 1 浪、第 4 浪碰到第 1 浪
    if (k >= 5 && L[3] < L[1] && L[5] > L[3]) return null;                  // 第 3 浪最短
    if (k >= 3) p.r2 = pen(L[2] / L[1], G.r2);
    if (k >= 4) p.r3 = pen(L[3] / L[1], G.r3);
    if (k >= 5) p.r4 = pen(L[4] / L[3], G.r4);
    if (k >= 6) p.r5 = pen(L[5] / L[1], G.r5);
    if (k >= 7) { const r = L[6] > 0 ? L[7] / L[6] : 99; if (r > FMAX) return null; o.ck = r >= FMIN ? 'flat' : 'zigzag'; if (k >= 8) rB(r, p, 'rB'); }
    return o;
  }
  function correction(x) {
    const k = x.length - 1, p = {}, o = { p };
    if (k >= 2) { const a = x[1] - x[0], r = a > 0 ? (x[1] - x[2]) / a : 99; if (r > FMAX) return null; o.ck = r >= FMIN ? 'flat' : 'zigzag'; if (k >= 3) rB(r, p, 'rB'); }
    return o;
  }
  function abc(x, i, k, p, key) {
    if (k < i + 2) return true;
    const a = x[i + 1] - x[i];
    if (a <= 0) return false;
    const r = (x[i + 1] - x[i + 2]) / a;
    if (r <= 0 || r > FMAX) return false;
    if (k >= i + 3) rB(r, p, key);
    return !(k >= i + 4 && x[i + 3] < x[i + 1] - CSHORT * a);
  }
  const past = (x, pre) => pre != null && max(...x.slice(1)) > pre;         // 修正不能超過它修正的那段的起點
  function combo(x, pre) {
    const k = x.length - 1, p = {};
    if (k < 4 || past(x, pre) || !abc(x, 0, k, p, 'rB_W')) return null;
    const W = x[3] - x[0], X = x[3] - x[4];
    if (W <= 0 || X <= 0 || X / W > XMAX) return null;
    if (k >= 5) p.rX = pen(X / W, G.rX);
    if (!abc(x, 4, k, p, 'rB_Y')) return null;
    if (k >= 5 && max(...x.slice(5, min(k, 7) + 1)) - x[4] > YWMAX * W) return null;
    if (k >= 8) {
      const Y = x[7] - x[4], X2 = x[7] - x[8];
      if (Y <= 0) return null;
      p.rYW = pen(Y / W, G.rYW);
      if (X2 <= 0 || X2 / Y > XMAX) return null;
      if (k >= 9) p.rX2 = pen(X2 / Y, G.rX);
      if (!abc(x, 8, k, p, 'rB_Z') || (k >= 9 && max(...x.slice(9)) - x[8] > YWMAX * Y)) return null;
    }
    return { p, ck: k >= 8 ? 'wxyxz' : 'wxy' };
  }
  const tooLong = (L, k) => { for (let j = 3; j <= k; j++) if (L[j] > LEGMAX * L[j - 2]) return true; return false; };
  function triangle(x, pre) {
    const k = x.length - 1, L = x.map((v, i) => i ? abs(v - x[i - 1]) : 0), p = {};
    if (k < 4 || past(x, pre) || !L[1] || !L[2] || !L[3]) return null;
    const con = L[3] < L[1], g = con ? G.rTri : G.rTriX;
    if (con) { if (L[2] / L[1] > FMAX || x[3] > x[1] || x[4] < x[2] || L[4] >= L[2] || (k >= 5 && (L[5] >= L[3] || x[5] > x[3]))) return null; }
    else if (x[3] <= x[1] || L[2] > LEGMAX * L[1] || (k >= 5 && x[4] >= x[2]) || tooLong(L, k)) return null;
    p.rC = pen(L[3] / L[1], g);
    if (k >= 5) p.rD = pen(L[4] / L[2], g);
    return { p, ck: con ? 'contracting' : 'expanding' };
  }
  function diagonal(x) {
    const k = x.length - 1, L = x.map((v, i) => i ? abs(v - x[i - 1]) : 0);
    if (k < 4 || !L[1] || !L[2] || !L[3] || !(x[2] > x[0] && x[3] > x[1]) || !(x[4] < x[1] && x[4] > x[2])) return null;
    const p = { r2: pen(L[2] / L[1], G.rDia) }, con = L[3] < L[1];
    if (con ? L[4] >= L[2] || (k >= 5 && L[5] >= L[3]) : (k >= 5 && L[4] <= L[2]) || tooLong(L, k)) return null;
    if (k >= 5) p.r4 = pen(L[4] / L[3], G.rDia);
    return { p, ck: con ? 'contracting' : 'expanding' };
  }
  const FN = { impulse, correction, combo, triangle, diagonal };

  // 作廢價、在哪一邊（x 空間）、可能走到哪 [[說明, x, 'end' 這一浪｜'next' 下一浪]]
  function invalid(kind, x, cur, ck) {
    const T = [], add = (rs, f, name, kd) => rs.forEach(r => { const v = f(r); if (v != null) T.push([name(r), v, kd || 'end']); });
    if (kind === 'impulse') {
      const a = x[1] - x[0];
      if (cur === '1') return [x[0], 'below', T];
      if (cur === '2') { add([.5, .618], r => x[1] - r * a, r => `第 2 浪回 ${r}`); return [x[0], 'below', T]; }
      if (cur === '3') { add([1, 1.618, 2.618], r => x[2] + r * a > x[3] ? x[2] + r * a : null, r => `第 3 浪 ${r} 倍第 1 浪`); return [x[2], 'below', T]; }
      const c = x[3] - x[2];
      if (cur === '4') { add([.236, .382, .5], r => x[3] - r * c > x[1] ? x[3] - r * c : null, r => `第 4 浪回 ${r}`); add([.618, 1], r => x[4] + r * a, r => `第 5 浪 ${r} 倍第 1 浪`, 'next'); return [x[1], 'below', T]; }
      if (cur === '5') {
        const cap = c < a ? x[4] + c : null;
        add([.618, 1, 1.618], r => { const v = x[4] + r * a; return v > x[5] && (cap == null || v <= cap) ? v : null; }, r => `第 5 浪 ${r} 倍第 1 浪`);
        if (cap != null) T.push(['第 5 浪上限（第 3 浪不能最短）', cap, 'end']);
        return [x[4], 'below', T];
      }
      const A = x[5] - x[6];
      if (cur === 'A') { add([.382, .5, .618], r => x[5] - r * (x[5] - x[0]), r => `修正 1-5 浪的 ${r}`); T.push(['第 4 浪低點', x[4], 'end']); return [x[5], 'above', T]; }
      if (cur === 'B') { add([.5, .618, .786, 1], r => x[6] + r * A, r => `B 浪反彈 ${r}`); return [x[6] + FMAX * A, 'above', T]; }
      add([1, 1.618], r => x[7] - r * A, r => `C 浪 ${r} 倍 A 浪`); return [x[7], 'above', T];
    }
    if (kind === 'combo') {
      const W = x[3] - x[0], Y = x[7] - x[4], y = cur[0] === 'Y';
      if (cur === 'X') { add([.5, .618, .786], r => x[3] - r * W, r => `X 浪回 W 的 ${r}`); return [x[0], 'below', T]; }
      if (cur === 'X2') { add([.5, .618, .786], r => x[7] - r * Y, r => `第二個 X 回 Y 的 ${r}`); return [x[4], 'below', T]; }
      const s = y ? 4 : 8, a = x[s + 1] - x[s];
      add([1, 1.618], r => x[s] + r * (y ? W : Y), r => y ? `Y 浪 ${r} 倍 W 浪` : `Z 浪 ${r} 倍 Y 浪`, cur.length > 1 ? 'next' : 'end');
      if (cur[1] === 'a') return [x[s - 4], 'below', T];
      if (cur[1] === 'b') { if (y) for (const r of [.5, .618]) T.unshift([`Y 裡的 b 回 ${r}`, x[5] - r * a, 'end']); return [x[s + 1] - FMAX * a, 'below', T]; }
      return [x[s + 2], 'below', T];
    }
    if (kind === 'triangle') {
      const con = ck === 'contracting', L1 = x[1] - x[0], L2 = x[1] - x[2], L3 = x[3] - x[2];
      if (cur === 'D') { add(con ? [.618, .786] : [1.272, 1.618], r => x[3] - r * L2, r => `D 段 ${r} 倍 B 段`); return con ? [x[2], 'below', T] : [x[3], 'above', T]; }
      add(con ? [.618, .786] : [1.272], r => x[4] + r * L3, r => `E 段 ${r} 倍 C 段`);
      T.push(['三角形走完往原方向突破（≈ 最寬的 A 段）', x[4] + (con ? .618 : 1.272) * L3 - L1, 'next']);
      return con ? [min(x[3], x[4] + L3), 'above', T] : [x[4], 'below', T];
    }
    if (kind === 'diagonal') {
      const con = ck === 'contracting', L3 = x[3] - x[2];
      if (cur === '4') { add([.66, .81], r => x[3] - r * L3 > x[2] ? x[3] - r * L3 : null, r => `楔形第 4 浪回 ${r}`); return [x[2], 'below', T]; }
      if (con) T.push(['楔形第 5 浪 0.618 倍第 3 浪', x[4] + .618 * L3, 'end'], ['第 5 浪上限（要比第 3 浪短）', x[4] + L3, 'end']); else T.push(['擴散楔形第 5 浪 ≥ 第 3 浪', x[4] + L3, 'end']);
      T.push(['楔形走完常急速回到起點', x[0], 'next']);
      return [x[4], 'below', T];
    }
    const a = x[1] - x[0];
    if (cur === 'A') return [x[0], 'below', T];
    if (cur === 'B') { add([.5, .618, .786, 1], r => x[1] - r * a, r => `B 浪 ${r}`); return [x[1] - FMAX * a, 'below', T]; }
    add([1, 1.618], r => x[2] + r * a, r => `C 浪 ${r} 倍 A 浪`); return [x[2], 'below', T];
  }

  // pts＝確認過的轉折＋最後一個進行中的點 → 所有合規則的數法，分數低的在前
  function count(pts) {
    const n = pts.length, out = [];
    for (let s = max(0, n - 12); s < n - 1; s++) {
      const q = pts.slice(s), m = q.length - 1, d = q[0].t === 'L' ? 1 : -1, x = q.map(v => d * v.p);
      let pre = null;
      if (s) { let j = s - 1; pre = d * pts[j].p; while (j >= 2 && d * pts[j - 2].p > pre) { j -= 2; pre = d * pts[j].p; } }
      for (const kind of Object.keys(FN)) {
        const L = LAB[kind];
        if (m > L.length - 1) continue;
        const r = FN[kind](x, pre);
        if (!r) continue;
        const v = Object.values(r.p), fit = (v.reduce((a, b) => a + b, 0) + PEN0) / (v.length + 1), [iv, sd, T] = invalid(kind, x, L[m], r.ck);
        out.push({
          kind, d, cur: L[m], ck: r.ck || null, score: r2(fit + PRIOR[kind] + (r.ck === 'expanding' ? .09 : 0), 4), fit: r2(fit, 4),
          pts: q.map((z, j) => ({ i: z.i, p: z.p, t: z.t, lab: L[j], disp: DISP[L[j]] || L[j], tent: z.ci == null })),
          inv: iv == null ? null : r2(d * iv), side: d > 0 ? sd : { below: 'above', above: 'below' }[sd], tg: T.map(([a, b, c]) => [a, r2(d * b), c]),
        });
      }
    }
    return out.sort((a, b) => a.score - b.score || b.pts.length - a.pts.length);
  }
  // 主要數法、另一種數法
  function best(C) {
    if (!C.length) return [null, null];
    const p = C[0], hard = c => HARD.includes(c.kind);
    let a = C.slice(1).find(c => c.kind !== p.kind || c.cur !== p.cur || c.d !== p.d) || null;
    if (!hard(p) && !(a && hard(a))) for (const c of C) if (hard(c) && c.fit < p.score && (!a || !hard(a) || c.fit < a.fit || (c.fit === a.fit && c.pts.length > a.pts.length))) a = c;
    return [p, a];
  }

  /* ── 用戶的規則（wave3.read）：wave 1／2＝只看、3＝第 2 浪確認走完、0＝看不出來 ── */
  const grade = (a, b) => (a > STRONG ? 1 : 0) + (b < SHALLOW ? 1 : 0);
  function rule(b, conf, t, price) {
    const ps = conf.slice(-5), n = ps.length;
    if (n < 5) return null;
    const far = (p, side) => { let v = price ? price : null; for (let k = p.i + 1; k <= t; k++) { const z = side > 0 ? b[k].high : b[k].low; if (v == null || (side > 0 ? z > v : z < v)) v = z; } return v == null ? p.p : v; };
    let [o2, P, X, Y, Z] = ps, g = Z.t === 'L' ? 1 : -1;
    if (g * (o2.p - X.p) > 0 && g * (Z.p - X.p) > 0) {
      const l0 = abs(P.p - X.p), l1 = abs(Y.p - X.p), l2 = abs(Y.p - Z.p);
      if (min(l0, l1, l2) > 0) return { wave: 3, g, X, Y, Z, r1: l1 / l0, r2: l2 / l1, force: grade(l1 / l0, l2 / l1), ref: Z.p, broken: g * (far(Z, -g) - Z.p) <= 0, passed: g * (far(Z, g) - Y.p) > 0, full: Z.p + g * l1, age: t - Z.ci };
    }
    const start = (a, c) => { const q = c.t === 'L' ? 1 : -1; return q * (a.p - c.p) > 0 ? q : 0; };
    [o2, P, X, Y] = ps.slice(1);
    if ((g = start(o2, X))) {
      const low = far(Y, -g);
      if (g * (low - X.p) > 0) { const l0 = abs(P.p - X.p), l1 = abs(Y.p - X.p), a = l0 ? l1 / l0 : 0, c = l1 ? abs(Y.p - low) / l1 : 9; return { wave: 2, g, X, Y, r1: a, r2: c, force: grade(a, c), ref: X.p, broken: false }; }
    }
    [o2, P, X] = ps.slice(2);
    if ((g = start(o2, X))) { const l0 = abs(P.p - X.p), l1 = abs(far(X, g) - X.p); return { wave: 1, g, X, r1: l0 ? l1 / l0 : 0, r2: null, force: null, ref: X.p, broken: g * (far(X, -g) - X.p) <= 0 }; }
    return { wave: 0, g: 0, force: null, broken: false };
  }
  // 'go'＝條件符合、'late'＝力道強但晚了、'weak'＝是第 3 浪但力道不夠、'wait'＝只看
  const act = s => !s || s.wave !== 3 || s.broken ? 'wait' : s.force < 2 ? 'weak' : s.passed || s.age ? 'late' : 'go';
  const risk = (px, s) => min(max(s.g * (px - s.ref) + PAD, LO), HI);

  /* ── 一題 ── */
  // B＝5 分 K（可以比圖上多，前面多 off 根暖身）、rows＝日 K。每個週期先把轉折算好，看的時候只拿「那一刻已經確認」的
  function build(B, rows, k, off) {
    const W = { off: off || 0, B };
    for (const tf of TFS) {
      let bars, end = [];
      if (tf === 'D') {
        const last = {}; B.forEach((b, i) => { last[b.td] = i + 1; });
        const ds = PX.dates(B), z = ds[ds.length - 1];
        let e = 0;
        bars = [];
        for (const [d, o, h, l, c] of rows) { if (d > z) break; if (last[d]) e = last[d]; end.push(e); bars.push({ td: d, open: round(o * k), high: round(h * k), low: round(l * k), close: round(c * k) }); }
      } else {
        bars = PX.agg(B, B.length, tf);
        for (let i = 1; i <= B.length; i++) if (i === B.length || PX.keyOf(B[i], tf) !== PX.keyOf(B[i - 1], tf)) end.push(i);
      }
      const [m, f] = CFG[tf];
      W[tf] = { bars, end, piv: zigzag(bars, theta(bars, m, f)) };
    }
    return W;
  }
  // 走到第 n 根 5 分 K（圖上的算法，不含暖身）時，這個週期看得到的
  function look(W, tf, n) {
    const { bars, end, piv } = W[tf], N = n + W.off, price = W.B[N - 1].c;
    let a = 0, z = end.length;
    while (a < z) { const m = (a + z) >> 1; if (end[m] <= N) a = m + 1; else z = m; }
    const t = a - 1;
    if (t < 39) return null;
    const [conf, tent] = stateAt(piv, bars, t), [p, alt] = best(count(tent ? conf.concat(tent) : conf)), w3 = rule(bars, conf, t, price);
    const leg = tent ? (tent.t === 'H' ? 1 : -1) : conf.length ? (conf[conf.length - 1].t === 'L' ? 1 : -1) : 0;
    const dead = q => !!q && q.inv != null && (q.side === 'below' ? price < q.inv : price > q.inv);
    const v = { tf, t, price, leg, p, alt, w3, act: act(w3), dead: dead(p), bars, conf };
    v.st = v.act === 'wait' && w3 && w3.wave < 3 && p && p.kind === 'impulse' && p.cur === '3' ? 'old' : v.act;      // old＝圖上是第 3 浪，但起點沒有創新低（高），規則不算新的一組
    return v;
  }
  // 白話浪名。d＝這組數法第一段的方向
  function name(q) {
    if (!q) return '看不出來';
    const up = q.d > 0, c = q.cur, re = up ? '反彈' : '拉回', no = { W: '第一組', Y: '第二組', Z: '第三組' };
    if (q.kind === 'impulse') return c < '6' ? `${up ? '往上' : '往下'}的第 ${c} 浪${c === '2' || c === '4' ? '（正在回）' : ''}` : `${up ? '漲完' : '跌完'}五波，${up ? '拉回' : '反彈'}的 ${c} 浪`;
    if (q.kind === 'correction') return `${re}的 ${c} 浪`;
    if (q.kind === 'triangle') return `三角整理的 ${c} 段`;
    if (q.kind === 'diagonal') return `${up ? '往上' : '往下'}楔形的第 ${c} 浪`;
    return c[0] === 'X' ? `拖比較久的${re}，中間休息（X）` : `拖比較久的${re}，${no[c[0]]}的 ${(c[1] || 'c').toLowerCase()} 段`;
  }
  // 規則說是第 3 浪、完整數法叫別的名字：方向一樣，兩個名字都寫
  const third = v => !!v.w3 && v.w3.wave === 3 && !v.w3.broken, both = v => third(v) && !(v.p.kind === 'impulse' && v.p.cur === '3');
  const title = v => {
    if (!v || !v.p) return '還看不出第幾浪';
    if (!both(v)) return name(v.p);
    const w = v.leg > 0 ? '上' : '下';
    return v.p.cur === 'C' ? `第 3 浪或 C 浪，兩種都往${w}` : `${name(v.p).replace('（正在回）', '')}，或往${w}的第 3 浪`;
  };
  // 作廢價 [[哪個數法（只有一個就空白）, 'below'|'above', 價位]]。兩個名字的作廢價不一樣的時候（例：往下第 2 浪／往上第 3 浪，連哪一邊都相反）兩個都要寫，不然做第 3 浪的人會看反
  function voids(v) {
    const q = v.p, one = q.inv == null ? [] : [['', q.side, q.inv]];
    if (!both(v) || (q.inv != null && abs(q.inv - v.w3.ref) < .01)) return one;
    const w = /^[1-5]$/.test(q.cur) ? `第 ${q.cur} 浪` : /^[ABC]$/.test(q.cur) ? `${q.cur} 浪` : '整理';
    return [...one.map(x => [w, x[1], x[2]]), ['第 3 浪', v.leg > 0 ? 'below' : 'above', v.w3.ref]];
  }
  // 停損放在波浪作廢的地方；那個方向沒有 → null
  function stop(v, side) {
    if (!v) return null;
    const s = v.w3;
    if (s && s.wave === 3 && !s.broken && s.g === side) return round(v.price - side * risk(v.price, s));
    const q = v.p;
    return q && q.inv != null && !v.dead && (q.side === 'below') === (side > 0) ? round(q.inv - side) : null;
  }
  // 下單當時的紀錄：n 第幾浪、d 1＝順著現在這一段、r 2＝第 3 浪條件符合／1＝是第 3 浪但不夠強或晚了／0＝其他
  const tag = (v, side) => v && v.p ? { n: v.p.cur, d: v.leg === side ? 1 : -1, r: third(v) && v.w3.g === side ? (v.act === 'go' ? 2 : 1) : 0 } : undefined;

  return { CFG, TFS, STRONG, SHALLOW, PAD, LO, HI, FIRST, theta, zigzag, stateAt, count, best, rule, act, risk, build, look, name, both, title, voids, stop, tag };
});
