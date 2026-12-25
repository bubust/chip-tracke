/* 🏠 今天（B240）：打開網站先看這一頁——大盤一句話、今天可以看的股票、清單裡要處理的、現在該看哪一頁。
   只用網頁本來就載入的資料（掃描結果、觀察清單、關鍵價位）＋一份大盤快照（伺服器有快取），不另外算東西。 */
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const E = v => _esc(v);
  const num = (v, d = 0) => v == null || !isFinite(v) ? '—' : Number(v).toLocaleString('zh-TW', { minimumFractionDigits: d, maximumFractionDigits: d });
  const col = v => v > 0 ? 'var(--up)' : v < 0 ? 'var(--down)' : 'var(--muted)';
  const pct = v => v == null || !isFinite(v) ? '—' : `${v > 0 ? '+' : ''}${Number(v).toFixed(2)}%`;
  let snap = null, snapAt = 0, snapErr = '', timer = null, disp = null, dispAt = 0;

  // 今天的時段：每一段告訴你該看哪一頁（時間都是台灣時間）
  const STEPS = [
    { k: 'pre', from: 0, to: 540, t: '盤前', s: '08:30～09:00', d: '看夜盤和試撮', tab: 'preopen', b: '盤前試撮' },
    { k: 'live', from: 540, to: 790, t: '盤中', s: '09:00～13:10', d: '看訊號、顧停損', tab: 'tape', b: '盤中掛單' },
    { k: 'tail', from: 790, to: 810, t: '尾盤', s: '13:15', d: '決定要不要留倉', tab: 'tail', b: '尾盤追蹤' },
    { k: 'post', from: 810, to: 1440, t: '盤後', s: '18:00 更新', d: '挑明天的股票', tab: 'screen', b: '策略篩選' },
  ];
  function twNow() {
    const p = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Taipei', weekday: 'short', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).formatToParts(new Date());
    const g = k => (p.find(x => x.type === k) || {}).value;
    return { day: `${g('year')}${g('month')}${g('day')}`, min: (+g('hour') % 24) * 60 + +g('minute'), wd: g('weekday') };
  }
  const isOff = n => n.wd === 'Sat' || n.wd === 'Sun';

  function marketHtml() {
    if (!snap) return `<div class="td-load">${snapErr ? '大盤資料讀不到：' + E(snapErr) : '大盤載入中…'}</div>`;
    const a = snap.advice || {}, r = a.range || {}, cs = a.conds || [];
    const up = cs.find(x => x.side === 'up'), dn = cs.find(x => x.side === 'down');
    const head = String(a.headline || '').replace(/^建議持股[^：]*：/, '') || '結構不清楚';
    const today = (a.lines || []).find(x => x.k === '今天' || x.k === '明天');
    const risk = (a.risks || [])[0];
    const old = (snap.asof || {}).stale ? '（資料較舊）' : '';
    return `<div class="td-mk">
      <div class="td-eyebrow">${E(snap.name || '台指期')} <b style="color:${col(snap.chg_pct)}">${num(snap.price)}　${Math.abs(snap.chg_pct) > 10.5 ? '漲跌等昨收更新' : pct(snap.chg_pct)}</b>${E(old)}</div>
      <h2>${E(head)}</h2>
      <div class="td-3">
        <div><span>建議持股</span><b>${r.lo != null ? `${E(r.lo)}～${E(r.hi)}%` : '—'}</b><small>規則推的，當紀律參考 △</small></div>
        <div><span>站上就轉強</span><b style="color:var(--up)">${up ? num(up.price) : '—'}</b><small>${up ? E(up.label) : '上面沒有明顯壓力'}</small></div>
        <div><span>跌破就轉弱</span><b style="color:var(--down)">${dn ? num(dn.price) : '—'}</b><small>${dn ? E(dn.label) : '下面沒有明顯支撐'}</small></div>
      </div>
      ${today ? `<p><b>${E(today.k)}</b>　${E(today.t)}</p>` : ''}
      ${risk ? `<p><b>風險</b>　${E(risk)}</p>` : ''}
    </div>`;
  }

  // 今天可以看的股票＝選股頁的「🆕 新選股法：全部合起來」，同一檔被好幾招選到的排前面
  function picks() {
    const tv = r => (r.close || 0) * (r.volume || 0);
    return _rowsOf('N_ALL').sort((a, b) => b.ks.length - a.ks.length || tv(b) - tv(a)).map(r => ({ r, ks: r.ks }));
  }
  function picksHtml() {
    const xs = picks(), d = (_screenMeta || {}).data_date, good = _newKeys();
    if (!xs.length) return `<div class="td-load">${!d ? '還沒有掃描結果（每個交易日 18:00 更新）' : !good.length ? '目前沒有策略考試有過，不用硬找' : _newStale() ? '新選股法剛上線，下次掃描（每個交易日 18:00）後這裡就會有' : '今天沒有股票符合新選股法，不用硬找'}</div>`;
    return `<div class="td-rows">${xs.slice(0, 8).map(({ r, ks }) => `
      <button type="button" class="td-row" onclick="openChartExternal('${_jsq(r.stock_id)}','${_jsq(r.name || '')}',[],'今天')">
        <span class="n"><b>${E(r.stock_id)}</b> ${E(r.name || '')}</span>
        <span class="g">${ks.slice(0, 2).map(k => `<i>${E(STRATEGY_SHORT[k] || k)}</i>`).join('')}${ks.length > 2 ? `<i>＋${ks.length - 2}</i>` : ''}</span>
        <span class="p">${num(r.close, r.close < 100 ? 2 : 1)}<em style="color:${col(r.change_pct)}">${pct(r.change_pct)}</em></span>
      </button>`).join('')}</div>
      <div class="td-foot">共 ${xs.length} 檔${d ? `・${E(_ymdLabel(d))} 收盤` : ''}　<a onclick="switchTab('screen');viewStrategy('N_ALL')">看全部 →</a></div>`;
  }

  // 處置股有買點或該賣時才多一行（B247）
  function dispHtml() {
    const A = (disp && disp.active) || [], O = (disp && disp.releasing) || [], f = k => A.concat(O).filter(r => (r.k || {}).act === k);
    const say = (xs, t) => xs.length ? `${t} ${xs.slice(0, 3).map(r => E(r.name)).join('、')}${xs.length > 3 ? ` 等 ${xs.length} 檔` : ''}` : '';
    const m = [say(f('buy'), '可以買'), say(f('sell'), '該賣')].filter(Boolean).join('；');
    return m ? `<div class="td-foot" id="td-disp">處置股：下次開盤${m}　<a onclick="switchTab('disp')">看怎麼做 →</a></div>` : '';
  }
  async function loadDisp() {
    if (Date.now() - dispAt < 600000) return;
    dispAt = Date.now();
    try { disp = await apiOnce('/api/disposal/today', 600000); render(); } catch (e) { /* 讀不到就不顯示這一行 */ }
  }

  function watchHtml() {
    const ws = _wlData || [];
    if (!ws.length) return `<div class="td-load">清單是空的　<a onclick="switchTab('watchlist')">去新增 →</a></div>`;
    const hit = [], near = [];
    let done = 0;
    for (const w of ws) {
      const lv = _levelsData[w.stock_id];
      if (!lv) continue;
      done++;
      if (lv.error) continue;
      const al = lv.alerts || {}, st = _levelsPrimaryStop(lv), px = w.close || lv.price;
      if (al.stop_hit) hit.push([w, '已跌破停損', al.stop_ref, 'bad']);
      else if (al.breached_on) hit.push([w, '先前已破停損', st && st.price, 'bad']);
      else if (al.target_hit) hit.push([w, '已到目標', al.target_ref, 'good']);
      else if (st && st.price && px && px > st.price && (px / st.price - 1) * 100 <= 3) near.push([w, `離停損 ${((px / st.price - 1) * 100).toFixed(1)}%`, st.price, 'warn']);
    }
    const xs = hit.concat(near);
    const row = ([w, t, p, c]) => `<button type="button" class="td-row" onclick="openChartExternal('${_jsq(w.stock_id)}','${_jsq(w.name || '')}',[],'觀察清單')">
        <span class="n"><b>${E(w.stock_id)}</b> ${E(w.name || '')}</span><span class="g"><i class="${c}">${E(t)}</i>${p ? `<small>${E(p)}</small>` : ''}</span>
        <span class="p">${num(w.close, w.close < 100 ? 2 : 1)}<em style="color:${col(w.change_pct)}">${pct(w.change_pct)}</em></span></button>`;
    const wait = done < ws.length ? `・還在算 ${ws.length - done} 檔` : '';
    return (xs.length ? `<div class="td-rows">${xs.slice(0, 8).map(row).join('')}</div>` : `<div class="td-load">${done ? '沒有要處理的：都沒碰到停損或目標' : '關鍵價位計算中…'}</div>`)
      + `<div class="td-foot">清單 ${ws.length} 檔・要注意 ${xs.length} 檔${wait}　<a onclick="switchTab('watchlist')">看清單 →</a></div>`;
  }

  function stepsHtml() {
    const n = twNow(), off = isOff(n);
    return STEPS.map(s => {
      const on = !off && n.min >= s.from && n.min < s.to;
      return `<button type="button" class="td-step${on ? ' on' : ''}" onclick="switchTab('${s.tab}')"><span>${s.t}${on ? '・現在' : ''}</span><b>${s.d}</b><small>${s.s}　${s.b} →</small></button>`;
    }).join('');
  }

  function render() {
    const root = $('td-root');
    if (!root) return;
    const set = (id, h) => { const el = $(id); if (el && el.innerHTML !== h) el.innerHTML = h; };
    if (!$('td-mkt')) root.innerHTML = `
      <section class="card td-card td-wide"><div class="td-h"><h3>大盤</h3><a onclick="switchTab('regime')">看大盤解析 →</a></div><div id="td-mkt"></div></section>
      <section class="card td-card"><div class="td-h"><h3>今天可以看的股票</h3><span>🆕 新選股法</span></div><div id="td-pick"></div></section>
      <section class="card td-card"><div class="td-h"><h3>清單裡要處理的</h3><span>停損、目標</span></div><div id="td-watch"></div></section>
      <section class="td-wide td-steps" id="td-steps" aria-label="現在該看哪一頁"></section>`;
    set('td-mkt', marketHtml()); set('td-pick', picksHtml() + dispHtml()); set('td-watch', watchHtml()); set('td-steps', stepsHtml());
  }

  async function loadSnap() {
    if (snap && Date.now() - snapAt < 120000) return;
    snapAt = Date.now();
    try {
      const s = await apiOnce('/api/wave/snapshot?sym=TX', 120000);
      if (s && s.ok) { snap = s; snapErr = ''; } else snapErr = (s && s.error) || '還沒有資料';
    } catch (e) { snapErr = e.message; }
    render();
  }

  window.todayOnShow = function () {
    render();
    loadSnap();
    loadDisp();
    if (typeof _loadTiers === 'function') _loadTiers().then(render).catch(() => {});
    if (typeof _loadLevels === 'function') _loadLevels().then(render).catch(() => {});
    clearInterval(timer);
    timer = setInterval(() => {                                  // 只在看這一頁的時候更新
      if (_navCur !== 'today') { clearInterval(timer); return; }
      if (document.visibilityState !== 'visible') return;
      render(); loadSnap();
    }, 5000);
  };
  if (_navCur === 'today') window.todayOnShow();
})();
