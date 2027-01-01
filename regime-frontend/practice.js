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
  const cfg = { ind: ['ma', 'macd'], par: {}, lots: 2, stop: 'auto', tp: 200, spd: 0, mag: true, tf: 5, n: 10, day: true, hold: false, wave: true, ...ls(SET, {}) };
  // B292 用戶 1/1「時間長一點」「進出場有問題」：以前存的設定換成新的預設（一題 10 天、停損自動），只換一次，之後照自己選的
  if (cfg.ver !== 292) { if (ls(SET, null)) { if (cfg.stop === 'k3') cfg.stop = 'auto'; if (cfg.n < 10) cfg.n = 10; } cfg.ver = 292; }
  const saveCfg = () => put(SET, cfg);

  /* ── 資料 ── */
  let ROWS = [], STATIC = '', VOL = [], RUNS = [], G = null, ch = null, feed = null, OFF = false, lastTs = 0, list = [], why = '', tool = null, sel = null, timer = null, busy = false, info = null, view = null, wopen = false;      // view＝往回看到第幾根（null＝現在）
  const months = {};
  const get = async u => { const r = await fetch(u); if (!r.ok) throw new Error(r.status); return r.json(); };
  // 存檔 practice_bars/（2020-03 起）到 STATIC 為止，之後的日子由伺服器給；ROWS＝每天的日 K
  // GAP＝5 分 K 不完整或整天鎖住的日子，SKIP＝再加上存檔以後的結算日（伺服器的 5 分 K 前一晚就換到下個月，會跳一段假的價差）：碰到就不出題，日 K 照畫
  const FIRST = '2020-03-02';
  let DAYS = [], GAP = new Set(), SKIP = new Set(), IX = {};
  function setDays() {
    const v = new Set(VOL);
    ROWS.forEach((r, i) => { IX[r[0]] = i; });
    DAYS = ROWS.map(r => r[0]).filter(d => d >= FIRST);
    GAP = new Set(ROWS.filter(r => r[6] || (r[0] > STATIC && !v.has(r[0]))).map(r => r[0]));
    SKIP = new Set([...GAP, ...PX.settles(DAYS).filter(d => d > STATIC)]);
  }
  const addMonth = (m, k) => { const d = new Date(Date.UTC(+m.slice(0, 4), +m.slice(5, 7) - 1 + k, 1)); return d.toISOString().slice(0, 7); };
  async function loadMonth(m) {
    if (months[m]) return months[m];
    const z = STATIC.slice(0, 7), [a, b] = await Promise.all([m <= z ? get(`${ST}practice_bars/${m}.json`) : {}, m >= z ? get(`/api/wave/practice/bars?m=${m}`).then(r => r.days || {}) : {}]);
    for (const [d, w] of Object.entries(b)) {
      const e = a[d];
      if (!e) { if (d > STATIC) a[d] = w; continue; }
      w.s.forEach((x, i) => { if (!e.s.some(y => y[0] === x[0])) { e.s.push(x); e.v.push(w.v[i]); } });      // 存檔最後一天沒有晚上那盤：用伺服器的補
    }
    return (months[m] = a);
  }
  // 一題需要的 5 分 K：開始前 15 個交易日（給均線、指標暖身）到最後一天；long 多到前 40 天，數浪用（跟網站一樣長）
  async function loadBars(d0, n) {
    const z = DAYS[DAYS.indexOf(d0) + n - 1];
    if (!DAYS.includes(d0) || !z) throw new Error(OFF ? 'net' : 'days');
    const ms = [];
    for (let m = addMonth(d0, -2); m <= z.slice(0, 7); m = addMonth(m, 1)) if (m >= FIRST.slice(0, 7)) ms.push(m);
    const B = PX.unpack(Object.assign({}, ...await Promise.all(ms.map(loadMonth)))).filter(b => !GAP.has(b.td)), ds = PX.dates(B), at = k => ds[Math.max(0, ds.indexOf(d0) - k)], cutTo = from => B.filter(b => b.td >= from && b.td <= z);
    return { B: cutTo(at(15)), long: cutTo(at(40)), st: PX.settles(ds) };
  }

  /* ── 出題 ── */
  async function open(q, keep) {
    const { B: raw, long, st } = await loadBars(q.d0, q.n);
    let i0 = raw.findIndex(b => b.td === q.d0 && (!q.day || !b.night));
    if (i0 < 1) throw new Error('start');
    const kk = PX.BASE / raw[i0 - 1].c, k = q.rnd ? kk : 1, B = PX.scale(raw, k), Q = PX.question(B, q.d0, q.n, q.day, q.hold, st);
    if (!Q) throw new Error('question');
    G = { q, B, Q, k, kk, S: keep ? keep.S : PX.fresh(Q), hasVol: B.every(b => b.v != null), done: false, days: PX.dates(B) };
    G.zero = G.days.indexOf(q.d0); view = null;
    G.W = PW.build(PX.scale(long, k), ROWS, k, long.length - raw.length);
    if (keep && !(G.S.i >= Q.start && G.S.i <= Q.end)) throw new Error('state');
    why = ''; said = ''; stopPlay();
    if (!stay) setFull(true);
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
    const days = DAYS, seen = new Set();
    for (const r of RUNS) { const i = days.indexOf(r.d0); if (i >= 0) days.slice(i, i + r.n).forEach(d => seen.add(d)); }
    let d0 = o.d0;
    try {
      if (o.rnd) {
        const pool = PX.pool(days, SKIP, o.n);
        const news = pool.filter(d => { const i = days.indexOf(d); return !days.slice(i, i + o.n).some(x => seen.has(x)); }), p = news.length ? news : pool;
        if (!p.length) { toast('沒有題目可以出'); return; }
        d0 = p[Math.floor(Math.random() * p.length)];
      } else {
        d0 = days.find((d, i) => d >= o.d0 && i >= 22);
        if (!d0) { toast('這天沒有資料，請換一天'); return; }
        if (days.indexOf(d0) + o.n > days.length) o.n = [20, 10, 5, 3, 1].find(m => days.indexOf(d0) + m <= days.length);
        if (PX.cut(days, SKIP, d0, o.n)) o.n = [10, 5, 3].find(m => m < o.n && !PX.cut(days, SKIP, d0, m)) || o.n;      // 太長會碰到不能出題的日子：改短一點
        if (PX.cut(days, SKIP, d0, o.n)) { toast(PX.cut(days, GAP, d0, o.n) ? '這幾天的 K 棒不完整，或是整天鎖漲跌停，請換一天' : '這幾天碰到結算換月，價位接不起來，請換一天'); return; }
      }
      const i = days.indexOf(d0), rng = days.slice(i, i + o.n);
      closePop();
      await open({ id: rid(), d0, n: o.n, day: o.day, hold: o.hold, rnd: o.rnd ? 1 : 0, seen: rng.some(d => seen.has(d)) ? 1 : 0 });
      keepRun();
      if (o.rnd === 0 && d0 !== o.d0) toast(`${md(o.d0)} 沒有開盤，從 ${md(d0)} 開始`);
    } catch (e) { console.warn('[practice]', e); toast('這一題的資料讀不到，請再試一次'); start(); } finally { busy = false; }
  }
  function keepRun() { if (G && !G.done) put(KEY, { q: G.q, S: G.S, tf: cfg.tf, draw: draws() }); }

  /* ── 手機：把這一頁放大到整個螢幕（B292）──
     嵌在戰術中心裡的時候，網站的標題、分頁、底下那排占掉快一半。同一個網域，直接把外面每一層 iframe 撐滿；按「離開」放回去 */
  const EMB = parent !== window;
  let stay = false, isFull = false;                      // stay＝自己按過離開，這次就不要再自動放大
  function setFull(on) {
    if (!EMB || (on && !phone.matches)) return;
    try {
      for (let w = window; w !== w.parent; w = w.parent) {
        const f = w.frameElement, top = w.parent === w.parent.parent, a = s => top ? `env(safe-area-inset-${s},0px)` : '0px';
        if (!on) { if (f.dataset.pxf != null) { f.setAttribute('style', f.dataset.pxf); delete f.dataset.pxf; } continue; }
        if (f.dataset.pxf != null) continue;
        f.dataset.pxf = f.getAttribute('style') || '';
        for (const [k, v] of Object.entries({ position: 'fixed', left: '0', top: a('top'), width: '100%', height: `calc(100dvh - ${a('top')} - ${a('bottom')})`, margin: '0', border: '0', 'border-radius': '0', 'z-index': '2147480000', 'box-shadow': '0 0 0 120px var(--bg)' })) f.style.setProperty(k, v, 'important');
      }
      isFull = on;
    } catch (e) { isFull = false; }                      // 放在別的網域底下：照原本的大小
    fullBtn();
  }
  function fullBtn() { const b = $('b-full'); b.hidden = !EMB || !phone.matches; b.textContent = isFull ? '離開' : '放大'; b.setAttribute('aria-label', isFull ? '離開全螢幕，回到網站' : '放大到整個螢幕'); }

  /* ── 圖 ── */
  // 隨機題不寫日期：第 1 天＝開始那天，前 3 天＝開始前第 3 天
  const hide = () => G.q.rnd && !G.done;
  function dayName(td, full, ts) {
    if (!td) return '';
    if (!hide()) { if (ts && cfg.tf !== 'D') td = new Date(ts + 288e5).toISOString().slice(0, 10); return full ? td.replace(/-/g, '/') : md(td); }      // 晚上寫真的日期；隨機題寫第幾個交易日
    const i = IX[td] - IX[G.q.d0];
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
  const at = () => view == null ? G.S.i : view;      // 圖畫到第幾根 5 分 K（不含）
  const make = () => {
    list = (cfg.tf === 'D' ? PX.daily(ROWS, G.B, at(), G.k) : PX.agg(G.B, at(), cfg.tf)).map(b => { if (!G.hasVol) delete b.volume; return b; });
    lastTs = list.length ? list[list.length - 1].timestamp : 0;
    return list;
  };
  // 手機：開高低收和均線寫在圖的上面兩行，不壓在 K 棒上；手指點圖就換成那一根
  let LG = {};      // 指標的數字自己算（圖那邊是晚一點才算好，字會閃）；同一批 K 棒只算一次
  const calc = (k, x, p) => { const key = k + p; if (LG.list !== list || LG.n !== list.length) LG = { list, n: list.length }; return LG[key] || (LG[key] = x.f(list, p)); };
  function legend(i) {
    const el = $('lg');
    if (!phone.matches || !ch || !list.length) return;
    const at = i != null && list[i], b = at || list[i = list.length - 1], c = b.close >= b.open ? 'up' : 'dn', out = [];
    for (const k of cfg.ind) {
      const x = all[k], p = x && (cfg.par[k] || x.p);
      if (!x || !x.main || (x.vol && !G.hasVol) || (x.intra && env.daily)) continue;
      const r = calc(k, x, p)[i];
      if (r) for (const g of typeof x.g === 'function' ? x.g(p) : x.g) if (g.title && g.type !== 'bar' && typeof r[g.key] === 'number') { const s = g.styles ? g.styles({ data: { current: r } }) : {}; out.push(`<span style="color:${s.color || 'inherit'}">${esc(g.title.trim())}<b>${N(r[g.key])}</b></span>`); }
    }
    el.innerHTML = `<div>${at && i < list.length - 1 ? `<i>${cfg.tf === 'D' ? dayName(b.td) : hm(b.timestamp / 1e3)}</i>` : ''}${[['開', b.open], ['高', b.high], ['低', b.low], ['收', b.close]].map(([t, v]) => `<span><i>${t}</i><b class="${c}">${N(v)}</b></span>`).join('')}</div><div>${out.join('')}</div>`;
  }
  function chart() {
    if (ch) return;
    env.phone = phone.matches;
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
          tooltip: { showRule: phone.matches ? 'none' : 'always', title: { show: false }, legend: { ...leg, template: ({ prev, current: b }) => {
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
    ch.subscribeAction('onCrosshairChange', d => legend(d && d.dataIndex != null && d.dataIndex >= 0 && d.dataIndex < list.length ? d.dataIndex : null));
    ch.setBarSpace(phone.matches ? 6 : 8); ch.setOffsetRightDistance(phone.matches ? 46 : 90);
    new ResizeObserver(() => requestAnimationFrame(() => { if (!$('box').offsetWidth) return stopPlay(); ch.resize(); if (phone.matches && G) for (const k of cfg.ind) if (all[k] && !all[k].main) ch.setPaneOptions({ id: 'p_' + k, height: subH(), minHeight: 50 }); })).observe($('box'));
  }
  function setTf(tf, force) {
    if (cfg.tf === tf && !force) return;
    cfg.tf = tf; env.daily = tf === 'D'; saveCfg();
    const p = tf === 'D' ? { type: 'day', span: 1 } : { type: 'minute', span: tf }, now = ch.getPeriod && ch.getPeriod();
    if (now && now.type === p.type && now.span === p.span) ch.resetData(); else ch.setPeriod(p);
    ch.scrollToRealTime();
    indicators(); marks(); waves(); keepRun(); paint();
  }
  function push() {
    const old = lastTs, L = make();
    if (feed) for (const b of L) if (b.timestamp >= old) feed(b);
    waves(); legend();
  }
  /* ── 往回看（B291）：只有圖、時間、浪數退回去，時鐘和單子不動 ── */
  const stopAt = j => PX.keyOf(G.B[j], cfg.tf) !== PX.keyOf(G.B[j - 1], cfg.tf) && !(G.Q.dayOnly && G.B[j - 1].night);
  function see(v) { view = v; ch.resetData(); ch.scrollToRealTime(); marks(); waves(); legend(); paint(); }
  function back() {
    if (!G) return;
    stopPlay();
    const min = G.B.findIndex(b => b.td !== G.B[0].td);
    let j = at() - 1; while (j > min && !stopAt(j)) j--;
    if (j <= min) return toast('沒有更早的 K 棒了');
    see(j);
  }
  function fore() { let j = view + 1; while (j < G.S.i && !stopAt(j)) j++; see(j < G.S.i ? j : null); }
  // 要動單子以前：正在回看就先回到現在，這一下不算
  function here() { if (view == null) return true; see(null); toast('先回到現在了，再按一次才會下單'); return false; }
  /* ── 自動數浪（算法在 practice-wave.js，只用走過、收完的 K 棒）── */
  let W = null;
  function waves() {
    W = G && G.W ? PW.look(G.W, cfg.tf, at()) : null;
    const id = 'w-now', q = cfg.wave && W && W.p, t0 = list.length && list[0].timestamp, key = {};
    if (!q || !t0) { ch.removeOverlay({ id }); return; }
    if (cfg.tf === 'D') list.forEach(b => { key[b.td] = b.timestamp; });
    const z = W.conf.findIndex(p => p.i === q.pts[0].i), pre = W.conf.slice(Math.max(0, z - 4), Math.max(0, z)).map(p => ({ ...p, lab: '', disp: '', old: 1 }));      // 前面幾段畫淡的，才看得到「前一段」多長
    const pts = pre.concat(q.pts).map(p => ({ ts: cfg.tf === 'D' ? key[W.bars[p.i].td] : W.bars[p.i].timestamp, p: p.p, disp: p.lab === '0' ? '起點' : p.disp, top: p.t === 'H', tent: !!p.tent, old: !!p.old })).filter(p => p.ts >= t0);
    const ext = { pts, ts: list[list.length - 1].timestamp, inv: q.inv, x: G.S.pos && view == null ? 168 : 6, near: nears(), text: `${PW.voids(W).length > 1 ? PW.voids(W)[0][0] : ''}${W.dead ? '破了，作廢' : `${q.side === 'below' ? '跌破' : '漲過'}作廢`}` };
    ch.removeOverlay({ id });                            // 不能用 overrideOverlay：它會把新舊陣列混在一起，浪數變少時舊的會留著
    ch.createOverlay({ name: 'pxWave', id, groupId: 'wave', lock: true, zLevel: -1, points: [{ timestamp: ext.ts, value: list[list.length - 1].close }], extendData: ext });
  }
  // 指標：主圖疊著放、副圖一個一格
  function indicators() {
    ch.removeIndicator();
    const h = subH();
    for (const k of cfg.ind) {
      const x = all[k];
      if (!x || (x.vol && !G.hasVol)) continue;
      const pane = x.main ? 'candle_pane' : 'p_' + k;
      ch.createIndicator({ name: 'px_' + k, id: 'i_' + k, paneId: pane, calcParams: cfg.par[k] || x.p }, true);
      if (!x.main) { ch.setPaneOptions({ id: pane, height: h, minHeight: 50 }); ch.overrideYAxis({ paneId: pane, gap: { top: phone.matches ? 28 : 24, bottom: 6 } }); }
    }
    // 停損、停利離現在不遠的時候，圖的上下留到看得見那條線
    ch.overrideYAxis({ paneId: 'candle_pane', createRange: ({ defaultRange: r }) => {
      const p = view == null && G && G.S.pos;
      if (!p || cfg.tf === 'D') return r;
      let a = r.realFrom, z = r.realTo;
      for (const [v, most] of [[p.sl, .8], [p.tp, .35]]) if (v != null) { const x = Math.min(a, v), y = Math.max(z, v); if (y - x <= (z - a) * (1 + most)) { a = x; z = y; } }
      return { from: a, to: z, range: z - a, realFrom: a, realTo: z, realRange: z - a, displayFrom: a, displayTo: z, displayRange: z - a };
    } });
    legend();
  }
  const subH = () => !phone.matches ? 104 : $('box').offsetHeight < 300 ? 58 : 86;      // 圖比較矮的時候，下面那格也縮小，留給 K 棒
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
  const sty = (c, w) => ({ line: { color: c, size: w || 2 }, rect: { style: 'stroke_fill', color: alpha(c, .12), borderColor: c, borderSize: 1 }, polygon: { style: 'fill', color: alpha(c, .10) }, text: { color: c, size: 13, weight: 600, family: getComputedStyle(document.body).fontFamily, backgroundColor: alpha(V('--chart-bg'), .8), borderColor: 'transparent', paddingLeft: 3, paddingRight: 3, paddingTop: 1, paddingBottom: 1 }, point: { color: c, borderColor: alpha(c, .35), activeColor: c, activeBorderColor: alpha(c, .35), radius: 5, activeRadius: 6, activeBorderSize: 4 } });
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
    const p = view == null ? G.S.pos : null, till = view == null ? Infinity : G.B[view - 1].t, ts = t => { const b = barAt(t * 1e3); return b ? b.timestamp : t * 1e3; };
    const T = G.S.trades.concat(G.S.pos || []).filter(t => t.et <= till), spot = (t, px) => { const b = barAt(t * 1e3) || { high: px, low: px }; return { ts: ts(t), px, hi: b.high, lo: b.low }; };
    T.forEach((t, i) => {
      if (cfg.tf === 'D' && i < T.length - 1) return;      // 日 K 一天一根，只畫最近一筆
      const F = t.fills.filter(f => f.t <= till), now = i === T.length - 1, shut = F.reduce((a, f) => a + f.lots, 0) === t.lots;
      const outs = F.map(f => ({ ...spot(f.t, f.px), win: t.side * (f.px - t.ep) > 0 }));
      if (now && outs.length) { const z = outs[outs.length - 1], f = F[F.length - 1]; z.text = shut ? `${KIND[f.kind]} ${sg(t.pts)}` : `${KIND[f.kind]} ${f.lots} 張`; z.sum = shut ? t.pts : t.side * (f.px - t.ep); }      // 出場寫的是這一筆全部張數合計、扣成本，跟下面的累計加得起來
      ch.createOverlay({ name: 'pxTrade', groupId: 'mark', lock: true, points: [{ timestamp: ts(t.et), value: t.ep }], extendData: { long: t.side > 0, c: t.side > 0 ? COL.up : COL.dn, in: { ...spot(t.et, t.ep), text: now ? `${t.side > 0 ? '多' : '空'} ${t.lots} 張` : '' }, outs } });
    });
    if (!p) return;
    const t0 = list[list.length - 1].timestamp, L = (id, v, text, c, drag, x, near) => ch.createOverlay({
      name: 'pxLine', id, groupId: 'line', lock: !drag, points: [{ timestamp: t0, value: v }], extendData: { text, c, drag, x, near }, zLevel: 5, onRightClick: e => { if (e.preventDefault) e.preventDefault(); },
      ...(drag ? { onPressedMoveEnd: e => { const y = e.overlay.points[0].value; setTimeout(() => move(id, y), 0); } } : {}),
    });
    L('l-ep', p.ep, '成本', COL.blue, false, 106, [PX.lastPx(G.S, G.B), p.sl]);
    L('l-sl', p.sl, `停損 ${sg(p.side * (p.sl - p.ep))}`, '#6b7280', !G.done, 6);
    if (p.tp != null) L('l-tp', p.tp, `停利 ${sg(p.side * (p.tp - p.ep))}`, COL.up, !G.done, 6);
  }
  const nears = () => { const p = view == null && G.S.pos; return [G.B[at() - 1].c, ...(p ? [p.ep, p.sl, p.tp] : [])].filter(v => v != null); };
  function move(id, v) {
    const ok = id === 'l-tp' ? PX.moveTp(G.S, G.B, v) : PX.moveStop(G.S, G.B, v);
    if (!ok) toast(id === 'l-tp' ? '停利要放在還沒走到的那一邊' : `停損要放在現在價格的${G.S.pos && G.S.pos.side > 0 ? '下面' : '上面'}`);
    marks(); keepRun(); paint();
  }

  /* ── 走圖、下單 ── */
  function go(f) {
    if (!G || G.done) return;
    const had = !!G.S.pos, ev = f();
    push(); if (ev.length || G.S.pos) marks(); keepRun();
    if (ev.length) tell(ev); else if (said && ++saidN > 2) said = '';
    if (ev.some(e => e.type === 'exit')) stopPlay();
    if (had !== !!G.S.pos || ev.length) hush();
    if (PX.over(G.S, G.Q)) return end();
    paint();
  }
  // 剛剛成交了什麼：寫在按鈕上面，走三次才收掉（以前只閃兩秒，進場那根就停損的話，看起來像沒下到單）
  let said = '', saidN = 0, quiet = 0, qt = null;
  function tell(ev) {
    const inn = ev.find(e => e.type === 'enter'), x = ev.filter(e => e.type === 'exit'), z = x[x.length - 1], p = G.S.pos, r = G.S.trades[G.S.trades.length - 1], d = s => s > 0 ? '做多' : '做空';
    saidN = 0;
    if (!z) said = `${d(inn.side)} ${inn.lots} 張，${N(inn.px)} 成交`;
    else if (p) said = `${KIND[z.kind]} ${z.lots} 張 ${N(z.px)}，剩 ${p.left} 張，停損 ${N(p.sl)}`;
    else said = `${inn ? `${d(r.side)} ${N(r.ep)} 進場，同一根就` : ''}${KIND[z.kind]} ${N(z.px)}，這筆 ${sg(r.pts)} 點`;
  }
  // 進場、出場以後按鈕會換（做空的位置變成全部平倉），先停半秒不收，免得連點兩下就平掉或反手
  function hush() { quiet = Date.now() + 500; const r = document.querySelector('#bar .r2'); r.classList.add('wait'); clearTimeout(qt); qt = setTimeout(() => r.classList.remove('wait'), 500); }
  const tapped = f => () => { if (Date.now() >= quiet) f(); };
  const next = () => view == null ? go(() => PX.advance(G.S, G.B, G.Q, cfg.tf)) : fore();
  const SPD = [['慢', 1200], ['中', 600], ['快', 220]];
  function stopPlay() { clearInterval(timer); timer = null; $('b-play').textContent = '自動跑'; speed(); }
  function speed() { $('b-spd').textContent = `速度 ${SPD[cfg.spd][0]}`; $('b-spd').hidden = phone.matches && !timer; $('b-skip').hidden = phone.matches && !!timer; }      // 手機位置不夠：自動跑的時候「到收盤」換成速度
  function play() { if (timer) return stopPlay(); if (!G || G.done) return; if (view != null) see(null); timer = setInterval(next, SPD[cfg.spd][1]); $('b-play').textContent = '停'; speed(); sheet(null); }
  // 停損放哪裡：最近幾根 K 棒（看現在的週期）的低點／高點，或固定點數
  function stopFor(side) {
    if (/^\d+$/.test(cfg.stop)) return { dist: +cfg.stop, d: +cfg.stop };
    const now = PX.lastPx(G.S, G.B), low = a => side > 0 ? Math.min(...a.map(b => b.low)) - 1 : Math.max(...a.map(b => b.high)) + 1;
    if (cfg.stop === 'auto') { const d = Math.max(PX.room(G.B, G.S.i), side * (now - low(list.slice(-3)))); return { stop: now - side * d, d }; }
    const w = cfg.stop === 'wv' ? PW.stop(W, side) : null;
    if (w != null && side * (now - w) > 0) return { stop: w, d: Math.max(PX.MINSTOP, side * (now - w)) };
    const a = list.slice(-(cfg.stop === 'wv' ? 3 : +cfg.stop.slice(1))), px = low(a);
    return { stop: px, d: Math.max(PX.MINSTOP, side * (now - px)) };
  }
  function buy(side) {
    if (!G || G.done || !here()) return;
    const s = stopFor(side);
    if (!PX.order(G.S, G.B, G.Q, { side, stop: s.stop, dist: s.dist, tp: cfg.tp || null, lots: cfg.lots, why, tf: cfg.tf, w: PW.tag(W, side) })) return toast('這一盤收了，按「下一根」走到下一盤再下單');
    why = '';
    go(() => PX.advance(G.S, G.B, G.Q, 5));
  }
  function out(lots) { if (G && !G.done && here() && PX.flat(G.S, G.B, G.Q, lots)) go(() => PX.advance(G.S, G.B, G.Q, 5)); }

  // ↑↓：空手＝進場；有單＝反方向平倉（不反手）、同方向不動
  function hot(side) {
    if (!G || G.done || !here()) return;
    const p = G.S.pos;
    if (!p) return buy(side);
    if (p.side === side) return toast(`已經有${side > 0 ? '多' : '空'}單了，按 ${side > 0 ? '↓' : '↑'} 平倉`);
    out(0);
  }

  /* ── 畫面 ── */
  const won = () => G.S.trades.reduce((a, t) => a + t.pts, 0);
  function paint() {
    if (!G) return;
    const S = G.S, p = S.pos, old = view != null, b = G.B[at() - 1], dn = G.days.indexOf(b.td) - G.zero + 1, day = Math.max(1, dn), before = at() <= G.Q.start;
    $('qi').innerHTML = `${G.done ? (G.q.n > 1 ? `${md(G.Q.days[0])}～${md(G.Q.days[G.q.n - 1])}` : md(G.Q.days[0])) : hide() ? (old && dn < 1 ? `前 ${1 - dn} 天` : `第 ${day} 天`) : before && !old ? md(G.q.d0) : md(new Date((b.t + 28800) * 1e3).toISOString().slice(0, 10))}${G.done && !old ? '' : ` ${before && !old ? '還沒開盤' : hm(b.t + 300)}`}<small>${old ? '往回看' : G.done ? '看完了' : `共 ${G.q.n} 天`}${G.q.hold && G.Q.settle.includes(b.td) ? '・今天結算' : ''}${G.q.seen ? '・看過的題，不算成績' : ''}</small>`;
    const o = Math.round(PX.openPts(S, G.B)), w = Math.round(won()), can = !G.done && PX.canOrder(S, G.B, G.Q), n = S.trades.length, log = (v, t) => `<button type="button" class="pl" data-log="1" aria-label="看這一題的每一筆">${v}<small>${t}</small></button>`, tot = log(`<b>${pt(w)} 點</b>`, `這一題 ${n} 筆 ›`);
    $('st').innerHTML = old ? '<span class="bd">往回看中</span><span class="mid"><small>圖和浪數都是當時的樣子，回到現在才能下單</small></span>'
      : p ? `<span class="bd ${p.side > 0 ? 'long' : 'short'}">${p.side > 0 ? '多' : '空'} ${p.left} 張</span><span class="mid">成本 ${N(p.ep)}<small>停損 ${N(p.sl)}${p.tp != null ? `・停利 ${N(p.tp)}` : ''}</small></span>${log(`<b>${pt(o)} 點</b>`, n ? `前面 ${sg(w)} ›` : p.lots > 1 ? '這筆合計 ›' : '現在賺賠 ›')}`
      : G.done ? `<span class="bd">跑完了</span><span class="mid"></span>${tot}`
      : `<span class="bd">空手</span><span class="lot"><span>下</span><span class="seg" role="group" aria-label="一次下幾張">${[1, 2].map(x => `<button type="button" data-lot="${x}" aria-pressed="${cfg.lots === x}">${x} 張</button>`).join('')}</span></span>${n ? tot : ''}`;
    $('ev').textContent = old || G.done ? '' : said || (p ? `現在 ${N(b.c)}，離停損 ${N(p.side * (b.c - p.sl))} 點` : can ? '按下去，下一根 K 棒的開盤價成交' : before ? '按「下一根」開始' : '這一盤收了，按「下一根」走到下一盤');
    $('ev').classList.toggle('hit', !!said && !old && !G.done);
    const btn = (id, t, s) => { $(id).innerHTML = `<span>${t}</span>${s ? `<small>${s}</small>` : ''}`; };
    if (!p && !G.done && !old) for (const [id, t, d] of [['b-buy', '做多', 1], ['b-sell', '做空', -1]]) btn(id, `${t} ${cfg.lots} 張`, `停損約 ${N(stopFor(d).d)} 點`);
    if (p) { btn('b-half', '先平 1 張', `剩 ${p.left - 1} 張`); btn('b-flat', p.left > 1 ? `全平 ${p.left} 張` : '平倉 1 張', `${sg(o)} 點`); }
    $('b-now').hidden = !old; $('b-buy').hidden = $('b-sell').hidden = !!p || G.done || old; $('b-buy').disabled = $('b-sell').disabled = !can;
    $('b-half').hidden = !p || p.left < 2 || old; $('b-flat').hidden = !p || old; $('b-flat').dataset.key = p && p.side < 0 ? '↑' : '↓';
    btn('b-next', G.done && !old ? '再一題' : '下一根', G.done && !old ? '' : cfg.tf === 'D' ? '走一天' : `走 ${cfg.tf} 分`); $('b-next').dataset.key = G.done && !old ? '' : '→'; $('b-play').disabled = $('b-skip').disabled = G.done;
    $('b-skip').textContent = b.last ? '到下一盤' : '到收盤';
    fullBtn(); speed();
    document.querySelectorAll('#tf button').forEach(x => x.setAttribute('aria-pressed', x.dataset.v === String(cfg.tf)));
    side();
  }
  /* ── 波浪對照 ── */
  const ACT = v => ({ go: '條件符合', late: '不追', weak: '力道不夠', old: v.p.d > 0 ? '沒創新低' : '沒創新高', wait: '先看' }[v.st]);
  function waveRule(v) {
    const s = v.w3, up = s && s.g > 0, ok = b => b ? ' ✓' : ' ✗';
    if (v.st === 'old') { const c = v.conf, x = c[c.length - 3], o = c[c.length - 5], lo = v.p.d > 0; return `起點 ${N(x.p)} 沒有比前一個${lo ? '低點' : '高點'} ${N(o.p)} ${lo ? '低' : '高'}，不算新的一組，先看就好。`; }
    if (!s || !s.wave || (s.wave < 3 && !(v.p.kind === 'impulse' && +v.p.cur === s.wave && v.p.d === s.g))) return '現在不是第 3 浪，先看就好。';
    const a = up ? '起漲' : '起跌', b = up ? '拉回' : '反彈', len = `${a}那段是前一段的 ${s.r1.toFixed(1)} 倍`;
    if (s.broken) return `${N(s.ref)} 破了，這一組不算，等下一組。`;
    if (s.wave === 1) return `${up ? '從新低往上' : '從新高往下'}，第一段還在走，目前是前一段的 ${s.r1.toFixed(1)} 倍。`;
    if (s.wave === 2) return `${len}，正在${b}，已經回了 ${Math.round(s.r2 * 100)}%。`;
    const chk = `${len}${ok(s.r1 > PW.STRONG)}（要 ${PW.STRONG} 倍），${b}了 ${Math.round(s.r2 * 100)}%${ok(s.r2 < PW.SHALLOW)}（要一半以內）。`;
    if (v.act === 'weak') return chk;
    if (v.act === 'late') return `${chk}${s.passed ? '但已經走過第一段的頭了。' : `但 ${s.age} 根以前就確認了。`}`;
    const d = Math.round(PW.risk(v.price, s));
    return `${chk}<br>${up ? '做多' : '做空'}的話：停損 ${N(v.price - s.g * d)}（${d} 點）、第一張 ${N(v.price + s.g * PW.FIRST)}、跟第一段一樣長是 ${N(s.full)}。`;
  }
  function waveBox() {
    const h = `<h2>波浪對照<button type="button" data-wv="1">${cfg.wave ? '關掉' : '打開'}</button>${X}</h2>`, v = W;
    if (!cfg.wave) return `${h}<p class="dim">可以先自己數，數完再打開對。</p>`;
    if (!v || !v.p) return `${h}<p class="dim">這個週期的 K 棒還不夠多，數不出來。</p>`;
    const q = v.p, vs = PW.voids(v), two = vs.length > 1, cross = x => `${x[1] === 'below' ? '跌破' : '漲過'} ${N(x[2])}`, tg = q.tg.filter(t => t[2] === 'end' && v.leg * (t[1] - v.price) > 0).sort((a, b) => v.leg * (a[1] - b[1])).slice(0, 2);
    return `${h}<div class="wv"><b>${PW.title(v)}</b>
      <p>${two ? vs.map((x, i) => `當${x[0]}：${!i && v.dead ? `已經${cross(x)}，作廢了` : `${cross(x)} 作廢`}`).join('<br>') : v.dead ? `剛剛${cross(vs[0])}，這個數法作廢，等這根收完重數。` : vs.length ? `${cross(vs[0])} 就作廢，離現在 ${N(Math.abs(v.price - q.inv))} 點。` : ''}</p>
      ${two ? (v.leg * (v.w3.full - v.price) > 0 ? `<p>當第 3 浪可能走到 <b>${N(v.w3.full)}</b></p>` : '') : tg.length && !v.dead ? `<p>可能走到 ${tg.map(t => `<b>${N(t[1])}</b>`).join('、')}</p>` : ''}${v.alt && !PW.both(v) ? `<p class="dim">也可能是「${PW.name(v.alt)}」</p>` : ''}</div>
      <div class="wv"><span class="tag ${v.st}">${ACT(v)}</span>　<span class="dim">你的做法：夠強才做第 3 浪</span><p>${waveRule(v)}</p></div>
      <div class="wr">${PW.TFS.map(tf => { const z = tf === cfg.tf ? v : PW.look(G.W, tf, at()); return `<button type="button" data-wtf="${tf}" aria-pressed="${tf === cfg.tf}"><span>${tf === 'D' ? '日 K' : tf + ' 分'}</span><span>${z ? PW.title(z).replace('，兩種都', '，') : 'K 棒不夠'}</span><span class="${z ? z.st : ''}">${z && z.p ? ACT(z) : ''}</span></button>`; }).join('')}</div>
      <details id="w-more"${wopen ? ' open' : ''}><summary>數浪小抄、準不準</summary><ul><li>第 2 浪不能跌破起點。</li><li>第 3 浪不能是 1、3、5 裡最短的。</li><li>第 4 浪不能碰到第 1 浪的頭。</li><li>第 2 浪常回一半到六成，第 3 浪常走到第 1 浪的 1.6 倍，第 4 浪常回 2～4 成。</li><li>走完 5 浪，接著是 A、B、C 三段修正。</li></ul>
      <p class="dim">△ 照「夠強才做 3」測過 2020～2023，沒有賺（560 次、每次平均賠 15 點），拿來對照就好。只用收完的 K 棒數，浪名加「?」是還沒走完，後面走出來會改。</p><p><a href="/regime/static/wave-school.html" target="_blank" rel="noopener">打開波浪教學</a></p></details>`;
  }
  const chips = (a, on, attr) => `<div class="chips">${a.map(([v, t, off, tip]) => `<button type="button" ${attr}="${esc(v)}" aria-pressed="${on(v)}"${off ? ' disabled' : ''}${tip ? ` title="${esc(tip)}"` : ''}>${esc(t)}</button>`).join('')}</div>`;
  const X = '<button type="button" class="x">收起</button>';
  function side() {
    if (!G) return;
    const p = G.S.pos, live = !G.done, act = document.activeElement;
    if (act && act.closest && act.closest('.pr') && $('side').contains(act)) return;      // 正在改參數，先不要重畫
    const s = { 1: stopFor(1).d, '-1': stopFor(-1).d }, kb = !/^\d/.test(cfg.stop), near = kb && Math.min(s[1], s[-1]) < PX.room(G.B, G.S.i) * .75, lack = cfg.stop === 'wv' ? [[1, '做多'], [-1, '做空']].filter(x => PW.stop(W, x[0]) == null).map(x => x[1]) : [];
    $('s-wave').innerHTML = waveBox();
    $('s-trade').innerHTML = view != null ? `<h2>往回看${X}</h2><p class="dim">按 → 或「回到現在」才能下單、改停損。</p>` : p && live ? `<h2>這一筆${X}</h2><div class="f"><span>停損</span><button type="button" data-mv="-10">−10</button><b>${N(p.sl)}</b><button type="button" data-mv="10">+10</button><button type="button" data-mv="0"${p.side * (PX.lastPx(G.S, G.B) - p.ep) < 1 ? ' disabled' : ''}>拉到成本</button></div>${p.tp != null ? `<div class="f"><span>停利</span><b>${N(p.tp)}</b><span class="dim">到了${p.left > 1 ? '先走一張，另一張停損拉到成本' : '就出場'}</span></div>` : ''}<div class="dim">停損、停利的線也可以直接在圖上拖。</div>`
      : `<h2>下單設定${X}</h2><div class="f"><span>幾張</span><div class="seg" id="t-lots">${[2, 1].map(n => `<button type="button" data-v="${n}" aria-pressed="${cfg.lots === n}">${n} 張</button>`).join('')}</div></div>
      <div class="f"><span>停損</span><select id="t-stop" aria-label="停損">${[['auto', '自動：最近 3 根外面，太近就放遠一點'], ['k1', '這根 K 棒的低點（做空看高點）'], ['k3', '最近 3 根的低點（做空看高點）'], ['k5', '最近 5 根的低點（做空看高點）'], ['wv', '波浪作廢的地方'], ['50', '離進場 50 點'], ['100', '離進場 100 點'], ['150', '離進場 150 點']].map(([v, t]) => `<option value="${v}"${cfg.stop === v ? ' selected' : ''}>${t}</option>`).join('')}</select></div>
      <div class="f"><span>停利</span><select id="t-tp" aria-label="停利">${[100, 150, 200, 300, 500, 0].map(v => `<option value="${v}"${cfg.tp === v ? ' selected' : ''}>${v ? `${v} 點${cfg.lots > 1 ? '先走一張，另一張守成本' : '出場'}` : '不設，自己平'}</option>`).join('')}</select></div>
      <div class="dim">現在下單，${kb ? `做多大約賠 ${N(s[1])} 點停損，做空大約 ${N(s[-1])} 點` : `賠 ${cfg.stop} 點停損`}${cfg.lots > 1 ? '（每張）' : ''}${lack.length ? `。${lack.join('、')}沒有波浪作廢的價位，先用最近 3 根` : ''}${near ? '。離現在很近，進場那一根就可能被掃掉' : ''}</div>
      <h3>為什麼進場（可以不選，成績會分開算）</h3>${chips(WHY.map(w => [w, w]), v => v === why, 'data-w')}`;
    $('s-log').innerHTML = `<h2>這一題的單${X}</h2>${G.S.trades.length || p ? `<table>${G.S.trades.concat(p || []).reverse().map(lRow).join('')}</table><p class="dim">點數是這一筆全部張數加起來，每張來回扣 0.02%（大約 8 點）。</p>` : '<p class="dim">還沒有下單。</p>'}`;
    const n = draws().length;
    $('s-draw').innerHTML = `<h2>畫圖工具${n ? '<button type="button" id="d-all">全部刪掉</button>' : ''}${X}</h2>` + TOOLS.map(([g, a]) => `<h3>${g}</h3>${chips(a.map(t => [t[0], t[1], 0, t[2]]), v => !!tool && tool.k === v, 'data-t')}`).join('') + `<h3><label><input type="checkbox" id="d-mag"${cfg.mag ? ' checked' : ''}> 自動吸到 K 棒的高低點</label></h3>`;
    const x = info && all[info], par = x && (cfg.par[x.k] || x.p), on = x && cfg.ind.includes(x.k);
    const say = x ? `<div class="say"><b>${x.n}</b>　${x.h}${on && x.p.length ? `<div class="pr">${x.p.map((_, i) => `<label>${x.pn[i] || ''} <input type="number" inputmode="decimal" step="any" data-i="${i}" value="${par[i]}" aria-label="${x.n} ${x.pn[i] || '第 ' + (i + 1) + ' 個'}"></label>`).join('')}${cfg.par[x.k] ? '<button type="button" id="i-def">還原</button>' : ''}</div>` : ''}</div>` : '';
    $('s-ind').innerHTML = `<h2>指標${X}</h2>` + INDS.map(([g, a], i) => `<h3>${g}</h3>${chips(a.map(y => [y.k, y.n, y.vol && !G.hasVol, y.h]), v => cfg.ind.includes(v) && !(all[v].vol && !G.hasVol), 'data-k')}${x && !!x.main === !i ? say : ''}`).join('') + (G.hasVol ? '' : `<div class="dim" style="margin-top:10px">這一題沒有成交量，要用到量的指標先不能選。</div>`);
  }
  $('side').addEventListener('toggle', e => { if (e.target.id === 'w-more') wopen = e.target.open; }, true);
  $('side').addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    const d = b.dataset;
    if (b.classList.contains('x')) return sheet(null);
    if (d.wv) { cfg.wave = !cfg.wave; saveCfg(); waves(); return side(); }
    if (d.wtf) return setTf(d.wtf === 'D' ? 'D' : +d.wtf);
    if (d.t) { const t = TOOLS.flatMap(g => g[1]).find(y => y[0] === d.t); if (tool && tool.k === d.t) return cancelTool(); cancelTool(); return setTool(t); }
    if (d.k) return toggleInd(d.k);
    if (d.w) { why = why === d.w ? '' : d.w; return side(); }
    if (d.mv) { const p = G.S.pos; return p && move('l-sl', d.mv === '0' ? p.ep : p.sl + +d.mv); }
    if (b.parentElement.id === 't-lots') { cfg.lots = +d.v; saveCfg(); return paint(); }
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
    saveCfg(); if (t.dataset.i == null) paint();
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
    const go1 = G && !G.done && (G.S.trades.length || G.S.pos), days = DAYS;
    pop(`<h1>${go1 ? '換一題' : '跑圖練習'}</h1><p class="dim">${go1 ? `手上這題會先結束、算進成績（已經做了 ${G.S.trades.length + (G.S.pos ? 1 : 0)} 筆）。` : '台指期以前的 K 棒一根一根往前走，自己決定做多、做空、平倉。看不到後面，日期跑完才揭曉。'}</p>${phone.matches ? '' : '<p>鍵盤：<b>← →</b> 前後看　<b>↑</b> 做多　<b>↓</b> 做空　有單時按反方向＝全部平倉</p>'}
      <div class="f"><span>跑幾天</span>${seg('n-n', [1, 3, 5, 10, 20].map(n => [n, n]), cfg.n)}</div>
      <div class="f"><span>時段</span>${seg('n-d', [[1, '只跑白天'], [0, '白天＋晚上']], cfg.day ? 1 : 0)}</div>
      <div class="end"><button type="button" class="go" id="n-go">隨機出一題</button>${G ? '<button type="button" id="n-x">回去</button>' : ''}</div>
      <details><summary>自己挑日子、抱過夜、成交怎麼算</summary>
      <div class="f"><span>從哪天</span><input type="date" id="n-date" min="${days[22]}" max="${days[days.length - 1]}" value="${days[days.length - 3]}"><button type="button" id="n-pick">跑這天</button></div><p class="dim">自己挑的日子可能記得怎麼走，成績分開算。</p>
      <div class="f"><label><input type="checkbox" id="n-h"${cfg.hold ? ' checked' : ''}> 可以抱過夜（預設每一盤收盤就平倉）</label></div>
      <p class="dim">按下去＝下一根 5 分 K 的開盤價成交。停損停利每根 5 分 K 都檢查，同一根都碰到算停損，跳空跳過停損用開盤價。每張來回扣 0.02%（大約 8 點）。隨機題的價位換算成現在的大小，點數可以直接跟現在比。</p>${phone.matches ? '' : '<p class="dim">鍵盤還有：空白鍵＝下一根，Delete＝刪掉選到的線，Esc＝取消。</p>'}</details>`);
    wire('n-n', v => { cfg.n = +v; saveCfg(); }); wire('n-d', v => { cfg.day = v === '1'; saveCfg(); });
    $('n-h').onchange = e => { cfg.hold = e.target.checked; saveCfg(); };
    const run = o => { if (G && !G.done) record(); deal({ n: cfg.n, day: cfg.day, hold: cfg.hold, ...o }); };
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
  // 這一題的單：什麼時候、幾張、多少進、多少出
  const when = t => { const i = IX[new Date((t + 28800) * 1e3).toISOString().slice(0, 10)] - IX[G.q.d0]; return `${!(i >= 0) ? '' : hide() ? `第 ${i + 1} 天 ` : `${md(new Date((t + 28800) * 1e3).toISOString().slice(0, 10))} `}${hm(t)}`; };
  const lRow = t => `<tr><td><b class="${t.side > 0 ? 'up' : 'dn'}">${t.side > 0 ? '做多' : '做空'} ${t.lots} 張</b><small>${when(t.et)}　${N(t.ep)} 進場</small>${t.fills.map(f => `<small>${hm(f.t)}　${N(f.px)} ${KIND[f.kind]} ${f.lots} 張</small>`).join('')}${t.left ? `<small>還有 ${t.left} 張，停損 ${N(t.sl)}</small>` : ''}</td><td><b>${pt(Math.round(t.left ? PX.openPts(G.S, G.B) : t.pts))}</b><small>${t.left ? '還沒平' : ''}</small></td></tr>`;
  const lots = t => t.lots > 1 ? '兩張' : '一張';
  const wn = w => `${/^[1-5]$/.test(w.n) ? `第 ${w.n} 浪` : /^[ABC]$/.test(w.n) ? `${esc(w.n)} 浪` : '複雜整理'}${w.d > 0 ? '順著' : '反著'}做`, RULE = ['其他', '是第 3 浪，但不夠強或晚了', '條件符合'];
  const tRow = t => `<tr><td>${t.side > 0 ? '<span class="up">做多</span>' : '<span class="dn">做空</span>'}${lots(t)}　${hm(t.et)}<small>${t.fills.map(f => `${KIND[f.kind]} ${sg(t.side * (f.px - t.ep))}`).join('、')}${t.why ? `・${esc(t.why)}` : ''}${t.w ? `・${wn(t.w)}` : ''}${t.loosen ? `・停損往後拉 ${t.loosen} 次` : ''}</small></td><td><b>${pt(t.pts)}</b></td><td class="dim">${t.base == null ? '' : sg(t.base)}</td></tr>`;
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
  const again = () => G.q.rnd ? deal({ n: cfg.n, day: cfg.day, hold: cfg.hold, rnd: 1 }) : start();
  const rowsOf = R => R.flatMap(r => r.trades.map(t => { const k = r.rnd ? 1 : r.k || 1; return { pts: t.pts * k, base: t.base == null ? null : t.base * k, g: r.id, t }; }));
  function stats() {
    const R = RUNS.filter(r => !r.seen && r.rnd), P = RUNS.filter(r => !r.seen && !r.rnd), rows = rowsOf(R), s = PX.stat(rows);
    const head = !s.n ? '還沒有成績' : s.ok === 1 ? `進場時機比隨便挑好，每筆多 ${N(s.diff)} 點` : s.ok === -1 ? `進場時機比隨便挑差，每筆少 ${N(-s.diff)} 點` : s.ok === 0 ? '進場時機跟隨便挑差不多' : `還看不出來，再做 ${s.n < PX.NEED ? `${PX.NEED - s.n} 筆` : `${Math.max(1, PX.NEEDQ - (s.g || 0))} 題`}`;
    const sub = !s.n ? '有進場的題目跑完就會算在這裡。' : s.ok == null ? `滿 ${PX.NEED} 筆、至少 ${PX.NEEDQ} 題才判斷，太少筆只是運氣。` : `實際平均每筆 ${sg(s.avg)} 點；同方向、隨便挑時間進場是 ${sg(s.base)} 點，誤差大約 ±${N(2 * s.se)} 點。這裡只比時機，方向看得準不準看實際賺賠。`;
    const grp = (t, f) => { const m = {}; rows.forEach(r => { const k = f(r.t); if (k) (m[k] = m[k] || []).push(r); }); const e = Object.entries(m).sort((a, b) => b[1].length - a[1].length); return e.length ? `<table><tr><th>${t}</th><th>筆數</th><th>賺的比例</th><th>平均每筆</th></tr>${e.map(([k, a]) => { const x = PX.stat(a); return `<tr><td>${esc(k)}</td><td>${x.n}</td><td>${x.win}%</td><td>${pt(x.avg)}</td></tr>`; }).join('')}</table>` : ''; };
    const p = PX.stat(rowsOf(P));
    pop(`<h1>${head}</h1><p class="dim">${sub}</p>${s.n ? `<div class="tiles"><div><span>做了</span><b>${s.n} 筆</b></div><div><span>賺的比例</span><b>${s.win}%</b></div><div><span>平均每筆</span><b>${pt(s.avg)}</b></div><div><span>合計</span><b>${pt(s.sum)}</b></div></div>
      <p>賺的時候平均 ${s.up == null ? '—' : pt(s.up)} 點，賠的時候平均 ${s.dn == null ? '—' : pt(s.dn)} 點。</p>
      ${grp('照你的第 3 浪規則', t => t.w && RULE[t.w.r])}${grp('進場理由', t => t.why || '沒選')}<details><summary>在第幾浪進場、做多做空、停損有沒有往後拉、看哪個週期</summary>${grp('進場時在第幾浪', t => t.w && wn(t.w))}${grp('方向', t => t.side > 0 ? '做多' : '做空')}${grp('停損', t => t.loosen ? '往後拉過' : '沒往後拉')}${grp('看哪個週期下單', t => t.tf === 'D' ? '日 K' : `${t.tf} 分`)}</details>` : ''}
      ${p.n ? `<p class="dim">自己挑日子的另外算：${p.n} 筆，平均每筆 ${sg(p.avg)} 點。</p>` : ''}
      ${RUNS.length ? `<details><summary>每一題（${RUNS.length}）</summary><table>${RUNS.slice(0, 60).map(r => `<tr><td>${r.d0.replace(/-/g, '/')} 起 ${r.n} 天<small>${r.at.slice(5).replace('-', '/')} 做・${r.trades.length ? `${r.trades.length} 筆` : '沒進場'}${r.seen ? '・看過，不算' : r.rnd ? '' : '・自己挑'}</small></td><td>${r.trades.length ? pt(Math.round(r.trades.reduce((a, t) => a + t.pts, 0))) : '—'}</td></tr>`).join('')}</table></details>` : ''}
      <div class="end"><button type="button" class="go" id="c-x">${G ? '回去' : '開始練習'}</button></div>`);
    $('c-x').onclick = () => G ? closePop() : start();
  }

  /* ── 接線 ── */
  $('b-next').onclick = () => G && G.done && view == null ? again() : next();
  $('b-now').onclick = () => see(null);
  $('b-play').onclick = play; $('b-skip').onclick = () => { if (view != null) return see(null); go(() => PX.toNext(G.S, G.B, G.Q)); };
  speed();
  $('b-spd').onclick = () => { cfg.spd = (cfg.spd + 1) % 3; saveCfg(); speed(); if (timer) { stopPlay(); play(); } };
  $('b-buy').onclick = tapped(() => buy(1)); $('b-sell').onclick = tapped(() => buy(-1)); $('b-half').onclick = tapped(() => out(1)); $('b-flat').onclick = tapped(() => out(0));
  $('st').onclick = e => { const b = e.target.closest('button'); if (!b) return; if (b.dataset.lot) { cfg.lots = +b.dataset.lot; saveCfg(); paint(); } else if (b.dataset.log) { if (phone.matches) sheet('log'); else $('s-log').scrollIntoView({ block: 'nearest' }); } };
  $('b-full').onclick = () => { stay = isFull; setFull(!isFull); };
  if (!EMB) document.documentElement.classList.add('top');
  phone.addEventListener('change', () => { if (!phone.matches) setFull(false); else if (G && !stay) setFull(true); fullBtn(); speed(); });
  $('b-new').onclick = start; $('b-rec').onclick = stats; $('tip').querySelector('button').onclick = cancelTool;
  document.querySelectorAll('#tf button').forEach(b => { b.onclick = () => G && setTf(b.dataset.v === 'D' ? 'D' : +b.dataset.v); });
  document.querySelectorAll('#bar [data-s]').forEach(b => { b.onclick = () => sheet(b.dataset.s); });
  const shut = s => { try { return CSS.supports('selector(:open)') && !s.matches(':open'); } catch (e) { return false; } };
  let hold = false;
  addEventListener('keydown', e => {
    const k = e.key, t = e.target, arrow = /^Arrow(Up|Down|Left|Right)$/.test(k);
    if (e.ctrlKey || e.metaKey || e.altKey || (e.shiftKey && arrow)) return;
    // 打字的格子留給它；選過停損的下拉選單已經收起來、打勾的格子，方向鍵還是下單
    if (/INPUT|SELECT|TEXTAREA/.test(t.tagName) && !(arrow && (t.type === 'checkbox' || (t.tagName === 'SELECT' && shut(t))))) return;
    if (!$('pop').hidden) { if (k === 'Escape' && G) closePop(); return; }
    if (arrow || k === ' ') { e.preventDefault(); if (t.blur) t.blur(); }
    if (k === 'ArrowRight' || k === ' ') {
      if (!e.repeat) hold = false;
      if (hold) return;                                    // 按住 → 從往回看走回來：到「現在」就停，放開再按才走新的
      const was = view; next(); hold = was != null && view == null;
    } else if (k === 'ArrowLeft') back();
    else if (arrow) { if (!e.repeat) hot(k === 'ArrowUp' ? 1 : -1); }                       // 按住只算一次，不然平倉後會馬上反手
    else if (k === 'Escape') { cancelTool(); sheet(null); } else if ((k === 'Delete' || k === 'Backspace') && sel) { e.preventDefault(); del(); }
  }, true);
  addEventListener('pagehide', keepRun);

  (async () => {
    try {
      const [r, x] = await Promise.all([get(ST + 'practice-daily.json'), get('/api/wave/practice').catch(() => ({ runs: [], vol: [], off: 1 }))]);
      OFF = !!x.off; STATIC = r[r.length - 1][0]; ROWS = r.concat((x.daily || []).filter(a => a[0] > STATIC)); VOL = x.vol || []; RUNS = x.runs || []; setDays();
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
  if (parent !== window) focus();      // 嵌在戰術中心裡：重新整理後鍵盤直接能用
  window.PXAPP = { get G() { return G; }, get W() { return W; }, get view() { return view; }, get ch() { return ch; }, get list() { return list; }, cfg, draws, addDraw, setTf, fmt };      // 給介面測試看
})();
