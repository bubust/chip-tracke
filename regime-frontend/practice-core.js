/* B285 跑圖練習的計算核心（純函式：合成 K 棒、成交、指標、成績）。規則寫死在 PLAN-B285.md；tests/test_b285_practice.py 用 node 跑、對答案 */
(function (root, make) { if (typeof module === 'object' && module.exports) module.exports = make(); else root.PX = make(); })(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const BASE = 38306, COST = 0.0002, MINSTOP = 20, NEED = 30, NEEDQ = 10, RND = 40;
  const { max, min, abs, round, floor, sqrt } = Math;

  /* ── 資料 ── */
  // {日期: {s: [[晚上?, 第一根時間, 第一根開盤, 差值]], v: [[量]]}} → 一根一根的 5 分 K（舊→新）；晚上算「下一個白天」那個交易日
  function unpack(days) {
    const S = [];
    for (const e of Object.values(days)) (e.s || []).forEach(([night, t0, o0, f], k) => {
      const v = (e.v || [])[k], b = [];
      let c = o0;
      for (let i = 0; i < f.length; i += 4) {
        const o = c + f[i], x = o + f[i + 3], vol = v ? v[i / 4] : null;
        b.push({ t: t0 + i / 4 * 300, s: t0, night: !!night, o, h: max(o, x) + f[i + 1], l: min(o, x) - f[i + 2], c: x, v: vol == null ? null : vol });
        c = x;
      }
      if (b.length) { b[b.length - 1].last = true; S.push(b); }
    });
    S.sort((a, b) => a[0].t - b[0].t);
    let td = null;
    for (let i = S.length - 1; i >= 0; i--) {
      if (!S[i][0].night) td = new Date((S[i][0].t + 28800) * 1e3).toISOString().slice(0, 10);
      for (const b of S[i]) b.td = td;
    }
    return [].concat(...S).filter(b => b.td);
  }
  const scale = (bars, k) => k === 1 ? bars : bars.map(b => ({ ...b, o: round(b.o * k), h: round(b.h * k), l: round(b.l * k), c: round(b.c * k) }));
  const dates = bars => { const a = []; for (const b of bars) if (a[a.length - 1] !== b.td) a.push(b.td); return a; };
  // 一題：從 d0 開始跑 n 個交易日。q = {start, end（不含）, days, dayOnly, hold, settle}
  function question(bars, d0, n, dayOnly, hold, settle) {
    const all = dates(bars), a = all.indexOf(d0), days = a < 0 ? [] : all.slice(a, a + n);
    if (days.length < n) return null;
    const start = bars.findIndex(b => b.td === d0 && (!dayOnly || !b.night));
    let end = bars.length;
    while (end && bars[end - 1].td !== days[n - 1]) end--;
    if (start < 1 || bars[end - 1].night) return null;
    return { start, end, days, dayOnly: !!dayOnly, hold: !!hold, settle: (settle || []).filter(d => days.includes(d)) };
  }
  // 可以當第 1 天的日子：前面要有 22 天暖身，跑的那 n 天不能碰到 skip
  const cut = (days, skip, d0, n) => { const i = days.indexOf(d0); return days.slice(i, i + n).some(d => skip.has(d)); };
  const pool = (days, skip, n) => days.filter((d, i) => i >= 22 && i + n <= days.length && !cut(days, skip, d, n));
  // 結算日＝第三個星期三，遇休市順延（跟 wave/bigday.py 一樣）
  function settles(days) {
    const out = [], seen = new Set();
    for (const d of days) {
      const [y, m] = d.split('-').map(Number), w = new Date(Date.UTC(y, m - 1, 1)).getUTCDay();
      const third = `${d.slice(0, 8)}${String(1 + (3 - w + 7) % 7 + 14).padStart(2, '0')}`;
      if (d >= third && !seen.has(d.slice(0, 7))) { seen.add(d.slice(0, 7)); if (d > third && !days.some(x => x < third)) continue; out.push(d); }
    }
    return out;
  }

  /* ── 合成 K 棒：只用走過的 5 分 K（bars[0..n-1]），最後一根是還沒走完的 ── */
  const keyOf = (b, tf) => tf === 'D' ? b.td : b.s + floor((b.t - b.s) / (tf * 60)) * tf * 60;
  function agg(bars, n, tf, from) {
    const out = [];
    let key = null, q = null;
    for (let i = from || 0; i < n; i++) {
      const b = bars[i], k = keyOf(b, tf);
      if (k !== key) {
        key = k;
        out.push(q = { timestamp: (tf === 'D' ? b.t : k) * 1e3, open: b.o, high: b.h, low: b.l, close: b.c, volume: b.v, td: b.td, s: b.s });
      } else {
        if (b.h > q.high) q.high = b.h;
        if (b.l < q.low) q.low = b.l;
        q.close = b.c;
        q.volume = q.volume == null || b.v == null ? null : q.volume + b.v;
      }
    }
    return out;
  }
  // 日 K：以前的日子用 rows（[日期, 開, 高, 低, 收, 量]）。每根的時間＝前一晚開盤，畫線切週期才對得上
  function daily(rows, bars, n, k) {
    const now = bars[n - 1].td, out = [];
    let from = n, pre = null;
    while (from && bars[from - 1].td === now) from--;                      // 今天這根用走過的 5 分 K 合，以前的用 rows
    for (const [d, o, h, l, c, v] of rows) {
      if (d >= now) break;
      out.push({ timestamp: Date.parse(pre ? pre + 'T15:00:00+08:00' : d + 'T00:00:00+08:00'), open: round(o * k), high: round(h * k), low: round(l * k), close: round(c * k), volume: v, td: d });
      pre = d;
    }
    return out.concat(agg(bars, n, 'D', from));
  }

  /* ── 下單與成交 ── */
  const fresh = q => ({ i: q.start, pos: null, ord: null, out: 0, trades: [] });
  const lastPx = (S, B) => B[S.i - 1].c;
  // 下一根是同一盤才能下單（收盤了要先走到下一盤）
  const canOrder = (S, B, q) => !S.pos && !S.ord && S.i < q.end && S.i > q.start && B[S.i].s === B[S.i - 1].s;
  // o = {side: 1／-1, stop: 價位（或 dist: 離進場幾點）, tp: 點數或 null, lots: 1／2, why, tf}
  function order(S, B, q, o) { if (!canOrder(S, B, q)) return false; S.ord = { ...o }; return true; }
  function flat(S, B, q, lots) { if (!S.pos || S.i >= q.end) return false; S.out = min(S.pos.left, lots || S.pos.left); return true; }
  function moveStop(S, B, px) {
    const p = S.pos;
    if (!p || p.side * (lastPx(S, B) - px) < 1) return false;
    if (p.side * (px - p.sl) < 0) p.loosen++;
    p.sl = round(px);
    return true;
  }
  function moveTp(S, B, px) {
    const p = S.pos;
    if (!p || p.done || p.side * (px - lastPx(S, B)) < 1) return false;
    p.tp = round(px);
    return true;
  }
  function exit(S, b, lots, px, kind, ev) {
    const p = S.pos;
    p.fills.push({ t: b.t, px, lots, kind });
    p.left -= lots;
    p.pts += lots * (p.side * (px - p.ep) - p.ep * COST);
    ev.push({ type: 'exit', t: b.t, px, lots, kind });
    if (p.left) return;
    S.trades.push({ side: p.side, lots: p.lots, et: p.et, ep: p.ep, sl0: p.sl0, tp0: p.tp0, fills: p.fills, pts: round(p.pts * 10) / 10,
      risk: abs(p.ep - p.sl0) * p.lots, mfe: p.mfe, mae: p.mae, loosen: p.loosen, why: p.why || '', tf: p.tf || 5, w: p.w });
    S.pos = null; S.out = 0;
  }
  // 停損「自動」最少要放多遠＝最近 14 根 5 分 K 平均波幅的 2 倍。B292 量過 8 個月：只看最近 3 根低點，26% 的單在進場那一根就被掃掉；這樣放剩 4%
  function room(B, i) { const a = ind.atr(agg(B, i, 5, max(0, i - 80)), 14); return max(MINSTOP, round(2 * a[a.length - 1])); }
  const stopKind = p => p.side * (p.sl - p.ep) > 0 ? 'trail' : p.sl === p.ep ? 'cost' : 'stop';
  // 走一根 5 分 K，回傳這一根發生的事
  function tick(S, B, q) {
    const b = B[S.i++], ev = [];
    if (S.ord && !S.pos) {
      const o = S.ord, d = o.side, ep = b.o, want = o.dist ? ep - d * o.dist : o.stop;
      const sl = d * (ep - want) < MINSTOP ? ep - d * MINSTOP : round(want);
      S.pos = { side: d, lots: o.lots, left: o.lots, et: b.t, ep, sl, sl0: sl, tp: o.tp ? ep + d * o.tp : null, tp0: o.tp || null, done: false, fills: [], pts: 0, mfe: 0, mae: 0, loosen: 0, why: o.why, tf: o.tf, w: o.w };
      S.ord = null;
      ev.push({ type: 'enter', t: b.t, px: ep, lots: o.lots, side: d });
    }
    let p = S.pos;
    if (p && S.out) {
      const part = S.out < p.left;
      exit(S, b, S.out, b.o, 'hand', ev);
      S.out = 0;
      if (part) { p.done = true; p.tp = null; if (p.side * (b.o - p.ep) > 0 && p.side * (p.ep - p.sl) > 0) p.sl = p.ep; }
    }
    p = S.pos;
    if (p) {
      const d = p.side;
      if (d > 0 ? b.l <= p.sl : b.h >= p.sl) {
        const px = d > 0 ? min(b.o, p.sl) : max(b.o, p.sl);
        p.mae = max(p.mae, d * (p.ep - px));
        exit(S, b, p.left, px, stopKind(p), ev);
      } else {
        p.mfe = max(p.mfe, d > 0 ? b.h - p.ep : p.ep - b.l);
        p.mae = max(p.mae, d > 0 ? p.ep - b.l : b.h - p.ep);
        if (p.tp != null && !p.done && (d > 0 ? b.h >= p.tp : b.l <= p.tp)) {
          p.done = true;
          exit(S, b, p.left > 1 ? 1 : p.left, d > 0 ? max(b.o, p.tp) : min(b.o, p.tp), 'tp', ev);
          if (S.pos) {
            p.tp = null;
            if (d * (p.ep - p.sl) > 0) p.sl = p.ep;
            if (d * (b.c - p.sl) <= 0) exit(S, b, p.left, p.sl, stopKind(p), ev);        // 收盤已經回到停損以外：一定是先到停利、再走回來
          }
        }
      }
    }
    if (S.pos && b.last && (!q.hold || S.i >= q.end || (!b.night && q.settle.includes(b.td)))) exit(S, b, S.pos.left, b.c, 'close', ev);
    return ev;
  }
  const over = (S, q) => S.i >= q.end;
  // 走到目前週期這一根走完；有單子出場就先停下來。只跑白天的話，晚上整段帶過
  function advance(S, B, q, tf) {
    const ev = [];
    while (!over(S, q)) {
      const b = B[S.i], e = tick(S, B, q);
      ev.push(...e);
      if (e.some(x => x.type === 'exit')) break;
      if (q.dayOnly && b.night) continue;
      if (over(S, q) || keyOf(B[S.i], tf) !== keyOf(b, tf)) break;
    }
    return ev;
  }
  // 走到這一盤收盤；已經在收盤就走到下一盤收盤前的第一根
  function toNext(S, B, q) {
    const ev = [];
    if (B[S.i - 1].last || S.i === q.start) return advance(S, B, q, 5);
    while (!over(S, q)) {
      const b = B[S.i], e = tick(S, B, q);
      ev.push(...e);
      if (b.last || e.some(x => x.type === 'exit')) break;
    }
    return ev;
  }
  function finish(S, B) { const ev = []; S.ord = null; if (S.pos) exit(S, B[S.i - 1], S.pos.left, lastPx(S, B), 'quit', ev); return ev; }
  const openPts = (S, B) => { const p = S.pos; return p ? p.pts + p.left * (p.side * (lastPx(S, B) - p.ep) - p.ep * COST) : 0; };

  /* ── 隨便挑時間：同一題、同方向、同樣停損停利距離，隨便挑 40 個時間進場、抱到停損停利或收盤 ── */
  function rng(seed) { let a = seed >>> 0; return () => { a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
  function randomBase(tr, B, q, seed) {
    const ok = [];
    for (let i = q.start + 1; i < q.end; i++) if (B[i].s === B[i - 1].s && !(q.dayOnly && B[i].night)) ok.push(i);
    if (!ok.length) return null;
    const r = rng(seed), dist = abs(tr.ep - tr.sl0);
    let sum = 0;
    for (let k = 0; k < RND; k++) {
      const i = ok[floor(r() * ok.length)], S = { i, pos: null, ord: { side: tr.side, stop: B[i].o - tr.side * dist, tp: tr.tp0, lots: tr.lots }, out: 0, trades: [] };
      while (!S.trades.length && !over(S, q)) tick(S, B, q);
      if (!S.trades.length) finish(S, B);
      sum += S.trades[0].pts;
    }
    return round(sum / RND * 10) / 10;
  }

  /* ── 成績 ── */
  const mean = a => a.reduce((x, y) => x + y, 0) / a.length;
  // rows：[{pts, base, g（哪一題）}]。同一題的單會一起賺一起賠，誤差照題目算
  function stat(rows) {
    const n = rows.length;
    if (!n) return { n: 0 };
    const pts = rows.map(r => r.pts), win = pts.filter(x => x > 0), los = pts.filter(x => x <= 0), out = {
      n, sum: round(pts.reduce((a, b) => a + b, 0)), avg: round(mean(pts)), win: round(win.length / n * 100), up: win.length ? round(mean(win)) : null, dn: los.length ? round(mean(los)) : null };
    const w = rows.filter(r => r.base != null);
    if (w.length) {
      const x = w.map(r => r.pts - r.base), m = mean(x), G = {};
      w.forEach((r, i) => { G[r.g] = (G[r.g] || 0) + x[i] - m; });
      out.base = round(mean(w.map(r => r.base)));
      out.diff = round(m);
      out.se = round(sqrt(Object.values(G).reduce((a, b) => a + b * b, 0)) / w.length);
      out.g = Object.keys(G).length;                       // 有進場的題數（沒進場的題目不算）
      out.ok = n >= NEED && out.g >= NEEDQ ? (m - 2 * out.se > 0 ? 1 : m + 2 * out.se < 0 ? -1 : 0) : null;
    }
    return out;
  }

  /* ── 指標：吃 [{open, high, low, close, volume}]，回一樣長的陣列；資料不夠的地方是 null ── */
  const C = b => b.map(x => x.close), H = b => b.map(x => x.high), L = b => b.map(x => x.low);
  function sma(a, n) { let s = 0, bad = 0; return a.map((v, i) => { if (v == null) bad++; else s += v; if (i >= n) { const o = a[i - n]; if (o == null) bad--; else s -= o; } return i >= n - 1 && !bad ? s / n : null; }); }
  function ema(a, n, k) { let e = null; k = k || 2 / (n + 1); return a.map(v => v == null ? e : (e = e == null ? v : v * k + e * (1 - k))); }
  const rma = (a, n) => ema(a, n, 1 / n);
  const roll = (a, n, f) => a.map((_, i) => i < n - 1 ? null : a.slice(i - n + 1, i + 1).reduce(f));
  const hi = (a, n) => roll(a, n, (x, y) => max(x, y)), lo = (a, n) => roll(a, n, (x, y) => min(x, y));
  const tr = b => b.map((x, i) => i ? max(x.high - x.low, abs(x.high - b[i - 1].close), abs(x.low - b[i - 1].close)) : x.high - x.low);
  const atr = (b, n) => rma(tr(b), n);
  function dev(a, n, m) { return a.map((_, i) => { if (m[i] == null) return null; let s = 0; for (let j = i - n + 1; j <= i; j++) s += (a[j] - m[i]) ** 2; return sqrt(s / n); }); }
  function boll(b, n, k) { const c = C(b), m = sma(c, n), d = dev(c, n, m); return b.map((_, i) => m[i] == null ? {} : { mid: m[i], up: m[i] + k * d[i], dn: m[i] - k * d[i] }); }
  function macd(b, f, s, g) { const c = C(b), x = ema(c, f), y = ema(c, s), dif = x.map((v, i) => v - y[i]), dea = ema(dif, g); return dif.map((v, i) => ({ dif: v, dea: dea[i], osc: v - dea[i] })); }
  function kd(b, n, m1, m2) {
    let k = 50, d = 50;
    return b.map((x, i) => {
      let h = -Infinity, l = Infinity;
      for (let j = max(0, i - n + 1); j <= i; j++) { h = max(h, b[j].high); l = min(l, b[j].low); }
      const r = h > l ? (x.close - l) / (h - l) * 100 : 50;
      k = k * (m1 - 1) / m1 + r / m1; d = d * (m2 - 1) / m2 + k / m2;
      return { k, d };
    });
  }
  function rsi(b, n) {
    const up = [null], dn = [null];
    for (let i = 1; i < b.length; i++) { const d = b[i].close - b[i - 1].close; up.push(max(d, 0)); dn.push(max(-d, 0)); }
    const u = rma(up, n), w = rma(dn, n);
    return b.map((_, i) => i < n ? null : w[i] === 0 ? 100 : 100 - 100 / (1 + u[i] / w[i]));
  }
  function dmi(b, n) {
    const p = [0], m = [0];
    for (let i = 1; i < b.length; i++) { const u = b[i].high - b[i - 1].high, d = b[i - 1].low - b[i].low; p.push(u > d && u > 0 ? u : 0); m.push(d > u && d > 0 ? d : 0); }
    const t = rma(tr(b), n), P = rma(p, n), M = rma(m, n);
    const di = b.map((_, i) => t[i] ? [100 * P[i] / t[i], 100 * M[i] / t[i]] : [0, 0]), adx = rma(di.map(([x, y]) => x + y ? 100 * abs(x - y) / (x + y) : 0), n);
    return b.map((_, i) => i < n ? {} : { pdi: di[i][0], mdi: di[i][1], adx: adx[i] });
  }
  function cci(b, n) { const t = b.map(x => (x.high + x.low + x.close) / 3), m = sma(t, n); return t.map((v, i) => { if (m[i] == null) return null; let s = 0; for (let j = i - n + 1; j <= i; j++) s += abs(t[j] - m[i]); return s ? (v - m[i]) / (0.015 * s / n) : 0; }); }
  function wr(b, n) { const h = hi(H(b), n), l = lo(L(b), n); return b.map((x, i) => h[i] == null ? null : h[i] > l[i] ? -100 * (h[i] - x.close) / (h[i] - l[i]) : -50); }
  const bias = (b, n) => { const c = C(b), m = sma(c, n); return c.map((v, i) => m[i] == null ? null : (v / m[i] - 1) * 100); };
  const mom = (b, n) => b.map((x, i) => i < n ? null : x.close - b[i - n].close);
  const roc = (b, n) => b.map((x, i) => i < n ? null : (x.close / b[i - n].close - 1) * 100);
  const psy = (b, n) => sma(b.map((x, i) => i ? (x.close > b[i - 1].close ? 100 : 0) : null), n);
  const ao = (b, f, s) => { const m = b.map(x => (x.high + x.low) / 2), x = sma(m, f), y = sma(m, s); return m.map((_, i) => y[i] == null ? null : x[i] - y[i]); };
  const channel = (b, n) => { const h = hi(H(b), n), l = lo(L(b), n); return b.map((_, i) => h[i] == null ? {} : { up: h[i], dn: l[i], mid: (h[i] + l[i]) / 2 }); };
  const keltner = (b, n, k) => { const m = ema(C(b), n), a = atr(b, n); return b.map((_, i) => i < n - 1 ? {} : { mid: m[i], up: m[i] + k * a[i], dn: m[i] - k * a[i] }); };
  function supertrend(b, n, k) {
    const a = atr(b, n);
    let u = null, d = null, up = true;
    return b.map((x, i) => {
      if (i < n) return {};
      const m = (x.high + x.low) / 2, U = m + k * a[i], D = m - k * a[i], pc = b[i - 1].close;
      const nu = u == null || U < u || pc > u ? U : u, nd = d == null || D > d || pc < d ? D : d;
      if (u != null) up = up ? x.close >= nd : x.close > nu;
      u = nu; d = nd;
      return up ? { long: d } : { short: u };
    });
  }
  function sar(b, step, top) {
    if (b.length < 2) return b.map(() => null);
    let up = b[1].close >= b[0].close, s = up ? b[0].low : b[0].high, ep = up ? b[0].high : b[0].low, af = step;
    return b.map((x, i) => {
      if (!i) return null;
      s += af * (ep - s);
      const j = max(0, i - 2);
      s = up ? min(s, b[i - 1].low, b[j].low) : max(s, b[i - 1].high, b[j].high);
      if (up ? x.low < s : x.high > s) { up = !up; s = up ? min(ep, x.low) : max(ep, x.high); ep = up ? x.high : x.low; af = step; }
      else if (up ? x.high > ep : x.low < ep) { ep = up ? x.high : x.low; af = min(top, af + step); }
      return s;
    });
  }
  function ichimoku(b, x, y, z) {
    const m = n => { const h = hi(H(b), n), l = lo(L(b), n); return h.map((v, i) => v == null ? null : (v + l[i]) / 2); }, t = m(x), k = m(y), s = m(z);
    return b.map((_, i) => { const j = i - y, o = {}; if (t[i] != null) o.t = t[i]; if (k[i] != null) o.k = k[i]; if (j >= 0 && k[j] != null) o.a = (t[j] + k[j]) / 2; if (j >= 0 && s[j] != null) o.b = s[j]; return o; });
  }
  // 轉折線：走回來超過 m 倍 ATR 才算轉彎；最後一段是「到目前為止」，還會變
  function zigzag(b, m) {
    const n = b.length, out = b.map(() => null);
    if (n < 2) return out;
    const a = atr(b, 14), P = [];
    let up = true, hiI = 0, loI = 0;
    for (let i = 1; i < n; i++) {
      if (up) { if (b[i].high >= b[hiI].high) hiI = i; else if (b[hiI].high - b[i].low >= m * a[i]) { P.push([hiI, b[hiI].high]); up = false; loI = i; } }
      else if (b[i].low <= b[loI].low) loI = i; else if (b[i].high - b[loI].low >= m * a[i]) { P.push([loI, b[loI].low]); up = true; hiI = i; }
    }
    P.push(up ? [hiI, b[hiI].high] : [loI, b[loI].low]);
    if (P[P.length - 1][0] < n - 1) P.push([n - 1, b[n - 1].close]);
    for (let k = 1; k < P.length; k++) { const [i, x] = P[k - 1], [j, y] = P[k]; for (let q = i; q <= j; q++) out[q] = j > i ? x + (y - x) * (q - i) / (j - i) : y; }
    return out;
  }
  // 昨高、昨低、昨收（前一個交易日，含前一晚）
  function prevDay(b) {
    let cur = null, pre = null, q = null;
    return b.map(x => {
      if (x.td !== cur) { pre = q; cur = x.td; q = { h: x.high, l: x.low, c: x.close }; } else { q.h = max(q.h, x.high); q.l = min(q.l, x.low); q.c = x.close; }
      return pre ? { h: pre.h, l: pre.l, c: pre.c } : {};
    });
  }
  // 開盤區間：每一盤前 m 分鐘的最高最低，過了 m 分鐘才畫
  function openRange(b, m) {
    let s = null, h = 0, l = 0;
    return b.map(x => {
      if (x.s == null) return {};
      if (x.s !== s) { s = x.s; h = -Infinity; l = Infinity; }
      if (x.timestamp / 1e3 < s + m * 60) { h = max(h, x.high); l = min(l, x.low); return {}; }
      return { h, l };
    });
  }
  function vwap(b) { let s = null, a = 0, v = 0; return b.map(x => { if (x.s !== s) { s = x.s; a = v = 0; } a += (x.high + x.low + x.close) / 3 * x.volume; v += x.volume; return v ? a / v : null; }); }
  function obv(b) { let s = 0; return b.map((x, i) => i ? (s += Math.sign(x.close - b[i - 1].close) * x.volume) : 0); }
  function mfi(b, n) {
    const t = b.map(x => (x.high + x.low + x.close) / 3), f = t.map((v, i) => i ? Math.sign(v - t[i - 1]) * v * b[i].volume : null), u = sma(f.map(x => x == null ? null : max(x, 0)), n), d = sma(f.map(x => x == null ? null : max(-x, 0)), n);
    return t.map((_, i) => u[i] == null ? null : d[i] === 0 ? 100 : 100 - 100 / (1 + u[i] / d[i]));
  }
  const ind = { sma, ema, atr, boll, macd, kd, rsi, dmi, cci, wr, bias, mom, roc, psy, ao, channel, keltner, supertrend, sar, ichimoku, zigzag, prevDay, openRange, vwap, obv, mfi };

  return { BASE, COST, MINSTOP, NEED, NEEDQ, unpack, scale, dates, question, cut, pool, settles, keyOf, agg, daily, fresh, canOrder, order, flat, room, moveStop, moveTp, tick, advance, toNext, finish, over, openPts, lastPx, randomBase, rng, stat, ind };
});
