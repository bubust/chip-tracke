# PLAN-B183：安裝 Kronos 技能（K 線預測模型）

## 起因
用戶 12/12：「幫我安裝 Kronos 的技能」。

## 查到的
- Kronos＝開源的 K 線基礎模型（github.com/shiyu-coder/Kronos，MIT，AAAI 2026），模型放在 Hugging Face（NeoQuasar/Kronos-mini／small／base）。官方 repo 沒有 Claude 技能。
- 網路上有第三方技能「alphaear-predictor」（RKiding/Awesome-finance-skills）也用 Kronos，但 Tessl 掃描 2 個嚴重問題（新聞文字直接塞進提示詞）、ClawHub 標 `torch.load` 可能執行惡意檔，另外要嵌入模型、路徑寫錯 → 不裝。
- 雲端 session 連不到 Hugging Face、Yahoo；正式站 Fly 512MB 裝 torch 會 OOM。

## 做法
- 專案技能 `.claude/skills/kronos/SKILL.md`：什麼時候用、怎麼跑、怎麼解讀、要用之前先回測（含「2025 以前可能被模型看過」）。
- `research/kronos/run_kronos.py`：Yahoo 日 K → 官方 Kronos（程式碼釘 commit 67b630e、模型 safetensors）→ 同一段歷史抽樣 20 條路 → 每天收盤 p10／p50／p90、上漲比例 → JSON、PNG、latest.md。
- `.github/workflows/kronos.yml`：改 `research/kronos/request.txt` push 到 claude/ 分支就跑（也能在 GitHub 網頁手動跑；在 main 上只存 artifact）。
- 還沒回測 △：先不放網站。

## 第一次跑
加權、2330、2317、2454，日 K 400 根，預測 10 個交易日，Kronos-small，20 條路（結果見 research/kronos/results/latest.md）。
