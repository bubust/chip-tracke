// 🌊 大盤解析（PLAN-B74；B75：加權／台指期切換、分 K、轉折點、期貨＋籌碼；B76：每個週期自己的解析；B79：多層浪名）
// B80（10-22 用戶：「版面好混亂，又很多重複的資訊」）：結論卡＋頁內分頁（圖表／劇本／籌碼／AI／總經），每樣資訊只放一個地方；
//   15 分 K；成交量（K 線下方量柱、相對量、最後一推、修正成熟度、帶量突破、成交密集區）；價位梯、如果…就…、三條路、版本樹
// B81（10-22 用戶：「讓我清楚知道現在的價位進去，支撐壓力在哪邊可以試單，拆解她的進出場」）：🎯 試單地圖（結論卡一行＋劇本分頁拆解）、
//   停損格不空白、兩種數法方向不同時明講、量能那行白話、手機三格橫排
// 顏色：漲／壓力＝紅 var(--up)、跌／支撐＝綠 var(--down)、轉折點＝橘、費波那契＝紫
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const num = v => (v == null || v === '' || !isFinite(Number(v))) ? null : Number(v);
  const fmt = (v, nd = 0) => num(v) == null ? '—' : Number(v).toLocaleString('zh-TW', { minimumFractionDigits: nd, maximumFractionDigits: nd });
  const pctS = (v, nd = 2) => num(v) == null ? '—' : (v > 0 ? '+' : '') + Number(v).toFixed(nd) + '%';
  const sgn = (v, nd = 0) => num(v) == null ? '—' : (v > 0 ? '+' : v < 0 ? '−' : '') + fmt(Math.abs(v), nd);
  const rateS = v => num(v) == null ? '—' : (v * 100).toFixed(0) + '%';
  const md = d => d && d.length >= 10 ? `${+d.slice(5, 7)}/${+d.slice(8, 10)}` : (d || '');
  const cssVar = (k, d) => (getComputedStyle(document.documentElement).getPropertyValue(k) || '').trim() || d;
  const C = { up: cssVar('--up', '#f04848'), down: cssVar('--down', '#22c55e'), warn: cssVar('--orange', '#fb923c'), muted: cssVar('--muted', '#94a3b8'), accent: cssVar('--accent', '#5b8cff'), fib: cssVar('--purple', '#a78bfa'),
    // B208 白底：淡色的浪名、均線在白底看不到 → 照主題取色
    lbl: cssVar('--wave-lbl', '#c7d7ff'), hi: cssVar('--wave-hi', '#fbbf24'), faint: cssVar('--faint', '#64748b'), zz: cssVar('--wave-zz', 'rgba(147,170,255,.9)'), maA: cssVar('--wave-ma-a', 'rgba(250,204,21,.8)'), maB: cssVar('--wave-ma-b', 'rgba(56,189,248,.8)'), grid: 'rgba(148,163,184,.07)' };
  const lsGet = (k, d) => { try { return localStorage.getItem(k) || d; } catch (e) { return d; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* 私密模式 */ } };
  const colorOf = v => num(v) == null ? 'var(--muted)' : v > 0 ? 'var(--up)' : v < 0 ? 'var(--down)' : 'var(--muted)';
  const DEG_NAME = { intra15: '15 分 K 級數', intra30: '30 分 K 級數', intra: '60 分 K 級數', small: '小級（日 K）', mid: '中級（週 K）', big: '大級（長期）' };
  // 每個週期：lv／key＝快照 levels／key 的鍵（舊名：ultra＝60 分、short＝日 K、swing＝週 K）、wv＝waves 的鍵、nest＝多層浪名的鍵
  const TF = {
    '15m': { name: '15 分', hz: '當沖', lv: 'm15', wv: 'intra15', chart: 'i15', intra: true, win: '1.5%', nest: '15m' },
    '30m': { name: '30 分', hz: '當沖～隔天', lv: 'm30', wv: 'intra30', chart: 'i30', intra: true, win: '2%', nest: '30m' },
    '60m': { name: '60 分', hz: '1～3 天', lv: 'ultra', wv: 'intra', chart: 'i60', intra: true, win: '3%', nest: '60m' },
    '1d': { name: '日 K', hz: '1～2 週', lv: 'short', wv: 'small', chart: 'bars', intra: false, win: '6%' },
    '1wk': { name: '週 K', hz: '1～3 個月', lv: 'swing', wv: 'mid', chart: 'weekly', intra: false, win: '15%' },
  };
  const OLD_MODE = { ultra: '60m', short: '1d', swing: '1wk' };
  const TABS = ['chart', 'plan', 'chips', 'ai', 'macro'];
  // 台北時間（分 K 用 UTC epoch，不依賴瀏覽器時區）
  const TPE = { timeZone: 'Asia/Taipei', hour12: false };
  const fmtTpe = (ts, opt) => new Intl.DateTimeFormat('zh-TW', { ...TPE, ...opt }).format(new Date(ts * 1000));
  const hm = ts => fmtTpe(ts, { hour: '2-digit', minute: '2-digit' });
  const mdhm = ts => fmtTpe(ts, { month: 'numeric', day: 'numeric' }) + ' ' + hm(ts);
  const stanceBg = s => /多/.test(s || '') ? 'rgba(240,72,72,.15)' : /空/.test(s || '') ? 'rgba(34,197,94,.15)' : 'rgba(148,163,184,.15)';

  const DATA = {};
  let S = null, panelData = null;
  const st = { sym: lsGet('wv_sym', 'TWII'), tf: lsGet('wv_tf', OLD_MODE[lsGet('wv_mode', '')] || '1d'), degSel: lsGet('wv_deg2', 'auto'), alt: false,
               show: { fib: false, tg: false, inv: false, cone: false, nest: lsGet('wv_nest_show', '1') === '1' }, tab: lsGet('wv_tab', 'chart') };
  if (!TF[st.tf]) st.tf = '1d';
  if (!['TWII', 'TX'].includes(st.sym)) st.sym = 'TWII';
  if (!TABS.includes(st.tab)) st.tab = 'chart';           // 存的值不對 → 圖表（審查 R3 Groq S2）
  const T_ = () => TF[st.tf];
  // B178 一列一件事（Apple 設定頁式）：點開的列記住（每 2 分鐘重畫、換週期、下次打開都還開著）
  const OPEN = new Set(String(lsGet('wv_open', '')).split(',').filter(Boolean));
  const isOpen = k => OPEN.has(k);
  const apRow = (k, ic, t, v, body) => `<details class="ap-row" data-row="${k}"${OPEN.has(k) ? ' open' : ''}><summary><span class="ap-ri">${ic}</span><span class="ap-rt">${t}</span><span class="ap-rv">${v || ''}</span></summary><div class="ap-rb">${body}</div></details>`;
  // 進階「自己選級數」只影響日 K／週 K（分 K 一律用自己的級數）
  const deg = () => T_().intra || st.degSel === 'auto' ? T_().wv : st.degSel;
  const intraIv = () => T_().intra;
  const wv = d => ((S && S.waves) || {})[d] || {};
  const nestOf = tf => (TF[tf] && TF[tf].nest) ? (((S && S.nest) || {})[TF[tf].nest] || null) : null;
  const lmOf = tf => ((S && S.levelmap) || {})[tf] || null;
  const volOf = tf => ((S && S.volume) || {})[tf] || null;
  const vres = k => ((((S && S.research) || {}).volume) || {})[k] || {};
  // 分 K（15／30／60 分）看 60 分 K 的回測、日 K／週 K 看日 K 的回測
  const vpass = k => !!(TF[st.tf] && TF[st.tf].intra ? vres(k).pass_d2 : vres(k).pass_d1);
  const resTag = k => vpass(k) ? '<span class="wv-ok" title="回測通過">✅</span>' : '<span class="wv-ref" title="回測跟隨機差不多，只當參考">△</span>';
  let mainLive = null, chart = null, chartKind = null, candle = null, ma = {}, zz = null, cone = [], pls = [], panelPoll = null, tline = null, vol = null, vma = {};

  // ── 波浪 → 白話 ──
  // B78 複合修正 W-X-Y（-X-Z）、三角形、楔形（文字跟 wave/plain.py 同一套）
  const COMBO_LB = ['Wa', 'Wb', 'W', 'X', 'Ya', 'Yb', 'Y', 'X2', 'Za', 'Zb', 'Z'];
  const COMBO_DISP = ['a', 'b', 'W', 'X', 'a', 'b', 'Y', 'X', 'a', 'b', 'Z'];
  function plainComplex(c, cur, up) {
    if (c.kind === 'combo') {
      const [dn, rb] = up ? ['反彈', '回落'] : ['下跌', '反彈'];
      const head = up ? '複合反彈' : '複合修正';
      const three = up ? '「彈－回－彈」' : '「跌－彈－跌」';
      const end = up ? '可能再往下' : '修正可能結束、重新開始上漲';
      const T = {
        X: [`${head}中的${rb}（X 浪）`, `第一組${three}（W）走完了，這段是中間的連接；照規則後面還有第二組（Y）`],
        Ya: [`${head}・第二組的第一段${dn}（Y 的 a）`, '修正拉長成兩組三段（W-X-Y），這是第二組的開始'],
        Yb: [`${head}・第二組中的${rb}（Y 的 b）`, `${rb}走完，照規則還有最後一段${dn}（Y 的 c）`],
        Y: [`${head}的最後一段${dn}（Y 的 c）`, `這段走完，兩組修正（W-X-Y）${end}；也可能再接一個 X 變成三組`],
        X2: [`${head}中的第二次${rb}（第二個 X）`, '已經走了兩組三段（W、Y），這段連接到第三組（Z）；三組是上限'],
        Za: [`${head}・第三組的第一段${dn}（Z 的 a）`, '修正拉長成三組三段（W-X-Y-X-Z），這是最後一組的開始'],
        Zb: [`${head}・第三組中的${rb}（Z 的 b）`, `${rb}走完，照規則還有最後一段${dn}（Z 的 c）`],
        Z: [`${head}的最後一段${dn}（Z 的 c）`, `三組是修正的上限，這段走完${end}`] };
      const idx = COMBO_LB.indexOf(cur);
      if (!T[cur] || idx < 0) return null;
      return { title: T[cur][0], meaning: T[cur][1], steps: COMBO_DISP.slice(0, idx >= 7 ? 11 : 7), idx };
    }
    if (c.kind === 'triangle') {
      const shape = c.corr_kind === 'expanding' ? '擴散' : '收斂';
      const way = up ? '往下' : '往上';
      const swing = c.corr_kind === 'expanding' ? '上下震盪越來越大' : '上下震盪越來越小';
      const T = {
        D: [`${shape}三角形整理・第 4 段（D）`, `盤整走五段（A-B-C-D-E）${swing}，後面還有 E；走完通常${way}突破（順著原本的方向）`],
        E: [`${shape}三角形整理・最後一段（E）`, `E 走完通常${way}突破，幅度大約是三角形最寬那段（A）`] };
      if (!T[cur]) return null;
      return { title: T[cur][0], meaning: T[cur][1], steps: ['A', 'B', 'C', 'D', 'E'], cur };
    }
    const T = {
      '4': [up ? '上升楔形・第 4 段回檔' : '下跌楔形・第 4 段反彈',
            up ? '越漲越弱的五段（第 4 段可以跌進第 1 段的價格區），後面還有第 5 段上漲；照教科書，楔形走完常快速跌回起點附近'
               : '越跌越弱的五段（第 4 段可以彈進第 1 段的價格區），後面還有第 5 段下跌；照教科書，楔形走完常快速彈回起點附近'],
      '5': [up ? '上升楔形・最後一段（第 5 段）上漲' : '下跌楔形・最後一段（第 5 段）下跌',
            up ? '楔形的最後一段；照教科書，走完常快速跌回楔形起點附近' : '楔形的最後一段；照教科書，走完常快速彈回楔形起點附近'] };
    if (!T[cur]) return null;
    return { title: T[cur][0], meaning: T[cur][1], steps: ['1', '2', '3', '4', '5'], cur };
  }

  function plain(c) {
    if (!c) return null;
    const cur = c.current, up = c.dir > 0;
    if (['combo', 'triangle', 'diagonal'].includes(c.kind)) return plainComplex(c, cur, up);
    if (c.kind === 'impulse' && '12345'.includes(cur)) {
      const steps = ['1', '2', '3', '4', '5'];
      if ('135'.includes(cur)) {
        const m = { '1': '新一波的第一段，還需要後面走勢確認', '3': '通常是整波裡最強、最長的一段', '5': '這一波的最後一段，走完通常會有比較大的修正' }[cur];
        return { title: up ? `上漲波・第 ${cur} 段上漲中` : `下跌波・第 ${cur} 段下跌中`, meaning: m, steps, cur };
      }
      return { title: up ? `上漲途中的回檔（第 ${cur} 段）` : `下跌途中的反彈（第 ${cur} 段）`,
               meaning: up ? `回檔走完，照規則後面還有第 ${+cur + 1} 段上漲` : `反彈走完，照規則後面還有第 ${+cur + 1} 段下跌`, steps, cur };
    }
    // A-B-C：漲多後的修正（跌－彈－跌）或跌深後的反彈（彈－回－彈）
    const corrDown = (c.kind === 'impulse' && up) || (c.kind === 'correction' && !up);
    const steps = c.kind === 'impulse' ? ['1', '2', '3', '4', '5', 'A', 'B', 'C'] : ['A', 'B', 'C'];
    const T = corrDown
      ? { A: ['漲多後的修正・第一段下跌（A）', '修正通常走「跌－彈－跌」三段，這是第一段'],
          B: ['修正中的反彈（B）', '反彈走完，照規則還有最後一段下跌（C）'],
          C: ['修正的最後一段下跌（C）', '這段跌完，修正可能結束、重新開始上漲'] }
      : { A: ['跌深後的反彈・第一段（A）', '跌深反彈通常走「彈－回－彈」三段，這是第一段'],
          B: ['反彈中的回落（B）', '回落走完，照規則還有最後一段反彈（C）'],
          C: ['反彈的最後一段（C）', '這段反彈走完，可能再往下'] };
    if (!T[cur]) return null;   // 防呆：沒對應的浪別就當「結構不清楚」
    return { title: T[cur][0], meaning: T[cur][1], steps, cur };
  }

  function invText(c) {
    if (!c || num(c.invalid) == null) return '';
    return `波浪規則：${c.invalid_side === 'below' ? '跌破' : '漲過'} ${fmt(c.invalid)} 整個劇本作廢`;
  }

  // ── LightweightCharts（同 dashboard 兩段 CDN 備援）──
  async function loadLWC() {
    if (window.LightweightCharts) return true;
    for (const u of ['https://cdn.jsdelivr.net/npm/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js',
                     'https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js']) {
      try {
        await new Promise((ok, bad) => {
          const t = setTimeout(() => bad(new Error('timeout')), 8000);
          const s = document.createElement('script');
          s.src = u; s.onload = () => { clearTimeout(t); ok(); }; s.onerror = () => { clearTimeout(t); bad(new Error('load')); };
          document.head.appendChild(s);
        });
        if (window.LightweightCharts) return true;
      } catch (e) { console.warn('[wave] LWC CDN 失敗', u); }
    }
    return false;
  }

  // ── 載入 ──
  let loadSeq = 0;
  async function load(force) {
    if (!$('wv-root')) return;
    const sym = st.sym, seq = ++loadSeq;
    try {
      const r = await fetch(`/api/wave/snapshot?sym=${encodeURIComponent(sym)}` + (force ? '&force=1' : ''));
      const d = await r.json();
      if (seq !== loadSeq || sym !== st.sym) return;      // 中途切換商品：丟掉舊的回應
      if (!d.ok) {   // 第一次啟動還在下載歷史 → 20 秒後自己再試
        $('wv-msg').innerHTML = `⏳ ${esc(d.error || d.detail || '大盤資料準備中')}（20 秒後自動重試）`; $('wv-msg').style.display = 'block';
        setTimeout(() => { if (sym === st.sym) load(false); }, 20000);
        return;
      }
      DATA[sym] = d;
      S = d;
      $('wv-msg').style.display = 'none';
      render();
    } catch (e) {
      $('wv-msg').innerHTML = `⚠️ 大盤解析載入失敗：${esc(e.message)}`; $('wv-msg').style.display = 'block';
    }
  }

  // B192 用戶 12/16「要知道現在在什麼位階、她怎麼看、系統怎麼看，然後要有問問題的地方……把邏輯做好」：最上面四塊（＋下面的問問題），不分週期
  function briefBar(b) {
    const B = b.pos.bar, lo = +B.lo, hi = +B.hi;
    if (!(hi > lo)) return '';
    const x = p => Math.max(0, Math.min(100, (p - lo) / (hi - lo) * 100));
    const mk = k => (B.marks || []).find(m => m.k === k);
    const low = mk('low'), rb = mk('rb');
    const shade = low && rb ? `<i class="bf-pb" style="left:${Math.min(x(low.p), x(rb.p))}%;width:${Math.abs(x(rb.p) - x(low.p))}%"></i>` : '';
    const lab = (m, cls) => m ? `<span class="bf-ml ${cls || ''}" style="left:${x(m.p)}%">${fmt(m.p)}<br><small>${esc(m.t)}</small></span>` : '';
    const ends = (B.marks || []).filter(m => m.k === 'X' || m.k === 'T').sort((a, b) => a.p - b.p);
    // B195：中間那個（反向段終點）離兩端太近會跟端點的字疊在一起 → 跟「現在」不撞就放到條上面，不然把太近的端點字拿掉（下面四行有寫）
    const xr = rb ? x(rb.p) : null, xp = x(B.price);
    const rbTop = rb && Math.abs(xr - xp) >= 24;
    const hideEnd = e => rb && !rbTop && Math.abs(x(e.p) - xr) < 18;
    const topLab = rbTop ? `<span class="bf-ml top" style="left:${xr}%">${esc(rb.t)} ${fmt(rb.p)}</span>` : '';
    return `<div class="bf-bar"><div class="bf-track">${shade}${rb ? `<i class="bf-tick" style="left:${xr}%"></i>` : ''}${topLab}
        <span class="bf-now" style="left:${xp}%"><b>現在 ${fmt(B.price)}</b></span></div>
        <div class="bf-mls">${ends[0] && !hideEnd(ends[0]) ? lab(ends[0], 'l') : ''}${rbTop ? '' : lab(rb)}${ends[1] && !hideEnd(ends[1]) ? lab(ends[1], 'r') : ''}</div></div>`;
  }
  // B197 用戶 12/17「週期按下去好像沒有哪邊有改變」：上面四塊不分週期，所以這裡加一條「你選的週期」，按週期就換
  function tfStrip() {
    const r = ((Array.isArray(S.ladder) ? S.ladder : []).find(x => x && x.tf === st.tf)) || null;
    const T = T_();
    if (!r) return '';
    const arrow = r.dir > 0 ? '<b class="bf-tfd up">↑ 往上</b>' : r.dir < 0 ? '<b class="bf-tfd dn">↓ 往下</b>' : '<b class="bf-tfd">→ 盤整</b>';
    const k = r.key || {}, s1 = r.s1 || {}, r1 = r.r1 || {};
    const bits = [k.price != null ? `${k.side === 'below' ? '跌破' : '站上'} <b>${fmt(k.price)}</b> ${esc(k.kind || '')}` : '',
                  r1.price != null ? `上方 <b>${fmt(r1.price)}</b>` : '', s1.price != null ? `下方 <b>${fmt(s1.price)}</b>` : ''].filter(Boolean);
    return `<div class="bf-card bf-tf"><span class="bf-tfn">🔍 你選的週期：${esc(T.name)}</span>${arrow}<span class="bf-tft">${esc(r.title || '')}</span>
      <span class="bf-tfb">${bits.join('｜')}</span><span class="bf-dim">上面四塊看日 K、不分週期；這條跟著週期換（細節在下面的列表）</span></div>`;
  }
  // B223 用戶 12/23「我在最好的時機進場 停損多少 然後目標多少」「多空都做 不要專注單向」：兩個方向各一張進場單
  const PT_NT = [['小台', 50], ['微台', 10]];                          // 每點幾元
  function ticketHtml(t) {
    const ST = { go: ['可以進', 'go'], wait: ['等', 'wt'], no: ['先不進', 'no'] }[t.st] || ['—', 'no'];
    const pt = n => Number(n).toLocaleString('en-US'), b = t.bt;
    const nt = S.sym === 'TX' && t.sp ? `<div class="bf-dim">一口停損／目標：${PT_NT.map(([n, k]) => `${n} ${pt(t.sp * k)}／${pt(t.tp * k)} 元`).join('・')}</div>` : '';
    const tile = (k, v, d, c) => `<div class="bt-x ${c}"><span>${k}</span><b>${fmt(v, 0)}</b><small>${d}</small></div>`;
    return `<div class="bt-c">
      <div class="bt-h"><span class="bf-dir ${t.side > 0 ? 'up' : 'dn'}">${esc(t.name)}</span><span class="bt-st ${ST[1]}">${ST[0]}</span><span class="bt-now">${esc(t.now)}</span>${t.against ? '<span class="bf-badge">跟 ③ 方向相反</span>' : ''}</div>
      ${t.st === 'no' ? '' : `<div class="bt-g">${tile('進場', t.E, esc(t.tf), 'e')}${tile('停損', t.S, `${pt(t.sp)} 點`, 's')}${tile('目標', t.T, `${pt(t.tp)} 點`, 't')}</div>
        <div class="bf-sub">風報比 1:${esc(t.rr)}・目標＝${esc(t.tn || '')}</div>${nt}`}
      ${t.next ? `<div class="bf-sub">怎樣才能進：${esc(t.next)}</div>` : ''}
      ${b ? `<div class="bf-dim">回測 ${b.n} 筆勝率 ${Math.round(b.win * 100)}%（打平要 ${Math.round(b.be * 100)}%，隨便進場 ${Math.round(b.rand * 100)}%）${esc(b.v)}</div>` : ''}</div>`;
  }
  // B240 用戶 12/24「看看他貼文跟說明都是怎麼進行下單的…怎麼做法比較好」：她的下單步驟＋照做的回測（research/b240/REPORT-fut.md）
  const RULE_HTML = `<details class="bf-rule"><summary>怎麼下單比較好（照 FANNY 的步驟）</summary>
    <ol><li><b>先定方向</b>：日線決定做多還是做空，只做那一邊</li>
      <li><b>等，不追</b>：價位被刺穿、15 分 K 收回來才進。她自己追突破那筆，半夜倒虧 612 點</li>
      <li><b>停損放在刺出去的尖端外面</b>：先算好會賠幾點，再決定做幾口</li>
      <li><b>第一個目標先走一半</b>，留的那口停利不要推太緊，太緊反而少賺 △</li></ol>
    <div class="bf-sub">這是控制風險的紀律，不是會賺的訊號 △。寫成固定規則每次都做：近 6.8 年 3,133 筆，勝率 38%，扣成本平均小賠，跟隨便挑時間進場一樣。</div>
    <div class="bf-dim">她公開的單子能對 K 線的只有 6 筆：照她的規則 5 勝 1 敗，最保守算 3 勝 3 敗。筆數太少，還不能說勝率高低。</div>
    <div class="bf-dim">她不一定照步驟等：12/29 的 38,385 是開盤急殺時就買，沒等 15 分收完，低點離她的停損只剩 6 點。把「漲一段、急殺回來就接」寫成固定規則：做多每筆約賠 37 點 ✗，等站回才接約賠 34 點 △，做空約賠 19 點 △（近 6 年），不要照做。</div></details>`;
  function renderBrief() {
    const el = $('wv-brief'), b = S && S.brief;
    const hero = $('wv-hero');
    if (!b || !b.ok) { el.innerHTML = ''; el.style.display = 'none'; hero.style.display = ''; return; }
    el.style.display = ''; hero.style.display = 'none';
    const dw = d => d > 0 ? ['偏多', 'up'] : d < 0 ? ['偏空', 'dn'] : ['等', 'wt'];
    const chip = d => { const [t, c] = dw(d); return `<span class="bf-dir ${c}">${t}</span>`; };
    const h = b.her || {}, sy = b.sys, pl = b.plan, bg = b.badge;
    const her = h.none ? `<div class="bf-dim">${esc(h.t)}</div>`
      : `<div class="bf-t">${esc(h.t)}</div><div class="bf-sub">${esc(h.act || '')}</div>${h.fail_t ? `<div class="bf-dim">${esc(h.fail_k || '看錯線')}：${esc(h.fail_t)}</div>` : ''}`
        + (h.warn ? `<div class="bf-warn">⚠ ${esc(h.warn)}</div>` : '');
    // B195 用戶 12/17「電腦版格式有問題」：電腦版排成 2×2（① ② 上、③ ④ 下），手機照舊一欄
    el.innerHTML = `<div class="bf-grid">
      <div class="bf-card bf-pos"><div class="bf-k">① 現在位階 <small>不分週期・系統只看日 K 轉折自己算</small></div>
        <div class="bf-title">${esc(b.pos.title)}</div>${briefBar(b)}
        <div class="bf-lines">${b.pos.lines.map(t => `<div>${esc(t)}</div>`).join('')}</div></div>
        <div class="bf-card bf-her"><div class="bf-k">② 她怎麼看 ${h.date ? `<small>${esc(h.date)}</small>` : ''}${h.none ? '' : chip(h.dir)}</div>${her}</div>
        <div class="bf-card bf-sys"><div class="bf-k">③ 系統怎麼看 <small>△</small>${chip(sy.dir)}${bg ? `<span class="bf-badge ${esc(bg.k)}">${esc(bg.t)}</span>` : ''}</div>
          <div class="bf-t">${esc(sy.label)}</div>
          <ul class="bf-ck">${sy.checks.map(c => `<li class="${c.ok ? 'ok' : 'no'}">${c.ok ? '✓' : '✗'} ${esc(c.t)}</li>`).join('')}</ul>
          ${bg && bg.diff ? `<div class="bf-sub">${esc(bg.diff)}</div>` : ''}
          ${(b.tells || []).length ? `<div class="bf-tl"><div class="bf-dim">盤面判讀・照她的看盤方法，只說明現況，不是進出訊號</div>${b.tells.map(x => `<div class="bf-tlr"><b>${esc(x.k)}</b><span>${esc(x.t)}</span><small title="台指期 6 年回測">${esc(x.v)}</small></div>`).join('')}</div>` : ''}</div>
      <div class="bf-card bf-plan"><div class="bf-k">④ 進場單 <small>做多、做空各一張・風報比至少 1:2・還沒有回測贏過隨便進場的方法，只當參考 △</small></div>
        <div class="bt-w">${(pl.tickets || []).map(ticketHtml).join('')}</div>${S.sym === 'TX' ? RULE_HTML : ''}</div></div>${tfStrip()}`;
  }

  function render() {
    if (!S || S.sym !== st.sym) return;          // 切商品後資料還沒回來：先不畫（不然會拿上一個商品的資料標成新的）
    renderHead();
    renderBrief();
    renderSummary();
    renderLmap();
    renderVol();
    renderPlan();
    renderTimeline();
    renderRules();
    renderComposite();
    renderMargin();
    renderSbl();
    renderChips();
    renderGlobal();
    renderForecast();
    renderContext();
    renderResearch();
    drawChart();                                                       // B215：K 線搬到最上面左邊，一直看得到 → 每次都畫
    rowPreviews();
  }

  // B108 價格和更新時間：盤中每 15 秒問一次即時報價（輕量），寫清楚是幾點的價、幾秒前；波浪和價位照舊每 2 分鐘重算
  const QUOTE = {};                                   // 商品 → {price, time, ts}
  const curQ = () => { const q = S && QUOTE[S.sym]; return q && q.ts >= ((S.asof || {}).ts || 0) ? q : null; };
  const shown = () => { if (document.visibilityState !== 'visible') return false; try { const fe = window.frameElement; return !fe || fe.offsetParent !== null; } catch (e) { return true; } };
  function paintPrice() {
    if (!S) return;
    const q0 = curQ(), live = S.asof.live, dg = S.sym === 'TX' ? 0 : 2;
    const sk = S.sym === 'TX' && S.sess ? S.sess.cur.kind : null;
    const q = q0 && sk && q0.label && ((q0.label === '夜盤') !== (sk === 'night')) ? null : q0;   // B111 剛換盤、快照還是上一盤的：先不拿新一盤的報價去比舊基準
    const px = q ? q.price : S.price, prev = q && S.sym === 'TX' && num(q.ref) != null ? q.ref : num(S.prev_close);   // B113 報價自己帶的基準（結算價）優先
    const chg = q && prev != null ? px - prev : S.chg, cp = q && prev ? (px / prev - 1) * 100 : S.chg_pct;
    // B111 台指期：日盤、夜盤的漲跌分開——大字＝這一盤自己的漲跌（夜盤比當天日盤收盤、日盤比前一天日盤收盤），旁邊小字＝另一盤的結果
    const ss = S.sym === 'TX' ? S.sess : null, cu = ss && ss.cur, ot = ss && ss.other;
    const chgH = (c, p) => `<span style="color:${colorOf(c)}">${c > 0 ? '▲' : c < 0 ? '▼' : ''} ${fmt(Math.abs(c ?? 0), dg)}（${pctS(p)}）</span>`;
    $('wv-price').innerHTML = `<b>${fmt(px, dg)}</b> ${cu ? `<span class="wv-sk ${esc(cu.kind)}" title="漲跌比 ${esc(cu.ref_label)} ${fmt(cu.ref, 0)}">${esc(cu.label)}</span> ` : ''}${chgH(chg, cp)}`
      + (ot ? `<span class="wv-other" title="${esc(ot.date)} ${esc(ot.label)} ${fmt(ot.close, 0)}，比 ${fmt(ot.ref, 0)}"><span class="wv-sk ${esc(ot.kind)}">${esc(ot.date)} ${esc(ot.label)}</span> ${fmt(ot.close, 0)} ${chgH(ot.chg, ot.chg_pct)}</span>` : '');
    const sess = S.asof.session && S.asof.session !== '休市' ? S.asof.session : '';
    let asof;
    if (q || (live && sess)) asof = `<span class="wv-livedot">●</span> ${esc(sess || '盤中')}即時價 <b>${esc((q ? q.time : live.time) || '')}</b><span id="wv-ago"></span>`;
    else if (live) asof = esc(live.time || '盤中');                 // B86 週末顯示「夜盤收 05:00」
    else asof = `${md(S.asof.date)} 收盤價<span class="wv-dim">（現在休市）</span>`;
    const qRef = q && S.sym === 'TX' && num(q.ref) != null;          // B113 用報價自己帶的基準時，標籤也寫結算價
    if (S.sym === 'TX') asof = `<span class="wv-dim wv-refl">台指期近月${cu ? `；漲跌比 ${esc(qRef ? cu.ref_label.replace('收盤', '結算價') : cu.ref_label)} ${fmt(qRef ? q.ref : cu.ref, 0)}` : '（含夜盤）'}</span> ` + asof;
    if (S.basis) {
      const pts = q && num(S.basis.twii) != null ? Math.round(px - S.basis.twii) : S.basis.pts;
      asof += ` <span class="wv-badge" style="background:rgba(148,163,184,.12);color:var(--text);border-color:rgba(148,163,184,.3)" title="台指期 − 加權（${esc(S.basis.when || '')}）">${!String(S.basis.when || '').includes('盤中') ? '比加權收盤' : pts >= 0 ? '正價差' : '逆價差'} ${sgn(pts)} 點</span>`;   // B280 加權收盤以後兩邊時間不同，不是價差
    }
    if (S.asof.stale) asof += ` <span class="wv-badge">⚠ ${esc(S.asof.stale_reason || '資料過期')}</span>`;
    asof += srcWarn(S.problems || []);
    $('wv-asof').innerHTML = asof;
    $('wv-asof').title = sess ? `價格每 15 秒更新；波浪、價位每 2 分鐘重算（上次 ${String(S.generated || '').slice(11, 19)}）` : '';   // B178 說明收進滑過提示
    tickAgo();
  }
  // B280 資料來源警告：寫白話（哪個、影響什麼、有沒有別的頂著），點一下看細節
  let srcOpen = false;
  function srcWarn(ps) {
    if (!ps.length) return '';
    const bad = ps.filter(p => !p.spare);
    const line = p => `<div><b>${esc(p.name || p.src)}</b> 連不上，${p.spare ? `先改用${esc(p.spare)}，數字照常更新` : p.hit ? `<b>${esc(p.hit)}</b>可能不是最新的` : '資料可能不是最新的'}。<span class="wv-dim">上次成功 ${esc(p.last_ok ? p.last_ok.slice(5).replace('-', '/') : '沒有紀錄')}</span></div>`;
    return ` <span class="wv-badge" role="button" tabindex="0" data-src-warn style="cursor:pointer">${bad.length ? '⚠ ' : ''}${ps.length === 1 ? esc(ps[0].name || ps[0].src) : `${ps.length} 個資料來源`}連不上${bad.length ? '' : '，已用備援'} ${srcOpen ? '▴' : '▾'}</span>`
      + (srcOpen ? `<div class="wv-src">${ps.map(line).join('')}</div>` : '');
  }
  function tickAgo() {
    const el = $('wv-ago');
    if (!el || !S) return;
    const q = curQ(), ts = q ? q.ts : (S.asof || {}).ts;
    if (!ts) { el.textContent = ''; return; }
    const age = Math.max(0, Math.round(Date.now() / 1000 - ts));
    const old = age > 180 && isSession(S.sym);
    el.textContent = old ? `（⚠ 已 ${Math.floor(age / 60)} 分鐘沒更新，按右上角 🔄）` : age < 60 ? `（${age} 秒前）` : `（${Math.floor(age / 60)} 分鐘前）`;
    el.className = old ? 'old' : 'wv-dim';
  }
  async function pollQuote() {
    const sym = st.sym;
    if (!S || S.sym !== sym || !isSession(sym) || !shown()) return;
    try {
      const q = await (await fetch(`/api/wave/quote?sym=${encodeURIComponent(sym)}`)).json();
      if (q && q.ok && sym === st.sym) { QUOTE[sym] = q; paintPrice(); ckTick(q); mainTick(q); }
    } catch (e) { /* 下一輪再試 */ }
  }

  function renderHead() {
    paintPrice();
    document.querySelectorAll('[data-wv-sym]').forEach(b => b.classList.toggle('on', b.dataset.wvSym === st.sym));
    document.querySelectorAll('[data-wv-deg]').forEach(b => b.classList.toggle('on', b.dataset.wvDeg === st.degSel));
    document.querySelectorAll('[data-wv-show]').forEach(cb => { cb.checked = !!st.show[cb.dataset.wvShow]; });
    $('wv-alt').classList.toggle('on', st.alt);
    $('wv-alt').textContent = st.alt ? '看主要' : '看備選';
    // 週期按鈕＝多週期一覽：每個按鈕顯示這個週期的方向
    const rows = {};
    (S.ladder || []).forEach(r => { rows[r.tf] = r; });
    document.querySelectorAll('[data-wv-tf]').forEach(b => {
      const tf = b.dataset.wvTf, T = TF[tf], r = rows[tf];
      const ar = !r ? '' : r.dir === 1 ? `<span class="ar" style="color:var(--up)">↑</span>` : r.dir === -1 ? `<span class="ar" style="color:var(--down)">↓</span>` : '<span class="ar wv-dim">－</span>';
      b.innerHTML = `<span>${esc(T.name)}${ar}</span><small>${esc(T.hz)}</small>`;
      b.title = r ? `${T.name}：${r.title}` : T.name;
      b.classList.toggle('on', tf === st.tf);
    });
    $('wv-ladtext').textContent = S.ladder_text || '';
  }

  // ── ① 結論卡 ──
  // B83 她 10/28 的說法：維持原架構（大段還在走）vs 級數轉浪（大段走完）
  const trendTxt = (c, nz) => c.with_trend ? `維持原架構・${nz.dir < 0 ? '下跌' : '上漲'}大段還在走` : `級數轉浪・大段走完、${nz.dir < 0 ? '反彈' : '回檔'}中`;
  const fmtV = v => num(v) == null ? '—' : `${fmt(v, S.vol_unit === '億' ? 0 : 0)} ${esc(S.vol_unit || '')}`;
  const FIBS = r => r == null ? '' : `接近 ${r}`;

  function pushText(lg) {
    const up = lg.dir === 1;
    const v = { last: '<b style="color:var(--warn)">像最後一推</b>', ok: '<b>還在續推</b>', mixed: '<b>力道轉弱中</b>' }[lg.verdict] || '';
    return `這段${up ? '漲' : '跌'}過前${up ? '高' : '低'}了，最後一推的跡象 ${num(lg.n) ?? 0}/4 → ${v}`;
  }

  function corrText(lg) {
    const sp = num(lg.space), tm = num(lg.time);
    const m = lg.mature ? '<b>回得夠深也夠久</b>（可能快走完）' : lg.shallow ? '<b>回得還不夠深</b>' : '<b>還沒走完</b>';
    const vs = { shrink: '量縮（健康）', swell: lg.dir === -1 ? '帶量下跌（賣壓重）' : '帶量反彈', flat: '量沒有明顯變化' }[lg.vol_state] || '';
    const w = lg.dir === -1 ? '回檔' : '反彈';
    return `${w}了前一段的 ${sp == null ? '—' : (sp * 100).toFixed(0) + '%'}、時間只有前一段的 ${tm == null ? '—' : tm.toFixed(1)} 倍 → ${m}${vs ? '；' + vs : ''}`;
  }

  function volLine(tf) {
    const vx = volOf(tf);
    if (!vx) return '';
    if (!vx.ok) return `<span class="wv-dim">${esc(vx.note || '量能算不出來')}</span>`;
    if (!vx.has_vol) return `<span class="wv-dim">${esc(vx.note || '這段沒有量的資料')}</span>`;
    const out = [];
    const pa = vx.partial, la = vx.last;
    if (pa && num(pa.est) != null) out.push(`今天到目前 ${fmtV(pa.v)}，預估全天 ${fmtV(pa.est)}${num(pa.rv) != null ? `＝平常的 <b>${pa.rv.toFixed(1)} 倍</b>（${esc(pa.label)}）` : ''}`);
    else if (pa && num(pa.rv) != null) out.push(`進行中這根 <b>${pa.rv.toFixed(1)} 倍</b>（${esc(pa.label)}）`);
    else if (la && num(la.rv) != null) out.push(`最後一根（${esc(la.t)}）是平常的 <b>${la.rv.toFixed(1)} 倍</b>（${esc(la.label)}）`);
    const lg = vx.leg;
    let k = null;
    if (lg && lg.mode === 'push') { out.push(pushText(lg)); k = 'V2'; }
    else if (lg && lg.mode === 'corr') { out.push(corrText(lg)); k = 'V3'; }
    if (!out.length) return '<span class="wv-dim">量能沒有特別訊號</span>';
    // 回測標籤整行只出現一次（B81）
    return out.join('｜') + (k ? (vpass(k) ? ` ${resTag(k)}` : ' <span class="wv-dim">（量的規則回測 △，參考）</span>') : '');
  }

  function tileHtml(lab, it, color) {
    if (!it) return `<div class="wv-tile"><div class="k">${lab}</div><div class="v">—</div><div class="m wv-dim">附近沒有系統價位</div></div>`;
    return `<div class="wv-tile" title="點一下看完整說明"><div class="k">${lab}</div><div class="v" style="color:${color}">${fmt(it.price)}<small>${pctS(it.dist_pct, 1)}</small></div>
      <div class="m"><b>${esc(it.name || '')}</b>　${esc(it.act || '')}${it.vol ? `<span class="vh">${esc(it.vol)}</span>` : ''}</div></div>`;
  }

  // ── B81 🎯 試單地圖 ──
  const setupsOf = tf => { const lm = lmOf(tf); return lm && lm.setups && lm.setups.ok && Array.isArray(lm.setups.list) ? lm.setups : null; };   // 審查 Groq F1
  const isShortTW = x => x.id === 'S' && S.sym === 'TWII';
  function setupShort(x) {
    const nm = isShortTW(x) ? '減碼' : x.id === 'L' ? '試多' : x.id === 'S' ? '試空' : '追多';
    const col = isShortTW(x) ? 'var(--warn)' : x.side > 0 ? 'var(--up)' : 'var(--down)';
    const where = (x.in_zone ? '<b>現在就在這區</b>，' : '') +
      (x.id === 'L' ? `回到 ${fmt(x.zone[0])}～${fmt(x.zone[1])} 不破` : x.id === 'S' ? `彈到 ${fmt(x.zone[0])}～${fmt(x.zone[1])} 壓回` : `站上 ${fmt(x.level)} 回測不破`);
    const tail = isShortTW(x) ? '' : `，停損 ${fmt(x.stop)} → 目標 ${fmt(x.t1)}`;
    const tr = x.trend === '逆勢' ? ' <span class="wv-dim">（逆勢）</span>' : '';
    const bad = (x.rr == null || x.rr < 1) && !isShortTW(x) ? ' <span class="wv-dim">（賠率不夠）</span>' : '';
    return `<b style="color:${col}">${nm}</b> ${where}${tail}${tr}${bad}`;
  }
  function setupLine(tf) {
    const su = setupsOf(tf);
    const lm = lmOf(tf);
    if (!su) return lm && lm.setups ? `<span class="wv-dim">${esc(lm.setups.note || '這個週期先不給試單')}</span>` : '';
    const pick = ['L', 'S'].map(id => su.list.find(x => x.id === id)).filter(Boolean);
    if (!pick.length) return `<span class="wv-dim">${esc(su.note || '附近沒有可以試單的價位')}</span>`;
    return pick.map(setupShort).join('｜') + ' <a data-goto-tab="plan">看拆解 →</a>';
  }
  function setupCard(x, su) {
    const col = isShortTW(x) ? 'var(--warn)' : x.side > 0 ? 'var(--up)' : 'var(--down)';
    const r = x.res;
    const src = !r ? '' : r.tfc === 'intra15' ? '15 分 K 3 年資料' : r.tfc === 'intra' ? '60 分 K 3 年資料' : r.tfc === '1wk' ? '週 K 價位、2001 年起' : '日 K 2001 年起';
    // B102 精簡：回測只留數字和判定，共同的說明放在試單區最下面一次
    const resTxt = r ? `回測 ${r.pass ? '✅' : '△'}：先到目標 ${rateS(r.win)}、隨機 ${rateS(r.rw)}（${esc(r.n)} 筆，${src}）` +
      (r.worse ? ' <b style="color:var(--warn)">比隨機差，不建議</b>' : '') +
      (r.rr_real != null ? `；實際賠率約 1：${Number(r.rr_real).toFixed(1)}` : '') : '回測：資料不夠';
    const body = isShortTW(x)
      ? `<div>彈到這裡：<b>減碼</b>（${esc(x.cond)}）</div><div>站回 ${fmt(x.stop)} 以上 → 這個壓力被突破，減掉的買回</div>`
      : `<div>進場：${esc(x.cond)}</div>
         <div>停損（多空線）<b>${fmt(x.stop)}</b>　目標 T1 <b>${fmt(x.t1)}</b>${x.t2 != null ? `、T2 ${fmt(x.t2)}` : ''}　賠率 1：${x.rr == null ? '—' : Number(x.rr).toFixed(1)}</div>`;
    return `<div class="wv-setup${su.main === x.id ? ' main' : ''}">
      <div class="t"><b style="color:${col}">${isShortTW(x) ? '⚠ 減碼區' : esc(x.title)}</b> <span class="wv-dim">${fmt(x.level)}（${pctS(x.dist_pct, 1)}）${x.lv_name ? '・' + esc(x.lv_name) : ''}</span>
        ${x.trend ? `<span class="wv-tag ${x.trend === '順勢' ? 'ok' : 'ng'}">${esc(x.trend)}</span>` : ''}${su.main === x.id ? '<span class="wv-tag main">主要</span>' : ''}</div>
      ${x.in_zone ? '<div><b>現在就在這區</b>：照下面的條件等收盤確認</div>' : ''}
      ${body}
      ${x.warn ? `<div class="wv-warn">⚠ ${esc(x.warn)}</div>` : ''}
      <div class="wv-why">${resTxt}</div></div>`;
  }
  function exitSteps(su) {
    const x = su.list.find(y => y.id === su.main && !isShortTW(y)) || su.list.find(y => !isShortTW(y) && y.rr != null && y.rr >= 1) || su.list.find(y => !isShortTW(y));
    if (!x) return '';
    const up = x.side > 0;
    const brk = up ? '跌破' : '漲過';
    const steps = [
      `進場後${brk} <b>${fmt(x.stop)}</b>（多空線）→ 出場，不凹單`,
      `到 T1 <b>${fmt(x.t1)}</b> → 先走一口、留一口`,
      `留的那口：防守拉到成本（約 ${fmt(x.entry)}），${up ? '跌回' : '漲回'}成本就走`,
      x.t2 != null ? `到 T2 <b>${fmt(x.t2)}</b> → 開始處理獲利；15 分收穩前${up ? '高' : '低'}才看更${up ? '上' : '下'}面` : 'T1 之後沒有下一個價位 → 留的那口用多空線慢慢拉',
      `目標之間的過渡${up ? '壓力' : '支撐'}不追；壓回「失速」、出現加速${up ? '往下' : '往上'} → 立刻改判（看下面的如果…就…）`,
    ];
    if (x.trend === '逆勢') steps.push('這筆是逆勢：小量、快進快出；反彈（逃命波）到 0.5～0.618 就分批出，不要過度歡樂');
    return `<div class="wv-exit"><div class="t">🚪 出場（她的寫法，代入「${esc(x.title)}」這筆）</div><ol>${steps.map(t => `<li>${t}</li>`).join('')}</ol></div>`;
  }
  function setupBlock(tf) {
    const su = setupsOf(tf), lm = lmOf(tf);
    if (!lm || !lm.setups) return '';
    if (!su) return `<div class="wv-h3">🎯 現在怎麼試單</div><div class="wv-dim">${esc(lm.setups.note || '這個週期先不給試單')}</div>`;
    const nu = (su.near || {}).up, nd = (su.near || {}).down;
    const near = `現價 <b>${fmt(S.price)}</b>：上面最近 ${nu ? `<b style="color:var(--up)">${fmt(nu.price)}</b>（${esc(nu.name)}，${pctS(nu.dist_pct, 1)}）` : '沒有價位'}、
      下面最近 ${nd ? `<b style="color:var(--down)">${fmt(nd.price)}</b>（${esc(nd.name)}，${pctS(nd.dist_pct, 1)}）` : '沒有價位'}`;
    return `<div class="wv-h3">🎯 現在怎麼試單 <span class="wv-dim">她的進出場拆解；${esc(T_().name)}</span></div>
      <div class="wv-near">${near}</div>
      ${su.note ? `<div class="wv-note">${esc(su.note)}</div>` : ''}
      <div class="wv-setups">${su.list.map(x => setupCard(x, su)).join('')}</div>
      <div class="wv-dim" style="margin-top:6px">△＝回測跟隨機差不多，只當紀律參考（停損明確、賠率夠才做）；系統照她的規則找的位置，不是她的實際下單。</div>
      <details class="wv-who"><summary>進場三種、出場步驟（她的寫法）</summary>
        <div class="wv-in">① 回測支撐，第一根壓下來不破前低再上車　② 彈到壓力壓回 → ${S.sym === 'TWII' ? '減碼（台指期才試空）' : '試空'}　③ 站上壓力、回測不破再追</div>
        ${exitSteps(su)}</details>`;
  }

  // B178 頂部一眼看懂（加權、台指期同一個樣子）：在哪裡（大標題＋一句）、三個價位、現在怎麼做一行、三個小膠囊（選擇權／持股／量）
  function apStat(k, it, c) {
    return !it || num(it.price) == null ? '' : `<div class="ap-stat ${c}"><div class="ap-k">${k}</div><div class="ap-v">${fmt(it.price, 0)}</div>
        <div class="ap-c">${esc(it.name || '')}${num(it.dist_pct) != null ? `<span>${it.dist_pct > 0 ? '+' : ''}${(+it.dist_pct).toFixed(1)}%</span>` : ''}</div>${it.act ? `<div class="ap-c2">${esc(it.act)}</div>` : ''}</div>`;
  }
  function volPv(tf) {
    const vx = volOf(tf);
    if (!vx || !vx.ok || !vx.has_vol) return '';
    const x = vx.partial && num(vx.partial.rv) != null ? vx.partial : vx.last && num(vx.last.rv) != null ? vx.last : null;
    return x ? `${x.rv.toFixed(1)} 倍・${x.label || ''}` : '';
  }
  function heroChips() {
    const out = [];
    const c0 = ((S.optoi || {}).contracts || [])[0];
    if (c0) out.push(['opt', '🧱', `地板 ${c0.floor ? fmt(c0.floor.k, 0) : '—'}・天花板 ${c0.ceiling ? fmt(c0.ceiling.k, 0) : '—'}`, `選擇權未平倉 ${c0.label}（千口 Put／Call，△）`]);
    const rg = (S.advice || {}).ok ? (S.advice.range || {}) : null;
    if (rg && rg.lo != null) out.push(['do', '💼', `持股 ${rg.lo}～${rg.hi}%`, (rg.why || []).join('；')]);
    const vp = volPv(st.tf);
    if (vp) out.push(['vol', '🔋', `量 ${vp}`, '這個週期的量是平常同時段的幾倍']);
    return out.length ? `<div class="ap-chips">${out.map(([k, ic, t, ti]) => `<button type="button" class="ap-chip" data-open-row="${k}" title="${esc(ti)}">${ic} ${esc(t)}</button>`).join('')}</div>` : '';
  }
  function heroHtml(o) {
    return `<div class="ap-hero">
        <div class="ap-eyebrow">${esc(o.eyebrow)}</div>
        <h1 class="ap-h1">${esc(o.title)}</h1>
        ${o.lead ? `<p class="ap-lead">${esc(o.lead)}</p>` : ''}
        <div class="ap-stats">${(o.stats || []).map(([k, it, c]) => apStat(k, it, c)).join('')}</div>
        ${o.act ? `<div class="ap-act" data-open-row="do"><span class="ap-act-k">現在怎麼做</span><div class="ap-act-v">${o.act}</div></div>` : ''}
        ${heroChips()}${o.sig || ''}</div>`;
  }

  // B177 台指選擇權未平倉（她 12/11「36,600～36,500 是破千口結算的地板」）：最近結算合約的千口 Put＝地板、千口 Call＝天花板（△）
  function optHtml(bare) {
    const w = S && S.optoi;
    if (!w || !(w.contracts || []).length) return '';
    const it = c => `<div class="ap-opt-c"><b>${esc(c.label)}</b><span>${c.floor ? `地板 <em class="dn">Put ${fmt(c.floor.k, 0)}</em> <small>${fmt(c.floor.oi, 0)} 口</small>` : '<small>下方沒有千口 Put</small>'}</span>`
      + `<span>${c.ceiling ? `天花板 <em class="up">Call ${fmt(c.ceiling.k, 0)}</em> <small>${fmt(c.ceiling.oi, 0)} 口</small>` : '<small>上方沒有千口 Call</small>'}</span></div>`;
    return `<div class="ap-opt" title="${esc(w.note || '')}"><div class="ap-opt-h">${bare ? '' : '🧱 選擇權未平倉 '}<small>${esc(String(w.date || '').slice(5).replace('-', '/'))} 收盤・千口＝≥${fmt(w.min_oi, 0)} 口・△</small></div>${w.contracts.map(it).join('')}</div>`;
  }

  function renderSummary() {
    const T = T_(), tf = st.tf;
    const nz = T.intra ? nestOf(tf) : null;
    const w = wv(deg());
    const p = plain(w.primary);
    const pre = S.sym === 'TX' ? '台指期・' : '';
    let head;
    const sub = [];
    if (nz && nz.ok && nz.primary) {
      head = `${pre}${esc(T.name)}：<span class="path">${esc(nz.primary.path)}</span> <span class="wv-dim">${esc(trendTxt(nz.primary, nz))}</span>`;
      if (nz.primary.text) sub.push(esc(lastSeg(nz.primary.text)));
      if (nz.alternate) sub.push(`備選 <b>${esc(nz.alternate.path)}</b>（${esc(trendTxt(nz.alternate, nz))}）`);
      if (nz.tiers && nz.tiers.status) sub.push(`她的數法：${esc(nz.tiers.status.split('；')[0])} <a data-goto-tab="plan">看劇本 →</a>`);   // B102
    } else {
      head = `${pre}${esc(T.name)}：${p ? esc(p.title) : '結構不清楚，看價位梯就好'}`;
      if (p) sub.push(esc(p.meaning));
      const a = plain(w.alternate);
      if (a) sub.push(`備選：${esc(a.title)}`);
    }
    // B81：分 K 的多層浪名（她的寫法）跟週期按鈕的單層數浪方向不同 → 明講，以價位梯裁決
    const lrow = ((Array.isArray(S.ladder) ? S.ladder : []).find(r => r && r.tf === tf)) || {};
    if (nz && nz.ok && (nz.cur_dir === 1 || nz.cur_dir === -1) && (lrow.dir === 1 || lrow.dir === -1) && nz.cur_dir !== lrow.dir)
      sub.push(`<span class="wv-warn">⚠ 兩種數法方向不同：多層浪名這一小段${nz.cur_dir > 0 ? '往上' : '往下'}、單層數浪「${esc(lrow.title || '')}」${lrow.dir > 0 ? '往上' : '往下'}；以價位梯的價位裁決</span>`);
    const parents = T.intra ? [['日 K', 'small'], ['週 K', 'mid']] : st.tf === '1d' ? [['週 K', 'mid']] : [['大級', 'big']];
    sub.push('母級：' + parents.map(([nm, k]) => { const q = plain(wv(k).primary); return `${nm} <b>${q ? esc(q.title) : '結構不清楚'}</b>`; }).join('；'));
    const inote = st.tf === '15m' ? ((S.intra || {}).m15 || {}) : st.tf === '30m' ? ((S.intra || {}).m30 || {}) : st.tf === '60m' ? (S.intra || {}) : { ok: true };
    const intraNote = inote && inote.ok === false ? `<div class="wv-note">${esc(inote.note || '分 K 資料還不夠')}</div>` : '';
    // 三格：從價位梯挑（舊快照沒有價位梯 → 用撐壓、轉折點）
    const lm = lmOf(tf);
    let top = (lm && lm.top3) || null;
    if (!top) {
      const lv = (S.levels || {})[T.lv] || {}, k = (S.key || {})[T.lv];
      const z2 = (z, nm) => z ? { price: z.price, dist_pct: z.dist_pct, name: nm, act: '' } : null;
      top = { up: z2((lv.resistance || [])[0], '壓力'), down: z2((lv.support || [])[0], '支撐'), stop: k ? { price: k.price, dist_pct: k.dist_pct, name: k.kind, act: '' } : null };
    }
    // 操作建議、今天、風險、AI
    const a = S.advice || {};
    const rg = a.range || {};
    const lines = [];
    const sl = setupLine(tf);
    if (sl) lines.push(['🎯 試單', sl]);
    const vl = volLine(tf);
    if (vl) lines.push(['🔋 量能', vl]);
    if (a.ok) {
      const regime = ((S.context || {}).regime || {}).label;
      lines.push(['💡 操作', `<span class="wv-rg" title="${esc((rg.why || []).join('；'))}">建議持股 ${esc(rg.lo)}～${esc(rg.hi)}%</span>：${esc(String(a.headline || '').replace(/^建議持股[^：]*：/, ''))}` +
        (regime ? ` <span class="wv-dim">（總經：${esc(String(regime).replace(/^\S+\s/, ''))}${rg.bt ? `；方向調持股 回測 ${esc(rg.bt)}` : ''}）</span>` : '')]);
      const today = (a.lines || []).find(x => x.k === '今天' || x.k === '明天');
      if (today) lines.push([`🌙 ${esc(today.k)}`, esc(today.t)]);
      const risks = (a.risks || []).slice(0, 2);
      if (risks.length) lines.push(['⚠ 風險', esc(risks.join('；')), 'mh']);      // 手機先收起來（籌碼分頁有完整的）
    }
    const pr = panelData && panelData.result, mo = pr && pr.moderator;
    if (mo && mo.summary) {
      const sc = /多/.test(mo.stance || '') ? 'var(--up)' : /空/.test(mo.stance || '') ? 'var(--down)' : 'var(--muted)';
      const sm = String(mo.summary);
      lines.push(['🤖 AI', `<b style="color:${sc}">${esc(mo.stance || '')}</b>・${esc(sm.length > 70 ? sm.slice(0, 70) + '…' : sm)} <a data-goto-tab="ai">看討論 →</a>`, 'mh']);
    }
    // B108 她的結論卡（台指期）：現在位階、在哪個波形裡 → 怎麼做（照她的進出場推敲）；系統自己的數浪收到下面
    const hc = S.sym === 'TX' ? (((((S.nest || {})['60m'] || {}).tiers) || {}).card || null) : null;
    let herTop = '', herPlay = '', sigBox = '';
    if (hc) {
      const lab = t => { const k = String(t).indexOf('：'); return k > 0 && k <= 6 ? `<b class="lab">${esc(t.slice(0, k))}</b>：${esc(t.slice(k + 1))}` : esc(t); };
      herTop = `<div class="wv-head">📍 現在位階 <span class="wv-dim" style="font-size:.85rem;font-weight:400">她的數法（日線＋60 分）</span></div>
        <div class="wv-pos">${(hc.pos || []).map(t => `<div>${lab(t)}</div>`).join('')}${hc.shape ? `<div><b class="lab">波形</b>：<b>${esc(hc.shape)}</b></div>` : ''}</div>`;
      const sg = hc.signal, w = hc.watch || {};
      const wl = (xs, nm) => (xs || []).length ? `${nm} ${xs.slice(0, 3).map(x => fmt(x[0])).join('、')}` : '';
      const sigTxt = sg
        ? `✅ <b>訊號出現</b>（${esc(sg.label || '')} 那根 15 分 K）：刺過 <b>${fmt(sg.line)}</b>（${esc(sg.name)}）到 ${fmt(sg.tip)}、又收回 ${fmt(sg.close)} → 試${sg.side > 0 ? '多' : '空'}參考 <b>${fmt(sg.close)}</b> 附近、停損 <b>${fmt(sg.stop)}</b>（約 ${fmt(sg.risk)} 點）、先出一口 <b>${fmt(sg.t1)}</b>`
        : `⏳ 現在還沒有「刺穿又收回」的訊號。盯這幾條線：${[wl(w.short, '試空'), wl(w.long, '做多')].filter(Boolean).join('｜') || '—'}`;
      sigBox = `<div class="wv-sig${sg ? ' on' : ''}">${sigTxt}</div>`;
      herPlay = `<div class="wv-h3" style="margin:12px 0 4px">🎯 怎麼做 <span class="wv-dim" style="font-size:.85rem;font-weight:400">照她的進出場推敲；回測 △，只當紀律，不是她的實際下單</span></div>
        <ul class="wv-plays">${(hc.plays || []).map(x => `<li><span class="wv-pt ${esc(x.k)}">${esc(x.tag)}</span>${esc(x.t)}</li>`).join('')}</ul>
        ${stepsHtml(hc.steps, true)}
        <div class="wv-sig${sg ? ' on' : ''}">${sigTxt}</div>
        <div class="wv-sub">${[hc.exit, hc.flip].filter(Boolean).map(esc).join('<br>')}</div>`;
      const tv0 = (hc.tfs || {})[st.tf];                              // B126 切週期：週 K／60 分／30 分／15 分各自一張
      const tl0 = (tv0 && tv0.tiles) || hc.tiles;
      if (tl0) top = { up: tl0.up, down: tl0.down, stop: tl0.stop, her: true };
      const k = lines.findIndex(x => x[0] === '🎯 試單');
      if (k >= 0) lines.splice(k, 1);
    }
    const sysBox = !hc ? '' : `<details class="wv-who"><summary>她的方法怎麼來的、系統自己的數浪（${esc(T.name)}：${esc((nz && nz.ok && nz.primary && nz.primary.path) || (p && p.title) || '—')}）</summary>
        <div class="wv-sub">${esc(hc.method || '')}</div>
        <div class="wv-sub" style="margin-top:6px"><b>系統數浪</b>　${head}<br>${sub.join('<br>')}${sl ? `<br><b>系統價位梯的試單</b>　${sl}` : ''}</div></details>`;
    const V = hc && hc.views ? (hc.views[st.tf] || hc.views['1d']) : null;
    const hero = $('wv-hero');
    $('wv-sum-h').textContent = `這個週期・${S.sym === 'TX' ? '台指期' : '加權指數'} ${T.name}`;
    let rows;
    if (V) { const tp = threeParts(V, T, hc, lines, sysBox, intraNote); rows = tp.rows; hero.innerHTML = tp.hero; }   // B127 三段 → B165 Apple 風格 → B178 列
    else {
      // 加權（沒有她的卡）：系統數浪＋價位梯挑的三個價位，跟台指期同一個樣子
      const stopLab = !top.stop ? '' : top.stop_src === 'setup' ? '多空線' : top.stop_pos === 'before' ? '途中先遇到'
        : top.stop_same === 'down' ? '跌破後再看' : top.stop_same === 'up' ? '站上後再看' : '停損';
      const ttl = nz && nz.ok && nz.primary ? `${nz.primary.path}・${trendTxt(nz.primary, nz)}` : p ? p.title : '結構不清楚，看價位梯就好';
      const lead = nz && nz.ok && nz.primary ? lastSeg(nz.primary.text || '') : p ? p.meaning : '';
      const act = sl || (a.ok ? `建議持股 ${esc(rg.lo)}～${esc(rg.hi)}%：${esc(String(a.headline || '').replace(/^建議持股[^：]*：/, ''))}` : '');
      hero.innerHTML = heroHtml({ eyebrow: `${S.sym === 'TX' ? '台指期' : '加權指數'}・${T.name}・系統數浪`, title: ttl, lead,
        stats: [[top.stop_same === 'up' ? '上方（也是停損）' : '上方', top.up, 'up'], [top.stop_same === 'down' ? '下方（也是停損）' : '下方', top.down, 'dn'], [stopLab, top.stop, top.stop_same === 'down' ? 'dn' : top.stop_same === 'up' ? 'up' : 'st']],
        act });
      const pv = sl ? (/試多/.test(sl) ? '試多' : /試空/.test(sl) ? '試空' : /減碼/.test(sl) ? '減碼' : '') : '';
      rows = [
        apRow('do', '🎯', '怎麼進出場', `${pv}${pv && a.ok ? '・' : ''}${a.ok ? `持股 ${esc(rg.lo)}～${esc(rg.hi)}%` : ''}`,
          `<div class="wv-lines">${lines.map(([k, v]) => `<span class="k">${k}</span><span>${v}</span>`).join('')}</div>`),
        wave3Row(),
        forceRow(),
        optRow(),
        apRow('wave', '🌊', '數浪細節', esc(nz && nz.ok && nz.primary ? nz.primary.path : p ? p.title : ''),
          `<div class="wv-head">${head}</div><div class="wv-sub">${sub.join('<br>')}</div>${intraNote}`),
      ];
    }
    $('wv-sum').innerHTML = rows.filter(Boolean).join('');
    if (S.brief && S.brief.ok) {                                       // B192 上面已經有「一套」做法：下面這些是細節、跟著週期換
      $('wv-sum-h').textContent = `細節（點開才看、跟著週期換）・${S.sym === 'TX' ? '台指期' : '加權指數'} ${T.name}`;
      const dr = $('wv-sum').querySelector('[data-row="do"] .ap-rt');
      if (dr) dr.textContent = V ? '舊版：她的方法、各週期進出場' : '系統價位梯、持股建議';
    }
    $('wv-root').classList.toggle('ap-on', !!V);                       // B165 台指期（有她的卡）：隱藏重複的價位梯
    $('wv-rt-chart').textContent = '價位梯';
    $('wv-rt-plan').textContent = V ? '舊的劇本細節（11 月版本樹）' : '劇本：版本樹、如果…就…';
    $('wv-rv-vol').textContent = volPv(tf);
    const hiLite = (pv, on) => { $('wv-sum').querySelectorAll(`[data-p="${pv}"]`).forEach(e => e.classList.toggle('hi', on)); ckHi(pv, on); };
    $('wv-sum').querySelectorAll('.cmp-tbl tr[data-p], .ck-svg .lv-g').forEach(x => {
      x.addEventListener('mouseenter', () => hiLite(x.dataset.p, true));
      x.addEventListener('mouseleave', () => hiLite(x.dataset.p, false));
      x.addEventListener('click', () => { const on = !x.classList.contains('hi'); $('wv-sum').querySelectorAll('.hi[data-p]').forEach(e => hiLite(e.dataset.p, false)); if (on) hiLite(x.dataset.p, true); });
    });
    if (V && isOpen('ck')) drawCk();                                   // B144 可縮放、移動的 K 線（列收著就先不畫，點開才畫）
  }
  function forceRow() {                                                // B186 用戶 12/14「力道分析」：每段跟前一段比、B 的位置、等幅測距（回測 △）
    const F = S.force;
    if (!F || !(F.legs || []).length) return '';
    const lg = F.legs, last = lg[lg.length - 1], st = F.setup, nk = F.neck;
    const dw = x => x.d < 0 ? '跌' : '漲';
    const path = x => `${fmt(x.from, 0)}→${fmt(x.to, 0)}`;
    const rt = x => x.ratio == null ? '—' : `${Number(x.ratio).toFixed(2)} 倍`;
    const short = w => ({ '空方強': '空強', '多方強': '多強', '相等（盤整）': '盤整' })[w] || w;
    const val = st ? `${st.side}位置・${st.signals.length ? '出訊號：' + st.signals.join('、') : '等訊號'}` : `最新一段${last.done ? '' : '（還在走）'}：${last.who}`;
    const tbl = `<table class="wv-tbl fo-tbl"><tr><th>日期</th><th>這一段</th><th>點數</th><th>跟前一段比</th><th>誰強</th></tr>${lg.map(x =>
      `<tr${x.done ? '' : ' class="wv-now"'}><td>${md(x.d_from)}→${md(x.d_to)}${x.done ? '' : '（走中）'}</td><td>${path(x)}</td>
       <td style="color:${x.d < 0 ? 'var(--down)' : 'var(--up)'}">${dw(x)} ${fmt(x.pts, 0)}</td><td>${rt(x)}</td><td><b>${esc(short(x.who))}</b></td></tr>`).join('')}</table>`;
    const now = `最新一段${last.done ? '' : '（還在走）'}：${path(last)} ${dw(last)} ${fmt(last.pts, 0)} 點，是前一段${last.d < 0 ? '漲' : '跌'} ${fmt(last.prev_pts, 0)} 點的 ${rt(last)}＝${last.who}`;
    const stTxt = st ? `前一段${st.s < 0 ? '跌' : '漲'} ${fmt(Math.abs(st.A - st.P), 0)} 點、這段${st.s < 0 ? '反彈' : '拉回'} ${fmt(Math.abs(st.B - st.P), 0)} 點（${Math.round(st.ratio * 100)}%）＝${st.s < 0 ? '回漲的少、空方強' : '跌回的少、多方強'}；`
      + `今天在${st.s < 0 ? '反彈最高點' : '拉回最低點'} ${fmt(st.B, 0)} 附近（B 的位置）：${st.signals.length ? `出現${st.s < 0 ? '空' : '多'}方訊號 ${st.signals.join('、')}` : `還沒出${st.s < 0 ? '空' : '多'}方訊號`}；等幅目標 ${fmt(st.target, 0)}`
      : '現在不在 B 的位置（要等一段走完、反向彈回 3 成～9 成（3 成以下看盤整），到那一段的最高／最低點附近才看訊號）';
    const nkTxt = nk ? `${nk.kind}：頸線 ${fmt(nk.neck, 0)}（${md(nk.d_neck)}）、B 點${nk.s > 0 ? '低點' : '高點'} ${fmt(nk.extreme, 0)}（${md(nk.d_extreme)}${nk.extreme_done ? '' : '，還在走'}）`
      + ` → 第一目標 ${fmt(nk.t1, 0)}、第二目標 ${fmt(nk.t2, 0)}（頸線${nk.s > 0 ? '＋' : '－'}等幅）；現在${nk.state}` : '';
    return apRow('force', '💪', '力道分析', esc(val), `<div class="wv-dim">${esc(F.rule)}（${md(F.asof)} 收盤）</div>${tbl}
      <div class="wv-head" style="margin-top:10px">${esc(now)}</div>
      <div class="wv-sub"><b>B 的位置</b>　${esc(stTxt)}</div>
      ${nkTxt ? `<div class="wv-sub"><b>等幅測距</b>　${esc(nkTxt)}</div>` : ''}
      <div class="wv-dim" style="margin-top:8px">△ ${esc(F.bt)}</div>`);
  }
  function wave3Row() {                                                // B283 用戶 12/31「12 不做、純觀察，看力道，強才在 3 進場」：每個週期現在走到哪（△ 測過沒賺，只標位置）
    const W = S.wave3;
    if (!W || !(W.rows || []).length) return '';
    const sg = v => `<b style="color:${colorOf(v)}">${sgn(v)}</b>`;
    const pt = r => (r.pts || []).map(x => `${x.n} ${fmt(x.p, 0)}<small>（${esc(x.t)}）</small>`).join('、');
    const one = r => `<div class="w3-r${r.act === '條件符合' ? ' on' : ''}"><div class="w3-h"><b>${esc(r.name)}</b><span>${esc(r.now)}</span><i>${esc(r.act)}</i></div>
      ${r.act === '條件符合' ? `<div class="w3-p">現價進：停損 ${fmt(r.stop, 0)}（${fmt(r.risk, 0)} 點）、第一張 ${fmt(r.first, 0)}、跟第 1 浪一樣長 ${fmt(r.full, 0)}</div>` : ''}
      <div class="w3-w">${esc(r.why)}${r.ref && r.act !== '條件符合' && (r.wave === 1 || r.wave === 2) ? `（起點 ${fmt(r.ref, 0)}）` : ''}</div>${(r.pts || []).length ? `<details><summary>看價位</summary><div class="w3-w">${pt(r)}</div></details>` : ''}</div>`;
    const B = W.rows.filter(r => r.bt), A = W.all;
    return apRow('w3', '🔢', '各週期第幾浪', W.ok.length ? `${W.ok.map(esc).join('、')} 條件符合 △` : '都先觀察', `<div class="w3-top">△ <b>測過沒賺，先不要照這個下單。</b>第 1、2 浪只看；第 2 浪走完、力道又強，才輪到第 3 浪。</div>
      ${W.rows.map(one).join('')}
      <details class="w3-d"><summary>以前做起來怎樣</summary><table class="wv-tbl"><tr><th>週期</th><th>次數</th><th>力道強<br>每次</th><th>力道弱<br>每次</th><th>第 3 浪<br>還剩</th><th>停損</th></tr>
        ${B.map(r => `<tr><td>${esc(r.name)}</td><td>${r.bt.n}</td><td>${sg(r.bt.pts)}</td><td>${sg(r.bt.weak)}</td><td>${r.bt.left}</td><td>${r.bt.stop}</td></tr>`).join('')}</table>
        <div class="wv-dim">2020 年 6 月～2023 年，兩張單合計的平均點數，扣掉成本。「還剩」和「停損」是強、弱一起算的中間值。力道弱的也沒證明會賺，不是叫人改做弱的。日 K 只有 29 次，太少，不算。<br>看起來是因為：等第 2 浪確認走完，第 3 浪已經走掉一半多，剩下的比停損還短。</div></details>
      <details class="w3-d"><summary>怎樣算力道強</summary><div class="wv-dim">兩個都要有：第 1 浪比前一段長 1.1 倍以上、第 2 浪回不到第 1 浪的一半。停損放在第 2 浪終點再過去 10 點。</div></details>`);
  }
  function optRow() {                                                  // B177 → B178 選擇權未平倉一列
    const c0 = ((S.optoi || {}).contracts || [])[0];
    return c0 ? apRow('opt', '🧱', '選擇權未平倉', `地板 ${c0.floor ? fmt(c0.floor.k, 0) : '—'}・天花板 ${c0.ceiling ? fmt(c0.ceiling.k, 0) : '—'}`, optHtml(true) + `<div class="wv-dim" style="margin-top:8px">${esc(S.optoi.note || '')}</div>`) : '';
  }

  // B143 用戶 12/02「想要看到 K 線圖，比較好對照位置」：① 的價位梯旁邊畫這個週期的 K 線，價位梯每一列畫成一條橫線
  // （上方紅、下方綠、改判橘；其他：舊＝橘虛線、新＝紫虛線、新舊都有＝青虛線）；離 K 線太遠的價位釘在上下邊緣標箭頭
  const CK_N = { '15m': 100, '30m': 90, '60m': 80, '1d': 80, '1wk': 60 };
  const CK_TAG = { '上方': () => C.up, '下方': () => C.down, '改判': () => '#f59e0b', '出場': () => C.up, '停損': () => C.down, '進場': () => '#f59e0b' };   // B190 進場／停損／出場
  function ckColor(r) {
    if (r.tag && CK_TAG[r.tag]) return CK_TAG[r.tag]();
    return r.o.length && r.n.length ? '#2dd4bf' : r.o.length ? '#f59e0b' : '#a78bfa';
  }
  function candleSvg(src, rows, price, slim) {
    const bars = (src || []).filter(b => num(b.high) != null && num(b.low) != null).slice(-(CK_N[st.tf] || 80));
    if (bars.length < 5) return '';
    const W = slim ? 360 : 640, H = slim ? 340 : 400, L = 4, R = slim ? 100 : 128, TOP = 10, BOT = 22;
    const pw = W - L - R, ph = H - TOP - BOT;
    // 價位軸以價位梯為主（日 K 80 天跨太大、價位會擠成一條）：價位梯的價位＋現價＋最近 5 根；
    // 離現價特別遠的（超過 3/4 位距離的 1.8 倍）釘在上下邊緣標箭頭；超出範圍的 K 棒裁掉
    const ds = rows.map(r => Math.abs(r.p - price)).sort((a, b) => a - b);
    const far = ds.length >= 4 ? ds[Math.floor(ds.length * 0.75)] * 1.8 : Infinity;
    const core = rows.filter(r => Math.abs(r.p - price) <= far).map(r => r.p);
    const last5 = bars.slice(-5);
    let lo = Math.min(price, ...last5.map(b => +b.low), ...core);
    let hi = Math.max(price, ...last5.map(b => +b.high), ...core);
    const pad = (hi - lo) * 0.08 || 1;
    lo -= pad; hi += pad;
    const Y = v => TOP + (hi - v) / (hi - lo) * ph;
    const bw = pw / bars.length, cw = Math.max(1, bw * 0.62);
    const xr = L + pw;
    const cid = `ckc${st.tf}`;
    let g = `<defs><clipPath id="${cid}"><rect x="${L}" y="${TOP}" width="${pw}" height="${ph}"/></clipPath></defs>`
      + `<rect x="${L}" y="${TOP}" width="${pw}" height="${ph}" fill="rgba(148,163,184,.035)" rx="4"/><g clip-path="url(#${cid})">`;
    bars.forEach((b, i) => {
      const x = L + i * bw + bw / 2, up = +b.close >= +b.open, col = up ? C.up : C.down;
      const yo = Y(+b.open), yc = Y(+b.close), top = Math.min(yo, yc), h = Math.max(1, Math.abs(yo - yc));
      g += `<g opacity="${b.partial ? .5 : 1}"><line x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${Y(+b.high).toFixed(1)}" y2="${Y(+b.low).toFixed(1)}" stroke-width="1" style="stroke:${col}"/>`
        + `<rect x="${(x - cw / 2).toFixed(1)}" y="${top.toFixed(1)}" width="${cw.toFixed(1)}" height="${h.toFixed(1)}" stroke-width="1" style="fill:${up ? 'transparent' : col};stroke:${col}"/></g>`;
    });
    g += '</g>';
    // 時間刻度：4 個
    const tlab = t => typeof t === 'number' ? fmtTpe(t, { month: 'numeric', day: 'numeric' }) + ' ' + hm(t) : `${+String(t).slice(5, 7)}/${+String(t).slice(8, 10)}`;
    for (let k = 0; k < 4; k++) {
      const i = Math.round((bars.length - 1) * (k + 0.5) / 4);
      g += `<text x="${(L + i * bw + bw / 2).toFixed(1)}" y="${H - 6}" text-anchor="middle" class="ck-t">${esc(tlab(bars[i].time))}</text>`;
    }
    // 價位線＋右邊標籤（擠在一起的往下推開、用斜線連回去）
    const labs = [];
    rows.forEach(r => {
      const col = ckColor(r), inside = r.p >= lo && r.p <= hi;
      const y = inside ? Y(r.p) : r.p > hi ? TOP + 2 : TOP + ph - 2;
      // B143 用戶「不要過度混亂」：只有上方／下方／改判畫整條；其他只在右邊畫一小段，滑過表格那列才出現整條
      if (inside && r.tag) g += `<line class="lv-l" data-p="${r.p}" x1="${L}" x2="${xr}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke-width="1.6" opacity=".95" style="stroke:${col}"/>`;
      if (inside && !r.tag) g += `<line class="lv-l ghost" data-p="${r.p}" x1="${L}" x2="${xr}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke-width="1.4" stroke-dasharray="5 4" style="stroke:${col}"/>`
        + `<line class="lv-l" data-p="${r.p}" x1="${(xr - pw * 0.1).toFixed(1)}" x2="${xr}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke-width="1.4" opacity=".85" style="stroke:${col}"/>`;
      labs.push({ y, p: r.p, col, key: !!r.tag, txt: `${inside ? '' : r.p > hi ? '↑ ' : '↓ '}${fmt(r.p, 0)}${r.tag ? ' ' + r.tag : ''}` });
    });
    labs.push({ y: Y(price), p: 'now', col: C.accent, txt: `現在 ${fmt(price, 0)}`, now: true, key: true });
    g += `<line x1="${L}" x2="${xr}" y1="${Y(price).toFixed(1)}" y2="${Y(price).toFixed(1)}" stroke-width="1.2" stroke-dasharray="2 3" style="stroke:${C.accent}"/>`;
    labs.sort((a, b) => a.y - b.y);
    const GAP = 17, minY = TOP + 7, maxY = TOP + ph - 7;
    labs.forEach((a, i) => { a.ly = Math.max(a.y, minY, i ? labs[i - 1].ly + GAP : minY); });
    for (let i = labs.length - 1; i >= 0; i--) { const lim = i === labs.length - 1 ? maxY : labs[i + 1].ly - GAP; if (labs[i].ly > lim) labs[i].ly = lim; }
    labs.forEach(a => {
      const lx = xr + 10;
      const lead = Math.abs(a.ly - a.y) > 1 ? `<polyline points="${xr},${a.y.toFixed(1)} ${xr + 6},${a.ly.toFixed(1)} ${lx},${a.ly.toFixed(1)}" fill="none" stroke-width="1" opacity=".5" style="stroke:${a.col}"/>` : '';
      g += `<g class="lv-g${a.key ? '' : ' minor'}" data-p="${a.p}">${lead}`
        + (a.key ? `<rect x="${lx}" y="${(a.ly - 8).toFixed(1)}" width="${R - 12}" height="16" rx="4" style="fill:${a.now ? a.col : 'var(--card, var(--inset))'};stroke:${a.col}" stroke-width="1"/>` : '')
        + `<text x="${lx + (a.key ? 5 : 2)}" y="${(a.ly + 4).toFixed(1)}" class="ck-l${a.key ? '' : ' m'}" style="fill:${a.now ? '#fff' : a.col}">${esc(a.txt)}</text></g>`;
    });
    return `<svg class="ck-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(TF[st.tf].name)} K 線和價位梯的價位">${g}</svg>`;
  }

  // B144 用戶 12/02「線圖要可以縮小放大、移動；應該要置中，下面空白很多」：① 的 K 線改用 lightweight-charts
  // （滾輪／兩指縮放、拖曳移動、雙擊回到預設）。價位軸跟著畫面上的 K 棒自動縮放＋現價；上方／下方／改判離得不遠（不超過 K 棒範圍的一半）才拉進來，
  // 太遠的寫在圖下「圖外」。只有上方／下方／改判畫整條線，其他價位只在右邊價格軸標價，滑過表格那一列才出現整條。
  // CDN 載不到 → 留著 B143 的 SVG 靜態圖
  let ckPending = null, ckChart = null, ckLines = new Map(), ckLive = null;
  const ckView = {};                                                  // 每個商品＋週期記住縮放／移動到哪（快照更新重畫時還原）
  async function drawCk() {
    const P = ckPending, el = $('ck-lwc');
    if (!P || !el || !(await loadLWC()) || ckPending !== P || !el.isConnected) return;
    const LW = window.LightweightCharts;
    if (ckChart) { try { ckChart.remove(); } catch (e) { /* 已移除 */ } }
    ckLines = new Map();
    const intra = typeof (P.src[0] || {}).time === 'number';
    el.innerHTML = '';
    el.classList.add('live');
    const ch = LW.createChart(el, {
      autoSize: true,
      layout: { background: { type: 'solid', color: 'transparent' }, textColor: C.muted, fontSize: 12 },
      grid: { vertLines: { color: C.grid }, horzLines: { color: C.grid } },
      rightPriceScale: { borderColor: 'rgba(148,163,184,.2)', scaleMargins: { top: 0.08, bottom: 0.08 } },
      timeScale: { borderColor: 'rgba(148,163,184,.2)', rightOffset: 3, timeVisible: intra, secondsVisible: false,
                   tickMarkFormatter: intra ? ((t, type) => type <= 2 ? fmtTpe(t, { month: 'numeric', day: 'numeric' }) : hm(t)) : undefined },
      crosshair: { mode: 0 },
      handleScroll: { vertTouchDrag: false },                         // 手機：上下滑＝捲頁面，左右拖＝移動，兩指＝縮放
      localization: { priceFormatter: v => Math.round(v).toLocaleString('zh-TW'), ...(intra ? { timeFormatter: t => mdhm(t) } : {}) },
    });
    ckChart = ch;
    const keyRows = P.rows.filter(r => r.tag);
    const cs = ch.addCandlestickSeries({
      upColor: C.up, downColor: C.down, wickUpColor: C.up, wickDownColor: C.down, borderVisible: false,
      priceLineVisible: false, lastValueVisible: false,
      autoscaleInfoProvider: orig => {
        const r = orig();
        if (!r || !r.priceRange) return r;
        let lo = Math.min(r.priceRange.minValue, P.price), hi = Math.max(r.priceRange.maxValue, P.price);
        const base = (hi - lo) || 1;
        keyRows.forEach(k => { if (k.p < lo && lo - k.p <= base * 0.5) lo = k.p; if (k.p > hi && k.p - hi <= base * 0.5) hi = k.p; });
        return { priceRange: { minValue: lo, maxValue: hi }, margins: r.margins };
      },
    });
    const ckBars = P.src.filter(b => num(b.high) != null).map(b => ({ time: b.time, open: +b.open, high: +b.high, low: +b.low, close: +b.close,
      ...(b.partial ? { color: +b.close >= +b.open ? 'rgba(240,72,72,.5)' : 'rgba(34,197,94,.5)', wickColor: 'rgba(148,163,184,.6)' } : {}) }));
    cs.setData(ckBars);
    // B156 用戶 12/04「滑鼠移動到的地方，幫我放上開高低收四個價位」：左上角顯示滑到那根 K 棒的開高低收（沒滑時顯示最後一根）
    const ohlcEl = document.createElement('div');
    ohlcEl.className = 'ck-ohlc';
    el.appendChild(ohlcEl);
    const tKey = t => typeof t === 'object' && t ? `${t.year}-${t.month}-${t.day}` : String(t);
    const ckIdx = new Map(ckBars.map((b, i) => [tKey(b.time), i]));
    const showOhlc = i => {
      const b = ckBars[i];
      if (!b) { ohlcEl.innerHTML = ''; return; }
      const pc = i > 0 ? ckBars[i - 1].close : null, d = pc != null ? b.close - pc : null;
      const cc = v => v > 0 ? C.up : v < 0 ? C.down : C.muted;
      const tt = typeof b.time === 'number' ? mdhm(b.time) : String(b.time).slice(5).replace('-', '/');
      const v = (k, x) => `<span class="k">${k}</span><b style="color:${cc(pc != null ? x - pc : 0)}">${fmt(x, 0)}</b>`;
      ohlcEl.innerHTML = `<span class="k">${esc(tt)}</span>${v('開', b.open)}${v('高', b.high)}${v('低', b.low)}${v('收', b.close)}`
        + (d != null ? `<b style="color:${cc(d)}">${d > 0 ? '+' : ''}${fmt(d, 0)}（${d > 0 ? '+' : ''}${(d / pc * 100).toFixed(2)}%）</b>` : '');
    };
    showOhlc(ckBars.length - 1);
    ch.subscribeCrosshairMove(prm => {
      if (ckChart !== ch) return;
      const i = prm && prm.time != null ? ckIdx.get(tKey(prm.time)) : undefined;
      showOhlc(i != null ? i : ckBars.length - 1);
    });
    P.rows.forEach(r => {
      const col = ckColor(r);
      const base = r.tag ? { price: r.p, color: col, lineWidth: 2, lineStyle: 0, lineVisible: true, axisLabelVisible: true, title: r.tag }
        : { price: r.p, color: col, lineWidth: 1, lineStyle: 2, lineVisible: false, axisLabelVisible: true, title: '' };
      ckLines.set(String(r.p), { line: cs.createPriceLine(base), base });
    });
    const nowLine = cs.createPriceLine({ price: P.price, color: C.accent, lineWidth: 1, lineStyle: 1, axisLabelVisible: true, title: '現在' });
    // B157 用戶 12/04「價錢跟線圖現價怎麼對不上」：上面即時價每 15 秒、K 線圖跟著快照 2 分鐘才重畫 → 即時價來了就更新「現在」線和最後一根 K 棒
    const TFS = { '15m': 900, '30m': 1800, '60m': 3600 }[P.tf];
    ckLive = { ch, cs, nowLine, bars: ckBars, showOhlc, TFS, sym: P.sym, tf: P.tf };
    const n = P.src.length, def = { from: Math.max(0, n - (CK_N[P.tf] || 80)), to: n + 2 };
    const vk = `${P.sym}|${P.tf}`;
    ch.timeScale().setVisibleLogicalRange(ckView[vk] || def);
    ch.timeScale().subscribeVisibleLogicalRangeChange(r => { if (r && ckChart === ch) ckView[vk] = r; });
    el.ondblclick = () => { delete ckView[vk]; ch.timeScale().setVisibleLogicalRange(def); ch.priceScale('right').applyOptions({ autoScale: true }); };
    // 圖外的上方／下方／改判（照預設畫面算）
    const vis = P.src.slice(-(CK_N[P.tf] || 80));
    let lo = Math.min(P.price, ...vis.map(b => +b.low)), hi = Math.max(P.price, ...vis.map(b => +b.high));
    const base = hi - lo || 1;
    keyRows.forEach(k => { if (k.p < lo && lo - k.p <= base * 0.5) lo = k.p; if (k.p > hi && k.p - hi <= base * 0.5) hi = k.p; });
    const off = keyRows.filter(k => k.p < lo || k.p > hi).sort((a, b) => b.p - a.p);
    const oe = $('ck-off');
    if (oe) oe.innerHTML = off.length ? '圖外：' + off.map(k => `<b style="color:${ckColor(k)}">${k.p > hi ? '↑' : '↓'} ${fmt(k.p, 0)} ${esc(k.tag)}</b>`).join('　') + '（往上／下拖價格軸或縮小可以看到）' : '';
  }
  function ckTick(q) {
    const L = ckLive;
    if (!L || ckChart !== L.ch || !q || num(q.price) == null || L.sym !== st.sym) return;
    const px = +q.price, ts = +q.ts || Math.floor(Date.now() / 1000);
    try { L.nowLine.applyOptions({ price: px }); } catch (e) { return; }
    const i = L.bars.length - 1, b = L.bars[i];
    // 分 K：成交時間還在最後一根的時段裡才改那一根（跨到下一根就等快照重畫）；日 K、週 K 只改「現在」線
    if (!b || !L.TFS || typeof b.time !== 'number' || ts < b.time || ts >= b.time + L.TFS) return;
    const nb = { ...b, close: px, high: Math.max(b.high, px), low: Math.min(b.low, px) };
    L.bars[i] = nb;
    try { L.cs.update(nb); L.showOhlc(i); } catch (e) { /* 圖已重畫 */ }
  }
  function mainTick(q) {
    const L = mainLive;
    if (!L || !L.open || !candle || !S || !q || num(q.price) == null || L.sym !== st.sym || L.tf !== st.tf || L.sym !== S.sym) return;
    const px = +q.price, ts = +q.ts || Math.floor(Date.now() / 1000);
    const i = L.bars.length - 1, b = L.bars[i];
    if (!b) return;
    if (L.TFS) {
      if (typeof b.time !== 'number' || ts < b.time) return;
      if (ts >= b.time + L.TFS) {
        if (ts >= b.time + 2 * L.TFS) return;                          // 跳過不只一根（換盤、休市後）→ 等快照重畫
        const nb = { time: b.time + L.TFS, open: px, high: px, low: px, close: px };
        L.bars.push(nb);
        try { candle.update(nb); window.__wvLast = { ...nb, n: L.bars.length }; } catch (e) { /* 圖已重畫 */ }
        return;
      }
    }
    const nb = { ...b, close: px, high: Math.max(b.high, px), low: Math.min(b.low, px) };
    L.bars[i] = nb;
    try { candle.update(nb); window.__wvLast = { ...nb, n: L.bars.length }; } catch (e) { /* 圖已重畫 */ }
  }
  function ckHi(pv, on) {
    const x = ckLines.get(String(pv));
    if (!x) return;
    try { x.line.applyOptions(on ? { lineVisible: true, lineWidth: x.base.tag ? 3 : 2, lineStyle: x.base.tag ? 0 : 2 } : { lineVisible: x.base.lineVisible, lineWidth: x.base.lineWidth, lineStyle: x.base.lineStyle }); } catch (e) { /* 圖已重畫 */ }
  }

  // B127 用戶 11/25「版面太複雜，請優化」：① 現在位置、怎麼進出場 ② 可能劇本 ③ 圖跟詳細解說——三段都跟著週期換
  function threeParts(V, T, hc, lines, sysBox, intraNote) {
    const lab = t => { const k = String(t).indexOf('：'); return k > 0 && k <= 12 ? `<b class="lab">${esc(t.slice(0, k))}</b>：${esc(t.slice(k + 1))}` : esc(t); };
    const tl = V.tiles || {};
    const sg = hc.signal;
    const sig = sg ? `<div class="wv-sig on">✅ <b>訊號</b>（${esc(sg.label || '')} 15 分 K）：刺過 <b>${fmt(sg.line)}</b>（${esc(sg.name)}）又收回 ${fmt(sg.close)} → 試${sg.side > 0 ? '多' : '空'}，停損 <b>${fmt(sg.stop)}</b>、先出一口 <b>${fmt(sg.t1)}</b></div>` : '';
    const sc = (V.scen || []).map(v => `<div class="hv-sc${v.now ? ' now' : ''}">
        <div class="hv-sct">${esc(v.title)}${v.now ? ' <span class="mm-nowtag">現在</span>' : ''}</div>
        ${v.tag ? `<div class="hv-sctag">${esc(v.tag)}</div>` : ''}${(v.notes || []).map(t => `<div class="hv-scn">${esc(t)}</div>`).join('')}</div>`).join('');
    const G = S.engine || null;                                        // B132 引擎（新）
    const gl = G && G.by_tf ? (G.by_tf[st.tf] || G.by_tf['1d'] || []) : [];
    const engLabel = g => (g.notes || [])[0] || '';
    // B137 用戶 11/27「表格要更簡潔直觀、不要一堆 %、重複的資訊不要太多」：一張表＝價位｜距離｜舊（她）｜新（引擎）；
    // 上方／下方／改判直接標在那一列（不另外放三格）；只列這個週期附近的價位，最多 10 列
    const WIN = { '15m': 0.03, '30m': 0.04, '60m': 0.06, '1d': 0.12, '1wk': 0.25 }[st.tf] || 0.12;
    const price = S.price;
    const near = (a, b) => Math.abs(a / b - 1) <= 0.0015;
    const rowsCmp = [];
    const rowAt = p => { let r = rowsCmp.find(x => near(x.p, p)); if (!r) { r = { p, o: [], n: [], tag: '', act: '' }; rowsCmp.push(r); } return r; };
    const LB = tl.lab || {};                                            // B190：刺破又站回時三格改叫 進場／停損／出場
    [['up', LB.up || '上方'], ['down', LB.down || '下方'], ['stop', LB.stop || '改判']].forEach(([k, t]) => {
      const it = tl[k];
      if (!it || num(it.price) == null) return;
      const r = rowAt(+it.price);
      if (!r.tag) { r.tag = t; r.act = it.act || ''; }
      if (it.name && !r.o.includes(it.name)) r.o.push(it.name);
    });
    ((V.map || {}).lines || []).forEach(x => {
      if (num(x.p) == null || Math.abs(x.p / price - 1) > WIN) return;
      const nm = String(x.label || '').replace(/\s*[\d,]+$/, '');
      const r = rowAt(+x.p);
      if (nm && !r.o.includes(nm) && r.o.length < 2) r.o.push(nm);
    });
    gl.forEach(g => {
      if (Math.abs(g.p / price - 1) > WIN) return;
      const r = rowAt(g.p);
      const nm = engLabel(g);
      if (nm && !r.n.includes(nm) && r.n.length < 2) r.n.push(nm);
    });
    const ow0 = S.optoi && (S.optoi.contracts || [])[0];               // B177 選擇權千口地板／天花板也列進價位梯
    if (ow0) [['floor', 'Put'], ['ceiling', 'Call']].forEach(([k, nm]) => {
      const x = ow0[k];
      if (!x || Math.abs(x.k / price - 1) > WIN) return;
      const r = rowAt(+x.k), t = `選擇權 ${nm} ${fmt(x.oi, 0)} 口`;
      if (!r.o.includes(t)) r.o.push(t);
    });
    let keep = rowsCmp.filter(r => r.tag).concat(rowsCmp.filter(r => !r.tag).sort((a, b) => Math.abs(a.p - price) - Math.abs(b.p - price)));
    keep = keep.slice(0, 10).sort((a, b) => b.p - a.p);
    const dist = p => { const d = p - price; return `${d > 0 ? '+' : '−'}${fmt(Math.abs(d), 0)} 點・${(Math.abs(d) / price * 100).toFixed(1)}%`; };
    const TAGC = { '上方': 'up', '下方': 'dn', '改判': 'st', '出場': 'up', '停損': 'dn', '進場': 'st' };
    let nowDone = false;
    const nowRow = `<tr class="cmp-now"><td colspan="4">▶ 現在 ${fmt(price, 0)}</td></tr>`;
    const slim = window.innerWidth < 720;                              // 手機：兩欄（價位＋距離｜舊／新上下排）
    const nowRow2 = slim ? nowRow.replace('colspan="4"', 'colspan="2"') : nowRow;
    const cmpRows = keep.map(r => {
      let pre = '';
      if (!nowDone && r.p < price) { nowDone = true; pre = nowRow2; }
      const tg = r.tag ? `<span class="tg ${TAGC[r.tag]}">${r.tag}</span>` : '';
      const oTxt = r.o.length ? esc(r.o.join('、')) + (r.act ? `<small>${esc(r.act)}</small>` : '') : '';
      const nTxt = r.n.length ? esc(r.n.join('、')) : '';
      if (slim) return pre + `<tr data-p="${r.p}" class="${r.o.length && r.n.length ? 'both' : ''}"><td class="p">${fmt(r.p, 0)}${tg}<div class="dd">${dist(r.p)}</div></td>
        <td class="on">${oTxt ? `<div class="o"><i>舊</i>${oTxt}</div>` : ''}${nTxt ? `<div class="n"><i>新</i>${nTxt}</div>` : ''}</td></tr>`;
      return pre + `<tr data-p="${r.p}" class="${r.o.length && r.n.length ? 'both' : ''}"><td class="p">${fmt(r.p, 0)}${tg}</td>
        <td class="d">${dist(r.p)}</td>
        <td class="o">${oTxt || '<span class="wv-dim">—</span>'}</td>
        <td class="n">${nTxt || '<span class="wv-dim">—</span>'}</td></tr>`;
    }).join('') + (nowDone ? '' : nowRow2);
    const gtxt = G ? ((G.texts || {})[st.tf] || G.text || '') : '';
    const cmp = `<table class="cmp-tbl${slim ? ' slim' : ''}">${slim ? '<tr><th>價位</th><th>舊（照她寫的）／新（引擎自己算）</th></tr>'
      : '<tr><th>價位</th><th>距離</th><th>舊（照她寫的）</th><th>新（引擎自己算）</th></tr>'}${cmpRows}</table>
      ${G ? '<div class="cmp-foot">綠底＝新舊都有這條；新＝引擎只看轉折自己算，判方向回測跟亂猜差不多 △</div>' : ''}`;
    const ckSrc = (S.chart || {})[T.chart] || [];
    const ck = candleSvg(ckSrc, keep, price, window.innerWidth < 720);
    ckPending = ck ? { src: ckSrc, rows: keep, price, tf: st.tf, sym: S.sym } : null;
    const kName = /K$/.test(T.name) ? T.name : T.name + ' K';
    const ckBox = ck ? `<div class="ck-box"><div class="ck-h">${esc(kName)} 線＋價位梯<span class="wv-dim">　${window.innerWidth < 720 ? '兩指縮放、拖曳移動，點表格' : '滾輪縮放、拖曳移動、雙擊回到預設；滑過表格'}會標出那條線</span></div><div class="ck-lwc" id="ck-lwc">${ck}</div><div class="ck-off" id="ck-off"></div>
      <div class="ck-leg"><span style="--c:${C.up}">上方</span><span style="--c:${C.down}">下方</span><span style="--c:var(--orange)">改判</span><span class="s">其他價位只標在右邊價格軸（橘舊、紫新、青都有）</span></div></div>` : '';
    const gp = G && G.plans ? G.plans[st.tf] : null;                  // B134 引擎自己列的劇本（這個週期的轉折）
    const lineTxt = (x, nm) => x ? `<div class="hv-scl"><span>${nm}</span><b>${fmt(x[0], 0)}</b> ${esc(x[1] || '')}</div>` : '';
    const engPlan = !gp ? '' : `<div class="hv-sub-h eng">🤖 引擎（新）：${esc(gp.state || '')}<span class="wv-dim">　只看轉折自己列；「現在」＝價位站在哪一邊，不是預測 △</span></div>
      <div class="hv-scs eng n${(gp.scen || []).length}">${(gp.scen || []).map(v => `<div class="hv-sc eng${v.now ? ' now' : ''}">
        <div class="hv-sct">${esc(v.title)}${v.now ? ' <span class="mm-nowtag">現在</span>' : ''}</div>
        <div class="hv-sctag">${esc(v.tag || '')}</div>
        ${lineTxt(v.confirm, '確認')}${lineTxt(v.fail, '失效')}${lineTxt(v.target, '目標')}
        ${(v.notes || []).map(t => `<div class="hv-scn">${esc(t)}</div>`).join('')}</div>`).join('')}</div>
      <div class="hv-cf">${gp.common ? `<div class="mm-common eng">${esc(gp.common)}</div>` : ''}${gp.fork ? `<div class="mm-fork">${esc(gp.fork)}</div>` : ''}</div>`;
    const m0 = V.map || {};
    const m = gl.length ? { ...m0, lines: (m0.lines || []).concat(gl.filter(g => g.role && Math.abs(g.p / price - 1) <= WIN && !(m0.lines || []).some(x => near(x.p, g.p))).slice(0, 3)
      .map(g => ({ p: g.p, label: `引擎 ${engLabel(g)} ${fmt(g.p, 0)}`, kind: 'eng' }))) } : m0;
    const narrow = window.innerWidth < 720;
    const chart = !(m.path || []).length ? '' : narrow
      ? zigSvg(m.path, m.lines, 440, 360, 15, { right: 6, inline: true })
        + `<div class="mm-leg">${(m.lines || []).map(l => `<span class="${l.kind === 'eng' ? 'e' : l.kind.startsWith('up') ? 'u' : 'd'}${l.kind.endsWith('2') ? ' dot' : ''}">${esc(l.label)}</span>`).join('')}</div>`
      : zigSvg(m.path, m.lines, 760, 300, 15, { right: 175 });
    const other = lines.filter(x => !/試單|量能/.test(x[0]));            // B165 量能完整版在「量能與力道」卡，這裡不重複
    // B165 用戶 12/8「比較 Apple 官網的風格、功能重疊的合在一起」：頂部大標題＋三個大數字；一個區塊一件事；她 vs 引擎並排比較；
    // 原本的 ③（母圖＋詳細解說）併進「兩種看法」，詳細解說收進最下面
    const symName = S.sym === 'TX' ? '台指期' : '加權指數';
    const p0 = (V.plays || [])[0];
    const hero = heroHtml({ eyebrow: `${symName}・${T.name}・她的數法 vs 🤖 引擎`, title: m0.title || hc.shape || V.where || '', lead: V.where || '',
      stats: [[(tl.lab || {}).stop || '改判', tl.stop, 'st'], [(tl.lab || {}).down || '下方', tl.down, 'dn'], [(tl.lab || {}).up || '上方', tl.up, 'up']].sort((a, b) => !tl.lab ? ['上方', '下方', '改判'].indexOf(a[0]) - ['上方', '下方', '改判'].indexOf(b[0]) : 0),
      act: p0 ? `<span class="wv-pt ${esc(p0.k)}">${esc(p0.tag)}</span> ${esc(p0.t)}` : '', sig });
    const card = (v, eng) => `<div class="hv-sc${eng ? ' eng' : ''}${v.now ? ' now' : ''}">
        <div class="hv-sct">${esc(v.title)}${v.now ? ' <span class="mm-nowtag">現在</span>' : ''}</div>
        ${v.tag ? `<div class="hv-sctag">${esc(v.tag)}</div>` : ''}
        ${eng ? lineTxt(v.confirm, '確認') + lineTxt(v.fail, '失效') + lineTxt(v.target, '目標') : ''}
        ${(v.notes || []).map(t => `<div class="hv-scn">${esc(t)}</div>`).join('')}</div>`;
    const cf = (c, f, eng) => c || f ? `<div class="ap-cf">${c ? `<div class="mm-common${eng ? ' eng' : ''}">${esc(c)}</div>` : ''}${f ? `<div class="mm-fork">${esc(f)}</div>` : ''}</div>` : '';
    const herCol = `<div class="ap-col"><div class="ap-colh"><span class="hv-old">舊</span>她的看法<small>照她的貼文寫</small></div>
        ${(V.scen || []).map(v => card(v, false)).join('')}${cf(V.common, V.fork, false)}</div>`;
    const engCol = !G ? '' : `<div class="ap-col"><div class="ap-colh eng"><span class="hv-new">新</span>🤖 引擎<small>只看轉折自己算 △</small></div>
        ${gtxt ? `<div class="hv-who eng">${esc(gtxt)}</div>` : ''}
        ${gp ? (gp.scen || []).map(v => card(v, true)).join('') + cf(gp.common, gp.fork, true) : ''}</div>`;
    const gNow = gp && (gp.scen || []).find(v => v.now), hNow = (V.scen || []).find(v => v.now);
    const rows = [
      apRow('do', '🎯', '怎麼進出場', p0 ? esc(p0.tag) : '', `<ul class="wv-plays">${(V.plays || []).map(x => `<li><span class="wv-pt ${esc(x.k)}">${esc(x.tag)}</span>${esc(x.t)}</li>`).join('')}</ul>
        ${V.flip ? `<div class="wv-sub hv-flip">${esc(V.flip)}</div>` : ''}`),
      apRow('ck', '📈', 'K 線與價位梯', `${keep.length} 個價位`, `<div class="hv-grid${ck ? '' : ' one'}">${ckBox}<div class="hv-cmp">${cmp}</div></div>`),
      apRow('scen', '🧭', '她的看法 vs 引擎', esc([hNow && hNow.title, gNow && '引擎同向'].filter(Boolean)[0] || ''), `<div class="ap-cmp${G ? '' : ' one'}">${herCol}${engCol}</div>
        ${(m.path || []).length ? `<div class="mm ap-map"><div class="mm-title">${esc(m.title || '')}</div><div class="mm-sub">${esc(m.sub || '')}</div>${chart}
          <div class="mm-note">波浪標記皆為候選｜先辨認級數，再等市場裁決（△ 沒有回測）</div></div>` : ''}`),
      wave3Row(),
      forceRow(),
      optRow(),
      apRow('more', '📖', '完整解說・持股・系統數浪', '', `${(V.when || []).map(x => `<div class="mm-when">${esc(x)}</div>`).join('')}
          ${(V.detail || []).length ? `<ul class="hv-detail">${V.detail.map(x => `<li>${lab(x)}</li>`).join('')}</ul>` : ''}
          <div class="wv-lines more">${other.map(([k, v]) => `<span class="k">${k}</span><span>${v}</span>`).join('')}</div>
          <div class="wv-sub">${esc(hc.exit || '')}</div>${sysBox}${intraNote || ''}`),
    ];
    return { hero, rows };
  }

  // ── 📈 價位梯 ──
  function srcText(z) {
    const seen = new Set();
    const parts = [];
    for (const s of z.sources || []) {
      let t = s.label || '';
      const dm = t.match(/(\d{4})-(\d{2})-(\d{2})/);
      if (dm) t = t.replace(dm[0], `${+dm[2]}/${+dm[3]}`);
      t = t.replace(/^小級|^中級|^大級/, '').replace('整數關卡', '整數');
      if (seen.has(t)) continue;
      seen.add(t);
      parts.push(t);
      if (parts.length >= 3) break;
    }
    const more = (z.sources || []).length - parts.length;
    return parts.join('＋') + (more > 0 ? ` 等 ${z.sources.length} 個` : '');
  }

  function renderLmap() {
    const el = $('wv-lmap');
    const T = T_(), lm = lmOf(st.tf);
    const head = `<div class="wv-h3">🪜 價位梯 <span class="wv-dim">${S.sym === 'TX' ? '台指期・' : ''}${esc(T.name)}；每個價位寫站上／跌破代表什麼</span></div>`;
    const row = it => {
      const col = it.kind === 'key' ? 'var(--warn)' : it.side === 'up' ? 'var(--up)' : 'var(--down)';
      return `<tr><td class="n"><span class="p" style="color:${col}">${fmt(it.price)}</span><div class="wv-why">${pctS(it.dist_pct, 1)}</div></td>
        <td><div class="nm">${esc(it.name || '')}</div><div class="act">${esc(it.act || '')}</div>${it.vol ? `<div class="vh">${esc(it.vol)}</div>` : ''}
        ${it.src ? `<div class="src wv-hide-m">${esc(it.src)}</div>` : ''}</td></tr>`;
    };
    if (!lm || !lm.items) {     // 舊快照：照舊顯示撐壓表
      const lv = (S.levels || {})[T.lv] || {};
      const z2 = (z, side) => ({ price: z.price, dist_pct: z.dist_pct, side, kind: 'level', name: side === 'up' ? '壓力' : '支撐', act: '', src: srcText(z) });
      const ups = (lv.resistance || []).slice().reverse().map(z => z2(z, 'up')), dns = (lv.support || []).map(z => z2(z, 'down'));
      el.innerHTML = head + `<table class="wv-tbl wv-lm">${ups.map(row).join('')}<tr class="wv-now"><td colspan="2">現在 ${fmt(S.price, 0)}</td></tr>${dns.map(row).join('')}</table>`;
      return;
    }
    const ups = lm.items.filter(it => it.side === 'up'), dns = lm.items.filter(it => it.side === 'down');
    const tg = (lm.targets || []).map(t => `<b>${esc(t.t)} ${fmt(t.price)}</b>`).join('、');
    const notes = (((S.levels || {})[T.lv] || {}).note || []).map(n => `<div class="wv-note">${esc(n)}</div>`).join('');
    el.innerHTML = head + `
      ${tg ? `<div style="margin-bottom:6px">目標（現在這段方向）：${tg}</div>` : ''}
      <table class="wv-tbl wv-lm">
        ${ups.map(row).join('') || '<tr><td colspan="2" class="wv-dim">上方附近沒有系統價位</td></tr>'}
        <tr class="wv-now"><td colspan="2">▶ 現在 ${fmt(S.price, 0)}</td></tr>
        ${dns.map(row).join('') || '<tr><td colspan="2" class="wv-dim">下方附近沒有系統價位</td></tr>'}
      </table>${notes}
      <div class="wv-what">價位來自前高前低、均線、整數、費波那契、波浪目標、多層浪名的關卡和換數法價位、前一段走回幾成、成交密集區，0.15% 內併成一列。
        回測這些價位「守住」的機率跟隨便畫一條線差不多 △，當<b>參考點＋停損位置</b>；過渡壓力＝目標之間容易先震盪換手的地方（她的寫法）。
        <br>拿來進出場也回測過（B94）：加權 26 年、台指期 9 年、60 分 3 年，<b>沒有一種做法比隨便畫線好</b>。精確版（60 分、只做多：
        支撐區上緣買、壓力區下緣賣、支撐區下緣再 1 ATR 停損）3 年 638 筆勝率 61%、每筆 +8 點，小賺但遠輸給一直抱著；只做空全部是賠的。
        停損改成 100 點反而賠（目標太近）；改成<b>目標至少 2 倍停損＋月線上才做多＋等收盤站回才買</b>，3 年約 +1 萬點、最大回落約 1,900 點（B94c），
        但同樣距離隨便畫線也差不多——賺的是風報比和順勢，不是價位特別準。
        ——不要只因為「碰到支撐／壓力」就進場。</div>`;
  }

  // ── 📈 量能與力道 ──
  function renderVol() {
    const el = $('wv-vol');
    const T = T_(), vx = volOf(st.tf);
    const head = `<div class="wv-h3">🔋 量能與力道 <span class="wv-dim">${esc(T.name)}；${S.vol_unit === '口' ? '台指期口數' : '加權成交金額（億）'}</span></div>`;
    if (!vx) { el.innerHTML = head + '<div class="wv-dim">這份資料沒有量能（舊版快照），重新整理後就有</div>'; return; }
    if (!vx.ok || !vx.has_vol) {
      el.innerHTML = head + `<div class="wv-dim">${esc(vx.note || '這段沒有量的資料')}</div>` + (vx.leg ? `<div style="margin-top:6px">${vx.leg.mode === 'push' ? pushText(vx.leg) : corrText(vx.leg)}（量的那一項沒有資料）</div>` : '');
      return;
    }
    const la = vx.last || {}, pa = vx.partial;
    const qty = [];
    if (la.v != null) qty.push(`最後一根（${esc(la.t)}）${fmtV(la.v)}${num(la.rv) != null ? `，是平常同時段的 <b>${la.rv.toFixed(1)} 倍</b>（${esc(la.label)}）` : '（同時段資料不足，回補中）'}`);
    if (pa) {
      if (num(pa.est) != null) qty.push(`今天到目前 ${fmtV(pa.v)}，預估全天 <b>${fmtV(pa.est)}</b>${num(pa.rv) != null ? `＝平常的 <b>${pa.rv.toFixed(1)} 倍</b>（${esc(pa.label)}）` : ''}`);
      else if (pa.early) qty.push('進行中這根剛開始，還不判斷');
      else if (pa.v != null) qty.push(`進行中這根到目前 ${fmtV(pa.v)}${num(pa.rv) != null ? `，換算 <b>${pa.rv.toFixed(1)} 倍</b>（${esc(pa.label)}）` : ''}`);
    }
    const lg = vx.leg;
    let legBox = '';
    if (lg && lg.mode === 'push') {
      const up = lg.dir === 1, sg = lg.signals || {};
      const it = (k, on, txt) => `<li><span class="mk">${on === true ? '⚠️' : on === false ? '✅' : '⬜'}</span>${txt}</li>`;
      legBox = `<div class="wv-vbox${lg.verdict === 'last' ? ' warn' : ''}"><div class="t">💪 最後一推檢查（她：最後一推會漲幅縮小、量沒放大、動能背離、突破後站不住）</div>
        <div>${pushText(lg)} ${resTag('V2')}</div>
        <ul class="wv-chk">
          ${it('amp', sg.amp, `幅度：這段 ${num(lg.amp_ratio) == null ? '—' : lg.amp_ratio.toFixed(2)} 倍前一段（${sg.amp ? (up ? '漲幅縮小' : '跌幅縮小') : '沒有縮小'}）`)}
          ${it('vol', sg.vol, `量：這段平均 ${num(lg.vol_ratio) == null ? '—' : lg.vol_ratio.toFixed(2)} 倍前一段（${sg.vol == null ? '量的資料不夠' : sg.vol ? '沒有跟著放大' : '有跟著放大'}）`)}
          ${it('mom', sg.mom, `動能：${sg.mom == null ? '資料不夠' : sg.mom ? 'MACD 沒過前一個高點（背離）' : 'MACD 跟著創新高'}`)}
          ${it('hold', sg.hold, `站不站得住：${sg.hold ? `已經收回前${up ? '高' : '低'}以${up ? '下' : '上'}` : `還在前${up ? '高' : '低'}以${up ? '上' : '下'}`}${num(lg.retain) != null ? `，保留這段 ${(lg.retain * 100).toFixed(0)}%` : ''}`)}
        </ul><div class="wv-why">⚠️＝出現最後一推的跡象、✅＝沒有；≥3 項像最後一推、≤1 項像續推。V2b（突破後 3 根收回前高）${resTag('V2b')}</div></div>`;
    } else if (lg && lg.mode === 'corr') {
      legBox = `<div class="wv-vbox${lg.mature ? '' : ' warn'}"><div class="t">⏳ 修正成熟度（她：回吐約 0.382、時間跟前段 1:1 → 具備修正結束的條件）</div>
        <div>${corrText(lg)}</div>
        <ul class="wv-chk">
          <li><span class="mk">${lg.space >= 0.362 ? '✅' : '⬜'}</span>空間：回了前一段（${fmt(lg.prev.from)} → ${fmt(lg.prev.to)}）的 ${num(lg.space) == null ? '—' : (lg.space * 100).toFixed(1) + '%'}　${resTag('V3')}</li>
          <li><span class="mk">${lg.time >= 0.8 ? '✅' : '⬜'}</span>時間：這段 ${fmt(lg.bars)} 根，前一段 ${fmt(lg.prev.bars)} 根（${num(lg.time) == null ? '—' : lg.time.toFixed(2)} 倍）</li>
          <li><span class="mk">${lg.vol_state === 'shrink' ? '✅' : lg.vol_state == null ? '⬜' : '⚠️'}</span>量：這段平均 ${num(lg.vol_ratio) == null ? '—' : lg.vol_ratio.toFixed(2)} 倍前一段（≤0.85 量縮＝健康、≥1.15 帶量）　${resTag('V4')}</li>
        </ul></div>`;
    }
    const br = (vx.breaks || []).slice().reverse().map(e => `<li>${esc(e.t)} ${e.kind === 'vol' ? '<b>帶量</b>' : e.kind === 'dry' ? '沒量' : '量普通'}${e.dir === 1 ? '站上' : '跌破'} ${fmt(e.level)}（前一個轉折${e.dir === 1 ? '高' : '低'}點；量 ${num(e.rv) == null ? '—' : e.rv.toFixed(1) + ' 倍'}）</li>`).join('');
    const zs = (vx.zones || []).map(z => `<li><b>${fmt(z.lo)}～${fmt(z.hi)}</b>（${z.by === 'vol' ? `${(z.share * 100).toFixed(0)}% 的量` : '停留最久'}）${z.mid > S.price ? '在上方＝壓力' : '在下方＝支撐'}</li>`).join('');
    el.innerHTML = head + `
      <div class="wv-vgrid">
        <div class="wv-vbox"><div class="t">📊 量</div>${qty.map(x => `<div>${x}</div>`).join('') || '<div class="wv-dim">—</div>'}</div>
        ${legBox || '<div class="wv-vbox"><div class="t">💪 力道</div><div class="wv-dim">轉折還不夠，算不出這段跟前一段的比較</div></div>'}
        <div class="wv-vbox"><div class="t">🚀 帶量突破／跌破 ${resTag('V1')}</div>${br ? `<ul class="wv-chk">${br}</ul>` : '<div class="wv-dim">最近沒有越過前一個轉折高低點</div>'}
          <div class="wv-why">帶量＝那根 ≥1.3 倍、沒量＝&lt;1.0 倍（她：「60 分帶量突破才升權」）；回測扣掉距離後帶量、沒量之後走勢差不多</div></div>
        <div class="wv-vbox"><div class="t">🧱 成交密集區 ${resTag('V5')}</div>${zs ? `<ul class="wv-chk">${zs}</ul>` : '<div class="wv-dim">—</div>'}
          <div class="wv-why">這段時間量最多的價位帶（她的「既有橫盤」）；回測碰到後先反彈的比例沒有比隨便一個價位帶好，當參考位置</div></div>
      </div>
      <details class="wv-who"><summary>ⓘ 量怎麼算、回測結果</summary>
        <div class="wv-what">相對量＝這根量 ÷ 之前 20 個交易日<b>同一時段</b>的平均（開盤、收盤量本來就大，要比同時段）；日 K／週 K＝÷ 前 20 根。
          ≥2 爆量、≥1.3 放量、≤0.7 量縮。加權用證交所每 5 秒成交統計（成交金額），台指期用口數。
          <ul>${['V1', 'V2', 'V2b', 'V3', 'V4', 'V5'].map(k => `<li>${esc(k)}：${esc(vres(k).text || '')}</li>`).join('')}</ul>
          ${esc((((S.research || {}).volume) || {}).note || '')}</div></details>`;
  }

  // ── 🧭 劇本 ──
  function treeHtml(nodes) {
    if (!nodes || !nodes.length) return '';
    return `<ul class="wv-tree">${nodes.map(n => `<li class="${n.now ? 'now' : ''}"><div class="row"><span class="lb">${esc(n.lab)}</span>${fmt(n.from && n.from.p)} → ${n.now ? `運行中（目前 ${fmt(n.to && n.to.p)}）` : fmt(n.to && n.to.p)}
      <span class="kd">${n.split ? esc(n.kind) : ''}${n.now ? ' ← 現在' : ''}</span></div>${treeHtml(n.subs)}</li>`).join('')}</ul>`;
  }

  function nestTreeBox(c, label, nz, alt) {
    if (!c) return '';
    const side = r => r.side === 'below' ? '跌破' : '漲過';
    const rules = (c.rules || []).map(r => `${side(r)} <b>${fmt(r.price)}</b>：${esc(r.why)}`).join('<br>');
    const tr = c.tree || {};
    return `<div class="wv-tree-box${alt ? ' alt' : ''}"><div class="hd">${label}<span class="path">${esc(c.path || '—')}</span><span class="wv-dim">${esc(trendTxt(c, nz))}</span></div>
      ${tr.from ? `<div class="wv-why">${esc(tr.kind || '')}：${fmt(tr.from.p)}（${esc(tr.from.t)}）起</div>` : ''}
      ${treeHtml(tr.subs) || `<div class="wv-dim">${esc(c.text || '')}</div>`}
      ${rules ? `<div class="wv-why" style="margin-top:6px;color:var(--warn)">換數法的價位：<br>${rules}</div>` : ''}</div>`;
  }

  function waveTreeBox(cnt, label, alt) {
    if (!cnt) return '';
    const p = plain(cnt);
    const L = cnt.labels || [];
    const nodes = [];
    for (let j = 1; j < L.length; j++) {
      nodes.push({ lab: (L[j].disp || L[j].label) + (L[j].tentative ? '?' : ''), from: { p: L[j - 1].p }, to: { p: L[j].p }, now: j === L.length - 1, split: false, subs: [] });
    }
    return `<div class="wv-tree-box${alt ? ' alt' : ''}"><div class="hd">${label}<span class="path">${esc(cnt.current || '')}</span></div>
      <div class="wv-why">${p ? esc(p.title) : '結構不清楚'}</div>${treeHtml(nodes)}
      ${num(cnt.invalid) != null ? `<div class="wv-why" style="margin-top:6px;color:var(--warn)">${cnt.invalid_side === 'below' ? '跌破' : '漲過'} ${fmt(cnt.invalid)} 這個劇本作廢</div>` : ''}</div>`;
  }

  // ── B102 劇本分頁精簡：一句話 → 關鍵價位梯（同價位合併）→ 版本 → 驗證清單 → 如果…就… → 紀律 → 細節（收合）──
  // 她每天的拆法（11/1 源頭兩種切組、11/2 兩種、11/3 細微脈動、11/4 兩道關卡、11/5 第一段落點、11/6 煞車區…）都還在，只是收進「細節」，
  // 同一個價位只在價位梯出現一次。
  const stTag = (ok, part) => ok ? '✅' : part ? '◐' : '⬜';
  const chipsOf = lv => (lv || []).map(x => `<span class="wv-chip">${esc(x[1])} <b>${fmt(x[0])}</b></span>`).join('');
  const lastSeg = t => { const s = String(t || '').split('→'); return s[s.length - 1].trim(); };
  const cutT = t => { const k = Math.min(...['（', '：', '→'].map(ch => String(t).indexOf(ch)).filter(x => x > 0)); return isFinite(k) ? String(t).slice(0, k) : String(t); };

  // 價位梯：把各區塊的價位收在一起，距離 ≤ max(30 點, 0.08%) 的併成一列（標籤合併），現價上下各列最近 6 個
  function ladderHtml(items, price) {
    const xs = items.filter(x => num(x.p) != null && Math.abs(x.p / price - 1) <= 0.06).sort((a, b) => b.p - a.p);
    if (!xs.length) return '';
    const tol = Math.max(30, price * 0.0008);
    const grp = [];
    xs.forEach(x => {
      const g = grp[grp.length - 1];
      if (g && g.hi - x.p <= tol) { g.lo = x.p; if (!g.labels.includes(x.label)) g.labels.push(x.label); g.key = g.key || x.key; }
      else grp.push({ hi: x.p, lo: x.p, labels: [x.label], key: !!x.key });
    });
    const up = grp.filter(g => g.lo > price), dn = grp.filter(g => g.hi <= price);
    const row = g => `<tr${g.key ? ' class="key"' : ''}><td class="p">${fmt(g.hi)}${g.hi - g.lo >= 1 ? `<span class="wv-dim">～${fmt(g.lo)}</span>` : ''}</td>
      <td>${g.labels.map(esc).join('、')}</td><td class="d">${pctS((g.hi + g.lo) / 2 / price * 100 - 100, 1)}</td></tr>`;
    const near = up.slice(-6).concat([null]).concat(dn.slice(0, 6));
    const far = up.slice(0, -6).concat(dn.slice(6));
    return `<table class="wv-tbl wv-lad">${near.map(g => g ? row(g) : `<tr class="wv-now"><td colspan="3">▶ 現在 ${fmt(price)}</td></tr>`).join('')}</table>
      ${far.length ? `<details class="wv-who"><summary>更遠的 ${far.length} 個價位</summary><table class="wv-tbl wv-lad">${far.map(row).join('')}</table></details>` : ''}`;
  }

  // B122 用戶 11/18：她的圖卡樣子——母圖（一條折線、每個轉折標價位和浪名、關鍵線）＋幾種發展並排的小圖＋共同事實／真正分歧
  function zigSvg(pts, lines, W, H, fs, opt) {
    opt = opt || {};
    const vals = pts.map(x => x.p).concat((lines || []).map(x => x.p));
    let lo = Math.min(...vals), hi = Math.max(...vals);
    const pad = (hi - lo) * 0.08 || 1;
    lo -= pad; hi += pad;
    const top = fs * 2.6, bot = fs * 2.6, left = fs * 0.8, right = opt.right || fs * 0.8;
    const X = i => left + (pts.length > 1 ? i * (W - left - right) / (pts.length - 1) : (W - left - right) / 2);
    const Y = v => top + (hi - v) / (hi - lo) * (H - top - bot);
    let out = '';
    const ty = {};                                                     // B137 右邊的文字錯開（不疊在一起）
    (lines || []).map((l, k) => [k, Y(l.p)]).sort((a, b) => a[1] - b[1]).reduce((prev, [k, yy]) => {
      const v = Math.max(yy, prev + fs * 1.05);
      ty[k] = Math.min(v, H - fs * 0.3);
      return v;
    }, -1e9);
    (lines || []).forEach((l, k) => {
      const c = l.kind === 'eng' ? 'var(--mm-eng, var(--purple))' : l.kind === 'up' || l.kind === 'up2' ? 'var(--mm-up)' : 'var(--mm-dn)';
      const y = Y(l.p).toFixed(1);
      out += `<line x1="${left}" x2="${W - right + fs * 0.4}" y1="${y}" y2="${y}" stroke-width="${l.kind === 'eng' ? 1 : 1.2}" stroke-dasharray="${l.kind === 'eng' ? '1 3' : l.kind.endsWith('2') ? '2 4' : '6 4'}" opacity="${l.kind === 'eng' ? '.9' : '.75'}" style="stroke:${c}"/>`
        + (opt.inline ? ''
                      : `<text x="${W - right + fs * 0.7}" y="${(ty[k] + fs * 0.35).toFixed(1)}" font-size="${fs * 0.82}" style="fill:${c}">${esc(l.label)}</text>`);
    });
    for (let i = 1; i < pts.length; i++) {
      const up = pts[i].p > pts[i - 1].p;
      out += `<line x1="${X(i - 1).toFixed(1)}" y1="${Y(pts[i - 1].p).toFixed(1)}" x2="${X(i).toFixed(1)}" y2="${Y(pts[i].p).toFixed(1)}" stroke-width="${fs * 0.2}" stroke-linecap="round"${opt.dash && i >= opt.dash ? ' stroke-dasharray="5 5"' : ''} style="stroke:${up ? 'var(--mm-legup)' : 'var(--mm-legdn)'}"/>`;
    }
    pts.forEach((q, i) => {
      const prev = pts[i - 1], next = pts[i + 1];
      const isHi = (prev ? q.p >= prev.p : true) && (next ? q.p >= next.p : !prev || q.p >= prev.p);
      const x = X(i), y = Y(q.p);
      const c = q.now ? 'var(--mm-now)' : 'var(--mm-pt)';
      out += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${fs * (q.now ? 0.42 : 0.3)}" fill="var(--bg, var(--inset))" stroke-width="${fs * 0.16}" style="stroke:${c}"/>`;
      if (opt.noPrice && !q.label) return;
      const t1 = opt.noPrice ? q.label : fmt(q.p), t2 = opt.noPrice ? '' : q.label;
      const anc = i === 0 ? 'start' : i === pts.length - 1 ? 'end' : 'middle';
      const dy1 = isHi ? -fs * (t2 ? 1.45 : 0.6) : fs * 1.35, dy2 = isHi ? -fs * 0.45 : fs * 2.4;
      out += `<text x="${x.toFixed(1)}" y="${(y + dy1).toFixed(1)}" text-anchor="${anc}" font-size="${fs}" font-weight="700" style="fill:${q.now ? 'var(--mm-now)' : 'var(--text)'}">${esc(t1)}</text>`;
      if (t2) out += `<text x="${x.toFixed(1)}" y="${(y + dy2).toFixed(1)}" text-anchor="${anc}" font-size="${fs * 0.78}" style="fill:${q.now ? 'var(--mm-now)' : 'var(--muted)'}">${esc(t2)}</text>`;
    });
    return `<svg class="mm-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img">${out}</svg>`;
  }
  function motherMap(m) {
    if (!m || !(m.path || []).length) return '';
    const vs = m.versions || [];
    return `<div class="mm">
      <div class="mm-tag">${esc(m.tag || 'T3 DAILY MOTHER MAP')} <span>她的數法・網站照價位算</span></div>
      <div class="mm-title">${esc(m.title)}</div><div class="mm-sub">${esc(m.sub || '')}</div>
      ${window.innerWidth < 720 ? zigSvg(m.path, m.lines, 440, 380, 15, { right: 6, inline: true })
          + `<div class="mm-leg">${(m.lines || []).map(l => `<span class="${l.kind.startsWith('up') ? 'u' : 'd'}${l.kind.endsWith('2') ? ' dot' : ''}">${esc(l.label)}</span>`).join('')}</div>`
        : zigSvg(m.path, m.lines, 760, 300, 15, { right: 175 })}
      ${vs.length ? `<div class="mm-q">— ${vs.length === 3 ? '接下來三種發展' : '兩種看法競爭'} —</div>
        <div class="mm-vs n${vs.length}">${vs.map(v => `<div class="mm-v${v.now ? ' now' : ''}">
          <div class="mm-vt">${esc(v.title)}${v.now ? ' <span class="mm-nowtag">現在</span>' : ''}</div>
          <div class="mm-vb">${zigSvg(v.pts, [], 260, 130, 15, { dash: 1, noPrice: true })}
          <div><div class="mm-vtag">${esc(v.tag)}</div>
          ${(v.notes || []).map(t => `<div class="mm-vn">${esc(t)}</div>`).join('')}</div></div></div>`).join('')}</div>` : ''}
      ${m.common || m.fork ? `<div class="mm-foot">${m.common ? `<div class="mm-common">${esc(m.common)}</div>` : ''}${m.fork ? `<div class="mm-fork">${esc(m.fork)}</div>` : ''}${(m.when || []).map(x => `<div class="mm-when">${esc(x)}</div>`).join('')}</div>` : ''}
      <div class="mm-note">波浪標記皆為候選｜先辨認級數，再等市場裁決（△ 沒有回測）</div></div>`;
  }

  // B110 她 11/15：往上三關、往下三道防線、接下來三種走法（結論卡和劇本分頁共用）
  function stepsHtml(st, open) {
    if (!st) return '';
    const zr = g => `<b>${fmt(g.lo)}${g.hi !== g.lo ? `～${fmt(g.hi)}` : ''}</b>`;
    const li = g => `<li>${zr(g)} <span class="wv-dim">${esc(g.name)}</span>　${esc(g.t)}</li>`;
    const dp = st.deep;
    return `<details class="wv-who"${open ? ' open' : ''}><summary>🚪 ${esc(st.src || '她')}的關卡：往上 ${st.up.length} 關${st.down.length ? `、往下 ${st.down.length} 道防線` : ''}</summary>
      <div class="wv-steps"><div><b style="color:var(--up)">⬆ 往上</b><ol>${st.up.map(li).join('')}</ol></div>
      <div><b style="color:var(--down)">⬇ 往下</b>${st.down.length ? `<ol>${st.down.map(li).join('')}</ol>` : ''}
        <div class="wv-deep">再下面 <b>${fmt(dp.a_low)}</b>、<b>${fmt(dp.lo)}${dp.hi !== dp.lo ? `～${fmt(dp.hi)}` : ''}</b><span class="wv-dim">（${dp.lv.map(x => esc(x[1])).join('、')}）</span>　${esc(dp.t || '')}</div></div></div>
      <div class="wv-sub"><b>現在</b>　${esc(st.now || '')}</div>
      <div class="wv-sub"><b>接下來三種走法</b><br>${(st.evo || []).map((t, i) => `${'①②③'[i]} ${esc(t)}`).join('<br>')}</div></details>`;
  }

  function planLevels(nz, lm) {
    const out = [];
    const core = t => String(t).replace(/^[^：]{1,8}：/, '').replace(/（[^）]*）/g, '').trim();   // 去掉前綴、括號說明再比
    const add = (p, label, key) => {
      if (num(p) == null) return;
      const same = out.find(x => Math.abs(x.p - p) < 1 && core(x.label) === core(label));
      if (same) { same.key = same.key || !!key; return; }              // 同一價位、同一個意思只留一個
      out.push({ p: Number(p), label, key: !!key });
    };
    const tz = nz && nz.tiers, e3 = tz && tz.ext3, pz = e3 && e3.paths;
    const up3 = pz && pz.layers[2].ok;
    if (tz) {
      (tz.gate1.lv || []).forEach(x => add(x[0], x[1]));
      ((tz.gate2 || {}).lv || []).forEach(x => add(x[0], x[1]));
      (((tz.gate2 || {}).band || {}).lv || []).forEach(x => add(x[0], x[1]));
    }
    if (e3) {
      add(e3.x, '3-1 低點（收復＝轉浪）', true);
      if (!up3) {
        e3.brakes.forEach(z => z.lv.forEach(x => add(x[0], `${z.name}：${x[1]}`)));
        add(e3.reb.f382, '3-3 的 0.382'); add(e3.reb.f5, '3-3 的 0.5');
      }
      if (e3.five) e3.five.shallow.lv.slice(0, 1).concat(e3.five.deep.lv).forEach(x => add(x[0], `第 5 段：${x[1]}`));
    }
    if (pz) {
      add(pz.c['0.618'], 'c＝0.618 倍 a'); add(pz.c['1.0'], 'c＝a 等幅'); add(pz.c['1.618'], 'c＝1.618 倍 a');
      if (pz.push && !pz.push.third) pz.push.zones.forEach(z => z.lv.forEach(x => add(x[0], `壓回${'①②③'[z.k - 1]}：${x[1]}`, z.k === (pz.push.where || 1))));
      if (pz.push && pz.push.third) {                                  // B104 第 (3) 浪啟動：守 (2) 低點、(3)／小 c 的量度
        add(pz.push.pull, '(2)／小 b 低點（要守）', true);
        add(pz.push.seq[5], '初推高點', true);
        const sb = pz.push.sub;
        if (sb && sb.done) {                                            // B107 她 11/12：5-1 結束、日線 5-2
          add(sb.top, '5-1 高點（5-2 起點）', true);
          add(sb.a_low, '5-2-A 低點', true);
          const fk = sb.fork;
          if (fk) {                                                     // B110 她 11/15：B 之後的三關、三道防線
            fk.legs.forEach(x => add(x.p, `5-2-C 的 C-${x.k}（主追蹤）`));
            fk.up.forEach(g => g.lv.forEach(x => add(x[0], `往上第 ${g.k} 關：${x[1]}`, true)));
            fk.down.forEach(g => g.lv.forEach(x => add(x[0], `往下第 ${g.k} 道防線：${x[1]}`, true)));
            fk.deep.lv.forEach(x => add(x[0], `母級共振區：${x[1]}`, true));
          } else if (sb.stage === '3') {
            (sb.t53 || []).forEach(x => add(x[0], `${x[1]}（僅參考）`));
            if (sb.end52 != null) add(sb.end52, '5-2 終點（跌破＝5-2 還沒完）', true);
          } else if (sb.stage === 'C') {                                // B112：C 段的量度（0.618、1、1.618 倍 A）
            (sb.c52 || []).forEach(x => add(x[0], x[1], true));
            if (sb.b_hi != null) add(sb.b_hi, '5-2-B 高點（站上＝C 段沒了）');
            if (sb.cleg) {                                              // B113 她 11/16：C 段的五腳、C-4 反彈、C-5 量度
              sb.cleg.legs.forEach(x => add(x.p, `5-2-C 的 C-${x.k}`, x.k >= 3));
              (sb.cleg.c4z || []).forEach(x => add(x[0], `C-4 反彈：${x[1]}`));
              (sb.cleg.t5 || []).forEach(x => add(x[0], x[1], true));
              (sb.cleg.gates53 || []).forEach(g => { add(g.lo, `5-3 第 ${g.k} 關：${g.name}`, true); if (g.hi !== g.lo) add(g.hi, `5-3 第 ${g.k} 關：${g.name}`, true); });
              if (sb.cleg.c5a != null) add(sb.cleg.c5a, sb.cleg.phase === 'ext' ? '前一個 C-5 低點（站回＝買點）' : 'C-5 低點', true);
            }
            if (sb.z786) { add(sb.z786.v, '第二層：5-1 的 0.786', true); if (sb.z786.near != null) add(sb.z786.near, '第二層：前波平台低點', true); }
          } else sb.b52.forEach(x => add(x[0], x[1]));
          sb.z52.forEach(z => { add(z.v, `5-2 大買點 ${z.r}`, true); if (z.near != null) add(z.near, `5-2 大買點 ${z.r}：前低`, true); });
        } else if (sb) {                                                // B105 大中小：(4) 回測區、(5) 目標
          add(sb.top3, '(3) 高點（候選結束點）', true);
          add(sb.z4['0.236'], '(4) 淺回 0.236', true); add(sb.z4['0.382'], '(4) 標準 0.382', true);
          sb.t5.forEach(x => add(x[0], `(5)：${x[1]}`, true));
        } else pz.push.targets.forEach(x => add(x[0], `(3)／小 c：${x[1]}`));
      }
      if (pz.next) {
        add(pz.next.proj, '新脈動小 (3) 目標', true);
        add(pz.next.from, '新脈動起點（最後壓回低點）', true);
        (pz.next.neck || []).forEach(x => add(x[0], `頸線：${x[1]}`, true));
      } else {
        add(pz.layers[0].defend, '這次壓回低點（要守）', true);
        pz.layers[0].zone.forEach(v => add(v, '站回區（前高→壓回低點 0.5～0.618）'));
      }
    }
    const GK = { 趨勢線: '60 分趨勢線', 轉強: '60 分前一個反彈高點', 轉弱: '60 分前一個回檔低點', 目標: '60 分第 3 段目標', 日線關卡: '日線第 (1) 段低點',
      分水嶺: '分水嶺', 生死線: '生死線', 前提: '60 分趨勢線', 第一關: '整段 0.382', 第二關: '整段 0.5～0.618', 失敗: '前低／前高' };
    ((nz && nz.gates) || []).forEach(g => add(g.price, GK[g.k] || g.k));
    return out;
  }

  function planChecks(nz) {
    const tz = nz && nz.tiers;
    if (!tz) return [];
    const e3 = tz.ext3, pz = e3 && e3.paths, d = tz.dir, sv = d < 0 ? '站穩' : '跌破';
    const out = [];
    let n = 0;
    if (pz) {
      const [L1, L2, L3] = pz.layers;
      if (!L3.ok) {                                                   // B103：升級以後第一、二層已經走過，不再列
        out.push({ p: L1.zone[1], ok: L1.ok, part: L1.part, t: `守住 ${fmt(L1.defend)}、${d < 0 ? '站回' : '跌回'} ${fmt(L1.zone[0])}～${fmt(L1.zone[1])}`, why: '壓回換手結束、拿回短線推進權' });
        out.push({ p: Math.max(L2.prev[1], L2.c618), ok: L2.ok, part: L2.part, t: `${sv}前高 ${fmt(L2.prev[1])} 和 ${fmt(L2.c618)}（c＝0.618 倍 a）`, why: '只是 3-4-c 的話會在這裡失速' });
      }
      out.push({ p: L3.hard, ok: L3.ok, part: L3.part, t: `${fmt(L3.gate)} 收盤接受、${sv} ${fmt(L3.hard)}（3-1 低點）`, why: '淘汰單純的 60 分 3-4、升級日線級反彈' });
      n = out.length;
      const nx = pz.next, nk = (nx && nx.neck) || [];
      if (nk.length) {
        const st = nx.neck_state || '';
        out.push({ p: nk[nk.length - 1][0], ok: /^站上/.test(st), part: /^在頸線區/.test(st), t: `${sv}撐壓互換頸線 ${fmt(nk[0][0])}～${fmt(nk[nk.length - 1][0])}`, why: '新脈動贏、頸線轉支撐' });
      }
    }
    const g1 = tz.gate1;
    out.push({ p: g1.far, ok: g1.passed, part: g1.touched, t: `${sv} ${fmt(g1.far)}（60 分第 (1) 段${d < 0 ? '低' : '高'}點，1、4 不重疊）`, why: `60 分這組在 ${fmt(tz.big.ext)} 走完五段` });
    if (tz.gate2) {
      const b = tz.gate2.band;
      out.push({ p: tz.gate2.price, ok: tz.gate2.passed, part: b && b.passed, t: `${sv} ${b ? `${fmt(b.lo)}～${fmt(b.hi)}` : fmt(tz.gate2.price)}（日線 C-1 ${d < 0 ? '低' : '高'}點）`, why: 'C-4 重疊 C-1＝沒有 C-5 破底，三段式修正完成；受阻轉弱＝提防 C-5' });
    }
    const a3 = (tz.fork || {}).a3;
    if (num(a3) != null && (a3 - tz.big.L1) * -d > 0) {               // B103 她 11/10：頸線 46,107（三段式大 A 的落點）
      const ok3 = (S.price - a3) * -d > 0;
      out.push({ p: a3, ok: ok3, part: false, t: `${sv} ${fmt(a3)}（三段式大 A 落點、頸線）`, why: '推翻 C-4 劇本，確立日線級新推升（或大 B 浪）' });
    }
    return out.slice(0, n).concat(out.slice(n).sort((a, b) => (a.p - b.p) * (d < 0 ? 1 : -1)));
  }

  function planRules(nz) {
    const skip = /^版本 [12]|^進場等第一根回測/;
    const seen = new Set();
    const xs = ((nz && nz.plan) || []).filter(x => !skip.test(x) && !seen.has(x) && seen.add(x)).slice(0, 5);
    const x = ((S && S.research) || {}).entry;
    if (x) xs.push(`回測（B99）：碰到區就掛單＝接刀，每區平均 ${pctS(x.knife)}；等低點出來、停損放低點下方比較好，但用哪種止穩訊號差不多 ${x.v2_vs_rand.verdict}`);
    const pc = ((S && S.research) || {}).pierce;
    if (pc) xs.push(`回測（B106）：她的「價位被刺穿、收回才進，停損放尖端外，三口分批」用網站 60 分價位做 ${pc.n} 筆，勝率 ${pc.win}%、每口 ${pc.pts_mean > 0 ? '+' : ''}${pc.pts_mean} 點（扣成本小賠），跟隨便畫線、隨便進場差不多 ${pc.vs_rand.verdict}；她挑哪條線、挑哪一次才是關鍵，程式學不到`);
    return xs;
  }

  function renderPlan() {
    const el = $('wv-plan');
    const T = T_(), tf = st.tf;
    const nz = T.intra ? nestOf(tf) : null;
    const ok = nz && nz.ok;
    const lm = lmOf(tf) || {};
    const price = S.price;
    const tz = ok ? nz.tiers : null, e3 = tz && tz.ext3, pz = e3 && e3.paths;
    // 1. 一句話
    const w = wv(deg());
    const P = ok ? (nz.primary || {}) : null, A = ok ? nz.alternate : null;
    const nowTxt = tz ? tz.status : ok ? `${P.path}：${lastSeg(P.text)}` : (plain(w.primary) || {}).title || '結構不清楚';
    const nx = pz && pz.next;
    const head = `<div class="wv-now-card"><b>現在</b>：${esc(nowTxt)}
      ${nx && nx.proj != null ? `<div>新脈動目標 <b>${fmt(nx.proj)}</b>（小 (3)），起點 <b>${fmt(nx.from)}</b> 要守</div>` : ''}</div>`;
    const pu = pz && pz.push;
    const zl = pu ? `<ul class="wv-chk">${pu.zones.map(z => `<li class="${pu.where === z.k ? (pu.third ? 'ok' : 'part') : ''}">${pu.where === z.k ? (pu.third ? '✅ ' : '◀ ') : ''}${'①②③'[z.k - 1]} <b>${esc(z.name.split('（')[0])}</b> ${fmt(z.hi)}～${fmt(z.lo)}<span class="wv-dim">（${z.lv.map(x => esc(x[1])).join('、')}）</span></li>`).join('')}</ul>` : '';
    const sb = pu && pu.sub;
    const z52t = z => `<span class="wv-chip">${z.r} <b>${fmt(z.v)}</b>${z.near != null ? `～<b>${fmt(z.near)}</b>` : ''}</span>`;
    const subBox = !sb ? '' : sb.done ? `<ul class="wv-chk">
        <li class="ok">✅ 5-1：(1) ${fmt(pu.seq[0])}→${fmt(pu.seq[5])}、(2) 橫台 ${fmt(sb.plat[0])}～${fmt(sb.plat[1])}、(3)(4)(5) 走到 <b>${fmt(sb.top)}</b><span class="wv-dim">（壓回跌破 (1) 高點 ${fmt(sb.limit[0])}：4 不能碰 1 → ${fmt(sb.top)} 就是 5-1 終點）</span></li>
        <li class="${sb.b_hi == null ? 'part' : 'ok'}">${sb.b_hi == null ? '◀' : '✅'} 5-2-A ${fmt(sb.top)}→<b>${fmt(sb.a_low)}</b>${sb.b_hi == null ? '<span class="wv-dim">（還在走）</span>' : ''}</li>
        ${sb.fork || sb.stage === '3'
          ? `<li class="ok">✅ 5-2-B 反彈到 <b>${fmt(sb.b_hi)}</b>${sb.fork ? '<span class="wv-dim">（候選終點）</span>' : ''}</li>`
          : `<li class="${sb.b_hi != null ? 'part' : ''}">${sb.b_hi != null ? '◀' : '⬜'} 5-2-B 反彈${sb.b_hi != null ? `（到 ${fmt(sb.b_hi)}）` : ''}：${sb.b52.length ? sb.b52.map(x => `<span class="wv-chip">${esc(x[1].split(' ').pop())} <b>${fmt(x[0])}</b></span>`).join('') : '<span class="wv-dim">A 走完才算</span>'}<span class="wv-dim">；最高多半壓在 0.618、不會過 ${fmt(sb.top)}</span></li>`}
        ${sb.stage === '3'
          ? `<li class="ok">✅ 5-2 在 <b>${fmt(sb.end52)}</b> 走完<span class="wv-dim">（最低 ${fmt(sb.pb)}）</span></li>
             <li class="part">◀ 5-3 啟動：站上 ${fmt(sb.top)}（最高 <b>${fmt(sb.hi53)}</b>）<span class="wv-dim">；要帶量突破、第一次回測踩穩才算數。量度（僅參考）：</span>${(sb.t53 || []).map(x => `<span class="wv-chip">${esc(x[1].split('＝').pop())} <b>${fmt(x[0])}</b></span>`).join('')}</li>`
          : sb.fork
          ? `<li class="part">◀ ${esc(sb.fork.main)}</li><li>⬜ ${esc(sb.fork.alt)}</li>`
          : `<li class="${sb.stage === 'C' ? 'part' : ''}">${sb.stage === 'C' ? `◀ 5-2-C 進行中（到 <b>${fmt(sb.c_low)}</b>）` : '⬜ 5-2-C'}：往下面三個大買點${(sb.c52 || []).length ? `<span class="wv-dim">；量度</span>${sb.c52.map(x => `<span class="wv-chip">${esc(x[1].split('＝').pop())} <b>${fmt(x[0])}</b>${sb.c_low != null && sb.c_low <= x[0] + 1 ? ' ✓' : ''}</span>`).join('')}` : ''}</li>`}</ul>
      ${sb.fork ? stepsHtml({ up: sb.fork.up, down: sb.fork.down, deep: { ...sb.fork.deep, t: '最後一腳的落底觀察區：到了等止穩才出手' }, evo: sb.fork.evo, now: sb.fork.now, src: '她 11/15' }, true) : ''}
      ${sb.cleg ? `<div class="wv-sub"><b>C 段的腳</b><span class="wv-dim">（她 11/16：${esc(sb.cleg.kind)} 5-2-C；照 60 分轉折切）</span>　${sb.cleg.legs.map(x => `<span class="wv-chip">C-${x.k} <b>${fmt(x.p)}</b></span>`).join('')}<br>${esc(sb.cleg.next)}${(sb.cleg.gates53 || []).length ? `<br><b>5-3 開啟要依序過關</b><span class="wv-dim">（她 11/17）</span>　${sb.cleg.gates53.map(g => `<span class="wv-chip">${'①②③'[g.k - 1]} <b>${fmt(g.lo)}${g.hi !== g.lo ? `～${fmt(g.hi)}` : ''}</b> ${esc(g.name)}</span>`).join('')}` : ''}</div>` : ''}
      <div>5-2 三個大買點<span class="wv-dim">（${fmt(pu.seq[0])}→${fmt(sb.top)} 的 0.382／0.5／0.618；個股、0050 分批，到了也要等止跌）</span>：${sb.z52.map(z52t).join('')}</div>
      ${sb.z786 && sb.stage === 'C' ? `<div>第二層<span class="wv-dim">（她 11/16：破四萬深層洗盤底座；0.786${sb.z786.near != null ? '＋前波平台低點' : ''}，跌破 0.618 才看這裡）</span>：<span class="wv-chip">0.786 <b>${fmt(sb.z786.v)}</b>${sb.z786.near != null ? `～<b>${fmt(sb.z786.near)}</b>` : ''}</span></div>` : ''}` : `<ul class="wv-chk">
        <li class="ok">✅ (1) ${fmt(pu.seq[0])}→${fmt(pu.seq[5])}、(2) 橫台 ${fmt(sb.plat[0])}～${fmt(sb.plat[1])}</li>
        <li class="${sb.pb == null ? 'part' : 'ok'}">${sb.pb == null ? '◀' : '✅'} (3) ${fmt(sb.launch)}→${fmt(sb.top3)}<span class="wv-dim">（候選結束點）</span></li>
        <li class="${sb.pb != null ? 'part' : ''}">${sb.pb != null ? '◀' : '⬜'} (4) 淺回 <b>${fmt(sb.z4['0.236'])}</b>（0.236）、標準 <b>${fmt(sb.z4['0.382'])}</b>（0.382）<span class="wv-dim">；不能碰 (1) 高點區 ${fmt(sb.limit[0])}～${fmt(sb.limit[1])}</span></li>
        <li>⬜ (5) 最後一推：${sb.t5.map(x => `<span class="wv-chip">${esc(x[1])} <b>${fmt(x[0])}</b></span>`).join('')}</li></ul>
      ${(sb.d52 || []).length ? `<div class="wv-dim">之後日線 5-2 壓回推敲（僅參考）：${sb.d52.map(x => `${x[0]} ${fmt(x[1])}～${fmt(x[2])}`).join('、')}</div>` : ''}`;
    const pushBox = !pu ? '' : pu.third
      ? `<div class="wv-sec">${sb && sb.done ? (sb.stage === '3' ? '🚀 5-2 走完、5-3 啟動' : '📉 5-1 結束、日線 5-2 修正') : `🚀 ${sb ? '推升的大中小' : '第 (3) 浪（或小 c）已啟動'}`} <span class="wv-dim">${sb && sb.done ? (sb.fork ? `她 11/15：${fmt(sb.b_hi)} 之後是 C 段的第 ${sb.fork.n} 腳，還是 B 還沒走完？兩種看法並列` : sb.stage === '3' ? `她 11/15：帶量突破 ${fmt(sb.top)}、第一次回測踩穩＝5-3` : `她 11/12：${fmt(sb.top)} 是 5-1 終點；5-2-A／B 拿來觀察，大買點分批`) : `初推 ${fmt(pu.seq[0])}→${fmt(pu.seq[5])} 小 5 段、壓回到 ${fmt(pu.pull)}（第 ${pu.where} 區）後再過高${sb ? '；她 11/11：第四大波完成、這是 5-1' : ''}`}</span></div>
        ${subBox || `<div>守住 <b>${fmt(pu.pull)}</b>（(2)／小 b 低點）推升結構就還在；量度：${pu.targets.map(x => `<span class="wv-chip">${esc(x[1])} <b>${fmt(x[0])}</b></span>`).join('')}</div>`}
        ${sb && sb.done ? '' : `<div class="wv-dim">守住 ${fmt(pu.pull)} 推升結構就還在；C-4 版本的小 c 不能重疊 C-1 低點，越過 C-1 低點、頸線＝真推升（看驗證清單）</div>`}
        <details class="wv-who"><summary>壓回三種區（她 11/10 傍晚）</summary>${zl}</details>`
      : `<div class="wv-sec">📉 接下來的壓回 <span class="wv-dim">她 11/10：${fmt(pu.seq[0])}→${fmt(pu.seq[5])} 是清楚的小 5 段（初推），壓回是三波整理、不會回到 ${fmt(pu.seq[0])}，整理完還有一段上攻</span></div>
        ${zl}<div class="wv-dim">現在：${esc(pu.state)}；實體跌破小 1 ${fmt(pu.seq[1])} 才往 ③，跌破起點 ${fmt(pu.seq[0])} 才算失敗</div>`;
    // 2. 價位梯
    const lad = ladderHtml(planLevels(ok ? nz : null, lm), price);
    // 3. 版本
    const kill = c => (c.rules || []).filter(r => !/這一小段的起點/.test(r.why)).slice(0, 1).map(r => `${r.side === 'below' ? '跌破' : '漲過'} ${fmt(r.price)} 作廢`).join('');
    const ver = ok
      ? [[P, '系統版本一'], [A, '系統版本二']].filter(x => x[0]).map(([c, nm]) => `<li><b>${nm} ${esc(c.path)}</b>：${esc(lastSeg(c.text))}${kill(c) ? `<span class="wv-dim">（${esc(kill(c))}）</span>` : ''}</li>`).join('')
      : [[w.primary, '主要劇本'], [w.alternate, '替代劇本']].filter(x => x[0]).map(([c, nm]) => `<li><b>${nm}</b>：${esc((plain(c) || {}).title || '')}${num(c.invalid) != null ? `<span class="wv-dim">（${c.invalid_side === 'below' ? '跌破' : '漲過'} ${fmt(c.invalid)} 作廢）</span>` : ''}</li>`).join('');
    const her = pz ? pz.paths.map(p => `<li${p.out ? ' class="out"' : ''}><b>她的路徑 ${esc(p.k)}</b>（${esc(p.name)}）</li>`).join('') : '';
    // 4. 驗證清單
    const checks = planChecks(ok ? nz : null);
    const chk = checks.length ? `<ul class="wv-chk">${checks.map(c => `<li class="${c.ok ? 'ok' : c.part ? 'part' : ''}">${stTag(c.ok, c.part)} ${esc(c.t)}<span class="wv-dim"> → ${esc(c.why)}</span></li>`).join('')}</ul>` : '';
    // 5. 如果…就…／三條路
    const dec = (lm.decision || []).map(d => `<li class="${d.side === 'up' ? 'up' : 'down'}"><b class="if">${esc(d.if)}</b> → ${esc(d.then)}</li>`).join('');
    const stp = lm.steps || {};
    const road = (arr, cls, title) => {
      if (!arr || !arr.length) return `<div class="wv-road ${cls}"><div class="t">${title}</div><div class="wv-dim">附近沒有系統價位</div></div>`;
      return `<div class="wv-road ${cls}${arr[0].ok ? ' cur' : ''}"><div class="t">${title}</div>${arr.map(s => `<div>${s.ok ? '✅' : '⬜'} ${esc(s.t)}</div>`).join('')}</div>`;
    };
    const rg = stp.range;
    const roads = `<div class="wv-roads">${road(stp.up, 'up', '📈 轉強（依序）')}
      <div class="wv-road${rg && rg.ok ? ' cur' : ''}"><div class="t">↔️ 繼續震盪</div>${rg ? `<div>${rg.ok ? '✅' : '⬜'} ${esc(rg.t)}</div>` : '<div class="wv-dim">—</div>'}</div>
      ${road(stp.down, 'down', '📉 轉弱（依序）')}</div>`;
    // 6. 紀律
    const rules = planRules(ok ? nz : null);
    // 7. 細節（收合）
    const det = planDetails(nz, w);
    el.innerHTML = `${setupBlock(tf)}
      <div class="wv-h3" style="margin-top:16px">🧭 劇本 <span class="wv-dim">${S.sym === 'TX' ? '台指期・' : ''}${esc(T.name)}；學 @fanny55520：先定母級、再列版本、用價位裁決</span></div>
      ${head}
      ${pushBox}
      ${lad ? `<div class="wv-sec">📍 關鍵價位 <span class="wv-dim">同一個價位只列一次；粗體列＝現在最該看的</span></div>${lad}` : ''}
      <div class="wv-sec">🔢 版本</div><ul class="wv-ver">${ver}${her}</ul>
      ${chk ? `<div class="wv-sec">✅ 驗證清單 <span class="wv-dim">一層一層過關（她的三層驗證＋兩道關卡）</span></div>${chk}` : ''}
      <div class="wv-sec">⚖️ 如果…就…</div>
      ${dec ? `<ul class="wv-dec">${dec}</ul>` : '<div class="wv-dim">附近沒有會讓數法改變的價位</div>'}
      ${chk ? `<details class="wv-who"><summary>🛣️ 三條路（轉強／震盪／轉弱的順序）</summary>${roads}</details>` : `<div class="wv-sec">🛣️ 三條路 <span class="wv-dim">轉強要依序過關、轉弱要依序跌破</span></div>${roads}`}
      ${rules.length ? `<div class="wv-sec">📌 操作紀律</div><ul class="wv-rules">${rules.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
      ${det ? `<details class="wv-who wv-det"><summary>📚 細節：她每天的拆法、母級定位、樹狀浪名（點開看）</summary>${det}</details>` : ''}`;
  }

  // 細節：原本一路加上去的方塊，收在一起（同樣的價位不再重複列 chip）
  function planDetails(nz, w) {
    const ok = nz && nz.ok;
    const parts = [];
    const P1 = (S.positioning || {})['1wk'], P2 = (S.positioning || {})['1d'];
    const same = P1 && P2 && JSON.stringify(P1.ruler) === JSON.stringify(P2.ruler);
    const pos = (same ? [{ ...P2, tf: '日 K／週 K（同一把母尺）' }] : [P1, P2]).filter(Boolean).map(x => `<div><b>${esc(x.tf)}</b>：${x.lines.map(esc).join('<br>')}</div>`).join('');
    if (pos) parts.push(`<div class="wv-pos"><div class="wv-dim">🗺️ 母級定位（她的日線定位）。母尺＝拿前一段大漲或大跌當一把尺，量現在走回幾成</div>${pos}</div>`);
    const big = S.big;                                                // B86 三種日線定位、B89 日線黃金切割
    if (big) parts.push(`<div class="wv-pos"><div class="wv-dim">🗺️ ${fmt(big.pts.h.p)} 起的下跌：三種日線定位（她 11/1）</div>
      ${big.scenarios.map((x, i) => `<div class="wv-big${big.favored === x.key || big.her === x.key ? ' fav' : ''}"><b>${i + 1}. ${esc(x.title)}</b>${big.favored === x.key ? ' <span class="wv-badge">週 K 主要</span>' : ''}${big.her === x.key ? ' <span class="wv-badge">她 11/11 看這個</span>' : ''}
        <div>${x.levels.map(v => `<span class="wv-lv${v.hit ? ' hit' : ''}">${v.hit ? '✅ ' : ''}${esc(v.label)} <b>${fmt(v.price)}</b></span>`).join('')}</div><div class="wv-dim">→ ${esc(x.after)}</div></div>`).join('')}
      ${big.mid ? `<div class="wv-big"><b>日線黃金切割</b>（${fmt(big.mid.from)}→${fmt(big.mid.to)}；0.5＝中線支撐）${big.mid.levels.map(v => `<span class="wv-lv${v.hit ? ' hit' : ''}">${esc(String(v.r))} <b>${fmt(v.price)}</b></span>`).join('')}</div>` : ''}</div>`);
    if (ok) {
      const tz = nz.tiers, e3 = tz && tz.ext3, pz = e3 && e3.paths;
      if (pz) parts.push(`<div class="wv-src"><div class="t">${fmt(pz.a[0])} 的級數身分：三條路徑（她 11/8）</div>
        <div class="wv-dim">反彈內部 a ${fmt(pz.a[0])}→${fmt(pz.a[1])}、b ${fmt(pz.b)}、c 走到 ${fmt(pz.c1)}、壓回 ${fmt(pz.c2)}</div>
        ${pz.paths.map(p => `<div${p.out ? ' class="out"' : ''}><b>路徑 ${esc(p.k)}</b>（${esc(p.name)}）：${esc(p.t)}</div>`).join('')}
        ${pz.lines.filter(x => /^升級以後|^初推|^壓回三種/.test(x)).map(x => `<div class="wv-dim" style="margin-top:4px">${esc(x)}</div>`).join('')}</div>`);
      if (e3) parts.push(`<div class="wv-src"><div class="t">延伸第 3 段（她 11/6）：${fmt(e3.x)} 只是 3-1、${fmt(e3.y)} 是 3-2</div>
        ${e3.brakes.map(z => `<div><b>${esc(z.name)}</b> ${fmt(z.lv[0][0])}～${fmt(z.lv[z.lv.length - 1][0])} ${({ in: '◐ 已進入', through: '✅ 已穿過', ahead: `⬜ 還差 ${fmt(z.gap)} 點` })[z.state] || ''}<div>${chipsOf(z.lv)}</div></div>`).join('')}
        <div>3-4 還是轉浪：${esc(e3.reb.now)}</div>
        ${e3.five ? `<div>第 5 段走完：淺 5 ${fmt(e3.five.shallow.lv[0][0])}～${fmt(e3.five.shallow.lv[1][0])}、深 5 ～${fmt(e3.five.deep.lv[e3.five.deep.lv.length - 1][0])}</div>` : ''}</div>`);
      if (tz) parts.push(`<div class="wv-src"><div class="t">兩道關卡（她 11/4）、第一段落點兩種看法（她 11/5）</div>
        <ul style="margin:4px 0 0 18px;padding:0">${tz.lines.filter((x, i) => i === 1 || /^第一段落點|^①|^②|^怎麼分/.test(x)).map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>`);
      parts.push(srcDetail(nz.source), pulseDetail(nz.pulses, nz), twoDetail(nz.two, nz), gateDetail(nz));
      parts.push(`<div class="wv-trees">${nestTreeBox(nz.primary, '版本一（主要）', nz, false)}${nestTreeBox(nz.alternate, '版本二（備選）', nz, true)}</div>
        <div class="wv-dim" style="margin-top:6px">起點 ${esc(nz.anchor.label)} ${fmt(nz.anchor.p)} → ${nz.dir < 0 ? '最低' : '最高'} ${fmt(nz.extreme.p)}（${esc(nz.extreme.label)}）；
          證據：${(nz.evidence || {}).trend ? '✅' : '⬜'} 越過趨勢線、${(nz.evidence || {}).f382 ? '✅' : '⬜'} 過 0.382${nz.merged ? `；併掉最小的 ${nz.merged} 段` : ''}</div>
        ${nz.third ? `<details class="wv-who"><summary>第三個候選：${esc(nz.third.path)}</summary>${nestTreeBox(nz.third, '版本三', nz, true)}</details>` : ''}`);
    } else {
      parts.push(`<div class="wv-trees">${waveTreeBox(w.primary, '主要劇本', false)}${waveTreeBox(w.alternate, '替代劇本', true)}</div>`);
      if (T_().intra && nz && !nz.ok) parts.push(`<div class="wv-note">${esc(nz.note || '多層浪名算不出來')}</div>`);
    }
    return parts.filter(Boolean).join('');
  }

  function srcDetail(src) {                                           // B86 她 11/1 源頭兩種切組
    if (!src || (!src.three && !src.five)) return '';
    const v = (x, nm) => x ? `<div><b>${nm}</b>：${esc(x.desc)}；目標 ${(x.targets || []).map(t => `${esc(t.label)} ${fmt(t.price)}`).join('、')}</div>` : '';
    return `<div class="wv-src"><div class="t">源頭兩種切組（她 11/1，從 ${fmt(src.from.p)} 整段看）</div>${v(src.three, '三段式')}${v(src.five, '五段式（威脅）')}</div>`;
  }
  function pulseDetail(pz, nz) {                                      // B89 她 11/3 三種細微脈動
    if (!pz || !pz.views) return '';
    return `<div class="wv-src"><div class="t">三種細微脈動（她 11/3；分水嶺 ${fmt(pz.end1)}、0.382 ${fmt(pz.f382)}）</div>
      ${pz.views.map(v => `<div><b>${esc(v.name)}</b>（${esc(v.fig)}）：${esc(v.now)} → ${esc(v.next)}</div>`).join('')}</div>`;
  }
  function twoDetail(tw, nz) {                                        // B87／B88 她 11/2 兩種
    if (!tw || !tw.one || !tw.two) return '';
    return `<div class="wv-src"><div class="t">這段的兩種（她 11/2）</div>
      <div><b>第一種 ${esc(tw.one.path)}</b>：${esc(String(tw.one.text || '').replace(/^[^：]*：/, ''))}</div>
      <div><b>第二種 ${esc(tw.two.path)}</b>：${esc(String(tw.two.text || '').replace(/^[^：]*：/, ''))}</div>
      ${(tw.judge || []).length ? `<ul style="margin:4px 0 0 18px;padding:0">${tw.judge.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}</div>`;
  }
  function gateDetail(nz) {                                           // B83／B85 分水嶺、生死線、版本 1／2 怎麼確認
    const gs = (nz.gates || []).filter(g => g.k === '分水嶺' || g.k === '生死線');
    const vl = (nz.plan || []).filter(x => /^版本 [12]/.test(x));
    if (!gs.length && !vl.length) return '';
    return `<div class="wv-src"><div class="t">分水嶺／生死線</div>${gs.map(g => `<div>🚦 ${esc(g.t)}</div>`).join('')}
      ${vl.length ? `<ul style="margin:4px 0 0 18px;padding:0">${vl.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}</div>`;
  }

  function renderTimeline() {
    const el = $('wv-tl');
    const nz = T_().intra ? nestOf(st.tf) : null;
    if (!nz || !nz.ok || !(nz.timeline || []).length) {
      keepOpen(el, `<summary>📅 浪名演變<span class="s">${T_().intra ? '這個週期還沒有紀錄' : '分 K（15／30／60 分）才有：每天收盤時系統怎麼數'}</span></summary>`);
      return;
    }
    const tl = nz.timeline.slice().reverse().map(r => `<tr class="${r.changed ? 'wv-chg' : ''}"><td class="n">${esc(r.label)}</td><td class="n">${fmt(r.price)}</td>
        <td><b>${esc(r.primary || '—')}</b>${r.alternate ? ` <span class="wv-dim">／${esc(r.alternate)}</span>` : ''}</td>
        <td class="wv-why">${r.changed ? '🔄 換數法：' + esc(r.why || '') : r.step ? '→ 照原本數法走到下一段' : ''}</td></tr>`).join('');
    const nchg = nz.timeline.filter(r => r.changed).length;
    keepOpen(el, `<summary>📅 浪名演變（${esc(T_().name)}，最近 ${nz.timeline.length} 天）<span class="s">每天收盤時系統只用那時候的資料怎麼數；換了 ${nchg} 次數法</span></summary>
      <div style="overflow-x:auto"><table class="wv-tbl" style="font-size:.9rem"><tr><th>時間</th><th>價格</th><th>主要／備選</th><th>變化</th></tr>${tl}</table></div>
      <div class="wv-why" style="margin-top:4px">她的貼文也是這樣一篇一篇改：同一個數法走到下一段是正常的；🔄 才是換數法（新的轉折讓原本的數法違規、證據成立、或分數被超過）。</div>`);
  }

  function renderRules() {
    const el = $('wv-rules');
    const nz = T_().intra ? nestOf(st.tf) : null;
    const others = ['intra15', 'intra30', 'intra', 'small', 'mid', 'big'].filter(k => k !== deg() && (S.waves || {})[k]).map(k => {
      const p = plain(wv(k).primary);
      return `<li>${DEG_NAME[k]}：${p ? esc(p.title) : '結構不清楚'}</li>`;
    }).join('');
    const mp = Object.values(S.waves || {}).map(v => v.maybe_pivot).filter(Boolean);
    keepOpen(el, `<summary>📖 她的操作紀律、波浪說明、其他級數<span class="s">第一根壓下來上車、多空線、走一口留一口、失速就換數法</span></summary>
      ${nz && nz.ok ? `<ul class="wv-plan">${(nz.plan || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
      ${mp.length ? `<div class="wv-note">📍 ${mp.map(esc).join('<br>📍 ')}</div>` : ''}
      <div class="wv-what"><b>波浪理論是什麼：</b>上漲常走 5 段（1、3、5 往上，2、4 回檔），之後修正走 3 段（A 跌、B 彈、C 跌）；
        修正也可能拉長成兩、三組三段（W-X-Y、W-X-Y-X-Z），或走 A-B-C-D-E 三角形；推進力道變弱時會走成楔形。
        多層浪名＝每一段再拆一層（推動拆 5 段、修正拆 3 段），寫成 C-1-4-b。程式學的是她的<b>框架</b>，學不到她看盤的判斷，所以候選都列出來、用價位裁決。
        <b>回測</b>：浪別之後的漲跌跟平常差不多；她的關卡站上 0.382 後先到 0.5 的比例 96%、隨機 94% → 當「劇本＋停損位置」△。
        照浪別自動進出也測過（B94d）：第 2 浪回 0.5～0.618 買、停損第 1 浪起點，第 4 浪、C＝A 也一樣寫死，60 分 3 年只做多 18 筆、−2,181 點，
        日 K 26 年也沒有比隨便挑好——程式數的浪不能直接當進場訊號。</div>
      <div class="wv-dim" style="margin-top:4px">其他級數：</div><ul class="wv-plan">${others}</ul>`);
  }

  function stateTag(s) {
    if (s == null) return '<span class="wv-st" style="color:var(--muted)">—</span>';
    const t = s > 0 ? '偏多' : s < 0 ? '偏空' : '中性';
    const bg = s > 0 ? 'rgba(240,72,72,.15)' : s < 0 ? 'rgba(34,197,94,.15)' : 'rgba(148,163,184,.15)';
    return `<span class="wv-st" style="background:${bg};color:${colorOf(s)}">${t}</span>`;
  }

  // ── 收起來的區塊（標題直接寫結論）──
  function keepOpen(el, html) {
    if (!el) return;
    const open = el.open;
    el.innerHTML = html;
    el.open = open;
  }

  function valText(r) {
    const v = num(r.value);
    if (v == null) return '—';
    switch (r.unit) {
      case 'pct': return pctS(v * 100);
      case 'z': return (v > 0 ? '+' : '') + v.toFixed(2) + ' 標準差';
      case 'lots': return sgn(v) + ' 口';
      case 'k': return sgn(v / 1e5, 1) + ' 億';
      case 'ratio': return (v > 0 ? '散戶淨多 ' : v < 0 ? '散戶淨空 ' : '') + (Math.abs(v) * 100).toFixed(1) + '%';
      case 'yi': return sgn(v, 0) + ' 億';
      default: return fmt(v, 2);
    }
  }

  function renderComposite() {
    const cp = S.composite;
    const el = $('wv-comp');
    if (!cp) { keepOpen(el, '<summary>🧭 期貨＋籌碼綜合研判<span class="s">資料暫缺</span></summary>'); return; }
    const H = cp.horizons || {};
    const dir = cp.dir || {};
    const head = Object.keys(H).map(h => `${H[h]} ${dir[h] && dir[h].score != null ? (dir[h].score > 0 ? '偏多' : dir[h].score < 0 ? '偏空' : '中性') : '不判斷'}`).join('、');
    const cell = (r, h) => {
      const c = (r.cells || {})[h];
      if (!c) return '<td class="wv-dim">—</td>';
      return `<td>${stateTag(c.state)} ${c.pass ? '<span class="wv-ok" title="回測通過">✅</span>' : '<span class="wv-ref" title="回測沒通過，只當參考">△</span>'}</td>`;
    };
    const rows = (cp.rows || []).map(r => `<tr><td><b>${esc(r.name)}</b><div class="wv-why">${esc(r.meaning)}</div></td>
      <td class="n">${valText(r)}<div class="wv-why">${esc(r.date && r.date.length >= 10 ? md(r.date) : (r.date || ''))}</div></td>
      ${cell(r, 'next')}${cell(r, 'w2')}${cell(r, 'm3')}</tr>`).join('');
    const rs = cp.research || {};
    keepOpen(el, `<summary>🧭 期貨＋籌碼綜合研判：${esc(head)}
        <span class="s">夜盤、正逆價差、外資期貨／選擇權、散戶小台、外資現貨、融資、費半，各自偏多偏空；只有 ✅（回測有效）的算進方向</span></summary>
      <div style="overflow-x:auto"><table class="wv-tbl"><tr><th>指標</th><th>現在</th><th>${esc(H.next || '隔天')}</th><th>${esc(H.w2 || '1～2 週')}</th><th>${esc(H.m3 || '1～3 個月')}</th></tr>${rows}</table></div>
      <div class="wv-what"><b>怎麼看：</b>「偏多／偏空」是現在的數值落在歷史的哪一段（例如散戶小台淨多太多，歷史上反而偏空）。
        ✅＝${esc(rs.is || '')} 找規律、${esc(rs.oos || '')} 驗證都有效；△＝驗證沒過，跟隨便猜差不多，<b>只當描述</b>
        （△ 的偏多偏空是市場一般的解讀，例如散戶太偏多→偏空、融資減少→籌碼乾淨偏多）。
        結論：<b>只有台指期夜盤、前一晚費半對「隔天」有效</b>；其他籌碼對隔天（扣掉夜盤已經反映的）、1～2 週、1～3 個月都沒有預測力。</div>`);
  }

  // o：unit 單位、nd 小數位、inv＝增加算偏空（借券：增加畫綠）、label 無障礙說明
  function spark(hist, o = {}) {
    const unit = o.unit || '億', nd = o.nd == null ? 1 : o.nd;
    if (!hist || hist.length < 2) return '';
    const W = 600, Hh = 70, n = hist.length, bw = W / n;
    const mx = Math.max(...hist.map(x => Math.abs(num(x.chg) || 0)), 1);
    const amts = hist.map(x => num(x.amt)).filter(v => v != null);
    const lo = Math.min(...amts), hi = Math.max(...amts);
    const bars = hist.map((x, i) => {
      const v = num(x.chg) || 0, h = Math.abs(v) / mx * (Hh / 2 - 2);
      const y = v >= 0 ? Hh / 2 - h : Hh / 2;
      return `<rect x="${(i * bw + 1).toFixed(1)}" y="${y.toFixed(1)}" width="${Math.max(1, bw - 2).toFixed(1)}" height="${Math.max(0.5, h).toFixed(1)}" opacity=".8" style="fill:${(v >= 0) !== !!o.inv ? C.up : C.down}"><title>${esc(md(x.date))} ${sgn(v, nd)} ${unit}（餘額 ${fmt(x.amt)} ${unit}）</title></rect>`;
    }).join('');
    const line = hi > lo ? hist.map((x, i) => `${(i * bw + bw / 2).toFixed(1)},${(Hh - 4 - ((num(x.amt) - lo) / (hi - lo)) * (Hh - 8)).toFixed(1)}`).join(' ') : '';
    return `<svg class="wv-spark" viewBox="0 0 ${W} ${Hh}" preserveAspectRatio="none" role="img" aria-label="${esc(o.label || '近 60 天融資每天增減')}">
      <line x1="0" y1="${Hh / 2}" x2="${W}" y2="${Hh / 2}" stroke="rgba(148,163,184,.3)" stroke-width="1"/>${bars}
      ${line ? `<polyline points="${line}" fill="none" stroke="#facc15" stroke-width="1.5" opacity=".9"/>` : ''}</svg>`;
  }

  function setTf(tf) {
    if (!TF[tf]) return;
    st.tf = tf; lsSet('wv_tf', st.tf);
    if (S) render();
  }

  function last10(rows) {
    if (!rows || !rows.length) return '';
    return `<table class="wv-tbl wv-m10" style="margin-top:10px"><tr><th>日期</th><th>融資餘額</th><th>增減</th><th>%</th></tr>
      ${rows.map(r => `<tr><td>${esc(md(r.date))}</td><td class="n">${fmt(r.amt)} 億</td>
        <td class="n" style="color:${colorOf(r.chg)};font-weight:700">${num(r.chg) == null ? '—' : sgn(r.chg, 1) + ' 億'}</td>
        <td class="n" style="color:${colorOf(r.pct)}">${pctS(r.pct)}</td></tr>`).join('')}</table>`;
  }

  // 大盤融資維持率（官方融資金額 ÷ 融資股票市值）。B114：這個算法比別的網站常見的（用融資成本估）高約 13%，
  // 別人說的 140%／130% 約等於這裡的 158%／147% → 顏色：紅＜150、橘＜158、黃＜165；紅線＝150%（11/06 急殺那天 150.3%）
  const MAINT_RED = 150;
  function maintBox(mt) {
    if (!mt || !mt.ok) return '';
    const col = v => v < MAINT_RED ? '#ef4444' : v < 158 ? '#f97316' : v < 165 ? '#eab308' : 'var(--fg)';
    const ser = (mt.series || []).filter(r => num(r.all) != null);
    let line = '';
    if (ser.length >= 2) {
      const W = 600, Hh = 60, vs = ser.map(r => r.all), lo = Math.min(...vs, MAINT_RED), hi = Math.max(...vs), bw = W / ser.length;
      const Y = v => Hh - 4 - (v - lo) / ((hi - lo) || 1) * (Hh - 8);
      const pts = ser.map((r, i) => `${(i * bw + bw / 2).toFixed(1)},${Y(r.all).toFixed(1)}`).join(' ');
      const dots = ser.map((r, i) => `<circle cx="${(i * bw + bw / 2).toFixed(1)}" cy="${Y(r.all).toFixed(1)}" r="5" fill="transparent"><title>${esc(md(r.date))} 整體 ${r.all}%（上市 ${r.twse}%、上櫃 ${r.tpex}%）</title></circle>`).join('');
      line = `<svg class="wv-spark" viewBox="0 0 ${W} ${Hh}" preserveAspectRatio="none" role="img" aria-label="大盤融資維持率走勢">
        <line x1="0" x2="${W}" y1="${Y(MAINT_RED).toFixed(1)}" y2="${Y(MAINT_RED).toFixed(1)}" stroke="#ef4444" stroke-dasharray="5 4" opacity=".6"/>
        <polyline points="${pts}" fill="none" stroke="#f97316" stroke-width="1.8"/>${dots}</svg>`;
    }
    return `<div style="margin-top:10px;padding-top:8px;border-top:1px dashed var(--border)">
      <div><b>🩸 大盤融資維持率 <span style="color:${col(mt.all)}">${mt.all}%</span></b>
        <span class="wv-dim">（${md(mt.date)}；上市 <b style="color:${col(mt.twse)}">${mt.twse}%</b>、上櫃 <b style="color:${col(mt.tpex)}">${mt.tpex}%</b>${num(mt.chg5) != null ? `；5 天 ${sgn(mt.chg5, 1)} 個百分點` : ''}；近 ${ser.length} 天最低 ${mt.low60}%）</span></div>
      ${line}
      <div class="wv-what">＝所有融資股票的市值 ÷ 官方融資金額（${fmt(mt.amt_yi)} 億，證交所＋櫃買公布，上市＋上櫃、含 ETF），<b>不是估的</b>。
        個股跌破 130% 會被追繳。<b>跟別的網站比要換算</b>：常見的「大盤融資維持率」多半用融資成本估、會比這裡低約 11%
        （11/16：這裡 157.6%、別的網站 139.7%；每天的漲跌幅兩邊一樣），別人說的 140% 約等於這裡的 158%。
        紅線＝150%（11/06 急殺、追繳很多的那天這裡是 150.3%）。只當描述、沒有回測。</div></div>`;
  }

  // B115 證交所台股儀表板：全市場整戶擔保維持率（上市＋上櫃、融資＋融券合併）、低於 130% 的戶數、補繳、處分（斷頭）
  function creditBox(cr) {
    if (!cr || !cr.ok) return '';
    const col = v => v < 150 ? '#ef4444' : v < 160 ? '#f97316' : v < 170 ? '#eab308' : 'var(--fg)';
    const ser = (cr.series || []).slice(-12).reverse();
    const hot = r => r.below >= 1000 || (r.exe || 0) >= 150;
    return `<div style="margin-top:10px;padding-top:8px;border-top:1px dashed var(--border)">
      <div><b>⚖️ 整戶擔保維持率 <span style="color:${col(cr.keep)}">${fmt(cr.keep, 2)}%</span></b>
        <span class="wv-dim">（${md(cr.date)}，證交所公布${num(cr.chg) != null ? `；比前一天 ${sgn(cr.chg, 2)} 個百分點` : ''}；近 60 天最低 ${fmt(cr.low, 2)}%）</span></div>
      <div>低於 130% 的 <b>${fmt(cr.below, 0)} 戶</b>${num(cr.mult) != null ? `<span class="wv-dim">（前 20 天平均的 ${cr.mult} 倍）</span>` : ''}、
        當天通知補繳 <b>${fmt(cr.call_yi, 2)} 億</b>、處分（斷頭）<b style="color:${(cr.exe || 0) >= 150 ? '#ef4444' : 'inherit'}">${fmt(cr.exe, 0)} 戶 ${fmt(cr.exe_yi, 2)} 億</b></div>
      <table class="wv-tbl" style="margin-top:4px"><tr><th>日期</th><th>整戶維持率</th><th>低於 130%（戶）</th><th>補繳（億）</th><th>處分（戶／億）</th></tr>
        ${ser.map(r => `<tr${hot(r) ? ' style="color:var(--orange)"' : ''}><td>${esc(md(r.date))}</td><td class="n" style="color:${col(r.keep)}">${fmt(r.keep, 2)}%</td>
          <td class="n">${fmt(r.below, 0)}</td><td class="n">${fmt(r.call_yi, 2)}</td><td class="n">${fmt(r.exe, 0)}／${fmt(r.exe_yi, 2)}</td></tr>`).join('')}</table>
      <div class="wv-what">證交所「台股儀表板」每天公布：全市場融資＋融券合併算（上市＋上櫃），所以比上面只算融資的維持率高。
        低於 130% 的戶數突然暴增、處分戶數上百＝斷頭潮（例：11/05、11/06）。只當描述、沒有回測。</div></div>`;
  }

  function renderMargin() {
    const m = S.margin || {};
    const el = $('wv-margin');
    if (!m.ok) { keepOpen(el, `<summary>💰 融資餘額<span class="s">${esc(m.note || '資料暫缺')}</span></summary>${maintBox(m.maint)}${creditBox(m.credit)}`); return; }
    const stk = m.streak > 0 ? `連增 ${m.streak} 天` : m.streak < 0 ? `連減 ${-m.streak} 天` : '';
    const yi = (v, nd = 0) => `<b style="color:${colorOf(v)}">${sgn(v, nd)} 億</b>`;
    keepOpen(el, `<summary>💰 融資餘額 ${fmt(m.amt)} 億<span class="wv-dim">（上市、含 ETF）</span>：${md(m.date)} ${sgn(m.chg1, 0)} 億${stk ? '，' + stk : ''}${m.maint && m.maint.ok ? `；大盤融資維持率 ${m.maint.all}%` : ''}${m.credit && m.credit.ok ? `；整戶 ${fmt(m.credit.keep, 1)}%、斷頭 ${fmt(m.credit.exe, 0)} 戶` : ''}
        <span class="s">5 天 ${sgn(m.chg5, 0)} 億、20 天 ${sgn(m.chg20, 0)} 億（${pctS(m.pct20, 1)}）；增加＝散戶加碼${m.pending ? '。' + esc(m.pending) : ''}</span></summary>
      <div class="wv-kv">
        <span class="k">餘額（${md(m.date)}）</span><span><b>${fmt(m.amt)} 億</b><span class="wv-dim">　證交所公布的上市融資金額（含 ETF；有的網站扣掉 ETF，會少約 300 億）</span></span>
        <span class="k">這一天</span><span>${yi(m.chg1, 1)}（${pctS(m.pct1)}）${stk ? `，<b>${stk}</b>` : ''}</span>
        <span class="k">5 天</span><span>${yi(m.chg5)}（${pctS(m.pct5)}）</span>
        <span class="k">20 天</span><span>${yi(m.chg20)}（${pctS(m.pct20)}）</span>
      </div>
      ${maintBox(m.maint)}
      ${creditBox(m.credit)}
      ${last10(m.last10)}
      ${spark(m.hist)}
      <div class="wv-dim" style="font-size:.84rem">柱子＝近 60 天每天增減（紅＝增加、綠＝減少，滑過看數字）；黃線＝餘額走勢</div>
      <div class="wv-what">融資＝散戶借錢買股票。<b>增加</b>代表散戶加碼（漲多時大增要小心過熱），<b>減少</b>代表散戶退場或斷頭。
        回測：融資 5 天、20 天的變化對大盤之後 1～4 週<b>沒有預測力</b>，只當描述。每天晚上 21:30 後更新。</div>`);
  }

  // B128 借券賣出餘額（證交所＋櫃買「信用額度總量管制餘額表」，只算普通股）：增加＝法人借股票來放空（偏空，畫綠）
  function sblTop(rows, title) {
    if (!rows || !rows.length) return '';
    return `<div style="margin-top:8px"><b>${title}</b>
      <table class="wv-tbl"><tr><th>股票</th><th>增減（張）</th><th>約（億）</th><th>餘額（張）</th></tr>
      ${rows.map(r => `<tr><td>${esc(r.sid)} ${esc(r.name)}<span class="wv-dim">${r.mkt === 'tpex' ? '（櫃）' : ''}</span></td>
        <td class="n" style="color:${colorOf(-r.chg)};font-weight:700">${sgn(r.chg, 0)}</td>
        <td class="n">${num(r.chg_yi) == null ? '—' : sgn(r.chg_yi, 2)}</td><td class="n">${fmt(r.bal, 0)}</td></tr>`).join('')}</table></div>`;
  }

  function renderSbl() {
    const b = S.sbl || {};
    const el = $('wv-sbl');
    if (!el) return;
    if (!b.ok) { keepOpen(el, `<summary>🔻 借券賣出餘額<span class="s">${esc(b.note || '資料暫缺')}</span></summary>`); return; }
    const stk = b.streak > 0 ? `連增 ${b.streak} 天` : b.streak < 0 ? `連減 ${-b.streak} 天` : '';
    const ch = (n, y) => `<b style="color:${colorOf(-n)}">${sgn(n, 0)} 張</b>${num(y) == null ? '' : `（約 ${sgn(y, 1)} 億）`}`;
    const amt = num(b.amt_yi) == null ? `${fmt(b.lots / 10, 0)} 萬張` : `${fmt(b.amt_yi, 0)} 億`;
    const hist = (b.series || []).slice(1).map(r => ({ date: r.date, chg: r.chg, amt: r.lots }));
    keepOpen(el, `<summary>🔻 借券賣出餘額 ${amt}<span class="wv-dim">（上市＋上櫃、普通股）</span>：${md(b.date)} ${sgn(b.chg1, 0)} 張${stk ? '，' + stk : ''}
        <span class="s">5 天 ${sgn(b.chg5, 0)} 張、20 天 ${sgn(b.chg20, 0)} 張；增加＝借股票來放空</span></summary>
      <div class="wv-kv">
        <span class="k">餘額（${md(b.date)}）</span><span><b>${fmt(b.lots, 0)} 張</b>${num(b.amt_yi) == null ? '' : `，約 <b>${fmt(b.amt_yi, 0)} 億</b>
          <span class="wv-dim">（上市 ${fmt(b.twse_yi, 0)} 億、上櫃 ${fmt(b.tpex_yi, 0)} 億；用收盤價換算${b.cover < 0.95 ? `，有收盤價的占 ${Math.round(b.cover * 100)}%` : ''}）</span>`}</span>
        <span class="k">這一天</span><span>${ch(b.chg1, b.chg1_yi)}${stk ? `，<b>${stk}</b>` : ''}<span class="wv-dim">　借券賣出 ${fmt(b.sell, 0)} 張、還券 ${fmt(b.ret, 0)} 張</span></span>
        <span class="k">5 天</span><span>${ch(b.chg5, b.chg5_yi)}</span>
        <span class="k">20 天</span><span>${ch(b.chg20, b.chg20_yi)}</span>
        <span class="k">ETF</span><span class="wv-dim">另有 ${fmt(b.etf_lots, 0)} 張（多半是避險、套利，沒算進上面）</span>
      </div>
      ${sblTop(b.up, '📈 這一天借券賣出增加最多')}
      ${sblTop(b.down, '📉 這一天回補（減少）最多')}
      ${spark(hist, { unit: '張', nd: 0, inv: true, label: '近 60 天借券賣出餘額每天增減' })}
      <div class="wv-dim" style="font-size:.84rem">柱子＝近 60 天每天增減（綠＝增加、偏空；紅＝減少、回補；滑過看數字）；黃線＝餘額（張）走勢</div>
      <div class="wv-what">借券賣出＝跟別人借股票來賣（放空），大多是外資、法人；<b>增加</b>＝放空加碼，<b>減少</b>＝買回來還（回補）。
        跟融券不一樣：融券是散戶向券商借。資料是證交所、櫃買的「信用額度總量管制餘額表」，每天晚上公布；金額＝餘額 × 收盤價，增減的金額用最新收盤換算。
        法人借券也可能是避險（例如手上有可轉債、權證要避險），不一定是看空。只當描述、沒有回測 △。</div>`);
  }

  function renderChips() {
    const ch = S.chips || {};
    const fc = S.fut_chips || {};
    const el = $('wv-chips');
    if (!ch.ok) { keepOpen(el, `<summary>🏦 籌碼<span class="s">${esc(ch.note || '籌碼資料暫缺')}</span></summary>`); return; }
    const streak = ch.f_streak > 0 ? `外資連買 ${ch.f_streak} 天` : ch.f_streak < 0 ? `外資連賣 ${-ch.f_streak} 天` : '外資今天沒動';
    const yi = v => `<b style="color:${colorOf(v)}">${fmt(v, 0)} 億</b>`;
    const pos = num(ch.fut_pct) == null ? '' : (ch.fut_pct < 0.2 ? '，在近一年偏空的位置' : ch.fut_pct > 0.8 ? '，在近一年偏多的位置' : '，在近一年中間的位置');
    const rr = num(fc.retail_ratio);
    keepOpen(el, `<summary>🏦 籌碼：${streak}，5 天合計 ${fmt(ch.f5, 0)} 億
        <span class="s">外資、投信、期貨、選擇權、散戶小台（回測：對之後 1～4 週沒有預測力，只當描述）</span></summary>
      <div class="wv-kv">
        <span class="k">外資今天</span><span>${yi(ch.f_net)}（${streak}）</span>
        <span class="k">外資 5 天／20 天</span><span>${yi(ch.f5)}／${yi(ch.f20)}</span>
        <span class="k">投信 5 天</span><span>${yi(ch.t5)}</span>
        <span class="k">外資台指期</span><span><b style="color:${colorOf(ch.fut_f_oi)}">${(ch.fut_f_oi || 0) < 0 ? '淨空單' : '淨多單'} ${fmt(Math.abs(ch.fut_f_oi || 0))} 口</b>
          <span class="wv-dim">（5 天${(ch.fut_chg5 || 0) > 0 ? '多單增加' : '空單增加'} ${fmt(Math.abs(ch.fut_chg5 || 0))} 口${pos}）</span></span>
        ${fc.ok ? `<span class="k">散戶小台</span><span><b style="color:${colorOf(rr)}">${rr >= 0 ? '淨多' : '淨空'} ${(Math.abs(rr) * 100).toFixed(1)}%</b>
          <span class="wv-dim">（${md(fc.date)}，1 天 ${pctS(num(fc.retail_chg1) == null ? null : fc.retail_chg1 * 100, 1)}；小台未平倉 ${fmt(fc.mtx_oi)} 口扣掉三大法人。散戶太偏多常被當反向指標）</span></span>
        <span class="k">外資選擇權</span><span><b style="color:${colorOf(fc.opt_f_bull)}">${(fc.opt_f_bull || 0) >= 0 ? '偏多' : '偏空'} ${fmt(Math.abs(fc.opt_f_bull || 0) / 1e5, 1)} 億</b>
          <span class="wv-dim">（未平倉：買買權＋賣賣權 − 買賣權 − 賣買權；1 天 ${sgn(num(fc.opt_chg1) == null ? null : fc.opt_chg1 / 1e5, 1)} 億）</span></span>` : ''}
      </div>
      <div class="wv-what">紅＝買超／偏多、綠＝賣超／偏空。外資連續大賣常讓人緊張，但回測這些籌碼對大盤之後 1～4 週的漲跌<b>沒有預測力</b>。融資在上面「💰 融資餘額」。</div>`);
  }

  function renderGlobal() {
    const g = S.global || {};
    const el = $('wv-global');
    const sox = (g.items || []).find(i => i.sym === 'SOX' && i.ok);
    const so = g.sox_overnight;
    const rows = (g.items || []).filter(i => i.ok).map(i => `<tr><td>${esc(i.name)}</td><td class="n" style="color:${colorOf(i.chg1)}">${pctS(i.chg1)}</td>
      <td class="n" style="color:${colorOf(i.chg20)}">${pctS(i.chg20, 1)}</td><td>${i.above_ma60 ? '<span style="color:var(--up)">季線上</span>' : '<span style="color:var(--down)">季線下</span>'}</td>
      <td class="n">${num(i.corr60) == null ? '—' : Number(i.corr60).toFixed(2)}</td></tr>`).join('');
    keepOpen(el, `<summary>🌏 國際：${sox ? `費半昨晚 ${pctS(sox.chg1)}、近 20 天 ${pctS(sox.chg20, 1)}、在${sox.above_ma60 ? '季線上' : '季線下'}` : '資料還沒進來'}
        <span class="s">台股最常跟著美國半導體（費半）走${so ? `；昨晚費半換算加權今天平均 ${pctS(so.tw_expect)}` : ''}</span></summary>
      <table class="wv-tbl"><tr><th>指數</th><th>昨天</th><th>20 天</th><th>趨勢</th><th>跟${S.sym === 'TX' ? '台指期' : '加權'}連動</th></tr>${rows}</table>
      ${g.sox_wave ? `<div class="wv-what"><b>費半的波浪：</b>${esc(g.sox_wave.text)}；支撐 ${(g.sox_wave.support || []).map(v => fmt(v)).join('、') || '—'}、壓力 ${(g.sox_wave.resistance || []).map(v => fmt(v)).join('、') || '—'}</div>` : ''}
      <div class="wv-what">「連動」＝近 60 天每天漲跌的相關係數，1 代表完全同步、0 代表沒關係。前一晚費半、台指期夜盤是回測<b>有效</b>的指標（只對隔天有用，對 1～4 週沒有）。</div>`);
  }

  function renderForecast() {
    const fc = S.forecast || {};
    const el = $('wv-fc');
    const r = (hz, nm) => {
      const x = fc[hz];
      return x ? `<tr><td>${nm}</td><td class="n">${rateS(x.p_up)}</td><td class="n">${fmt(x.lo_px)}～${fmt(x.hi_px)}</td></tr>` : '';
    };
    const h20 = fc.h20 || {};
    keepOpen(el, `<summary>📈 過去經驗：20 天後上漲 ${rateS(h20.p_up)}，八成落在 ${fmt(h20.lo_px)}～${fmt(h20.hi_px)}
        <span class="s">${S.sym === 'TX' ? '台指期 2017 年以來' : '26 年來'}任何一天之後的漲跌統計，換算成現在的點數（不是預測方向）</span></summary>
      <table class="wv-tbl"><tr><th>多久之後</th><th>上漲的機率</th><th>八成的情況落在</th></tr>${r('h5', '1 週（5 天）')}${r('h20', '1 個月（20 天）')}${r('h60', '3 個月（60 天）')}</table>
      <div class="wv-what">例：1 個月後「八成落在」＝過去每 10 次有 8 次 20 天後的指數在這個範圍內，可以拿來估「正常會震盪多大」。
        圖上勾「歷史範圍」會畫成灰色錐形（只有日 K）。</div>`);
  }

  function renderContext() {
    const c = S.context || {};
    const el = $('wv-ctx');
    const L = [];
    if (c.regime) L.push(['總經狀態', `${esc(c.regime.label)}（${md(c.regime.date)}）`, '下面總經面板七個因子的綜合判斷']);
    if (c.box) L.push(['均線格局', esc(c.box), '收盤在月線、100 日線上下的組合（宏爺的四種格局）']);
    if (c.mslope) L.push(['月線方向', `${pctS(c.mslope.slope)}・${esc(c.mslope.tier || '')}`, '月線每天變化的幅度（權證小哥的月線斜率）']);
    if (c.crash) L.push(['大跌買點', (c.crash.deep || []).length ? '<b style="color:var(--warn)">出現深跌訊號</b>' : `沒有（離 60 天高點 ${pctS(c.crash.dd * 100, 1)}，要 −15% 才算）`, '過去 5 次深跌，有 4 次之後 2～6 個月是賺的']);
    if (c.dist_day) L.push(['大盤出貨日', c.dist_day.dist_day ? '<b style="color:var(--warn)">今天是</b>' : '沒有', '研究發現不是賣出訊號（5 年 6 次之後都漲）']);
    const head = [c.regime ? esc(String(c.regime.label).replace(/^\S+\s/, '')) : '', c.box ? `格局${esc(c.box)}` : '',
                  c.crash ? ((c.crash.deep || []).length ? '有深跌訊號' : '沒有深跌訊號') : ''].filter(Boolean).join('、');
    keepOpen(el, `<summary>🧭 之前研究的訊號：${head || '—'}<span class="s">網站其他分頁研究過的大盤指標（看加權）</span></summary>
      <table class="wv-tbl">${L.map(([k, v, m]) => `<tr><td style="white-space:nowrap;color:var(--muted)">${k}</td><td>${v}<div class="wv-why">${m}</div></td></tr>`).join('')}</table>`);
  }

  function renderResearch() {
    const r = S.research || {};
    const el = $('wv-research');
    const hold = r.hold || {};
    const NAME = { pivot: '前高前低', pivot_k3: '近期高低點', fib: '費波那契回檔', target: '波浪目標價', ma20: '月線', ma60: '季線', ma120: '半年線', ma240: '年線', round: '整數關卡', multi: '多種重疊' };
    const rows = Object.entries(hold).map(([k, v]) => `<tr><td>${esc(NAME[k] || k)}</td><td class="n">${rateS(v.rate)}</td><td class="n">${rateS(v.placebo)}</td><td>${v.pass ? '✅' : '△ 差不多'}</td></tr>`).join('');
    keepOpen(el, `<summary>🔬 這些方法準不準？（加權 26 年＋台指期 2017 年起回測）<span class="s">結論：只有「前一晚費半」和「台指期夜盤」對隔天有效；費波那契、波浪、支撐壓力、轉折點、籌碼都跟隨便猜差不多；量能規則見下面 ✅／△</span></summary>
      <ul>${(r.summary || []).map(x => `<li>${esc(x)}</li>`).join('')}
        ${['V1', 'V2', 'V2b', 'V3', 'V4', 'V5'].map(k => `<li>量能 ${k}：${esc(vres(k).text || '')}</li>`).join('')}</ul>
      <table class="wv-tbl"><tr><th>價位種類</th><th>先反彈的機率</th><th>隨便畫線</th><th>結果</th></tr>${rows}</table>
      <div class="wv-what">「先反彈的機率」＝價格第一次碰到這個價位後，先反彈一段（約 1 天平均波動）的比例；跟「隨便挑同樣距離的價位」比。
        ✅ 要明顯比隨便畫線好、而且每個時期都一樣才算。${esc(r.data_end || '')} 為止，${esc(r.n_tests || '')} 個測試一起校正。
        <a href="/api/wave/report" target="_blank" rel="noopener">完整研究報告</a>・<a href="/api/wave/report?part=futures" target="_blank" rel="noopener">期貨＋轉折點研究</a></div>`);
  }

  // ── K 線圖（預設只畫：K 棒、月線、季線、轉折、浪別、最近 2 支撐＋2 壓力、轉折點）──
  function futureDays(last, n) {   // 全部用 UTC 算（本地時區 +8 時 toISOString 會少一天）
    const out = [];
    const [y, m, day] = last.split('-').map(Number);
    const d = new Date(Date.UTC(y, m - 1, day));
    while (out.length < n) {
      d.setUTCDate(d.getUTCDate() + 1);
      if (d.getUTCDay() !== 0 && d.getUTCDay() !== 6) out.push(d.toISOString().slice(0, 10));
    }
    return out;
  }

  function weekTime(bars, date) {
    for (const b of bars) if (b.time >= date) return b.time;
    return bars.length ? bars[bars.length - 1].time : date;
  }

  function barAt(bars, ts) {      // 分 K：轉折時間 → 圖上那根（30 分 K 用 60 分 K 的時間也對得到開頭那根）
    let best = null;
    for (const b of bars) { if (b.time <= ts) best = b.time; else break; }
    return best;
  }

  function makeChart(kind) {
    const el = $('wv-chart');
    const LW = window.LightweightCharts;
    if (chart) { try { chart.remove(); } catch (e) { /* 已移除 */ } }
    ma = {}; cone = []; pls = []; vma = {};
    const intra = kind === 'intra';
    chart = LW.createChart(el, {
      width: el.clientWidth || undefined, height: el.clientHeight || 540,
      layout: { background: { type: 'solid', color: 'transparent' }, textColor: C.muted, fontSize: 13 },
      grid: { vertLines: { color: C.grid }, horzLines: { color: C.grid } },
      rightPriceScale: { borderColor: 'rgba(148,163,184,.2)', scaleMargins: { top: 0.08, bottom: 0.26 } },   // 下面 22% 給成交量
      timeScale: { borderColor: 'rgba(148,163,184,.2)', rightOffset: 4, timeVisible: intra, secondsVisible: false,
                   tickMarkFormatter: intra ? ((t, type) => type <= 2 ? fmtTpe(t, { month: 'numeric', day: 'numeric' }) : hm(t)) : undefined },
      crosshair: { mode: 0 },
      localization: { priceFormatter: p => Math.round(p).toLocaleString('zh-TW'), ...(intra ? { timeFormatter: t => mdhm(t) } : {}) },
    });
    candle = chart.addCandlestickSeries({ upColor: C.up, downColor: C.down, wickUpColor: C.up, wickDownColor: C.down, borderVisible: false, priceLineVisible: false });
    const noScale = { autoscaleInfoProvider: () => null, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false };
    ma['20'] = chart.addLineSeries({ color: C.maA, lineWidth: 1, ...noScale });
    ma['60'] = chart.addLineSeries({ color: C.maB, lineWidth: 1, ...noScale });
    zz = chart.addLineSeries({ color: C.zz, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    for (let k = 0; k < 3; k++) cone.push(chart.addLineSeries({ color: 'rgba(148,163,184,.55)', lineWidth: 1, lineStyle: k === 1 ? 0 : 2, ...noScale }));
    tline = chart.addLineSeries({ color: C.hi, lineWidth: 2, ...noScale });
    // B80 成交量：同一張圖下方 22%（自己的價格軸），5／10 均量線（跟她的圖一樣）
    vol = chart.addHistogramSeries({ priceScaleId: 'vol', priceFormat: { type: 'volume' }, priceLineVisible: false, lastValueVisible: false });
    chart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.78, bottom: 0 }, visible: false });
    const vline = color => chart.addLineSeries({ priceScaleId: 'vol', color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    vma['5'] = vline(C.maA);
    vma['10'] = vline(C.maB);
    if (!el._ro && window.ResizeObserver) {
      el._ro = new ResizeObserver(() => chart && el.clientWidth > 0 && chart.applyOptions({ width: el.clientWidth, height: el.clientHeight || 540 }));
      el._ro.observe(el);
    }
    chartKind = kind;
  }

  function volMA(src, n) {
    const out = [];
    const buf = [];
    for (const b of src) {
      if (num(b.volume) == null) continue;
      buf.push(Number(b.volume));
      if (buf.length > n) buf.shift();
      if (buf.length === n) out.push({ time: b.time, value: buf.reduce((a, x) => a + x, 0) / n });
    }
    return out;
  }

  async function drawChart() {
    if (!S || S.sym !== st.sym) return;
    if (!(await loadLWC())) { $('wv-chart').innerHTML = '<div class="wv-dim" style="padding:20px">K 線圖載入失敗（CDN 連不上）</div>'; return; }
    const intra = intraIv();
    const kind = intra ? 'intra' : 'day';
    if (!chart || chartKind !== kind) makeChart(kind);
    const el = $('wv-chart');
    if (el.clientWidth > 0) chart.applyOptions({ width: el.clientWidth });     // 藏起來的分頁建立時寬度是 0（審查 R1 Gemini F3）
    const weekly = st.tf === '1wk';
    const src = (S.chart || {})[T_().chart] || [];
    const bars = src.map(b => ({ time: b.time, open: b.open, high: b.high, low: b.low, close: b.close }));
    if (!bars.length) {
      candle.setData([]); zz.setData([]); vol.setData([]); Object.values(ma).forEach(s => s.setData([])); Object.values(vma).forEach(s => s.setData([])); cone.forEach(s => s.setData([]));
      const note = st.tf === '15m' ? (S.intra || {}).m15 : st.tf === '30m' ? (S.intra || {}).m30 : S.intra;
      $('wv-legend').innerHTML = intra ? `<span>${esc((note || {}).note || '分 K 資料還在累積／回補，稍後再看')}</span>` : '<span>沒有 K 線資料</span>';
      window.__wvState = { sym: S.sym, tf: st.tf, candles: 0, vols: 0, volsExpected: 0 };
      mainLive = null;
      return;
    }
    candle.setData(bars);
    // B217 用戶 12/22「這個讓她即時變動」：上面即時價每 15 秒來一次 → 最後一根 K 棒跟著動（mainTick）；
    // 分 K 進到下一個時段就先開一根新的；日 K 最後一根還沒收完（partial）才動；週 K 看日 K 最後一根是不是這週、還沒收完
    const lastSrc = src[src.length - 1] || {}, dLast = ((S.chart || {}).bars || []).slice(-1)[0] || {};
    mainLive = { bars: bars.map(b => ({ ...b })), sym: S.sym, tf: st.tf, TFS: { '15m': 900, '30m': 1800, '60m': 3600 }[st.tf] || 0,
                 open: intra ? true : weekly ? !!(dLast.partial && String(dLast.time) >= String(lastSrc.time)) : !!lastSrc.partial };
    for (const k of ['20', '60']) ma[k].setData(intra || weekly ? [] : ((S.chart || {}).ma || {})[k] || []);
    // 成交量柱：漲紅跌綠半透明，最後一根沒收完的更淡；沒有量的那根留空
    const vd = src.map(b => num(b.volume) == null ? { time: b.time } : {
      time: b.time, value: Number(b.volume),
      color: b.close >= b.open ? (b.partial ? 'rgba(240,72,72,.22)' : 'rgba(240,72,72,.45)') : (b.partial ? 'rgba(34,197,94,.22)' : 'rgba(34,197,94,.45)') });
    vol.setData(vd);
    const done = src.filter(b => !b.partial);
    vma['5'].setData(volMA(done, 5));
    vma['10'].setData(volMA(done, 10));
    const nv = vd.filter(x => x.value != null).length;
    // 轉折連線＋浪別（起點 0 不標）
    const d = deg();
    const w = wv(d);
    const cnt = st.alt ? w.alternate : w.primary;
    const T = intra ? (p => barAt(bars, p.time)) : (p => weekly ? weekTime(bars, p.date) : p.date);
    const srcPts = (w.pivots || []).concat(w.tentative ? [w.tentative] : []);
    const pts = [];
    const seen = new Set();
    for (const p of srcPts) {
      const t = T(p);
      if (t == null || seen.has(t)) continue;
      seen.add(t); pts.push({ time: t, value: p.p });
    }
    pts.sort((a, b) => a.time < b.time ? -1 : 1);
    zz.setData(pts);
    const marks = [];
    const nz = nestOf(st.tf);
    const useNest = intra && st.show.nest && nz && nz.ok;
    const nc = useNest ? (st.alt && nz.alternate ? nz.alternate : nz.primary) : null;
    if (nc) {
      for (const x of [...(nc.marks || []), ...(nc.fine || []).map(q => ({ ...q, fine: 1 }))]) {        // fine＝B281 更細一層（併段時被併掉的轉折）
        const t = barAt(bars, x.time);
        if (t == null || (x.fine && (!pts.length || t < pts[0].time))) continue;            // 線沒畫到的地方不標細的
        marks.push({ time: t, position: x.t === 'H' ? 'aboveBar' : 'belowBar',
                     color: x.top ? C.hi : x.done ? C.faint : (/^[1-5]/.test(x.text) ? C.lbl : C.warn),
                     shape: 'circle', size: 0.1, text: x.text });
      }
      const t0 = barAt(bars, nz.anchor.time);
      if (t0 != null) marks.push({ time: t0, position: nz.dir < 0 ? 'aboveBar' : 'belowBar', color: C.hi, shape: 'circle', size: 0.1, text: '起點' });
    } else if (cnt) {
      const all = cnt.labels || [];
      all.forEach((x, j) => {
        if (x.label === '0') return;
        const t = T(x);
        if (t == null) return;
        const prev = all[j - 1];
        const high = prev ? x.p > prev.p : true;
        marks.push({ time: t, position: high ? 'aboveBar' : 'belowBar', color: /^[1-5]$/.test(x.label) ? C.lbl : C.warn,
                     shape: 'circle', size: 0.1, text: (x.disp || x.label) + (x.tentative ? '?' : '') });
      });
    }
    marks.sort((a, b) => a.time < b.time ? -1 : a.time > b.time ? 1 : 0);
    candle.setMarkers(marks);
    // 價位線：價位梯上方、下方各最近 2 個＋停損（轉折點）
    pls.forEach(p => { try { candle.removePriceLine(p); } catch (e) { /* 已移除 */ } });
    pls = [];
    const add = (price, color, title, style = 2, width = 1, axis = true) => { if (num(price) != null) pls.push(candle.createPriceLine({ price: Number(price), color, lineWidth: width, lineStyle: style, axisLabelVisible: axis, title })); };
    const lm = lmOf(st.tf);
    const k = (S.key || {})[T_().lv];
    const short = it => it.t || it.tag || ({ rule: '換數法', key: '停損', inv: '失效', mother: '母尺', zone: '密集區' }[it.kind]) ||
      (it.kind === 'gate' ? String(it.name || '關卡').replace('第', '').slice(0, 3) : it.side === 'up' ? '壓' : '撐');
    if (lm && lm.items) {
      lm.items.filter(it => it.side === 'up').slice(-2).forEach(it => add(it.price, C.up, short(it)));
      lm.items.filter(it => it.side === 'down').slice(0, 2).forEach(it => add(it.price, C.down, short(it)));
    } else {
      const lv = (S.levels || {})[T_().lv] || {};
      (lv.support || []).slice(0, 2).forEach(z => add(z.price, C.down, '撐'));
      (lv.resistance || []).slice(0, 2).forEach(z => add(z.price, C.up, '壓'));
    }
    if (k) add(k.price, C.warn, k.kind.slice(0, 2), 0, 2);
    if (st.show.inv && cnt && num(cnt.invalid) != null) add(cnt.invalid, C.warn, '失效', 1, 1, false);
    if (st.show.fib && w.fib) (w.fib.levels || []).forEach(f => add(f.price, C.fib, `${f.ratio}`, 1, 1, false));
    if (st.show.tg && cnt) (cnt.targets || []).filter(t => t.kind === 'end' && Math.abs(t.price / S.price - 1) <= 0.4).slice(0, 2).forEach(t => add(t.price, C.warn, '目標', 1, 1, false));
    // 多層浪名：趨勢線＋關卡
    const tl = useNest && nz.trendline;
    if (tl) {
      const a = barAt(bars, tl.from.time), b = barAt(bars, tl.time_now);
      tline.setData(a != null && b != null && a < b ? [{ time: a, value: tl.from.p }, { time: b, value: tl.now }] : []);
    } else if (tline) tline.setData([]);
    if (useNest) (nz.gates || []).filter(g => /關|分水嶺|生死線/.test(g.k)).forEach(g => add(g.price, g.k === '分水嶺' ? '#f472b6' : g.k === '生死線' ? '#fb923c' : C.hi, g.k.replace('第', ''), 2, 1, false));
    // 歷史範圍錐形（只有日 K、勾選才畫）
    const fc = S.forecast || {};
    if (!intra && !weekly && st.show.cone && fc.h5 && fc.h20) {
      const last = bars[bars.length - 1].time;
      const fd = futureDays(last, 20);
      const p0 = { time: last, value: S.price };
      cone[0].setData([p0, { time: fd[4], value: fc.h5.hi_px }, { time: fd[19], value: fc.h20.hi_px }]);
      cone[1].setData([p0, { time: fd[4], value: fc.h5.mid_px }, { time: fd[19], value: fc.h20.mid_px }]);
      cone[2].setData([p0, { time: fd[4], value: fc.h5.lo_px }, { time: fd[19], value: fc.h20.lo_px }]);
    } else cone.forEach(s => s.setData([]));
    const n = bars.length;
    const span = intra ? (st.tf === '15m' ? 200 : st.tf === '30m' ? 160 : 120) : weekly ? 110 : (deg() === 'small' ? 90 : deg() === 'mid' ? 170 : 280);
    chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - span), to: n + (intra || weekly ? 3 : (st.show.cone ? 22 : 4)) });
    const partial = src.length && src[src.length - 1].partial;
    $('wv-legend').innerHTML = `${intra ? '' : '<span><b style="color:var(--yellow)">━</b> 月線</span><span><b style="color:var(--cyan)">━</b> 季線</span>'}
      <span><b style="color:var(--blue)">━</b> 波浪轉折（${DEG_NAME[deg()] || ''}；${useNest ? `多層浪名 ${esc(nc ? nc.path : '')}，${st.alt ? '備選' : '主要'}數法` : `數字＝第幾段，${st.alt ? '替代' : '主要'}劇本`}）</span>
      ${useNest && nz.trendline ? '<span><b style="color:var(--yellow)">━</b> 趨勢線、┅ 關卡</span>' : ''}
      <span><b style="color:${C.down}">┅</b> 下方價位</span><span><b style="color:${C.up}">┅</b> 上方價位</span><span><b style="color:${C.warn}">━</b> ${esc(k ? k.kind : '轉折點')}</span>
      ${lm ? [[/^[彈退]/, '彈（退）幾 %＝前一段大跌（大漲）走回幾成，50% 是第一道關卡'], [/^起點/, '起點＝那一段整段走回來'], [/^延伸/, '延伸幾倍＝再走前一段的幾倍長']].filter(q => [...(lm.items || []).filter(it => it.side === 'up').slice(-2), ...(lm.items || []).filter(it => it.side === 'down').slice(0, 2)].some(it => !it.t && q[0].test(it.tag || ''))).map(q => `<span>${q[1]}</span>`).join('') : ''}
      <span>${nv ? `▮ 成交量（${esc(S.vol_unit || '')}；<b style="color:var(--yellow)">━</b> 5 均量 <b style="color:var(--cyan)">━</b> 10 均量）` : '這段沒有量的資料'}</span>
      ${intra && S.sym === 'TX' ? '<span>夜盤、日盤接在一起畫</span>' : ''}${partial ? '<span>最後一根還沒收完</span>' : ''}`;
    window.__wvState = { sym: S.sym, tf: st.tf, candles: n, vols: nv, volsExpected: src.filter(b => num(b.volume) != null).length };
  }

  // ── 🤖 AI 圓桌 ──
  async function loadPanel() {
    try {
      panelData = await (await fetch('/api/wave/panel')).json();
      renderPanel(panelData);
      if (S) renderSummary();
      if (panelData.running && !panelPoll) pollJob(panelData.running);
    } catch (e) { $('wv-ai').innerHTML = `<div class="wv-h3">🤖 AI 圓桌</div><div class="wv-dim">載入失敗：${esc(e.message)}</div>`; }
  }

  // B109 AI 沒回應的原因（白話）
  function whyFail(e) {
    e = String(e || '');
    const hit = [[/額度已達上限/, '今天的用量到了網站設的上限'], [/413|too large|tokens per minute|\bTPM\b|context length/i, '資料太長，超過這家每分鐘的額度'],
      [/429|rate limit|quota|exhausted/i, 'AI 那邊限流或免費額度用完'], [/timeout|timed out/i, '等太久沒回（逾時）'],
      [/\b50[0-9]\b|529|overload|unavailable/i, 'AI 伺服器忙'], [/401|403|api key|permission|unauthor/i, '金鑰有問題'],
      [/404|not found|decommission|does not exist|not supported/i, '這個模型已經不能用'], [/json|expecting|delimiter/i, '回的內容格式壞掉']].filter(x => x[0].test(e)).map(x => x[1]);
    return [...new Set(hit)].join('、') || '其他錯誤';
  }
  const failList = fs => `<ul>${(fs || []).map(f => `<li><b>${esc(f.name)}</b>（${f.round === '主持' ? '主持' : '第 ' + esc(f.round) + ' 輪'}）：${esc(whyFail(f.error))}<div class="wv-dim" style="font-size:.8rem;word-break:break-all">${esc(String(f.error || '').slice(0, 260))}</div></li>`).join('')}</ul>`;

  function renderPanel(d) {
    const ps = d.providers || [];
    const r = d.result;
    const btnTxt = d.running ? '⏳ 討論中…（約 2 分鐘）' : (r ? `🔄 再討論一次（今天還剩 ${d.manual_left} 次）` : `▶ 開始討論（今天還剩 ${d.manual_left} 次）`);
    const btn = ps.length ? `<button class="btn" id="wv-ai-run" ${d.running || !d.manual_left ? 'disabled' : ''}>${btnTxt}</button>` : '';
    let html = `<div class="wv-h3">🤖 AI 圓桌 ${btn}</div>
      <div class="wv-dim">參加：${ps.map(p => esc(p.name)).join('、') || '還沒設定 AI 金鑰'}。先各自看系統資料（加權＋台指期＋籌碼）寫看法、再互相回應，最後整理共識和分歧。</div>`;
    if (d.note) html += `<div class="wv-note">${esc(d.note)}</div>`;
    if (d.fail && (d.fail.errors || []).length) html += `<details class="wv-who" open><summary>為什麼沒回應（${esc(String(d.fail.at || '').slice(5, 16))} 那次；沒回應的不扣今天的次數）</summary>${failList(d.fail.errors)}</details>`;
    if (!r) { $('wv-ai').innerHTML = html + '<div class="wv-what">還沒有討論紀錄：每個交易日 16:30 自動討論一次，或按上面的按鈕（約 2 分鐘）。</div>'; bindRun(); return; }
    const mo = r.moderator || {};
    const stanceColor = s => /多/.test(s || '') ? 'var(--up)' : /空/.test(s || '') ? 'var(--down)' : 'var(--muted)';
    const mode = { roundtable: '', single: `⚠ 只有 ${esc(((r.participants || [])[0] || {}).name || '')} 的看法（其他 AI 沒回應）`, none: '⚠ AI 都沒回應' }[r.mode] || '';
    if (mode) html += `<div class="wv-note">${mode}</div>`;
    const f1 = (r.failed || []).filter(f => f.round === 1);
    if (mode && f1.length && !(d.fail && (d.fail.errors || []).length)) html += `<details class="wv-who"><summary>其他 AI 為什麼沒回應</summary>${failList(f1)}</details>`;
    if (mo.summary) {
      html += `<div class="wv-ai-sum"><span class="wv-stance" style="background:${stanceBg(mo.stance)};color:${stanceColor(mo.stance)}">${esc(mo.stance || '')}</span>
        <b>${esc(mo.summary)}</b> <span class="wv-dim">（${esc(mo.agree_count || '')} 位同意；信心 ${esc(mo.confidence || '')}）</span></div>
        <div class="wv-ai-grid">
          <div><b>大家都同意</b><ul>${(mo.consensus || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>
          <div><b>意見不同</b><ul>${(mo.disagreements || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>
        </div>
        <div style="margin-top:8px"><b>短線：</b>${esc(mo.short || '')}<br><b>波段：</b>${esc(mo.swing || '')}</div>
        <div class="wv-chips">${(mo.watch_levels || []).map(w => `<span class="wv-chip"><b>${fmt(w.price)}</b> ${esc(w.why || '')}</span>`).join('')}</div>`;
    }
    if ((r.flagged || []).length) html += `<div class="wv-note">⚠ 這些價位是 AI 自己算的、不是系統價位，不可靠：${r.flagged.map(v => fmt(v)).join('、')}</div>`;
    const ids = Object.keys(r.round1 || {});
    html += `<details class="wv-who"><summary>看每位 AI 說了什麼（兩輪）</summary>` + ids.map(id => {
      const a = r.round1[id] || {}, b = (r.round2 || {})[id];
      return `<div style="margin:8px 0;padding-top:6px;border-top:1px dashed var(--border)"><b>${esc(a.name)}</b>：<b style="color:${stanceColor(a.stance)}">${esc(a.stance || '')}</b>
        <div>第一輪：${esc(a.short || '')}${a.swing ? '；' + esc(a.swing) : ''}</div>
        ${b ? `<div>第二輪（${esc(b.stance || '')}）：${esc(b.view || '')}${(b.disagree || []).length ? `<div class="wv-dim">不同意：${(b.disagree || []).map(esc).join('；')}</div>` : ''}</div>` : '<div class="wv-dim">第二輪沒有回應</div>'}</div>`;
    }).join('') + (r.failed || []).map(f => `<div class="wv-dim">${esc(f.name)} ${f.round === '主持' ? '主持' : '第 ' + esc(f.round) + ' 輪'}沒回應（${esc(whyFail(f.error))}）</div>`).join('') + '</details>';
    const nw = r.news || {};
    if ((nw.items || []).length) html += `<details class="wv-who"><summary>討論用的新聞（Google 搜尋近 7 天，${nw.items.length} 則）</summary>
      <ul>${nw.items.map(x => `<li>${esc(x.date || '')} ${esc(x.title)}<span class="wv-dim">：${esc(x.why || '')}</span></li>`).join('')}</ul>
      <div class="wv-dim">${(nw.sources || []).slice(0, 8).map(s => `<a href="${esc(s.uri)}" target="_blank" rel="noopener">${esc(s.title || '來源')}</a>`).join('、')}</div></details>`;
    html += `<div class="wv-what">${esc(md(r.day))} ${esc((r.finished || '').slice(11, 16))}（${r.trigger === 'manual' ? '手動' : '每日自動'}）。AI 只能用系統算的價位，自己編的會標 ⚠；AI 看法不是系統計算、不是投資建議。</div>`;
    $('wv-ai').innerHTML = html;
    bindRun();
  }

  function bindRun() {
    const b = $('wv-ai-run');
    if (b) b.onclick = runPanel;
  }

  async function runPanel() {
    const b = $('wv-ai-run');
    if (b) { b.disabled = true; b.textContent = '⏳ 討論中…（約 2 分鐘）'; }
    try {
      const r = await fetch('/api/wave/panel/run', { method: 'POST' });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || r.status);
      pollJob(d.job);
    } catch (e) {
      alert('AI 圓桌：' + e.message);
      loadPanel();
    }
  }

  function pollJob(jid) {
    clearInterval(panelPoll);
    panelPoll = setInterval(async () => {
      try {
        const j = await (await fetch('/api/wave/panel/job/' + encodeURIComponent(jid))).json();
        if (j.status !== 'running') { clearInterval(panelPoll); panelPoll = null; if (j.status === 'error') alert('AI 圓桌失敗：' + (j.error || '')); loadPanel(); }
      } catch (e) { /* 下一輪再試 */ }
    }, 6000);
  }

  // ── B248 大漲大跌日記錄（台指期）：只記錄，不是進場單 ──
  let bdOpen = new Set();
  async function loadBigday() {
    let d;
    try { d = await (await fetch('/api/wave/bigday')).json(); } catch (e) { return; }
    const el = $('wv-bigday'), rv = $('wv-rv-bigday');
    if (!el) return;
    if (!d || !d.ok) { rv.textContent = '還沒開始'; el.innerHTML = `<div class="wv-dim">${esc((d && d.note) || '記錄暫時讀不到')}</div>`; return; }
    const L = d.last, N = d.next, R = d.rec || {}, X = (d.bt || {}).exam || {}, F = (d.bt || {}).find || {};
    const when = d.asof === d.today ? '今天' : md(d.asof) + ' ', dir = s => s > 0 ? '做多' : '做空', col = (v, t) => `<span style="color:${colorOf(v)}">${t}</span>`, pc = v => `${Math.round(v * 100)}%`;
    const why = { 0: '收盤出', 1: '停損', 2: '停利' }, walked = `${d.mv > 0 ? '漲' : '跌'}了 ${fmt(Math.abs(d.mv), 1)} 天份`;
    const head = L ? (L.x == null ? `${when}有：10:45 從 ${fmt(L.e)} ${dir(L.side)}${L.pts != null ? `，現在 ${col(L.pts, sgn(L.pts) + ' 點')}` : ''}` : `${when}有：${dir(L.side)}，${why[L.why]}，${col(L.pts, sgn(L.pts) + ' 點')}`)
      : d.lk ? `${when}沒記：鎖在${d.mv > 0 ? '漲停' : '跌停'}，追不到` : `${when}沒有：10:45 只${walked}`;
    rv.textContent = L ? `${when}${dir(L.side)} ${L.x == null ? '進行中' : sgn(L.pts) + ' 點'}` : `${when}沒有`;
    const line = L && L.x == null ? `停損 ${fmt(L.stop)}、停利 ${fmt(L.target)}，都沒碰到就收盤出。` : N ? `${N.from < d.asof ? '今天的門檻是' : '下一次 10:45 要'}漲過 <b>${fmt(N.up)}</b> 或跌破 <b>${fmt(N.dn)}</b>${N.from < d.asof ? '。' : ' 才記一筆。'}` : '';
    const bad = Object.entries(X.yr || {}).filter(([, v]) => v < 0).map(([y]) => y).join('、');
    const rows = (d.log || []).map(t => `<tr><td>${md(t.date)} ${dir(t.side)}${t.live ? '' : ' <small>回算</small>'}${t.late ? ' <small>補記</small>' : ''}</td><td>${fmt(t.e)} → ${fmt(t.x)} <small>${why[t.why]}</small></td><td>${col(t.pts, sgn(t.pts) + ' 點')}</td></tr>`).join('');
    el.innerHTML = `<div class="bd-h">${head}</div><div class="bd-p">${line}</div>
      <div class="bd-3"><div><b>${R.n || 0}</b><span>上線後次數</span></div><div><b>${R.n ? pc(R.win) : '—'}</b><span>賺的比例</span></div><div><b>${R.n ? col(R.pts, sgn(R.pts)) : '—'}</b><span>平均點數</span></div></div>
      <div class="bd-p">△ <b>只記錄，不是進場單。</b>舊資料考 ${X.n} 次賺 ${pc(X.win)}（隨便進場 ${pc(X.ctl)}），但扣成本每次平均只有 ${sgn(X.pct, 2)}%${bad ? `，${bad} 年是賠的` : ''}。滿 ${d.bt.judge} 次再判定，大約兩年。${R.n ? `上線後同一段時間隨便進場是 ${pc(R.ctl)}。` : ''}</div>
      <details data-k="rule"><summary>怎麼記</summary><ul>
        <li><b>一天份</b>＝台指期最近 14 天平均一天走多少${N ? `，現在約 ${fmt(N.one)} 點` : ''}。</li>
        <li>10:45 離昨天收盤已經漲超過一天份 → 記做多；跌超過一天份 → 記做空。</li>
        <li>停損半天份${N ? `（約 ${fmt(N.stop)} 點）` : ''}、停利四分之一天份${N ? `（約 ${fmt(N.target)} 點）` : ''}，都沒碰到就收盤出。</li>
        <li>鎖在漲停、跌停的日子追不到，不記。</li>
        <li>考試每年平均：${Object.entries(X.yr || {}).map(([y, v]) => `${y} 年 ${sgn(v, 2)}%`).join('、')}；最慘一次 ${sgn(X.worst, 1)}%。</li></ul></details>
      <details data-k="log"><summary>每一筆${rows ? '' : '（還沒有）'}</summary>${rows ? `<table class="bd-t">${rows}</table><div class="wv-dim">「回算」是上線以前補算的，不算進成績。點數已扣成本。</div>` : ''}</details>`;
    el.querySelectorAll('details').forEach(x => { x.open = bdOpen.has(x.dataset.k); x.ontoggle = () => { if (x.open) bdOpen.add(x.dataset.k); else bdOpen.delete(x.dataset.k); }; });
  }

  // ── B253／B254／B258 台指期試單記錄：六種單各一列，點開才看細節；最上面是 B273 用戶的兩張單；只記錄，不是進場單 ──
  let flOpen = new Set(['pair']);
  async function loadFutlog() {
    let d;
    try { d = await (await fetch('/api/wave/futlog')).json(); } catch (e) { return; }
    const el = $('wv-futlog'), rv = $('wv-rv-futlog');
    if (!el) return;
    if (!d || !d.ok) { rv.textContent = '還沒開始'; el.innerHTML = `<div class="wv-dim">${esc((d && d.note) || '記錄暫時讀不到')}</div>`; return; }
    const col = v => `<span style="color:${colorOf(v)}">${sgn(v)} 點</span>`, pc = v => `${Math.round(v * 100)}%`, why = { 0: '時間到', 1: '停損', 2: '停利' };
    const dn = s => s === d.today ? '今天' : `${md(s)}（${'日一二三四五六'[new Date(s + 'T00:00:00').getDay()]}）`, dir = s => s > 0 ? '做多' : '做空';
    const goal = x => `停利約 ${fmt(x.tp)} 點、停損約 ${fmt(x.sl)} 點`, D5 = '凌晨 5 點前', DAY = '收盤前';
    // 每一種：名字、最晚什麼時候出、還沒進場時的 [一列寫什麼, 點開第一行, 說明]
    const KIND = {
      shadow: ['長下影隔天做空', DAY, x => x.go == null ? ['等晚上走完', `${dn(x.date)} 08:50 看要不要做`, `前一晚留下很長的下影才做空。${goal(x)}，${DAY}一定出。`]
        : x.go ? [`${dn(x.date)} 08:50 做空`, `${dn(x.date)} 08:50 做空`, `前一晚留下長下影。${goal(x)}，${DAY}一定出。`] : ['不做', `${dn(x.date)}不做：前一晚沒有長下影`, '']],
      move: ['順著大動做', DAY, (x, k) => [k.today === 0 ? '今天沒有' : `${dn(x.date)} 10:30 起看`, `${dn(x.date)} 10:30～12:30 看要不要做`, `${x.lo ? `離昨天收盤超過約 ${fmt(x.lo)}～${fmt(x.hi)} 點（時間不同、門檻不同）` : '走得比平常大很多'}就順著做：漲做多、跌做空。${goal(x)}，${DAY}一定出。`]],
      tense: ['緊張的晚上做多', D5, x => {
        const u = x.vix == null ? '' : `${md(x.asof)} 美股收盤：VIX ${fmt(x.vix, 1)}（要 20 以上），標普在 5 日線${x.low ? '下面' : '上面'}（要在下面）。`;
        return !x.ready ? ['等美股收盤', `${dn(x.date)} 15:05 看要不要做`, u] : x.go ? [`${dn(x.date)} 15:05 做多`, `${dn(x.date)} 15:05 做多`, `${u}${goal(x)}，${D5}一定出。`] : ['不做', `${dn(x.date)}不做：市場不緊張`, u];
      }],
      triple: ['小三重底做多', D5, x => ['等圖形出現', '每天晚上看有沒有出現', `三次跌到差不多的低點都沒破，再漲過前一個高點就做多，一晚最多一次。${goal(x)}，${D5}一定出。`]],
      night: ['波動大的晚上做多', D5, x => x.go ? [`${dn(x.date)} 15:00 做多`, `${dn(x.date)} 15:00 做多`, `${goal(x)}，${D5}一定出。`] : ['不做', '現在波動太小，不做', '']],
      fear: ['恐慌單', '第 3 天收盤', x => x.score == null ? ['沒有單', '沒有單', ''] : x.go ? ['下一個交易日 08:45 做多', '下一個交易日 08:45 做多', `${goal(x)}，最多抱 3 天。`] : ['不做', `沒有單：恐慌分數 ${x.score}，要超過 80`, '']],
    };
    const both = new Set(['move']);                                     // 會做多也會做空的才要寫方向
    const one = k => {
      const x = d[k], [name, out, tell] = KIND[k], n = x.now, L = x.last, nx = x.next, R = x.rec, B = d.bt[k];
      const [tag, head, line] = n ? [`${dir(n.side)}中${n.pts != null ? ' ' + col(n.pts) : ''}`, `${md(n.date)} ${n.at} 從 ${fmt(n.e)} ${dir(n.side)}${n.pts != null ? `，現在 ${col(n.pts)}` : ''}`, `停利 ${fmt(n.target)}、停損 ${fmt(n.stop)}，都沒碰到${out}出。`]
        : nx ? tell(nx, x) : ['等資料', '資料還沒到', ''];
      const wait = k === 'move' ? (x.today === 0 ? '<div class="wv-dim">今天走得不夠大，沒有單。</div>' : '') + (x.wait ? `<div class="wv-dim">有 ${x.wait} 筆的 K 棒有漏，等資料補齊再算。</div>` : '') : k === 'fear' && nx && !n && !nx.ready ? `<div class="wv-dim">分數算到 ${md(nx.from)}，最新一天的還沒公布。</div>` : '';
      const prev = !n && L ? `<div class="bd-p">上一筆 ${md(L.date)}${both.has(k) ? ' ' + dir(L.side) : ''}：${why[L.why]} ${col(L.pts)}</div>` : '';
      const rows = x.log.map(t => `<tr><td>${md(t.date)}${both.has(k) ? ' ' + dir(t.side) : ''}${t.live ? '' : ' <small>回算</small>'}${t.late ? ' <small>補記</small>' : ''}</td><td>${fmt(t.e)} → ${fmt(t.x)} <small>${why[t.why]}</small></td><td>${col(t.pts)}</td></tr>`).join('');
      const bad = Object.entries(B.yr || {}).filter(([, v]) => v < 0).map(([y, v]) => `${y} 年平均 ${sgn(v)} 點`).join('、');
      const past = Array.isArray(B.old) ? B.old.map(o => `<li>${esc(o[0])}：${fmt(o[1])} 次賺 ${pc(o[2])}（隨便做 ${pc(o[3])}），每次平均 ${sgn(o[4])} 點。</li>`).join('') : '';
      const txt = `${esc(B.t)}：${B.n} 次賺 ${pc(B.win)}（同時間隨便做 ${pc(B.ctl)}），每次平均 ${sgn(B.pts)} 點${B.pts < 0 ? '，是賠的' : ''}；最慘一次 ${sgn(B.worst)} 點。`;
      const more = [B.note && esc(B.note), k === 'night' && `規則是看完成績才挑的；${esc(B.old.t)} 只有 ${B.old.n} 次，平均 ${sgn(B.old.pts)} 點。`, bad && `${bad}，是賠的。`, `上線後滿 ${B.judge} 次再判定要不要用。`].filter(Boolean).map(t => `<li>${t}</li>`).join('');
      return `<details class="fl-one" data-k="${k}"><summary><b>${name}</b><span${n || nx && nx.go ? ' class="on"' : ''}>${tag}</span></summary><div class="fl-in">
        <div class="bd-h">${head}</div>${line ? `<div class="bd-p">${line}</div>` : ''}${prev}${wait}
        <div class="bd-3"><div><b>${R.n || 0}</b><span>上線後次數</span></div><div><b>${R.n ? pc(R.win) : '—'}</b><span>賺的比例</span></div><div><b>${R.n ? `<span style="color:${colorOf(R.pts)}">${sgn(R.pts)}</span>` : '—'}</b><span>平均點數</span></div></div>
        <details data-k="${k}-old"><summary>以前做起來怎樣</summary><ul>${past}<li>${B.pts < 0 ? `<b>${txt}</b>` : txt}</li>${more}</ul></details>
        <details data-k="${k}-log"><summary>每一筆${rows ? '' : '（還沒有）'}</summary>${rows ? `<table class="bd-t">${rows}</table><div class="wv-dim">「回算」是上線以前補算的，不算進成績。點數已扣成本。</div>` : ''}</details></div></details>`;
    };
    // B273 用戶的兩張單：第一張賺 200 點走，第二張守成本；k＝60 分 K 低點停損（主要看這種）、w＝停損放寬
    const P = d.pair && d.pair.k ? d.pair : null, FROM = { tense: '緊張的晚上', triple: '小三重底', fake: '假跌破站回', shadow: '長下影' };
    const how = (w, s) => w === 4 ? (s > 0 ? '空方訊號' : '多方訊號') : ({ 0: '時間到', 1: '停損', 2: '先走', 3: '打平' })[w];
    const legs = n => {
      const gone = n.x[0] != null, turn = n.side > 0 ? '空方訊號' : '多方訊號', at = v => v == null ? '' : `，現在 ${col(v)}`;
      return `<div class="bd-p"><b>第一張</b>：${gone ? `${n.t[0]} 走了，${col(n.each[0])}` : `到 ${fmt(n.goal)} 就走${at(n.each[0])}`}。<br><b>第二張</b>：${gone ? `守成本 ${fmt(n.e)}，出現${turn}就出${at(n.each[1])}` : `第一張走了以後守成本，出現${turn}才出`}。${gone ? '' : `<br><b>停損</b>：${fmt(n.stop)}，碰到兩張一起出。`}</div>`;
    };
    const duo = () => {
      const a = P.k, b = P.w, n = a.now, L = a.log[0], B = P.bt || {}, R = a.rec, K = B.k, W = B.w;
      const was = (o, p) => `<li>${esc(o.t)}：${fmt(o.n)} 次賺 ${pc(o.win)}（隨便進場 ${pc(o.ctl)}），兩張合計每次平均 ${sgn(o.pts)} 點${o.worst ? `；最慘一次 ${sgn(o.worst)} 點，中間最多吐回 ${fmt(-o.dd)} 點` : ''}。</li>`;
      const yr = K && Object.entries(K.now.yr).map(([y, v]) => `${y} 年 ${sgn(v)}`).join('、');
      const rows = a.log.map(t => `<tr><td>${md(t.date)} ${dir(t.side)}${t.live ? '' : ' <small>回算</small>'}${t.late ? ' <small>補記</small>' : ''}<br><small>${FROM[t.kind]} ${fmt(t.e)}</small></td><td>${[0, 1].map(i => `${fmt(t.x[i])} <small>${how(t.why[i], t.side)}</small>`).join('<br>')}</td><td>${col(t.pts)}</td></tr>`).join('');
      return `<details class="fl-one" data-k="pair"><summary><b>你的兩張單</b><span${n ? ' class="on"' : ''}>${n ? `${dir(n.side)}中${n.pts != null ? ' ' + col(n.pts) : ''}` : '現在沒有單'}</span></summary><div class="fl-in">
        ${n ? `<div class="bd-h">${md(n.date)} ${n.at} 從 ${fmt(n.e)} ${dir(n.side)}</div>${legs(n)}<div class="wv-dim">進場原因：${FROM[n.kind]}。</div>` : `<div class="bd-h">等進場訊號</div><div class="bd-p">四種訊號誰先出現就做誰，一個時段最多一次：晚上做多三種（緊張的晚上、小三重底、假跌破站回），白天做空一種（長下影）。</div>`}
        ${!n && L ? `<div class="bd-p">上一筆 ${md(L.date)} ${dir(L.side)}：兩張合計 ${col(L.pts)}</div>` : ''}${a.wait ? `<div class="wv-dim">有 ${a.wait} 筆的 K 棒有漏，等資料補齊再算。</div>` : ''}
        <div class="bd-3"><div><b>${R.n || 0}</b><span>上線後次數</span></div><div><b>${R.n ? pc(R.win) : '—'}</b><span>賺的比例</span></div><div><b>${R.n ? `<span style="color:${colorOf(R.pts)}">${sgn(R.pts)}</span>` : '—'}</b><span>兩張合計平均</span></div></div>
        ${K ? `<details data-k="pair-old"><summary>以前做起來怎樣</summary><ul>${was(K.now)}${was(K.old)}<li>錢大多是 2026 年賺的：每次平均 ${yr} 點。</li><li>這段資料以前看過很多次，成績會偏好看。上線後滿 ${P.bt.judge} 次（約兩年）再判定要不要用。</li></ul></details>` : ''}
        ${W ? `<details data-k="pair-w"><summary>停損放寬會怎樣</summary><div class="bd-p">同樣的進場點，停損放到半天的波動（100～1,000 點）。只當參考。</div>${b.now ? `<div class="bd-p">現在${dir(b.now.side)}中，停損 ${fmt(b.now.stop)}${b.now.pts != null ? `，兩張合計 ${col(b.now.pts)}` : ''}。</div>` : ''}<ul><li>上線後 ${b.rec.n || 0} 次${b.rec.n ? `，賺 ${pc(b.rec.win)}，平均 ${sgn(b.rec.pts)} 點` : ''}。</li>${was(W.now)}${was(W.old)}</ul></details>` : ''}
        <details data-k="pair-log"><summary>每一筆${rows ? '' : '（還沒有）'}</summary>${rows ? `<table class="bd-t">${rows}</table><div class="wv-dim">右邊是兩張合計，已扣成本。「回算」是上線以前補算的，不算進成績。</div>` : ''}</details></div></details>`;
    };
    const ALL = ['tense', 'triple', 'night', 'shadow', 'move', 'fear'].filter(k => d[k] && d.bt[k]), live = ALL.filter(k => d[k].now), nn = (d.night || {}).next;
    const go = ALL.filter(k => !d[k].now && d[k].next && d[k].next.go).map(k => [d[k].next.date || '', KIND[k][2](d[k].next, d[k])[0]]).sort((a, b) => a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : a[1] < b[1] ? -1 : 1);
    rv.textContent = P && P.k.now ? `兩張單${dir(P.k.now.side)}${P.k.now.pts != null ? ` ${sgn(P.k.now.pts)} 點` : '中'}` : live.length ? (live.length > 1 ? `${live.length} 種進行中` : `${KIND[live[0]][0]}${d[live[0]].now.pts != null ? ' ' + sgn(d[live[0]].now.pts) + ' 點' : ' 進行中'}`) : go.length ? go[0][1] : '現在沒有單';
    const part = (t, ks) => { const v = ks.filter(k => ALL.includes(k)); return v.length ? `<div class="bd-k">${t}</div>${v.map(one).join('')}` : ''; };
    el.innerHTML = `<div class="bd-p">△ <b>只記錄，不是進場單。</b></div>${P ? `<div class="bd-k">一次兩張（不留倉）</div>${duo()}` : ''}${part('白天（不留倉）', ['shadow', 'move'])}${part('晚上（不留倉）', ['tense', 'triple', 'night'])}${part('要抱過夜，最多 3 天', ['fear'])}
      <details data-k="rule"><summary>怎麼記</summary><ul>
        <li><b>一天份</b>＝台指期最近 14 天平均一天走多少${nn ? `，現在約 ${fmt(nn.one)} 點` : ''}。沒有另外寫的，停利都是四分之一天份（200～500 點），停損半天份（100～1,000 點）。</li>
        ${P ? `<li><b>你的兩張單</b>：第一張賺 200 點走。停損放在進場前一小時的低點再低 10 點（50～400 點），碰到兩張一起出。第一張走了以後，第二張停損改到成本，5 分 K 收盤跌破最近一個低點就出。做空反過來。</li>
        <li><b>假跌破站回</b>：晚上跌破白天最低點，1 小時內 30 分 K 又收回來；大段力道向上、大段走得比較快、那斯達克沒跌，三個至少兩個才做多。</li>` : ''}
        <li><b>長下影隔天做空</b>：把前一晚 15:00～05:00 當成一根 K 棒，下影至少是實體的 2 倍，又占整根一半以上，08:50 做空。</li>
        <li><b>順著大動做</b>：10:30～12:30，離昨天收盤的距離超過平常同一時間的 1.5 倍，就順著方向做，一天最多一次。</li>
        <li><b>緊張的晚上做多</b>：前一個美股收盤，恐慌指數 VIX 20 以上，標普 500 又在 5 日平均線下面。15:05 做多，星期五不做。</li>
        <li><b>小三重底做多</b>：晚上的 5 分 K，三個低點差不多高、中間兩個高點也差不多高，收盤第一次站上前一個高點就做多。</li>
        <li><b>波動大的晚上做多</b>：星期一到四，一天份 800 點以上才做。15:00 做多，停利半天份（200～500 點），停損是停利的兩倍。</li>
        <li><b>恐慌單</b>：恐慌分數超過 80，隔天 08:45 做多。停利半天份（200～500 點），停損一天份。</li>
        <li><b>恐慌分數</b>：期貨比現貨便宜多少、賣權比買權貴多少、賣權未平倉有多少，跟過去一年比，0 到 100。</li>
        <li>點數照指數高低等比例調整，同一根 K 棒兩邊都碰到算停損。</li></ul></details>`;
    el.querySelectorAll('details').forEach(x => { x.open = flOpen.has(x.dataset.k); x.ontoggle = () => { if (x.open) flOpen.add(x.dataset.k); else flOpen.delete(x.dataset.k); }; });
  }

  // ── B261 台指期學習程式：盯盤、記單、每週重學；先看現在怎樣，細節點開；只記錄，不是進場單 ──
  let stOpen = new Set();
  async function loadStudy() {
    let d;
    try { d = await (await fetch('/api/wave/learn')).json(); } catch (e) { return; }
    const el = $('wv-study'), rv = $('wv-rv-study');
    if (!el) return;
    if (!d || !d.ok) { rv.textContent = '準備中'; el.innerHTML = `<div class="wv-dim">${esc((d && d.note) || '記錄暫時讀不到')}</div>`; return; }
    const col = v => `<span style="color:${colorOf(v)}">${sgn(v)} 點</span>`, pc = v => `${Math.round(v * 100)}%`, why = { 0: '時間到', 1: '停損', 2: '停利' };
    const dir = s => s > 0 ? '做多' : '做空', when = t => { const [a, b] = t.split(' '); return `${a === d.today ? '今天' : `${md(a)}（${'日一二三四五六'[new Date(a + 'T00:00:00').getDay()]}）`} ${b}`; };
    // 選手：名字、一句話說怎麼想
    const WHO = {
      line: ['加分法', '每個線索給一個分數，全部加起來夠高才做。每週重學一次。'],
      tree: ['是非題法', '一次問 20 個是非題，一題一題加分，總分夠高才做。每月重學一次。'],
    };
    const OTHER = { shadow: '長下影隔天做空', move: '順著大動做', tense: '緊張的晚上做多', triple: '小三重底做多', night: '波動大的晚上做多', fear: '恐慌單（抱過夜）' };
    const one = x => {
      const [name, how] = WHO[x.key] || [x.name, ''], n = x.now, R = x.rec, B = (d.bt || {})[x.key], L = x.learn[0], P = x.learn[1], lk = d.look && d.look.by[x.key];
      const tag = n ? `${dir(n.side)}中${n.pts != null ? ' ' + col(n.pts) : ''}` : '現在沒有單';
      const head = n ? `${n.at} 從 ${fmt(n.e)} ${dir(n.side)}${n.pts != null ? `，現在 ${col(n.pts)}` : ''}` : '';
      const line = n ? `停利 ${fmt(n.target)}、停損 ${fmt(n.stop)}，都沒碰到 ${n.end} 出。${n.because ? `<br>為什麼：${esc(n.because)}。` : ''}` : lk ? `${when(d.look.at)} 看盤：${lk.side > 0 ? '偏多' : '偏空'}，${lk.go ? '夠好' : '還不夠好，沒做'}。` : '';
      const judge = x.grade.s === 'trial' ? `實習中：${x.grade.left ? `至少再 ${x.grade.left} 筆才看得出來有沒有用。` : '筆數夠了，但贏得還不夠明顯。'}` : x.grade.s === 'good' ? '通過：勝率和點數都明顯比隨便做好。' : '成績明顯比隨便做差，先別理它。';
      const rows = x.log.map(t => `<tr><td>${t.at.slice(0, 5).replace(/^0/, '').replace('/0', '/')} ${dir(t.side)}${t.late ? ' <small>補記</small>' : ''}${t.because ? `<br><small>${esc(t.because)}</small>` : ''}</td><td>${fmt(t.e)} → ${fmt(t.x)}<br><small>${why[t.why]}</small></td><td>${col(t.pts)}</td></tr>`).join('');
      const top = t => `<li><b>${t}偏多的線索</b>：${L.top[t].map(esc).join('、')}。反過來就偏空。</li>`;
      const fresh = P ? ['白天', '晚上'].flatMap(t => L.top[t].filter(v => !P.top[t].includes(v)).map(v => `${t}「${esc(v)}」偏多`)) : [];
      const past = B ? `<ul>${B.lines.map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : '<div class="wv-dim">還沒有成績</div>';
      return `<details class="fl-one" data-k="${x.key}"><summary><b>${name}</b><span${n ? ' class="on"' : ''}>${tag}</span></summary><div class="fl-in">
        ${head ? `<div class="bd-h">${head}</div>` : ''}${line ? `<div class="bd-p">${line}</div>` : ''}${x.wait ? `<div class="wv-dim">有 ${x.wait} 筆的 K 棒有漏，等資料補齊再算。</div>` : ''}
        <div class="bd-3"><div><b>${R.n || 0}</b><span>上線後次數</span></div><div><b>${R.n ? pc(R.win) : '—'}</b><span>賺的比例${R.n ? `<br>隨便做 ${pc(R.cw)}` : ''}</span></div><div><b>${R.n ? `<span style="color:${colorOf(R.pts)}">${sgn(R.pts)}</span>` : '—'}</b><span>平均點數${R.n ? `<br>隨便做 ${sgn(R.ca)}` : ''}</span></div></div>
        <div class="bd-p">${judge}</div>
        <details data-k="${x.key}-old"><summary>以前做起來怎樣</summary>${past}</details>
        ${L ? `<details data-k="${x.key}-learn"><summary>它學到什麼</summary><div class="bd-p">${how}</div><ul><li>讀過 ${fmt(L.n)} 題，學到 ${md(L.upto)}。</li>${top('白天')}${top('晚上')}${P ? `<li>${fresh.length ? `跟上一次比，新看重：${fresh.join('、')}` : '跟上一次比，看重的東西沒變'}。</li>` : ''}</ul></details>` : ''}
        <details data-k="${x.key}-log"><summary>每一筆${rows ? '' : '（還沒有）'}</summary>${rows ? `<table class="bd-t">${rows}</table><div class="wv-dim">點數已扣成本。</div>` : ''}</details></div></details>`;
    };
    // B282 教練：聽八種做法＋兩個腦袋喊單，決定要不要跟；兩張單
    const coach = K => {
      if (!K) return '';
      const n = K.now, R = K.rec;
      const judge = K.grade.s === 'trial' ? `實習中：${K.grade.left ? `至少再 ${K.grade.left} 筆才看得出來有沒有用。` : '筆數夠了，但贏得還不夠明顯。'}` : K.grade.s === 'good' ? '通過：勝率和點數都明顯比隨便做好。' : '成績明顯比隨便做差，先別理它。';
      const rows = K.log.map(t => `<tr><td>${t.at.slice(0, 5).replace(/^0/, '').replace('/0', '/')} ${dir(t.side)}<br><small>${esc(t.because)}</small></td><td>${fmt(t.e)}<br><small>${esc(t.why || '')}</small></td><td>${col(t.pts)}</td></tr>`).join('');
      return `<details class="fl-one" data-k="coach"><summary><b>教練 △</b><span${n ? ' class="on"' : ''}>${n ? `${dir(n.side)}中${n.pts != null ? ' ' + col(n.pts) : ''}` : '現在沒有單'}</span></summary><div class="fl-in">
        ${n ? `<div class="bd-h">${n.at} 從 ${fmt(n.e)} ${dir(n.side)}兩張</div><div class="bd-p">停損 ${fmt(n.stop)}。第一張到 ${fmt(n.first)} 先走，第二張停損拉到成本。最晚 ${n.end} 出。<br>為什麼：${esc(n.because)}。</div>` : ''}
        <div class="bd-p">八種做法和兩個學習腦袋喊單時，教練看以前誰喊得準，決定要不要跟。<b>考試沒過，只記錄。</b></div>
        <div class="bd-3"><div><b>${R.n || 0}</b><span>上線後次數</span></div><div><b>${R.n ? pc(R.win) : '—'}</b><span>賺的比例${R.n ? `<br>隨便做 ${pc(R.cw)}` : ''}</span></div><div><b>${R.n ? `<span style="color:${colorOf(R.pts)}">${sgn(R.pts)}</span>` : '—'}</b><span>平均一張點數${R.n ? `<br>隨便做 ${sgn(R.ca)}` : ''}</span></div></div>
        <div class="bd-p">${judge}</div>
        <details data-k="coach-old"><summary>以前做起來怎樣</summary><ul>${K.bt.map(t => `<li>${esc(t)}</li>`).join('')}</ul></details>
        <details data-k="coach-ear"><summary>現在比較聽誰的</summary><table class="bd-t">${K.ear.map(x => `<tr><td>${esc(x.name)}</td><td>喊 ${x.n} 次</td><td>跟 ${pc(x.take)}</td></tr>`).join('')}</table><div class="wv-dim">最近一年的喊單，用現在學到的標準會跟幾成。每月重學，讀過 ${fmt(K.n)} 次喊單。</div></details>
        <details data-k="coach-log"><summary>每一筆${rows ? '' : '（還沒有）'}</summary>${rows ? `<table class="bd-t">${rows}</table><div class="wv-dim">兩張平均一張的點數，已扣成本。</div>` : ''}</details></div></details>`;
    };
    const live = d.who.filter(x => x.now), nm = x => (WHO[x.key] || [x.name])[0];
    rv.textContent = live.length ? live.map(x => `${nm(x)}${dir(x.now.side)}${x.now.pts != null ? ` ${sgn(x.now.pts)} 點` : '中'}`).join('、') : '盯盤中，現在沒有單';
    const B = [...d.who.map(x => ({ t: nm(x), me: 1, ...x.rec })), ...(d.coach ? [{ t: '教練', me: 1, ...d.coach.rec }] : []), ...d.board.filter(x => OTHER[x.key]).map(x => ({ t: OTHER[x.key], ...x }))].filter(x => x.n).sort((a, b) => b.pts - a.pts);
    el.innerHTML = `<div class="bd-p">△ <b>只記錄，不是進場單。</b>程式自己盯盤、自己對答案、定期重學。${d.next ? `<br>下一次看盤：${when(d.next)}` : ''}</div><button type="button" class="wv-learn" id="wv-watch-in">📈 看盤圖：每個人在哪裡進、哪裡出</button>${d.who.map(one).join('')}${coach(d.coach)}
      <details data-k="board"><summary>跟其他做法比${B.length ? '' : '（還沒有成績）'}</summary>${B.length ? `<table class="bd-t">${B.map(x => `<tr><td>${x.me ? `<b>${esc(x.t)}</b>` : esc(x.t)}</td><td>${x.n} 次 <small>賺 ${pc(x.win)}</small></td><td>${col(x.pts)}</td></tr>`).join('')}</table><div class="wv-dim">上線後的平均點數，從高排到低。次數少的時候只是運氣。</div>` : ''}</details>
      <details data-k="rule"><summary>怎麼盯、怎麼學</summary><ul>
        <li><b>看盤</b>：白天 08:50～12:35 每 15 分鐘、晚上 15:05～01:35 每半小時看一次，一次看 63 個線索：漲跌多少、離高低點多遠、均線、MACD、三種大小的波段、昨晚美股。</li>
        <li><b>記單</b>：分數夠高才做，多空都有。一次一筆，一個時段最多兩筆，不留倉。停利 200～500 點、停損 100～1,000 點，看最近波動大小調。</li>
        <li><b>對答案</b>：收盤後把每個時間點「做多會怎樣、做空會怎樣」都記成考題，下次重學一起讀。</li>
        <li><b>打分數</b>：每一筆都跟「同一個時間隨便做」比。滿 150 筆，而且勝率和點數都明顯贏，才算通過；明顯輸就叫停。</li></ul></details>`;
    $('wv-watch-in').onclick = e => page('watch', true, e.currentTarget);
    el.querySelectorAll('details').forEach(x => { x.open = stOpen.has(x.dataset.k); x.ontoggle = () => { if (x.open) stOpen.add(x.dataset.k); else stOpen.delete(x.dataset.k); }; });
  }

  // ── B254 波浪教學（小鴨數浪學堂）、B263 團隊看盤圖：蓋滿整頁的內頁，點了才載入，關掉回到原本的地方 ──
  const PAGES = { school: ['波浪教學', '/regime/static/wave-school.html?v=20261229b269'], watch: ['看盤圖', '/regime/static/watch.html?v=20261231b286'], practice: ['跑圖練習', '/regime/static/practice.html?v=20261231b290'] };
  function page(k, open, from) {
    const id = `wv-${k}`, [title, src] = PAGES[k];
    let w = $(id);
    if (open && !w) {
      w = document.createElement('div');
      w.id = id; w.className = 'wv-page'; w.setAttribute('role', 'dialog'); w.setAttribute('aria-label', title);
      w.innerHTML = `<div class="sc-bar"><button type="button" class="btn" id="${id}-x">← 回大盤解析</button></div><iframe src="${src}" title="${title}"></iframe>`;
      document.body.appendChild(w);
      $(`${id}-x`).onclick = () => page(k, false);
      document.addEventListener('keydown', e => { if (e.key === 'Escape' && !w.hidden) page(k, false); });
    }
    if (!w) return;
    if (open) w._from = from;
    w.hidden = !open;
    document.documentElement.style.overflow = open ? 'hidden' : '';
    const f = open ? $(`${id}-x`) : w._from && w._from.isConnected ? w._from : $(`${id}-btn`);
    if (f) f.focus({ preventScroll: true });
  }

  // ── 分頁 ──
  // B178 原本的分頁改成列：「看劇本 →」這類連結＝打開那一列、捲過去
  function setTab(tab) {
    const d = document.querySelector(`details.ap-row[data-row="${tab}"]`);
    if (!d) return;
    d.open = true;                                                     // 畫圖交給 toggle
    requestAnimationFrame(() => d.scrollIntoView({ behavior: 'smooth', block: 'start' }));
  }
  function onRowToggle(e) {
    const d = e.target;
    if (!d || !d.matches || !d.matches('details.ap-row[data-row]')) return;
    const k = d.dataset.row;
    if (d.open === OPEN.has(k)) return;                                // 重畫時本來就開著的，不用再畫一次
    if (d.open) OPEN.add(k); else OPEN.delete(k);
    lsSet('wv_open', [...OPEN].join(','));
    if (!d.open || !S) return;
    if (k === 'ck') drawCk();
    else if (k === 'chart') requestAnimationFrame(() => drawChart());   // 打開才量得到寬度（審查 R1 Gemini F3）
    else if (k === 'macro' && window.__regimeRedraw) requestAnimationFrame(() => window.__regimeRedraw());
  }
  function rowPreviews() {                                             // 列右邊的灰字＝不用點開就知道大概
    const set = (id, t) => { const el = $(id); if (el) el.textContent = t || ''; };
    const nz = T_().intra ? nestOf(st.tf) : null;
    set('wv-rv-plan', nz && nz.ok && nz.tiers && nz.tiers.status ? nz.tiers.status.split('；')[0] : '');
    const cp = S.composite, H = (cp && cp.horizons) || {}, dir = (cp && cp.dir) || {};
    set('wv-rv-chips', Object.keys(H).slice(0, 2).map(h => `${H[h]}${dir[h] && dir[h].score != null ? (dir[h].score > 0 ? '偏多' : dir[h].score < 0 ? '偏空' : '中性') : '—'}`).join('・'));
    const mo = panelData && panelData.result && panelData.result.moderator;
    set('wv-rv-ai', mo && mo.stance ? `圓桌：${mo.stance}` : '用這一頁的資料回答');
    const rgm = ((S.context || {}).regime || {}).label;
    set('wv-rv-macro', rgm ? String(rgm).replace(/^\S+\s/, '') : '');
  }

  // ── 控制 ──
  function bind() {
    document.querySelectorAll('[data-wv-sym]').forEach(b => b.onclick = () => {
      if (st.sym === b.dataset.wvSym) return;
      st.sym = b.dataset.wvSym; lsSet('wv_sym', st.sym);
      if (DATA[st.sym]) { S = DATA[st.sym]; render(); } else {
        document.querySelectorAll('[data-wv-sym]').forEach(x => x.classList.toggle('on', x.dataset.wvSym === st.sym));
        $('wv-msg').innerHTML = `⏳ ${st.sym === 'TX' ? '台指期' : '加權'}資料載入中…`; $('wv-msg').style.display = 'block';
      }
      load(false);
    });
    document.querySelectorAll('[data-wv-tf]').forEach(b => b.onclick = () => setTf(b.dataset.wvTf));
    document.addEventListener('toggle', onRowToggle, true);            // B178 toggle 不冒泡 → 在捕獲階段接
    const srcTap = e => { if (!(e.target.closest && e.target.closest('[data-src-warn]')) || (e.type === 'keydown' && e.key !== 'Enter' && e.key !== ' ')) return; e.preventDefault(); srcOpen = !srcOpen; paintPrice(); };
    $('wv-asof').addEventListener('click', srcTap);
    $('wv-asof').addEventListener('keydown', srcTap);
    document.addEventListener('click', e => {                          // 「看劇本 →」、頂部膠囊、現在怎麼做 → 打開那一列
      const x = e.target.closest && e.target.closest('[data-goto-tab], [data-open-row]');
      if (x && $('wv-root').contains(x)) { e.preventDefault(); setTab(x.dataset.gotoTab || x.dataset.openRow); }
    });
    document.querySelectorAll('[data-wv-deg]').forEach(b => b.onclick = () => { st.degSel = b.dataset.wvDeg; lsSet('wv_deg2', st.degSel); if (S) render(); });
    $('wv-school-btn').onclick = e => page('school', true, e.currentTarget);
    $('wv-watch-btn').onclick = e => page('watch', true, e.currentTarget);
    // B285 跑圖練習：在主網站裡就切到「研究 → 跑圖練習」那一頁（同一題才不會開兩份）；單獨開大盤解析才用蓋滿的內頁
    $('wv-practice-btn').onclick = e => { try { if (parent !== window && parent.switchTab) { parent.switchTab('practice'); return; } } catch (x) { /* 跨網域 */ } page('practice', true, e.currentTarget); };
    $('wv-alt').onclick = () => { st.alt = !st.alt; if (S) { renderHead(); drawChart(); } };
    document.querySelectorAll('[data-wv-show]').forEach(cb => cb.onchange = () => {
      st.show[cb.dataset.wvShow] = cb.checked;
      if (cb.dataset.wvShow === 'nest') lsSet('wv_nest_show', cb.checked ? '1' : '0');
      if (S) drawChart();
    });
    $('wv-refresh').onclick = async () => {
      $('wv-refresh').disabled = true;
      try { await fetch('/api/wave/refresh', { method: 'POST' }); } catch (e) { /* 照樣重新載入 */ }
      setTimeout(async () => { await load(true); $('wv-refresh').disabled = false; }, 15000);
    };
  }

  // 盤中判斷跟後端一樣（台北時間）：加權 週一～五 09:00～13:35；台指期 日盤 08:45～13:50、夜盤 15:00～05:05（週二～六凌晨）
  function isSession(sym) {
    const now = new Date(new Date().toLocaleString('en-US', { timeZone: 'Asia/Taipei' }));
    const m = now.getHours() * 60 + now.getMinutes(), wd = now.getDay();   // 0＝週日
    const weekday = wd >= 1 && wd <= 5;
    if (sym === 'TWII') return weekday && m >= 540 && m <= 815;
    if (weekday && m >= 525 && m <= 830) return true;
    if (weekday && m >= 900) return true;
    return wd >= 2 && wd <= 6 && m <= 305;
  }

  // 上方固定（10-29 用戶）：哨兵捲出畫面＝標題列已經黏在上面 → 加 .stuck 縮小
  function bindSticky() {
    const sen = $('wv-sticky-sentinel'), stk = $('wv-sticky');
    if (stk && 'ResizeObserver' in window) {                          // B162：標題列多高 → 圖表固定時放在它下面
      new ResizeObserver(() => document.documentElement.style.setProperty('--wv-sth', stk.offsetHeight + 'px')).observe(stk);
    }
    if (!sen || !stk || !('IntersectionObserver' in window)) return;
    new IntersectionObserver(([e]) => stk.classList.toggle('stuck', !e.isIntersecting && e.boundingClientRect.top < 0)).observe(sen);
  }

  window.addEventListener('DOMContentLoaded', () => {
    if (!$('wv-root')) return;
    bindSticky();
    bind();
    document.querySelectorAll('#wv-list details.ap-row[data-row]').forEach(d => { d.open = OPEN.has(d.dataset.row); });
    load(false);
    loadPanel();
    loadBigday();
    loadFutlog();
    loadStudy();
    // 盤中每 2 分鐘；總經分頁沒在看（iframe 藏起來）就不抓（PLAN-B77 C2）
    setInterval(() => { if (isSession(st.sym) && shown()) load(false); if (isSession('TX') && shown()) { loadBigday(); loadFutlog(); loadStudy(); } }, 120000);
    // B158 問問題：用這一頁的快照當資料，AI 回答＋建議（同一個商品、週期；最近 3 題當上下文）
    // B160 用戶「我上次問的問題要幫我保留下來」：問答存在伺服器，打開就載入以前的（新的在前；超過 5 題收起來）
    const TFN = t => (TF[t] || {}).name || t;
    const askItem = x => `<div class="wv-ask-a" data-id="${x.id || ''}"><div class="q">❓ ${esc(x.q)}<small class="wv-dim">（${esc(x.ts || '')}・${esc(x.sym === 'TX' ? '台指期' : '加權')}・${esc(TFN(x.tf))}）</small>`
      + (x.id ? `<button type="button" class="wv-ask-del" title="刪掉這一題" data-del="${x.id}">✕</button>` : '') + `</div>`
      + `<div class="a">${esc(x.answer || '')}</div>`
      + (x.warn && x.warn.length ? `<div class="w">⚠ 回答裡有系統沒算過的數字：${x.warn.map(v => fmt(v)).join('、')}（請以網站上的價位為準）</div>` : '')
      + `<div class="m">${esc(x.who || '')} ${esc(x.model || '')}${x.sec != null ? `・${x.sec} 秒` : ''}・用的是 ${esc(x.asof || '')} 的資料</div></div>`;
    const askPaint = rows => {
      const out = $('wv-ask-out');
      if (!out) return;
      const head = rows.slice(0, 5).map(askItem).join(''), rest = rows.slice(5);
      out.innerHTML = head + (rest.length ? `<details class="wv-ask-old"><summary>以前問過的 ${rest.length} 題</summary>${rest.map(askItem).join('')}</details>` : '');
    };
    let askRows = [];
    const askLoad = async () => {
      try { askRows = (await (await fetch('/api/wave/ask/history?limit=100')).json()).rows || []; askPaint(askRows); } catch (e) { /* 讀不到就先空著 */ }
    };
    const askGo = async q => {
      q = (q || '').trim();
      const out = $('wv-ask-out'), btn = $('wv-ask-go');
      if (!q || !out || btn.disabled) return;
      btn.disabled = true; btn.textContent = '思考中…';
      const box = document.createElement('div');
      box.className = 'wv-ask-a';
      box.innerHTML = `<div class="q">❓ ${esc(q)}<small class="wv-dim">（${esc(st.sym === 'TX' ? '台指期' : '加權')}・${esc(TFN(st.tf))}）</small></div><div class="a wv-dim">AI 讀網站資料中，約 10～40 秒…</div>`;
      out.prepend(box);
      try {
        const r = await (await fetch('/api/wave/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ sym: st.sym, tf: st.tf, q }) })).json();
        if (!r.ok) { box.querySelector('.a').textContent = r.msg || r.detail || '沒回答成功'; box.querySelector('.a').classList.remove('wv-dim'); }
        else { $('wv-ask-q').value = ''; await askLoad(); }
      } catch (e) { box.querySelector('.a').textContent = '連線失敗：' + (e.message || e); }
      btn.disabled = false; btn.textContent = '問';
    };
    if ($('wv-ask-form')) {
      $('wv-ask-form').addEventListener('submit', e => { e.preventDefault(); askGo($('wv-ask-q').value); });
      document.querySelectorAll('.wv-ask-chips button').forEach(b => b.addEventListener('click', () => { $('wv-ask-q').value = b.dataset.q; askGo(b.dataset.q); }));
      $('wv-ask-out').addEventListener('click', async e => {
        const id = e.target && e.target.dataset && e.target.dataset.del;
        if (!id || !confirm('刪掉這一題？')) return;
        await fetch('/api/wave/ask/' + encodeURIComponent(id), { method: 'DELETE' });
        askRows = askRows.filter(x => String(x.id) !== String(id)); askPaint(askRows);
      });
      askLoad();
    }
    setInterval(pollQuote, 15000);                                    // B108 即時價每 15 秒
    setInterval(tickAgo, 1000);
    document.addEventListener('visibilitychange', () => { if (shown() && isSession(st.sym)) { pollQuote(); if (S && Date.now() / 1000 - ((S.asof || {}).ts || 0) > 120) load(false); } });
  });
  // B164 引擎那段白話先收 3 行，點一下展開／收起
  document.addEventListener('click', e => { const w = e.target.closest('.hv-who.eng'); if (w) w.classList.toggle('open'); });
})();
