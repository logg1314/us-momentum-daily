> [!IMPORTANT]
> **[SYSTEM SYNC v2.4.2 / Paper Lab v3.6 / GATE-08 V2.7_OPTION_A / War Room V6.4.1 — 四段戰報板、本機交割單體檢艙、三合一盤中作戰與傻瓜一鍵版 Colab]**
> 適用於所有 Gemini AI 對話與系統實戰：`Screener v2.4.2`（五軌選股、Clean ADR20、事件記憶、真 `W-FRI` Weinstein、Martin Luk `RECLAIM_ZONE`、`VCP_Score`／`Tight_Pattern`／`39` 欄 `universe_screener.json` 獨立輸出、display-only `Actionable_Rank`、`yfinance` 平行財報後備，及 **`CONFIG["ALPHA_FLAGS"]` 經 70/30 OOS 驗證啟用 `STOP_ARCH_V242` + `ML_FILTER_V242`**（`LEADER_POOL_V242` 維持 `"shadow"`））、`GATE-08 V2.7_OPTION_A`（`BREADTH·2` / `MOMENTUM·1` / **`BREAKOUT·3`** / `AUX_G4` 三態）、`Paper Lab v3.6`（算法 US 半日市鎖、統一 `Max_Chase` / `EXPIRED_NO_CHASE`、Fast BE `MFE>=1.5R / D10+>=1R`、Principal Heat 主閘 vs Profit-at-Risk、`0.45%/0.30%` 1R、雙檔移動止盈 `9/10 EMA` vs 急噴 `One-Bar / Two-Bar Low`、B1–B4 + `C_Plus_FastBE_9EMA`、`15D_STAGNATION_REVIEW`）、**三合一盤中自動作戰（`combat_session_scan.py` `premarket` / `opening_orb` / `reclaim_close` ＋ ET 過期排程防呆鎖 `is_within_et_phase_window()`）**、**OpenRouter T2 多模型情報套件**、**傻瓜一鍵版 Colab（`08` 教練室＋週末牛股/假突破盲測 K 線圖卡 PDF、`09` 廣東話公司簡介一鍵補齊器）** 及 **`War Room V6.4.1`**（**Tab 05 `實戰作戰台`** 新增 `📡 今日四段自動戰報板` ＋ `🩺 富途／IB 交割單一鍵體檢艙` 100% 本機解析並一鍵同步「錯誤鏡」＋預設銀碼遮罩 `***`）。

# TACTICAL WAR ROOM V6.4.1 & QM ECOSYSTEM · 系統總說明書 (`SYSTEM_BRAIN.md`)

> **最後更新**：2026-12-29 HKT ｜ **單一真相來源（Single Source of Truth — 母本：`qm-screener-auto/SYSTEM_BRAIN.md`）**  
> **適用範圍**：`us-momentum-daily` 戰情室終端（V6.4.1）、`qm-screener-auto` 五軌選股器（v2.4.2）＋ AI Paper Lab 結算引擎（v3.6）、`combat_session_scan.py` 三合一盤中作戰雷達、傻瓜一鍵版 Colab `08_Trader_Coach_Lab.ipynb`（含週末 K 線圖卡練習簿 PDF）與 `09_Ticker_Cantonese_Wiki_Builder.ipynb`、`futu-trading-journal` 紀律審計、美股短線動能 16 圖實戰報告（V2.2）、盤前／收市速報、週度預測覆盤暨 CFTC COT v2 報告。  
> **使用方式**：在 Antigravity IDE 或新 AI 對話中直接引用 `@SYSTEM_BRAIN.md`，即可完整載入全套量化公式、風控鐵律、雲端架構與個人化交付規範。由 `sync_docs_ssot.py` 自動同步至 `us-momentum-daily` 及 Google Drive。

---

## 一、全域系統架構與自動化時間軸

### 1. 五大核心模組分工

| 模組 | 平台 / 儲存庫 / 位置 | 核心檔案 / 識別碼 | 核心職責 |
| :--- | :--- | :--- | :--- |
| **1. 前端戰情終端 (V6.4.1)** | GitHub Pages (`logg1314/us-momentum-daily`) | `index.html`, `manifest.json`<br>`https://logg1314.github.io/us-momentum-daily/` | `08 TACTICAL UNIT` 終端：Tab 01–04 完整保留（Theme Atlas 41 主題、`GATE-08 V2.7_OPTION_A`、Chart 2.5＋不擋圖 `#chart-hud-strip`＋真全屏、可拖曳雙艙比例、Tab 03 自選 Screener `TIGHT_QM_ML` / `DYN_LEADER`、Tab 04 雙口徑本金熱度 vs Profit-at-Risk＋`FREE ROLL` 徽章）＋ **Tab 05 `實戰作戰台`**（⓪ **`📡 今日四段自動戰報板`** 直讀 `grok_battle_feed.json` 四時段、① 本機 `localStorage` Real Book＋預設 `👁️ 銀碼遮罩：ON`、② 22:00 Staging Desk `富途牛牛 ⇄ IBKR`＋純客觀 WhatsApp 卡、③ 22:30 EP/15m ORB 雷達、④ **`🩺 富途／IB 交割單一鍵體檢艙`** 100% 瀏覽器本機解析 Excel/CSV 自動配對買賣並一鍵同步「錯誤鏡」）＋ **U-A 至 U-J 強化** |
| **2. 戰情室盤後同步引擎** | GitHub Actions (`logg1314/us-momentum-daily`) | `.github/workflows/daily_update.yml` (V6.4.1)<br>`update_report.py` | 接收 `screener_completed`、**`combat_feed_updated`（3 秒快徑合併 `data/grok_battle_feed.json` 之 `premarket` / `opening_orb` / `reclaim_close`）** 或後備排程（含 **Backup Schedule Guard** 與算法半日市判斷）；單筆建議風險對齊 `decision_funnel_v59.layer3_multiplier.final_risk_tier_s_pct`（`0.45%` / `0.30%` / `0.00%`）；輸出 `data/summary.json`, `gates_history_2y.json`, `futures.json`, `screener.json`, `universe_screener.json`, `grok_battle_feed.json`, `paper_trade.json`, `candles/*.json` 等 |
| **3. 盤中即時代理與 ET 分發** | Cloudflare Workers (`massive-proxy`) | `cloudflare_worker.js`<br>`https://massive-proxy.logg1314156.workers.dev` | 隱藏 `MASSIVE_API_KEY`，提供即時 `5m`/`15m`/`1H`/`1D`、`Pace RVOL`、**`?mode=reclaim_radar`**、**`?mode=premarket_guard`**、**`?mode=xray`**，以及 **`scheduled()` ET 時鐘分發器**（`09:00` premarket、`09:45` opening_orb、`15:40` / 半日 `12:40 ET` `reclaim_close`、`16:36` / 半日 `13:36 ET` screener via `env.GH_DISPATCH_TOKEN`） |
| **4. 五軌選股、三合一盤中作戰與紙盤結算** | GitHub 私有庫 (`logg1314/qm-screener-auto`) | `daily_qm_screener.yml` / `intraday_combat_sessions.yml`<br>`qm_momentum_screener_v2.4.py` (`v2.4.2`) / `paper_lab_engine.py` (`v3.6`) / `combat_session_scan.py` / `replay_backtest_v24.py` | 440D 快取、五軌掃描＋`ALPHA_FLAGS`（`STOP_ARCH_V242` + `ML_FILTER_V242` = `"on"`，`LEADER_POOL_V242` = `"shadow"`）＋display-only `Actionable_Rank`＋獨立 `universe_screener.json`；**三合一盤中客觀掃描**（`premarket` / `opening_orb` / `reclaim_close` 統一整合至 `intraday_combat_sessions.yml`，已淘汰舊獨立 `intraday_reclaim_radar.yml`；內建 `is_within_et_phase_window()` 防止 GitHub 排程延遲覆寫收市數據，及 `_assert_no_personal_keys()` 私隱攔截；無需 Telegram 亦直達網站與 Drive `.md`，有設 Telegram 則自動同步推播）；`Paper Lab v3.6` 與 120D OOS 消融回測 |
| **5. 雲端總庫與傻瓜一鍵版 Colab** | Google Drive + Sheets + Gmail + Colab | `Trading_總庫/` (`1EQ_OBoq1KhHpjQpi68-_kpRZbGG9MTDG`)<br>`03_每日報告文字檔_Daily_Reports_MD/` (`1S2_pzRrOWrf7erbhmZyisRySW4WIv69R`)<br>`08_Trader_Coach_Lab.ipynb` (`15d5K0BZApIjo_ZluIzx5Pb6OwWPsoPE_`)<br>`09_Ticker_Cantonese_Wiki_Builder.ipynb` (`1bTdvktxACetW38vBX3AdWWYJ0A7BfUXc`) | **全隱藏程式碼 Form-mode (`"cellView": "form"`) 傻瓜一鍵版 Colab**：`08` 步驟 1 真倉 V6.4 白話體檢＋新規矩重播對照、步驟 2 一鍵生成週末【真大牛股 vs 假突破陷阱】盲測高清 K 線圖卡 PDF 練習簿（`Weekend_Chart_Flashcards_YYYYMMDD.pdf`）；`09` 一鍵自動斷點續傳補齊全美股廣東話公司簡介（`ticker_wiki_zh.json`）；另含紙盤指令中心、16 圖日報（V2.2）、盤前／盤後速報、每日客觀 `.md` 與 COT v2 報告 |

### 2. 全域自動化排程時間軸（香港時間 HKT / 冬令對齊）

```mermaid
flowchart LR
    A["21:30 HKT / 09:00 ET<br/>盤前速報 PDF + combat_session_scan<br/>(premarket -> Tab 05 + Drive MD)"] --> B["09:45 ET<br/>opening_orb 15m 突破掃描<br/>(Tab 05 + Drive MD)"]
    B --> C["15:40 ET (半日 12:40 ET)<br/>reclaim_close 尾市回踩企穩<br/>(Tab 05 + Drive MD + 選配 TG)"]
    C --> D["週二至六 05:38 / 07:13 / 08:43 HKT<br/>qm-screener-auto 三段錯峰<br/>v2.4.2 + GATE-08 V2.7 + Paper Lab v3.6"]
    C --> E["週二至六 06:15 / 06:30 HKT<br/>16 圖動能實戰報告 V2.2<br/>+ 收市深度覆盤 PDF"]
    D -- "repository_dispatch<br/>(screener_completed / combat_feed_updated)" --> F["us-momentum-daily<br/>update_report.py V6.4.1<br/>OpenRouter T2 + GitHub Pages V6.4.1"]
    D --> G["每日 / 週六<br/>QM_Daily_Report PDF<br/>& 03_每日報告文字檔_Daily_Reports_MD"]
    F --> H["週六 08:00 HKT<br/>週度覆盤 + COT v2<br/>& 一鍵版 Colab 教練圖卡 PDF"]
```

| 香港時間 (HKT) | 排程設定 / 觸發機制 | 執行系統 / 任務 | 核心產出與目標路徑 |
| :--- | :--- | :--- | :--- |
| **週一至五 21:30 / 22:05** | 定時任務 / `intraday_combat_sessions.yml` (`09:00 ET`) | 美股開市前速報 ＋ `combat_session_scan.py --phase premarket` | `US_Market_PreMarket_YYYYMMDD.pdf`；客觀盤前 `.md` 存 `03_每日報告文字檔_Daily_Reports_MD` 並發 `combat_feed_updated` 秒級更新網站 Tab 05 `grok_battle_feed.json`（若 GitHub 排程延誤逾美東窗口自動防呆跳過） |
| **週一至五 22:50 (冬)** | `intraday_combat_sessions.yml` (`09:45 ET`) | `combat_session_scan.py --phase opening_orb` | 15m ORB 突破與統一 `Max_Chase` 檢查（零個人倉位欄位）→ 網站 Tab 05 `grok_battle_feed.json`＋Drive `.md` |
| **週二至六 04:38 (冬)** | `intraday_combat_sessions.yml` (`15:40 ET` / 半日 `12:40 ET`) | `combat_session_scan.py --phase reclaim_close` | B1 尾市 `RECLAIM_ZONE` 回踩企穩確認（已合併進同一套三合一工作流，無需 Telegram 亦直出網站 Tab 05 `🌙 03:40 尾市回踩` 與 Drive `.md`；有設 Telegram 則自動同步推播） |
| **週二至六 06:15** | 定時任務（方案 A 假期防呆） | 美股短線動能 16 圖實戰報告 (`V2.2`) | 11 頁 PDF（17 圖）＋ UTF-8 BOM 粵／英播音稿 → Drive `US_Stock_Momentum_Reports_Shared` (`1A1h0CjKy2S8O1_wc_kWwD0DYmwVdhEDW`) ＋ 2 封 Gmail 分眾草稿 |
| **週二至六 05:38 / 07:13 / 08:43** | `cron: '38 21 * * 1-5'`, `'13 23 * * 1-5'`, `'43 0 * * 2-6'`（及 Worker `16:36 ET` / 半日 `13:36 ET`） | `logg1314/qm-screener-auto` (`daily_qm_screener.yml`) | 1. `precheck`（算法半日市鎖／假期／去重）<br>2. `qm_momentum_screener_v2.4.py` (`v2.4.2`) → `latest/screener.json`, `universe_screener.json`, `ohlcv.json` ＋ **13 頁** Excel<br>3. `paper_lab_engine.py --phase postrun` (`v3.6`) → 結算 49 欄 `trade_ledger.csv` ＋ `AI_Context_LATEST.json` ＋ 日記對齊<br>4. 步驟 `5c` 存客觀 `US_Morning_Brief_YYYYMMDD.md` → `03_每日報告文字檔_Daily_Reports_MD`<br>5. Push 後發送 `screener_completed` |
| **週二至六 06:30** | 定時任務 | 美股收市深度覆盤 | `US_Market_PostClose_YYYYMMDD.pdf` ＋ 雙語 `.txt` → Drive `15wxAdFxXeiBFXqCTwGa8CecY1KxMkGtX` |
| **事件觸發 / 後備排程** | `repository_dispatch: [screener_completed, combat_feed_updated]`<br>＋ Backup Schedule Guard | `logg1314/us-momentum-daily` (`daily_update.yml` V6.4.1) | `combat_feed_updated` 走 **3 秒快徑**合併 `data/grok_battle_feed.json`（支援 `premarket` / `opening_orb` / `reclaim_close`）；主同步跑 `update_report.py` 寫入 `data/summary.json`, `universe_screener.json`, `paper_trade.json`, `grok_battle_feed.json`, `candles/*.json` → 部署 GitHub Pages V6.4.1 |
| **每日 / 每週六** | Paper Trading Copilot 審核排程 | AI Paper Lab 每日及週度戰報 | 獨立審圖落單寫入 `QM_Paper_Command_Center`，產出 `QM_Daily_Report_YYYYMMDD.pdf` 及 `QM_Weekly_Journal_YYYYMMDD.pdf` → Drive `Trading_總庫` (`1EQ_OBoq1KhHpjQpi68-_kpRZbGG9MTDG`) |
| **每週六 08:00 / 週末** | 每週六定時任務 / 傻瓜一鍵版 Colab | 週度預測覆盤暨 CFTC COT v2 ＋ Colab `08` 教練圖卡 PDF | 5 頁高清覆盤暨 COT v2 PDF ＋ 3 年動態公式 `.xlsx`；週末撳一粒 `▶` 生成 `Weekend_Chart_Flashcards_YYYYMMDD.pdf` 練眼力 |

---

## 二、API、雲端資源 ID 與金鑰安全鐵律

> [!CAUTION]
> **金鑰安全最高紅線**：嚴禁在任何公開 Repo 程式碼、JSON、PDF 報告、Markdown 說明書或對話回覆中硬編碼或輸出任何 API Key / Token 原文。

### 1. API 憑證與 GitHub Secrets 清單

| 變數 / 服務名稱 | 方案與技術規格 | 儲存位置 | 核心用途與限制 |
| :--- | :--- | :--- | :--- |
| **`MASSIVE_API_KEY`** | Massive Stocks Starter Plan（無限 REST、**5 年日線 = 1,820 日曆日 / ~1,300 根 K 線**、15m 延遲 Snapshot、Dividends API） | 本機 `massive_key.local` / `.env`、GitHub Secrets、Cloudflare Worker、Drive `massive_api_key.txt` (`1jJPM0GfoKCo4tKGRTcQ1q6a67C6_3i6k`) | 全美普通股 (`type=CS`) OHLCV、Grouped Daily 真實寬度、新聞與市值；**必須關閉 `/vX/reference/financials`**（屬 Advanced 權限）；Live EP Radar 建議 `09:45 ET` 後執行 |
| **`FINNHUB_API_KEY`** | Finnhub 免費財報日曆（21D）＋ 平行 Nasdaq 後備（16D） | 本機 `finnhub_key.local` / `.env`、`qm-screener-auto` Secrets | 12 小時快取 `massive_earnings_cache.json`；抓取失敗必須誠實標示 `EarningsCal_Unverified` |
| **`OPENROUTER_API_KEY`** | OpenRouter Paid T2（香港直連主力 LLM）；配 GitHub Variables `OPENROUTER_MODEL`、`OPENROUTER_FALLBACK_MODEL`、`OPENROUTER_DAILY_CAP_USD`（預設 **`0.45`**，達 68% = `$0.306` 自動降級 Flash） | `us-momentum-daily` Secrets & Variables | 預設文字鏈：`qwen/qwen3.8-flash` → `qwen/qwen3.7-flash` → `deepseek/deepseek-v4-flash`；T2 情報套件：催化標籤＋SEC EDGAR 攤薄掃描（`deepseek/deepseek-v4-flash`）、三模型紅隊淡友觀點（`deepseek/deepseek-v4-pro` / `qwen/qwen3.7-plus` / `z-ai/glm-5.4`）、多模態 K 線視覺評級 `A+–C`（`qwen/qwen3.7-plus`）、每週深度策略備忘（`qwen/qwen3.8-max-0902`） |
| **`GEMINI_API_KEY`** | Google Gemini API（**選配後備**） | `us-momentum-daily` Secrets（選填） | 香港地區受地理限制；網站已預設由 `OPENROUTER_API_KEY` 全權接管生成廣東話大市定調 (`ai_brief`)、異動摘要及 32 字內業務簡介 |
| **`SCREENER_REPO_TOKEN`** | GitHub Fine-grained PAT（僅授權 `qm-screener-auto` `Contents: Read-only`） | `us-momentum-daily` Secrets | 跨 Repo 讀取私有庫 `latest/screener.json`、`latest/universe_screener.json`、`latest/ohlcv.json` 及 `data/ledger/*`（`trade_ledger.csv`、`daily_snapshots.csv`、`control_pass.csv`、`holdings_ohlcv_latest.json`、`ai_context_latest.json`） |
| **`WAR_ROOM_DISPATCH_TOKEN`** | GitHub PAT（授權 `us-momentum-daily` `Contents: Write`） | `qm-screener-auto` Secrets（選配） | Screener + Paper Lab 推送完成後即時發送 `screener_completed` 觸發戰情室更新（未設定時自動退回 `06:47 / 08:52 HKT` 排程＋Backup Schedule Guard） |
| **`GDRIVE_WEBHOOK_URL` / `TOKEN`** | Google Apps Script (`QM_Screener_Drive_Uploader`) | `qm-screener-auto` Secrets | 自動上傳 **13 頁**原始選股 Excel 至 `Trading_總庫 > trading idea` |
| **`PAPER_BRIDGE_URL` / `TOKEN`** | Google Apps Script (`QM_Paper_Lab_Bridge`, ID: `1v6yY1sYU3JEo8A5ifsSuW7nz32EsDBBK4ZdKYRLsquFZl6v2ftzPcXo5`) | `qm-screener-auto` & `us-momentum-daily` Secrets | 雙向同步 `QM_Paper_Command_Center` 試算表與上傳 `Paper_Trading_Lab` 雲端記憶包 |
| **`DRIVE_BRIDGE_URL`** | Google Apps Script PDF 列表橋接 | `us-momentum-daily` Secrets | 供戰情室網站同步讀取 Google Drive 最新戰報 PDF 清單並供 `report_calls_ledger.json` 擷取報告點名股 |
| **`TG_BOT_TOKEN` / `TG_CHAT_ID`** | Telegram Bot API | `qm-screener-auto` Secrets | 每日 `postrun` 結算完成或異常失敗時即時推送手機通知 |

### 2. Google Drive 資料夾與 Google Sheets 單一真相清單

| 資源名稱 | Google ID | 角色與使用規範 |
| :--- | :--- | :--- |
| **`Trading_總庫/`（根目錄）** | `1EQ_OBoq1KhHpjQpi68-_kpRZbGG9MTDG` | 系統總知識庫、`SYSTEM_BRAIN.md`、`QM_Daily_Report_YYYYMMDD.pdf`、`QM_Weekly_Journal_YYYYMMDD.pdf` 歸檔 |
| **`Paper_Trading_Lab/`（雲端記憶庫）** | `1Egobzzaq4MoVSGPBOkiVaKWiiuxEjcIT` | 位於 `Trading_總庫/trading idea/Paper_Trading_Lab/`；存放 `AI_Context_LATEST.json`、`Holdings_OHLCV_LATEST.json`、`Trade_Notes_LATEST.json`、`QM_Screener_LATEST.xlsx`、`Paper_Diary_LATEST.md` 及 `Archive/`、`Diary/` |
| **`QM_Paper_Command_Center`（指令試算表）** | `1jJ7GDm2wqs80Qs1BApVnGryVpa_TvsGV7f8x3Oq3-bs` | Paper Trading 單一真實互動中心：含 `Pending_Orders`、`Control_Queue`、`Ledger_Mirror`、`Daily_Snapshots` 四大分頁 |
| **`US_Stock_Momentum_Reports_Shared/`** | `1A1h0CjKy2S8O1_wc_kWwD0DYmwVdhEDW` | 每日 16 圖 PDF、雙語 `.txt` 播音稿及週度覆盤暨 COT v2 報告共用成品夾（**嚴禁覆寫舊報告，僅建新檔；不混入 `.md`**） |
| **`02_盤前盤後速報_Pre_Post_Market/`** | `15wxAdFxXeiBFXqCTwGa8CecY1KxMkGtX` | 每日 `US_Market_PreMarket_YYYYMMDD` 及 `US_Market_PostClose_YYYYMMDD` PDF 與雙語播音稿歸檔 |
| **`03_每日報告文字檔_Daily_Reports_MD/`** | `1S2_pzRrOWrf7erbhmZyisRySW4WIv69R` | 位於 `Trading_總庫/` 下之獨立子資料夾；專門存檔每日 16 圖動能報告、盤前／盤後速報及週度覆盤之 `.md` 文字版（按日期 `YYYYMMDD` 建新檔、永不覆寫舊檔），方便其他 AI 對話直接讀取 |
| **Google Sheet 動量總表** | `1_xv9pPrxhx9A4OyhrvyTTJuKNXk8rn0m-eAWvnbdXWI` | 16 圖報告讀取 `Assets`、`Structure`、`Industry` 三分頁，強制核對儲存格 `C3` 日期 |
| **Stockbee Market Monitor** | `1O6OhS7ciA8zwfycBfGPbP2fWJnR0pn2UUvFZVDP9jpE` | 提取 `2026` 分頁之 `4% 升跌家數`、`5D/10D Ratio`、`Q±25%`、`T2108` 及 `S&P` 官方收市點數 |

---

## 三、底層價格口徑、市寬決策層級與核心量化公式

### 1. 雙口徑價格與指標預熱規範（強制 `>= 250` 交易日暖機）

* **暖機長度**：Yahoo Finance v8 (`range=2y&interval=1d` ≈ 500 bars) 或 Massive API（Screener 回補 `440` 工作日 / 保留 `480` 日；戰情室拉取 `1,820` 日曆日 ≈ `1,300` bars），確保 `SMA200` 與 `EMA50` 零空值、零漂移。
* **防盤中污染鎖（US Session-Close Guard）**：凡日線收市結算與快取寫入，若當日為美東交易日，必須已過美東 **`16:30 ET`**（半日市如感恩節翌日 `11-27`、平安夜 `12-24` 為 **`13:30 ET`**），嚴禁將開市初段不完整 K 線寫入日線快取。
* **嚴格過濾槓桿與非普通股**：全市場選股與異動掃描只納入活躍普通股（`type=CS` / `ADRC`），嚴格剔除所有槓桿、反向及各類 ETF / ETN / Warrant / SPAC（過濾關鍵字：`ETF`, `ETN`, `2X`, `3X`, `1.5X`, `-1X`, `-2X`, `-3X`, `ULTRA`, `INVERSE`, `DIREXION`, `PROSHARES`, `GRANITESHARES`, `T-REX`, `DEFIANCE`, `YIELDMAX`, `ROUNDHILL` 等）。

| 指標類別 | 強制價格口徑 | 數學公式與實作細節 | 適用場景 |
| :--- | :--- | :--- | :--- |
| **報價 / 均線 / 波幅 / 點位** | **僅拆股調整收市價**<br>(`Close`, `auto_adjust=False`) | `1D% = (Close[-1] / Close[-2] - 1) * 100`<br>`EMA(N)`：`ewm(span=N, adjust=False)`<br>`Wilder RSI(14)`：`au = (au * 13 + up[i]) / 14`<br>`ADR20%`：`mean((High / Low - 1) * 100, window=20)` | K 線圖、封面報價、均線結構、Pivot 觸發價、止損位與目標價 |
| **相對強弱超額回報 (`REL`)** | **含派息復權收市價**<br>(`Adj Close` / Massive `/v3/reference/dividends` CRSP 因子) | **按日期對齊、無中途捨入**：`R_N = (Adj[-1] / Adj[-(N+1)] - 1) * 100`；`REL_N = R_Asset_N - R_SPY_N`（嚴格算術差）<br>衍生：`ΔREL = REL20 - REL60`、`REL20_RSP`（對等權標普）、`α20 = R20 - β120·R_SPY20`（扣 Beta 超額）、`REL20_Z`（20D 主動回報標準分） | 戰情室板塊輪動（`sec_strong` 要求 `REL20 > 0 且 α20 > 0`）、16 圖報告 `REL5% / REL20% / REL60%`（註：與 Screener 21/63D `RS_vs_SPY_1M/3M` 屬不同窗口，嚴禁混用） |
| **相對強弱線 (`RS Line`) & JdK RRG** | **衍生自 `Adj Close`** | `RS_Line = Adj_Asset / Adj_SPY`<br>`🔥RS破20日高`：`RS_Line[-1] >= max(前19日) * 0.9999`<br>**JdK 週線 RRG**：`RS-Ratio`（50D 標準化）× `RS-Momentum`（10D 動能），每點間隔 1 週 × 5 週 | 板塊輪動象限切換、`⚡早期轉強雷達`、個股領先破頂 (`RS_Lead_High`) |
| **排名分 vs 超額回報區分** | 橫截面百分位 vs 百分比 | **`20R / 60R`**：全場橫截面 `0–100` 百分位排名分<br>**`REL20% / REL60%`**：對比 `SPY` 超額回報百分比 | 16 圖報告第 1 頁須明確標註區分，嚴禁混為一談 |
| **相對成交量 (`RVOL` & `Pace RVOL`)** | 原始成交量 / 成交額 | 收市 `RVOL = Vol[-1] / mean(Vol[-21:-1])`<br>盤中（`09:30–16:00 ET` 共 390 分鐘）：`推算全日量 = 當前量 / (已開市分鐘 / 390)`，`Pace RVOL = 推算全日量 / 20D均量` | 盤中突破真偽驗證、子行業與領頭股放量確認 |
| **V5.2 決策情報 & 期貨工具** | 結算帳本 + 規格表 | **Action List**（止損 / 2R / EMA10 / 5D <0.5R 時間止損 / 業績與宏觀閘門）、**Portfolio Heat**（2.0% 上限＋含掛單預計熱度＋60D 相關性 >0.70）、**Exposure Dial**（0/25/50/100% Advisory＋資金曲線剎車）、**期貨工具**（DXY 改 `DX-Y.NYB`、合約點值＋Micro 計張數、轉倉倒數、跨資產動能綜合分） | Tab 02 期貨、Tab 04 Paper Lab 每日實戰決策與 `AI_Context_LATEST.json` |

### 2. 核心決策層級：寬度優先（Dual Breadth → 行業動力 → 個股）

1. **領先原則 & V5.3 Dual Market Breadth（雙讀數並列、零估算歷史）**：
   * **🅐 Stockbee 嚴格版（計分主源）**：純普通股 `type=CS`、`Close >= $5`、`Vol >= 100k` 且 **成交量 > 前一日**；`T2108` 為真實 **`% > SMA40`**（已徹底刪除舊版估算公式）。
   * **🅑 Kelileo 版（確認源）**：普通股 `CS + ADRC`（不含 ETF）、`Close >= $5`、`Vol >= 300k`、純單日 `±4%`；附 **動力股佔比**（63D 升 `>= 20%` 且成交額 `>= $5M`，10 年參考分位 `4.1 / 6.3 / 15.4 / 31.1 / 39.4%`）與 **SPY/QQQ 距 50 日 EMA 之 ATR 距離**。
   * **確認與背離規則**：`Regime Score` 預設用 🅐 計分；**半日市自動切用 🅑**；若 🅑 轉強但 🅐 未跟（`DIVERGE_HOLLOW_RALLY`），代表無量反彈，Exposure Dial（Advisory）自動降一級；若 🅐/🅑 同步 `UP4 >= 300` 且 `10D Ratio > 1` 標記 **`THRUST`**。
2. **V5.3 中間層：三層行業動力（Lift / Z / FDR / ΔLift / Pace）＋ RS 自動浮現主題**：
   * **三層分類**：`Sector (11)` → `Industry (~50，base >= 20)` → `Sub-Industry (~145，base >= 8，Empirical Bayes 收縮)`，每週由獨立 workflow `industry_map_refresh.yml` 以 Yahoo Finance 為主 + Massive SIC 後備更新 `data/industry_map.json`。
   * **判讀三步曲**：① 先看大市（Dual Breadth + 動力股佔比 + SPY/QQQ ATR 距離）定倉位 → ② 看靜態表（`Lift`、`Z > 1.96` 兼過 BH-FDR、`季度 Median > 0`、`Group RS Rank`）找主線 → ③ 看動態表（`ΔLift` + `Pace` / 波幅標準化 `Pace-VN` + 連續改善日數 `improve_streak`）抓轉折、避陷阱。
   * **四象限標籤**：`🏆 LEADER`（`Z > 1.96 & Med63 > 0 & ΔLift >= 0`）、`⚠️ FALSE_STRENGTH`（`Lift > 1.5 & ΔLift < 0 & Pace < 0`，候選扣 3 分）、`🛡️ DEFENSIVE_ONLY`（`ΔLift > 0 & Med21 < 0`）、`🌱 EARLY_TURN`（`Lift < 1 & Pace-VN 前 20% & ΔLift > 0`）。
   * **RS 自動浮現主題（零人手名單）**：取全市場 `RS3M >= 85` 且 `DV20 >= $5M` 領頭股，以 63D 日回報相關系數（`ρ >= 0.5`）層次聚類並自動命名、按 `RS × Pace` 排前 8 組、以 Jaccard 追蹤出現日數 `age_days`，前 3 組領頭股自動匯出至 TradingView `###Leading Groups`。
3. **戰情室五維 Regime Score（`0–100`，全程使用 Screener 真實歷史）**：
   * `5D / 10D Ratio`（**30%**）＋ 真 `T2108 (>40MA)`（**25%**）＋ 四大指數 `SPY/QQQ/IWM/RSP` 站上 `21E/50M` 達標數 `0–8`（**25%**）＋ `SPY ATR(14)%` 波動平靜度（**10%**）＋ 當日升跌 `4%+` 脈衝比例（**10%**）。
   * **前端頂部風險鎖（Stockbee 5D Gate）**：`r5d < 1.0` 自動啟動鎖倉防守顯示 **`0.30% RISK`**（極弱時可降至 `0.25%`）；`r5d >= 1.0` 解鎖至 **`0.50% RISK`**（五維總分 `>= 65` 上調至 **`0.75% RISK`**）。
4. **Paper Lab 實戰落盤三級體制對照**：
   * **Bullish Stage 2（強勢牛市）**：Tier S `0.75%–1.0%`；Tier A `0.50%`；Tier B `0.25%` 試水溫。
   * **Breadth-Thrust Recovery / Selective（寬度先行回暖）**：當 `UP4_DN4_Ratio_5D >= 1.5–2.0`、`10D >= 1.0` 且 `Net_52W_Highs > 0`，即使 `SPY/QQQ < SMA50`，每日仍須主動就合資格 Tier S 與乾淨 Tier A 部署 **`1–3` 張非重疊板塊 `BUY_STOP` 條件單**，單筆風險 **`0.25%–0.35%`**（基準 `0.25%`），交由市場觸發價過濾真突破。
   * **True Defensive / Bear Bounce Trap（真正防守）**：當 `UP4_DN4_Ratio_5D < 1.0`、`>SMA20 < 35%` 或 `Net_52W_Highs < 0` 兼 5D 寬度走弱，維持 **100% 現金（0 新單）**，或僅極嚴格限制 Tier S `<= 0.25%`。

### 3. 倉位計算、三層防追高（MAX CHASE）與出場紀律

* **強制雙重上限股數公式（單筆風險 `%` ＋ 單股佔總資金上限 `20%`）**：
  $$\text{Shares} = \min\!\left(\left\lfloor\frac{\text{Account\_Equity} \times \text{Risk\_Pct}}{\text{Entry\_Price} - \text{Hard\_Stop\_Price}}\right\rfloor,\; \left\lfloor\frac{\text{Account\_Equity} \times 0.20}{\text{Entry\_Price}}\right\rfloor\right)$$
* **戰術買入點（`Tactical_Pivot`）**：與 60D `Pole_High` 及 `Overhead_15D_High` 嚴格分離；若出現 `Inside_Day` 取昨日最高價，否則取近 5 日最高價；條件觸發價 **`Buy_Stop_Price = Tactical_Pivot × 1.001`**。
* **止損寬度警戒**：硬止損取 `Swing_Low_5D` 或 `DRE_Hard_Stop`（上限 `6%–8%`，Screener 理想值 `<= 1.25 × ADR`；戰情室測距尺若 `(Pivot - Stop) / Pivot > 1.0 × ADR20%` 即閃爍紅色警告）。
* **防裂口追高機制（`v3.6` 統一公式，跨層一致）**：
  1. **統一 `Max_Chase`（選股器／Paper Lab／`update_report.py`／戰情室 Tab 04–05）**：優先取明確欄位或 `MaxChase` note，其次 **`Buy_Stop_Price + 0.25 × ADR_Dollars`**（無 ADR 才退回 `max_gap_pct` 後備）。
  2. **Paper Lab 結算引擎 (`v3.6` `paper_lab_engine.py`)**：`BUY_STOP` 開市或非 DAY 收市高於 `eff_max_chase`、以及 `RECLAIM_ZONE` 當日 `low > z_hi * 1.005` 統一標記 **`EXPIRED_NO_CHASE`**（取代矛盾訊息）。
  3. **戰情室網頁監控徽章（`index.html` / `update_report.py`）**：同步顯示統一 `max_chase_price`，開市超出即提示不可追價。
* **持倉推進與出場鐵律（`v3.6` 更新）**：
  * **首日收市上移 LOD**：觸發買入當日若無即日掃損，收市後自動將止損上移至 `max(原止損, 突破日 Low - $0.02)`。
  * **Fast BE 保本與 `+2R` 分批鎖利（Free Roll）**：`maybe_promote_fast_breakeven()` 於 **`MFE >= 1.5R`** 或 **`D10+ 且 UR >= 1.0R`** 自動推進保本止損（當日與每日結算皆檢查）；`classify_process_grade()` 豁免 `MFE >= 1.5R` 或 `holding_days >= 10` 之 `ERR_EARLY_BREAKEVEN_SHAKEOUT` 扣分（第 1–3 日過早保本震出仍會標記）。達 `Target_2R` 先沽出 `1/3` 至 `1/2` 鎖利。
  * **移動止盈雙檔制（依升勢斜率切換）與時間檢視**：
    1. **正常斜率升勢（Normal Slope）**：突破後沿健康斜率穩步推進時，以日線收市跌穿 **`9 EMA` / `10 EMA`**（慢速大型股可用 `20/21 EMA`）作移動止盈，保留呼吸空間食盡主升段。
    2. **拋物線急升（Parabolic Move / 角度極陡急拉）**：當股價連日急噴、斜率陡峭並大幅拋離 `9/10 EMA`（如偏離 `>= 2.5 × ADR` 或連拉巨陽）時，嚴禁死等回落至 `9 EMA` 嘔突利潤，必須即時收緊止盈，改用 **`One-Bar Technique`（以前 1 支日 K 低位 `Prior 1-Bar Low` 作貼身止損）** 或 **`Two-Bar Technique`（以近 2 支日 K 最低位 `Prior 2-Bar Low` 作止損）** 鎖定暴利（Paper Lab 審核亦應透過 `MODIFY_STOP` 按 1-Bar / 2-Bar 低位上移止損）。
    3. **時間檢視與鐵律**：**`15 <= hold_days < 20` 且 `mfe_r < 1.5`** 觸發 **`15D_STAGNATION_REVIEW`**；滿 `20` 日檢視提醒；**嚴禁溝淡任何虧損倉位**。

---

## 四、QM Momentum Screener (`v2.4.2`) 五軌框架、VCP 壓縮引擎與 Shadow 消融護欄

### 1. 基礎門檻、Clean ADR20 與事件記憶護欄 (`event_memory.py`)

* **基礎流動性門檻**：全美普通股 `type=CS` / `ADRC`，`Price >= $10.0`、`DollarVol_20D >= $10M`（實戰主動掛 `BUY_STOP` 優先要求 **`>= $20M`**）、`ADR_PCT >= 3.5%`。
* **Clean ADR20（剔除二進制跳空污染）**：計 20D ADR 時遮罩 `|Gap| >= 8%` 或 `|Daily_Ret| >= 15%` 異常日（後備 85th Winsorized），避免因單日巨震扭曲止損寬度比例；若 **`Clean_ADR > 10%`** 標記 `High_Vol_Watch`，最高限 **`Tier B`**。
* **點火日防污染（BUG-03 修正）**：若當日 `RelVol >= 1.5` 且 `Daily_Ret >= 2%`，`Vol_Dryup` 與 `VCP_Ratio` 改用突破前 `df.iloc[:-1]` 計算。
* **事件記憶一票否決（Event Memory Veto）**：
  * **`Failed_EP` 否決**：近 60 日出現 `>=9%` 或 `>=7%` gap EP 後收穿 `EP_Day_Low * 0.99` 者，強制封鎖 `QM_Launchpad`、`Delayed_EP` 與 `Martin_Luk_Pullback`，直至重新站上 EP 收市價＋Open-AVWAP 並整固滿 `10` 個交易日。
  * **生科二進制事件限制 (`Binary_Event_Flag`)**：屬生科／製藥且近 60 日現 `>= 40%` 巨震者，**最高限 `Tier B` ＋ 強制風險減半 (`Recommended_Risk_Mult = 0.5x`)**（如 `KOD`）。
  * **Open-Anchored AVWAP**：起錨點第一日用 **開市價 (`Open`)**，其後逐日以 `OHLC4 × Volume` 累加。
* **絕對止損硬上限與反延伸隔離線**：
  * **`Tier S/A` 止損上限 `<= 6.0%`**（超 `6%` 強制降級 `Tier B`）；**全局硬上限 `<= 8.0%`**（非首日 EP 超過 `8%` 即標記延伸並隔離至 `Extended_Wait_Pullback` `Tier C`）。
  * 短線貼線尺：$\text{Ext\_EMA10\_ADR} \le 1.0$；中線延伸：$\text{Ext\_EMA20\_ATR} \le 1.5$（`QM_Launchpad` / `Martin_Luk` $\le 2.5$）；高空警戒尺：$\text{Ext\_SMA50\_ATR} \le 5.5$（`Delayed_EP` / `ML_EP_AVWAP_Retest` $\le 6.5$）；Day-1 EP 條件豁免同 `v2.3.1`。

### 2. 五大選股主軌道（Master Tracks `v2.4.2`）

| 軌道代號 | 策略原型與捕捉定位 | 核心量化條件 |
| :--- | :--- | :--- |
| **`Weinstein_Early_S2`** | 真週線 `W-FRI` Stage 1 → 2A / 2B (`weekly_stage.py`) | 獨立 `W-FRI` 週線 Resample（Mon–Thu 兼顧盤中進度週量）：`Close > SMA30W` (`+0..20%`)、`30W 斜率 >= 0`、`Close >= 10W SMA * 0.99`、`Daily_SMA50_OK`、`Mansfield RS > 0`（或負轉正），過去 10 週內由平坦 8 週 Stage 1 底基 (`span <= 30%`, `>=6/8` 週貼 30W) 放量突破（`>=1.5x/2.0x` 4W 均量）；**2B 回踩以 2 日反轉高位作 `Tactical_Pivot`，Starter 風險 `0.5x`** |
| **`QM_Launchpad`** | Qullamaggie 嚴格平頂貼線旗形／VCP 收縮 (`Phase A` + V6.3 `vcp_coil_launchpad`) | **經典路徑 (`qm_classic_ok`)**：Stage 2、無 `Failed_EP`、無 `High_Vol_Watch`、`RS3M >= 85`、`Ret_1M >= 20%` 或 `Ret_3M >= 30%`、`EMA10 > EMA20 > SMA50`、`Days_Since_Pole >= 3`、`Rng5 <= 0.78 ADR`、`Flag_Slope ∈ [-0.22, +0.08] ADR/d`、`Slope10 <= 0.10`（弧形底具 `Higher_Lows_5v5` 且收縮 `<= 0.80` 放寬至 `<= 0.24`）、`Flat_Top_Span <= 0.65 ADR`、禁「拗向上階梯通道」(`New_10D_Highs_15D >= 5` 一律撥去 `Trend_Surf`)、`Stop <= 8%` 兼 `<= 1.35 ADR`；**平行入口 (`vcp_coil_launchpad`)**：詳見下節 |
| **`Martin_Luk_Pullback`** | 第 5 主軌：強勢龍頭回踩共振 (`martin_luk.py`) | 1) **`ML_Pullback_Reclaim` / `ML_Pullback_Zone_Watch`**：3–7 日回踩入 `>=2–3` 重支撐（9/21/50 EMA、Breakout Open-AVWAP、Prior Pivot），出現 V 型日內收復 (`DCR >= 0.50`, `Dist_LoD <= 3%`)<br>2) **`ML_Inside_Base_Breakout`**： rising 9/21 EMA 上極窄母子線（`<= 0.50 ADR`, 止損 `<= 5%`）<br>3) **`ML_EP_AVWAP_Retest`**：EP 後第 2–6 日回測兼收復 `EP Open-AVWAP`；止損 `<= min(5%, 0.55 ADR)`，主力採用 **`RECLAIM_ZONE`** 收盤企穩掛單 |
| **`Stockbee_Quiet_EP`** | Young TI65 靜默蓄勢 / 冷門首日 EP | **Quiet Coil**：`TI65 >= 1.05`、`RS >= 70`、`Ret_5D ∈ [-4%, +3%]`、`Consec_Up < 3`、`>= 3/5` 靜音日、`Vol_5v20 <= 0.85`<br>**Neglect EP**：`Daily_Ret >= 8%`、`RelVol >= 2.5`、`DCR >= 0.60`、`Pre_EP_Ret_3M ∈ [-30%, +20%]` |
| **`Delayed_EP` (DRE)** | 催化劑後 Day 2–15 錨定旗形 (`Phase B`) | 拒絕 `Failed_EP`；要求 EP 當日波幅 `<= 2.5 × Pre_EP_ADR`（過濾首日亂震）；其後守穩 `EP_Day_Low * 0.99`（守 `EP_Midpoint` 及 `EP_AVWAP` / `EP_Open_AVWAP` 加分）、回調 `<= 10%`；止損 `<= 1.25 ADR` 且 `<= 8%` |

### 3. V6.3 (`v2.4.1`) Tightening / VCP 壓縮引擎與 `v2.4.2` Shadow-Only 消融框架

* **三大 `QM_Launchpad` 幾何 Bug 修復**：
  1. **`Flat-Top` 止損膨脹修復（`BOX`/`KNSA`）**：僅當 `flat_top_high <= Close * (1 + 0.012 * ADR)`（現價上方 `1.2× ADR` 內）才錨定平頂突破位，杜絕遠端高台拉闊 `Stop_5D_Pct`。
  2. **`Flat-Top` 尾段微穿崩潰修復（`AVPT` `99.0` Bug）**：最後 `3` 支 K 線若只輕微上破前高 `<= 3%`，不重設 `t_pole_pos` 至最尾，防止 `flag_slope_adr` 跌落 `99.0` 誤殺平頂旗形。
  3. **高位緊密平台與弧形底（`ZS`）**：新增 `is_tight_shelf`（`Tight_3D <= 0.55 ADR` 且 `|Ext_EMA10_ADR| <= 0.85`）免強制觸碰 `EMA10`（延伸上限放寬至 `0.85 ADR`）；具 `Higher_Lows_5v5` 且 `min(VCP_Ratio, VCP_5v5) <= 0.80` 時 `Slope10_ADR` 上限由 `0.10` 放寬至 `0.24`。
* **連續 `VCP_Score (0–100)`、`Tight_Pattern` 與平行入口 `vcp_coil_launchpad`**：
  * **`VCP_Score (0–100)`**：波幅收縮（`0–40`）＋ 縮量與靜音日（`0–35`）＋ 貼頂與均線多頭結構（`0–25`）。
  * **`Tight_Pattern` 明確分類**：`High_Tight_Shelf`、`Flat_Top_Pivot`、`VCP_Coil`（僅在 `Close > EMA20 > SMA50` 條件下標記）。
  * **`vcp_coil_launchpad` 平行入口**：`Stage 2`、無 `Failed_EP` / `High_Vol_Watch` / `MERGER_PIN_RISK`、`RS3M >= 82`、`EMA10 > EMA20 > SMA50`、`Dist_EMA10 >= -2.0%`、`Ext_EMA10_ADR <= 0.85`、`VCP_Score >= 74`、`Stop <= 8.0%` 且 `<= 1.40 ADR`。
* **`v2.4.2` 新增（經 120D 70/30 OOS 驗證已啟用 `M1 + M3`）**：
  * **`CONFIG["ALPHA_FLAGS"]` 現行設定（`2026-12-25 HKT` 批核，遵守每次 `<= 2` 條鐵律）**：依 `feat/v242-alpha-ablation` 120 日單遍 7 變體 70/30 IS/OOS 消融（Run `51722544262` / `ablation_oos_v242.md`）結果，已正式啟用 **`STOP_ARCH_V242: "on"`**（M1 緊密 2D/3D 止損錨點＋`<=4.5%/5.0%` 上限）及 **`ML_FILTER_V242: "on"`**（M3 Martin Luk 縮量／Inside-Base／EP-AVWAP 分流過濾；組合 `M4_M1_M3` 通過 G1/G2/G3，OOS 期望值 `-0.344R → -0.180R`、`MFE/MAE` `0.943 → 1.008`、均止損 `3.25% → 2.70%`）；**`LEADER_POOL_V242` 未過 G1，維持 `"shadow"`**。
  * **Display-only 排名**：`Actionable_Rank` / `Focus_Status`（每個 `Sub_Industry` Top 1 焦點，配額按 GATE-08 裁決動態調節，絕不移除 `paper_ledger.csv` 訊號）。
  * **工程修正**：`fetch_earnings_map` 平行 `yfinance` 後備（`ThreadPoolExecutor(max_workers=8)`）、修正 `bars_df` `NameError` 並獨立輸出 `universe_screener.json`、`schema_version: 2.4.2-v64-martin-weinstein`、`upload_to_gdrive_webhook(..., mime_type=None)` 支援 `.md/.json/.txt/.xlsx`。

### 4. 七大強制風控護欄與評分體系

1. **財報黑窗 (`Earnings Guard`)**：`Days_To_Earnings <= 5` 禁開新倉；`<= 7–10` 日或 `EarningsCal_Unverified` 標警。
2. **併購鎖價過濾 (`MERGER_PIN_RISK`)**：`Base_Days >= 4`、`5D Span <= 1.15%` 且 `VCP_Ratio <= 0.18` 隔離。
3. **主題防紮堆 (`Clump_Flag`)**：每主題 `Tier S/A` 上限 `4` 隻；實戰每板塊僅揀最強 `1–2` 隻。
4. **末段高潮警示 (`LATE_STAGE_EXT`)**：`Dist_SMA200 > 60%` 或 `Ext_SMA50_ATR > 4.0` → 限 Tier B ＋ 風險 `0.5x`。
5. **生科二進制／高波幅降級**：`Binary_Event_Flag`（`0.5x` 風險＋限 Tier B）與 `High_Vol_Watch`（Clean ADR > 10% 限 Tier B）。
6. **階梯通道標記 (`Trend_Surf`)**：連續創新高之上升通道（`TRUP/APPN/BIP/GDYN`）標為 `Trend_Surf`，不追高、等回踩。
7. **評分與體制脫鉤**：`Score (0–100)` 純計技術質素；`Tier S` 除 `>= 88`、未延伸、`Leading_Theme` 外，更須 **`Stop_5D_Pct <= 6.0%`**、無 Binary/高波/晚段警告（Martin Luk 緊止損 `RS>=85 & Stop<=5% & Stop_ADR<=0.65` 可登 `Tier S`）。

---

## 五、AI Paper Trading Lab (`v3.6`) 雙帳本、`GATE-08 V2.7_OPTION_A` 三層漏斗與 Sprint B 模組

### 1. 雙帳本定位釐清（嚴禁混淆）

| 帳本檔案 | 所屬腳本 | 定位與結算邏輯 |
| :--- | :--- | :--- |
| **`data/paper_ledger.csv`**<br>*(別名：`Signal_Benchmark_Ledger`)* | `qm_momentum_screener_v2.4.py` | **純量化訊號基準帳本**：支援 `BUY_STOP` 與 **`RECLAIM_ZONE`**，追蹤全市場 Tier S/A 訊號之 `-1R / +2R / 20D` 表現；亦為 **`BREAKOUT·3`（`GATE-08 V2.7_OPTION_A` 主引擎：近 `3..18` 交易日成熟突破兌現率）** 及 **B2 五軌冷熱配額器（近 20 筆滾動期望值）** 之唯一權威數據源 |
| **`data/ledger/trade_ledger.csv`**<br>*(Drive：`Paper_Ledger_LATEST.csv` / 別名：`Paper_Portfolio_Ledger`)* | `paper_lab_engine.py` (`v3.6`) | **AI 獨立審核實戰模擬倉（`$100,000`）**：維持固定 **49 欄**（`MaxChase` 存於 `notes`），支援算法 US 半日市 `is_us_half_day_date()`、**Principal Heat 主閘 vs Profit-at-Risk**、`FREE ROLL` 標籤、Fast BE、統一 `Max_Chase` / `EXPIRED_NO_CHASE`、`15D_STAGNATION_REVIEW`、**B3**（`A` / `B` / `C` / 新增 **`C_Plus_FastBE_9EMA`** 影子組）、**B4** 單一主題 `<= 0.80%` 與 `GAP STRESS`、日記與 `ai_context_latest.json` 同源對齊 |
| **`futu-trading-journal`** | `journal/ai_hook.py` (`RuleOnlyReviewer`) | **富途實盤 FIFO 紀律審計**：自動標記五類違規代碼，並直接連結 **`08_Trader_Coach_Lab.ipynb`（Colab 個人交易教練室）** 作週末痛點診斷 |

* **三層單向風控決策漏斗（`decision_funnel_v59` / `GATE-08 V2.7_OPTION_A` / `v3.6` 校準）**：
  * **Layer 1（`GATE-08 V2.7_OPTION_A` 最高否決權）**：
    * **`BREADTH·2`**：維持 252D 淨新高門檻（`<-4.0%` `RED_LOCK`；`-4.0% ~ -2.0%` 僅新低收斂 **AND** `UP4 > DN4` 亮 `CONDITIONAL`；重開 `-2.0% ~ -1.0%` 且 `>SMA20 < 35%` 亮 `RESOLVING`）。
    * **`MOMENTUM·1`**：維持 756D `P_3Y <= 5` 鎖紅閘 / `>= 12` 解封 ＋ `Mom_Spread_5D <= -3.5%` 琥珀補跌 `AMBER_CATCHDOWN`。
    * **`BREAKOUT·3`（`OPTION_A_V27`）**：對 `data/paper_ledger.csv` 近 **`3..18` 交易日成熟**之已觸發 Tier S/A 訊號逐日因果檢驗（觸及 `Hard_Stop_Price` 或收市 `< -0.5R` 計為失敗）；樣本 **`>= 12`** 時，**連續 `2` 日失敗率 `>= 60.0%`** 鎖定 `RED_LOCK`（單日 `>= 60.0%` 亮 `AMBER_WARN`），須回落至 **`< 45.0%`** 始解封；樣本 `< 12` 亮暗灰 `STANDBY`。
    * **頂層裁決**：`G1` 或 `G2` `RED_LOCK`、或 `G1+G3` / `G2+G3` 雙鎖 → **`HARD_LOCK`**（`0.00%`）；單獨 `G3` `RED_LOCK` → **`PORTFOLIO_BRAKE`**；`G1` `CONDITIONAL`/`RESOLVING` → **`CONDITIONAL`**；`G2` `AMBER_CATCHDOWN` → **`RESTRICTED`**（以上三者禁 `BUY_STOP`，僅容許回踩 `RECLAIM_ZONE` / EP）；全綠 → **`OPEN`**。
  * **Layer 2 & 3（`v3.6` 1R 單筆風險檔與 Principal Heat 主閘）**：**`OPEN` 預設 `0.45%` / `BRAKE_FLOOR_030`（`PORTFOLIO_BRAKE` / `CONDITIONAL` / `RESTRICTED`）直接鎖定 `0.30%`（不再二次雙重減半） / `HARD_LOCK` `0.00%`**；真虧損門檻 `< -0.05R`（勝 `> 0.05R`）。開放風險主閘改以 **Principal Heat（本金開放風險，排除已推進保本 `FREE ROLL` 之零本金風險倉位）** 判定，並並列展示 **Profit-at-Risk（浮盈敞口）** 供監控。
* **B1 尾市 `RECLAIM_ZONE` 確認雷達（`15:40 ET`）**：`paper_lab_engine.py --phase reclaim_radar` 及 Cloudflare Worker `scheduled()` 雙支援，確認觸區、`>VWAP`、`DCR >= 0.50`、`Dist_LoD <= 3.5%` 後自動推播 Telegram。
* **B2 五軌冷熱動態配額器（`track_allocator_v59`）**：期望值 `>= +0.25R` → `🔥 HOT TRACK`；樣本 `>= 10` 且 `<= -0.25R` → `❄️ COLD TRACK`。
* **Excel 完整分頁結構**：Screener `v2.4.2` 輸出 **13 個分頁**；Paper Lab `v3.6` 補入 **5 個分頁**，合共 **18 個分頁**存為 `QM_Screener_LATEST.xlsx`。
* **雲端同步備援規則**：若早上 `08:21 HKT` 前雲端記憶包尚未更新至最新美股收市日，AI 審核時須以 Google Finance 核實持倉／候選股收市價，並以 `Stockbee Market Monitor 2026` 補齊寬度數據。

### 2. 每日戰報 PDF (`QM_Daily_Report_YYYYMMDD.pdf`) 與 Pro K 線圖規範

* **必備 8 大章節**：(1) 一句總結（含 `leader_lists` 伸縮與剎車狀態） → (2) 模擬倉總覽、上日掛單／`EXPIRED_NO_CHASE` 結算與持倉表 → (3) 所有現有持倉及今日新單 **70 日 Pro K 線圖** → (4) 市場寬度、體制與板塊資金流向 → (5) 今日新增掛單（分列 `BUY_STOP` 與 `RECLAIM_ZONE`、風險倍數 `1.0x/0.5x`） → (6) `WATCH / SKIP` 獨立審核原因（含違規代碼複盤） → (7) 未來一週宏觀日曆 → (8) **Shadow Exit A / B / C / C_Plus 累計表現對比**。
* **Pro K 線圖視覺標準**：最近 70 日陰陽燭 ＋ 右上角 26 週 `10W/30W` 週線縮圖 ＋ `EMA10/20`, `SMA50/200`, `EP_Open_AVWAP`, `Entry/Zone/Stop/2R`；副圖為 `$M DollarVol` 及 `RS Line`；**嚴禁繪製 MACD / RSI / Stochastics**。

---

## 六、Tactical War Room `V6.4.1` 網站前端設計與互動規範

* **語言與品牌主題**：香港繁體中文（粵語實戰白話提示）；暗橄欖黑金 HUD 戰損風（`#070C09` / `#0C1510` / `#243B2E` / `#C9A24D` / `#FF2A5F`）；統一原創品牌 **`08 TACTICAL UNIT`**。
* **版權、私隱與合規紅線**：**嚴禁出現任何動漫作品、組織或角色商標名稱**；禁用原生 `alert()`；**朋友共用網站網址，個人持倉、淨值及交割單體檢 100% 存於本機瀏覽器記憶體／`localStorage`（零雲端上傳），預設開啟 `👁️ 銀碼遮罩：ON`（顯示 `***`）**；WhatsApp 分享卡、`data/grok_battle_feed.json` 及 Drive `.md` 只含純客觀價位（零個人銀碼／股數）；手機輸入框強制 `16px`、適配 `320px–360px`；Pine Script v5 零縮排。
* **V6.4 / V6.4.1 新增核心模組（完整保留 V6.0–V6.3.1 功能）**：
  * **Tab 05 `實戰作戰台` (`#view-combat`)**：頂欄桌面 `sm:grid-cols-5`、手機底欄 `grid-cols-5`、支援雙艙分割模式 `#main-content.cockpit-split #view-combat`。內含：
    * ⓪ **`📡 今日四段自動戰報板`**：直接讀取 `data/grok_battle_feed.json`，設 4 個分頁（`🌅 收市精選焦點`、`🛡️ 22:00 盤前安檢`、`⚡ 22:45 開市突破`、`🌙 03:40 尾市回踩`），支援一鍵開 K 線圖、一鍵 `+ 落單台` 及輸出純客觀 WhatsApp 卡；
    * ① **Real Book**（`localStorage` 實盤持倉、達 `+1.5R` 自動提示推保本、一鍵切換 `FREE ROLL`）＋ **U-J 每月 R 熱力圖**；
    * ② **22:00 Staging Desk**（`富途牛牛 ⇄ IBKR`、純客觀 WhatsApp 卡片、一鍵轉入 Real Book）；
    * ③ **22:30 EP / 15m ORB 雷達**（Web Notification + WebAudio 提示音 + 30 秒自動輪詢）；
    * ④ **`🩺 富途／IB 交割單一鍵體檢艙`**：100% 瀏覽器本機解析 `Trading_Journal_*.xlsx`、富途牛牛原始成交紀錄（自動買賣配對）、IBKR Trades CSV 或本機已平倉紀錄；自動對照 `gates_history_2y.json` 大市燈號與 V6.4 新規矩重播（`0.45%` / `0.30%` / 紅燈停手 / 止損封頂），輸出白話「今個月只改一件事」焦點卡、冤家股清單，並支援 **一鍵同步去網站「錯誤鏡」(`localStorage["v60_mistake_mirror_v1"]`)**。
  * **十大 UI/UX 強化 (`U-A` 至 `U-J`)**：**U-A** `#btn-any-xray`（`Shift+Enter`）技術 X-Ray 抽屜（優先打 Worker `?mode=xray`，失敗自動退回本機快照）；**U-B** 頂欄 `#v64-freshness-pill` 數據新鮮度膠囊；**U-C/D/E** `#v64-focus-strip`（焦點股 / `NEW` / `DROPPED` / 財報）；**U-F** 手機端黏底捷徑列；**U-G** `manifest.json` PWA；**U-H** `?v=<_V64_CACHE_VER>` 防快取版本戳；**U-I** `⌘K / Ctrl+K` 指令面板（`#v64-cmdk-modal`）；**U-J** 每月 R 熱力圖。
  * **Tab 03 & Tab 04 聯動**：Tab 03 新增 **`TIGHT_QM_ML`** 與 **`DYN_LEADER`** 預設按鈕；Tab 04 顯示雙口徑 **`本金開放風險 (主閘)` vs `浮盈敞口 (Profit-at-Risk)`**、持倉卡 `🛡️ FREE ROLL` 徽章、`0.30%` 底線說明、統一 `Max_Chase` 與 `fcalc-risk` 預設 `0.45%`。
  * **Cloudflare Worker (`cloudflare_worker.js`)**：支援 `?mode=reclaim_radar`、`?mode=premarket_guard`、`?mode=xray` 及 `scheduled()` ET 時鐘分發器（`09:00` / `09:45` / `15:40` 或半日 `12:40 ET` `reclaim_close` / `16:36` 或半日 `13:36 ET`，經 `env.GH_DISPATCH_TOKEN` 觸發 GitHub Actions）。
  * **V6.4.2 香港繁體強制鎖 ＋ 同業板塊探索器 (`#v642-peer-modal`)**：
    * **三層純正香港繁體中文鎖**：`update_report.py` 與 `build_universal_wiki.py` 透過 hardened Prompt ＋ 後台 `OpenCC('s2hk')`（加 `戶` 及港式股市用語修正：`細價股`、`大市`、`市場寬度`、`重磅股`、`沽壓`）＋ 前端 `window.v642ForceHkTrad` 安全網，徹底杜絕紅隊挑戰、大市簡報及廣東話百科出現簡體字；`copyRedTeamPrompt` 亦已加入「100% 香港繁體＋嚴禁簡體字」鐵律。
    * **可點擊板塊／行業標籤與同業強弱榜**：全面復用既有 `data/universe_screener.json`（`2,454` 隻活躍股）與 `data/industry_sector_map.json`（`5,621` 隻美股），補齊 `11` 大板塊＋`59` 個行業中文映射。點擊 K 線圖標題、Profile 卡、觀察清單、X-Ray 抽屜或 Tab 03 篩股表嘅板塊／行業標籤，即彈出 `#v642-peer-modal`（手機底拉抽屜／桌面置中視窗），支援 RS/升跌/VCP/成交額排序、活躍池↔全市場 `5,621` 池切換及一鍵跳轉個股 K 線圖。
  * **V6.5 第一批升級（實戰離場驗證＋鎖倉影子單＋準時排程＋自動安全網）**：
    * **#1 管倉賣法實驗室 (`backtest_exit_rules_v65.py` → `data/exit_lab_summary.json`)**：零未來函數 70/30 樣本內外 OOS 實測 `1,224` 單（源自 `3,083` 候選訊號 / `844` 交易日）。結果證明舊版 A（`2R 減半 + 10EMA`）OOS 有 `50.5%` 曾賺 `≥1R` 嘅單嘔突（OOS `+27.5R`）；**方案 `D`（常態 `9/21EMA` 收市止損 ＋ 拋物線 `One-Bar / Two-Bar Low` 貼身止損）**喺 IS（`+86.9R`）與 OOS（`+64.0R`）雙雙奪冠，全期 **`+150.8R`**。按「最多只改 1 條規則」鐵律，已將 `paper_lab_engine.py` 預設離場升級為 **Profile `D`**（保留 Launchpad 為 `B`，`trade_ledger.csv` 維持 **49 欄**不變），Tab 04 亦同步顯示 4 張影子離場卡＋完整 OOS 成績表。
    * **#2 鎖倉期 `$0` 影子觀察簿 (`lockout_shadow_book`)**：從 `data/paper_ledger.csv` 每日抽取防守／鎖倉期前 3 隻訊號獨立計分，於 Tab 04 顯示累計影子 R、避開虧損 R、今日 `$0` 影子掛單及最近 12 單觸發結果，鎖倉期間數據照樣累積。
    * **#3 Cloudflare Worker 準時觸發排程 (`wrangler.toml` + `deploy_worker.yml`)**：已補齊 4 條冬夏令兼容 UTC cron（涵蓋 `09:00`、`09:45`、`15:40` 及 `16:36 ET` / 半日市），加上 `scheduled()` `else` 防誤觸鎖與 `deploy_worker.yml`（待安全保存 `CLOUDFLARE_API_TOKEN` 及 `GH_DISPATCH_TOKEN` 後即自動部署）。
    * **#9 自動化無頭瀏覽器安全網 (`tests/war_room_smoke_test.py` + `smoke_guard.yml`)**：每次 `daily_update.yml` 推送前及 PR／Push 改動網站或數據時，自動檢查內嵌 JS／Worker 語法、JSON 結構、合規紅線、香港繁體鎖，並以 headless Chrome 實測 Desktop `1440×900` Tab 01–05 與 Mobile `360×800` 零橫向爆框、`0` JS 錯誤。

---

## 七、16 圖實戰報告 (`V2.2`)、盤前盤後速報與週度 COT v2 規範

### 1. 16 圖報告選股池、30 子行業與週度 COT v2 專屬規則

* **Part 6 固定 30 子行業池**：讀取 `master_templates/subsector_universe_30.json`，**嚴格一列一隻 ETF**，統一欄位 `[ETF | 收市價 | 1D% | RVOL | REL5% | REL20% | REL60% | ΔREL | vs 21/50 EMA]`，按綜合動能列出 **Top 10** 與 **Bottom 5**；極端波動小型主題 ETF（如 `DRAM`）僅作文字備註，嚴禁混入常規排行榜或拉歪圖表比例。
* **`⚡早期轉強雷達` 四重門檻**：同時滿足 `REL60 ∈ [-5%, +8%]`、`REL5 >= +1.5%`、`(0 <= 距21EMA < 2% 或 🔥RS破20日高)` 及 `RVOL >= 1.15x`。
* **Part 9 & Part 10 雙軌個股去重**：Part 9 追蹤現有 Stage 2 核心持倉（如 `WMT, COST, PG, DLTR`）；Part 10 從領先或早期轉強子行業 `leaders` 自動篩選「企穩 `21 EMA` 且 `RVOL >= 1.1x`」之前 4 隻個股（**強制剔除 Part 9 已出現標的**），附買入區與止損位。
* **週度 COT v2（29 大核心期貨，區別於網站簡化版）**：嚴格使用 CFTC 官方 **`fut_fin_txt`（TFF 金融：Asset Manager vs Leveraged Funds）** 與 **`fut_disagg_txt`（Disaggregated 商品：Producer vs Managed Money）**，**嚴禁混用舊式 Legacy 口徑**；計算 `SM Net % of OI`、`W/W`、`3W Trend`、速度狀態（`ACCEL / DECEL / REVERSAL / STABLE`）及 **26W / 52W / 156W 三重百分位**（三項同步 `>= 80%` 或 `<= 20%` 標記為**「三重極端」**）。

### 2. 時段標籤、反幻覺三層校驗與 PDF／Sankey 排版鐵律

1. **強制時段標籤**：正規美東 16:00 收市實績標註 **`[POST-MARKET 收市實績]`**；盤後與期指即時標註 **`[AFTER-HOURS / FUTURES 盤後與期指即時]`**；盤前速報標註 **`[PRE-MARKET 盤前即時]`**。若盤前／盤後期指或重磅股（如 `SOXX`）較收市出現 `>= ±0.5%` 異動或方向分歧，**必須於首頁頂部專欄一句話點出最新催化劑或回吐原因**。
2. **時間、聯儲局與數據一致性校驗**：
   * 嚴格鎖定當前年份（**`2026`**），核實官方 FOMC 日曆與緘默期、現任聯儲局主席（**Kevin Warsh**，2026 年 5 月履新）及最新聯邦基金目標利率區間（如 `3.75%–4.00%`）。
   * 封面 KPI 卡與內文 Stockbee 表之 S&P 500 收市點數必須 100% 統一；`18:30 ET` 前官方未更新之 Stockbee 數字須以 Massive 全市場數據計算並標註 **`[初值]`**，次日自動覆蓋為官方終值；COT 圖表強制標註 `as of YYYY-MM-DD`（逾 7 日須主動提示）；VM 腳本外網請求統一帶 `Google-Agent` User-Agent，並輸出 `daily_verified_truth_YYYYMMDD.json` 與 `v22_standardized_YYYYMMDD.json`。
3. **PDF 與 Sankey 視覺排版鎖死**：
   * **16 圖實戰報告**：**嚴格鎖定 11 頁平衡印刷版**（圖 6 左 17 ETF 全景 RRG ＋ 右 6 大領先 ETF `2×3` 獨立 5 日軌跡格）；價格與均線格強制 `white-space: nowrap;` 防千元股斷行；編譯後必抽檢渲染第 1、6、9、10 頁 PNG。
   * **Mobile-First 速報 PDF 與 Sankey 圖**：單欄排版、邊距 `10–12mm`、正文 `>= 11pt`（行距 `15–16pt`）、表格 `<= 4` 欄（字級 `>= 9.5pt`）；字體使用 `/working_dir/MergedSans.ttf` 及 `MergedSans-Bold.ttf`；HTML 轉義 `&amp;`，禁用 `¥`（改用 `RMB`）、`①②③`、`±`、`–`；Sankey 採用北歐板岩薄荷綠主題 (`#0B1F24`)、`Noto Sans CJK JP`、`text.parse_math = False`、雙虛線對比（YoY 藍虛線 `--` `#38BDF8`、QoQ 金點線 `:` `#FBBF24`）、右側節點框寬 `>= 23–29` 防裁切（每日上限 4 張並預留軌道 B 名額）。

### 3. 雙語播音稿、Gmail 分眾草稿與檔案交付偏好

* **三分鐘雙語播音稿**：同步產出粵語版（`..._Podcast_Script.txt`，`650–850` 中文字）及英文版（`..._Podcast_Script_EN.txt`，`450–550` 英文單字）；**零 Markdown、零表格、零括號代號或生硬縮寫**；強制使用 **`encoding="utf-8-sig"`（UTF-8 BOM）** 及 `mimeType: "text/plain; charset=utf-8"`。
* **Gmail 雙語分眾草稿（原生 `file://` 附件）**：
  1. **`logg@mansteel-hk.com`**：香港繁體中文摘要 ＋ PDF ＋ 粵語播音稿 `.txt`
  2. **`bentrade9527@gmail.com`**：英文摘要 ＋ PDF ＋ 英文播音稿 `.txt`
  * **強制置頂連結**：每封電郵正文最上方必須附互動戰情室直達連結 `https://logg1314.github.io/us-momentum-daily/`。
* **Drive 報告歸檔與對話交付**：共用研究報告資料夾（`US_Stock_Momentum_Reports_Shared/`）根目錄只上傳 PDF、`.txt` 播音稿及 `.xlsx` 最終成品，不混入 `.md`；每日報告之 `.md` 文字檔一律另存至獨立子資料夾 `Trading_總庫/03_每日報告文字檔_Daily_Reports_MD/`（ID：`1S2_pzRrOWrf7erbhmZyisRySW4WIv69R`），按日期 `YYYYMMDD` 建新檔、永不覆寫歷史戰報，方便其他 Gemini 對話直接讀取；對話回覆保持精簡廣東話實戰風格（頂部附檔案標籤與連結 ＋ 3 點核心市況 ＋ 焦點標的實戰表；大改動交付完整檔案，小改動給精簡補丁，不貼長篇刷屏代碼）。
* **戰報點名自動覆盤連動**：每日與 16 圖動能報告點名股由戰情室 `data/report_calls_ledger.json`（「報告點名成績表」）自動索引追蹤 `T+5 / T+10 / T+20 vs SPY` 勝率與超額回報，供客觀檢討。

---

## 八、Antigravity / GitHub 聯動開發與部署工作流

1. **跨模組聯動檢查（單一母本 SSOT）**：
   * 選股、三合一盤中作戰與結算端：`logg1314/qm-screener-auto`（`qm_momentum_screener_v2.4.py` `v2.4.2`、`market_structure.py`、`event_memory.py`、`weekly_stage.py`、`martin_luk.py`、`paper_lab_engine.py` `v3.6`、`combat_session_scan.py`、`replay_backtest_v24.py`、`backtest_gate3_alternatives.py`、`sync_docs_ssot.py`、`daily_qm_screener.yml`、`intraday_combat_sessions.yml`）
   * 戰情室數據端：`logg1314/us-momentum-daily`（`update_report.py`、`build_universal_wiki.py`、`daily_update.yml`、`wiki_turbo_backfill.yml` 每日 `12:20 HKT` 離峰自動補齊全美股廣東話簡介、`data/grok_battle_feed.json`、`data/universe_screener.json`、`data/ticker_wiki_zh.json`、`data/industry_sector_map.json`、`data/report_calls_ledger.json`、`data/gate3_backtest_summary.json`、`data/ticker_cards.json`、`data/signal_ledger.json`、`assets/bgm/playlist.json`）
   * 戰情室前端：`logg1314/us-momentum-daily/index.html`、`manifest.json`（Tab 03 自選 Screener 支援廣東話業務關鍵字搜尋＋`📖 粵語簡介`覆蓋率＋滑鼠提示；修改 JS 後須通過 Node `vm.Script` 語法校驗且 0 `alert()` / 0 版權字眼）
   * 即時代理與 ET 分發：`cloudflare_worker.js`（選配：設 `env.GH_DISPATCH_TOKEN` 即可啟用美東準時排程分發）
   * 傻瓜一鍵版 Colab 研究室（`"cellView": "form"`，全隱藏程式碼）：`notebooks/08_Trader_Coach_Lab.ipynb`（Drive ID：`15d5K0BZApIjo_ZluIzx5Pb6OwWPsoPE_`，含週末真大牛股 vs 假突破盲測 K 線圖卡 PDF 生成器）與 `notebooks/09_Ticker_Cantonese_Wiki_Builder.ipynb`（Drive ID：`1bTdvktxACetW38vBX3AdWWYJ0A7BfUXc`，已升級 6x 平行批次後備版）
2. **文件與 Colab 單一真相自動同步**：只修改母本 `qm-screener-auto/SYSTEM_BRAIN.md`，完成後執行 `python3 sync_docs_ssot.py --sync-drive` 自動同步 `us-momentum-daily` 與 Google Drive（保留原 File ID；三份子說明書由正則單一替換 SSOT V6.4.1 提示橫額，並同步原位更新雲端 Colab `08` 與 `09`）。
3. **雙對話線協作**：系統開發線負責引擎、Actions、前端 UI 與 `SYSTEM_BRAIN.md` 維護；實盤覆盤可直接用網站 Tab 05 `🩺 富途／IB 交割單一鍵體檢艙` 或週末用 Colab `08_Trader_Coach_Lab.ipynb`，避免情緒化改參數。
4. **V6.0–V6.4.1 戰情升級與系統改動鐵律（審計員準則）**：
   * **Part ③ 重製 & Theme Atlas**：41 個三層主題（種子股 ∪ `summary_kw` ∪ 63 日相關性 ≥ `0.30` 去雜訊）＋ `data/ticker_cards.json` 懶載入迷你陰陽燭卡 ＋ 5 點 `quad_trail` 順時針四象圖動畫與旁白 ＋ 白話指標 ＋ **生命週期時鐘**。
   * **五大實戰工具**：**系統成績表**（`data/signal_ledger.json`）、**錯誤鏡**（`localStorage`，支援由 Tab 05 交割單體檢艙一鍵同步）、**60 秒任務簡報**、**時光機回放**、以及**紅隊挑戰**（網站自動填數複製 Prompt，零 API Key）。
   * **系統改動鐵律**：每次週度／月度檢討**最多只准改 2 樣規則**，每項修改必須寫明預期代價（少幾多訊號、會漏食邊類行情），並通過前 70% / 後 30% 時間切分樣本外（OOS）測試先可上線。`v2.4.2` 經審核 `ablation_oos_v242.md` 後已啟用 `STOP_ARCH_V242` 與 `ML_FILTER_V242`（剛好 2 條），`LEADER_POOL_V242` 維持 `"shadow"`。
   * **標準化 Prompt 母本**：`Trading_總庫/` 下之 `Prompt_紅隊挑戰假設.md` 及 `Prompt_交易日誌審計員.md`（嚴禁用 AI 直接對原始 CSV 計數）。
