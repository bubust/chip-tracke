/* B285 跑圖練習：畫圖工具（TOOLS）和指標（INDS）登記給 KLineChart。公式在 practice-core.js（PX.ind） */
(function () {
  'use strict';
  const K = window.klinecharts, I = PX.ind, css = getComputedStyle(document.documentElement), V = n => css.getPropertyValue(n).trim();
  const N = v => Math.round(v).toLocaleString('en-US'), sg = v => (v > 0 ? '+' : v < 0 ? '−' : '') + N(Math.abs(v));
  const COL = { up: V('--up'), dn: V('--down'), blue: V('--accent'), orange: V('--orange'), purple: V('--purple'), cyan: V('--cyan'), mute: V('--muted'), ma: [V('--ma5'), V('--ma10'), V('--ma20'), V('--ma60')] };
  const alpha = (c, a) => { const m = /^#(..)(..)(..)$/.exec(c); return m ? `rgba(${m.slice(1).map(x => parseInt(x, 16)).join(',')},${a})` : c; };

  const env = { daily: false, phone: false };

  const FAM = '-apple-system,BlinkMacSystemFont,"PingFang TC","Noto Sans TC","Noto Sans CJK TC","Microsoft JhengHei",sans-serif';      // 圖上的字跟網站同一種，不然會變成有襯線的字

  /* ── 畫圖工具 ── */
  const ln = (a, b, s) => ({ type: 'line', attrs: { coordinates: [a, b] }, ...(s ? { styles: s } : {}) });
  const tx = (x, y, text, o) => ({ type: 'text', ignoreEvent: true, attrs: { x, y, text, align: 'left', baseline: 'bottom', ...o } });
  const soft = o => ({ style: 'dashed', dashedValue: [4, 4], color: alpha((o.styles && o.styles.line && o.styles.line.color) || COL.blue, .75) });
  const reach = (a, b, W) => { const d = b.x - a.x; if (!d) return { x: a.x, y: b.y > a.y ? 1e5 : -1e5 }; const t = ((d > 0 ? W : 0) - a.x) / d; return t > 1 ? { x: a.x + d * t, y: a.y + (b.y - a.y) * t } : b; };
  const reg = (name, n, fn, o) => K.registerOverlay({ name, totalStep: n + 1, needDefaultPointFigure: true, needDefaultXAxisFigure: false, needDefaultYAxisFigure: false, createPointFigures: p => p.coordinates.length ? [].concat(fn(p.coordinates, p.overlay.points.map(q => q.value), p) || []) : [], ...o });

  const room = () => { const ys = []; return (y, t) => ys.some(z => Math.abs(z - y) < 17) ? [] : (ys.push(y), [t]); };      // 太擠的標籤不寫，免得疊在一起
  reg('pxFib', 2, ([a, b], [p, q], { bounding, overlay }) => {
    if (!b) return [];
    const x = Math.min(a.x, b.x), out = [ln(a, b, soft(overlay))], put = room();
    for (const r of [0, 1, .618, .5, .382, 1.618, 1.272, .786, .236]) { const y = b.y - (b.y - a.y) * r; out.push(ln({ x, y }, { x: bounding.width, y }, r === 0 || r === 1 ? null : soft(overlay)), ...put(y, tx(x + 4, y - 2, `${r}　${N(q - (q - p) * r)}`))); }
    return out;
  });
  reg('pxFibExt', 3, ([a, b, c], [p, q, r], { bounding, overlay }) => {
    const out = b ? [ln(a, b, soft(overlay))] : [];
    if (!c) return out;
    out.push(ln(b, c, soft(overlay)));
    const put = room();
    for (const k of [1, 1.618, .618, 2, 2.618, 1.272]) { const y = c.y + (b.y - a.y) * k; out.push(ln({ x: c.x, y }, { x: bounding.width, y }), ...put(y, tx(c.x + 4, y - 2, `${k} 倍　${N(r + (q - p) * k)}`))); }
    return out;
  });
  reg('pxFibTime', 2, ([a, b], _, { bounding }) => {
    if (!b) return [];
    const w = b.x - a.x, out = [];
    for (const k of [0, 1, 1.618, 2, 2.618, 3, 4.236]) { const x = a.x + w * k; if (Math.abs(w) > 2 && x < bounding.width) out.push(ln({ x, y: 0 }, { x, y: bounding.height }), tx(x + 4, bounding.height - 4, `${k} 倍`)); }
    return out;
  });
  // 數浪：每個點寫浪名和跟前面那一段的倍數；破規則的地方直接寫出來
  const wave = names => (c, v) => {
    const out = [], L = v.map((x, i) => i ? Math.abs(x - v[i - 1]) : 0), d = v.length > 1 ? Math.sign(v[1] - v[0]) : 1;
    for (let i = 1; i < c.length; i++) out.push(ln(c[i - 1], c[i]));
    for (let i = 0; i < Math.min(c.length, v.length); i++) {
      if (!i) continue;
      const r = L[i] / (L[i - 1] || 1), odd = i % 2 === 1;
      let s = names[i - 1];
      if (names.length === 5) {
        if (i === 2 || i === 4) s += `（退 ${r.toFixed(2)}）`;
        if (i === 3 || i === 5) s += `（${(L[i] / (L[1] || 1)).toFixed(2)} 倍）`;
        if (i === 2 && d * (v[2] - v[0]) <= 0) s += '✗ 破了起點';
        if (i === 4 && d * (v[4] - v[1]) <= 0) s += '✗ 碰到第 1 浪';
        if (i === 5 && L[3] < L[1] && L[3] < L[5]) s += '✗ 第 3 浪最短';
      } else if (i === 2) s += `（退 ${r.toFixed(2)}）`; else if (i === 3) s += `（${(L[3] / (L[1] || 1)).toFixed(2)} 倍）`;
      const top = odd === d > 0;
      out.push(tx(c[i].x, c[i].y + (top ? -8 : 8), s, { align: 'center', baseline: top ? 'bottom' : 'top' }));
    }
    return out;
  };
  reg('pxW5', 6, wave(['1', '2', '3', '4', '5']));
  reg('pxABC', 4, wave(['A', 'B', 'C']));
  reg('pxRect', 2, ([a, b]) => b ? [{ type: 'rect', attrs: { x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), width: Math.abs(b.x - a.x), height: Math.abs(b.y - a.y) } }] : []);
  reg('pxRuler', 2, ([a, b], [p, q], { chart }) => {
    if (!b) return [];
    const s = chart.getBarSpace(), n = Math.round(Math.abs(b.x - a.x) / ((s && s.bar) || s || 8)), up = b.y < a.y;
    return [{ type: 'rect', attrs: { x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), width: Math.abs(b.x - a.x), height: Math.abs(b.y - a.y) } }, ln({ x: b.x, y: a.y }, b),
      tx((a.x + b.x) / 2, b.y + (up ? -6 : 6), `${sg(q - p)} 點（${((q / p - 1) * 100).toFixed(2)}%）　${n} 根`, { align: 'center', baseline: up ? 'bottom' : 'top' })];
  });
  reg('pxRR', 2, ([a, b], [p, q], { bounding }) => {
    if (!b) return [];
    const x = Math.min(a.x, b.x), w = bounding.width - x, h = b.y - a.y, box = (y0, y1, c) => ({ type: 'rect', attrs: { x, y: Math.min(y0, y1), width: w, height: Math.abs(y1 - y0) }, styles: { style: 'fill', color: alpha(c, .12) } });
    const out = [box(a.y, b.y, COL.dn), box(a.y, a.y - 3 * h, COL.up), ln({ x, y: a.y }, { x: x + w, y: a.y }), tx(x + 4, a.y - 2, `進場 ${N(p)}`), tx(x + 4, b.y + (h > 0 ? 18 : -2), `停損 ${N(q)}（${N(Math.abs(p - q))} 點）`)];
    for (const k of [1, 2, 3]) { const y = a.y - k * h; out.push(ln({ x, y }, { x: x + w, y }, { style: 'dashed', dashedValue: [4, 4] }), tx(x + 4, y - 2, `${k} 倍　${N(p + (p - q) * k)}`)); }
    return out;
  });
  reg('pxArrow', 2, ([a, b]) => {
    if (!b) return [];
    const t = Math.atan2(b.y - a.y, b.x - a.x), s = z => ({ x: b.x - 12 * Math.cos(t + z), y: b.y - 12 * Math.sin(t + z) });
    return [ln(a, b), ln(s(.45), b), ln(s(-.45), b)];
  });
  reg('pxChannel', 3, ([a, b, c], _, { bounding }) => {
    if (!b) return [];
    const W = bounding.width, e = reach(a, b, W), out = [ln(a, e)];
    if (!c) return out;
    const k = b.x === a.x ? 0 : (b.y - a.y) / (b.x - a.x), dy = c.y - (a.y + k * (c.x - a.x)), a2 = { x: a.x, y: a.y + dy }, e2 = { x: e.x, y: e.y + dy };
    return out.concat(ln(a2, e2), { type: 'polygon', ignoreEvent: true, attrs: { coordinates: [a, e, e2, a2] } }, ln({ x: a.x, y: a.y + dy / 2 }, { x: e.x, y: e.y + dy / 2 }, { style: 'dashed', dashedValue: [4, 4] }));
  });
  reg('pxFork', 3, ([a, b, c], _, { bounding }) => {
    if (!b) return [];
    if (!c) return [ln(a, b)];
    const m = { x: (b.x + c.x) / 2, y: (b.y + c.y) / 2 }, W = bounding.width, sh = p => ({ x: p.x + m.x - a.x, y: p.y + m.y - a.y });
    return [ln(b, c), ln(a, reach(a, m, W)), ln(b, reach(b, sh(b), W)), ln(c, reach(c, sh(c), W))];
  });
  reg('pxText', 1, ([a], _, { overlay }) => ({ ...tx(a.x, a.y - 8, (overlay.extendData && overlay.extendData.text) || '寫字', { align: 'center' }), ignoreEvent: false }));
  // 右邊價格軸上的價位牌；near＝旁邊已經有牌子的價位，太近就不畫，免得疊在一起
  const tag = (yAxis, v, c, near) => { const y = yAxis.convertToPixel(v); return (near || []).some(z => Math.abs(yAxis.convertToPixel(z) - y) < 18) ? [] : [{ type: 'text', ignoreEvent: true, attrs: { x: 0, y, text: N(v), align: 'left', baseline: 'middle' }, styles: { style: 'fill', color: '#fff', family: FAM, backgroundColor: c, size: 12, weight: 600, paddingLeft: 4, paddingRight: 4, paddingTop: 3, paddingBottom: 3, borderRadius: 3 } }]; };
  const pillS = (c, size, o) => ({ style: 'fill', color: '#fff', family: FAM, backgroundColor: c, size, weight: 600, paddingLeft: 5, paddingRight: 5, paddingTop: 2, paddingBottom: 2, borderRadius: 5, ...o });
  // 單子的線（成本、停損、停利）和進出場記號：不是用戶畫的，不能刪
  // B292 字放左邊（x＝第幾格，成本和停損才不會疊）、價位放右邊價格軸，最新的 K 棒不會被蓋住
  K.registerOverlay({
    name: 'pxLine', totalStep: 2, needDefaultPointFigure: false, needDefaultXAxisFigure: false, needDefaultYAxisFigure: false,
    createPointFigures: ({ coordinates: [a], bounding, overlay }) => { const e = overlay.extendData || {}; return a ? [ln({ x: 0, y: a.y }, { x: bounding.width, y: a.y }, { color: e.c, size: e.drag ? 2 : 1, style: 'dashed', dashedValue: [6, 4] }), { ...tx(e.x || 6, a.y, e.text || '', { baseline: 'middle' }), ignoreEvent: false, styles: pillS(e.c, 12, { paddingTop: 3, paddingBottom: 3 }) }] : []; },
    createYAxisFigures: ({ overlay, yAxis }) => { const e = overlay.extendData || {}, p = overlay.points[0]; return p && yAxis ? tag(yAxis, p.value, e.c, e.near) : []; },
  });
  // B292 一筆單一個圖形：進場、出場各一個小圓點，中間一條線；只有最近一筆寫字，字放在 K 棒外面，不蓋住 K 棒
  K.registerOverlay({
    name: 'pxTrade', totalStep: 2, needDefaultPointFigure: false, needDefaultXAxisFigure: false, needDefaultYAxisFigure: false,
    createPointFigures: ({ overlay, chart, bounding }) => {
      const e = overlay.extendData || {}, out = [], xy = (ts, v) => chart.convertToPixel({ timestamp: ts, value: v }, { paneId: 'candle_pane' });
      if (!e.in) return out;
      const wv = chart.getOverlays({ id: 'w-now' })[0], waves = ((wv && wv.extendData && wv.extendData.pts) || []).filter(z => z.disp);
      const a = xy(e.in.ts, e.in.px), dot = (p, c) => out.push({ type: 'circle', ignoreEvent: true, attrs: { x: p.x, y: p.y, r: 4 }, styles: { style: 'stroke_fill', color: c, borderColor: '#fff', borderSize: 1.5 } });
      const say = (p, edge, text, c, up) => {                        // up＝寫在 K 棒上面
        const q = xy(p.ts, edge), far = waves.some(z => z.top === up && Math.abs(xy(z.ts, z.p).x - q.x) < 36) ? (env.phone ? 32 : 46) : 8;      // 那裡已經有浪名：寫到浪名外面
        const y = up ? Math.max(20, q.y - far) : Math.min(bounding.height - 20, q.y + far), w = [...text].reduce((s, z) => s + (z > '⺀' ? 12 : 7), 10);
        out.push({ type: 'text', ignoreEvent: true, attrs: { x: Math.min(bounding.width - w / 2, Math.max(w / 2, xy(p.ts, edge).x)), y, text, align: 'center', baseline: up ? 'bottom' : 'top' }, styles: pillS(c, 12) });
      };
      for (const f of e.outs) { const b = xy(f.ts, f.px); out.push({ ...ln(a, b, { color: f.win ? COL.up : COL.dn, size: 1.5, style: 'dashed', dashedValue: [3, 3] }), ignoreEvent: true }); dot(b, f.win ? COL.up : COL.dn); }
      dot(a, e.c);
      if (e.in.text) say(e.in, e.long ? e.in.lo : e.in.hi, e.in.text, e.c, !e.long);
      const z = e.outs[e.outs.length - 1];
      if (z && z.text) say(z, e.long ? z.hi : z.lo, z.text, z.sum > 0 ? COL.up : z.sum < 0 ? COL.dn : '#6b7280', e.long);
      return out;
    },
  });

  // B291 自動數浪：一個圖形畫完整組（浪名、還沒走完的那段虛線）＋一條作廢線。資料放在 extendData，不能選、不能刪
  K.registerOverlay({
    name: 'pxWave', totalStep: 2, needDefaultPointFigure: false, needDefaultXAxisFigure: false, needDefaultYAxisFigure: false,
    createPointFigures: ({ overlay, bounding, chart }) => {
      const e = overlay.extendData || {}, P = e.pts || [], c = COL.purple, out = [];
      const xy = a => chart.convertToPixel(a.map(p => ({ timestamp: p.ts, value: p.p })), { paneId: 'candle_pane' }), q = P.length ? xy(P) : [];
      const fs = env.phone ? 11 : 13, pill = (x, y, text, o) => ({ type: 'text', ignoreEvent: true, attrs: { x, y, text, align: 'center', ...o }, styles: { style: 'fill', color: '#fff', family: FAM, backgroundColor: '#7c4dcc', size: fs, weight: 700, paddingLeft: 5, paddingRight: 5, paddingTop: 2, paddingBottom: 2, borderRadius: 9 } });
      for (let i = 1; i < q.length; i++) out.push({ ...ln(q[i - 1], q[i], { color: P[i - 1].old ? alpha(c, .45) : c, size: P[i - 1].old ? 1 : 2, style: P[i].tent ? 'dashed' : 'solid', dashedValue: [6, 4] }), ignoreEvent: true });
      if (e.inv != null) { const y = xy([{ ts: e.ts, p: e.inv }])[0].y; out.push({ ...ln({ x: 0, y }, { x: bounding.width, y }, { color: alpha(c, .8), size: 1, style: 'dashed', dashedValue: [2, 4] }), ignoreEvent: true }, pill(e.x || 6, y, e.text, { align: 'left', baseline: 'middle' })); }
      const gap = env.phone ? 12 : 20, fit = (y, up) => up ? Math.max(fs + 8, y) : Math.min(bounding.height - fs - 8, y);      // 太靠邊的浪名往裡面收，不要切一半；捲出左邊的不寫
      q.forEach((a, i) => { if (P[i].disp && a.x > 10) out.push(pill(a.x, fit(a.y + (P[i].top ? -gap : gap), P[i].top), P[i].disp + (P[i].tent ? '?' : ''), { baseline: P[i].top ? 'bottom' : 'top' })); });
      return out;
    },
    createYAxisFigures: ({ overlay, yAxis }) => { const e = overlay.extendData || {}; return e.inv != null && yAxis ? tag(yAxis, e.inv, '#7c4dcc', e.near) : []; },
  });

  // k＝套件裡的名字、n＝中文名、h＝一句說明、p＝要點幾下
  const TOOLS = [
    ['線', [['segment', '趨勢線', '點兩下：起點、終點', 2], ['rayLine', '延伸線', '點兩下，往一邊一直畫下去', 2], ['straightLine', '兩邊延伸', '點兩下，兩邊都一直畫', 2], ['horizontalStraightLine', '水平線', '點一下：支撐、壓力', 1], ['verticalStraightLine', '垂直線', '點一下：標一個時間', 1], ['pxArrow', '箭頭', '點兩下', 2]]],
    ['波浪', [['pxW5', '12345 浪', '依序點 6 下：起點、1、2、3、4、5', 6], ['pxABC', 'ABC 浪', '依序點 4 下：起點、A、B、C', 4], ['pxFib', '費波回檔', '點兩下：起漲（跌）點、終點，看回到幾成', 2], ['pxFibExt', '費波目標', '點三下：起點、終點、回檔點，看等幅和 1.618 倍在哪', 3], ['pxFibTime', '費波時間', '點兩下當一個單位，看幾倍的時間在哪', 2]]],
    ['型態', [['pxChannel', '平行通道', '點三下：先畫一條線，再點另一邊', 3], ['pxFork', '分岔線', '點三下：一個轉折、接著兩個轉折', 3], ['pxRect', '方框', '點兩下：盤整區、支撐壓力區', 2], ['brush', '畫筆', '按住拖著畫', 1]]],
    ['量', [['pxRuler', '量尺', '點兩下：差幾點、幾 %、幾根', 2], ['pxRR', '賺賠比', '點兩下：進場、停損，畫出 1、2、3 倍在哪', 2], ['pxText', '文字', '點一下，在下面打字', 1]]],
  ];

  /* ── 指標 ── */
  const line = (key, title, color, o) => ({ key, title: title ? title + ' ' : undefined, type: 'line', styles: () => ({ color, size: 1.3, style: 'solid', ...o }) });
  const bar = (key, title, col) => ({ key, title: title ? title + ' ' : undefined, type: 'bar', baseValue: 0, styles: ({ data }) => { const c = col(data); return { style: 'fill', color: c, borderColor: c }; } });
  const val = (d, k) => (d.current && d.current[k]) || 0;
  const sign = k => d => val(d, k) >= 0 ? COL.up : COL.dn;
  const dash = { style: 'dashed', dashedValue: [3, 4], size: 1 };
  const one = f => (b, p) => f(b, p).map(v => v == null ? {} : { v });
  const ref = (f, ...r) => (b, p) => f(b, p).map(o => r.reduce((a, x, i) => { a['r' + i] = x; return a; }, o));
  const refs = n => Array.from({ length: n }, (_, i) => line('r' + i, '', alpha(COL.mute, .55), dash));
  const many = f => (b, p) => { const s = p.map(n => f(b, n)); return b.map((_, i) => { const o = {}; s.forEach((a, j) => { if (a[i] != null) o['v' + j] = a[i]; }); return o; }); };
  const manyFig = cols => p => p.map((n, j) => line('v' + j, String(n), cols[j % cols.length]));
  const close = b => b.map(x => x.close);
  const M4 = COL.ma, C3 = [COL.blue, COL.orange, COL.purple];
  // k 代號、n 名字、h 一句說明、p 參數、pn 參數名字、f 算法、g 圖形；main＝畫在 K 線上；vol＝要有成交量；intra＝日 K 不畫
  const INDS = [
    ['畫在 K 線上', [
      { k: 'ma', n: '均線', h: '最近幾根收盤的平均。價格在上面、線往上＝偏多', p: [5, 10, 20, 60], pn: ['', '', '', ''], f: many((b, n) => I.sma(close(b), n)), g: manyFig(M4) },
      { k: 'ema', n: '指數均線', h: '比較重視最近幾根的均線，轉彎比一般均線快', p: [12, 26], pn: ['', ''], f: many((b, n) => I.ema(close(b), n)), g: manyFig([COL.cyan, COL.purple]) },
      { k: 'boll', n: '布林通道', h: '均線上下各兩個標準差。通道縮窄＝快要出方向，碰到上下軌＝短線走得急', p: [20, 2], pn: ['幾根', '幾倍'], f: (b, p) => I.boll(b, ...p), g: [line('up', '上', COL.orange), line('mid', '中', COL.mute), line('dn', '下', COL.orange)] },
      { k: 'keltner', n: '肯特納通道', h: '均線上下各幾倍平均波幅。布林縮進裡面＝盤得很緊', p: [20, 2], pn: ['幾根', '幾倍'], f: (b, p) => I.keltner(b, ...p), g: [line('up', '上', COL.cyan), line('mid', '中', COL.mute), line('dn', '下', COL.cyan)] },
      { k: 'ch', n: '高低通道', h: '最近幾根的最高和最低。走出去＝突破', p: [20], pn: ['幾根'], f: (b, p) => I.channel(b, ...p), g: [line('up', '高', COL.purple), line('mid', '中', COL.mute, dash), line('dn', '低', COL.purple)] },
      { k: 'st', n: '超級趨勢', h: '紅線在下面＝偏多，綠線在上面＝偏空，換邊＝轉向', p: [10, 3], pn: ['幾根', '幾倍'], f: (b, p) => I.supertrend(b, ...p), g: [line('long', '多', COL.up, { size: 2 }), line('short', '空', COL.dn, { size: 2 })] },
      { k: 'sar', n: 'SAR 停損點', h: '一點一點跟著走的停損位置，點換邊＝轉向', p: [0.02, 0.2], pn: ['一次加', '最多'], f: one((b, p) => I.sar(b, ...p)), g: [{ key: 'v', title: 'SAR ', type: 'circle', styles: ({ data }) => { const d = data.current || {}; return { style: 'fill', color: d.up ? COL.up : COL.dn, borderColor: d.up ? COL.up : COL.dn }; } }] },
      { k: 'ichi', n: '一目均衡表', h: '價格在雲上＝偏多、雲下＝偏空、雲裡＝盤整；雲越厚越難穿過', p: [9, 26, 52], pn: ['轉換', '基準', '後行'], f: (b, p) => I.ichimoku(b, ...p), g: [line('t', '轉換', COL.blue), line('k', '基準', COL.orange), line('a', '', alpha(COL.up, .6)), line('b', '', alpha(COL.dn, .6))], cloud: true },
      { k: 'zz', n: '轉折線', h: '走回來超過幾倍平均波幅才算轉彎，幫忙看高低點。最後一段還會變', p: [3], pn: ['幾倍'], f: one((b, p) => I.zigzag(b, ...p)), g: [line('v', '', COL.purple, { size: 2 })] },
      { k: 'prev', n: '昨高昨低', h: '前一個交易日（含前一晚）的最高、最低、收盤', p: [], pn: [], intra: true, f: b => I.prevDay(b), g: [line('h', '昨高', COL.up, dash), line('l', '昨低', COL.dn, dash), line('c', '昨收', COL.mute, dash)] },
      { k: 'or', n: '開盤區間', h: '每一盤開盤前幾分鐘的最高最低，過了才畫。走出去＝開盤突破', p: [30], pn: ['幾分鐘'], intra: true, f: (b, p) => I.openRange(b, ...p), g: [line('h', '上緣', COL.orange), line('l', '下緣', COL.orange)] },
      { k: 'vwap', n: '均價線', h: '這一盤到現在大家的平均成交價。站上去＝今天買的人平均是賺的', p: [], pn: [], intra: true, vol: true, f: one(b => I.vwap(b)), g: [line('v', '均價', COL.orange, { size: 2 })] },
    ]],
    ['畫在下面一格', [
      { k: 'vol', n: '成交量', h: '紅＝收漲、綠＝收跌。突破要有量才算數', p: [5, 20], pn: ['', ''], vol: true, f: (b, p) => { const v = b.map(x => x.volume), a = p.map(n => I.sma(v, n)); return b.map((x, i) => ({ v: x.volume, up: x.close >= x.open, m0: a[0][i] == null ? undefined : a[0][i], m1: a[1] && a[1][i] != null ? a[1][i] : undefined })); }, g: [bar('v', '量', d => (d.current || {}).up ? COL.up : COL.dn), line('m0', '', M4[1]), line('m1', '', M4[2])] },
      { k: 'macd', n: 'MACD', h: '柱子在 0 上面越長＝往上的力道越強；價格創新高、柱子沒有＝背離', p: [12, 26, 9], pn: ['快', '慢', '訊號'], f: (b, p) => I.macd(b, ...p), g: [bar('osc', '柱', sign('osc')), line('dif', 'DIF', COL.blue), line('dea', 'DEA', COL.orange)], d: 1 },
      { k: 'kd', n: 'KD', h: '80 以上偏熱、20 以下偏冷。K 往上穿過 D＝短線轉強', p: [9, 3, 3], pn: ['幾根', 'K', 'D'], f: ref((b, p) => I.kd(b, ...p), 20, 80), g: [line('k', 'K', COL.blue), line('d', 'D', COL.orange), ...refs(2)], d: 1 },
      { k: 'rsi', n: 'RSI', h: '最近漲的力道占幾成。70 以上偏熱、30 以下偏冷；50 上下是多空分界', p: [6, 12], pn: ['', ''], f: ref(many((b, n) => I.rsi(b, n)), 30, 50, 70), g: p => [...manyFig([COL.blue, COL.orange])(p), ...refs(3)], d: 1 },
      { k: 'dmi', n: 'DMI 趨勢', h: '紅線在綠線上面＝多方強。ADX 往上、過 25＝真的有趨勢', p: [14], pn: ['幾根'], f: ref((b, p) => I.dmi(b, ...p), 25), g: [line('pdi', '多', COL.up), line('mdi', '空', COL.dn), line('adx', 'ADX', COL.orange, { size: 2 }), ...refs(1)], d: 1 },
      { k: 'atr', n: '平均波幅', h: '現在一根 K 棒平均走幾點。停損放得比它小，很容易被掃掉', p: [14], pn: ['幾根'], f: one((b, p) => I.atr(b, ...p)), g: [line('v', '波幅', COL.orange)] },
      { k: 'cci', n: 'CCI', h: '離平均多遠。+100 以上走得強、−100 以下走得弱', p: [20], pn: ['幾根'], f: ref(one((b, p) => I.cci(b, ...p)), -100, 100), g: [line('v', 'CCI', COL.blue), ...refs(2)] },
      { k: 'wr', n: '威廉指標', h: '−20 以上偏熱、−80 以下偏冷', p: [14], pn: ['幾根'], f: ref(one((b, p) => I.wr(b, ...p)), -80, -20), g: [line('v', '威廉', COL.purple), ...refs(2)], d: 1 },
      { k: 'bias', n: '乖離率', h: '離均線幾 %。離太遠容易拉回來', p: [20], pn: ['幾根'], f: ref(one((b, p) => I.bias(b, ...p)), 0), g: [line('v', '乖離', COL.blue), ...refs(1)], d: 2 },
      { k: 'mom', n: '動量', h: '跟幾根以前差幾點', p: [10], pn: ['幾根'], f: ref(one((b, p) => I.mom(b, ...p)), 0), g: [line('v', '動量', COL.cyan), ...refs(1)] },
      { k: 'roc', n: '變動率', h: '跟幾根以前差幾 %', p: [10], pn: ['幾根'], f: ref(one((b, p) => I.roc(b, ...p)), 0), g: [line('v', '變動', COL.cyan), ...refs(1)], d: 2 },
      { k: 'ao', n: '動能柱', h: '短的平均減長的平均。柱子過 0＝換方向', p: [5, 34], pn: ['短', '長'], f: one((b, p) => I.ao(b, ...p)), g: [bar('v', '動能', sign('v'))] },
      { k: 'psy', n: '心理線', h: '最近幾根有幾 % 是漲的。75 以上偏熱、25 以下偏冷', p: [12], pn: ['幾根'], f: ref(one((b, p) => I.psy(b, ...p)), 25, 75), g: [line('v', '心理', COL.purple), ...refs(2)] },
      { k: 'bw', n: '布林寬度', h: '通道有多寬（%）。縮到很窄＝快要出方向', p: [20, 2], pn: ['幾根', '幾倍'], f: (b, p) => I.boll(b, ...p).map(o => o.mid ? { v: (o.up - o.dn) / o.mid * 100 } : {}), g: [line('v', '寬度', COL.orange)], d: 2 },
      { k: 'obv', n: '能量潮', h: '漲的量加、跌的量減。價格沒創新高、它先創新高＝有人在買', p: [], pn: [], vol: true, f: one(b => I.obv(b)), g: [line('v', '能量潮', COL.blue)] },
      { k: 'mfi', n: '資金流量', h: '把成交量算進去的 RSI。80 以上偏熱、20 以下偏冷', p: [14], pn: ['幾根'], vol: true, f: ref(one((b, p) => I.mfi(b, ...p)), 20, 80), g: [line('v', '資金', COL.orange), ...refs(2)], d: 1 },
    ]],
  ];
  const all = {};
  INDS.forEach(([, a], i) => a.forEach(x => { x.main = !i; all[x.k] = x; }));
  // SAR 的點要知道在價格上面還是下面
  const sarF = all.sar.f; all.sar.f = (b, p) => sarF(b, p).map((o, i) => o.v == null ? o : { v: o.v, up: o.v <= b[i].close });
  // 換一盤、換一天的第一根不畫，線才不會斜著接過去
  const cut = (x, k) => { const f = x.f; x.f = (b, p) => f(b, p).map((o, i) => i && b[i][k] !== b[i - 1][k] ? {} : o); };
  cut(all.vwap, 's'); cut(all.prev, 'td');
  for (const x of Object.values(all)) K.registerIndicator({
    name: 'px_' + x.k, shortName: x.n, calcParams: x.p, precision: x.d || 0, series: x.main ? 'price' : 'normal', shouldFormatBigNumber: !!x.vol && !x.main,
    figures: typeof x.g === 'function' ? x.g(x.p) : x.g, ...(typeof x.g === 'function' ? { regenerateFigures: x.g } : {}),
    calc: (b, ind) => b.length && !(x.intra && env.daily) ? x.f(b, ind.calcParams) : b.map(() => ({})),
    ...(x.main ? { createTooltipDataSource: () => env.phone ? { name: '', calcParamsText: '', features: [], legends: [] } : {} } : {}),      // 手機的數字寫在圖的上面（practice.js 的 legend），不壓在 K 棒上
    ...(x.cloud ? { draw: ({ ctx, chart, indicator, xAxis, yAxis }) => {
      const r = chart.getVisibleRange(), R = indicator.result;
      for (let i = Math.max(1, r.from); i < Math.min(R.length, r.to); i++) {
        const p = R[i - 1], q = R[i];
        if (!p || !q || p.a == null || p.b == null || q.a == null || q.b == null) continue;
        const x0 = xAxis.convertToPixel(i - 1), x1 = xAxis.convertToPixel(i), y = v => yAxis.convertToPixel(v);
        ctx.fillStyle = alpha(q.a >= q.b ? COL.up : COL.dn, .14);
        ctx.beginPath(); ctx.moveTo(x0, y(p.a)); ctx.lineTo(x1, y(q.a)); ctx.lineTo(x1, y(q.b)); ctx.lineTo(x0, y(p.b)); ctx.fill();
      }
      return false;
    } } : {}),
  });
  window.PT = { TOOLS, INDS, all, COL, alpha, V, N, sg, env };
})();
