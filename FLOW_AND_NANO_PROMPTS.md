# Google Flow & Nano Banana 素材提示詞清單（V6.2 戰損動態背景）

網站已經預設內置 **4 張高解像戰損動態背景**（`assets/bg_*.jpg`）＋ **30fps 實時 Canvas 戰火特效**（火星、防空曳光彈、雷達掃描、暴雨閃電隨當日 Regime 轉色）＋ **0.65 秒轉頁掃描過場**。

如果你想進一步將「背景動作感」推到極致，可以喺 **Google Flow** 用現有嘅 4 張關鍵幀生成 6 秒循環影片或轉場影片。

---

## 一、放置路徑與自動啟用方式

1. 將 Flow 匯出嘅 `.mp4` 轉成輕量 `.webm`（目標每條 `0.5 – 1.5 MB`，`1280×720`，24fps，無聲）：
   ```bash
   ffmpeg -i input.mp4 -c:v libvpx-vp9 -crf 36 -b:v 0 -an -vf scale=1280:720 assets/video/bg_equities.webm
   ```
2. 檔名對照表：
   - `assets/video/bg_equities.webm`（01 大市總部）
   - `assets/video/bg_futures.webm`（02 期貨與大戶）
   - `assets/video/bg_screener.webm`（03 選股結果）
   - `assets/video/bg_paper.webm`（04 模擬倉）
3. 喺 `index.html` 將 `window.WAR_BG_VIDEO_ENABLED = false;` 改為 `true;`（或者放入 `assets/video/manifest.json` 並設 `"enabled": true`），網站就會自動載入當前分頁影片；**手機省數據模式 / `prefers-reduced-motion` / 「戰場：靜態」會自動退回靜態圖**，唔會拖慢。

> 為免未有影片時瀏覽器 Console 出現 404 錯誤，預設 `window.WAR_BG_VIDEO_ENABLED = false`。

---

## 二、Google Flow「Frames to Video」循環影片 Prompts（6–8 秒無縫）

上載對應 `assets/bg_*.jpg` 做 **Start Frame**（及 **End Frame** 做無縫循環）：

| 分頁 | 關鍵幀 | Flow Prompt |
|---|---|---|
| **01 大市總部** | `assets/bg_equities.jpg` | `Static camera inside the battle-damaged armored command bunker. Overhead scorched conduit drops flickering orange sparks downward, distant artillery tracers streak across the night sky through cracked blast windows, faint lightning flashes once, emerald holographic terrain map gently pulses and rotates, drifting smoke wisps. Seamless dark military cinematic loop, no camera shake, no text.` |
| **02 期貨與大戶** | `assets/bg_futures.jpg` | `Static camera facing the battle-scarred mountain radar station in a night storm. Diagonal rain pours past the lens, glowing cyan radar sweep rings slowly rotate and emit faint sonar pulses, damaged antenna truss throws intermittent orange sparks, distant anti-air missiles arc across storm clouds. Seamless cinematic loop, no text.` |
| **03 選股結果** | `assets/bg_screener.jpg` | `Static sniper spotting-scope view over the rain-soaked ruined metropolis at night. Rain slides down the cracked glass rim, swirling orange embers drift left to right, faint smoke plumes rise between dark towers, occasional distant muzzle/artillery glow pulses behind buildings, subtle amber reticle breathing glow. Seamless cinematic loop, no text.` |
| **04 模擬倉** | `assets/bg_paper.jpg` | `Static underground war-room bunker camera. Dust motes and faint orange embers drift through volumetric amber emergency light beams, central holographic sand-table slowly animates glowing emerald attack vector arcs and expanding crimson blast rings, subtle ambient light flicker on concrete walls. Seamless cinematic loop, no text.` |

## 三、Google Flow「Frames to Video」轉頁過場 Prompts（1.5–2 秒）

- **大市總部 → 期貨雷達**：Start = `bg_equities.jpg`、End = `bg_futures.jpg`：`Fast tactical drone camera punches forward through the cracked command bunker window into a stormy night sky and locks onto the mountain radar station. Sparks streak past lens, seamless whip-pan transition, cinematic military HUD feel, no text.`
- **大市總部 → 選股狙擊**：Start = `bg_equities.jpg`、End = `bg_screener.jpg`：`Quick camera push zooming into a glowing amber tactical optic overlay that resolves into the cracked sniper spotting scope overlooking the rain-soaked war-torn city at night, no text.`
- **大市總部 → 模擬倉沙盤**：Start = `bg_equities.jpg`、End = `bg_paper.jpg`：`Tactical camera plunges down from the upper command deck into the underground armored simulation bunker, locking onto the glowing holographic sand-table, no text.`

---

## 四、Nano Banana Theme Atlas 主題小圖示 Prompt 範本

如果你想自己為 `Theme Atlas` 41 個主題整統一風格嘅 1:1 icon：
> `Minimal square military-HUD vector emblem icon for "[THEME NAME]", dark #070C09 background, glowing emerald (#10b981) and amber-gold (#E5C158) sharp geometric line art, chamfered octagonal frame, clean flat iconography, zero text, zero letters, zero watermark.`
