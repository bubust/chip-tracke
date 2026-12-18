/* B208 全站主題（跟 theme.css 一起用；每一頁 <head> 最前面載入）
   ① 主題：<html data-theme="light|dark">，記在 localStorage 'site_theme'（主網站和內嵌頁同一個網域，一起切）
   ② canvas 和 K 線圖（lightweight-charts）不吃 CSS 變數：程式裡寫 'var(--red)' 的顏色，在交給圖之前換成現在主題的實際顏色 */
(function () {
  var DEF = 'light';   // B208 用戶 12/18 要白底 Apple 官網風；設定 → 外觀 可以切回黑底
  var t = DEF;
  try { t = localStorage.getItem('site_theme') || DEF; } catch (e) { /* 私密模式 */ }
  document.documentElement.setAttribute('data-theme', t === 'dark' ? 'dark' : 'light');

  function cssC(c, d) {
    if (typeof c !== 'string' || c.slice(0, 4) !== 'var(') return c;
    var v = getComputedStyle(document.documentElement).getPropertyValue(c.slice(4, -1).split(',')[0].trim());
    return (v || '').trim() || d || '#888';
  }
  function deep(o) {
    if (typeof o === 'string') return o.slice(0, 4) === 'var(' ? cssC(o) : o;
    if (Array.isArray(o)) { var a = new Array(o.length); for (var i = 0; i < o.length; i++) a[i] = deep(o[i]); return a; }
    if (o && typeof o === 'object' && Object.getPrototypeOf(o) === Object.prototype) {
      var r = {}; for (var k in o) r[k] = deep(o[k]); return r;
    }
    return o;
  }
  // 系列：顏色在 options、價格線、標記、每根 K 棒的 color（量的柱子）都可能是 var()
  function wrapSeries(s) {
    if (!s || s.__b208) return s; s.__b208 = 1;
    ['applyOptions', 'setMarkers', 'setData', 'update'].forEach(function (m) {
      var f = s[m]; if (typeof f !== 'function') return;
      s[m] = function (x) { var a = Array.prototype.slice.call(arguments); a[0] = deep(x); return f.apply(s, a); };
    });
    var cp = s.createPriceLine;
    if (typeof cp === 'function') s.createPriceLine = function (o) {
      var pl = cp.call(s, deep(o)), ap = pl && pl.applyOptions;
      if (ap) pl.applyOptions = function (x) { return ap.call(pl, deep(x)); };
      return pl;
    };
    return s;
  }
  function wrapChart(ch) {
    ['addLineSeries', 'addCandlestickSeries', 'addHistogramSeries', 'addAreaSeries', 'addBarSeries', 'addBaselineSeries'].forEach(function (m) {
      var f = ch[m]; if (typeof f !== 'function') return;
      ch[m] = function (o) { var a = Array.prototype.slice.call(arguments); a[0] = deep(o); return wrapSeries(f.apply(ch, a)); };
    });
    var ao = ch.applyOptions;
    ch.applyOptions = function (o) { return ao.call(ch, deep(o)); };
    return ch;
  }
  function patch(L) {
    if (!L || L.__b208) return L;
    var out = {};
    Object.keys(L).forEach(function (k) { try { out[k] = L[k]; } catch (e) { /* getter */ } });
    var cc = L.createChart;
    out.createChart = function (el, o) { return wrapChart(cc.call(L, el, deep(o))); };
    out.__b208 = 1;
    return out;
  }
  var store = window.LightweightCharts ? patch(window.LightweightCharts) : undefined;
  try {
    Object.defineProperty(window, 'LightweightCharts', { configurable: true, enumerable: true,
      get: function () { return store; }, set: function (v) { store = patch(v); } });
  } catch (e) { /* 舊瀏覽器：圖照舊，只是顏色變數不會換 */ }

  window._cssC = cssC;
  window._cssDeep = deep;
  window.siteTheme = function () { return document.documentElement.getAttribute('data-theme'); };
  // 切主題：存起來、整頁重新載入（K 線圖、canvas 都要用新顏色重畫，重載最不會漏）
  window.setSiteTheme = function (v) {
    try { localStorage.setItem('site_theme', v); } catch (e) { /* 私密模式 */ }
    try { window.top.location.reload(); } catch (e) { location.reload(); }
  };
})();
