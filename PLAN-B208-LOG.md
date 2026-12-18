# PLAN-B208-LOG：改版＋程式檢討紀錄（12/18）

## 改版（白底 Apple 官網風）
1. 寫死的顏色 → 共用變數（`theme.css`），數值先照黑底：dashboard 約 600 處、各內嵌頁約 300 處。
   - 引號裡的顏色只換「給畫面用」的；給 canvas、K 線圖（lightweight-charts）的另外處理。
   - `${顏色}22` 這種「顏色＋透明度」改成 `color-mix()`（16 處），變數才接得上。
2. `theme.js`（每頁 <head> 最前面）：
   - 讀 localStorage `site_theme` 設 `<html data-theme>`；預設白底。
   - 包住 lightweight-charts：交給圖的 `var(--x)` 自動換成實際顏色（選項、價格線、標記、每根量的顏色都包）。
3. `:root[data-theme="light"]`：#F5F5F7 底、白卡片＋柔和陰影、字 #1D1D1F／#6E6E73、主色 #0071E3（hover #0077ED）、
   膠囊按鈕 ≥ 44px（表格小按鈕 32px）、毛玻璃導覽列、cubic-bezier(0.4,0,0.2,1)。漲跌改深紅 #D70015／深綠 #248A3D。
4. 大盤解析另有 `regime-frontend/apple.css`（寫死黑色）→ 檔尾加白底覆寫；浪名淡藍、均線亮黃在白底看不到 → 照主題取色。
5. SVG 的 `stroke="var(--x)"`／`fill="${col}"`：改成 `style="stroke:…"`（Safari 舊版的屬性不一定吃變數）。
6. 設定 → 🎨 外觀：白底／黑底（記在這台裝置）。
7. 檢查：電腦 1440、平板 1180／820、手機 390，每個分頁截圖看過、沒有 JS 錯誤；K 線圖用假資料實測（含等幅測距）。

## 說明頁版面（用戶追加：「把說明頁的版面也照 Apple 規格改」）
- 實驗室、上課筆記：`.ap-doc`（980px 置中、上 64 下 96px）、`.ap-hero`（48px 標題、21px 說明）、實驗室 `.ap-bento` 兩欄卡片（手機一欄）。
- 各頁 `details.guide`（使用說明／怎麼看）：16px、行高 1.65、閱讀寬度 760px、摘要列 44px。
- 標題不能用 `<header>`：網站頂部的 header 樣式會套到。

## 程式檢討
| 找到的 | 處理 |
|---|---|
| `server.py` 個股新聞：Google RSS 失敗時呼叫沒定義的 `log` → 整個出錯，不會改用鉅亨 | ✅ 補 `log` |
| `/api/scheduler/status` 讀的 `_scan_sched` 只存在開機函式裡 → 永遠回錯誤 | ✅ 改成模組變數 |
| 手機「策略篩選」：🧪 實驗中放在橫向捲動的按鈕列裡，把整列撐到 430px 高 | ✅ 搬到按鈕列下面 |
| B204 起不小心把 3 個 `chip_data` 執行紀錄加進 git | ✅ 拿掉 |
| `render.yaml`、`zbpack.json`（舊主機 Render／Zeabur 設定）、根目錄 `index.html`（舊靜態網站轉址） | ✅ 刪掉（Fly 用不到，程式沒引用） |
| pyflakes 其他「未定義」：course_live `P`、deep_data `Optional`、nest `prev_r` | 看過：不是錯（del 在後面／有 `from __future__ import annotations`／第一次不會讀到） |
| `except` 841 處，其中 168 處什麼都不做（pass／continue） | 大部分是「A 來源失敗換 B」的備援，合理；重工作都包在 `jobs.heavy`（失敗有紀錄），先不動 |
| 前端每個按鈕 `onclick` 呼叫的函式都有定義 | ✅ 沒有缺 |
| 每個 .py 檔都有被用到 | ✅ 沒有孤兒檔 |

## 建議（還沒做，要大改）
- `server.py` 5,050 行、`dashboard.html` 約 9,500 行：之後可以把樣式抽成 `dashboard.css`、各分頁的程式拆檔。
- `requirements.txt` 沒鎖版本：哪天套件出大版本，部署可能突然壞；要鎖得先抓正式站現在裝的版本。
