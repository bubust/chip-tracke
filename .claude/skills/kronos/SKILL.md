---
name: kronos
description: 用 Kronos（開源的 K 線預測模型，shiyu-coder/Kronos，AAAI 2026）預測台股／加權接下來幾天的收盤範圍和上漲機率。用戶說「用 Kronos 看」「Kronos 預測」「AI 預測 K 線」「模型猜接下來幾天」「跑一下 Kronos」，或想知道某檔股票／加權接下來 N 天大概會落在哪裡時用這個 skill。要拿 Kronos 當進出場依據、放上網站之前，一定要先照 backtest-research 回測。
---

# Kronos K 線預測（research/kronos/）

Kronos 是專門拿 K 線（開高低收量）訓練的模型：把一段日 K 餵進去，它一根一根「接著寫」接下來的 K 棒。
每次寫出來的不一樣（有抽樣），所以一次跑很多條路，看**範圍**和**幾成的路是往上的**，不要只看一條線。

## 為什麼不用網路上的「alphaear-predictor」技能
那個第三方技能也用 Kronos，但兩個安全掃描都標了風險（新聞文字直接塞進提示詞、`torch.load` 可能執行惡意檔），
而且要另外的嵌入模型、路徑寫錯。這裡只用**官方程式碼（釘在固定 commit）＋官方模型（Hugging Face，safetensors）**。

## 怎麼跑（雲端 session 連不到 Hugging Face、Yahoo → 一律在 GitHub Actions 跑）
1. 改 `research/kronos/request.txt`：
   - `syms`：`^TWII`（加權）、4 碼個股（自動試 .TW、.TWO）、或直接寫 `6488.TWO`
   - `pred`（預測幾個交易日，預設 10）、`lookback`（餵幾根日 K，small／base 最多 512）、`paths`（抽樣幾條路，預設 20）、`model`（mini／small／base，預設 small）
2. commit（`research: Kronos 預測 XXX（Bxx）`）push 到自己的 `claude/` 分支 → `.github/workflows/kronos.yml` 自動跑（約 3～6 分鐘，第一次要下載模型）。
   - 用戶自己也能在 GitHub 網頁「Actions → kronos → Run workflow」跑；在 main 上跑只存 artifact（7 天），不 commit，免得觸發部署。
3. 等跑完：`gh api 'repos/bubust/chip-tracke/actions/workflows/kronos.yml/runs?per_page=1' --jq '.workflow_runs[0] | .status+" "+(.conclusion//"")'`
   → `git pull` → 看 `research/kronos/results/latest.md`（一張表）、`<代號>_<日期>.json`、`.png`（近 90 天＋預測帶）。
4. 回報用戶（白話）：資料到哪一天、現價、第 5 天／第 N 天收盤「八成落在 A～B（中間 C）」、「20 條路有幾成收高於現價」。
   一定附一句：**B184 台指期回測不通過，這是模型猜的範圍，不是買賣訊號**（見下面「回測結果」）；日期不扣國定假日（用「第幾個交易日」講）。

## 解讀
- 上漲比例 50% 左右＝模型沒看法；70%↑／30%↓才算有傾向（仍然 △）。
- 範圍很寬＝模型自己也不確定；跟「過去經驗」（大盤解析的 20 天統計）比一比寬窄。
- 單看一兩次的結果不能說準不準。

## 回測結果（B184，台指期日 K）：不通過
- 樣本外 2025-09～2026-12：照上漲比例做多／做空抱 5、10 天，4 個檢定全部 △（跟隨便挑日子差不多，做空 58 筆總共 −11,239 點）。
- 八成範圍只框到 8% 的實際收盤（應該 80%），比「過去 400 天漲跌幅套在現價上」的簡單範圍（64%）差很多；方向也輸給「永遠猜漲」。
- 原因：日 K 餵 400 根時，它一直猜價格會回到這 400 根的平均。**現價比 400 天平均高 2 個標準差以上時，它幾乎 100% 猜 5 天內大跌 10～19%，實際上照常約六成收高（沒有跌）**。
- 所以回報預測時一定要附：「B184 回測不通過，不是買賣訊號；價格偏離 400 天平均很遠時它會一直猜反轉」，並算出現價離 400 天平均幾個標準差。
- 細節：`PLAN-B184.md`、`research/kronos/REPORT-bt.md`。還沒測：較短的 lookback（60～120 根）、分 K、Kronos-base；要測另開 PLAN 先寫死規則。

## 要拿來用之前：先回測（照 backtest-research）
- 規則先寫死：每個交易日用「到前一天為止」的資料預測（不能偷看），記下第 5／10 天的上漲比例和 p10～p90。
- 判準：① 上漲比例 ≥ 某門檻時，實際 N 天後上漲的比例 vs 隨便挑日子（每筆配 5 筆）；② 實際收盤落在 p10～p90 的比例應接近 80%（校準）。
  月份 block bootstrap 2,000 次、多個檢定 BH、分年／樣本外；成本來回 0.02%。結果標 ✅／△／✗。
- Kronos 的訓練資料到 2025 年左右，**2025 以前的回測可能已經被模型看過**（偷看）：樣本外只算 2026 年起，這點寫進 PLAN。
- 網站上沒通過的一律標 △。

## 檔案
- `research/kronos/run_kronos.py`：抓 Yahoo 日 K → Kronos 批次抽樣 → JSON／PNG／latest.md
- `research/kronos/request.txt`：要跑什麼
- `.github/workflows/kronos.yml`：安裝 torch（CPU）＋釘住的 Kronos 程式碼＋快取模型；結果 commit 回分支
- 正式站（Fly 512MB）**不跑** Kronos（torch 太大會 OOM）；要上網站就用 Actions 每天跑完把結果 JSON commit 進來給網站讀。
