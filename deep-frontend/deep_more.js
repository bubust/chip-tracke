/* 深度分析「📋 基本／💰 財務／📰 新聞／🔄 產業」（B238，規則見 PLAN-B238.md）
   點到分頁才跟 /api/stock/{sid}/deep-more 要資料；還沒回來先畫 deep-analysis 已經有的。
   用 dashboard.html 的小工具：_esc、_dpN、_dpS、_dpC、_dpRow、_dpCell、_dpMsg、_dpBars、_dpLine、_dpColumns、api */
const DeepMore = (() => {
  const store = {};                                   // {sid: {part: 資料 | {err}}}
  const busy = {}, fresh = new Set();
  let newsCat = '重點', peerKey = 'cap', peerAll = false;
  const css = document.createElement('style');
  css.textContent = `
  #deep-panel .dm-say { font-size:1rem;font-weight:700;line-height:1.65;color:var(--text);margin:2px 0 12px;max-width:70em }
  #deep-panel .dm-grid { display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px;margin-bottom:4px }
  #deep-panel .dm-grid .dp-cell .v { font-size:1.2rem }
  #deep-panel .dm-chk { display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:8px }
  #deep-panel .dm-chk > div { background:var(--line);border-radius:8px;padding:9px 11px;font-size:.82rem;line-height:1.5 }
  #deep-panel .dm-chk b { display:flex;justify-content:space-between;gap:8px;font-size:.84rem }
  #deep-panel .dm-chk span { display:block }
  #deep-panel .dm-chk b em { font-style:normal;flex-shrink:0;font-size:.76rem }
  #deep-panel .dm-good { color:var(--red) } #deep-panel .dm-mid { color:var(--muted) } #deep-panel .dm-bad { color:var(--orange, #ffa94d) }
  #deep-panel .dm-key { display:flex;flex-wrap:wrap;gap:2px 14px;font-size:.74rem;color:var(--muted);margin:0 0 4px }
  #deep-panel .dm-key i { display:inline-block;width:12px;height:3px;border-radius:2px;margin-right:5px;vertical-align:middle }
  #deep-panel .dm-key i.b { height:10px }
  #deep-panel .dm-gauge { position:relative;height:12px;border-radius:6px;overflow:visible;display:flex;gap:2px;margin:26px 0 6px }
  #deep-panel .dm-gauge > i { height:12px;border-radius:3px }
  #deep-panel .dm-gauge > b { position:absolute;top:-22px;transform:translateX(-50%);font-size:.76rem;white-space:nowrap }
  #deep-panel .dm-gauge > u { position:absolute;top:-4px;width:3px;height:20px;margin-left:-1.5px;border-radius:2px;background:var(--text) }
  #deep-panel .dm-gl { display:flex;justify-content:space-between;gap:6px;font-size:.76rem;color:var(--muted);line-height:1.45 }
  #deep-panel .dm-gl span:nth-child(2) { text-align:center } #deep-panel .dm-gl span:nth-child(3) { text-align:right }
  #deep-panel .dm-chips { display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 6px }
  #deep-panel .dm-chips button { background:none;border:1px solid var(--line);border-radius:8px;color:var(--muted);font-size:.76rem;padding:5px 10px;cursor:pointer }
  #deep-panel .dm-chips button.on { color:var(--blue);border-color:var(--blue) }
  #deep-panel .dm-two { display:grid;grid-template-columns:minmax(0,1fr);gap:4px 26px }
  @container (min-width: 760px) { #deep-panel .dm-chk { grid-template-columns:repeat(3,minmax(0,1fr)) } #deep-panel .dm-two { grid-template-columns:minmax(0,1.6fr) minmax(0,1fr) } #deep-panel .dm-two.eq { grid-template-columns:repeat(2,minmax(0,1fr)) } }
  #deep-panel .dm-n { border-bottom:1px solid var(--line);padding:9px 0;font-size:.86rem;line-height:1.5 }
  #deep-panel .dm-n a { color:var(--text);text-decoration:none } #deep-panel .dm-n a:hover { color:var(--blue) }
  #deep-panel .dm-n .m { font-size:.74rem;color:var(--muted);margin-top:2px;display:flex;flex-wrap:wrap;gap:0 10px }
  #deep-panel .dm-n summary { cursor:pointer;list-style-position:outside }
  #deep-panel .dm-n pre { white-space:pre-wrap;font:inherit;font-size:.78rem;color:var(--muted);background:var(--inset);border-radius:6px;padding:8px 10px;margin:6px 0 0;max-height:320px;overflow:auto }
  #deep-panel .dm-more > summary { cursor:pointer;color:var(--blue);font-size:.82rem;padding:8px 0 }
  #deep-panel .dm-scroll { overflow-x:auto } #deep-panel .dm-scroll td, #deep-panel .dm-scroll th { white-space:nowrap;padding:5px 6px !important }
  #deep-panel tr.dm-me td { background:var(--line);font-weight:700 }
  #deep-panel .dm-pick { background:none;border:none;color:var(--blue);cursor:pointer;font:inherit;padding:2px 0;text-align:left }
  #deep-panel .dm-wait { color:var(--muted);font-size:.8rem;padding:8px 0 }`;
  document.head.appendChild(css);

  const say = t => t ? `<div class="dm-say">${_esc(t)}</div>` : '';
  const wait = m => !m ? '<div class="dm-wait">更多資料載入中…</div>' : m.err ? `<div class="dm-wait">更多資料這次沒抓到（${_esc(m.err)}），按右上角 🔄 再試一次。</div>` : '';
  const md = d => d ? `${+d.slice(5, 7)}/${+d.slice(8, 10)}` : '';
  const pctv = (v, nd = 1) => v == null ? '—' : `<span class="${_dpC(v)}">${_dpS(v, nd)}%</span>`;
  const yi = v => v == null ? '—' : _dpN(v, Math.abs(v) >= 100 ? 0 : 1);
  const xl = (n, W) => [...new Set([0, Math.floor((n - 1) / 2), n - 1])].map(i => [i, i === 0 ? 0 : i === n - 1 ? W : null]);
  const xlab = (xs, X, W, H) => xl(xs.length, W).map(([i, p]) => `<text x="${p ?? X(i).toFixed(1)}" y="${H - 2}" text-anchor="${i === 0 ? 'start' : i === xs.length - 1 ? 'end' : 'middle'}">${_esc(xs[i])}</text>`).join('');

  // 多條線（一個 Y 軸）：S=[{name,color,v:[]}]；invert＝數字小的畫上面（名次）
  function lines(xs, S, o = {}) {
    const all = S.flatMap(s => s.v).filter(v => v != null && isFinite(v));
    if (all.length < 2) return '';
    const W = o.w || 320, H = o.h || 120, T = 14, B = 15, n = xs.length, f = o.fmt || (v => _dpN(v, 1));
    const lo = Math.min(...all), hi = Math.max(...all), pad = (hi - lo) * .06 || 1, a = lo - pad, b = hi + pad;
    const X = i => 3 + i * (W - 8) / Math.max(1, n - 1), Y = v => o.invert ? T + (v - a) / (b - a) * (H - T - B) : T + (b - v) / (b - a) * (H - T - B);
    const zero = o.base != null && o.base > a && o.base < b ? `<line x1="0" x2="${W}" y1="${Y(o.base).toFixed(1)}" y2="${Y(o.base).toFixed(1)}" stroke-dasharray="4 3" style="stroke:var(--faint)"/>` : '';
    const ps = S.map(s => {
      let d = '', pen = false;
      s.v.forEach((v, i) => { if (v == null || !isFinite(v)) { pen = false; return; } d += `${pen ? 'L' : 'M'}${X(i).toFixed(1)} ${Y(v).toFixed(1)}`; pen = true; });
      const li = s.v.map(v => v != null && isFinite(v)).lastIndexOf(true);
      return `<path d="${d}" fill="none" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" style="stroke:${s.color}"/>` + (li >= 0 ? `<circle cx="${X(li).toFixed(1)}" cy="${Y(s.v[li]).toFixed(1)}" r="3.5" stroke-width="1.5" style="fill:${s.color};stroke:var(--inset)"/>` : '');
    }).join('');
    const cw = (W - 8) / Math.max(1, n - 1);
    const hits = xs.map((x, i) => `<g class="col"><title>${_esc(`${x}\n` + S.map(s => `${s.name} ${s.v[i] == null ? '—' : f(s.v[i])}`).join('\n'))}</title><rect class="hit" x="${(X(i) - cw / 2).toFixed(1)}" y="0" width="${cw.toFixed(1)}" height="${H - B}" fill="transparent"/></g>`).join('');
    const key = S.length > 1 ? `<div class="dm-key">${S.map(s => { const v = s.v.filter(z => z != null); return `<span><i style="background:${s.color}"></i>${_esc(s.name)}　${v.length ? f(v[v.length - 1]) : '—'}</span>`; }).join('')}</div>` : '';
    return `${key}<svg class="dp-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="${_esc(o.label || '')}">${zero}${ps}${hits}${xlab(xs, X, W, H)}<text x="0" y="9">${_esc(o.invert ? `最前 第 ${lo} 名　最後 第 ${hi} 名` : `${f(lo)}～${f(hi)}`)}</text></svg>`;
  }

  // 兩組並排長條（本業／業外、現金流）：0 以上往上、以下往下
  function pair(xs, A, B2, o = {}) {
    const all = [...A.v, ...B2.v].filter(v => v != null && isFinite(v));
    if (!all.length) return '';
    const W = 320, H = o.h || 120, T = 14, B = 15, n = xs.length, hi = Math.max(0, ...all), lo = Math.min(0, ...all), sp = (hi - lo) || 1;
    const Y = v => T + (hi - v) / sp * (H - T - B), cw = W / n, bw = Math.min(14, cw * .36);
    const bar = (v, x, c) => v == null ? '' : `<rect class="m" x="${x.toFixed(1)}" y="${Y(Math.max(v, 0)).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1, Math.abs(Y(v) - Y(0))).toFixed(1)}" rx="1.5" style="fill:${c}"/>`;
    const cols = xs.map((x, i) => `<g class="col"><title>${_esc(`${x}\n${A.name} ${yi(A.v[i])} 億\n${B2.name} ${yi(B2.v[i])} 億`)}</title><rect class="hit" x="${(i * cw).toFixed(1)}" y="0" width="${cw.toFixed(1)}" height="${H - B}" fill="transparent"/>${bar(A.v[i], i * cw + cw / 2 - bw - 1, A.color)}${bar(B2.v[i], i * cw + cw / 2 + 1, B2.color)}</g>`).join('');
    return `<div class="dm-key"><span><i class="b" style="background:${A.color}"></i>${_esc(A.name)}</span><span><i class="b" style="background:${B2.color}"></i>${_esc(B2.name)}</span></div>
      <svg class="dp-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="${_esc(o.label || '')}"><line x1="0" x2="${W}" y1="${Y(0).toFixed(1)}" y2="${Y(0).toFixed(1)}" style="stroke:var(--faint)"/>${cols}${xlab(xs, i => i * cw + cw / 2, W, H)}<text x="0" y="9">${_esc(`最高 ${yi(hi)} 億` + (lo < 0 ? `　最低 ${yi(lo)} 億` : ''))}</text></svg>`;
  }

  // 位置尺：0～100 三段；pos＝現在的位置
  const gauge = (pos, cuts, now) => `<div class="dm-gauge"><i style="width:${cuts[0]}%;background:color-mix(in srgb,var(--blue) 30%,var(--line))"></i><i style="width:${cuts[1] - cuts[0]}%;background:color-mix(in srgb,var(--blue) 55%,var(--line))"></i><i style="flex:1;background:var(--blue)"></i>
    <u style="left:${pos}%"></u><b style="left:${Math.min(88, Math.max(12, pos))}%">${now}</b></div>`;

  // ── 📋 基本 ──
  function fund(d, m) {
    const f = d.valuation || {}, t = d.technical || {}, b = m && m.band, dv = (m && m.dividend) || {}, p = m && m.profile;
    if (!f.etf && !d.valuation && !m) return _dpMsg('📋', '基本資料載入中…');
    const peer = f.per == null ? '現在虧損或沒有本益比' : f.pe_vs_peer == null ? '' : `同產業一般 ${f.peer_pe_median} 倍，${f.pe_vs_peer < .8 ? '比同業便宜' : f.pe_vs_peer <= 1.2 ? '跟同業差不多' : '比同業貴'}`;
    const tag = b ? { cheap: '便宜', mid: '中間', rich: '偏貴' }[b.tag] : '—';
    const cells = f.etf ? '' : `<div class="dm-grid">
      ${_dpCell('跟自己以前比', tag, b ? `比過去 ${_esc(b.years)} 年 ${_esc(b.pos)}% 的時間貴` : m ? '資料不到一年，不判斷' : '')}
      ${_dpCell('本益比', b && b.kind === 'per' ? _esc(b.now) + ' 倍' : f.per != null ? _esc(f.per) + ' 倍' : '—', _esc(peer))}
      ${_dpCell('殖利率', f.dividend_yield != null ? _esc(f.dividend_yield) + '%' : '—', dv.avg_yield ? `近 ${_esc(dv.avg_n)} 年平均 ${_esc(dv.avg_yield)}%` : '')}
      ${_dpCell('市值', f.market_cap != null ? _dpN(f.market_cap) + ' 億' : '—', f.capital != null ? `股本 ${_dpN(f.capital, 0)} 億` : '')}
      ${_dpCell('近一年高低點', t.pos52 != null ? Math.round(t.pos52 * 100) + '%' : '—', t.w52_low != null ? `0%＝最低 ${_esc(t.w52_low)}，100%＝最高 ${_esc(t.w52_high)}` : '')}</div>`;
    let h = say((m && m.say) || '') + cells + wait(m);
    if (b) {
      const s = b.series, xs = s.map(x => x[0].slice(0, 7));
      h += `<div class="dp-sec">現在算便宜還是貴（跟自己過去 ${_esc(b.years)} 年比${_esc(b.name)}）</div><div class="dp-box">
        ${gauge(b.pos, [30, 70], `現在 ${_esc(b.now)} 倍`)}
        <div class="dm-gl"><span>便宜<br>低於 ${_dpN(b.price.low, 1)} 元</span><span>中間值<br>${_dpN(b.price.mid, 1)} 元</span><span>偏貴<br>高於 ${_dpN(b.price.high, 1)} 元</span></div>
        <div class="dp-cap" style="margin-top:12px"><span>${_esc(b.name)}走勢，虛線是中間值 ${_esc(b.band.mid)} 倍</span></div>
        ${lines(xs, [{ name: b.name, color: 'var(--blue)', v: s.map(x => x[1]) }], { h: 104, base: b.band.mid, fmt: v => _dpN(v, 2) + ' 倍', label: b.name })}
        <div class="dp-note" style="margin-top:6px">${b.kind === 'pbr' ? `這檔有 ${_esc(b.loss_weeks)}% 的時間沒有本益比（虧損），看淨值比比較準。淨值比＝股價是公司每股家底的幾倍。` : '本益比＝用現在的價錢買，照目前賺錢速度要幾年回本。'}價格是用現在的${b.kind === 'pbr' ? '淨值' : '獲利'}換算的，${b.kind === 'pbr' ? '淨值' : '獲利'}變了就會跟著變，不是目標價。</div></div>`;
    }
    const ys = dv.years || [];
    if (ys.length) {
      const L = dv.last || {};
      h += `<div class="dp-sec">每年配多少現金（元／股）</div><div class="dp-box">
        ${_dpBars(ys.map(y => ({ x: String(y.y), v: y.cash, tip: `${y.y} 年：現金 ${y.cash} 元${y.stock ? `、股票 ${y.stock} 元` : ''}${y.yld ? `，殖利率 ${y.yld}%` : ''}` })), { h: 84, fmt: v => _dpN(v, 2) + ' 元', label: '每年現金股利' })}
        ${dv.next ? _dpRow('下一次除息', `${_esc(dv.next.ex)}　${_esc(dv.next.cash)} 元`) : ''}
        ${L.ex ? _dpRow('上一次除息', `${_esc(L.ex)}　${_esc(+(+L.cash).toFixed(2))} 元${L.fill ? `，第 ${_esc(L.fill)} 天填息` : L.fill === 0 ? '，還沒填息' : ''}`) : ''}
        ${dv.fill_n ? _dpRow('過去填息', `${_esc(dv.fill_n)} 次裡 ${_esc(dv.filled)} 次有填${dv.fill_med ? `，一般 ${_esc(dv.fill_med)} 天` : ''}`) : ''}
        <details class="dm-more"><summary>每年的數字</summary><table class="dp-t"><tr><th>年</th><th>現金</th><th>股票</th><th>殖利率</th><th>幾天填息</th></tr>
        ${ys.slice().reverse().map(y => `<tr><td>${_esc(y.y)}</td><td>${_dpN(y.cash, 2)}</td><td>${y.stock ? _dpN(y.stock, 2) : '—'}</td><td>${y.yld ? _dpN(y.yld, 1) + '%' : '—'}</td><td>${y.n > 1 ? `一年 ${_esc(y.n)} 次` : y.fill ? _esc(y.fill) + ' 天' : y.fill === 0 ? '還沒' : '—'}</td></tr>`).join('')}</table></details>
        <div class="dp-note">填息＝除息後股價漲回除息前的收盤，等於真的賺到股利。照除息日的年份算。</div></div>`;
    } else if (m && !m.err) h += '<div class="dp-sec">配息</div><div class="dp-box dp-note">近 10 年沒有配息紀錄，或這次沒抓到。</div>';
    if (p) h += `<div class="dp-sec">公司在做什麼</div><div class="dp-box">
        <div style="font-size:.86rem;line-height:1.65;margin-bottom:6px">${_esc(p.business || '—')}</div>
        ${_dpRow('產業', _esc(p.industry || f.sector_name || '—'))}${_dpRow('董事長', _esc(p.chairman || '—'))}
        ${_dpRow('成立／公開發行或上市', `${_esc((p.founded || '—').slice(0, 7))}／${_esc((p.listed || '—').slice(0, 7))}`)}
        ${p.old_name ? _dpRow('以前的名字', _esc(p.old_name)) : ''}
        ${/^https?:\/\//.test(p.web || '') ? _dpRow('官網', `<a href="${_esc(p.web)}" target="_blank" rel="noopener" style="color:var(--blue)">打開</a>`) : ''}
        ${f.shares != null ? _dpRow('全部股票', _dpN(f.shares * 1e5) + ' 張') : ''}</div>`;
    return h + (f.etf && !ys.length && m ? _dpMsg('📋', 'ETF 沒有本益比與財報') : '') + `<div class="dp-note" style="margin-top:10px">來源：證交所／櫃買、公開資訊觀測站、FinMind。便宜或貴只是跟自己以前比，沒有算進綜合分數。</div>`;
  }

  // ── 💰 財務 ──
  function fin(d, m) {
    const f = d.valuation || {};
    if (f.etf || (m && m.etf)) return _dpMsg('💰', 'ETF 沒有財報');
    const qs = (m && m.qs) || [], hs = (m && m.health) || [], xs = qs.map(q => q.q), col = k => qs.map(q => q[k]), has = k => qs.some(q => q[k] != null);
    const bil = v => v == null ? '—' : (v / 1e5 >= 1 ? _dpN(v / 1e5, 1) + ' 億' : _dpN(v / 1e3, 1) + ' 百萬');       // 千元 → 億
    const ST = { good: '✓ 好', mid: '△ 普通', bad: '⚠ 要注意' };
    let h = say(m && m.say) + wait(m);
    if (hs.length) h += `<div class="dm-chk">${hs.map(x => `<div><b>${_esc(x.k)}<em class="dm-${x.st}">${ST[x.st]}</em></b><span>${_esc(x.v)}</span><span class="dp-note">${_esc(x.why)}</span></div>`).join('')}</div>
      <div class="dp-note" style="margin-top:6px">好壞的門檻是一般常用的標準，沒有回測過，也沒有算進綜合分數。不同產業本來就不一樣，跟同業比更準。</div>`;
    const rv = d.revenue, rh = d.revenue_history, ms = (rh && rh.months) || [], ym = s => String(s).slice(2).replace('-', '/');
    if (rv || ms.length >= 3) h += `<div class="dp-sec">月營收${rh && rh.is_high ? `：<b class="dp-up">創 ${_esc(rh.span)} 個月新高</b>` : ''}</div><div class="dp-box">
        ${rv ? _dpRow(`${_esc(rv.ym || '')} 營收`, bil(rv.revenue)) + _dpRow('比去年同月／比上月', `${pctv(rv.yoy)}　${pctv(rv.mom)}`) + _dpRow('今年累計比去年', pctv(rv.ytd_yoy)) : ''}
        ${ms.length >= 3 ? `<div class="dp-cap" style="margin-top:8px"><span>每月營收（億）</span></div>${_dpBars(ms.map(x => ({ x: ym(x.ym), v: x.rev, tip: `${x.ym}：${_dpN(x.rev, 2)} 億（年增 ${_dpS(x.yoy, 1)}%）` })), { h: 76, fmt: v => _dpN(v, v >= 100 ? 0 : 1), label: '月營收' })}
        <div class="dp-cap"><span>比去年同月（%）</span>${rh.yoy3 != null ? `<span>近 3 個月合計 ${pctv(rh.yoy3)}</span>` : ''}</div>${_dpBars(ms.map(x => ({ x: ym(x.ym), v: x.yoy, tip: `${x.ym} 年增 ${_dpS(x.yoy, 1)}%` })), { signed: true, h: 60, fmt: v => _dpS(v, 0) + '%', label: '年增率' })}` : ''}
        ${rv && rv.note ? `<div class="dp-note">公司說明：${_esc(rv.note)}</div>` : ''}</div>`;
    const q = qs[qs.length - 1];
    if (q && has('op') && has('non')) h += `<div class="dp-sec">錢是本業賺的，還是業外？（億）</div><div class="dp-box">
        ${pair(xs, { name: '本業', color: 'var(--blue)', v: col('op') }, { name: '業外', color: 'var(--yellow)', v: col('non') }, { label: '本業與業外' })}
        <div class="dp-note" style="margin-top:6px">${_esc(q.q)}：本業 ${yi(q.op)} 億、業外 ${yi(q.non)} 億。業外包含賣資產、匯率、投資收益，常常只有一次。</div></div>`;
    if (has('eps')) h += `<div class="dp-sec">每股賺多少（EPS，元）</div><div class="dp-box">${_dpBars(qs.map(x => ({ x: x.q, v: x.eps, tip: `${x.q} EPS ${x.eps} 元` })), { signed: true, h: 84, fmt: v => _dpN(v, 2) + ' 元', label: 'EPS' })}
        ${qs.length >= 4 ? _dpRow('近四季合計', _dpN(qs.slice(-4).reduce((a, x) => a + (x.eps || 0), 0), 2) + ' 元') : ''}${qs.length >= 5 && qs[qs.length - 5].eps ? _dpRow('最新一季比去年同季', `${_dpN(q.eps, 2)} 元，去年 ${_dpN(qs[qs.length - 5].eps, 2)} 元`) : ''}</div>`;
    if (has('gm')) h += `<div class="dp-sec">賣 100 元東西，最後剩多少</div><div class="dp-box">
        ${lines(xs, [{ name: '扣成本後（毛利率）', color: 'var(--blue)', v: col('gm') }, { name: '再扣人事研發（營益率）', color: 'var(--yellow)', v: col('om') }, { name: '全部扣完（淨利率）', color: 'var(--purple)', v: col('nm') }], { h: 124, base: 0, fmt: v => _dpN(v, 1), label: '三率' })}</div>`;
    if (has('ocf')) h += `<div class="dp-sec">有沒有真的收到現金（億）</div><div class="dp-box">
        ${pair(xs, { name: '營業收進的現金', color: 'var(--blue)', v: col('ocf') }, { name: '扣掉買設備後剩的', color: 'var(--yellow)', v: col('fcf') }, { label: '現金流' })}
        <div class="dp-note" style="margin-top:6px">第二根是負的＝賺進來的不夠買設備，要靠借錢或老本。</div></div>`;
    if (has('inv_days') || has('debt')) h += `<div class="dp-sec">存貨和負債</div><div class="dp-box">
        ${has('inv_days') ? `<div class="dp-cap"><span>存貨幾天賣得完</span><span>現在 ${_esc(q.inv_days ?? '—')} 天</span></div>${lines(xs, [{ name: '存貨天數', color: 'var(--yellow)', v: col('inv_days') }], { h: 76, fmt: v => _dpN(v) + ' 天', label: '存貨天數' })}` : ''}
        ${has('debt') ? `<div class="dp-cap"><span>負債占資產幾 %</span><span>現在 ${_esc(q.debt ?? '—')}%</span></div>${lines(xs, [{ name: '負債比', color: 'var(--blue)', v: col('debt') }], { h: 76, fmt: v => _dpN(v, 1) + '%', label: '負債比' })}` : ''}</div>`;
    if (qs.length) {
      const C = [['eps', 'EPS', 2], ['rev', '營收億', 0], ['gm', '毛利%', 1], ['om', '營益%', 1], ['op', '本業億', 1], ['non', '業外億', 1], ['ocf', '營業現金億', 0], ['debt', '負債%', 1]].filter(c => has(c[0]));
      h += `<div class="dp-sec">每季數字</div><details class="dm-more"><summary>打開 ${qs.length} 季的表</summary><div class="dp-box dm-scroll"><table class="dp-t"><tr><th>季</th>${C.map(c => `<th>${c[1]}</th>`).join('')}</tr>
        ${qs.slice().reverse().map(x => `<tr><td>${_esc(x.q)}</td>${C.map(c => `<td>${_dpN(x[c[0]], c[2])}</td>`).join('')}</tr>`).join('')}</table></div></details>`;
    }
    if (!qs.length && m && !m.err && !rv && !ms.length) return _dpMsg('💰', '沒有營收／財報資料（剛上市，或 FinMind 今天的免費額度用完）');
    return h + (m ? '<div class="dp-note" style="margin-top:10px">來源：證交所／櫃買月營收、FinMind 財報（每季公布後更新）。</div>' : '');
  }

  // ── 📰 新聞 ──
  function newsChart(m, W) {
    const c = m.closes || [], ds = m.days || [];
    if (c.length < 10) return '';
    const H = 170, T = 16, B = 18, R = 46, lo = Math.min(...c), hi = Math.max(...c), n = c.length;
    const X = i => 4 + i * (W - R - 8) / (n - 1), Y = v => T + (hi - v) / ((hi - lo) || 1) * (H - T - B);
    const by = {};
    m.items.filter(x => x.cat !== '盤勢').forEach(x => { if (x.re) (by[x.re.day] = by[x.re.day] || { n: [], a: [] }).n.push(x.title); });
    m.ann.forEach(x => { if (x.re) (by[x.re.day] = by[x.re.day] || { n: [], a: [] }).a.push(x.title); });
    const cw = (W - R - 8) / (n - 1);
    const pts = ds.map((d, i) => { const e = by[d]; if (!e) return '';
      return `<circle cx="${X(i).toFixed(1)}" cy="${Y(c[i]).toFixed(1)}" r="${e.a.length ? 5.5 : 4.5}" stroke-width="2" style="fill:${e.a.length ? 'var(--yellow)' : 'var(--blue)'};stroke:var(--inset)"/>`; }).join('');
    const hits = ds.map((d, i) => { const e = by[d], ch = i ? (c[i] / c[i - 1] - 1) * 100 : null;
      const tip = `${d}　收盤 ${_dpN(c[i], 2)}（${_dpS(ch, 1)}%）` + (e ? '\n' + [...e.a.map(t => '公告：' + t), ...e.n].slice(0, 5).map(t => t.slice(0, 46)).join('\n') : '');
      return `<g class="col"><title>${_esc(tip)}</title><rect class="hit" x="${(X(i) - cw / 2).toFixed(1)}" y="0" width="${cw.toFixed(1)}" height="${H - B}" fill="transparent"/></g>`; }).join('');
    const lab = [0, .25, .5, .75, 1].map(k => Math.round((n - 1) * k)).map((i, j) => `<text x="${X(i).toFixed(1)}" y="${H - 3}" text-anchor="${j === 0 ? 'start' : 'middle'}">${md(ds[i])}</text>`).join('');
    return `<div class="dm-key"><span><i class="b" style="background:var(--yellow);border-radius:50%;width:10px"></i>公司公告</span><span><i class="b" style="background:var(--blue);border-radius:50%;width:10px"></i>媒體新聞</span><span>滑鼠移到點上看是哪一則</span></div>
      <svg class="dp-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="近 60 天收盤與消息"><path d="${c.map((v, i) => `${i ? 'L' : 'M'}${X(i).toFixed(1)} ${Y(v).toFixed(1)}`).join('')}" fill="none" stroke-width="2" stroke-linejoin="round" style="stroke:var(--muted)"/>${pts}${hits}${lab}
      <text x="${W - R + 4}" y="${(Y(hi) + 4).toFixed(1)}">${_dpN(hi, 1)}</text><text x="${W - R + 4}" y="${(Y(lo) + 4).toFixed(1)}">${_dpN(lo, 1)}</text></svg>`;
  }
  const react = r => r ? `<span>${r.next ? '下個交易日 ' : ''}${md(r.day)} 股價 ${pctv(r.pct)}</span>` : '';
  function news(d, m, W) {
    if (!m || m.err) {                                           // 還沒回來／失敗：先放 deep-analysis 帶來的標題
      const it = (d.news || {}).items || [];
      return wait(m) + it.map(n => `<div class="dm-n"><a href="${_esc(/^https?:\/\//.test(n.link || '') ? n.link : '#')}" target="_blank" rel="noopener">${_esc(n.title || '—')}</a><div class="m"><span>${_esc(n.publisher || '')}</span><span>${_esc(n.date || '')}</span></div></div>`).join('');
    }
    const cnt = c => c === '重點' ? m.items.filter(x => x.cat !== '盤勢').length : c === '全部' ? m.items.length : m.items.filter(x => x.cat === c).length;
    const cats = ['重點', '營收財報', '法人看法', '訂單產品', '盤勢', '全部'].filter(c => cnt(c));
    if (!cats.includes(newsCat)) newsCat = cats[0] || '全部';
    const list = m.items.filter(x => newsCat === '全部' || (newsCat === '重點' ? x.cat !== '盤勢' : x.cat === newsCat));
    const item = x => `<div class="dm-n"><a href="${_esc(/^https?:\/\//.test(x.link || '') ? x.link : '#')}" target="_blank" rel="noopener">${_esc(x.title)}</a>
      <div class="m"><span>${x.ts.length > 10 ? `${md(x.ts)} ${_esc(x.ts.slice(11))}` : `約 ${md(x.ts)}`}</span><span>${_esc(x.publisher)}${x.more ? `等 ${x.more + 1} 家` : ''}</span>${x.tone ? `<span class="${x.tone === 'up' ? 'dp-up' : 'dp-dn'}">${x.tone === 'up' ? '偏多' : '偏空'}</span>` : ''}${react(x.re)}</div></div>`;
    const ann = m.ann.map(x => `<details class="dm-n" data-p="${_esc(JSON.stringify(x.p))}" ontoggle="DeepMore.ann(this)"><summary>${_esc(x.title)}<div class="m"><span>${md(x.ts)} ${_esc(x.ts.slice(11))}</span><span>${_esc(x.cat)}</span>${react(x.re)}</div></summary><pre>載入中…</pre></details>`).join('');
    return say(m.say) + newsChart(m, W) + `<div class="dm-two"><div><div class="dp-sec">媒體新聞（近 30 天）</div>
      <div class="dm-chips">${cats.map(c => `<button type="button" class="${c === newsCat ? 'on' : ''}" onclick="DeepMore.cat('${c}')">${c} ${cnt(c)}</button>`).join('')}</div>
      ${list.map(item).join('') || `<div class="dm-wait">${m.media_ok ? '近 30 天沒有標題提到這檔的新聞' : '新聞這次沒抓到，按右上角 🔄 再試一次'}</div>`}</div>
      <div><div class="dp-sec">公司自己公告的（近 90 天，點開看全文）</div>${ann || `<div class="dm-wait">${m.ann_ok ? '近 90 天沒有重大訊息' : '公開資訊觀測站這次沒回應，稍後再試'}</div>`}</div></div>
      <div class="dp-note" style="margin-top:10px">偏多偏空只看標題的字，可能會判錯。股價漲跌是那天整天的，不一定是這則消息造成的。來源：Google 新聞、公開資訊觀測站。</div>`;
  }
  async function ann(el) {
    if (!el.open || el.dataset.ok) return;
    el.dataset.ok = 1;
    const p = JSON.parse(el.dataset.p), pre = el.querySelector('pre');
    try {
      const r = await api('GET', `/api/stock/${encodeURIComponent(_dpSid)}/announce?d=${encodeURIComponent(p.enterDate)}&n=${encodeURIComponent(p.serialNumber)}&m=${encodeURIComponent(p.marketKind)}`);
      pre.textContent = r.text || '這則沒有抓到全文。';
      if (!r.text) delete el.dataset.ok;
    } catch (e) { pre.textContent = '這次沒抓到，關起來再點一次。'; delete el.dataset.ok; }
  }

  // ── 🔄 產業 ──
  const SORT = { cap: '市值', d20: '20 天', d5: '5 天', d1: '今天', yoy: '營收年增', per: '本益比低' };
  function sec(d, m, W) {
    const half = W >= 760 ? (W - 86) / 2 : W - 30;
    const s = d.sector;
    if (m && !m.err && !m.name && !s) return _dpMsg('🔄', '沒有產業資料（ETF，或要先初始化產業輪動）');
    const o = m && m.name ? m : null, now = (o && o.now) || {}, ps = ((o && o.peers) || []).map(p => ({ ...p, cap: p.sh && p.close ? p.sh * p.close : null }));
    const me = ps.find(p => p.me), L = o && o.lines, last = a => a ? a.filter(v => v != null).slice(-1)[0] : null;
    const r20 = s ? s.rank20d : null, tot = o ? o.total : s && s.total;
    let h = say(o ? o.say : s ? `屬於${s.sector_name}。` : '') + `<div class="dm-grid">
      ${_dpCell('產業最近 20 天', r20 != null && tot ? `第 ${_esc(r20)} 名` : '—', tot ? `${_esc((o || {}).name || s.sector_name)}，全部 ${_esc(tot)} 個產業` : '')}
      ${o ? _dpCell('產業裡站上月線的', now.a20 != null ? Math.round(now.a20 * 100) + '%' : '—', now.a20 == null ? '' : now.a20 >= .6 ? '多數股票都強' : now.a20 >= .4 ? '一半一半' : '多數股票偏弱') : ''}
      ${me ? _dpCell('這檔在同業裡', `第 ${_esc(me.rk)} 名`, `${_esc(ps.length)} 檔，照近 20 天漲幅`) : ''}
      ${L ? _dpCell(`近 ${o.days.length - 1} 天比同業平均`, `<span class="${_dpC(last(L.me) - last(L.peer))}">${last(L.me) >= last(L.peer) ? '贏' : '輸'} ${_dpN(Math.abs(last(L.me) - last(L.peer)), 1)} 個百分點</span>`, `這檔 ${_dpS(last(L.me) - 100, 1)}%，同業 ${_dpS(last(L.peer) - 100, 1)}%`) : ''}</div>` + wait(m);
    if (s && s.stale) h += `<div class="dp-note">產業名次的資料停在 ${_esc(_dpDate(s.date))}，比較舊。</div>`;
    if (o) {
      let two = '';
      if (L) two += `<div><div class="dp-sec">這檔、同業、大盤一起比（起點＝100）</div><div class="dp-box">${lines(o.days.map(md), [{ name: _dpName || '這檔', color: 'var(--blue)', v: L.me }, { name: '同業平均', color: 'var(--yellow)', v: L.peer }, ...(L.mkt ? [{ name: o.mkt_name, color: 'var(--muted)', v: L.mkt }] : [])], { w: half, h: 170, base: 100, fmt: v => _dpN(v, 1), label: '走勢比較' })}</div></div>`;
      const hs = (o.hist || []).filter(x => x.r20);
      if (hs.length >= 5) two += `<div><div class="dp-sec">產業名次怎麼變（越上面越強）</div><div class="dp-box">${lines(hs.map(x => md(_dpDate(x.d))), [{ name: '20 天名次', color: 'var(--blue)', v: hs.map(x => x.r20) }], { w: half, h: 170, invert: true, fmt: v => `第 ${v} 名`, label: '產業名次' })}</div></div>`;
      if (two) h += `<div class="dm-two eq">${two}</div>`;
      if (ps.length) {
        const big = peerKey === 'per' ? 1 : -1, val = p => peerKey === 'per' ? (p.per > 0 ? p.per : null) : p[peerKey];
        const so = ps.slice().sort((a, b) => { const x = val(a), y = val(b); return (x == null) - (y == null) || big * ((x || 0) - (y || 0)); });
        const cut = peerAll ? so : so.slice(0, 10), rows = me && !cut.some(p => p.me) ? [...cut, so.find(p => p.me)] : cut;
        h += `<div><div class="dp-sec">同業排行（點股名換成那一檔）</div><div class="dm-chips">${Object.entries(SORT).map(([k, n]) => `<button type="button" class="${k === peerKey ? 'on' : ''}" onclick="DeepMore.sort('${k}')">${n}</button>`).join('')}</div>
          <div class="dp-box dm-scroll"><table class="dp-t"><tr><th>股票</th><th>收盤</th><th>今天</th><th>5 天</th><th>20 天</th><th>本益比</th><th>營收年增</th><th>市值（億）</th></tr>
          ${rows.map(p => `<tr class="${p.me ? 'dm-me' : ''}"><td>${so.indexOf(p) + 1}　${p.me ? _esc(p.name || p.id) : `<button type="button" class="dm-pick" data-id="${_esc(p.id)}" data-n="${_esc(p.name || '')}" onclick="DeepMore.open(this)">${_esc(p.name || p.id)}</button>`} <span class="dp-mu">${_esc(p.id)}</span></td><td>${_dpN(p.close, p.close < 100 ? 2 : 1)}</td><td>${pctv(p.d1)}</td><td>${pctv(p.d5)}</td><td>${pctv(p.d20)}</td><td>${p.per ? _dpN(p.per, 1) : '—'}</td><td>${pctv(p.yoy)}</td><td>${_dpN(p.cap)}</td></tr>`).join('')}</table></div>
          ${ps.length > 10 ? `<button type="button" class="dm-pick" style="font-size:.82rem;padding:8px 0" onclick="DeepMore.all()">${peerAll ? '只看前 10 檔' : `看全部 ${ps.length} 檔`}</button>` : ''}</div>`;
      }
      if ((o.link || []).length) h += `<div><div class="dp-sec">走勢最像的股票（近 60 天，1＝完全一樣）</div><div class="dm-chips">${o.link.map(p => `<button type="button" data-id="${_esc(p.id)}" data-n="${_esc(p.name || '')}" onclick="DeepMore.open(this)">${_esc(p.name)}　${_dpN(p.corr, 2)}</button>`).join('')}</div></div>`;
    }
    return h + `<div class="dp-note" style="margin-top:10px">同業平均＝每檔一樣重；漲跌用沒有還原除權息的收盤算。<a href="/sector/" target="_blank" style="color:var(--blue)">打開產業輪動</a></div>`;
  }

  const R = { fund, fin, news, sec };
  function draw(tab, d) {
    const body = document.getElementById('dp-body'), m = (store[d.stock_id] || {})[tab];
    try {
      body.innerHTML = R[tab](d, m, Math.max(300, Math.min(1500, body.clientWidth - 40)));
      _dpColumns(body);
    } catch (err) {
      console.error('[DeepMore]', err);
      body.innerHTML = _dpMsg('⚠️', `畫面產生失敗：${_esc(err.message)}`);
    }
  }
  function render(tab, d) {
    const sid = d.stock_id, st = store[sid] = store[sid] || {}, k = sid + tab;
    if (st[tab] && st[tab].err) delete st[tab];                   // 上次失敗 → 再點進來就重試
    draw(tab, d);
    if (st[tab] || busy[k]) return;
    busy[k] = true;
    const f = fresh.has(k) ? '&fresh=1' : '';
    fresh.delete(k);
    api('GET', `/api/stock/${encodeURIComponent(sid)}/deep-more?part=${tab}${f}`)
      .then(r => { st[tab] = r || {}; }, e => { st[tab] = { err: e.message || '伺服器忙碌' }; })
      .finally(() => {
        delete busy[k];
        if (_dpSid !== sid || _dpTab !== tab || !_dpData || _dpData.stock_id !== sid) return;      // 已經換股／換分頁
        const b = document.getElementById('dp-body'), y = b.scrollTop;
        draw(tab, d);
        b.scrollTop = y;
      });
  }
  const again = () => { const b = document.getElementById('dp-body'), y = b.scrollTop; if (_dpData) draw(_dpTab, _dpData); b.scrollTop = y; };
  return {
    has: t => t in R, render, ann,
    clear: sid => { delete store[sid]; Object.keys(R).forEach(t => fresh.add(sid + t)); },      // 🔄 重新抓
    cat: c => { newsCat = c; again(); }, sort: k => { peerKey = k; again(); }, all: () => { peerAll = !peerAll; again(); },
    open: el => { openDeepPanel(el.dataset.id, el.dataset.n); dpTab('sec'); },
  };
})();
