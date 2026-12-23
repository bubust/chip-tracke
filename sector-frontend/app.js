/**
 * app.js — 台股產業輪動引擎 V1 前端
 */

const BASE = "";  // 同源

// ── 狀態 ────────────────────────────────────────────────────────────────────
let _sectors = [];       // 當前表格資料
let _sortKey = "relative_rank_5d";
let _sortAsc = true;
let _currentTab = "rank";  // rank | change | event | events-list
let _statusTimer = null;

// ── localStorage 快取 ───────────────────────────────────────────────────────

const _LS_KEY = "sector_cache_v1";

function _saveCache(sectors, date) {
  try {
    localStorage.setItem(_LS_KEY, JSON.stringify({ sectors, date, saved: Date.now() }));
  } catch (e) {}
}

function _loadCache() {
  try {
    const raw = localStorage.getItem(_LS_KEY);
    if (!raw) return null;
    const obj = JSON.parse(raw);
    // 快取超過 24 小時視為過期
    if (Date.now() - (obj.saved || 0) > 86400000) return null;
    return obj;
  } catch (e) { return null; }
}

// ── 初始化 ──────────────────────────────────────────────────────────────────

async function init() {
  // 先顯示 localStorage 快取（讓頁面重整後立刻有資料）
  const cache = _loadCache();
  if (cache && cache.sectors && cache.sectors.length > 0) {
    _sectors = cache.sectors;
    renderTable(_sectors);
    showLoading(false);
    // 在 header 顯示快取說明
    const dateBadge = document.getElementById("stat-date");
    if (dateBadge && cache.date) dateBadge.textContent = cache.date + "（快取）";
  }
  await loadStatus();
  await loadSectors(_currentTab);
  // 每 60s 自動刷狀態，只在產業分頁看得到時（PLAN-B77 C2：以前藏在背景也每 30 秒打）
  const _shown = () => { if (document.visibilityState !== "visible") return false; try { const fe = window.frameElement; return !fe || fe.offsetParent !== null; } catch (e) { return true; } };
  _statusTimer = setInterval(() => { if (_shown()) loadStatus(); }, 60000);
}

// ── 狀態列 ──────────────────────────────────────────────────────────────────

async function loadStatus() {
  try {
    const r = await fetch(`${BASE}/sector/api/status`);
    const d = await r.json();

    document.getElementById("stat-sectors").textContent = d.sector_count ?? "—";
    document.getElementById("stat-stocks").textContent = d.stock_count ?? "—";
    document.getElementById("stat-date").textContent = formatDate(d.latest_date) || "尚無資料";

    const dot = document.getElementById("status-dot");
    const runTxt = document.getElementById("engine-running-txt");
    if (d.engine_running) {
      dot.className = "status-dot running";
      runTxt.style.display = "";
    } else {
      dot.className = d.initialized ? "status-dot ok" : "status-dot";
      runTxt.style.display = "none";
    }

    // 若未初始化，顯示提示
    if (!d.initialized) {
      showEmpty("尚未初始化", "請點擊右上角「初始化」按鈕，從 FinMind 建立產業對照表");
    }
  } catch (e) {
    console.error("loadStatus:", e);
  }
}

// ── 排序 Tab ────────────────────────────────────────────────────────────────

function switchSortTab(tab, el) {
  _currentTab = tab;
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
  el.classList.add("active");

  if (tab === "events-list") {
    document.getElementById("sectors-panel").style.display = "none";
    document.getElementById("detail-panel").style.display = "none";
    document.getElementById("events-panel").style.display = "";
    document.getElementById("bubble-panel").style.display = "none";
    loadEvents();
  } else if (tab === "bubble") {
    document.getElementById("sectors-panel").style.display = "none";
    document.getElementById("detail-panel").style.display = "none";
    document.getElementById("events-panel").style.display = "none";
    document.getElementById("bubble-panel").style.display = "";
    renderBubbleChart(_sectors.length > 0 ? _sectors : null);
    if (!_rs) loadRs();
  } else {
    document.getElementById("events-panel").style.display = "none";
    document.getElementById("detail-panel").style.display = "none";
    document.getElementById("sectors-panel").style.display = "";
    document.getElementById("bubble-panel").style.display = "none";
    loadSectors(tab);
  }
}

// ── 載入產業列表 ─────────────────────────────────────────────────────────────

async function loadSectors(tab) {
  const sortByMap = {
    rank: "rank5d",
    change: "rank_change",
    event: "event",
  };
  const sortBy = sortByMap[tab] || "rank5d";

  showLoading(true);
  try {
    const r = await fetch(`${BASE}/sector/api/sectors?sort_by=${sortBy}`);
    const d = await r.json();
    const fresh = d.sectors || [];
    if (fresh.length > 0) {
      _sectors = fresh;
      renderTable(_sectors);
      _saveCache(fresh, d.date);  // 成功時存快取
    } else if (_sectors.length === 0) {
      // API 空且沒有快取 → 顯示「無資料」
      renderTable([]);
    }
    // 若 API 空但有快取，保留快取畫面不清除
  } catch (e) {
    showToast("載入失敗：" + e.message, "err");
    if (_sectors.length === 0) showEmpty("載入失敗", "請重新整理頁面或點擊「初始化/更新」");
  } finally {
    showLoading(false);
  }
}

// ── 表格渲染 ─────────────────────────────────────────────────────────────────

function renderTable(sectors) {
  if (!sectors || sectors.length === 0) {
    showEmpty("尚無資料", "請先初始化並執行計算");
    return;
  }

  document.getElementById("sectors-panel").style.display = "";
  document.getElementById("loading-indicator").style.display = "none";

  const tbody = document.getElementById("sectors-tbody");
  tbody.innerHTML = "";

  sectors.forEach((s, i) => {
    const tr = document.createElement("tr");
    tr.id = `row-${i}`;
    tr.innerHTML = buildSectorRow(s, i);
    tbody.appendChild(tr);

    // 展開列（預設隱藏）
    const expandTr = document.createElement("tr");
    expandTr.id = `expand-${i}`;
    expandTr.className = "expand-row";
    expandTr.style.display = "none";
    expandTr.innerHTML = `<td colspan="12"><div class="expand-inner" id="expand-inner-${i}"></div></td>`;
    tbody.appendChild(expandTr);
  });
}

function buildSectorRow(s, i) {
  const name = s.sector_name || s.sector_id;
  const trend = s.trend_state || "—";
  const trendBadge = trendBadgeHtml(trend);

  const rank5 = rankHtml(s.relative_rank_5d, _sectors.length);
  const rank20 = rankHtml(s.relative_rank_20d, _sectors.length);
  const rank60 = rankHtml(s.relative_rank_60d, _sectors.length);

  const rankTrend = rankTrendHtml(s.rank_trend, s.rank_change_5d);
  const ret5 = retHtml(s.return_ew_5d);
  const ret20 = retHtml(s.return_ew_20d);

  const evBadge = s.structure_event ? eventBadgeHtml(s.structure_event) : '<span style="color:var(--muted)">—</span>';
  const healthBadge = healthBadgeHtml(s.internal_health);
  const regimeBadge = s.sector_regime
    ? `<span class="regime-chip regime-${s.sector_regime}">${s.sector_regime}</span>`
    : '<span style="color:var(--muted)">—</span>';

  return `
    <td style="font-weight:600;cursor:pointer" onclick="toggleDetail(${i}, '${escHtml(s.sector_id)}')">${name}</td>
    <td>${regimeBadge}</td>
    <td>${trendBadge}</td>
    <td>${rank5}</td>
    <td>${rank20}</td>
    <td>${rank60}</td>
    <td>${rankTrend}</td>
    <td>${ret5}</td>
    <td>${ret20}</td>
    <td>${evBadge}</td>
    <td>${healthBadge}</td>
    <td><button class="btn" style="padding:3px 8px;font-size:.75rem" onclick="openDetail('${escHtml(s.sector_id)}')">詳細</button></td>
  `;
}

// ── 行內展開 ────────────────────────────────────────────────────────────────

async function toggleDetail(i, sectorId) {
  const expandTr = document.getElementById(`expand-${i}`);
  const mainTr = document.getElementById(`row-${i}`);
  if (expandTr.style.display === "none") {
    expandTr.style.display = "";
    mainTr.classList.add("expanded");
    const inner = document.getElementById(`expand-inner-${i}`);
    inner.innerHTML = '<div class="loading"><div class="spinner"></div> 載入中...</div>';
    try {
      const r = await fetch(`${BASE}/sector/api/sector/${encodeURIComponent(sectorId)}?days=30`);
      const d = await r.json();
      inner.innerHTML = buildExpandContent(d.latest, d.stocks);
      // 非同步載入個股明細
      loadExpandStocks(sectorId, d.latest?.sector_id || sectorId);
    } catch (e) {
      inner.innerHTML = '<span style="color:var(--red)">載入失敗</span>';
    }
  } else {
    expandTr.style.display = "none";
    mainTr.classList.remove("expanded");
  }
}

function buildExpandContent(latest, stocks) {
  if (!latest) return "無資料";

  const items = [
    ["指數水位", latest.index_level?.toFixed(2)],
    ["MA20", latest.ma20?.toFixed(2)],
    ["MA60", latest.ma60?.toFixed(2)],
    ["MA120", latest.ma120?.toFixed(2)],
    ["MA60 斜率", latest.ma60_slope !== null ? (latest.ma60_slope * 100).toFixed(3) + "%" : "—"],
    ["1D 報酬", pctFmt(latest.return_ew_1d)],
    ["5D 報酬", pctFmt(latest.return_ew_5d)],
    ["20D 報酬", pctFmt(latest.return_ew_20d)],
    ["60D 報酬", pctFmt(latest.return_ew_60d)],
    ["中位數 1D", pctFmt(latest.return_median_1d)],
    ["漲跌比", latest.breadth_up_ratio !== null ? (latest.breadth_up_ratio * 100).toFixed(1) + "%" : "—"],
    ["站上MA20", latest.above_ma20_ratio !== null ? (latest.above_ma20_ratio * 100).toFixed(1) + "%" : "—"],
    ["站上MA60", latest.above_ma60_ratio !== null ? (latest.above_ma60_ratio * 100).toFixed(1) + "%" : "—"],
    ["量能偏多比", latest.up_volume_ratio !== null ? (latest.up_volume_ratio * 100).toFixed(1) + "%" : "—"],
    ["Top3 貢獻", latest.top3_contribution !== null ? (latest.top3_contribution * 100).toFixed(1) + "%" : "—"],
    ["Swing High", latest.swing_high?.toFixed(2) + (latest.swing_high_date ? ` (${formatDate(latest.swing_high_date)})` : "") || "—"],
    ["Swing Low",  latest.swing_low?.toFixed(2)  + (latest.swing_low_date  ? ` (${formatDate(latest.swing_low_date)})` : "")  || "—"],
    ["市場相對 5D", latest.market_relative_5d !== null ? pctFmt(latest.market_relative_5d) : "—"],
    ["轉換狀態", latest.transition_state || "None"],
    ["股票數", latest.stock_count],
  ];

  const gridItems = items.map(([label, val]) =>
    `<div class="detail-item"><span class="detail-label">${label}</span><span class="detail-value">${val ?? "—"}</span></div>`
  ).join("");

  return `
    <div class="expand-section">
      <h4>詳細指標</h4>
      <div class="detail-grid">${gridItems}</div>
    </div>
    <div class="expand-section" style="flex:1;min-width:240px">
      <h4>成份股（${(stocks || []).length} 支）</h4>
      <div id="expand-stocks-${latest.sector_id || 'x'}" class="expand-stocks-wrap">
        <div style="color:var(--muted);font-size:.78rem">載入中…</div>
      </div>
    </div>
  `;
}

// ── 個股明細表格 ────────────────────────────────────────────────────────────────

async function loadExpandStocks(sectorId, domId) {
  const el = document.getElementById(`expand-stocks-${domId}`);
  if (!el) return;
  try {
    const r = await fetch(`${BASE}/sector/api/sector/${encodeURIComponent(sectorId)}/stocks`);
    const d = await r.json();
    el.innerHTML = renderStocksTable(d.stocks || []);
  } catch (e) {
    if (el) el.innerHTML = '<span style="color:var(--red)">載入失敗</span>';
  }
}

// ── 成份股連到主網站的 K 線圖／深度分析（B61）；單獨開 /sector/ 時退回這頁自己的小 K 線 ──
function _mainApp() {
  try { return window.parent !== window && typeof window.parent.openChartExternal === 'function' ? window.parent : null; } catch (e) { return null; }
}
function _tableList(el) {
  const t = el && el.closest('table');
  return t ? [...t.querySelectorAll('[data-sid]')].map(x => ({ id: x.dataset.sid, name: x.dataset.name || '' })) : [];
}
function openMainChart(sid, name, el) {
  const p = _mainApp();
  if (!p) return openKline(sid, name, el && el.closest('#sdp-stocks') ? _sectorStocks : null);
  p.openChartExternal(sid, name, _tableList(el), '產業輪動');
}
function openMainDeep(sid, name) {
  const p = _mainApp();
  if (p && typeof p.openDeepPanel === 'function') p.openDeepPanel(sid, name);
  else openKline(sid, name, _sectorStocks.some(x => x.stock_id === sid) ? _sectorStocks : null);
}
function _stockCells(sid, name) {
  const n = String(name || '').replace(/['"\<>&]/g, '');
  return `<a class="stock-link" data-sid="${sid}" data-name="${escHtml(n)}" title="開 K 線圖" style="cursor:pointer;font-weight:600;color:var(--accent);text-decoration:underline dotted" onclick="openMainChart('${sid}','${n}',this)">${sid}</a>`;
}
function _deepBtn(sid, name) {
  const n = String(name || '').replace(/['"\<>&]/g, '');
  return `<button class="btn sm ghost" title="深度分析" style="padding:1px 6px;font-size:.72rem;margin-left:4px" onclick="event.stopPropagation();openMainDeep('${sid}','${n}')">🔬</button>`;
}

function renderStocksTable(stocks) {
  if (!stocks || stocks.length === 0) return '<div style="color:var(--muted);font-size:.8rem">無資料</div>';
  const rows = stocks.map(s => {
    const ret = s.return_20d;
    const retCls = ret === null ? '' : ret > 0 ? 'ret-pos' : ret < 0 ? 'ret-neg' : '';
    const retStr = ret === null ? '—' : (ret > 0 ? '+' : '') + ret.toFixed(2) + '%';
    const vol = s.volume ? (s.volume >= 10000 ? (s.volume/10000).toFixed(1)+'萬' : s.volume.toLocaleString()) : '—';
    return `<tr>
      <td>${_stockCells(s.stock_id, s.name)}</td>
      <td style="color:var(--text-dim);white-space:nowrap">${escHtml(s.name || '—')}${_deepBtn(s.stock_id, s.name)}</td>
      <td style="text-align:right">${s.close != null ? s.close.toFixed(2) : '—'}</td>
      <td style="text-align:right;color:var(--muted)">${vol}</td>
      <td class="${retCls}" style="text-align:right;font-weight:600">${retStr}</td>
    </tr>`;
  }).join('');
  return `<div style="overflow-x:auto;max-height:300px;overflow-y:auto">
    <table style="width:100%;border-collapse:collapse;font-size:.78rem">
      <thead><tr style="color:var(--muted);border-bottom:1px solid var(--border)">
        <th style="padding:4px 6px;text-align:left">股號</th>
        <th style="padding:4px 6px;text-align:left">股名</th>
        <th style="padding:4px 6px;text-align:right">股價</th>
        <th style="padding:4px 6px;text-align:right">成交量(張)</th>
        <th style="padding:4px 6px;text-align:right">20日漲幅</th>
      </tr></thead>
      <tbody>${rows}</tbody>
    </table>
  </div>`;
}

// ── 產業詳細頁 ────────────────────────────────────────────────────────────────

async function openDetail(sectorId) {
  document.getElementById("sectors-panel").style.display = "none";
  document.getElementById("events-panel").style.display = "none";
  const detailPanel = document.getElementById("detail-panel");
  detailPanel.style.display = "";
  document.getElementById("detail-content").innerHTML = '<div class="loading"><div class="spinner"></div> 載入中...</div>';

  try {
    const r = await fetch(`${BASE}/sector/api/sector/${encodeURIComponent(sectorId)}?days=60`);
    const d = await r.json();
    renderDetailPage(d);
    // 非同步載入個股明細
    const sr = await fetch(`${BASE}/sector/api/sector/${encodeURIComponent(sectorId)}/stocks`);
    const sd = await sr.json();
    const el = document.getElementById("detail-stocks-wrap");
    if (el) el.innerHTML = renderStocksTable(sd.stocks || []);
  } catch (e) {
    document.getElementById("detail-content").innerHTML = `<div style="color:var(--red)">載入失敗：${e.message}</div>`;
  }
}

function renderDetailPage(d) {
  const s = d.latest || {};
  const name = s.sector_name || s.sector_id || d.sector_id || '';

  const metrics = [
    { label: "趨勢狀態", value: trendBadgeHtml(s.trend_state) },
    { label: "5D 排名", value: rankHtml(s.relative_rank_5d, null) },
    { label: "20D 排名", value: rankHtml(s.relative_rank_20d, null) },
    { label: "排名趨勢", value: rankTrendHtml(s.rank_trend, s.rank_change_5d) },
    { label: "5D 報酬", value: `<span class="${retClass(s.return_ew_5d)}">${pctFmt(s.return_ew_5d)}</span>` },
    { label: "20D 報酬", value: `<span class="${retClass(s.return_ew_20d)}">${pctFmt(s.return_ew_20d)}</span>` },
    { label: "60D 報酬", value: `<span class="${retClass(s.return_ew_60d)}">${pctFmt(s.return_ew_60d)}</span>` },
    { label: "指數水位", value: s.index_level?.toFixed(2) ?? "—" },
    { label: "健康度", value: healthBadgeHtml(s.internal_health) },
    { label: "漲跌比", value: s.breadth_up_ratio !== null && s.breadth_up_ratio !== undefined ? `<div class="health-bar-wrap"><div class="health-bar"><div class="health-bar-fill" style="width:${(s.breadth_up_ratio*100).toFixed(0)}%;background:${s.breadth_up_ratio>=0.5?'var(--up)':'var(--down)'}"></div></div>${(s.breadth_up_ratio*100).toFixed(1)}%</div>` : "—" },
    { label: "站上MA20", value: s.above_ma20_ratio !== null && s.above_ma20_ratio !== undefined ? `${(s.above_ma20_ratio*100).toFixed(1)}%` : "—" },
    { label: "結構事件", value: s.structure_event ? eventBadgeHtml(s.structure_event) : "—" },
  ];

  const metricCards = metrics.map(m =>
    `<div class="metric-card"><div class="metric-label">${m.label}</div><div class="metric-value">${m.value}</div></div>`
  ).join("");

  // 歷史事件
  const events = (d.events || []).map(ev =>
    `<div class="event-card">
      <span class="event-date">${formatDate(ev.observation_date)}</span>
      ${eventBadgeHtml(ev.event_type)}
      <span class="event-detail">參考價 ${ev.reference_price?.toFixed(2) ?? "—"} | 事件價 ${ev.event_price?.toFixed(2) ?? "—"}</span>
      <span style="color:var(--muted);font-size:.75rem">${ev.confirmation_status}</span>
    </div>`
  ).join("") || '<div style="color:var(--muted);font-size:.85rem">無近期事件</div>';

  // 歷史資料表格
  const historyRows = (d.history || []).slice(-20).reverse().map(h =>
    `<tr>
      <td>${formatDate(h.observation_date)}</td>
      <td>${h.index_level?.toFixed(2) ?? "—"}</td>
      <td class="${retClass(h.return_ew_1d)}">${pctFmt(h.return_ew_1d)}</td>
      <td class="${retClass(h.return_ew_5d)}">${pctFmt(h.return_ew_5d)}</td>
      <td>${h.ma20?.toFixed(2) ?? "—"}</td>
      <td>${h.ma60?.toFixed(2) ?? "—"}</td>
      <td>${trendBadgeHtml(h.trend_state)}</td>
      <td>${h.relative_rank_5d ?? "—"}</td>
    </tr>`
  ).join("");

  document.getElementById("detail-content").innerHTML = `
    <div class="detail-header">
      <h2>${name}</h2>
      <div class="meta">觀察日：${formatDate(s.observation_date)} | 股票數：${s.stock_count ?? "—"} | ${s.sector_regime ? `<span class="regime-chip regime-${s.sector_regime}">${s.sector_regime}</span>` : ""}</div>
    </div>

    <div class="metrics-grid">${metricCards}</div>

    <div style="margin-bottom:20px">
      <h4 style="color:var(--muted);margin-bottom:10px;font-size:.85rem">近期結構事件</h4>
      <div class="event-list">${events}</div>
    </div>

    <div>
      <h4 style="color:var(--muted);margin-bottom:10px;font-size:.85rem">歷史資料（最近 20 天）</h4>
      <div class="tbl-wrap">
        <table>
          <thead>
            <tr>
              <th>日期</th><th>指數</th><th>1D%</th><th>5D%</th>
              <th>MA20</th><th>MA60</th><th>趨勢</th><th>5D#</th>
            </tr>
          </thead>
          <tbody>${historyRows}</tbody>
        </table>
      </div>
    </div>

    <div style="margin-top:20px">
      <h4 style="color:var(--muted);margin-bottom:10px;font-size:.85rem">成份股（${(d.stocks||[]).length} 支）</h4>
      <div id="detail-stocks-wrap"><div style="color:var(--muted);font-size:.8rem">載入中…</div></div>
    </div>
  `;
}

function backToList() {
  document.getElementById("detail-panel").style.display = "none";
  if (_currentTab === "events-list") {
    document.getElementById("events-panel").style.display = "";
  } else {
    document.getElementById("sectors-panel").style.display = "";
  }
}

// ── 事件記錄 ────────────────────────────────────────────────────────────────

async function loadEvents() {
  const container = document.getElementById("events-list-container");
  container.innerHTML = '<div class="loading"><div class="spinner"></div> 載入中...</div>';
  try {
    const r = await fetch(`${BASE}/sector/api/events?limit=50`);
    const d = await r.json();
    const events = d.events || [];
    if (events.length === 0) {
      container.innerHTML = '<div class="empty-state"><h3>尚無事件記錄</h3><p>請先執行計算</p></div>';
      return;
    }
    container.innerHTML = events.map(ev =>
      `<div class="event-card">
        <span class="event-date">${formatDate(ev.observation_date)}</span>
        <span class="event-sector">${ev.sector_name || ev.sector_id}</span>
        ${eventBadgeHtml(ev.event_type)}
        <span class="event-detail">參考價 <b>${ev.reference_price?.toFixed(2) ?? "—"}</b> | 事件價 <b>${ev.event_price?.toFixed(2) ?? "—"}</b></span>
        <span style="color:var(--muted);font-size:.75rem">${ev.confirmation_status}</span>
      </div>`
    ).join("");
  } catch (e) {
    container.innerHTML = `<div style="color:var(--red)">載入失敗：${e.message}</div>`;
  }
}

// ── 排序 ────────────────────────────────────────────────────────────────────

let _lastSortKey = null;
let _lastSortAsc = true;

function sortTable(key) {
  if (_lastSortKey === key) {
    _lastSortAsc = !_lastSortAsc;
  } else {
    _lastSortKey = key;
    _lastSortAsc = key.startsWith("return") ? false : true;
  }

  const sorted = [..._sectors].sort((a, b) => {
    let va = a[key], vb = b[key];
    if (va === null || va === undefined) return 1;
    if (vb === null || vb === undefined) return -1;
    if (typeof va === "number") return _lastSortAsc ? va - vb : vb - va;
    return _lastSortAsc
      ? String(va).localeCompare(String(vb))
      : String(vb).localeCompare(String(va));
  });

  // 更新表頭箭頭
  document.querySelectorAll("th").forEach(th => th.classList.remove("sorted"));
  renderTable(sorted);
}

// ── Actions ──────────────────────────────────────────────────────────────────

async function triggerSmartRefresh() {
  const btn = document.getElementById("btn-smart-refresh");
  btn.disabled = true;

  try {
    // 先查狀態
    const st = await fetch(`${BASE}/sector/api/status`).then(r => r.json()).catch(() => null);

    if (!st || !st.initialized) {
      // 未初始化：先 init 再等待，然後 refresh
      btn.textContent = "初始化中...";
      showToast("尚未初始化，開始從 FinMind 建立產業對照表...", "ok");
      await fetch(`${BASE}/sector/api/init`, { method: "POST" });

      // 輪詢等待初始化完成（最多 5 分鐘）
      let waited = 0;
      await new Promise(resolve => {
        const poll = setInterval(async () => {
          waited += 10;
          const s = await fetch(`${BASE}/sector/api/status`).then(r => r.json()).catch(() => null);
          if ((s && s.initialized) || waited > 300) {
            clearInterval(poll);
            resolve();
          }
        }, 10000);
      });
    }

    // 執行更新計算
    btn.textContent = "計算中...";
    const r = await fetch(`${BASE}/sector/api/refresh?days_back=120`, { method: "POST" });
    const d = await r.json();
    if (d.ok) {
      showToast("引擎已開始計算（約需 3~10 分鐘）", "ok");
      const poll = setInterval(async () => {
        const s = await fetch(`${BASE}/sector/api/status`).then(r => r.json()).catch(() => null);
        if (s && !s.engine_running) {
          clearInterval(poll);
          btn.disabled = false;
          btn.textContent = "🔄 初始化/更新";
          await loadStatus();
          await loadSectors(_currentTab);
          showToast("更新完成！", "ok");
        }
      }, 10000);
    } else {
      showToast(d.message || "啟動失敗", "err");
      btn.disabled = false;
      btn.textContent = "🔄 初始化/更新";
    }
  } catch (e) {
    showToast("請求失敗：" + e.message, "err");
    btn.disabled = false;
    btn.textContent = "🔄 初始化/更新";
  }
}

// 保留舊名稱相容
async function triggerRefresh() { return triggerSmartRefresh(); }
async function triggerInit()    { return triggerSmartRefresh(); }

// ── UI helpers ────────────────────────────────────────────────────────────────

function trendBadgeHtml(trend) {
  const map = { BULL: ["badge-bull", "多頭"], BEAR: ["badge-bear", "空頭"], RANGE: ["badge-range", "盤整"] };
  const [cls, label] = map[trend] || ["badge-stable", trend || "—"];
  return `<span class="badge ${cls}">${label}</span>`;
}

function rankHtml(rank, total) {
  if (rank === null || rank === undefined) return '<span style="color:var(--muted)">—</span>';
  let cls = "rank-num";
  if (total && rank <= Math.ceil(total * 0.15)) cls += " rank-top3";
  else if (total && rank >= Math.ceil(total * 0.85)) cls += " rank-bot3";
  return `<span class="${cls}">${rank}</span>`;
}

function rankTrendHtml(trend, change) {
  const changeStr = change !== null && change !== undefined
    ? ` (${change > 0 ? "+" : ""}${change})`
    : "";
  if (trend === "STRENGTHENING") return `<span class="badge badge-strong arrow-up">↑↑ 強化${changeStr}</span>`;
  if (trend === "WEAKENING")     return `<span class="badge badge-weak arrow-down">↓↓ 弱化${changeStr}</span>`;
  return `<span class="badge badge-stable">→ 穩定${changeStr}</span>`;
}

function eventBadgeHtml(event) {
  const labels = {
    BREAKOUT:        "突破",
    BREAKDOWN:       "跌破",
    FALSE_BREAKDOWN: "假跌破",
    FALSE_BREAKOUT:  "假突破",
    RECLAIM:         "收復",
  };
  const label = labels[event] || event;
  return `<span class="badge-event badge-event-${event}">${label}</span>`;
}

function healthBadgeHtml(health) {
  const map = {
    HEALTHY:      ["badge-strong", "健康"],
    CONCENTRATED: ["badge-range",  "集中"],
    WEAK:         ["badge-weak",   "弱勢"],
    IMPROVING:    ["badge-strong", "改善"],
    DETERIORATING:["badge-weak",  "惡化"],
    STABLE:       ["badge-stable", "穩定"],
  };
  const [cls, label] = map[health] || ["badge-stable", health || "—"];
  return `<span class="badge ${cls}">${label}</span>`;
}

function retClass(val) {
  if (val === null || val === undefined) return "ret-neu";
  return val > 0 ? "ret-pos" : val < 0 ? "ret-neg" : "ret-neu";
}

function retHtml(val) {
  if (val === null || val === undefined) return '<span class="ret-neu">—</span>';
  const pct = (val * 100).toFixed(2);
  const sign = val > 0 ? "+" : "";
  return `<span class="${retClass(val)}">${sign}${pct}%</span>`;
}

function pctFmt(val) {
  if (val === null || val === undefined) return "—";
  const pct = (val * 100).toFixed(2);
  const sign = val > 0 ? "+" : "";
  return `${sign}${pct}%`;
}

function formatDate(d) {
  if (!d) return "—";
  const s = String(d);
  if (s.length === 8) return `${s.slice(0, 4)}/${s.slice(4, 6)}/${s.slice(6, 8)}`;
  if (s.includes("T")) return s.slice(0, 10);
  return s;
}

function escHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;"
  }[c]));
}

function showLoading(show) {
  const el = document.getElementById("loading-indicator");
  if (show) {
    el.style.display = "";
    document.getElementById("sectors-panel").style.display = "none";
  } else {
    el.style.display = "none";
    document.getElementById("sectors-panel").style.display = "";
  }
}

function showEmpty(title, msg) {
  document.getElementById("loading-indicator").style.display = "none";
  document.getElementById("sectors-panel").style.display = "";
  document.getElementById("sectors-tbody").innerHTML =
    `<tr><td colspan="12">
      <div class="empty-state">
        <h3>${title}</h3>
        <p style="margin-top:6px;font-size:.85rem">${msg}</p>
      </div>
    </td></tr>`;
}

function showToast(msg, type = "ok") {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.className = `toast show ${type}`;
  setTimeout(() => { t.className = "toast"; }, 3000);
}

// ── 樹狀熱力圖 ─────────────────────────────────────────────────────────────

function heatBg(ret5d) {
  const p = (ret5d || 0) * 100;
  if (p >= 5)    return '#155d27';
  if (p >= 3)    return '#1a7f37';
  if (p >= 1.5)  return '#238c45';
  if (p >= 0.5)  return '#2da44e';
  if (p > 0)     return '#3db868';
  if (p <= -5)   return '#7a1f1a';
  if (p <= -3)   return '#943028';
  if (p <= -1.5) return '#ad3a30';
  if (p <= -0.5) return '#c94a3f';
  if (p < 0)     return '#d9605a';
  return '#3d444d';
}

// Squarified treemap 算法
function squarifyLayout(items, x0, y0, w, h, rects) {
  if (!items.length) return;
  if (items.length === 1) { rects.push({...items[0], x:x0, y:y0, w, h}); return; }

  const short = Math.min(w, h);
  let bestN = 1, bestWorst = Infinity, rowArea = 0;

  for (let n = 1; n <= items.length; n++) {
    rowArea += items[n-1].area;
    const rowLen = rowArea / short;
    let worst = 0, acc = 0;
    for (let k = 0; k < n; k++) {
      const side = items[k].area / rowLen;
      worst = Math.max(worst, Math.max(rowLen / side, side / rowLen));
    }
    if (worst < bestWorst) { bestWorst = worst; bestN = n; }
    else break;
  }

  const row = items.slice(0, bestN);
  const rest = items.slice(bestN);
  const rowArea2 = row.reduce((s, i) => s + i.area, 0);
  const rowLen = rowArea2 / short;

  if (w >= h) {
    let cy = y0;
    for (const item of row) {
      const ih = item.area / rowLen;
      rects.push({...item, x:x0, y:cy, w:rowLen, h:ih});
      cy += ih;
    }
    squarifyLayout(rest, x0 + rowLen, y0, w - rowLen, h, rects);
  } else {
    let cx = x0;
    for (const item of row) {
      const iw = item.area / rowLen;
      rects.push({...item, x:cx, y:y0, w:iw, h:rowLen});
      cx += iw;
    }
    squarifyLayout(rest, x0, y0 + rowLen, w, h - rowLen, rects);
  }
}

let _bubbleSectors = null;
let _bubbleSelected = null;
let _bubbleResizeTimer = null;
window.addEventListener('resize', () => {
  clearTimeout(_bubbleResizeTimer);
  _bubbleResizeTimer = setTimeout(() => {
    const p = document.getElementById('bubble-panel');
    if (_bubbleSectors && p && p.style.display !== 'none') renderBubbleChart(_bubbleSectors);
  }, 250);
});

const _QUADS = [
  { key: 'up',   name: '強勢加速', pos: '右上', col: 'var(--red)', test: (a, b) => a >= 0 && b >= 0, hint: '5 日、20 日都漲：主流族群' },
  { key: 'rec',  name: '反彈修復', pos: '左上', col: 'var(--blue)', test: (a, b) => a <  0 && b >= 0, hint: '20 日漲、近 5 日回檔：強勢股休息' },
  { key: 'turn', name: '短多長弱', pos: '右下', col: 'var(--yellow)', test: (a, b) => a >= 0 && b <  0, hint: '20 日跌、近 5 日反彈：可能落底轉強' },
  { key: 'weak', name: '雙弱',     pos: '左下', col: 'var(--green)', test: (a, b) => a <  0 && b <  0, hint: '5 日、20 日都跌：避開' },
];

// 四象限說明（畫在泡泡圖裡面）：第一行＝趨勢，其餘＝怎麼用
const _QUAD_TEXT = {
  // B151 回測（2018～2026、34 個產業，之後 10 天跟同一天隨便挑 5 個產業比）：全部 △，數字寫在第二行
  up:   ['主流族群，資金在裡面', '△ 回測：剛進右上，10 天只贏隨機產業 0.03%'],
  rec:  ['中線多頭、短線休息', '△ 回測：從這裡回右上，跟隨機一樣（−0.02%）'],
  turn: ['中線跌、最近有資金反彈', '△ 回測：從這裡爬進右上，跟隨機一樣（+0.01%）'],
  weak: ['短中線都弱，資金流出', '△ 回測：之後 10 天略輸隨機 0.1%，避開幫助很小'],
};

function _shortSector(n) {
  n = String(n || '');
  if (n.length > 3 && n.endsWith('工業')) return n.slice(0, -2);          // 汽車工業 → 汽車
  if (n.length > 3 && n.endsWith('業')) n = n.slice(0, -1);               // 半導體業 → 半導體
  return n.replace('電腦及週邊設備', '電腦週邊').replace('電子零組件', '電子零件');
}

// 尚未點選產業時，右側顯示四象限清單（手機上比泡泡圖好讀）
function renderQuadrantList(sectors) {
  const el = document.getElementById('sdp-placeholder');
  if (!el || !sectors) return;
  const rows = sectors.map(s => ({
    s, r5: (s.return_ew_5d || 0) * 100, r20: (s.return_ew_20d || 0) * 100,
  }));
  const fmt = v => (v >= 0 ? '+' : '') + v.toFixed(1) + '%';
  el.innerHTML = `<div style="text-align:left">
    <div style="font-size:.78rem;color:var(--muted);margin-bottom:10px">點泡泡或下面的產業看成份股 · 依 20 日報酬排序</div>
    ${_QUADS.map(q => {
      const list = rows.filter(r => q.test(r.r5, r.r20)).sort((a, b) => b.r20 - a.r20);
      return `<div style="margin-bottom:12px">
        <div style="font-size:.82rem;font-weight:700;color:${q.col};margin-bottom:4px">${q.name}（${q.pos}）${list.length} 個
          <span style="font-weight:400;color:var(--muted);font-size:.72rem;margin-left:4px">${q.hint}</span></div>
        <div style="display:flex;flex-wrap:wrap;gap:5px">${list.map(r => {
          const nm = escHtml(r.s.sector_name || r.s.sector_id), sid = escHtml(r.s.sector_id);
          return `<button onclick="onBubbleClick('${sid}','${nm}')" title="5日 ${fmt(r.r5)}｜20日 ${fmt(r.r20)}"
            style="cursor:pointer;background:${q.col}14;border:1px solid color-mix(in srgb, ${q.col} 33%, transparent);color:var(--text);border-radius:14px;padding:3px 9px;font-size:.76rem">
            ${nm} <span style="color:${q.col};font-weight:600">${fmt(r.r20)}</span></button>`;
        }).join('') || '<span style="color:var(--muted);font-size:.75rem">—</span>'}</div>
      </div>`;
    }).join('')}
  </div>`;
}

async function renderBubbleChart(sectors) {
  const leftEl = document.getElementById("bubble-left");
  if (!sectors || sectors.length === 0) {
    if (leftEl) leftEl.innerHTML = '<div class="loading"><div class="spinner"></div> 載入中...</div>';
    try {
      const r = await fetch(`${BASE}/sector/api/sectors?sort_by=rank5d`);
      const d = await r.json();
      sectors = d.sectors || [];
    } catch (e) {
      if (leftEl) leftEl.innerHTML = `<div style="color:var(--red);padding:20px">載入失敗：${escHtml(e.message)}</div>`;
      return;
    }
  }
  if (!sectors || sectors.length === 0) {
    if (leftEl) leftEl.innerHTML = '<div class="empty-state"><h3>尚無資料</h3><p>請先初始化並執行計算</p></div>';
    return;
  }
  _bubbleSectors = sectors;
  renderQuadrantList(sectors);

  const W = Math.max(300, Math.round(leftEl.clientWidth || 640));
  const small = W < 520;
  const BAND = small ? 34 : W < 800 ? 108 : 90;          // B220 上下各留一條只放說明框的帶子，泡泡不進去（用戶 12/23）
  const H = Math.round(W * (small ? 0.95 : 0.72)) + BAND;
  const PAD = small ? { top: 30, right: 12, bottom: 40, left: 42 } : { top: 34, right: 20, bottom: 46, left: 54 };
  const iW = W - PAD.left - PAD.right, iH = H - PAD.top - PAD.bottom;

  // 軸範圍：用 90 百分位而非最大值，少數極端產業不會把其他產業擠在中間；超出的貼邊並標出實際數字
  const pctl = (arr, p) => { const a = arr.map(Math.abs).sort((x, y) => x - y); return a[Math.min(a.length - 1, Math.floor(a.length * p))] || 0; };
  const r5vals = sectors.map(s => (s.return_ew_5d || 0) * 100);
  const r20vals = sectors.map(s => (s.return_ew_20d || 0) * 100);
  const xMax = Math.max(3, pctl(r5vals, 0.9) * 1.7);                // B154：放寬範圍，四個角落留給象限說明框
  const yMax = Math.max(5, pctl(r20vals, 0.9) * 1.7);
  const toX = v => PAD.left + ((Math.max(-xMax, Math.min(xMax, v)) + xMax) / (2 * xMax)) * iW;
  const dTop = PAD.top + BAND, dH = iH - 2 * BAND, dBot = dTop + dH;      // 泡泡跟名稱只能在這個範圍
  const toY = v => dTop + ((yMax - Math.max(-yMax, Math.min(yMax, v))) / (2 * yMax)) * dH;
  const x0 = toX(0), y0 = toY(0);
  const fmtPct = v => (v >= 0 ? '+' : '') + v.toFixed(1) + '%';

  // 泡泡大小 ∝ √成份股數
  const maxCnt = Math.max(...sectors.map(s => s.stock_count || 1));
  const rMin = small ? 6 : 8, rMax = small ? 13 : 18;
  const bubbles = sectors.map(s => {
    const v5 = (s.return_ew_5d || 0) * 100, v20 = (s.return_ew_20d || 0) * 100;
    const q = _QUADS.find(q => q.test(v5, v20));
    const cnt = s.stock_count || 1;
    const rad = rMin + (rMax - rMin) * Math.sqrt(cnt / maxCnt);
    const clipped = Math.abs(v5) > xMax || Math.abs(v20) > yMax;
    return { x: toX(v5), y: toY(v20), ox: toX(v5), oy: toY(v20), rad, col: q.col, clipped,
             name: escHtml(s.sector_name || s.sector_id), short: escHtml(_shortSector(s.sector_name || s.sector_id)),
             sid: escHtml(s.sector_id), r5: fmtPct(v5), r20: fmtPct(v20), cnt, v20 };
  });

  // 輕度分離，避免完全疊在一起點不到（最多偏移 1 個半徑）
  for (let it = 0; it < 30; it++) {
    for (let i = 0; i < bubbles.length; i++) for (let j = i + 1; j < bubbles.length; j++) {
      const a = bubbles[i], b = bubbles[j];
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 0.01, m = a.rad + b.rad + 1;
      if (d < m) { const p = (m - d) * 0.3, nx = dx / d, ny = dy / d; a.x -= nx * p; a.y -= ny * p; b.x += nx * p; b.y += ny * p; }
    }
    for (const b of bubbles) {
      const ddx = b.x - b.ox, ddy = b.y - b.oy, d = Math.hypot(ddx, ddy), lim = b.rad;
      if (d > lim) { b.x = b.ox + ddx / d * lim; b.y = b.oy + ddy / d * lim; }
      b.x = Math.max(PAD.left + b.rad, Math.min(PAD.left + iW - b.rad, b.x));
      b.y = Math.max(dTop + b.rad, Math.min(dBot - b.rad, b.y));
    }
  }

  // 標籤放泡泡旁邊（右→左→上→下），跟已放的標籤或泡泡重疊就換位置，都不行就不顯示（點/滑過仍看得到）
  const fs = small ? 10 : 11.5;
  const placed = [];
  const overlap = (r1, r2) => r1.x < r2.x + r2.w && r1.x + r1.w > r2.x && r1.y < r2.y + r2.h && r1.y + r1.h > r2.y;
  const bubbleBoxes = bubbles.map(b => ({ x: b.x - b.rad, y: b.y - b.rad, w: b.rad * 2, h: b.rad * 2 }));
  // 貼邊的極端值產業優先標，其次大產業
  const order = [...bubbles].sort((a, b) => (b.clipped - a.clipped) || (b.cnt - a.cnt));
  for (const b of order) {
    const text = b.short + (b.clipped ? ' ⇢' : '');
    const tw = text.length * fs * 0.95, th = fs * 1.2;
    const cands = [
      { x: b.x + b.rad + 3, y: b.y - th / 2, anchor: 'start' },
      { x: b.x - b.rad - 3 - tw, y: b.y - th / 2, anchor: 'end' },
      { x: b.x - tw / 2, y: b.y - b.rad - th - 1, anchor: 'middle' },
      { x: b.x - tw / 2, y: b.y + b.rad + 1, anchor: 'middle' },
    ];
    for (const c of cands) {
      const box = { x: c.x, y: c.y, w: tw, h: th };
      if (box.x < PAD.left || box.x + tw > PAD.left + iW || box.y < dTop || box.y + th > dBot) continue;
      if (placed.some(p => overlap(p, box))) continue;
      if (bubbleBoxes.some((bb, k) => bubbles[k] !== b && overlap(bb, box))) continue;
      placed.push(box);
      b.label = { text, x: c.anchor === 'start' ? c.x : c.anchor === 'end' ? c.x + tw : b.x, y: c.y + th * 0.8, anchor: c.anchor };
      break;
    }
  }

  const nTick = 4;
  const ticks = (max) => Array.from({ length: nTick + 1 }, (_, i) => -max + i * (2 * max / nTick));
  const xTicks = ticks(xMax).map(v => `<line x1="${toX(v)}" y1="${PAD.top}" x2="${toX(v)}" y2="${PAD.top + iH}" style="stroke:var(--line)"/>
      <text x="${toX(v)}" y="${PAD.top + iH + 14}" text-anchor="middle" font-size="10" style="fill:var(--muted)">${fmtPct(v)}</text>`).join('');
  const yTicks = ticks(yMax).map(v => `<line x1="${PAD.left}" y1="${toY(v)}" x2="${PAD.left + iW}" y2="${toY(v)}" style="stroke:var(--line)"/>
      <text x="${PAD.left - 5}" y="${toY(v) + 3}" text-anchor="end" font-size="10" style="fill:var(--muted)">${fmtPct(v)}</text>`).join('');
  // 四象限說明框：畫在圖裡各自的角落（用戶 12/4 照箭頭放進去），在泡泡底下、不擋點擊；手機只放名稱＋趨勢
  const qArrow = { up: '↗', rec: '↖', turn: '↘', weak: '↙' };
  const qGeo = {
    rec:  { x: PAD.left, y: PAD.top, right: false, bottom: false },
    up:   { x: x0, y: PAD.top, right: true, bottom: false },
    weak: { x: PAD.left, y: y0, right: false, bottom: true },
    turn: { x: x0, y: y0, right: true, bottom: true },
  };
  const qBands = _QUADS.map(q => {
    const g = qGeo[q.key], [trend, bt] = _QUAD_TEXT[q.key];
    const w = Math.max(0, (g.right ? PAD.left + iW - x0 : x0 - PAD.left)), h = Math.max(0, g.bottom ? PAD.top + iH - y0 : y0 - PAD.top);
    const bw = Math.min(w - 12, small ? 170 : 330);
    const fs = small ? 10.5 : 13;
    const box = `<div style="display:inline-block;max-width:${bw}px;background:var(--inset);border:1px solid color-mix(in srgb, ${q.col} 40%, transparent);border-${g.right ? 'right' : 'left'}:3px solid ${q.col};
        border-radius:6px;padding:${small ? '3px 6px' : '6px 9px'};text-align:${g.right ? 'right' : 'left'};line-height:1.4">
      <div style="color:${q.col};font-weight:700;font-size:${fs + 1.5}px">${g.right ? '' : qArrow[q.key] + ' '}${q.name}${g.right ? ' ' + qArrow[q.key] : ''}</div>
      ${small ? '' : `<div style="color:var(--text);font-size:${fs}px">${trend}</div><div style="color:#f0b45a;font-size:${fs - 1}px">${bt}</div>`}</div>`;
    return `<foreignObject x="${g.x + 6}" y="${g.y + 6}" width="${Math.max(0, w - 12)}" height="${Math.max(0, h - 12)}" pointer-events="none">
      <div xmlns="http://www.w3.org/1999/xhtml" style="width:100%;height:100%;display:flex;flex-direction:column;justify-content:${g.bottom ? 'flex-end' : 'flex-start'};align-items:${g.right ? 'flex-end' : 'flex-start'}">${box}</div></foreignObject>`;
  }).join('');

  // 逆時針輪動箭頭：中心十字四邊各一小段弧線（下→右→上→左）
  const aR = small ? 26 : 34, aSpan = 35;
  const pt = d => `${(x0 + aR * Math.cos(d * Math.PI / 180)).toFixed(1)},${(y0 + aR * Math.sin(d * Math.PI / 180)).toFixed(1)}`;
  const arrows = [90, 0, 270, 180].map(c =>
    `<path d="M${pt(c + aSpan)} A${aR},${aR} 0 0 0 ${pt(c - aSpan)}" fill="none" stroke-width="1.6" marker-end="url(#rotArr)" style="stroke:var(--muted)"/>`).join('');

  const circles = bubbles.map(b => {
    const sel = _bubbleSelected === b.sid;
    return `<g cursor="pointer" onclick="onBubbleClick('${b.sid}','${b.name}')">
      <title>${b.name}　5日 ${b.r5}｜20日 ${b.r20}｜成份股 ${b.cnt} 支${b.clipped ? '（超出圖表範圍，貼邊顯示）' : ''}</title>
      <circle cx="${b.x.toFixed(1)}" cy="${b.y.toFixed(1)}" r="${(b.rad + (small ? 6 : 4)).toFixed(1)}" fill="transparent"/>
      <circle cx="${b.x.toFixed(1)}" cy="${b.y.toFixed(1)}" r="${b.rad.toFixed(1)}" fill-opacity="${sel ? .55 : .25}"
        stroke-width="${sel ? 2.5 : 1.5}" ${b.clipped ? 'stroke-dasharray="3,2"' : ''} style="fill:${b.col};stroke:${sel ? '#fff' : b.col}"/>
    </g>`;
  }).join('');
  const labels = bubbles.filter(b => b.label).map(b =>
    `<text x="${b.label.x.toFixed(1)}" y="${b.label.y.toFixed(1)}" text-anchor="${b.label.anchor}" font-size="${fs}"
      pointer-events="none" paint-order="stroke" stroke-width="3" style="fill:var(--text);stroke:var(--inset)">${b.label.text}</text>`).join('');

  const svg = `<svg viewBox="0 0 ${W} ${H}" width="100%" style="display:block;max-width:${W}px;touch-action:manipulation">
    <defs><clipPath id="bcp"><rect x="${PAD.left}" y="${PAD.top}" width="${iW}" height="${iH}"/></clipPath>
      <marker id="rotArr" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" style="fill:var(--muted)"/></marker></defs>
    <rect x="${PAD.left}" y="${PAD.top}" width="${iW}" height="${iH}" rx="6" style="fill:var(--inset)"/>
    ${xTicks}${yTicks}
    <rect x="${PAD.left}" y="${PAD.top}" width="${iW}" height="${iH}" fill="none" rx="6" style="stroke:var(--line)"/>
    <line x1="${x0}" y1="${PAD.top}" x2="${x0}" y2="${PAD.top + iH}" stroke-dasharray="5,3" opacity=".5" style="stroke:var(--blue)"/>
    <line x1="${PAD.left}" y1="${y0}" x2="${PAD.left + iW}" y2="${y0}" stroke-dasharray="5,3" opacity=".5" style="stroke:var(--blue)"/>
    ${qBands}
    <g pointer-events="none" clip-path="url(#bcp)"><g opacity=".4">${arrows}</g></g>
    <text x="${PAD.left + iW / 2}" y="${H - 6}" text-anchor="middle" font-size="10.5" style="fill:var(--muted)">◀ 5 日報酬率 ▶</text>
    <text x="11" y="${PAD.top + iH / 2}" text-anchor="middle" font-size="10.5" transform="rotate(-90,11,${PAD.top + iH / 2})" style="fill:var(--muted)">▼ 20 日報酬率 ▲</text>
    <g clip-path="url(#bcp)">${circles}${labels}</g>
  </svg>`;
  const clippedN = bubbles.filter(b => b.clipped).length;
  const legend = `<div style="display:flex;gap:12px;margin-top:8px;font-size:.72rem;color:var(--muted);flex-wrap:wrap">
    ${_QUADS.map(q => `<span><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${q.col};margin-right:4px"></span>${q.name}</span>`).join('')}
    <span>泡泡大小＝成份股數</span>${clippedN ? `<span>虛線＋⇢＝超出範圍貼邊（${clippedN} 個）</span>` : ''}
  </div>
  <div style="margin-top:6px;font-size:.7rem;color:var(--muted);line-height:1.5">常見的移動路線：左下→右下→右上→左上（逆時針）。<span style="color:var(--orange)">△ 回測（B151，2018～2026）：不管在哪一格、往哪邊移動，之後 10 天都跟隨便挑產業差不多（差 ±0.1%，來回成本約 0.8%）——這張圖適合看「現在誰強」，不能拿來預測下一個主流。</span></div>`;
  if (leftEl) leftEl.innerHTML = svg + legend;
}

async function onBubbleClick(sectorId, name) {
  const placeholder = document.getElementById("sdp-placeholder");
  const main = document.getElementById("sdp-main");
  if (!main) return;
  if (placeholder) placeholder.style.display = 'none';
  main.style.display = '';
  _bubbleSelected = sectorId;
  if (_bubbleSectors) renderBubbleChart(_bubbleSectors);   // 標出選到的泡泡
  if (window.innerWidth < 1100) main.scrollIntoView({ behavior: 'smooth', block: 'start' });

  document.getElementById("sdp-title").textContent = name;
  document.getElementById("sdp-metrics").innerHTML =
    '<div style="color:var(--muted);font-size:.8rem;grid-column:1/-1">載入中...</div>';
  document.getElementById("sdp-stocks").innerHTML = '';
  _sectorStocks = [];

  try {
    const r = await fetch(`${BASE}/sector/api/sector/${encodeURIComponent(sectorId)}?days=60`);
    const d = await r.json();
    const s = d.latest || {};
    const metrics = [
      { lbl: '5日%',   val: pctFmt(s.return_ew_5d)  },
      { lbl: '20日%',  val: pctFmt(s.return_ew_20d) },
      { lbl: '60日%',  val: pctFmt(s.return_ew_60d) },
      { lbl: '趨勢',   val: trendBadgeHtml(s.trend_state)    },
      { lbl: '健康',   val: healthBadgeHtml(s.internal_health) },
      { lbl: '成份股', val: s.stock_count ?? '—'    },
    ];
    document.getElementById("sdp-metrics").innerHTML = metrics.map(m => {
      const v = m.val;
      const cls = typeof v === 'number' ? retClass(v) : '';
      return `<div class="sdp-metric-card"><div class="lbl">${m.lbl}</div><div class="val ${cls}">${v}</div></div>`;
    }).join('');

    const sr = await fetch(`${BASE}/sector/api/sector/${encodeURIComponent(sectorId)}/stocks`);
    const sd = await sr.json();
    const stks = sd.stocks || [];
    _sectorStocks = stks;
    document.getElementById("sdp-stocks").innerHTML =
      `<div class="sdp-stocks-title">成份股（${stks.length}支）</div>` +
      renderStocksTablePanel(stks);
  } catch (e) {
    document.getElementById("sdp-metrics").innerHTML =
      `<div style="color:var(--red);grid-column:1/-1">載入失敗</div>`;
  }
}

function renderStocksTablePanel(stocks) {
  if (!stocks || stocks.length === 0)
    return '<div style="color:var(--muted);font-size:.8rem">無資料</div>';
  const rows = stocks.map(s => {
    const ret = s.return_20d;
    const retStyle = ret == null ? '' : ret > 0 ? 'color:var(--up)' : ret < 0 ? 'color:var(--down)' : '';
    const retStr = ret == null ? '—' : (ret > 0 ? '+' : '') + ret.toFixed(2) + '%';
    const vol = s.volume ? (s.volume >= 10000 ? (s.volume/10000).toFixed(1)+'萬' : s.volume.toLocaleString()) : '—';
    const sname = escHtml(s.name || '');
    return `<tr style="border-bottom:1px solid var(--border)">
      <td style="padding:6px 8px">${_stockCells(s.stock_id, s.name)}</td>
      <td style="padding:6px 8px;color:var(--text-dim);white-space:nowrap">${sname}${_deepBtn(s.stock_id, s.name)}</td>
      <td style="padding:6px 8px;text-align:right">${s.close != null ? s.close.toFixed(2) : '—'}</td>
      <td style="padding:6px 8px;text-align:right;color:var(--muted)">${vol}</td>
      <td style="padding:6px 8px;text-align:right;${retStyle};font-weight:600">${retStr}</td>
      <td style="padding:6px 8px;text-align:right">
        <button class="btn sm ghost" onclick="addToWatchlist('${s.stock_id}','${sname}')">+清單</button>
      </td>
    </tr>`;
  }).join('');
  return `<div style="overflow-x:auto;max-height:320px;overflow-y:auto">
    <table style="width:100%;border-collapse:collapse;font-size:.82rem">
      <thead><tr style="color:var(--muted)">
        <th style="padding:5px 8px;text-align:left">股號</th>
        <th style="padding:5px 8px;text-align:left">股名</th>
        <th style="padding:5px 8px;text-align:right">股價</th>
        <th style="padding:5px 8px;text-align:right">成交量</th>
        <th style="padding:5px 8px;text-align:right">20日漲幅</th>
        <th style="padding:5px 8px;text-align:right">操作</th>
      </tr></thead>
      <tbody>${rows}</tbody>
    </table>
  </div>`;
}

// ── K線 Modal ────────────────────────────────────────────────────────────────

let _klineModalStock = null;
let _sectorStocks = [];      // 目前點開的產業成份股（K 線彈窗左側清單用）
let _klineList = null;       // 彈窗正在用的清單（依 20 日漲幅排序）；null＝不顯示清單
let _klineKeyOn = false;

// 左側成份股清單：依 20 日漲幅高到低，目前這檔高亮；切換時不重畫，只換高亮（捲動位置不變）
function _renderKlineList(stockId) {
  const box = document.getElementById('kline-list');
  if (!box) return;
  const modalBox = box.closest('.kline-modal-box');
  if (!_klineList || !_klineList.length) {
    box.style.display = 'none';
    return;
  }
  box.style.display = '';
  if (box.dataset.built !== '1' || box._src !== _klineList) {
    box.innerHTML = `<div class="kl-head">成份股（${_klineList.length}）・20日</div>` + _klineList.map(s => {
      const r = s.return_20d;
      const cls = r == null ? '' : r > 0 ? 'color:var(--up,var(--red))' : r < 0 ? 'color:var(--down,var(--green))' : '';
      const t = r == null ? '—' : (r > 0 ? '+' : '') + r.toFixed(1) + '%';
      return `<div class="kl-item" data-sid="${escHtml(String(s.stock_id))}" onclick="klineSwitch('${escHtml(String(s.stock_id))}')">
        <span class="kl-id">${escHtml(String(s.stock_id))}</span><span class="kl-nm">${escHtml(s.name || '')}</span><span class="kl-r" style="${cls}">${t}</span></div>`;
    }).join('');
    box.dataset.built = '1';
    box._src = _klineList;
  }
  let cur = null;
  box.querySelectorAll('.kl-item').forEach(el => {
    const on = el.dataset.sid === String(stockId);
    el.classList.toggle('active', on);
    if (on) cur = el;
  });
  if (cur) {   // 只在看不到時才捲動，避免清單亂跳
    const bt = box.scrollTop, bh = box.clientHeight;
    if (cur.offsetTop < bt + 24 || cur.offsetTop + cur.offsetHeight > bt + bh) box.scrollTop = cur.offsetTop - bh / 2;
  }
}
function klineSwitch(sid) {
  const s = (_klineList || []).find(x => String(x.stock_id) === String(sid));
  if (s) openKline(String(s.stock_id), s.name || '', _klineList);
}
function _klineKey(e) {
  if (!_klineList || (e.key !== 'ArrowUp' && e.key !== 'ArrowDown')) return;
  const i = _klineList.findIndex(x => String(x.stock_id) === String(_klineModalStock && _klineModalStock.id));
  const j = e.key === 'ArrowDown' ? i + 1 : i - 1;
  if (i < 0 || j < 0 || j >= _klineList.length) return;
  e.preventDefault();
  klineSwitch(_klineList[j].stock_id);
}

async function openKline(stockId, name, list) {
  _klineModalStock = {id: stockId, name};
  // 有產業清單才顯示左側清單（由高到低排 20 日漲幅）；切換時傳進來的就是排好的清單
  if (list !== _klineList) {
    _klineList = list && list.length ? [...list].sort((a, b) => (b.return_20d ?? -1e9) - (a.return_20d ?? -1e9)) : null;
  }
  _renderKlineList(stockId);
  if (!_klineKeyOn) { document.addEventListener('keydown', _klineKey); _klineKeyOn = true; }
  const mySeq = (window._klineSeq = (window._klineSeq || 0) + 1);   // 連續快速切換時，只理最後一次的結果
  const modal = document.getElementById('kline-modal');
  document.getElementById('kline-title').textContent = `${stockId}　${name}`;
  modal.style.display = 'flex';
  const chartEl = document.getElementById('kline-chart');
  chartEl.innerHTML = '<div style="color:var(--muted);padding:20px;text-align:center">K線載入中...</div>';
  ['ki-close','ki-change','ki-ma5','ki-ma10','ki-ma20','ki-bb','ki-vol','ki-r20']
    .forEach(id => { const el = document.getElementById(id); if (el) el.textContent = '—'; });

  if (window._klineChart) { try { window._klineChart.remove(); } catch(_){} window._klineChart = null; }

  try {
    const res = await fetch(`${BASE}/api/stock/${encodeURIComponent(stockId)}/ohlcv`);
    const d = await res.json();
    if (mySeq !== window._klineSeq) return;
    const arr = Array.isArray(d) ? d : (d.ohlcv || []);
    const toDate = s => (s && s.length === 8) ? s.slice(0,4)+'-'+s.slice(4,6)+'-'+s.slice(6,8) : s;
    const rawBars = arr.filter(b => b.date && b.close).sort((a, b) => a.date < b.date ? -1 : a.date > b.date ? 1 : 0);
    const bars = rawBars.map(b => ({time: toDate(b.date), open: +b.open, high: +b.high, low: +b.low, close: +b.close, volume: +b.volume}));

    chartEl.innerHTML = '';
    const chart = LightweightCharts.createChart(chartEl, {
      autoSize: true,                                  // B148：跟著放大後的框走（視窗改大小也跟著變）
      layout: { background: {color:'var(--chart-bg)'}, textColor:'var(--chart-text)' },
      grid: { vertLines:{color:'var(--chart-grid)'}, horzLines:{color:'var(--chart-grid)'} },
      timeScale: { borderColor:'var(--line)', timeVisible:true },
      rightPriceScale: { borderColor:'var(--line)' },
    });
    const cs = chart.addCandlestickSeries({
      upColor:'var(--red)', downColor:'var(--green)',
      borderUpColor:'var(--red)', borderDownColor:'var(--green)',
      wickUpColor:'var(--red)', wickDownColor:'var(--green)',
    });
    cs.setData(bars);
    // B148：預設看最近約 4 個月（太長 K 棒會擠成一條線），滾輪／拖曳可以看更早
    if (bars.length > 90) chart.timeScale().setVisibleLogicalRange({ from: bars.length - 90, to: bars.length + 3 });
    else chart.timeScale().fitContent();
    window._klineChart = chart;

    // ── 右側資訊面板 ──────────────────────────────────────────────
    if (rawBars.length >= 2) {
      const closes = rawBars.map(b => +b.close);
      const last = rawBars[rawBars.length - 1];
      const prev = rawBars[rawBars.length - 2];
      const close = +last.close;
      const changePct = prev.close ? ((close - +prev.close) / +prev.close * 100) : 0;
      const changeStyle = changePct >= 0 ? 'color:var(--red)' : 'color:var(--green)';

      const ma = (n) => {
        if (closes.length < n) return null;
        return (closes.slice(-n).reduce((s, v) => s + v, 0) / n).toFixed(2);
      };
      const ma5v  = ma(5);
      const ma10v = ma(10);
      const ma20v = ma(20);

      // BB 分數
      let bbScore = 0;
      if (closes.length >= 20) {
        const sl = closes.slice(-20);
        const mean = sl.reduce((s,v)=>s+v,0)/20;
        const std = Math.sqrt(sl.reduce((s,v)=>s+(v-mean)**2,0)/20);
        if (std > 0) bbScore = Math.max(-10, Math.min(10, ((close - mean) / (2 * std) * 10)));
      }

      const vol = +last.volume || 0;
      const volStr = vol >= 10000 ? (vol/10000).toFixed(1)+'萬' : vol.toLocaleString();

      // 20日漲幅
      let r20 = null;
      if (rawBars.length >= 20) {
        const base = +rawBars[rawBars.length - 20].close;
        if (base > 0) r20 = ((close - base) / base * 100);
      }

      document.getElementById('ki-close').textContent = close.toFixed(2);
      document.getElementById('ki-change').innerHTML =
        `<span style="${changeStyle}">${changePct >= 0 ? '+' : ''}${changePct.toFixed(2)}%</span> 今日`;
      document.getElementById('ki-ma5').textContent  = ma5v  || '—';
      document.getElementById('ki-ma10').textContent = ma10v || '—';
      document.getElementById('ki-ma20').textContent = ma20v || '—';
      document.getElementById('ki-bb').textContent   = bbScore.toFixed(1);
      document.getElementById('ki-vol').textContent  = volStr;
      document.getElementById('ki-r20').innerHTML    = r20 != null
        ? `<span style="${r20>=0?'color:var(--red)':'color:var(--green)'}">${r20>=0?'+':''}${r20.toFixed(1)}%</span>`
        : '—';
    }
  } catch (e) {
    chartEl.innerHTML = `<div style="color:var(--red);padding:20px">載入失敗：${e.message}</div>`;
  }
}

function closeKlineModal() {
  document.getElementById('kline-modal').style.display = 'none';
  document.removeEventListener('keydown', _klineKey); _klineKeyOn = false;
  window._klineSeq = (window._klineSeq || 0) + 1;
  if (window._klineChart) { try { window._klineChart.remove(); } catch(_){} window._klineChart = null; }
}

async function addToWatchlistFromModal() {
  if (_klineModalStock) await addToWatchlist(_klineModalStock.id, _klineModalStock.name);
}

async function addToWatchlist(stockId, name) {
  try {
    const r = await fetch(`${BASE}/api/watchlist`, {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({stock_id: stockId, name: name || '', note: '産業輪動'})
    });
    const d = await r.json();
    showToast(d.message || `已加入觀察清單：${stockId}`, 'ok');
  } catch (e) {
    showToast('加入失敗：' + e.message, 'error');
  }
}

// ── 啟動 ────────────────────────────────────────────────────────────────────
init();

// ── B211 類股強弱（力道：跟大盤最近 4 段比；上市比加權、上櫃比櫃買；點進去個股也分稍強／稍弱）──
var _rs = null, _rsMkt = 'twse', _rsSec = null;
async function loadRs(refresh) {
  const el = document.getElementById('rs-panel');
  if (!el) return;
  try {
    const r = await fetch('/sector/api/rs' + (refresh ? '?refresh=1' : ''), { credentials: 'same-origin' }).then(x => x.json());
    if (!r.ok) { el.innerHTML = `<div class="sdp-placeholder" style="padding:0">類股強弱：${escHtml(r.error || '讀不到')}</div>`; return; }
    _rs = r; renderRs();
  } catch (e) { el.innerHTML = `<div class="sdp-placeholder" style="padding:0">類股強弱讀不到（${escHtml(e.message || e)}）</div>`; }
}
function rsSetMkt(m) { _rsMkt = m; _rsSec = null; renderRs(); }
const _rsPct = v => v == null ? '—' : `<span class="${v > 0 ? 'rs-up' : v < 0 ? 'rs-dn' : ''}">${v > 0 ? '+' : ''}${v.toFixed(2)}%</span>`;
function _rsLegs(m) {
  const lg = (m && m.legs) || [];
  return lg.length ? `${escHtml(m.label)}最近 ${lg.length} 段：` + lg.map(g => `${g.from.slice(4, 6)}/${g.from.slice(6)}→${g.to.slice(4, 6)}/${g.to.slice(6)} ${g.d > 0 ? '漲' : '跌'} ${Math.abs(g.pct).toFixed(1)}%`).join('、') : '';
}
function _rsTip(x) {
  return (x.legs || []).map(g => `${g.from.slice(4, 6)}/${g.from.slice(6)}→${g.to.slice(4, 6)}/${g.to.slice(6)} 大盤${g.d > 0 ? '漲' : '跌'} ${Math.abs(g.idx).toFixed(1)}%、它${g.me >= 0 ? '漲' : '跌'} ${Math.abs(g.me).toFixed(1)}%`).join('\n')
    + (x.corr != null ? `\n跟大盤相關 ${x.corr}` : '') + (x.why ? `\n${x.why}` : '');
}
function renderRs() {
  const el = document.getElementById('rs-panel');
  if (!el || !_rs) return;
  const m = (_rs.markets || {})[_rsMkt] || {};
  const seg = `<span class="rs-seg"><button class="${_rsMkt === 'twse' ? 'on' : ''}" onclick="rsSetMkt('twse')">上市・比加權</button><button class="${_rsMkt === 'tpex' ? 'on' : ''}" onclick="rsSetMkt('tpex')">上櫃・比櫃買</button></span>`;
  if (_rsSec) return renderRsSector(el, m, seg);
  const rows = m.rows || [];
  const grp = (cls, t, c) => { const xs = rows.filter(x => x.cls === cls);
    return `<div class="rs-grp"><div class="rs-gt ${c}">${t}（${xs.length}）</div>${xs.length ? xs.map(_rsSecRow).join('') : '<div class="rs-none">沒有</div>'}</div>`; };
  const other = rows.filter(x => !x.cls);
  el.innerHTML = `<div class="rs-head"><b>💪 類股強弱 <small style="color:var(--muted);font-weight:400">△ 力道邏輯</small></b>${seg}</div>
    <div class="rs-legs">${m.error ? escHtml(m.error) : _rsLegs(m) + '。每個類股＝同市場成份股等權重；4 段至少 3 段贏（輸）大盤、漲段跌段都有、最新那段一定要、平均也要，走勢跟大盤像（相關 ≥ 0.5）。點類股看裡面個股。'}</div>
    ${grp('strong', '💪 比大盤稍強', 's')}${grp('weak', '🥀 比大盤稍弱', 'w')}
    <details class="rs-grp"><summary class="rs-gt" style="cursor:pointer">其他（跟大盤差不多或走勢不像，${other.length}）</summary>${other.map(_rsSecRow).join('')}</details>`;
}
function _rsSecRow(x) {
  return `<div class="rs-row" title="${escHtml(_rsTip(x))}" onclick="rsOpen('${escHtml(x.sector_id)}')"><span>${escHtml(x.name)} <small>${x.n} 檔・強 ${x.n_s}／弱 ${x.n_w}</small></span>
    <span class="rs-num"><small>每段平均比大盤</small> ${_rsPct(x.excess)}</span><span class="rs-num"><small>5 日</small> ${_rsPct(x.ret5)}</span></div>`;
}
function rsOpen(sid) { _rsSec = sid; renderRs(); }
async function renderRsSector(el, m, seg) {
  const sec = (m.rows || []).find(x => x.sector_id === _rsSec) || { name: _rsSec };
  el.innerHTML = `<div class="rs-head"><b>${escHtml(sec.name)} <small style="color:var(--muted);font-weight:400">個股跟${escHtml(m.label || '大盤')}比</small></b>${seg}</div><div class="rs-none">載入中…</div>`;
  let r;
  try { r = await fetch(`/sector/api/rs/${encodeURIComponent(_rsSec)}?market=${_rsMkt}`, { credentials: 'same-origin' }).then(x => x.json()); }
  catch (e) { r = { ok: false, error: e.message }; }
  if (!_rsSec) return;
  const rows = (r && r.rows) || [];
  const row = x => `<div class="rs-row" title="${escHtml(_rsTip(x))}" data-sid="${escHtml(x.stock_id)}" data-name="${escHtml(x.name)}" onclick="openMainChart('${escHtml(x.stock_id)}', '${escHtml(x.name)}', this)">
      <span><b>${escHtml(x.stock_id)}</b> ${escHtml(x.name)} <small>${x.close == null ? '' : x.close}${x.vol == null ? '' : `・${x.vol.toLocaleString()} 張`}</small></span>
      <span class="rs-num"><small>今天</small> ${_rsPct(x.chg)}</span><span class="rs-num"><small>每段平均比大盤</small> ${_rsPct(x.excess)}</span></div>`;
  const by = c => rows.filter(x => x.cls === c).sort((a, b) => (c === 'weak' ? 1 : -1) * ((a.excess ?? 0) - (b.excess ?? 0)));
  const other = rows.filter(x => !x.cls).sort((a, b) => (b.excess ?? -999) - (a.excess ?? -999));
  el.innerHTML = `<div class="rs-head"><b>${escHtml(sec.name)} <small style="color:var(--muted);font-weight:400">個股跟${escHtml(m.label || '大盤')}比</small></b>
      <span>${seg} <button class="btn" style="padding:4px 8px;font-size:.75rem" onclick="_rsSec=null;renderRs()">← 類股</button></span></div>
    <div class="rs-legs">${_rsLegs(m)}</div>
    ${r && r.ok === false ? `<div class="rs-none">${escHtml(r.error || '讀不到')}</div>` : ''}
    <div class="rs-grp"><div class="rs-gt s">💪 比大盤稍強（${by('strong').length}）</div>${by('strong').map(row).join('') || '<div class="rs-none">沒有</div>'}</div>
    <div class="rs-grp"><div class="rs-gt w">🥀 比大盤稍弱（${by('weak').length}）</div>${by('weak').map(row).join('') || '<div class="rs-none">沒有</div>'}</div>
    <details class="rs-grp"><summary class="rs-gt" style="cursor:pointer">其他（${other.length}）</summary>${other.map(row).join('')}</details>`;
}
