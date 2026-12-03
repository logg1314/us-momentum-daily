# Tactical War Room V5.0 (`us-momentum-daily`)

> **線上終端**：<https://logg1314.github.io/us-momentum-daily/>  
> **系統總說明書（Single Source of Truth）**：[`SYSTEM_BRAIN.md`](./SYSTEM_BRAIN.md)

## 目錄結構與核心檔案

```text
us-momentum-daily/
├── .github/workflows/
│   └── daily_update.yml              # 接收 qm-screener-auto 完成事件 (screener_completed) 或週二至六 06:55 HKT 後備排程
├── index.html                        # Tactical War Room V5.0 單檔前端（5Y Lightweight Charts、雙艙並排、2x2 戰術牆、粵語簡報）
├── update_report.py                  # 盤後數據同步引擎（5Y/1H K 線、純普通股寬度、26 期貨 COT + 10Y 季節性、Screener & Paper Lab 同步）
├── data/
│   ├── summary.json                  # 大盤五維狀態、市寬歷史、板塊輪動、核心池與 AI 廣東話定調
│   ├── futures.json                  # 26 大期貨報價、CFTC 3Y COT 分位數與 10 年季節性勝率
│   ├── screener.json                 # 同步自私有庫 qm-screener-auto 之四軌選股池與 48D 迷你燭圖
│   ├── paper_trade.json              # 同步自 Paper Lab v3.3 帳本與 Command Sheet 之持倉、掛單、MAE/MFE 與對照組
│   ├── ticker_meta.json              # 市值與一句廣東話業務簡介快取
│   └── candles/*.json                # 個股 / ETF / 期貨 5Y 日線與 1H K 線快取（含美東收市防污染鎖）
└── SYSTEM_BRAIN.md                   # 全域系統說明書（Single Source of Truth）
```