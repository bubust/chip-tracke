# PLAN-B247 處置股：照用戶的三把刀回測、自己一頁（2026-12-25）

- 用戶要的：介面簡單一點；看他自己做的「處置神器練習程式」；處置股加強、放到對的位置。
- 位置：**選股 → 處置股**（自己一頁）。它要看被關到第幾天、跟誰配對、哪天要賣，放進策略清單會看不到；盤後的「連動／處置」只留股票連動。
- 回測規則 `research/b247/PLAN.md`、結果 `research/b247/REPORT.md`。
- 後端：`disposal.chains`（關完前又被關＝同一串）、`disposal_knife.py`（買點）、`disposal.act`（buy／sell／hold／done／wait）；`GET /api/disposal/today` 每檔多 `k`，另有 `record`（成績）、`days`。
- 前端：`dashboard.html` 的 `tab-disp`、`_disp*`；`today-frontend/today.js` 有買點才多一行；`notes-frontend/notes.js` 一張卡片。
- 測試：`tests/test_b247_knife.py`、`tests_ui/b247_ui.py`。
- 沒做：被關價推算、分點、盤中委賣量。
