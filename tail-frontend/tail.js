// 🎯 尾盤追蹤分頁（dashboard 內嵌）。資料：/api/tail/*
// B91（2026-11-03）：13:15 清單；日線低不破低、高過高才「計入」，不合格的收在「不計入」；每個進場日標 13:15 大盤盤面＋研究判斷；🔬 大盤盤勢研究卡
'use strict';

let _tailRows = [];
let _tailLoaded = 0;
let _tailStop = 8;
let _tailRes = {};
let _tailNgAll = false;
const _tailSort = { watch: { col: 'entry_date', dir: -1 }, stop: { col: 'stop_date', dir: -1 } };
const _tE = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const _tN = (v, dp = 2) => v == null ? '—' : Number(v).toLocaleString('zh-TW', { maximumFractionDigits: dp, minimumFractionDigits: dp });
const _tP = v => v == null ? '—' : `<span style="color:${v > 0 ? 'var(--red)' : v < 0 ? 'var(--green)' : 'var(--muted)'}">${v > 0 ? '+' : ''}${Number(v).toFixed(2)}%</span>`;
const _tD = d => d ? String(d).slice(5).replace('-', '/') : '—';
const _tPct = v => v == null ? '—' : Math.round(v * 100) + '%';
const _tMean = v => v == null ? '—' : _tP(v * 100);
// 計入＝13:15 日線結構合格（還沒算的先算計入、標「計算中」）
const _tailIn = r => r.struct_ok !== 0;
const _TAIL_MK = { good: ['✅', 'var(--red)'], bad: ['⚠', 'var(--orange)'], neutral: ['—', 'var(--muted)'], nodata: ['缺', 'var(--muted)'] };
const _tailPassed = () => (_tailRes.rules || []).filter(r => r.pass);

function tailOnShow() {
  if (typeof _guideRemember === 'function') _guideRemember('tail-guide');
  if (Date.now() - _tailLoaded > 60 * 1000) tailLoad();
}

// 🔥 盤中掛單（PLAN-B146，用戶 12/3 群組的「尾盤偷吃」）：四個條件＋1 分 K MACD；還沒回測 △
// 用戶「我想要看即時的」：盤中每 6 秒更新；可以自己加股票；表格全部列（全部／我加的／接近的）
let _tapeTimer = null, _tapeView = 'near', _tapeLast = null;
// 用戶 12/3：「我想看 1:2 以上的再顯示」＝內盤:外盤 ≥ 1:2（外盤 ≥ 2/3，做多）或 ≥ 2:1（外盤 ≤ 1/3，做空）；自己加的一律顯示
// B159 用戶 12/4：「我主要要找外盤比內盤多的，排上面的要是外盤多的」→ 1:2 以上只列外盤多（外盤 ≥ 2/3），外盤比例高的排上面
const _tape12 = x => x.mine || (x.ok_ratio !== false && x.ratio != null && x.ratio >= 0.65);   // B288 跟通知同一個門檻（原本 2/3）   // B150：分得出內外盤的量不夠＝不算
const _tapeRank = x => x.ok_ratio !== false && x.ratio != null ? x.ratio : -1;                  // 分不出內外盤的排最後
// B167 用戶 12/9「讓我可以按照條件排序，條件多達成跟外盤比較高的排在前面」：表頭可以點來排序（再點一次反過來）；
// 預設＝條件（偏多中幾個）多的在前，一樣多再比外盤比例，再比 MACD（金叉＞準備金叉＞多＞…）
const _TAPE_MRANK = { golden: 5, pre_golden: 4, up: 3, pre_dead: 2, down: 1, dead: 0 };
let _tapeKey = (() => { try { return localStorage.getItem('tape_sort') || 'cond'; } catch (e) { return 'cond'; } })(), _tapeDir = -1;
const _tapeVal = {
  cond: x => (x.n_long || 0) * 10 + Math.max(0, _tapeRank(x)),
  ratio: x => _tapeRank(x),
  chg: x => x.chg == null ? -1e9 : x.chg,
  big: x => x.big_net == null ? -1e12 : x.big_net,
  book: x => (x.bid5 || 0) + (x.ask5 || 0) ? x.bid5 / (x.bid5 + x.ask5) : -1,   // B169 五檔委買佔比
  vol: x => x.vol == null ? -1 : x.vol,   // B207
  buy: x => x.buy == null ? -1 : x.buy,
  m1: x => (x.m_buy || 0) - (x.m_sell || 0),
  macd: x => (_TAPE_MRANK[x.macd] ?? -1) * 10 + Math.max(0, _tapeRank(x)),
};
const _tapeSort = rows => { const f = _tapeVal[_tapeKey] || _tapeVal.cond;
  return [...rows].sort((a, b) => _tapeDir * (f(a) - f(b)) || (_tapeRank(b) - _tapeRank(a))); };
function tapeSortBy(k) {
  if (_tapeKey === k) _tapeDir = -_tapeDir; else { _tapeKey = k; _tapeDir = -1; }
  try { localStorage.setItem('tape_sort', k); } catch (e) { /* 不存也沒關係 */ }
  _tapeDraw();
}
const _TAPE_MACD = { golden: '金叉', pre_golden: '準備金叉', dead: '死叉', pre_dead: '準備死叉', up: '多', down: '空' };
const _tapeOpen = () => { const tw = new Date(Date.now() + 8 * 3600 * 1000), hm = tw.getUTCHours() * 100 + tw.getUTCMinutes(), wd = tw.getUTCDay();
  return wd >= 1 && wd <= 5 && hm >= 900 && hm <= 1340; };
// B147：獨立一頁（上面選單「🔥 盤中掛單」，在策略篩選後面）；收盤後／隔天開盤前顯示最後一盤
const _tapeMD = d => d ? `${String(d).slice(4, 6)}/${String(d).slice(6, 8)}` : '';
const _tapeToday = () => new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10).replace(/-/g, '');
async function tapeLoad() {
  clearTimeout(_tapeTimer);
  const el = document.getElementById('tape-card');
  if (el && !document.getElementById('tape-body')) el.innerHTML = _tapeShell();
  preLoad();                                                      // B152：盤前試撮區塊（不等它，各自載入）
  try { _tapeLast = await api('GET', '/api/tape/status'); _tapeDraw(); }
  catch (e) { const b = document.getElementById('tape-body'); if (b) b.innerHTML = `<div class="muted">讀不到（${_tE(e.message || e)}）</div>`; }
  const tab = document.getElementById('tab-tape');
  if (_tapeOpen() && tab && tab.classList.contains('active')) _tapeTimer = setTimeout(tapeLoad, 6000);   // 只有這一頁開著、盤中才每 6 秒更新
}
// 🌅 盤前試撮（B152，用戶 12/4 群組）：08:30～09:00 強勢股的試撮走勢；低開急拉／壓綠翻平；開盤後看外盤是否 1:3。還沒回測 △
let _preTimer = null, _preAll = false, _preLast = null;
async function preLoad() {
  clearTimeout(_preTimer);
  try { _preLast = await api('GET', '/api/preopen/status'); _preDraw(); }
  catch (e) { const b = document.getElementById('pre-box'); if (b) b.innerHTML = `<div class="muted" style="font-size:.84rem">🌅 盤前試撮讀不到（${_tE(e.message || e)}）</div>`; }
  const on = ['tab-tape', 'tab-preopen'].some(id => { const t = document.getElementById(id); return t && t.classList.contains('active'); });
  if (_preLast && _preLast.live && on) _preTimer = setTimeout(preLoad, 10000);   // 08:30～09:02 每 10 秒更新，其他時間載一次
}
function preAll() { _preAll = !_preAll; _preDraw(); }
function _preSvg(x) {
  const W = 120, H = 28, t0 = 30600, span = 1800, y = x.y, p = x.path || [];
  if (!y || p.length < 2) return '<span class="muted">—</span>';
  const vs = p.map(a => a[1]).concat([y]), lo = Math.min(...vs), hi = Math.max(...vs), rg = (hi - lo) || y * 0.01;
  const X = t => Math.max(0, Math.min(W, (t - t0) / span * W)), Y = v => 2 + (hi - v) / rg * (H - 4);
  let seg = '';
  for (let i = 1; i < p.length; i++) {
    const m = (p[i][1] + p[i - 1][1]) / 2;
    seg += `<line x1="${X(p[i - 1][0]).toFixed(1)}" y1="${Y(p[i - 1][1]).toFixed(1)}" x2="${X(p[i][0]).toFixed(1)}" y2="${Y(p[i][1]).toFixed(1)}" stroke="${m < y ? 'var(--green)' : 'var(--red)'}" stroke-width="1.5"/>`;
  }
  return `<svg class="pre-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" style="vertical-align:middle;background:var(--hover)"><line x1="${W * 2 / 3}" y1="0" x2="${W * 2 / 3}" y2="${H}" stroke-opacity=".35" style="stroke:var(--muted)"/><line x1="0" y1="${Y(y).toFixed(1)}" x2="${W}" y2="${Y(y).toFixed(1)}" stroke-dasharray="3 2" style="stroke:var(--muted)"/>${seg}</svg>`;
}
function _preDraw() {
  _tapePreDraw();                                                  // B204 盤中掛單 ② 盤前標到的
  const box = document.getElementById('pre-box'), r = _preLast;
  if (!box || !r) return;
  const pct = (v, y) => v == null || !y ? '—' : _tP((v / y - 1) * 100);
  const lab = { limit_flip: ['⭐', '跌停翻平', 'var(--orange)'], surge: ['🚀', '低開急拉', 'var(--red)'], green_flip: ['🔥', '壓綠翻平', 'var(--orange)'] };
  const all = r.rows || [], rows = _preAll ? all : all.filter(x => (x.flags || []).length);
  const nm = x => `<a style="cursor:pointer;color:var(--accent);font-weight:700" onclick="openChartExternal('${_tE(x.sid)}', '${_tE(x.name)}', [], '盤前試撮')">${_tE(x.sid)}</a> <span class="tp-nm">${_tE(x.name)}</span>`;
  const flagH = x => (x.flags || []).map(f => lab[f] ? `<span style="color:${lab[f][2]};white-space:nowrap">${lab[f][0]}<span class="pre-ft"> ${lab[f][1]}</span></span>` : (r.live ? '<span style="color:var(--orange);white-space:nowrap">⏳<span class="pre-ft"> 壓低中</span></span>' : '<span class="muted" style="white-space:nowrap" title="壓低沒拉起">…<span class="pre-ft">壓低沒拉起</span></span>')).join('<br>');
  const nowH = x => { const v = x.close ?? x.px ?? x.last, t = x.tape;
    return pct(v, x.y) + (t && t.ratio != null ? `<br><span style="font-size:.72rem;color:var(--muted)" title="開盤後外盤 ${t.buy.toLocaleString()} 張／內盤 ${t.sell.toLocaleString()} 張${t.ok_ratio ? '' : '（分得出的量不夠，比例僅供參考）'}">外盤 ${Math.round(t.ratio * 100)}%</span>` : '')
      + (t && t.good ? '<br><span style="font-size:.72rem;color:var(--green);white-space:nowrap" title="開盤後外盤 ≥ 75%（內:外 ≈ 1:3），△ 還沒回測">＋1:3 ✅</span>' : ''); };
  const head = !r.day ? '' : `${r.live ? '<b style="color:var(--red)">● 盤前</b>' : `<b style="color:var(--text)">📼 ${_tapeMD(r.day)} 盤前</b>`}　錄到 ${_tE(r.checked || '—')}　·　盯 ${r.n_watch} 檔　·　標到 <b style="color:var(--text)">${all.filter(x => (x.flags || []).some(f => lab[f])).length}</b> 檔`
    + (r.error ? `　<span style="color:var(--orange)">⚠ ${_tE(r.error)}</span>` : '');
  const tbl = rows.length ? `<div class="tbl-wrap" style="margin-top:6px;max-height:420px;overflow:auto"><table class="lk-tbl" style="font-size:.84rem"><thead><tr><th title="＋＝加入觀察清單（已在清單＝✓）">股票</th><th class="pre-why">為什麼盯</th><th title="虛線＝昨收；淡直線＝08:50；線在昨收下面是綠、上面是紅">試撮走勢 08:30→09:00</th><th class="num pre-xs" title="08:30～08:50 試撮最低比昨收跌幾 %">試撮最低</th><th class="num pre-xs" title="從試撮最低拉回幾 %（到 08:59 最後一筆）">拉回</th><th class="pre-xs" title="試撮價回到昨收（平盤）以上的時間">回到平盤</th><th class="num pre-xs" title="9 點真正開盤比昨收">開盤</th><th class="num" title="現在漲跌（收盤後＝收盤）；下面一行＝開盤後外盤（主動買）佔幾成">現在／收盤</th><th>標記</th></tr></thead><tbody>
    ${rows.map(x => `<tr><td style="white-space:nowrap">${typeof wlRowBtn === 'function' ? wlRowBtn(x.sid, `preAddWl('${_tE(x.sid)}')`) + ' ' : ''}${nm(x)}</td><td class="pre-why muted" style="font-size:.74rem">${_tE(x.why)}</td><td>${_preSvg(x)}</td><td class="num pre-xs">${x.low_pct == null ? '—' : _tP(x.low_pct * 100)}</td><td class="num pre-xs">${x.rise == null ? '—' : _tP(x.rise * 100)}</td><td class="pre-xs">${_tE((x.flip || '').slice(0, 8) || '—')}</td><td class="num pre-xs">${pct(x.open, x.y)}</td><td class="num">${nowH(x)}</td><td>${flagH(x)}</td></tr>`).join('')}</tbody></table></div>`
    : `<div class="muted" style="font-size:.84rem;margin-top:8px">${!r.day ? '交易日 08:30 起錄' : all.length ? '今天盤前沒有符合的（按「全部」看每一檔）' : '今天盤前沒有符合的'}</div>`;
  box.innerHTML = `<div>
    <div class="tp-explain">還沒開盤前（08:30～09:00），證交所每幾秒揭示一個「如果現在開盤會成交在哪」的<b>試撮價</b>。
      這裡找試撮時被壓很低、越接近開盤越快拉回來的股票：<b>⭐ 跌停翻平</b>（壓在跌停、08:50 後翻到平盤以上）、<b>🚀 低開急拉</b>（最低跌 3% 以上、08:50 後拉回 3% 以上）、<b>🔥 壓綠翻平</b>（大部分時間在平盤下面、08:50 後翻上來）。
      開盤後再看外盤（主動買）有沒有佔 75% 以上（內:外＝1:3）。</div>
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:8px"><span class="muted" style="font-size:.82rem">${head}</span>
      <button class="btn sm${_preAll ? '' : ' ghost'}" style="margin-left:auto" onclick="preAll()">${_preAll ? '只看標到的' : '全部'}</button></div>
    ${tbl}
    <div style="font-size:.78rem;margin-top:6px;color:var(--orange)">${_PRE_BT}</div>
    <details class="guide" style="margin-top:6px"><summary>📖 怎麼看</summary><div class="guide-body"><ul>
      <li>盤前（08:30～09:00）證交所每 5 秒揭示一次「如果現在開盤會成交在哪」的試撮價，我們每 10 秒記一次。盯：最近 3 天漲停或 5 天漲 15% 以上的強勢股（最多 300 檔）＋成交值前 100 ＋你自己加的。</li>
      <li><b>走勢圖</b>：虛線＝昨收；淡直線＝08:50；線在昨收下面是綠、上面是紅。</li>
      <li><b>🚀 低開急拉</b>：08:30～08:50 最低試撮價比昨收低 3% 以上，之後（08:59 前最後一筆）從最低拉回 3% 以上，而且拉升的 6 成以上發生在 08:50 以後。群組說法：本來壓很低、越靠近開盤越快拉起來，常是大行情。</li>
      <li><b>⭐ 跌停翻平</b>：08:30～08:50 有 7 成時間壓在跌停，08:50 後翻到昨收以上；<b>🔥 壓綠翻平</b>：7 成時間壓在昨收以下，08:50 後翻到昨收以上。<b>⏳ 壓低中</b>：目前最低已 −3% 以下、現價還在 −1% 以下。</li>
      <li><b>＋1:3 ✅</b>：開盤後外盤 ≥ 75%（內:外 ≈ 1:3）。被標到的股票會自動加進下面的盤中掛單一起盯，外盤比例每 6 秒更新（有「🌅」小標）。</li>
      <li>MIS 盤前哪個欄位是試撮價還在校正，標示若看起來怪怪的先別信。全部都是 △：規則沒回測，只當參考。</li>
    </ul></div></details></div>`;
}
function tapeView(v) { _tapeView = v; document.querySelectorAll('.tape-v').forEach(b => b.classList.toggle('ghost', b.dataset.v !== v)); _tapeDraw(); }
async function tapeAdd() {
  const inp = document.getElementById('tape-add'), sid = (inp.value || '').trim();
  if (!sid) return;
  const r = await api('POST', '/api/tape/watch', { sid });
  document.getElementById('tape-msg').textContent = r.ok ? `已加 ${r.sid} ${r.name}（盤中馬上開始錄，6 秒後有數字）` : r.msg;
  if (r.ok) { inp.value = ''; tapeView('mine'); tapeLoad(); }
}
async function tapeDel(sid) { await api('DELETE', `/api/tape/watch/${sid}`); tapeLoad(); }
// B204 用戶 12/18「用大盤解析的方式去做」：① 現在狀態 ② 盤前標到的 ③ 盤中訊號 ④ 怎麼做；全部明細收在最下面
// 回測結果（research/b204，資料只有正式站自己錄的 2～3 週，樣本很少，一律 △）：跑完回測後更新這兩行
const _TAPE_BT = '△ 初步回測（12/4～12/18，11 天、13 個訊號，research/b204）：訊號價 → 收盤平均 −4.5%，同一天隨便挑 −1.7%，分不出來；樣本太少，錄滿 4 週再測。';
const _PRE_BT = '△ 初步回測（12/7～12/18，10 天，research/b209 REPORT-pre）：三種標記不管開盤進、09:30 進、看外盤再進、抱 1／2／3／5 天，都跟同一天沒被標到的股票差不多，分不出哪種比較好；🚀 低開急拉 09:30 進、抱到隔天收盤最好（+3.5%，對照 +2.5%）但還不顯著。錄滿 4 週再測。';
function _tapeShell() {
  const b = (v, t) => `<button class="btn sm tape-v${_tapeView === v ? '' : ' ghost'}" data-v="${v}" onclick="tapeView('${v}')">${t}</button>`;
  return `<div class="tp-grid">
    <div class="tp-c tp-now"><div class="tp-k">① 現在狀態</div><div id="tape-head"></div></div>
    <div class="tp-c tp-pre"><div class="tp-k">② 盤前標到的 <small>08:30～09:00 試撮・△</small><a class="tp-go" onclick="switchTab('preopen')">看試撮走勢 →</a></div><div id="tp-pre"><div class="muted">讀取中…</div></div></div>
    <div class="tp-c tp-sig"><div class="tp-k">③ 盤中訊號 <small>四個條件都成立＋MACD 金叉・△</small></div><div id="tape-sigs"></div></div>
    <div class="tp-c tp-plan"><div class="tp-k">④ 怎麼做 <small>△ 只當參考</small></div><div id="tp-plan"></div></div>
  </div>
  <details class="tp-more" id="tp-more"><summary id="tp-more-sum">📋 全部明細</summary>
    <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-top:10px">${b('near', '外盤 1:2 以上')}${b('promo', '⬆ 升級的')}${b('mine', '我加的')}${b('all', '全部')}
      <span style="margin-left:auto;display:flex;gap:6px;align-items:center">
        <input id="tape-add" placeholder="加代號" style="width:80px;font-size:16px;background:var(--line);color:var(--text);border:1px solid var(--line);border-radius:4px;padding:3px 6px" onkeydown="if(event.key==='Enter')tapeAdd()">
        <button class="btn sm ghost" onclick="tapeAdd()">＋ 盯</button></span></div>
    <div id="tape-msg" class="muted" style="font-size:.78rem"></div><div id="tape-body"></div></details>
  <details class="guide" style="margin-top:8px"><summary>📖 四個條件怎麼算</summary><div class="guide-body"><ul>
    <li><b>尾盤偷吃</b>＝有人整天悄悄在買：主動買的量很多、大單一路買，價格卻被壓在小區間裡，可能尾盤被拉上去。做空反過來。</li>
    <li><b>① 外盤 ≥ 65%</b>：今天累計的外盤（成交在賣價＝主動買）佔 65% 以上；做空反過來 ≤ 25%，只在這頁記錄、不通知。</li>
    <li><b>② 大戶買賣力持續增量</b>：單筆成交 ≥ 300 萬算大單，大單淨買（外盤大單 − 內盤大單）現在 > 15 分鐘前 > 30 分鐘前。</li>
    <li><b>③ 買賣超持續買</b>：最近三個 10 分鐘，每一個都是外盤量 > 內盤量。</li>
    <li><b>④ 價格壓著</b>：最近 30 分鐘最高、最低只差 1.5% 以內，還沒漲停。</li>
    <li><b>訊號</b>：四個都成立，再加 1 分 K MACD 金叉或準備金叉 → 列在 ③、Telegram 通知（同一檔同一方向一天一次）。09:30～13:10 每分鐘判一次。</li>
    <li><b>盯哪些</b>：第一層＝前一天成交金額前 100 檔＋盤前標到的＋第二層升上來的＋你加的，每 6 秒；第二層＝第 101～600 名，每分鐘一次，只看「最近 30 分鐘高低差 ≤ 1.5%」＋「最近 10 分鐘量 ≥ 前面平均 3 倍、至少 200 張」，符合就升到第一層（09:40～12:40、一天最多 30 檔）。</li>
    <li>資料：永豐 API（主要）、證交所即時報價（備用）；外盤／內盤用「成交價碰到賣價或買價」推；元大 App 的「大戶買賣力」拿不到，用大單近似。</li>
  </ul></div></details>`;
}
function _tapeDraw() {
  const body = document.getElementById('tape-body'), r = _tapeLast;
  if (!body || !r) return;
  const h = _tapeHtml(r);
  document.getElementById('tape-head').innerHTML = h.head;
  document.getElementById('tape-sigs').innerHTML = h.sigs;
  const pl = document.getElementById('tp-plan'); if (pl) pl.innerHTML = h.plan;
  const ms = document.getElementById('tp-more-sum'); if (ms) ms.textContent = h.more;
  body.innerHTML = h.tbl;
  _tapePreDraw();
}
// B209 用戶 12/18「盤中這個，要把現價跟成交量、漲幅加進去」：②③ 的清單多一欄「現價／漲幅／成交量」
function _tpPx(price, chg, vol) {
  const up = (chg || 0) > 0 ? 'u' : (chg || 0) < 0 ? 'd' : '';
  return `<span class="tp-nowpx"><b class="${up}">${price == null ? '—' : _tN(price)}</b> ${chg == null ? '' : _tP(chg * 100)}<small>${vol == null ? '' : `量 ${Math.round(vol).toLocaleString()} 張`}</small></span>`;
}
// ② 盤前標到的：只留「股票｜標記｜開盤後外盤｜現在」，試撮小圖在 🌅 盤前試撮那頁
function _tapePreDraw() {
  const el = document.getElementById('tp-pre'), r = _preLast;
  if (!el || !r) return;
  const lab = { limit_flip: ['⭐', '跌停翻平'], surge: ['🚀', '低開急拉'], green_flip: ['🔥', '壓綠翻平'] };
  const hit = (r.rows || []).filter(x => (x.flags || []).some(f => lab[f]));
  if (!r.day) { el.innerHTML = '<div class="muted">交易日 08:30 起錄</div>'; return; }
  const day = r.live ? '今天盤前' : `${_tapeMD(r.day)} 盤前`;
  if (!hit.length) { el.innerHTML = `<div class="muted">${day}盯 ${r.n_watch} 檔，沒有標到的</div>`; return; }
  const tp = {}; ((_tapeLast && _tapeLast.day === r.day && _tapeLast.rows) || []).forEach(x => { tp[x.sid] = x; });   // 盤中掛單有盯到的：現價、成交量用它的
  el.innerHTML = `<div class="tp-sub">${day}盯 ${r.n_watch} 檔、標到 <b>${hit.length}</b> 檔</div>
    <div class="tp-list"><div class="tp-li tp-li4 tp-lh"><span>股票</span><span>標記</span><span class="tp-r">現價／漲幅・量</span><span class="tp-r">開盤後外盤</span></div>${hit.slice(0, 8).map(x => { const t = x.tape, q = tp[x.sid] || {};
      const now = q.price ?? x.close ?? x.px ?? x.last, chg = q.chg ?? (now != null && x.y ? now / x.y - 1 : null);
      return `<div class="tp-li tp-li4"><span><a class="tp-a" onclick="openChartExternal('${_tE(x.sid)}', '${_tE(x.name)}', [], '盤前試撮')">${_tE(x.sid)}</a> ${_tE(x.name)}</span>
        <span class="tp-tag">${(x.flags || []).filter(f => lab[f]).map(f => lab[f][0] + ' ' + lab[f][1]).join('、')}</span>
        <span class="tp-r">${_tpPx(now, chg, q.vol)}</span>
        <span class="tp-r">${t && t.ratio != null ? `外盤 ${Math.round(t.ratio * 100)}%${t.good ? ' ✅' : ''}` : '—'}</span></div>`; }).join('')}</div>
    ${hit.length > 8 ? `<div class="muted" style="font-size:.78rem">還有 ${hit.length - 8} 檔，按右上「看試撮走勢」</div>` : ''}`;
}
function _tapePerf(r, live) {                                     // B150：抓得太慢／沒有成交價太多 → 提醒數字不準
  const p = r.perf;
  if (!live || !p) return '';
  const w = [];
  if (p.avg_sec > 6) w.push(`每輪平均 ${p.avg_sec} 秒（應該 6 秒內）`);
  if (!w.length) return '';
  const tip = `沒有成交價的快照 ${p.no_px_pct == null ? '—' : Math.round(p.no_px_pct * 100) + '%'}（改用五檔變化推）；每輪：抓 ${p.last ? p.last.fetch : '—'} 秒、第二層 ${p.last ? p.last.wide : '—'} 秒、判條件 ${p.last ? p.last.eval : '—'} 秒；排隊等 MIS 平均 ${p.avg_lock_wait ?? '—'} 秒、一次請求平均 ${p.avg_req ?? '—'} 秒；MIS 錯 ${p.err} 次、重連 ${p.rebuild} 次、cookie 失敗 ${p.cookie_fail} 次${p.last_err ? '；最後錯誤 ' + p.last_err : ''}`;
  return `　<span style="color:var(--orange);cursor:pointer" title="${_tE(tip)}" onclick="toast(this.title)">⚠ ${_tE(w.join('、'))}：抓太慢，內外盤比例會不準</span>`;
}
function _tapeHtml(r) {
  const today = !!r.day;                                             // 有錄過就顯示（今天或最後一盤）
  const live = !r.replay && r.day === _tapeToday() && _tapeOpen();
  const pc = v => v == null ? '—' : Math.round(v * 100) + '%';
  const nm = x => `<a style="cursor:pointer;color:var(--accent);font-weight:700" onclick="openChartExternal('${_tE(x.sid)}', '${_tE(x.name)}', [], '盤中掛單')">${_tE(x.sid)}</a> <span class="tp-nm">${_tE(x.name)}</span>`;
  const all = today ? r.rows || [] : [];
  const rows = _tapeSort(_tapeView === 'mine' ? all.filter(x => x.mine) : _tapeView === 'promo' ? all.filter(x => x.promo) : _tapeView === 'near' ? all.filter(_tape12) : all);
  const sigs = today ? r.sigs || [] : [];
  const thin = x => `<span style="color:var(--muted);font-size:.76rem;cursor:pointer" title="分得出外盤／內盤的只有 ${((x.buy || 0) + (x.sell || 0)).toLocaleString()} 張、佔總量 ${pc(x.cov)}（至少 200 張、5 成才算比例）" onclick="toast(this.title)">資料不足</span>`;
  const bar = x => x.ratio == null ? '—' : x.ok_ratio === false ? thin(x) : `<span class="tp-bar" style="display:inline-block;width:46px;height:7px;background:var(--green);border-radius:2px;vertical-align:middle;position:relative"><span style="position:absolute;right:0;top:0;bottom:0;width:${Math.round(x.ratio * 100)}%;background:var(--red);border-radius:2px"></span></span> ${pc(x.ratio)}`;
  const book = x => !(x.bid5 || x.ask5) ? '—' : `<span style="color:var(--red)">${(x.bid5 || 0).toLocaleString()}</span><span style="color:var(--muted)">:</span><span style="color:var(--green)">${(x.ask5 || 0).toLocaleString()}</span>`
    + (x.book_lv === 1 ? '<span title="永豐的快照只有最佳一檔（一分鐘更新），不是五檔加總" style="color:var(--muted);font-size:.75em"> 一檔</span>' : '');   // B189
  const dots = x => { const L = x.n_long >= x.n_short, c = L ? x.long : x.short, col = L ? 'var(--red)' : 'var(--green)';
    return `<span title="${L ? '多' : '空'}：① ${L ? '外盤 65%' : '內盤 75%'} ${c.c1 ? '✓' : '✗'}　② 大單增 ${c.c2 ? '✓' : '✗'}　③ 持續 ${c.c3 ? '✓' : '✗'}　④ 壓著 ${c.c4 ? '✓' : '✗'}（30 分高低差 ${x.rng == null ? '—' : (x.rng * 100).toFixed(1) + '%'}）" style="letter-spacing:1px;color:${col}">${['c1', 'c2', 'c3', 'c4'].map(k => c[k] ? '●' : '<span style="color:var(--line)">●</span>').join('')}</span>`; };
  const sth = (k, lab, cls, tip) => `<th${cls ? ` class="${cls}"` : ''} style="cursor:pointer;white-space:nowrap;${_tapeKey === k ? 'color:var(--accent)' : ''}" title="${_tE(tip || '點一下排序，再點一次反過來')}" onclick="tapeSortBy('${k}')">${lab}${_tapeKey === k ? (_tapeDir < 0 ? ' ▼' : ' ▲') : ''}</th>`;
  const near = all.filter(_tape12).length, c3 = all.filter(x => Math.max(x.n_long || 0, x.n_short || 0) === 3).length;
  const tile = (k, v, m) => `<div class="tp-t"><div class="k">${k}</div><div class="v">${v}</div>${m ? `<div class="m">${m}</div>` : ''}</div>`;
  const head = !today ? '<div class="muted">還沒有錄過任何一盤：交易日 09:00 起每 6 秒錄，收盤後這裡會留著那一盤。</div>'
    : `<div class="tp-big">${live ? `<b style="color:var(--red)">● 盤中</b> ${_tE(r.checked)}` : `📼 最後一盤 ${_tapeMD(r.day)}`}<small>${live ? '每 6 秒更新' : `錄到 ${_tE(r.checked)}${r.closed ? '、價格＝收盤價' : ''}`}</small></div>
      <div class="tp-tiles">${tile('第一層', `${r.n_watch} 檔`, '每 6 秒')}${tile('第二層', r.n_wide ? `${r.n_wide} 檔` : '—', r.n_wide ? '每 1 分鐘' : '')}${tile('升上來', `${r.n_promo || 0} 檔`, '量突然放大')}
        ${tile('外盤 1:2 以上', `${near} 檔`, '外盤 ≥ 2/3')}${tile('差一點', `${c3} 檔`, '四個條件中 3 個')}${tile('訊號', `${sigs.length} 個`, '')}</div>`
      + _tapePerf(r, live) + (r.error ? `<div style="color:var(--orange);font-size:.82rem">⚠ ${_tE(r.error)}</div>` : '');
  const bySid = {}; all.forEach(x => { bySid[x.sid] = x; });
  const lots = v => v == null ? '—' : Math.round(v).toLocaleString();
  // B207 用戶 12/18「要把內外盤（張數）列出來、顯示 20 檔」
  const io = x => `<span class="tp-io"><b class="u">${lots(x.buy)}</b><i>／</i><b class="d">${lots(x.sell)}</b></span>`;
  const sigSet = new Set(sigs.map(sg => sg.sid));
  const almost = all.filter(x => !x.sig_long && !x.sig_short && !sigSet.has(x.sid) && Math.max(x.n_long || 0, x.n_short || 0) >= 3)
    .sort((a, b) => Math.max(b.n_long, b.n_short) - Math.max(a.n_long, a.n_short) || _tapeRank(b) - _tapeRank(a)).slice(0, 20);
  const ioHead = '<div class="tp-li tp-li4 tp-lh"><span>股票</span><span>訊號／條件</span><span class="tp-r">現價／漲幅・量</span><span class="tp-r">外盤／內盤（張）</span></div>';
  const sigT = (sigs.length ? `<div class="tp-list">${ioHead}${sigs.map(sg => { const x = bySid[sg.sid] || {}, now = sg.close ?? x.price, ret = sg.ret ?? (now && sg.price ? now / sg.price - 1 : null);
      return `<div class="tp-li tp-li4"><span>${_tE(sg.time)}　${nm(sg)}</span><span class="tp-tag">${sg.side > 0 ? '🔥 多' : '🧊 空'}　訊號價 ${_tN(sg.price)}　到${sg.close != null ? '收盤' : '現在'} ${ret == null ? '—' : _tP(ret * 100 * sg.side)}</span>
        <span class="tp-r">${_tpPx(now, x.chg, x.vol)}</span><span class="tp-r">${x.sid ? io(x) : '—'}${x.ratio != null && x.ok_ratio !== false ? `<small> 外 ${pc(x.ratio)}</small>` : ''}</span></div>`; }).join('')}</div>`
      : `<div class="muted">${!today ? '' : live ? '今天還沒有（09:30～13:10 每分鐘判一次）' : '這一盤沒有訊號'}</div>`)
    + (almost.length ? `<div class="tp-sub" style="margin-top:10px">差一點（四個條件中 3 個，最多 20 檔）：</div><div class="tp-list">${ioHead}${almost.map(x => { const L = x.n_long >= x.n_short;
        return `<div class="tp-li tp-li4"><span>${nm(x)}</span><span class="tp-tag">${L ? '偏多' : '偏空'} ${dots(x)}</span><span class="tp-r">${_tpPx(x.price, x.chg, x.vol)}</span><span class="tp-r">${io(x)}${x.ratio != null && x.ok_ratio !== false ? `<small> 外 ${pc(x.ratio)}</small>` : ''}</span></div>`; }).join('')}</div>` : '');
  const hs = r.hist || {}, hl = hs.long || {}, hsh = hs.short || {};
  const hrow = (t, o) => o && o.n ? `${t} ${o.n} 次、賺錢 ${pc(o.win)}、平均 ${_tP(o.mean * 100)}` : `${t} 還沒有`;
  const prow = (k, cls, t) => `<div class="tp-row"><span class="tp-rk ${cls}">${k}</span><span>${t}</span></div>`;
  const plan = prow('進場', 'st', '③ 出訊號（外盤 65% 以上、大單一路買、10 分鐘都是外盤多、30 分鐘壓在 1.5% 內＋MACD 金叉）→ 訊號價附近進')
    + prow('出場', 'up', '尾盤偷吃賭的是收盤前被拉：13:25 前出（收盤集合競價前）')
    + prow('停損', 'dn', '群組沒有說、規則還沒定（回測只算訊號價 → 收盤，沒有停損）')
    + prow('不做', 'no', '標「資料不足」的（分得出內外盤的量不到 200 張或 5 成）不判')
    + `<div class="tp-risk">${_tE(_TAPE_BT)}<br>累積紀錄（訊號價 → 當天收盤、扣 0.02%，${hs.days || 0} 天）：${hrow('多', hl)}；${hrow('空', hsh)}</div>`;
  const more = `📋 全部明細（第一層 ${r.n_watch || 0} 檔${r.n_wide ? `、第二層 ${r.n_wide} 檔` : ''}）`;
  // B207 用戶 12/18「看得出內外盤掛單數量跟即時的成交、排版清楚一點」：欄位分三組（成交｜內外盤｜掛單）
  const px = v => v == null ? '—' : _tN(v);
  const tbl = rows.length ? `<div class="tbl-wrap tp-tw"><table class="lk-tbl tp-tbl"><thead>
    <tr class="tp-gh"><th></th><th colspan="2">成交</th><th colspan="3" class="tp-g">主動買賣（外盤＝主動買、內盤＝主動賣）</th><th colspan="2" class="tp-g tp-xs">掛單</th><th colspan="3" class="tp-g">判斷</th></tr>
    <tr><th>股票</th>${sth('chg', '現價／漲跌', 'num')}${sth('vol', '總量／最新一筆', 'num tp-xs', '今天累積成交張數；下面一行＝最新一筆成交幾張')}
      ${sth('buy', '外盤／內盤 張', 'num tp-g', '今天累積：主動買進（外盤）張數／主動賣出（內盤）張數')}${sth('ratio', '外盤佔', '', '外盤 ÷（外盤＋內盤）；紅色長度＝外盤')}${sth('m1', '最近 1 分', 'num tp-xs', '最近一分鐘 外盤／內盤 張數')}
      ${sth('book', '委買／委賣 張', 'num tp-g tp-xs', '五檔委買總張數／委賣總張數（跟券商 App 五檔下面的（買）（賣）同一個）；下面一行＝最佳買價／賣價')}<th class="num tp-xs" title="最佳一檔：委買張數／委賣張數">一檔</th>
      ${sth('big', '大單淨買', 'num tp-g')}${sth('cond', '條件', '', '①～④ 四個條件，亮幾顆＝中幾個；紅＝偏多、綠＝偏空。點一下：偏多條件多的排前面（一樣多比外盤比例）')}${sth('macd', 'MACD')}</tr></thead><tbody>
    ${rows.map(x => { const sg = x.sig_long || x.sig_short, up = (x.chg || 0) > 0 ? 'u' : (x.chg || 0) < 0 ? 'd' : '';
      return `<tr${sg ? ' class="tp-sig"' : ''}><td class="tp-name">${nm(x)}${x.promo ? ` <span style="font-size:.72rem;color:var(--orange);cursor:pointer" title="${_tE(x.promo.time)} 從第二層升上來：最近 10 分鐘量是前面平均的 ${x.promo.vx} 倍、30 分鐘高低差 ${(x.promo.rng * 100).toFixed(1)}%" onclick="toast(this.title)">⬆</span>` : ''}${x.pre ? ' <span title="盤前試撮標到的（🌅）：看開盤後外盤是否 1:3" style="font-size:.78rem">🌅</span>' : ''}${x.mine ? ` <a style="cursor:pointer;color:var(--muted)" title="不盯了" onclick="tapeDel('${_tE(x.sid)}')">✕</a>` : ''}</td>
        <td class="num"><b class="${up}">${px(x.price)}</b><small>${x.chg == null ? '' : _tP(x.chg * 100)}</small></td>
        <td class="num tp-xs">${lots(x.vol)}<small>${x.tv == null ? '' : `最新 ${lots(x.tv)} 張`}</small></td>
        <td class="num tp-g">${io(x)}</td><td>${bar(x)}</td>
        <td class="num tp-xs">${x.m_buy == null && x.m_sell == null ? '—' : io({ buy: x.m_buy, sell: x.m_sell })}</td>
        <td class="num tp-g tp-xs">${book(x)}<small>${x.bid == null && x.ask == null ? '' : `${px(x.bid)}／${px(x.ask)}`}</small></td>
        <td class="num tp-xs">${x.bid1v == null && x.ask1v == null ? '—' : io({ buy: x.bid1v, sell: x.ask1v })}</td>
        <td class="num tp-g ${(x.big_net || 0) > 0 ? 'u' : (x.big_net || 0) < 0 ? 'd' : ''}">${x.big_net == null ? '—' : x.big_net.toLocaleString()}</td>
        <td>${dots(x)}</td><td style="white-space:nowrap">${_tE(_TAPE_MACD[x.macd] || '—')}${sg ? ' 🔥' : ''}</td></tr>`; }).join('')}</tbody></table></div>`
    : `<div class="muted" style="font-size:.84rem;margin-top:8px">${_tapeView === 'mine' ? (r.extra && r.extra.length ? `你加的：${r.extra.map(_tE).join('、')}（盤中才有數字）` : '還沒加股票：右上輸入代號按「＋ 盯」') : !today ? '' : _tapeView === 'promo' ? '還沒有從第二層升上來的（09:40～12:40 量突然放大、價格壓著才會升）' : _tapeView === 'near' ? '沒有外盤是內盤 2 倍以上的（只算分得出內外盤的量夠多的；按「全部」看每一檔）' : '沒有資料'}</div>`;
  return { head, sigs: sigT, tbl, plan, more };
}

async function tailLoad(force) {
  const st = document.getElementById('tail-status');
  st.textContent = '更新中…';
  try {
    const r = await api('GET', '/api/tail/list');
    _tailRows = r.rows || [];
    _tailStop = r.stop_pct || 8;
    _tailRes = r.research || {};
    _tailLoaded = Date.now();
    document.getElementById('tail-stop').value = _tailStop;
    document.getElementById('tail-stop-lbl').textContent = _tailStop;
    const days = [...new Set(_tailRows.map(x => x.entry_date))].sort().reverse();
    const sel = document.getElementById('tail-day'), cur = sel.value;
    sel.innerHTML = '<option value="">全部</option>' + days.map(d => `<option value="${d}">${_tD(d)}</option>`).join('');
    if (days.includes(cur)) sel.value = cur;
    const bf = r.backfill && r.backfill.running ? '（舊資料補算中…）' : '';
    st.textContent = `更新 ${new Date().toLocaleTimeString('zh-TW', { hour: '2-digit', minute: '2-digit' })}${bf}`;
    tailRender();
    _tailResearch();
    if (force) toast('已更新報價');
  } catch (e) { st.textContent = '載入失敗：' + e.message; }
}

const _TAIL_COLS = {   // 報酬放第二欄：手機不用往右滑就看得到
  watch: [['股票', 'stock_id'], ['報酬', 'ret_pct'], ['現價', 'price'], ['進場價', 'entry_price'], ['加入日', 'entry_date'], ['天數', 'days'],
          ['最高漲幅', 'max_up_pct'], ['最大回檔', 'max_down_pct'], ['離停損', 'to_stop_pct'], ['MA10', 'ma10_now'], ['備註', 'note'], ['', '']],
  stop: [['股票', 'stock_id'], ['停損報酬', 'stop_ret_pct'], ['現在報酬', 'ret_pct'], ['停損日', 'stop_date'], ['停損價', 'stop_price'],
         ['進場價', 'entry_price'], ['加入日', 'entry_date'], ['現價', 'price'], ['最高漲幅', 'max_up_pct'], ['備註', 'note'], ['', '']],
};

function tailSortBy(zone, col) {
  const s = _tailSort[zone];
  if (s.col === col) s.dir = -s.dir; else { s.col = col; s.dir = ['stock_id', 'note'].includes(col) ? 1 : -1; }
  tailRender();
}

// 股名下的小字：來源・大盤 13:15・結構狀態
function _tailSub(r) {
  const m = r.mkt || {};
  const [ic, col] = _TAIL_MK[m.label] || _TAIL_MK.nodata;
  const chg = m.chg == null ? '' : `${m.chg > 0 ? '+' : ''}${(m.chg * 100).toFixed(1)}%`;
  const mk = m.label === 'nodata' ? '<span title="13:15 大盤抓不到，之後補算">大盤缺</span>'
    : `<span style="color:${col}" title="${_tE(m.desc || '')}${m.src === '補算' ? '（補算）' : ''}">大盤 ${_tE(chg)} ${_tE(m.M2 || '')} ${ic}</span>`;
  let tag = '';
  if (r.struct_ok == null) tag = '・<span title="日線結構還在算">結構計算中</span>';
  else if (r.struct_ok === 1 && r.struct_eod === 0) tag = '・<span style="color:var(--orange)" title="13:15 合格，收盤前低點又跌破前低（研究用收盤算，這種會被算成不合格）">收盤後跌破前低</span>';
  return `<span style="font-size:.72rem;color:var(--muted)">${_tE(String(r.source || '').replace(' 假跌破', ''))}・${mk}${tag}</span>`;
}

function _tailName(r) {
  return `<b class="link" style="color:var(--accent);cursor:pointer" onclick="tailChart('${_tE(r.stock_id)}')">${_tE(r.stock_id)}</b> ${_tE(r.name || '')}<br>${_tailSub(r)}`;
}

function _tailAct(r) {
  return `<span class="tail-act" style="display:inline-flex;gap:3px">
      ${typeof wlRowBtn === 'function' ? wlRowBtn(r.stock_id, `tailAddWl('${_tE(r.stock_id)}')`) : ''}
      <button class="btn sm ghost" title="編輯／移區" onclick="tailEdit(${r.id})">✏️</button>
      <button class="btn sm ghost" title="刪除" onclick="tailDel(${r.id})">🗑</button></span>`;
}

function _tailRow(zone, r) {
  const ma = r.ma10_now == null ? '—'
    : `${_tN(r.ma10_now)}<br><span style="font-size:.72rem;color:${r.above_ma10 ? 'var(--red)' : 'var(--green)'}">${r.above_ma10 ? '站上' : '跌破'}</span>`;
  const px = r.price == null ? '—' : `${_tN(r.price)}<br><span style="font-size:.72rem;color:var(--muted)">${_tD(r.price_date)}</span>`;
  const note = `<span style="white-space:normal;display:inline-block;max-width:160px;text-align:left">${_tE(r.note || '')}</span>`;
  if (zone === 'watch') {
    return `<tr><td class="l">${_tailName(r)}</td><td><b>${_tP(r.ret_pct)}</b></td><td>${px}</td><td>${_tN(r.entry_price)}</td><td>${_tD(r.entry_date)}</td><td>${r.days ?? '—'}</td>
      <td>${_tP(r.max_up_pct)}</td><td>${_tP(r.max_down_pct)}</td>
      <td title="現價離停損線 ${_tN(r.stop_level)} 還有多少">${r.to_stop_pct == null ? '—' : r.to_stop_pct.toFixed(1) + '%'}</td>
      <td>${ma}</td><td class="l">${note}</td><td>${_tailAct(r)}</td></tr>`;
  }
  return `<tr><td class="l">${_tailName(r)}</td><td><b>${_tP(r.stop_ret_pct)}</b></td><td>${_tP(r.ret_pct)}</td><td>${_tD(r.stop_date)}</td><td>${_tN(r.stop_price)}</td>
    <td>${_tN(r.entry_price)}</td><td>${_tD(r.entry_date)}</td><td>${px}</td><td>${_tP(r.max_up_pct)}</td>
    <td class="l">${note}</td><td>${_tailAct(r)}</td></tr>`;
}

function _tailTable(zone, rows) {
  if (!rows.length) return `<div class="muted" style="padding:16px;text-align:center">${zone === 'watch' ? '目前沒有觀察中的股票' : '目前沒有停損的股票'}</div>`;
  const s = _tailSort[zone];
  const v = r => r[s.col];
  rows = [...rows].sort((a, b) => { const x = v(a), y = v(b);
    if (x == null && y == null) return 0; if (x == null || x === '') return 1; if (y == null || y === '') return -1;
    return (typeof x === 'string' ? x.localeCompare(y) : x - y) * s.dir; });
  const head = _TAIL_COLS[zone].map(([lab, key]) => key
    ? `<th onclick="tailSortBy('${zone}','${key}')">${lab}${s.col === key ? (s.dir > 0 ? ' ▲' : ' ▼') : ''}</th>` : '<th></th>').join('');
  return `<div class="tbl-wrap" style="overflow-x:auto"><table class="tail-tbl mc"><thead><tr>${head}</tr></thead>
    <tbody>${rows.map(r => _tailRow(zone, r)).join('')}</tbody></table></div>`;
}

const _tailReal = r => r.zone === 'stop' ? r.stop_ret_pct : r.ret_pct;   // 停損的用停損價算
function _tailStat(rows) {
  const v = rows.map(_tailReal).filter(x => x != null);
  return { n: rows.length, avg: v.length ? v.reduce((a, b) => a + b, 0) / v.length : null, win: v.length ? v.filter(x => x > 0).length / v.length : null };
}

// 盤勢分組：研究有通過的規則 → ✅／⚠／—；沒有 → 大盤日線 多頭／盤整轉折／空頭（只描述；「盤整」跟「空頭」表現相反，不能混在一起）
function _tailGroupOf(r) {
  const m = r.mkt || {};
  if (_tailPassed().length) return m.label || 'nodata';
  if (m.label === 'nodata' || !m.M4) return 'nodata';
  return { '多頭': 'bull', '盤整': 'side', '空頭': 'bear' }[m.M4] || 'nodata';
}
const _TAIL_GN = { good: '✅ 適合盤勢', bad: '⚠ 不適合盤勢', neutral: '— 一般盤勢', nodata: '大盤資料缺',
                   bull: '大盤日線多頭', side: '大盤日線盤整', bear: '大盤日線空頭' };

function tailRender() {
  const day = document.getElementById('tail-day').value, q = document.getElementById('tail-q').value.trim();
  const mf = document.getElementById('tail-mkt').value;
  const rows0 = _tailRows.filter(r => (!day || r.entry_date === day) && (!q || r.stock_id.includes(q) || (r.name || '').includes(q)));
  const rows = rows0.filter(r => !mf || _tailGroupOf(r) === mf);
  const inRows = rows.filter(_tailIn), ngRows = rows.filter(r => !_tailIn(r));
  const watch = inRows.filter(r => r.zone !== 'stop'), stop = inRows.filter(r => r.zone === 'stop');
  document.getElementById('tail-watch').innerHTML = _tailTable('watch', watch);
  document.getElementById('tail-stop-zone').innerHTML = _tailTable('stop', stop);
  document.getElementById('tail-n-watch').textContent = watch.length;
  document.getElementById('tail-n-stop').textContent = stop.length;
  _tailNg(ngRows);
  if (typeof _mcLabelAll === 'function') ['tail-watch', 'tail-stop-zone', 'tail-ng-body'].forEach(id => _mcLabelAll(document.getElementById(id)));   // 手機卡片的小標（B82 D）
  // 統計：只算計入的（停損的用停損價算）
  const s = _tailStat(inRows), wAvg = watch.filter(r => r.ret_pct != null);
  document.getElementById('tail-summary').innerHTML = inRows.length ? `
    <div>計入<b>${inRows.length}</b> 檔</div>
    <div>觀察區平均<b>${wAvg.length ? _tP(wAvg.reduce((a, r) => a + r.ret_pct, 0) / wAvg.length) : '—'}</b></div>
    <div>停損<b>${stop.length}</b> 檔</div>
    <div title="停損的用停損價算，其他用現價">整體平均<b>${s.avg == null ? '—' : _tP(s.avg)}</b></div>
    <div title="目前報酬 > 0 的比例（停損的算輸）">賺錢比例<b>${s.win == null ? '—' : Math.round(s.win * 100) + '%'}</b></div>` : '<div>還沒有計入的股票</div>';
  // 分盤勢統計（計入的）
  const groups = {};
  inRows.forEach(r => { (groups[_tailGroupOf(r)] = groups[_tailGroupOf(r)] || []).push(r); });
  const order = _tailPassed().length ? ['good', 'neutral', 'bad', 'nodata'] : ['bull', 'side', 'bear', 'nodata'];
  const parts = order.filter(k => groups[k]).map(k => { const g = _tailStat(groups[k]);
    return `<span>${_TAIL_GN[k]} <b>${g.n}</b> 檔，平均 ${g.avg == null ? '—' : _tP(g.avg)}、賺錢 ${g.win == null ? '—' : Math.round(g.win * 100) + '%'}</span>`; });
  document.getElementById('tail-bymkt').innerHTML = parts.length ? `<span class="muted">依進場那天的大盤分開看：</span>${parts.join('<span class="muted">｜</span>')}` +
    (_tailPassed().length ? '' : '<span class="muted">（5 年回測沒有通過檢定的盤勢，先用大盤日線結構分組參考；事後看到「盤整」6 年有 5 年比較差，見最下面研究卡）</span>') : '';
}

function _tailNg(rows) {
  const box = document.getElementById('tail-ng');
  const s = _tailStat(rows);
  document.getElementById('tail-ng-sum').innerHTML = `🚫 不計入（日線不是低不破低、高過高）<b>${rows.length}</b> 檔${rows.length ? `，平均 ${s.avg == null ? '—' : _tP(s.avg)}、賺錢 ${s.win == null ? '—' : Math.round(s.win * 100) + '%'}` : ''}`;
  box.style.display = rows.length ? '' : 'none';
  rows = [...rows].sort((a, b) => (b.entry_date || '').localeCompare(a.entry_date || '') || a.stock_id.localeCompare(b.stock_id));
  const show = _tailNgAll ? rows : rows.slice(0, 30);
  const tr = show.map(r => `<tr><td class="l">${_tailName(r)}</td><td><b>${_tP(_tailReal(r))}</b></td>
      <td>${r.zone === 'stop' ? '<span style="color:var(--green)">停損</span>' : '觀察'}</td><td>${_tN(r.entry_price)}</td><td>${_tD(r.entry_date)}</td>
      <td class="l" style="white-space:normal;max-width:220px">${_tE((r.struct && r.struct.reason) || '')}</td><td>${_tailAct(r)}</td></tr>`).join('');
  document.getElementById('tail-ng-body').innerHTML = rows.length ? `<div class="tbl-wrap" style="overflow-x:auto"><table class="tail-tbl mc"><thead><tr>
      <th>股票</th><th title="停損的用停損價算">報酬</th><th>狀態</th><th>進場價</th><th>加入日</th><th>為什麼不計入</th><th></th></tr></thead><tbody>${tr}</tbody></table></div>` +
    (rows.length > 30 ? `<div style="text-align:center;margin-top:6px"><button class="btn sm ghost" onclick="_tailNgAll=!_tailNgAll;tailRender()">${_tailNgAll ? '只看最近 30 筆' : `顯示全部 ${rows.length} 筆`}</button></div>` : '') : '';
}

// 🔬 大盤盤勢研究卡（tail_research.json）
function _tailResearch() {
  const el = document.getElementById('tail-research');
  const R = _tailRes;
  if (!R || !R.families) { el.style.display = 'none'; return; }
  el.style.display = '';
  const pass = _tailPassed();
  const concl = R.conclusion || (pass.length
    ? pass.map(r => `${r.side === 'good' ? '✅ 比較好' : '⚠ 比較差'}：${r.family_name}＝${r.bucket}`).join('；')
    : '5 年回測沒找到明顯比較好或比較差的盤勢');
  document.getElementById('tail-research-sum').innerHTML = `🔬 大盤盤勢研究：${_tE(concl)}`;
  const q1 = R.q1 || {}, A = (q1.A || {}).oos || {}, B = (q1.B || {}).oos || {}, rB = (q1.rand_B || {}).oos || {};
  const base = (R.base || {}).oos || B;
  const pick = {};
  (R.rules || []).forEach(r => { pick[r.family + '|' + r.bucket] = r; });
  const fam = Object.entries(R.families).map(([fk, f]) => {
    const cells = Object.entries(f.buckets || {}).map(([b, x]) => {
      const o = x.oos || {}, r = pick[fk + '|' + b];
      const mark = r ? (r.pass ? (r.side === 'good' ? ' ✅' : ' ⚠') : (r.side === 'good' ? ' <span class="muted" title="樣本內挑出來最好的，樣本外沒通過">（好✗）</span>' : ' <span class="muted" title="樣本內挑出來最差的，樣本外沒通過">（差✗）</span>')) : '';
      return `<td class="l">${_tE(b)}${mark}</td><td>${o.n || 0}</td><td>${_tPct(o.win)}</td><td>${_tMean(o.mean)}</td><td class="muted">${_tPct((x.rand_oos || {}).win)}</td>`;
    });
    // 不用 rowspan：tail-tbl 第一欄是固定在左邊的，合併儲存格會讓下一列錯位
    return cells.map((c, i) => `<tr${i === 0 ? ' style="border-top:2px solid var(--line)"' : ''}><td class="l">${i === 0 ? `<b>${_tE(f.name)}</b>` : ''}</td>${c}</tr>`).join('');
  }).join('');
  const notes = (R.notes || []).map(n => `<li>${_tE(n)}</li>`).join('');
  const eod = R.eod_check ? `<li>${_tE(R.eod_check)}</li>` : '';
  document.getElementById('tail-research-body').innerHTML = `
    <div style="font-size:.86rem;line-height:1.7">
      <div>📌 <b>怎麼看</b>：同一套「13:15 假跌破＋日線結構合格」在不同大盤狀況下，5 年回測（樣本外 ${_tE((R.oos || [])[0] || '')}～${_tE((R.oos || [])[1] || '')}）的勝率和每筆平均報酬（停損 8%、停利 25%、扣成本）。
        <b>✅／⚠</b>＝樣本內挑出來、樣本外也通過檢定（勝率差 ≥ 5 個百分點、多重檢定校正後顯著）；「好✗／差✗」＝樣本內看起來好／差，但樣本外沒通過＝不能當真。</div>
      <div style="margin-top:6px">🧱 <b>日線結構有沒有幫助</b>：全部假跌破樣本外勝率 ${_tPct(A.win)}、平均 ${_tMean(A.mean)}（${A.n || 0} 筆）→ 加上低不破低、高過高 ${_tPct(B.win)}、平均 ${_tMean(B.mean)}（${B.n || 0} 筆）；同一天隨便挑結構合格的股票：${_tPct(rB.win)}、${_tMean(rB.mean)}。</div>
      <div style="margin-top:6px">🌐 <b>各種盤勢</b>（母體：結構合格的假跌破，樣本外勝率 ${_tPct(base.win)}、平均 ${_tMean(base.mean)}）：</div>
      <div class="tbl-wrap" style="overflow-x:auto;margin-top:4px"><table class="tail-tbl"><thead><tr><th style="text-align:left">族</th><th style="text-align:left">盤勢</th><th>筆數</th><th>勝率</th><th>每筆平均</th><th title="同一天隨便挑股票、同樣出場">隨機挑勝率</th></tr></thead>
        <tbody>${fam}</tbody></table></div>
      <ul style="margin:8px 0 0 18px;font-size:.8rem;color:var(--muted)">${notes}${eod}
        <li>研究用收盤價代替 13:15 價、全天日 K 代替 13:15 的日 K（個股 13:15 歷史價格拿不到）；大盤用的是真的 13:15 指數。產生 ${_tE(R.generated || '')}</li></ul>
    </div>`;
}

async function tailSetStop(v) {
  try {
    await api('PUT', '/api/tail/settings/stop', { stop_pct: Number(v) });
    toast(`停損改成 ${v}%，重新判斷`);
    tailLoad();
  } catch (e) { toast(e.message, true); document.getElementById('tail-stop').value = _tailStop; }
}

function _tailModal(html) {
  const m = document.createElement('div');
  m.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,.7);z-index:10001;display:flex;align-items:center;justify-content:center;padding:16px';
  m.onclick = e => { if (e.target === m) m.remove(); };
  m.innerHTML = `<div style="background:var(--card);border:1px solid var(--border);border-radius:10px;padding:18px;max-width:440px;width:100%;max-height:90vh;overflow:auto">${html}</div>`;
  document.body.appendChild(m);
  return m;
}
const _tailField = (id, label, val = '', type = 'text', ph = '') =>
  `<label style="display:flex;flex-direction:column;gap:3px;font-size:.78rem;color:var(--muted)">${label}
    <input id="${id}" type="${type}" value="${_tE(val)}" placeholder="${_tE(ph)}" style="font-size:16px"></label>`;

function tailAdd() {
  const today = new Date(Date.now() + 8 * 3600e3).toISOString().slice(0, 10);
  const m = _tailModal(`<b>＋ 新增追蹤</b>
    <div style="display:grid;gap:8px;margin-top:10px">
      ${_tailField('ta-sid', '股票代號 *', '', 'text', '例 2330')}
      ${_tailField('ta-px', '進場價（空白＝用現價）', '', 'number')}
      ${_tailField('ta-date', '進場日', today, 'date')}
      ${_tailField('ta-note', '備註')}
    </div>
    <div class="muted" style="font-size:.72rem;margin-top:6px">日線結構、那天的大盤會自動補算（幾秒～幾分鐘）</div>
    <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:12px">
      <button class="btn sm ghost" data-x>取消</button><button class="btn sm" data-ok>新增</button></div>`);
  m.querySelector('[data-x]').onclick = () => m.remove();
  m.querySelector('[data-ok]').onclick = async () => {
    const g = id => document.getElementById(id).value.trim();
    if (!g('ta-sid')) { toast('請填股票代號', true); return; }
    try {
      await api('POST', '/api/tail', { stock_id: g('ta-sid'), entry_price: g('ta-px') ? Number(g('ta-px')) : null, entry_date: g('ta-date'), note: g('ta-note') });
      m.remove(); toast('已加入追蹤'); tailLoad();
    } catch (e) { toast(e.message, true); }
  };
}

function tailEdit(id) {
  const r = _tailRows.find(x => x.id === id);
  if (!r) return;
  const other = r.zone === 'stop' ? 'watch' : 'stop';
  const m = _tailModal(`<b>✏️ ${_tE(r.stock_id)} ${_tE(r.name || '')}</b>
    <div style="display:grid;gap:8px;margin-top:10px">
      ${_tailField('te-px', '進場價', r.entry_price, 'number')}
      ${_tailField('te-date', '進場日', r.entry_date, 'date')}
      ${_tailField('te-note', '備註', r.note || '')}
    </div>
    <div class="muted" style="font-size:.72rem;margin-top:6px">改進場價／日期會重新判斷停損（手動移過區的不動）；改日期會重算日線結構</div>
    <div style="display:flex;justify-content:space-between;gap:8px;margin-top:12px;flex-wrap:wrap">
      <button class="btn sm ghost" data-move style="color:${other === 'stop' ? 'var(--green)' : 'var(--accent)'}">${other === 'stop' ? '🛑 移到停損區' : '👀 移回觀察區'}</button>
      <span style="display:flex;gap:8px"><button class="btn sm ghost" data-x>取消</button><button class="btn sm" data-ok>儲存</button></span></div>`);
  m.querySelector('[data-x]').onclick = () => m.remove();
  m.querySelector('[data-move]').onclick = async () => {
    try { await api('PUT', `/api/tail/${id}`, { zone: other }); m.remove(); tailLoad(); } catch (e) { toast(e.message, true); }
  };
  m.querySelector('[data-ok]').onclick = async () => {
    const g = k => document.getElementById(k).value.trim();
    const body = { note: g('te-note') };
    if (g('te-px') !== '' && Number(g('te-px')) !== r.entry_price) body.entry_price = Number(g('te-px'));   // 空白＝不改
    if (g('te-date') !== r.entry_date) body.entry_date = g('te-date');
    try { await api('PUT', `/api/tail/${id}`, body); m.remove(); toast('已儲存'); tailLoad(); } catch (e) { toast(e.message, true); }
  };
}

async function tailDel(id) {
  const r = _tailRows.find(x => x.id === id);
  if (!r || !confirm(`刪除 ${r.stock_id} ${r.name || ''}（${_tD(r.entry_date)} 加入）？`)) return;
  try { await api('DELETE', `/api/tail/${id}`); toast('已刪除'); tailLoad(); } catch (e) { toast(e.message, true); }
}

function tailImport() {
  const today = new Date(Date.now() + 8 * 3600e3).toISOString().slice(0, 10);
  const m = _tailModal(`<b>📋 貼上 Telegram 訊息匯入</b>
    <div class="muted" style="font-size:.76rem;margin:6px 0">把「⏰ 假跌破＋日線多頭：13:15 還成立」整段訊息複製貼上；只會抓「• 代號 名稱 價格（漲跌）」那幾行，價格當進場價（日線結構、大盤會自動補算）。</div>
    <textarea id="ti-text" rows="8" style="width:100%;box-sizing:border-box;font-size:14px;background:var(--inset);color:var(--text);border:1px solid var(--line);border-radius:6px;padding:8px"></textarea>
    <div style="margin-top:8px">${_tailField('ti-date', '進場日（訊息那天）', today, 'date')}</div>
    <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:12px">
      <button class="btn sm ghost" data-x>取消</button><button class="btn sm" data-ok>匯入</button></div>`);
  m.querySelector('[data-x]').onclick = () => m.remove();
  m.querySelector('[data-ok]').onclick = async () => {
    try {
      const r = await api('POST', '/api/tail/import', { text: document.getElementById('ti-text').value, date: document.getElementById('ti-date').value });
      m.remove(); toast(`找到 ${r.found} 檔，新增 ${r.added} 檔（已在清單的略過）`); tailLoad();
    } catch (e) { toast(e.message, true); }
  };
}

function tailChart(sid) {
  _frozenChartList = [...new Set(_tailRows.map(x => x.stock_id))];
  _frozenChartIdx = Math.max(0, _frozenChartList.indexOf(sid));
  _tailRows.forEach(x => { if (x.name) _chartNames[x.stock_id] = x.name; });
  _chartSource = '尾盤追蹤'; _chartOhlcvUrl = null; _resetChartPeriod();
  openChart(sid);
}

// B216 用戶 12/22「要有按鍵可以加入觀察清單」：盤前試撮每一列的 ＋（已在清單＝✓），備註寫哪天盤前、標到什麼
async function preAddWl(sid) {
  const x = ((_preLast || {}).rows || []).find(r => r.sid === sid) || {};
  const lab = { limit_flip: '跌停翻平', surge: '低開急拉', green_flip: '壓綠翻平' };
  const fl = (x.flags || []).map(f => lab[f]).filter(Boolean).join('、');
  const day = (_preLast || {}).day ? _tapeMD(_preLast.day) + ' ' : '';
  try { await wlAddExternal(sid, x.name || '', `${day}盤前試撮${fl ? '：' + fl : ''}`); _preDraw(); }
  catch (e) { toast('加入失敗：' + e.message, true); }
}

async function tailAddWl(sid) {
  try {
    await addFromMarket(sid, '尾盤追蹤');
    tailRender();
  } catch (e) { toast(e.message, true); }
}
