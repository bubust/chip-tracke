/* B285 跑圖練習：畫面。計算在 practice-core.js、畫圖工具和指標在 practice-tools.js、規則在 PLAN-B285.md */
(function () {
  'use strict';
  const K = window.klinecharts, $ = id => document.getElementById(id), { N, sg, COL, alpha, V, TOOLS, INDS, all, env } = PT;
  const phone = matchMedia('(max-width:900px)'), ST = '/regime/static/', KEY = 'px-run', SET = 'px-set', WAIT = 'px-wait';
  const ls = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) || d; } catch (e) { return d; } };
  const put = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* 存滿或無痕：這次用完就算 */ } };
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const cls = v => v > 0 ? 'up' : v < 0 ? 'dn' : '', pt = v => `<span class="${cls(v)}">${sg(v)}</span>`;
  const hm = t => new Date((t + 28800) * 1e3).toISOString().slice(11, 16), md = d => `${+d.slice(5, 7)}/${+d.slice(8)}`;
  const KIND = { stop: '停損', tp: '停利', cost: '回到成本', trail: '移動停損', hand: '自己平', close: '收盤平倉', quit: '提早結束' };
  const WHY = ['突破', '拉回', '第 3 浪', '假突破', '背離', '均線', '型態', '憑感覺'];
  const cfg = { ind: ['ma', 'macd'], par: {}, lots: 2, stop: 'k3', tp: 200, spd: 0, mag: true, tf: 5, n: 3, day: true, hold: false, vol: false, ...ls(SET, {}) };
  const saveCfg = () => put(SET, cfg);

  /* ── 資料 ── */
  let ROWS = [], STATIC = '', VOL = [], RUNS = [], G = null, ch = null, feed = null, OFF = false, lastTs = 0, list = [], why = '', tool = null, sel = null, timer = null, busy = false, info = null;
  const months = {};
  const get = async u => { const r = await fetch(u); if (!r.ok) throw new Error(r.status); return r.json(); };
  // STATIC＝存檔的最後一天；之後的日子由伺服器給（日 K 接在 ROWS 後面，能出題的要前一晚和白天都完整＝VOL）
  const allDays = () => ROWS.map(r => r[0]).filter(d => d >= '2024-01-02' && d <= STATIC).concat(VOL.filter(d => d > STATIC));
  const addMonth = (m, k) => { const d = new Date(Date.UTC(+m.slice(0, 4), +m.slice(5, 7) - 1 + k, 1)); return d.toISOString().slice(0, 7); };
  async function loadMonth(m, vol) {
    const key = m + (vol ? 'v' : '');
    if (months[key]) return months[key];
    const [a, b] = await Promise.all([m <= STATIC.slice(0, 7) ? get(`${ST}watch_bt/${m}.json`) : {}, vol || m >= STATIC.slice(0, 7) ? get(`/api/wave/practice/bars?m=${m}`).then(r => r.days || {}).catch(e => { if (vol || m >= STATIC.slice(0, 7)) throw e; return {}; }) : {}]);
    const out = {};
    for (const [d, e] of Object.entries(a)) {
      const w = b[d], s = [...e.s], v = s.map(y => { const i = w ? w.s.findIndex(x => x[0] === y[0]) : -1; return i >= 0 && w.v[i].length >= y[3].length / 4 ? w.v[i] : null; });
      if (w) w.s.forEach((x, i) => { if (!s.some(y => y[0] === x[0])) { s.push(x); v.push(w.v[i]); } });      // 存檔最後一天沒有晚上那盤：用伺服器的補
      out[d] = { s, v };
    }
    for (const [d, e] of Object.entries(b)) if (!out[d] && d > STATIC) out[d] = e;
    return (months[key] = out);
  }
  // 一題需要的 5 分 K：開始前 15 個交易日（給均線、指標暖身）到最後一天
  async function loadBars(d0, n, vol) {
    const days = allDays(), z = days[days.indexOf(d0) + n - 1];
    if (!z) throw new Error(OFF ? 'net' : 'days');
    const ms = [];
    for (let m = addMonth(d0, -1); m <= z.slice(0, 7); m = addMonth(m, 1)) if (m >= '2024-01') ms.push(m);
    const got = Object.assign({}, ...await Promise.all(ms.map(m => loadMonth(m, vol))));
    const ok = new Set(days);
    let B = PX.unpack(got).filter(b => b.td <= STATIC || ok.has(b.td));
    const ds = PX.dates(B), from = ds[Math.max(0, ds.indexOf(d0) - 15)];
    B = B.filter(b => b.td >= from && b.td <= z);
    if (vol) { let i = B.length; while (i && B[i - 1].v != null) i--; const d = i ? B[i - 1].td : null; if (B.length - i > 900) B = B.filter(b => !d || b.td > d); }
    return { B, st: PX.settles(ds) };
  }

  /* ── 出題 ── */
  async function open(q, keep) {
    const { B: raw, st } = await loadBars(q.d0, q.n, q.vol);
    let i0 = raw.findIndex(b => b.td === q.d0 && (!q.day || !b.night));
    if (i0 < 1) throw new Error('start');
    const kk = PX.BASE / raw[i0 - 1].c, k = q.rnd ? kk : 1, B = PX.scale(raw, k), Q = PX.question(B, q.d0, q.n, q.day, q.hold, st);
    if (!Q) throw new Error('question');
    G = { q, B, Q, k, kk, S: keep ? keep.S : PX.fresh(Q), hasVol: B.every(b => b.v != null), done: false, days: PX.dates(B) };
    G.zero = G.days.indexOf(q.d0);
    if (keep && !(G.S.i >= Q.start && G.S.i <= Q.end)) throw new Error('state');
    why = ''; stopPlay();
    cfg.tf = keep ? keep.tf : cfg.tf;
    chart();
    ch.removeOverlay();
    ch.setSymbol({ ticker: q.id, pricePrecision: 0, volumePrecision: 0 });
    setTf(cfg.tf, true);
    if (keep) for (const o of keep.draw || []) addDraw(o);
    paint();
  }
  const rid = () => Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 8);
  async function deal(o) {
    if (busy) return; busy = true;
    const days = allDays(), seen = new Set();
    for (const r of RUNS) { const i = days.indexOf(r.d0); if (i >= 0) days.slice(i, i + r.n).forEach(d => seen.add(d)); }
    // 存檔以後的結算日：伺服器的 5 分 K 前一晚就換到下個月，會跳一段假的價差，不出題（日 K 照畫）
    const sw = new Set(PX.settles(days).filter(d => d > STATIC)), roll = i => days.slice(i, i + o.n).some(d => sw.has(d));
    let d0 = o.d0, vol = false;
    try {
      if (o.rnd) {
        const pool = days.filter((d, i) => i >= 22 && i + o.n <= days.length && !roll(i) && (!o.vol || (VOL.indexOf(d) >= 6 && VOL.includes(days[i + o.n - 1]))));
        const news = pool.filter(d => { const i = days.indexOf(d); return !days.slice(i, i + o.n).some(x => seen.has(x)); }), p = news.length ? news : pool;
        if (!p.length) { toast(o.vol ? '有成交量的日子還不夠出題' : '沒有題目可以出'); return; }
        d0 = p[Math.floor(Math.random() * p.length)];
      } else {
        d0 = days.find((d, i) => d >= o.d0 && i >= 22);
        if (!d0) { toast('這天沒有資料，請換一天'); return; }
        if (days.indexOf(d0) + o.n > days.length) o.n = Math.max(1, days.length - days.indexOf(d0));
        if (roll(days.indexOf(d0))) { toast('這幾天碰到結算換月，價位接不起來，請換一天'); return; }
      }
      const i = days.indexOf(d0), rng = days.slice(i, i + o.n);
      vol = rng.every(d => VOL.includes(d)) && VOL.indexOf(d0) >= 6;
      closePop();
      await open({ id: rid(), d0, n: o.n, day: o.day, hold: o.hold, rnd: o.rnd ? 1 : 0, vol, seen: rng.some(d => seen.has(d)) ? 1 : 0 });
      keepRun();
      if (o.rnd === 0 && d0 !== o.d0) toast(`${md(o.d0)} 沒有開盤，從 ${md(d0)} 開始`);
    } catch (e) { console.warn('[practice]', e); toast('這一題的資料讀不到，請再試一次'); start(); } finally { busy = false; }
  }
  function keepRun() { if (G && !G.done) put(KEY, { q: G.q, S: G.S, tf: cfg.tf, draw: draws() }); }

  /* ── 圖 ── */
  // 隨機題不寫日期：第 1 天＝開始那天，前 3 天＝開始前第 3 天
  const hide = () => G.q.rnd && !G.done;
  function dayName(td, full, ts) {
    if (!td) return '';
    if (!hide()) { if (ts && cfg.tf !== 'D') td = new Date(ts + 288e5).toISOString().slice(0, 10); return full ? td.replace(/-/g, '/') : md(td); }      // 晚上寫真的日期；隨機題寫第幾個交易日
    let i = G.days.indexOf(td);
    if (i < 0) { const r = ROWS.findIndex(x => x[0] === td), z = ROWS.findIndex(x => x[0] === G.days[0]); i = r - z; }
    i -= G.zero;
    return i >= 0 ? `第 ${i + 1} 天` : `前 ${-i} 天`;
  }
  function barAt(ts) { let a = 0, b = list.length - 1; if (b < 0 || ts > list[b].timestamp) return null; while (a < b) { const m = (a + b + 1) >> 1; if (list[m].timestamp <= ts) a = m; else b = m - 1; } return list[a]; }
  function fmt({ timestamp, type, template }) {
    if (!G) return '';
    const b = barAt(timestamp);
    if (cfg.tf === 'D') return b ? dayName(b.td, type !== 'xAxis') : '';
    if (type === 'xAxis') return /[Hhm]{2}/.test(template) ? hm(timestamp / 1e3) : b ? dayName(b.td, false, timestamp) : '';
    return `${b ? dayName(b.td, true, timestamp) + ' ' : ''}${hm(timestamp / 1e3)}`;
  }
  const make = () => {
    list = (cfg.tf === 'D' ? PX.daily(ROWS, G.B, G.S.i, G.k) : PX.agg(G.B, G.S.i, cfg.tf)).map(b => { if (!G.hasVol) delete b.volume; return b; });
    lastTs = list.length ? list[list.length - 1].timestamp : 0;
    return list;
  };
  function chart() {
    if (ch) return;
    K.registerLocale('zh-TW', { time: '', open: '', high: '', low: '', close: '', volume: '', change: '', turnover: '', second: '', minute: '', hour: '', day: '', week: '', month: '', year: '' });
    const up = COL.up, dn = COL.dn, tx = V('--chart-text'), gd = V('--chart-grid'), fam = getComputedStyle(document.body).fontFamily, size = phone.matches ? 12 : 13;
    const ax = { axisLine: { color: gd }, tickLine: { color: gd }, tickText: { color: tx, size, family: fam } }, cr = { line: { color: V('--chart-cross') }, text: { backgroundColor: '#5b6170', borderColor: '#5b6170', size, family: fam } };
    const leg = { size, family: fam, color: tx, marginLeft: phone.matches ? 4 : 6, marginRight: phone.matches ? 2 : 6, marginTop: 3, marginBottom: 2 };
    ch = K.init('ch', {
      timezone: 'Asia/Taipei', locale: 'zh-TW', formatter: { formatDate: fmt },
      styles: {
        grid: { horizontal: { color: gd }, vertical: { color: gd } },
        candle: {
          bar: { upColor: up, downColor: dn, noChangeColor: up, upBorderColor: up, downBorderColor: dn, noChangeBorderColor: up, upWickColor: up, downWickColor: dn, noChangeWickColor: up },
          priceMark: { high: { color: tx, textSize: 12, textFamily: fam }, low: { color: tx, textSize: 12, textFamily: fam }, last: { upColor: up, downColor: dn, noChangeColor: up, text: { size, family: fam } } },
          tooltip: { title: { show: false }, legend: { ...leg, template: ({ prev, current: b }) => {
            if (!b) return [];
            const c = b.close >= b.open ? up : dn, d = prev ? b.close - prev.close : 0, v = (t, x) => ({ title: { text: t, color: tx }, value: { text: N(x), color: c } });
            return [{ title: { text: cfg.tf === 'D' ? dayName(b.td, true) : `${dayName(b.td, false, b.timestamp)} ${hm(b.timestamp / 1e3)}`, color: tx }, value: { text: '', color: tx } }, v('開 ', b.open), v('高 ', b.high), v('低 ', b.low), v('收 ', b.close), ...(phone.matches ? [] : [{ title: { text: '', color: tx }, value: { text: `${sg(d)}`, color: d >= 0 ? up : dn } }])];
          } } },
        },
        indicator: { lastValueMark: { show: false }, tooltip: { title: { size, family: fam, color: tx, showParams: false }, legend: leg } },
        xAxis: ax, yAxis: ax, crosshair: { horizontal: cr, vertical: cr }, separator: { color: gd, size: 1 },
      },
    });
    ch.setDataLoader({
      getBars: ({ type, callback }) => callback(type === 'init' && G ? make() : [], false),
      subscribeBar: ({ callback }) => { feed = callback; }, unsubscribeBar: () => { feed = null; },
    });
    ch.setBarSpace(phone.matches ? 6 : 8); ch.setOffsetRightDistance(phone.matches ? 46 : 90);
    new ResizeObserver(() => requestAnimationFrame(() => { if (!$('box').offsetWidth) stopPlay(); else ch.resize(); })).observe($('box'));
  }
  function setTf(tf, force) {
    if (cfg.tf === tf && !force) return;
    cfg.tf = tf; env.daily = tf === 'D'; saveCfg();
    const p = tf === 'D' ? { type: 'day', span: 1 } : { type: 'minute', span: tf }, now = ch.getPeriod && ch.getPeriod();
    if (now && now.type === p.type && now.span === p.span) ch.resetData(); else ch.setPeriod(p);
    ch.scrollToRealTime();
    indicators(); marks(); keepRun(); paint();
  }
  function push() {
    const old = lastTs, L = make();
    if (feed) for (const b of L) if (b.timestamp >= old) feed(b);
  }
  // 指標：主圖疊著放、副圖一個一格
  function indicators() {
    ch.removeIndicator();
    const h = phone.matches ? 82 : 104;
    for (const k of cfg.ind) {
      const x = all[k];
      if (!x || (x.vol && !G.hasVol)) continue;
      const pane = x.main ? 'candle_pane' : 'p_' + k;
      ch.createIndicator({ name: 'px_' + k, id: 'i_' + k, paneId: pane, calcParams: cfg.par[k] || x.p }, true);
      if (!x.main) { ch.setPaneOptions({ id: pane, height: h, minHeight: 50 }); ch.overrideYAxis({ paneId: pane, gap: { top: 24, bottom: 6 } }); }
    }
  }
  function toggleInd(k) {
    const x = all[k], i = cfg.ind.indexOf(k), top = phone.matches ? 2 : 4;
    if (i >= 0) cfg.ind.splice(i, 1);
    else {
      cfg.ind.push(k);
      const sub = cfg.ind.filter(a => !all[a].main);
      if (!x.main && sub.length > top) { cfg.ind.splice(cfg.ind.indexOf(sub[0]), 1); toast(`下面最多放 ${top} 格，先收起「${all[sub[0]].n}」`); }
    }
    info = k; saveCfg(); indicators(); side();
  }

  /* ── 畫圖 ── */
  const COLORS = [COL.blue, COL.orange, COL.purple, COL.up, COL.dn, COL.mute];
  const sty = (c, w) => ({ line: { color: c, size: w || 2 }, rect: { style: 'stroke_fill', color: alpha(c, .12), borderColor: c, borderSize: 1 }, polygon: { style: 'fill', color: alpha(c, .10) }, text: { color: c, size: 13, weight: 600, backgroundColor: alpha(V('--chart-bg'), .8), borderColor: 'transparent', paddingLeft: 3, paddingRight: 3, paddingTop: 1, paddingBottom: 1 }, point: { color: c, borderColor: alpha(c, .35), activeColor: c, activeBorderColor: alpha(c, .35), radius: 5, activeRadius: 6, activeBorderSize: 4 } });
  const draws = () => ch ? ch.getOverlays({ groupId: 'draw' }).filter(o => o.currentStep === -1 || o.points.length).map(o => ({ name: o.name, points: o.points.map(p => ({ timestamp: p.timestamp, value: p.value })), c: (o.styles && o.styles.line && o.styles.line.color) || COLORS[0], ext: o.extendData || null })) : [];
  function addDraw(o) {
    const t = TOOLS.flatMap(g => g[1]).find(x => x[0] === o.name);
    if (!t) return null;
    const noDel = e => { if (e.preventDefault) e.preventDefault(); };
    return ch.createOverlay({
      name: o.name, groupId: 'draw', styles: sty(o.c || COLORS[0]), extendData: o.ext || null, ...(o.points ? { points: o.points } : {}), mode: cfg.mag && o.name !== 'brush' ? 'weak_magnet' : 'normal', modeSensitivity: 10,
      onDrawEnd: e => { setTool(null); keepRun(); setTimeout(() => pick(e.overlay), 0); }, onPressedMoveEnd: keepRun, onSelected: e => pick(e.overlay), onDeselected: () => pick(null), onRightClick: noDel,
    });
  }
  function setTool(t) {
    if (tool && tool.id && !t) { const o = ch.getOverlays({ id: tool.id })[0]; if (o && o.currentStep !== -1 && tool.cancel) ch.removeOverlay({ id: tool.id }); }
    tool = null;
    if (t) { pick(null); sheet(null); tool = { k: t[0], id: addDraw({ name: t[0], ...(t[0] === 'pxText' ? { ext: { text: '寫字' } } : {}) }) }; $('tip').firstElementChild.textContent = `${t[1]}：${t[2]}`; }
    $('tip').hidden = !t; side();
  }
  function cancelTool() { if (tool) { tool.cancel = true; setTool(null); } }
  function pick(o) {
    if (tool && o) return;
    sel = o && o.groupId === 'draw' ? o.id : null;
    const el = $('sel'); el.hidden = !sel;
    if (!sel) return;
    const c = o.styles && o.styles.line && o.styles.line.color;
    el.innerHTML = (o.name === 'pxText' ? `<input id="sel-t" maxlength="40" aria-label="文字" value="${esc((o.extendData && o.extendData.text) || '')}">` : '') + COLORS.map(x => `<button type="button" class="c" style="background:${x}" aria-label="換顏色" aria-pressed="${x === c}" data-c="${x}"></button>`).join('') + '<button type="button" id="sel-x">刪除</button>';
    el.querySelectorAll('.c').forEach(b => { b.onclick = () => { ch.overrideOverlay({ id: sel, styles: sty(b.dataset.c) }); el.querySelectorAll('.c').forEach(y => y.setAttribute('aria-pressed', y === b)); keepRun(); }; });
    $('sel-x').onclick = del;
    const t = $('sel-t'); if (t) { t.oninput = () => { ch.overrideOverlay({ id: sel, extendData: { text: t.value || ' ' } }); keepRun(); }; if (!phone.matches) t.select(); }
  }
  function del() { if (!sel) return; ch.removeOverlay({ id: sel }); pick(null); keepRun(); side(); }

  // 成本、停損、停利的線＋進出場記號
  function marks() {
    if (!ch || !G) return;
    ch.removeOverlay({ groupId: 'mark' }); ch.removeOverlay({ groupId: 'line' });
    const p = G.S.pos, ts = t => { const b = barAt(t * 1e3); return b ? b.timestamp : t * 1e3; };
    const mk = (t, px, text, up, c) => ch.createOverlay({ name: 'pxMark', groupId: 'mark', lock: true, points: [{ timestamp: ts(t), value: px }], extendData: { text, up, c } });
    for (const t of G.S.trades.concat(p ? [p] : [])) {
      mk(t.et, t.ep, t.side > 0 ? '多' : '空', t.side > 0, t.side > 0 ? COL.up : COL.dn);
      for (const f of t.fills) mk(f.t, f.px, `${KIND[f.kind]} ${sg(t.side * (f.px - t.ep))}`, t.side < 0, t.side * (f.px - t.ep) > 0 ? COL.up : '#6b7280');
    }
    if (!p) return;
    const t0 = list[list.length - 1].timestamp, L = (id, v, text, c, drag) => ch.createOverlay({
      name: 'pxLine', id, groupId: 'line', lock: !drag, points: [{ timestamp: t0, value: v }], extendData: { text, c, drag }, zLevel: 5, onRightClick: e => { if (e.preventDefault) e.preventDefault(); },
      ...(drag ? { onPressedMoveEnd: e => { const y = e.overlay.points[0].value; setTimeout(() => move(id, y), 0); } } : {}),
    });
    L('l-ep', p.ep, `成本 ${N(p.ep)}`, COL.blue, false);
    L('l-sl', p.sl, `停損 ${N(p.sl)}（${sg(p.side * (p.sl - p.ep))}）`, '#6b7280', !G.done);
    if (p.tp != null) L('l-tp', p.tp, `停利 ${N(p.tp)}（${sg(p.side * (p.tp - p.ep))}）`, COL.up, !G.done);
  }
  function move(id, v) {
    const ok = id === 'l-tp' ? PX.moveTp(G.S, G.B, v) : PX.moveStop(G.S, G.B, v);
    if (!ok) toast(id === 'l-tp' ? '停利要放在還沒走到的那一邊' : `停損要放在現在價格的${G.S.pos && G.S.pos.side > 0 ? '下面' : '上面'}`);
    marks(); keepRun(); paint();
  }

  /* ── 走圖、下單 ── */
  function go(f) {
    if (!G || G.done) return;
    const ev = f();
    push(); if (ev.length) marks(); keepRun();
    const x = ev.filter(e => e.type === 'exit');
    if (x.length) { stopPlay(); const r = G.S.pos ? null : G.S.trades[G.S.trades.length - 1]; toast(r ? `${KIND[x[x.length - 1].kind]}出場，這筆${r.lots > 1 ? '兩張合計' : ''} ${sg(r.pts)} 點` : `第一張${KIND[x[0].kind]}，另一張停損在 ${N(G.S.pos.sl)}`); }
    if (PX.over(G.S, G.Q)) return end();
    paint();
  }
  const next = () => go(() => PX.advance(G.S, G.B, G.Q, cfg.tf));
  const SPD = [['慢', 1200], ['中', 600], ['快', 220]];
  function stopPlay() { clearInterval(timer); timer = null; $('b-play').textContent = '自動跑'; }
  function play() { if (timer) return stopPlay(); if (!G || G.done) return; timer = setInterval(next, SPD[cfg.spd][1]); $('b-play').textContent = '停'; sheet(null); }
  // 停損放哪裡：最近幾根 K 棒（看現在的週期）的低點／高點，或固定點數
  function stopFor(side) {
    if (/^\d+$/.test(cfg.stop)) return { dist: +cfg.stop, d: +cfg.stop };
    const a = list.slice(-(+cfg.stop.slice(1))), px = side > 0 ? Math.min(...a.map(b => b.low)) - 1 : Math.max(...a.map(b => b.high)) + 1;
    return { stop: px, d: Math.max(PX.MINSTOP, side * (PX.lastPx(G.S, G.B) - px)) };
  }
  function buy(side) {
    if (!G || G.done) return;
    const s = stopFor(side);
    if (!PX.order(G.S, G.B, G.Q, { side, stop: s.stop, dist: s.dist, tp: cfg.tp || null, lots: cfg.lots, why, tf: cfg.tf })) return toast('這一盤收了，按「下一根」走到下一盤再下單');
    why = '';
    go(() => PX.advance(G.S, G.B, G.Q, 5));
  }
  function out(lots) { if (G && !G.done && PX.flat(G.S, G.B, G.Q, lots)) go(() => PX.advance(G.S, G.B, G.Q, 5)); }

  /* ── 畫面 ── */
  const won = () => G.S.trades.reduce((a, t) => a + t.pts, 0);
  function paint() {
    if (!G) return;
    const S = G.S, p = S.pos, b = G.B[S.i - 1], day = Math.max(1, G.days.indexOf(b.td) - G.zero + 1), before = S.i === G.Q.start;
    $('qi').innerHTML = `${G.done ? (G.q.n > 1 ? `${md(G.Q.days[0])}～${md(G.Q.days[G.q.n - 1])}` : md(G.Q.days[0])) : hide() ? `第 ${day} 天` : before ? md(G.q.d0) : md(new Date((b.t + 28800) * 1e3).toISOString().slice(0, 10))}${G.done ? '' : ` ${before ? '還沒開盤' : hm(b.t + 300)}`}<small>${G.done ? '看完了' : `共 ${G.q.n} 天`}${G.q.hold && G.Q.settle.includes(b.td) ? '・今天結算' : ''}${G.q.seen ? '・看過的題，不算成績' : ''}</small>`;
    const o = Math.round(PX.openPts(S, G.B)), w = Math.round(won()), can = !G.done && PX.canOrder(S, G.B, G.Q);
    $('st').innerHTML = p ? `${p.side > 0 ? '做多' : '做空'} ${p.left} 張　${pt(o)} 點${p.lots > 1 ? '<small>合計</small>' : ''}<small>成本 ${N(p.ep)}・停損 ${N(p.sl)}${S.trades.length ? `・前面 ${sg(w)}` : ''}</small>`
      : G.done ? `這一題 ${pt(w)} 點<small>${S.trades.length} 筆</small>` : `空手${S.trades.length ? `　已經 ${pt(w)} 點` : ''}<small>${S.trades.length ? `${S.trades.length} 筆` : ''}${can ? '' : before ? '按「下一根」開始' : '收盤了，按「下一根」走到下一盤'}</small>`;
    $('b-buy').hidden = $('b-sell').hidden = !!p || G.done; $('b-buy').disabled = $('b-sell').disabled = !can;
    $('b-half').hidden = !p || p.left < 2; $('b-flat').hidden = !p;
    $('b-next').textContent = G.done ? '再一題' : '下一根'; $('b-play').disabled = $('b-skip').disabled = G.done;
    $('b-skip').textContent = b.last ? '到下一盤' : '到收盤';
    document.querySelectorAll('#tf button').forEach(x => x.setAttribute('aria-pressed', x.dataset.v === String(cfg.tf)));
    side();
  }
  const chips = (a, on, attr) => `<div class="chips">${a.map(([v, t, off, tip]) => `<button type="button" ${attr}="${esc(v)}" aria-pressed="${on(v)}"${off ? ' disabled' : ''}${tip ? ` title="${esc(tip)}"` : ''}>${esc(t)}</button>`).join('')}</div>`;
  const X = '<button type="button" class="x">收起</button>';
  function side() {
    if (!G) return;
    const p = G.S.pos, live = !G.done, act = document.activeElement;
    if (act && act.closest && act.closest('.pr') && $('side').contains(act)) return;      // 正在改參數，先不要重畫
    const s = { 1: stopFor(1).d, '-1': stopFor(-1).d }, kb = /^k/.test(cfg.stop);
    $('s-trade').innerHTML = p && live ? `<h2>這一筆${X}</h2><div class="f"><span>停損</span><button type="button" data-mv="-10">−10</button><b>${N(p.sl)}</b><button type="button" data-mv="10">+10</button><button type="button" data-mv="0"${p.side * (PX.lastPx(G.S, G.B) - p.ep) < 1 ? ' disabled' : ''}>拉到成本</button></div>${p.tp != null ? `<div class="f"><span>停利</span><b>${N(p.tp)}</b><span class="dim">到了${p.left > 1 ? '先走一張，另一張停損拉到成本' : '就出場'}</span></div>` : ''}<div class="dim">停損、停利的線也可以直接在圖上拖。</div>`
      : `<h2>下單設定${X}</h2><div class="f"><span>幾張</span><div class="seg" id="t-lots">${[2, 1].map(n => `<button type="button" data-v="${n}" aria-pressed="${cfg.lots === n}">${n} 張</button>`).join('')}</div></div>
      <div class="f"><span>停損</span><select id="t-stop" aria-label="停損">${[['k1', '這根 K 棒的低點（做空看高點）'], ['k3', '最近 3 根的低點（做空看高點）'], ['k5', '最近 5 根的低點（做空看高點）'], ['50', '離進場 50 點'], ['100', '離進場 100 點'], ['150', '離進場 150 點']].map(([v, t]) => `<option value="${v}"${cfg.stop === v ? ' selected' : ''}>${t}</option>`).join('')}</select></div>
      <div class="f"><span>停利</span><select id="t-tp" aria-label="停利">${[100, 150, 200, 300, 500, 0].map(v => `<option value="${v}"${cfg.tp === v ? ' selected' : ''}>${v ? `${v} 點${cfg.lots > 1 ? '先走一張，另一張守成本' : '出場'}` : '不設，自己平'}</option>`).join('')}</select></div>
      <div class="dim">現在下單，${kb ? `做多大約賠 ${N(s[1])} 點停損，做空大約 ${N(s[-1])} 點` : `賠 ${cfg.stop} 點停損`}${cfg.lots > 1 ? '（每張）' : ''}</div>
      <h3>為什麼進場（可以不選，成績會分開算）</h3>${chips(WHY.map(w => [w, w]), v => v === why, 'data-w')}`;
    const n = draws().length;
    $('s-draw').innerHTML = `<h2>畫圖工具${n ? '<button type="button" id="d-all">全部刪掉</button>' : ''}${X}</h2>` + TOOLS.map(([g, a]) => `<h3>${g}</h3>${chips(a.map(t => [t[0], t[1], 0, t[2]]), v => !!tool && tool.k === v, 'data-t')}`).join('') + `<h3><label><input type="checkbox" id="d-mag"${cfg.mag ? ' checked' : ''}> 自動吸到 K 棒的高低點</label></h3>`;
    const x = info && all[info], par = x && (cfg.par[x.k] || x.p), on = x && cfg.ind.includes(x.k);
    const say = x ? `<div class="say"><b>${x.n}</b>　${x.h}${on && x.p.length ? `<div class="pr">${x.p.map((_, i) => `<label>${x.pn[i] || ''} <input type="number" inputmode="decimal" step="any" data-i="${i}" value="${par[i]}" aria-label="${x.n} ${x.pn[i] || '第 ' + (i + 1) + ' 個'}"></label>`).join('')}${cfg.par[x.k] ? '<button type="button" id="i-def">還原</button>' : ''}</div>` : ''}</div>` : '';
    $('s-ind').innerHTML = `<h2>指標${X}</h2>` + INDS.map(([g, a], i) => `<h3>${g}</h3>${chips(a.map(y => [y.k, y.n, y.vol && !G.hasVol, y.h]), v => cfg.ind.includes(v) && !(all[v].vol && !G.hasVol), 'data-k')}${x && !!x.main === !i ? say : ''}`).join('') + (G.hasVol ? '' : `<div class="dim" style="margin-top:10px">這一題沒有成交量，要用到量的指標先不能選。${VOL.length > 8 ? '換一題時可以勾「要有成交量」。' : ''}</div>`);
  }
  $('side').addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    const d = b.dataset;
    if (b.classList.contains('x')) return sheet(null);
    if (d.t) { const t = TOOLS.flatMap(g => g[1]).find(y => y[0] === d.t); if (tool && tool.k === d.t) return cancelTool(); cancelTool(); return setTool(t); }
    if (d.k) return toggleInd(d.k);
    if (d.w) { why = why === d.w ? '' : d.w; return side(); }
    if (d.mv) { const p = G.S.pos; return p && move('l-sl', d.mv === '0' ? p.ep : p.sl + +d.mv); }
    if (b.parentElement.id === 't-lots') { cfg.lots = +d.v; saveCfg(); return side(); }
    if (b.id === 'd-all') { ch.removeOverlay({ groupId: 'draw' }); pick(null); keepRun(); return side(); }
    if (b.id === 'i-def') { delete cfg.par[info]; saveCfg(); indicators(); side(); }
  });
  $('side').addEventListener('change', e => {
    const t = e.target;
    if (t.id === 't-stop') cfg.stop = t.value; else if (t.id === 't-tp') cfg.tp = +t.value; else if (t.id === 'd-mag') cfg.mag = t.checked;
    else if (t.dataset.i != null) {
      const x = all[info], v = +t.value, i = +t.dataset.i, whole = Number.isInteger(x.p[i]) && !/倍/.test(x.pn[i] || '');
      if (!(v > 0) || v > 400 || (whole && !Number.isInteger(v))) { t.value = (cfg.par[x.k] || x.p)[i]; return toast(whole ? '請填 1～400 的整數' : '請填大於 0 的數字'); }
      cfg.par[x.k] = [...(cfg.par[x.k] || x.p)]; cfg.par[x.k][i] = v; indicators();
    } else return;
    saveCfg(); if (t.dataset.i == null) side();
  });
  function sheet(k) { const s = $('side'); if (!k || s.dataset.s === k) delete s.dataset.s; else { s.dataset.s = k; s.scrollTop = 0; } }
  let tt = null;
  function toast(m) { const t = $('toast'); t.textContent = m; t.hidden = false; clearTimeout(tt); tt = setTimeout(() => { t.hidden = true; }, 2600); }

  /* ── 視窗：出題、結果、成績 ── */
  function pop(h) { stopPlay(); sheet(null); $('pop').hidden = false; const d = $('pop').firstElementChild; d.innerHTML = h; d.scrollTop = 0; const f = d.querySelector('.go'); if (f && !phone.matches) f.focus({ preventScroll: true }); }
  function closePop() { $('pop').hidden = true; }
  $('pop').addEventListener('click', e => { if (e.target === $('pop') && G) closePop(); });
  const seg = (id, a, v) => `<div class="seg" id="${id}">${a.map(([x, t]) => `<button type="button" data-v="${x}" aria-pressed="${String(x) === String(v)}">${t}</button>`).join('')}</div>`;
  const wire = (id, f) => { $(id).onclick = e => { const b = e.target.closest('button'); if (!b) return; $(id).querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x === b)); f(b.dataset.v); }; };
  function start() {
    const go1 = G && !G.done && (G.S.trades.length || G.S.pos), days = allDays();
    pop(`<h1>${go1 ? '換一題' : '跑圖練習'}</h1><p class="dim">${go1 ? `手上這題會先結束、算進成績（已經做了 ${G.S.trades.length + (G.S.pos ? 1 : 0)} 筆）。` : '台指期以前的 K 棒一根一根往前走，自己決定做多、做空、平倉。看不到後面，日期跑完才揭曉。'}</p>
      <div class="f"><span>跑幾天</span>${seg('n-n', [[1, '1 天'], [3, '3 天'], [5, '5 天']], cfg.n)}</div>
      <div class="f"><span>時段</span>${seg('n-d', [[1, '只跑白天'], [0, '白天＋晚上']], cfg.day ? 1 : 0)}</div>
      ${VOL.length > 8 ? `<div class="f"><label><input type="checkbox" id="n-v"${cfg.vol ? ' checked' : ''}> 要有成交量（只有 ${md(VOL[6])} 以後的日子）</label></div>` : ''}
      <div class="end"><button type="button" class="go" id="n-go">隨機出一題</button>${G ? '<button type="button" id="n-x">回去</button>' : ''}</div>
      <details><summary>自己挑日子、抱過夜、成交怎麼算</summary>
      <div class="f"><span>從哪天</span><input type="date" id="n-date" min="${days[22]}" max="${days[days.length - 1]}" value="${days[days.length - 3]}"><button type="button" id="n-pick">跑這天</button></div><p class="dim">自己挑的日子可能記得怎麼走，成績分開算。</p>
      <div class="f"><label><input type="checkbox" id="n-h"${cfg.hold ? ' checked' : ''}> 可以抱過夜（預設每一盤收盤就平倉）</label></div>
      <p class="dim">按下去＝下一根 5 分 K 的開盤價成交。停損停利每根 5 分 K 都檢查，同一根都碰到算停損，跳空跳過停損用開盤價。每張來回扣 0.02%（大約 8 點）。隨機題的價位換算成現在的大小，點數可以直接跟現在比。</p>${phone.matches ? '' : '<p class="dim">鍵盤：→ 或空白鍵＝下一根，Delete＝刪掉選到的線，Esc＝取消。</p>'}</details>`);
    wire('n-n', v => { cfg.n = +v; saveCfg(); }); wire('n-d', v => { cfg.day = v === '1'; saveCfg(); });
    if ($('n-v')) $('n-v').onchange = e => { cfg.vol = e.target.checked; saveCfg(); };
    $('n-h').onchange = e => { cfg.hold = e.target.checked; saveCfg(); };
    const run = o => { if (G && !G.done) record(); deal({ n: cfg.n, day: cfg.day, hold: cfg.hold, vol: cfg.vol && VOL.length > 8, ...o }); };
    $('n-go').onclick = () => run({ rnd: 1 });
    $('n-pick').onclick = () => { const v = $('n-date').value; if (!v) return toast('先選日期'); run({ rnd: 0, d0: v }); };
    if ($('n-x')) $('n-x').onclick = closePop;
  }
  // 結束一題：手上的單平掉、算「隨便挑時間」、存成績
  async function record() {
    if (!G || G.done) return;
    PX.finish(G.S, G.B); G.done = true; stopPlay(); cancelTool(); put(KEY, null);
    if (G.S.i <= G.Q.start) return;                       // 一根都沒走＝沒看過；走過就算看過，沒進場也要記
    G.S.trades.forEach((t, i) => { t.base = PX.randomBase(t, G.B, G.Q, G.S.i * 31 + i); });
    const now = new Date(Date.now() + 288e5).toISOString(), q = G.q;
    const run = { id: q.id, at: now.slice(0, 16).replace('T', ' '), d0: q.d0, n: q.n, k: Math.round(G.kk * 1e5) / 1e5, rnd: q.rnd, seen: q.seen, opt: { day: q.day ? 1 : 0, hold: q.hold ? 1 : 0 }, trades: G.S.trades };
    RUNS.unshift(run); put(WAIT, [...ls(WAIT, []), run]);
    const x = await flush();
    if (x) toast(x === 401 ? '還沒登入，成績先放在這台，登入後會存上去' : '還沒存到網站，先放在這台，下次打開會再存一次');
  }
  // 把還沒存的送出去；回 0＝都存好，不然回錯誤代碼。每次都重讀 WAIT：送的時候可能又跑完一題
  async function flush() {
    let bad = 0;
    for (const r of ls(WAIT, [])) {
      const s = await fetch('/api/wave/practice', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(r) }).then(x => x.status, () => 0);
      if ((s >= 200 && s < 300) || s === 400 || s === 413) { const a = ls(WAIT, []).filter(y => y.id !== r.id); put(WAIT, a.length ? a : null); }      // 格式不對的留著也存不進去，不要卡住後面的
      else { bad = s || 1; if (!s || s === 401) break; }
    }
    return bad;
  }
  const lots = t => t.lots > 1 ? '兩張' : '一張';
  const tRow = t => `<tr><td>${t.side > 0 ? '<span class="up">做多</span>' : '<span class="dn">做空</span>'}${lots(t)}　${hm(t.et)}<small>${t.fills.map(f => `${KIND[f.kind]} ${sg(t.side * (f.px - t.ep))}`).join('、')}${t.why ? `・${esc(t.why)}` : ''}${t.loosen ? `・停損往後拉 ${t.loosen} 次` : ''}</small></td><td><b>${pt(t.pts)}</b></td><td class="dim">${t.base == null ? '' : sg(t.base)}</td></tr>`;
  function end() {
    const had = !!(G.S.trades.length || G.S.pos);
    record();
    make(); setTf(cfg.tf, true);
    result(had);
  }
  function result(had) {
    const T = G.S.trades, w = Math.round(won()), d = G.Q.days, real = Math.round(G.B[G.Q.start - 1].c / G.k), ds = d.length > 1 ? `${d[0].replace(/-/g, '/')}～${md(d[d.length - 1])}` : d[0].replace(/-/g, '/');
    const a = G.B[G.Q.start - 1].c, z = G.B[G.S.i - 1].c;
    pop(`<h1>${had ? `這一題 ${pt(w)} 點` : '這一題沒有進場'}</h1><p>答案：${ds}，當時台指期約 ${N(real)} 點，這段走了 ${pt(z - a)} 點${G.q.rnd ? '（換算成現在的大小）' : ''}。</p>
      ${had ? `<table><tr><th>你的單</th><th>賺賠</th><th>隨便挑時間</th></tr>${T.map(tRow).join('')}</table><p class="dim">隨便挑時間＝這一題裡同方向、同樣停損停利，隨便挑 40 個時間進場的平均。比的是進場時機，方向看得準不準要看自己的賺賠。${T.some(t => t.lots > 1) ? '點數是兩張加起來。' : ''}</p>` : ''}
      <div class="end"><button type="button" class="go" id="r-new">再一題</button><button type="button" id="r-see">看圖</button><button type="button" id="r-rec">看全部成績</button></div>`);
    $('r-new').onclick = again; $('r-see').onclick = closePop; $('r-rec').onclick = stats;
  }
  const again = () => G.q.rnd ? deal({ n: cfg.n, day: cfg.day, hold: cfg.hold, vol: cfg.vol && VOL.length > 8, rnd: 1 }) : start();
  const rowsOf = R => R.flatMap(r => r.trades.map(t => { const k = r.rnd ? 1 : r.k || 1; return { pts: t.pts * k, base: t.base == null ? null : t.base * k, g: r.id, t }; }));
  function stats() {
    const R = RUNS.filter(r => !r.seen && r.rnd), P = RUNS.filter(r => !r.seen && !r.rnd), rows = rowsOf(R), s = PX.stat(rows);
    const head = !s.n ? '還沒有成績' : s.ok === 1 ? `進場時機比隨便挑好，每筆多 ${N(s.diff)} 點` : s.ok === -1 ? `進場時機比隨便挑差，每筆少 ${N(-s.diff)} 點` : s.ok === 0 ? '進場時機跟隨便挑差不多' : `還看不出來，再做 ${s.n < PX.NEED ? `${PX.NEED - s.n} 筆` : `${Math.max(1, PX.NEEDQ - (s.g || 0))} 題`}`;
    const sub = !s.n ? '有進場的題目跑完就會算在這裡。' : s.ok == null ? `滿 ${PX.NEED} 筆、至少 ${PX.NEEDQ} 題才判斷，太少筆只是運氣。` : `實際平均每筆 ${sg(s.avg)} 點；同方向、隨便挑時間進場是 ${sg(s.base)} 點，誤差大約 ±${N(2 * s.se)} 點。這裡只比時機，方向看得準不準看實際賺賠。`;
    const grp = (t, f) => { const m = {}; rows.forEach(r => { const k = f(r.t); if (k) (m[k] = m[k] || []).push(r); }); const e = Object.entries(m).sort((a, b) => b[1].length - a[1].length); return e.length ? `<table><tr><th>${t}</th><th>筆數</th><th>賺的比例</th><th>平均每筆</th></tr>${e.map(([k, a]) => { const x = PX.stat(a); return `<tr><td>${esc(k)}</td><td>${x.n}</td><td>${x.win}%</td><td>${pt(x.avg)}</td></tr>`; }).join('')}</table>` : ''; };
    const p = PX.stat(rowsOf(P));
    pop(`<h1>${head}</h1><p class="dim">${sub}</p>${s.n ? `<div class="tiles"><div><span>做了</span><b>${s.n} 筆</b></div><div><span>賺的比例</span><b>${s.win}%</b></div><div><span>平均每筆</span><b>${pt(s.avg)}</b></div><div><span>合計</span><b>${pt(s.sum)}</b></div></div>
      <p>賺的時候平均 ${s.up == null ? '—' : pt(s.up)} 點，賠的時候平均 ${s.dn == null ? '—' : pt(s.dn)} 點。</p>
      ${grp('進場理由', t => t.why || '沒選')}<details><summary>做多做空、停損有沒有往後拉、看哪個週期</summary>${grp('方向', t => t.side > 0 ? '做多' : '做空')}${grp('停損', t => t.loosen ? '往後拉過' : '沒往後拉')}${grp('看哪個週期下單', t => t.tf === 'D' ? '日 K' : `${t.tf} 分`)}</details>` : ''}
      ${p.n ? `<p class="dim">自己挑日子的另外算：${p.n} 筆，平均每筆 ${sg(p.avg)} 點。</p>` : ''}
      ${RUNS.length ? `<details><summary>每一題（${RUNS.length}）</summary><table>${RUNS.slice(0, 60).map(r => `<tr><td>${r.d0.replace(/-/g, '/')} 起 ${r.n} 天<small>${r.at.slice(5).replace('-', '/')} 做・${r.trades.length ? `${r.trades.length} 筆` : '沒進場'}${r.seen ? '・看過，不算' : r.rnd ? '' : '・自己挑'}</small></td><td>${r.trades.length ? pt(Math.round(r.trades.reduce((a, t) => a + t.pts, 0))) : '—'}</td></tr>`).join('')}</table></details>` : ''}
      <div class="end"><button type="button" class="go" id="c-x">${G ? '回去' : '開始練習'}</button></div>`);
    $('c-x').onclick = () => G ? closePop() : start();
  }

  /* ── 接線 ── */
  $('b-next').onclick = () => G && G.done ? again() : next();
  $('b-play').onclick = play; $('b-skip').onclick = () => go(() => PX.toNext(G.S, G.B, G.Q));
  $('b-spd').textContent = `速度 ${SPD[cfg.spd][0]}`;
  $('b-spd').onclick = () => { cfg.spd = (cfg.spd + 1) % 3; saveCfg(); $('b-spd').textContent = `速度 ${SPD[cfg.spd][0]}`; if (timer) { stopPlay(); play(); } };
  $('b-buy').onclick = () => buy(1); $('b-sell').onclick = () => buy(-1); $('b-half').onclick = () => out(1); $('b-flat').onclick = () => out(0);
  $('b-new').onclick = start; $('b-rec').onclick = stats; $('tip').querySelector('button').onclick = cancelTool;
  document.querySelectorAll('#tf button').forEach(b => { b.onclick = () => G && setTf(b.dataset.v === 'D' ? 'D' : +b.dataset.v); });
  document.querySelectorAll('#bar [data-s]').forEach(b => { b.onclick = () => sheet(b.dataset.s); });
  addEventListener('keydown', e => {
    if (/INPUT|SELECT|TEXTAREA/.test(e.target.tagName) || e.ctrlKey || e.metaKey || e.altKey) return;
    if (!$('pop').hidden) { if (e.key === 'Escape' && G) closePop(); return; }
    const k = e.key;
    if (k === 'ArrowRight' || k === ' ') { e.preventDefault(); if (e.target.blur) e.target.blur(); next(); } else if (k === 'Escape') { cancelTool(); sheet(null); } else if ((k === 'Delete' || k === 'Backspace') && sel) { e.preventDefault(); del(); }
  }, true);
  addEventListener('pagehide', keepRun);

  (async () => {
    try {
      const [r, x] = await Promise.all([get(ST + 'practice-daily.json'), get('/api/wave/practice').catch(() => ({ runs: [], vol: [], off: 1 }))]);
      OFF = !!x.off; STATIC = r[r.length - 1][0]; ROWS = r.concat((x.daily || []).filter(a => a[0] > STATIC)); VOL = x.vol || []; RUNS = x.runs || [];
      const w = ls(WAIT, []); if (w.length) flush(); RUNS = w.filter(a => !RUNS.some(b => b.id === a.id)).reverse().concat(RUNS);
      if (x.off) toast('以前的成績暫時讀不到，可以先練習');
      const keep = ls(KEY, null);
      if (keep) { try { await open(keep.q, keep); return; } catch (e) {
          console.warn('[practice] 接不回上次那題', e); G = null;
          if (!['days', 'start', 'question', 'state'].includes(e.message)) {           // 網路問題：單子留著，等一下再接
            pop('<h1>上次那一題還沒接上</h1><p>資料暫時讀不到，做過的單都還在。</p><div class="end"><button type="button" class="go" id="k-re">再試一次</button><button type="button" id="k-x">放掉那題，重新出題</button></div>');
            $('k-re').onclick = () => location.reload(); $('k-x').onclick = () => { put(KEY, null); start(); };
            return;
          }
          put(KEY, null);
        } }
      start();
    } catch (e) { console.warn('[practice]', e); pop('<h1>資料讀不到</h1><p>請檢查網路，再重新整理一次。</p><div class="end"><button type="button" class="go" onclick="location.reload()">重新整理</button></div>'); }
  })();
  window.PXAPP = { get G() { return G; }, get ch() { return ch; }, get list() { return list; }, cfg, draws, setTf, fmt };      // 給介面測試看
})();
