# Tactical War Room V6.3.1 (`us-momentum-daily`)

> **線上終端**：<https://logg1314.github.io/us-momentum-daily/>  
> **系統總說明書（Single Source of Truth）**：[`SYSTEM_BRAIN.md`](./SYSTEM_BRAIN.md)

## 目錄結構與核心檔案

```text
us-momentum-daily/
├── .github/workflows/
│   └── daily_update.yml              # V6.3：接收 screener_completed 或週二至六 06:47 / 08:52 HKT 雙後備排程（附 Backup Schedule Guard）
├── index.html                        # V6.3.1 單檔前端：Theme Atlas、GATE-08 V2.7 (BREAKOUT·3)、TradingView 風格自選 Screener、可調比例雙艙、不擋圖 HUD 頂欄、真全屏、BGM Deck
├── update_report.py                  # 盤後同步引擎：OpenRouter T2 多模型情報套件、90D 寬度×4% 脈衝、報告點名成績表、4 路徑 universe_screener 同步
├── cloudflare_worker.js              # massive-proxy 即時 K 線、Pace RVOL 與 15:40 ET RECLAIM_ZONE 尾市雷達
├── assets/
│   ├── bg_*.jpg                      # HUD 戰損風分頁背景與實戰圖解卡
│   └── bgm/playlist.json             # BGM Deck 預設音軌清單（搭配本機 IndexedDB 多軌 MP3 上傳）
├── data/
│   ├── summary.json                  # version 6.3：大盤五維狀態、90D 寬度、GATE-08 V2.7、Theme Atlas、T2 AI 綜述與每週備忘
│   ├── futures.json                  # 期貨報價、CFTC 3Y COT 分位數與 10 年季節性勝率
│   ├── screener.json                 # 同步自私有庫 qm-screener-auto 之五軌選股池與 VCP_Score / Tight_Pattern
│   ├── universe_screener.json        # 39 欄全市場流動美股底表（~3,638 股，驅動 Tab 03 自選 Screener）
│   ├── industry_sector_map.json      # 5,621 隻美股行業與板塊映射表
│   ├── paper_trade.json              # 同步自 Paper Lab v3.5 帳本與 Command Sheet 之持倉、掛單、Shadow A/B/C 與 B2–B4
│   ├── ticker_cards.json             # Theme Atlas 懶載入迷你陰陽燭卡數據
│   ├── signal_ledger.json            # 系統訊號成績表（T+5 / T+20 vs SPY）
│   ├── report_calls_ledger.json      # Drive 每日／動能報告點名股成績表（T+5 / T+10 / T+20 vs SPY）
│   ├── gate3_backtest_summary.json   # GATE-08 Gate 3 歷史回測對照摘要
│   ├── ticker_meta.json              # 市值與廣東話業務簡介快取
│   └── candles/*.json                # 個股 / ETF / 期貨 5Y 日線與 1H K 線快取（含美東收市防污染鎖）
├── FLOW_AND_NANO_PROMPTS.md          # 背景視覺與 Flow/視覺素材提示詞記錄
└── SYSTEM_BRAIN.md                   # 全域系統說明書（Single Source of Truth — V6.3.1）
```