/**
 * TACTICAL WAR ROOM V5.6 — Cloudflare Worker Massive API Proxy (v6)
 *
 * Security: Never hardcode API keys or tokens here! Set secrets in Cloudflare Worker:
 *   - `MASSIVE_API_KEY`: Massive API key
 *   - `WARROOM_APP_TOKEN`: Shared app bearer token for /bars, /quote, /drawings/:sym, /notify*, /alerts
 *   - `WARROOM_KV`: KV namespace binding for drawing bundle sync & push hub state
 *   - `FIREBASE_SERVICE_ACCOUNT_JSON`: Optional Firebase service account JSON for FCM HTTP v1
 *   - `TG_BOT_TOKEN` / `TG_CHAT_ID`: Optional Telegram forwarding bot credentials
 *
 * Supported Query Modes (Public, unauthenticated for GitHub Pages dashboard):
 *   1) Default bars:   ?ticker=NVDA&tf=1D (supports 1D, 1H, 15m, 5m; preserves vw & n)
 *   2) Pace RVOL:      ?mode=pace&tickers=NVDA,PLTR,ASTS
 *   3) Live EP & ORB:  ?mode=live_ep
 *   4) Live Breadth:   ?mode=live_breadth
 *   5) Peer Chain:     ?mode=peers&ticker=NVDA
 *   6) Reclaim Radar:  ?mode=reclaim_radar
 *   7) Premarket Guard:?mode=premarket_guard&tickers=...
 *   8) Ticker X-Ray:   ?mode=xray&ticker=NVDA
 *
 * Authenticated War Room App Routes (require Authorization: Bearer <token> or X-WarRoom-Token):
 *   - GET  /bars?sym=<SYM>&tf=<1m|5m|15m|1H|4H|1D|1W>&from=<YYYY-MM-DD>&to=<YYYY-MM-DD>
 *   - GET  /quote?syms=NVDA,SPY,...
 *   - GET  /drawings/:sym
 *   - PUT  /drawings/:sym
 *   - GET  /notify/settings
 *   - PUT  /notify/settings
 *   - POST /notify
 *   - GET  /notify/inbox?since=<seq>&limit=<n>
 *   - GET  /alerts
 *   - PUT  /alerts
 */

const MASSIVE_BASE = "https://api.massive.com";
const SYM_RE = /^[A-Z0-9.\-]{1,12}$/;
const ALERT_SYM_RE = /^[A-Z0-9.\-^]{1,12}$/;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const HHMM_RE = /^([01]\d|2[0-3]):([0-5]\d)$/;
const MAX_DRAWING_BODY_BYTES = 256 * 1024;
const MAX_PUSH_BODY_BYTES = 128 * 1024;

const PUSH_TOPICS = ["orb", "stop", "pending", "report", "gate", "engine", "price"];
const PUSH_TOPIC_SET = new Set(PUSH_TOPICS);
const PUSH_SEVERITIES = new Set(["info", "warn", "critical", "success"]);
const PUSH_SETTINGS_KEY = "push:settings";
const PUSH_INBOX_KEY = "push:inbox";
const PUSH_ALERTS_KEY = "push:alerts";
const PUSH_LAST_SUMMARY_KEY = "push:last_summary_state";
const PUSH_INBOX_MAX_ITEMS = 100;
const PUSH_ALERTS_MAX_ITEMS = 100;
const PAPER_TRADE_JSON_URL = "https://logg1314.github.io/us-momentum-daily/data/paper_trade.json";
const SUMMARY_JSON_URL = "https://logg1314.github.io/us-momentum-daily/data/summary.json";
const FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging";
const GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token";
const FCM_TOKEN_CACHE_MAX_MS = 50 * 60 * 1000;

let _fcmTokenCache = { cacheKey: "", accessToken: "", expiresAtMs: 0 };

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, PUT, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Authorization, X-WarRoom-Token",
};

const BAR_TF_CONFIG = {
  "1m": { mult: 1, span: "minute", defaultDays: 5, intraday: true, limit: 50000, maxPages: 2 },
  "5m": { mult: 5, span: "minute", defaultDays: 14, intraday: true, limit: 50000, maxPages: 2 },
  "15m": { mult: 15, span: "minute", defaultDays: 30, intraday: true, limit: 50000, maxPages: 2 },
  "1H": { mult: 1, span: "hour", defaultDays: 180, intraday: true, limit: 50000, maxPages: 4 },
  "4H": { mult: 4, span: "hour", defaultDays: 365, intraday: true, limit: 50000, maxPages: 6 },
  "1D": { mult: 1, span: "day", defaultDays: 1825, intraday: false, limit: 5000, maxPages: 1 },
  "1W": { mult: 1, span: "day", defaultDays: 1825, intraday: false, resampleWeekly: true, limit: 5000, maxPages: 1 },
};

const KNOWN_ETFS = new Set([
  "SPY", "QQQ", "IWM", "DIA", "VOO", "VTI", "VEA", "VWO", "EFA", "EEM",
  "TLT", "IEF", "SHY", "HYG", "JNK", "LQD", "BND", "AGG", "TIP", "BIL", "SGOV",
  "GLD", "SLV", "GDX", "GDXJ", "USO", "UNG", "DBC", "CPER", "URA", "URNM", "XME",
  "XLK", "XLF", "XLV", "XLI", "XLY", "XLP", "XLE", "XLU", "XLB", "XLRE", "XLC",
  "SMH", "SOXX", "IGV", "XBI", "IBB", "XOP", "OIH", "XRT", "KRE", "XHB", "ITB", "ITA",
  "ARKK", "ARKG", "TQQQ", "SQQQ", "SOXL", "SOXS", "SPXL", "SPXS", "UPRO", "TMF", "TMV",
  "UVXY", "VXX", "SVXY", "UVIX", "NVDL", "NVDS", "TSLL", "TSLS", "CONL", "MSTU", "MSTX",
  "MSTZ", "NVDX", "AMDL", "METU", "PLTU", "IBIT", "FBTC", "GBTC", "ETHA", "ETHE"
]);

const SECTOR_PULSE_SYMS = [
  "SPY", "QQQ", "IWM", "DIA", "SMH",
  "XLK", "XLF", "XLV", "XLI", "XLY", "XLP", "XLE", "XLU", "XLB", "XLRE", "XLC"
];

const DILUTION_REGEX = /public offering|underwritten offering|registered direct|at-the-market|atm program|atm equity|convertible senior notes|convertible notes|shelf registration|share dilution|secondary offering|going concern|delisting|non-compliance|delayed 10-k|delayed 10-q/i;

function jsonResp(obj, status = 200, maxAgeSec = 0) {
  const headers = {
    ...CORS_HEADERS,
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": maxAgeSec > 0 ? `public, max-age=${maxAgeSec}` : "no-store",
  };
  return new Response(JSON.stringify(obj), { status, headers });
}

function getEtClockInfo(now = new Date()) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(now);

  const map = {};
  for (const p of parts) map[p.type] = p.value;
  const hh = Number(map.hour === "24" ? 0 : map.hour);
  const mm = Number(map.minute);
  const dateStr = `${map.year}-${map.month}-${map.day}`;
  const isWeekend = map.weekday === "Sat" || map.weekday === "Sun";
  const minsFromMidnight = hh * 60 + mm;
  const sessionMins = Math.max(5, Math.min(390, minsFromMidnight - (9 * 60 + 30)));
  const isRegularOpen = !isWeekend && minsFromMidnight >= (9 * 60 + 30) && minsFromMidnight <= (16 * 60 + 5);
  const isTradingHours = !isWeekend && minsFromMidnight >= (4 * 60) && minsFromMidnight <= (20 * 60);
  return {
    dateStr,
    hh,
    mm,
    minsFromMidnight,
    sessionMins,
    paceFactor: +(390 / sessionMins).toFixed(3),
    isWeekend,
    isRegularOpen,
    isTradingHours,
  };
}

function isoDateDaysAgo(days) {
  const d = new Date(Date.now() - days * 86400 * 1000);
  return d.toISOString().slice(0, 10);
}

function resolveSnapshotPrice(t, fallback = 0) {
  if (!t) return Number(fallback || 0);
  const p = (t.lastTrade && Number(t.lastTrade.p) > 0 && Number(t.lastTrade.p))
    || (t.min && Number(t.min.c) > 0 && Number(t.min.c))
    || (t.day && Number(t.day.c) > 0 && Number(t.day.c))
    || (t.prevDay && Number(t.prevDay.c) > 0 && Number(t.prevDay.c))
    || Number(fallback || 0);
  return Number.isFinite(p) ? p : 0;
}

function extractAuthToken(request) {
  const authHeader = request.headers.get("Authorization") || "";
  if (authHeader.toLowerCase().startsWith("bearer ")) {
    return authHeader.slice(7).trim();
  }
  const custom = request.headers.get("X-WarRoom-Token") || "";
  return custom.trim();
}

function timingSafeEqualStr(a, b) {
  const enc = new TextEncoder();
  const ab = enc.encode(String(a));
  const bb = enc.encode(String(b));
  const maxLen = Math.max(ab.length, bb.length);
  let diff = ab.length ^ bb.length;
  for (let i = 0; i < maxLen; i++) {
    diff |= (ab[i] || 0) ^ (bb[i] || 0);
  }
  return diff === 0;
}

function isAuthorized(request, env) {
  const expected = env && typeof env.WARROOM_APP_TOKEN === "string"
    ? env.WARROOM_APP_TOKEN.trim()
    : "";
  if (!expected) return false;
  const provided = extractAuthToken(request);
  if (!provided) return false;
  return timingSafeEqualStr(provided, expected);
}

function normalizeTf(raw) {
  const s = String(raw || "1D").trim();
  const u = s.toUpperCase();
  if (u === "1M") return "1m";
  if (u === "5M") return "5m";
  if (u === "15M") return "15m";
  if (u === "1H" || u === "60M") return "1H";
  if (u === "4H" || u === "240M") return "4H";
  if (u === "1D" || u === "D" || u === "DAY") return "1D";
  if (u === "1W" || u === "W" || u === "WEEK") return "1W";
  return null;
}

function utcMidnightMsFromIso(dateStr) {
  const [y, m, d] = String(dateStr).slice(0, 10).split("-").map(Number);
  return Date.UTC(y, m - 1, d);
}

function resampleWeeklyWFri(dailyBars) {
  if (!Array.isArray(dailyBars) || !dailyBars.length) return [];
  const sorted = dailyBars.slice().sort((a, b) => a.timestamp - b.timestamp);
  const buckets = [];
  for (const bar of sorted) {
    const days = Math.floor(bar.timestamp / 86400000);
    // Epoch 1970-01-01 is Thursday (weekday 3: Mon=0 .. Fri=4 .. Sun=6), matching weekly_stage.py
    const weekday = ((days + 3) % 7 + 7) % 7;
    const friDays = days + (((4 - weekday) % 7 + 7) % 7);
    const prev = buckets.length ? buckets[buckets.length - 1] : null;
    if (!prev || prev._friDays !== friDays) {
      const friMs = friDays * 86400000;
      buckets.push({
        _friDays: friDays,
        timestamp: friMs,
        time: new Date(friMs).toISOString().slice(0, 10),
        open: bar.open,
        high: bar.high,
        low: bar.low,
        close: bar.close,
        volume: bar.volume,
        turnover: bar.turnover,
      });
    } else {
      if (bar.high > prev.high) prev.high = bar.high;
      if (bar.low < prev.low) prev.low = bar.low;
      prev.close = bar.close;
      prev.volume = Math.round(prev.volume + bar.volume);
      prev.turnover = +(prev.turnover + bar.turnover).toFixed(2);
    }
  }
  return buckets.map((b) => {
    const out = {
      timestamp: b.timestamp,
      time: b.time,
      open: b.open,
      high: b.high,
      low: b.low,
      close: b.close,
      volume: Math.round(b.volume),
      turnover: +b.turnover.toFixed(2),
    };
    if (out.volume > 0 && out.turnover > 0) {
      out.vw = +(out.turnover / out.volume).toFixed(4);
    }
    return out;
  });
}

function isLikelyCommonStock(ticker) {
  if (!ticker || ticker.length > 5) return false;
  if (KNOWN_ETFS.has(ticker)) return false;
  if (/[^A-Z.\-]/.test(ticker)) return false;
  if (ticker.includes(".")) {
    const parts = ticker.split(".");
    if (parts.length !== 2 || (parts[1] !== "A" && parts[1] !== "B")) return false;
  }
  if (ticker.length >= 5 && (ticker.endsWith("W") || ticker.endsWith("U") || ticker.endsWith("R"))) return false;
  return true;
}

async function fetchMassive(path, apiKey) {
  const sep = path.includes("?") ? "&" : "?";
  const url = `${MASSIVE_BASE}${path}${sep}apiKey=${encodeURIComponent(apiKey)}`;
  const res = await fetch(url, {
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    const errTxt = await res.text().catch(() => "");
    throw new Error(`Massive HTTP ${res.status}: ${errTxt.slice(0, 120)}`);
  }
  return res.json();
}

function detectDilution(text) {
  if (!text) return null;
  const m = String(text).match(DILUTION_REGEX);
  return m ? m[0] : null;
}

function extractNewsIntel(newsList, sym) {
  let dilutionReason = null;
  let sentiment = "";
  const cleaned = [];
  for (const item of (newsList || [])) {
    const title = String(item.title || "").trim();
    const desc = String(item.description || "").trim();
    const pub = String(item.published_utc || "").slice(0, 16).replace("T", " ");
    const hit = detectDilution(`${title} ${desc}`);
    if (hit && !dilutionReason) dilutionReason = hit;
    if (!sentiment && Array.isArray(item.insights)) {
      const ins = item.insights.find((x) => String(x.ticker || "").toUpperCase() === sym) || item.insights[0];
      if (ins && ins.sentiment) sentiment = String(ins.sentiment).toLowerCase();
    }
    if (title) {
      cleaned.push({
        title,
        published_utc: pub,
        url: item.article_url || "",
        publisher: (item.publisher && item.publisher.name) || "",
      });
    }
  }
  return {
    news: cleaned,
    dilution_flag: Boolean(dilutionReason),
    dilution_reason: dilutionReason || "",
    sentiment,
  };
}

async function handleDefaultBars(url, apiKey) {
  const sym = (url.searchParams.get("ticker") || "SPY").trim().toUpperCase().replace(/[^A-Z0-9.\-]/g, "");
  const tf = (url.searchParams.get("tf") || "1D").trim();
  const today = new Date().toISOString().slice(0, 10);
  const etInfo = getEtClockInfo();

  if (tf === "5m" || tf === "15m") {
    const mult = tf === "5m" ? 5 : 15;
    const lookback = tf === "5m" ? 12 : 28;
    const fromD = isoDateDaysAgo(lookback);
    const data = await fetchMassive(
      `/v2/aggs/ticker/${encodeURIComponent(sym)}/range/${mult}/minute/${fromD}/${today}?adjusted=true&sort=asc&limit=900`,
      apiKey
    );
    const bars = (data.results || []).map((b) => ({
      time: Math.floor(b.t / 1000),
      open: +Number(b.o).toFixed(4),
      high: +Number(b.h).toFixed(4),
      low: +Number(b.l).toFixed(4),
      close: +Number(b.c).toFixed(4),
      volume: Math.round(Number(b.v || 0)),
      vw: b.vw ? +Number(b.vw).toFixed(4) : undefined,
      n: b.n ? Math.round(Number(b.n)) : undefined,
    }));
    return jsonResp({ ticker: sym, tf, bars }, 200, 15);
  }

  if (tf === "1H" || tf === "4H") {
    const is4h = tf === "4H";
    const fromD = isoDateDaysAgo(is4h ? 365 : 180);
    const data = await fetchMassive(
      `/v2/aggs/ticker/${encodeURIComponent(sym)}/range/${is4h ? 4 : 1}/hour/${fromD}/${today}?adjusted=true&sort=desc&limit=50000`,
      apiKey
    );
    const bars = (data.results || []).slice().reverse().map((b) => ({
      time: Math.floor(b.t / 1000),
      open: +Number(b.o).toFixed(4),
      high: +Number(b.h).toFixed(4),
      low: +Number(b.l).toFixed(4),
      close: +Number(b.c).toFixed(4),
      volume: Math.round(Number(b.v || 0)),
      vw: b.vw ? +Number(b.vw).toFixed(4) : undefined,
      n: b.n ? Math.round(Number(b.n)) : undefined,
    }));
    const payload = { ticker: sym, tf };
    payload[tf] = bars;
    return jsonResp(payload, 200, 20);
  }

  // Default 1D (5Y daily + live session day-bar merge when market open)
  const fromD = isoDateDaysAgo(1825);
  const aggPromise = fetchMassive(
    `/v2/aggs/ticker/${encodeURIComponent(sym)}/range/1/day/${fromD}/${today}?adjusted=true&sort=asc&limit=5000`,
    apiKey
  );
  const snapPromise = etInfo.isTradingHours
    ? fetchMassive(`/v2/snapshot/locale/us/markets/stocks/tickers/${encodeURIComponent(sym)}`, apiKey).catch(() => null)
    : Promise.resolve(null);

  const [aggRes, snapRes] = await Promise.all([aggPromise, snapPromise]);
  const dailyBars = (aggRes.results || []).map((b) => ({
    time: new Date(b.t).toISOString().slice(0, 10),
    open: +Number(b.o).toFixed(4),
    high: +Number(b.h).toFixed(4),
    low: +Number(b.l).toFixed(4),
    close: +Number(b.c).toFixed(4),
    volume: Math.round(Number(b.v || 0)),
    vw: b.vw ? +Number(b.vw).toFixed(4) : undefined,
    n: b.n ? Math.round(Number(b.n)) : undefined,
  }));

  const snapTicker = snapRes && snapRes.ticker;
  if (snapTicker && snapTicker.day && snapTicker.day.v > 0 && snapTicker.day.o > 0) {
    const liveBar = {
      time: etInfo.dateStr,
      open: +Number(snapTicker.day.o).toFixed(4),
      high: +Number(snapTicker.day.h || snapTicker.day.o).toFixed(4),
      low: +Number(snapTicker.day.l || snapTicker.day.o).toFixed(4),
      close: +resolveSnapshotPrice(snapTicker, snapTicker.day.o).toFixed(4),
      volume: Math.round(Number(snapTicker.day.v || 0)),
      vw: snapTicker.day.vw ? +Number(snapTicker.day.vw).toFixed(4) : undefined,
    };
    if (dailyBars.length > 0 && dailyBars[dailyBars.length - 1].time === liveBar.time) {
      dailyBars[dailyBars.length - 1] = liveBar;
    } else if (!dailyBars.length || dailyBars[dailyBars.length - 1].time < liveBar.time) {
      dailyBars.push(liveBar);
    }
  }

  return jsonResp({ ticker: sym, tf: "1D", "1D": dailyBars }, 200, etInfo.isTradingHours ? 15 : 120);
}

async function handlePaceMode(url, apiKey) {
  const rawList = (url.searchParams.get("tickers") || "")
    .split(",")
    .map((s) => s.trim().toUpperCase().replace(/[^A-Z0-9.\-]/g, ""))
    .filter(Boolean)
    .slice(0, 45);
  if (!rawList.length) return jsonResp({ results: {} }, 200, 10);

  const etInfo = getEtClockInfo();
  const data = await fetchMassive(
    `/v2/snapshot/locale/us/markets/stocks/tickers?tickers=${encodeURIComponent(rawList.join(","))}`,
    apiKey
  );

  const results = {};
  for (const item of (data.tickers || [])) {
    const sym = String(item.ticker || "").toUpperCase();
    const day = item.day || {};
    const prev = item.prevDay || {};
    const lastP = resolveSnapshotPrice(item, 0);
    const dayVol = Number(day.v || 0);
    const prevVol = Number(prev.v || 0);
    const paceFactor = etInfo.isRegularOpen ? etInfo.paceFactor : 1.0;
    const estFullVol = dayVol * paceFactor;
    const paceRvol = prevVol > 0 ? +(estFullVol / prevVol).toFixed(2) : null;
    results[sym] = {
      ticker: sym,
      price: +Number(lastP).toFixed(4),
      chg_pct: item.todaysChangePerc != null ? +Number(item.todaysChangePerc).toFixed(2) : null,
      day_vol: Math.round(dayVol),
      prev_vol: Math.round(prevVol),
      day_open: day.o ? +Number(day.o).toFixed(4) : null,
      day_high: day.h ? +Number(day.h).toFixed(4) : null,
      day_low: day.l ? +Number(day.l).toFixed(4) : null,
      vwap: day.vw ? +Number(day.vw).toFixed(4) : null,
      above_vwap: day.vw ? Number(lastP) >= Number(day.vw) : true,
      dist_lod_pct: (day.l && Number(day.l) > 0 && Number(lastP) > 0) ? +(((Number(lastP) - Number(day.l)) / Number(day.l)) * 100).toFixed(2) : null,
      anti_chase_ok: (day.l && Number(day.l) > 0 && Number(lastP) > 0) ? (((Number(lastP) - Number(day.l)) / Number(day.l)) * 100 <= 3.0) : true,
      pace_factor: paceFactor,
      pace_rvol: paceRvol,
      source: etInfo.isRegularOpen ? "LIVE_PACE" : "SNAPSHOT",
    };
  }
  return jsonResp({ et_time: `${etInfo.dateStr} ${String(etInfo.hh).padStart(2, "0")}:${String(etInfo.mm).padStart(2, "0")} ET`, pace_factor: etInfo.paceFactor, results }, 200, 15);
}

async function handleLiveEpMode(apiKey) {
  const etInfo = getEtClockInfo();
  const gainersRes = await fetchMassive("/v2/snapshot/locale/us/markets/stocks/gainers?include_otc=false", apiKey);
  const rawTickers = gainersRes.tickers || [];
  const filtered = rawTickers.filter((t) => {
    const sym = String(t.ticker || "").toUpperCase();
    if (!isLikelyCommonStock(sym)) return false;
    const day = t.day || {};
    const prev = t.prevDay || {};
    const price = resolveSnapshotPrice(t, 0);
    const vol = Number(day.v || 0);
    const chg = Number(t.todaysChangePerc || 0);
    const gap = prev.c > 0 && day.o > 0 ? ((day.o - prev.c) / prev.c) * 100 : chg;
    return price >= 5 && vol >= 80000 && (chg >= 5.5 || gap >= 5.0);
  }).slice(0, 12);

  const enriched = await Promise.all(filtered.map(async (t) => {
    const sym = String(t.ticker || "").toUpperCase();
    const day = t.day || {};
    const prev = t.prevDay || {};
    const price = resolveSnapshotPrice(t, 0);
    const gapPct = prev.c > 0 && day.o > 0 ? +(((day.o - prev.c) / prev.c) * 100).toFixed(2) : 0;
    const prevVol = Number(prev.v || 0);
    const dayVol = Number(day.v || 0);
    const paceFactor = etInfo.isRegularOpen ? etInfo.paceFactor : 1.0;
    const paceRvol = prevVol > 0 ? +((dayVol * paceFactor) / prevVol).toFixed(2) : null;

    const [newsRes, orbRes] = await Promise.all([
      fetchMassive(`/v2/reference/news?ticker=${encodeURIComponent(sym)}&limit=3&order=desc`, apiKey).catch(() => ({ results: [] })),
      fetchMassive(`/v2/aggs/ticker/${encodeURIComponent(sym)}/range/15/minute/${etInfo.dateStr}/${etInfo.dateStr}?adjusted=true&sort=asc&limit=3`, apiKey).catch(() => ({ results: [] })),
    ]);

    const newsIntel = extractNewsIntel(newsRes.results || [], sym);
    const firstOrb = (orbRes.results && orbRes.results[0]) || null;
    const orbHigh = firstOrb ? +Number(firstOrb.h).toFixed(2) : (day.h ? +Number(day.h).toFixed(2) : null);
    const orbLow = firstOrb ? +Number(firstOrb.l).toFixed(2) : (day.l ? +Number(day.l).toFixed(2) : null);

    return {
      ticker: sym,
      price: +price.toFixed(2),
      chg1d: +Number(t.todaysChangePerc || 0).toFixed(2),
      gap_pct: gapPct,
      day_low: day.l ? +Number(day.l).toFixed(2) : null,
      day_vol: Math.round(dayVol),
      dollar_vol_m: +((price * dayVol) / 1e6).toFixed(1),
      pace_rvol: paceRvol,
      vwap: day.vw ? +Number(day.vw).toFixed(2) : null,
      above_vwap: day.vw ? price >= Number(day.vw) : true,
      dist_lod_pct: (day.l && Number(day.l) > 0 && price > 0) ? +(((price - Number(day.l)) / Number(day.l)) * 100).toFixed(2) : null,
      anti_chase_ok: (day.l && Number(day.l) > 0 && price > 0) ? (((price - Number(day.l)) / Number(day.l)) * 100 <= 3.0) : true,
      orb_high: orbHigh,
      orb_low: orbLow,
      news_title: newsIntel.news.length ? newsIntel.news[0].title : "",
      dilution_flag: newsIntel.dilution_flag,
      dilution_reason: newsIntel.dilution_reason,
      sentiment: newsIntel.sentiment,
    };
  }));

  return jsonResp({
    mode: "live_ep",
    et_date: etInfo.dateStr,
    is_open: etInfo.isRegularOpen,
    count: enriched.length,
    items: enriched,
  }, 200, 30);
}

async function handleLiveBreadthMode(apiKey) {
  const etInfo = getEtClockInfo();
  const data = await fetchMassive("/v2/snapshot/locale/us/markets/stocks/tickers?include_otc=false", apiKey);
  const all = data.tickers || [];
  let up4 = 0, dn4 = 0, adv = 0, dec = 0, totalActive = 0;
  const pulseMap = {};
  const pulseSet = new Set(SECTOR_PULSE_SYMS);

  for (const t of all) {
    const sym = String(t.ticker || "").toUpperCase();
    const day = t.day || {};
    const price = resolveSnapshotPrice(t, 0);
    const vol = Number(day.v || 0);
    const chg = Number(t.todaysChangePerc || 0);

    if (pulseSet.has(sym)) {
      pulseMap[sym] = {
        ticker: sym,
        price: +price.toFixed(2),
        chg1d: +chg.toFixed(2),
        vwap: day.vw ? +Number(day.vw).toFixed(2) : null,
        above_vwap: day.vw ? price >= Number(day.vw) : null,
      };
    }

    if (price < 5 || vol < 100000 || !isLikelyCommonStock(sym)) continue;
    totalActive++;
    if (chg > 0) adv++;
    else if (chg < 0) dec++;
    if (chg >= 4.0) up4++;
    else if (chg <= -4.0) dn4++;
  }

  const sectorList = SECTOR_PULSE_SYMS
    .filter((s) => !["SPY", "QQQ", "IWM", "DIA"].includes(s) && pulseMap[s])
    .map((s) => pulseMap[s])
    .sort((a, b) => b.chg1d - a.chg1d);

  return jsonResp({
    mode: "live_breadth",
    et_time: `${etInfo.dateStr} ${String(etInfo.hh).padStart(2, "0")}:${String(etInfo.mm).padStart(2, "0")} ET`,
    is_open: etInfo.isRegularOpen,
    up4,
    dn4,
    adv,
    dec,
    total_active: totalActive,
    adv_dec_ratio: dec > 0 ? +(adv / dec).toFixed(2) : adv,
    indices: ["SPY", "QQQ", "IWM", "DIA"].map((s) => pulseMap[s]).filter(Boolean),
    sectors_ranked: sectorList,
  }, 200, 45);
}

async function handlePeersMode(url, apiKey) {
  const sym = (url.searchParams.get("ticker") || "NVDA").trim().toUpperCase().replace(/[^A-Z0-9.\-]/g, "");
  const [relRes, newsRes] = await Promise.all([
    fetchMassive(`/v1/related-companies/${encodeURIComponent(sym)}`, apiKey).catch(() => ({ results: [] })),
    fetchMassive(`/v2/reference/news?ticker=${encodeURIComponent(sym)}&limit=5&order=desc`, apiKey).catch(() => ({ results: [] })),
  ]);

  const peerSyms = (relRes.results || [])
    .map((r) => String(r.ticker || "").toUpperCase())
    .filter((s) => s && s !== sym && isLikelyCommonStock(s))
    .slice(0, 8);

  let peers = [];
  if (peerSyms.length) {
    const snap = await fetchMassive(
      `/v2/snapshot/locale/us/markets/stocks/tickers?tickers=${encodeURIComponent(peerSyms.join(","))}`,
      apiKey
    ).catch(() => ({ tickers: [] }));
    peers = (snap.tickers || []).map((t) => {
      const day = t.day || {};
      const price = resolveSnapshotPrice(t, 0);
      return {
        ticker: String(t.ticker || "").toUpperCase(),
        price: +price.toFixed(2),
        chg1d: +Number(t.todaysChangePerc || 0).toFixed(2),
        day_vol: Math.round(Number(day.v || 0)),
        vwap: day.vw ? +Number(day.vw).toFixed(2) : null,
      };
    });
  }

  const newsIntel = extractNewsIntel(newsRes.results || [], sym);
  return jsonResp({
    mode: "peers",
    ticker: sym,
    peers,
    news: newsIntel.news,
    dilution_flag: newsIntel.dilution_flag,
    dilution_reason: newsIntel.dilution_reason,
    sentiment: newsIntel.sentiment,
  }, 200, 60);
}

async function handleReclaimRadarMode(url, env) {
  const force = url && url.searchParams.get("force") === "1";
  const et = getEtClockInfo();
  const inWin = !et.isWeekend && et.hh === 15 && et.mm >= 30 && et.mm <= 55;
  if (!force && !inWin) {
    return jsonResp({ ok: true, skipped: true, reason: "outside_window", et: `${et.dateStr} ${String(et.hh).padStart(2, "0")}:${String(et.mm).padStart(2, "0")}` }, 200, 10);
  }
  const scRes = await fetch("https://logg1314.github.io/us-momentum-daily/data/screener.json", { headers: { Accept: "application/json" } });
  if (!scRes.ok) return jsonResp({ error: `screener.json HTTP ${scRes.status}` }, 502);
  const sc = await scRes.json();
  const verdict = String(((sc.trading_system_gates || {}).verdict_v24) || "OPEN").toUpperCase();
  if (!force && verdict === "HARD_LOCK") {
    return jsonResp({ ok: true, skipped: true, reason: "hard_lock", verdict }, 200, 30);
  }
  const cands = (sc.candidates || []).filter((r) => {
    const isRz = String(r.Entry_Order_Type || "").toUpperCase() === "RECLAIM_ZONE";
    const isMl = r.Martin_Luk_Pullback === true || String(r.Primary_Track || "").toLowerCase().includes("martin");
    return r.Ticker && (isRz || isMl);
  }).slice(0, 35);
  if (!cands.length) return jsonResp({ ok: true, scanned: 0, hits: [] }, 200, 30);

  const syms = cands.map((r) => String(r.Ticker).toUpperCase());
  const snap = await fetchMassive(`/v2/snapshot/locale/us/markets/stocks/tickers?tickers=${encodeURIComponent(syms.join(","))}`, env.MASSIVE_API_KEY);
  const qMap = {};
  for (const t of (snap.tickers || [])) {
    const day = t.day || {};
    const px = resolveSnapshotPrice(t, 0);
    if (t.ticker && px > 0 && day.h > 0 && day.l > 0) {
      qMap[String(t.ticker).toUpperCase()] = { price: px, high: Number(day.h), low: Number(day.l), vwap: Number(day.vw || 0) };
    }
  }
  const riskPct = (verdict === "CONDITIONAL" || verdict === "PORTFOLIO_BRAKE") ? 0.25 : 0.50;
  const hits = [];
  for (const row of cands) {
    const tk = String(row.Ticker).toUpperCase();
    const q = qMap[tk];
    if (!q) continue;
    const zLo = Number(row.Zone_Low || row.Buy_Stop_Price || q.price * 0.98);
    const zHi = Number(row.Zone_High || row.Buy_Stop_Price || q.price * 1.01);
    const touched = q.low <= zHi * 1.005 && q.price >= zLo * 0.995;
    const aboveVw = q.vwap <= 0 || q.price > q.vwap;
    const dcr = (q.price - q.low) / Math.max(0.01, q.high - q.low);
    const distLod = ((q.price - q.low) / Math.max(0.01, q.low)) * 100.0;
    if (touched && aboveVw && dcr >= 0.50 && distLod <= 3.5) {
      const stop = +(q.low - 0.02).toFixed(2);
      const rps = Math.max(0.01, q.price - stop);
      const shares = Math.max(1, Math.floor((100000 * riskPct / 100) / rps));
      hits.push({ ticker: tk, price: +q.price.toFixed(2), vwap: +q.vwap.toFixed(2), dcr_pct: +(dcr * 100).toFixed(1), dist_lod_pct: +distLod.toFixed(2), hard_stop: stop, shares });
    }
  }

  let tgSent = false;
  if (hits.length && env.TG_BOT_TOKEN && env.TG_CHAT_ID) {
    const lines = [
      `*⚡ 15:40 ET 尾市 RECLAIM 確認雷達 (${et.dateStr})*`,
      `• GATE-08: \`${verdict}\`｜建議風險 \`${riskPct.toFixed(2)}%\``,
      ...hits.slice(0, 8).map((h) => `• *${h.ticker}* \`$${h.price}\` | VWAP \`$${h.vwap}\` | DCR \`${h.dcr_pct}%\` | LoD \`+${h.dist_lod_pct}%\` | 止損 \`$${h.hard_stop}\` | \`${h.shares}\`股`),
    ];
    const tgRes = await fetch(`https://api.telegram.org/bot${env.TG_BOT_TOKEN}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_id: env.TG_CHAT_ID, text: lines.join("\n"), parse_mode: "Markdown" }),
    }).catch(() => null);
    tgSent = Boolean(tgRes && tgRes.ok);
  }
  return jsonResp({ ok: true, verdict, scanned: syms.length, hits, telegram_sent: tgSent }, 200, 10);
}

function isUsHalfDayEt(dateStr) {
  if (!dateStr) return false;
  const parts = dateStr.split("-").map(Number);
  if (parts.length !== 3) return false;
  const [y, m, d] = parts;
  const dt = new Date(Date.UTC(y, m - 1, d));
  const wd = dt.getUTCDay(); // 0=Sun..6=Sat
  if (m === 11 && wd === 5 && d - 1 >= 22 && d - 1 <= 28) return true; // Black Friday
  if (m === 12 && d === 24 && wd >= 1 && wd <= 5) return true; // Christmas Eve
  if (m === 7 && d === 3 && wd >= 1 && wd <= 5) {
    const jul4Wd = new Date(Date.UTC(y, 6, 4)).getUTCDay();
    if (jul4Wd !== 6) return true; // Jul 3 early close unless Jul 4 is Sat
  }
  return false;
}

async function dispatchGithubWorkflow(env, repo, workflowFile, inputs) {
  if (!env.GH_DISPATCH_TOKEN) return { ok: false, skipped: "NO_GH_DISPATCH_TOKEN" };
  const res = await fetch(`https://api.github.com/repos/${repo}/actions/workflows/${workflowFile}/dispatches`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "08-Tactical-WarRoom-Worker",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ ref: "main", inputs: inputs || {} }),
  }).catch(() => null);
  return { ok: Boolean(res && (res.status === 204 || res.ok)), status: res ? res.status : 0 };
}

async function handlePremarketGuardMode(url, apiKey) {
  const rawTk = String(url.searchParams.get("tickers") || "").toUpperCase();
  const userTks = rawTk.split(/[,\s]+/).map((s) => s.replace(/[^A-Z0-9.\-]/g, "")).filter(Boolean).slice(0, 40);
  const idxSyms = ["SPY", "QQQ", "IWM"];
  const allSyms = [...new Set([...idxSyms, ...userTks])];
  if (!allSyms.length) return jsonResp({ status: "ok", items: {}, indices: {} }, 200, 15);

  const snap = await fetchMassive(`/v2/snapshot/locale/us/markets/stocks/tickers?tickers=${encodeURIComponent(allSyms.join(","))}`, apiKey);
  const indices = {};
  const items = {};
  for (const row of (snap.tickers || [])) {
    const sym = String(row.ticker || "").toUpperCase();
    if (!sym) continue;
    const prev = row.prevDay || {};
    const day = row.day || {};
    const minBar = row.min || {};
    const lt = row.lastTrade || {};
    const prevC = Number(prev.c || 0);
    const px = Number(lt.p || minBar.c || day.c || prevC || 0);
    const gapPct = prevC > 0 ? +(((px / prevC) - 1) * 100).toFixed(2) : 0;
    if (idxSyms.includes(sym)) {
      indices[sym] = { price: +px.toFixed(2), prev_close: +prevC.toFixed(2), gap_pct: gapPct };
    }
    if (userTks.includes(sym)) {
      items[sym] = {
        price: +px.toFixed(2),
        prev_close: +prevC.toFixed(2),
        gap_pct: gapPct,
        day_open: +Number(day.o || px).toFixed(2),
        day_high: +Number(day.h || px).toFixed(2),
        day_low: +Number(day.l || px).toFixed(2),
        day_vol: Number(day.v || 0),
        prev_vol: Number(prev.v || 0),
        vwap: +Number(day.vw || 0).toFixed(2),
        dilution_flag: false,
        dilution_headline: "",
        latest_news: [],
      };
    }
  }

  // Parallel dilution check on top 20 requested tickers
  const newsTargets = userTks.slice(0, 20);
  await Promise.all(newsTargets.map(async (tk) => {
    try {
      const fromDt = isoDateDaysAgo(4);
      const nr = await fetchMassive(`/v2/reference/news?ticker=${encodeURIComponent(tk)}&published_utc.gte=${fromDt}&limit=3&sort=published_utc&order=desc`, apiKey);
      const results = (nr && nr.results) || [];
      const titles = results.map((x) => String(x.title || "")).filter(Boolean);
      const intel = extractNewsIntel(results, tk);
      if (items[tk]) {
        items[tk].latest_news = titles.slice(0, 3);
        const dilHit = titles.find((t) => detectDilution(t)) || (intel && intel.dilution_flag ? (titles[0] || "Dilution signal") : "");
        if (dilHit) {
          items[tk].dilution_flag = true;
          items[tk].dilution_headline = dilHit.slice(0, 120);
        }
      }
    } catch (_) {}
  }));

  return jsonResp({ status: "ok", generated_utc: new Date().toISOString(), indices, items }, 200, 15);
}

function calcEmaSeries(vals, span) {
  const out = [];
  const k = 2 / (span + 1);
  let prev = null;
  for (const v of vals) {
    if (!Number.isFinite(v)) { out.push(prev); continue; }
    prev = prev === null ? v : (v * k + prev * (1 - k));
    out.push(prev);
  }
  return out;
}

function calcSma(vals, period) {
  if (vals.length < period) return 0;
  let sum = 0;
  for (let i = vals.length - period; i < vals.length; i++) sum += vals[i];
  return sum / period;
}

async function handleXrayMode(url, apiKey) {
  const tk = String(url.searchParams.get("ticker") || "").toUpperCase().replace(/[^A-Z0-9.\-]/g, "");
  if (!tk) return jsonResp({ error: "Missing ticker param" }, 400);

  const fromD = isoDateDaysAgo(390);
  const toD = new Date().toISOString().slice(0, 10);
  const [aggs, snapRes, newsRes] = await Promise.all([
    fetchMassive(`/v2/aggs/ticker/${encodeURIComponent(tk)}/range/1/day/${fromD}/${toD}?adjusted=true&sort=asc&limit=300`, apiKey).catch(() => ({})),
    fetchMassive(`/v2/snapshot/locale/us/markets/stocks/tickers/${encodeURIComponent(tk)}`, apiKey).catch(() => ({})),
    fetchMassive(`/v2/reference/news?ticker=${encodeURIComponent(tk)}&limit=5&sort=published_utc&order=desc`, apiKey).catch(() => ({})),
  ]);

  const bars = ((aggs && aggs.results) || []).slice(-260);
  if (bars.length < 20) return jsonResp({ error: `Insufficient bars for ${tk}` }, 404);

  const closes = bars.map((b) => Number(b.c || 0));
  const highs = bars.map((b) => Number(b.h || 0));
  const lows = bars.map((b) => Number(b.l || 0));
  const vols = bars.map((b) => Number(b.v || 0));
  const n = bars.length;
  const lastBar = bars[n - 1];
  const prevBar = bars[n - 2] || lastBar;
  const snapTk = (snapRes && snapRes.ticker) || {};
  const livePx = resolveSnapshotPrice(snapTk, lastBar.c);
  const px = livePx > 0 ? livePx : lastBar.c;
  const chg1d = prevBar.c > 0 ? +(((px / prevBar.c) - 1) * 100).toFixed(2) : 0;

  const ema9Arr = calcEmaSeries(closes, 9);
  const ema21Arr = calcEmaSeries(closes, 21);
  const ema9 = +(ema9Arr[n - 1] || 0).toFixed(2);
  const ema21 = +(ema21Arr[n - 1] || 0).toFixed(2);
  const sma50 = +calcSma(closes, 50).toFixed(2);
  const sma200 = +calcSma(closes, 200).toFixed(2);

  // Clean ADR20% (trimmed mean of daily H/L%)
  const ranges = [];
  for (let i = Math.max(0, n - 20); i < n; i++) {
    if (lows[i] > 0) ranges.push(((highs[i] / lows[i]) - 1) * 100);
  }
  ranges.sort((a, b) => a - b);
  const trim = ranges.length >= 10 ? ranges.slice(1, -1) : ranges;
  const adrClean = +(trim.reduce((a, b) => a + b, 0) / Math.max(1, trim.length)).toFixed(2);
  const adrD = Math.max(px * adrClean / 100, 0.01);

  const avgVol20 = calcSma(vols.slice(0, -1), Math.min(20, n - 1)) || 1;
  const rvol = +(Number(lastBar.v || 0) / avgVol20).toFixed(2);
  const dvol20m = +(calcSma(bars.slice(-20).map((b) => Number(b.c || 0) * Number(b.v || 0)), Math.min(20, n)) / 1e6).toFixed(1);

  // Tight pattern & VCP Score (0-100)
  const insideDay = lastBar.h <= prevBar.h && lastBar.l >= prevBar.l;
  const rngs7 = bars.slice(-7).map((b) => b.h - b.l);
  const nr7 = rngs7.length === 7 && (lastBar.h - lastBar.l) <= Math.min(...rngs7);
  const h3 = Math.max(...highs.slice(-3));
  const l3 = Math.min(...lows.slice(-3));
  const tight3dPct = +(((h3 - l3) / Math.max(px, 0.01)) * 100).toFixed(2);
  const v5 = calcSma(vols, 5);
  const volDry = avgVol20 > 0 ? v5 / avgVol20 : 1;
  const rng10 = (Math.max(...highs.slice(-10)) - Math.min(...lows.slice(-10))) / Math.max(px, 0.01);
  const rng30 = (Math.max(...highs.slice(-30)) - Math.min(...lows.slice(-30))) / Math.max(px, 0.01);
  let vcpScore = 50;
  if (rng30 > 0 && rng10 < rng30 * 0.55) vcpScore += 20;
  if (volDry <= 0.75) vcpScore += 15;
  else if (volDry <= 0.90) vcpScore += 8;
  if (insideDay || nr7) vcpScore += 10;
  if (tight3dPct <= adrClean * 0.75) vcpScore += 5;
  vcpScore = Math.max(0, Math.min(100, Math.round(vcpScore)));

  // 200D Volume Profile POC & Overhead Resistance Wall
  const vpBars = bars.slice(-200);
  const minP = Math.min(...vpBars.map((b) => Number(b.l || px)));
  const maxP = Math.max(...vpBars.map((b) => Number(b.h || px)));
  const bins = 24;
  const step = Math.max((maxP - minP) / bins, 0.01);
  const hist = new Array(bins).fill(0);
  for (const b of vpBars) {
    const mid = (Number(b.h) + Number(b.l) + Number(b.c)) / 3;
    const idx = Math.max(0, Math.min(bins - 1, Math.floor((mid - minP) / step)));
    hist[idx] += Number(b.v || 0);
  }
  let pocIdx = 0;
  for (let i = 1; i < bins; i++) if (hist[i] > hist[pocIdx]) pocIdx = i;
  const pocPrice = +(minP + (pocIdx + 0.5) * step).toFixed(2);
  let wallIdx = -1, wallVol = 0;
  for (let i = 0; i < bins; i++) {
    const bPx = minP + (i + 0.5) * step;
    if (bPx > px * 1.015 && hist[i] > wallVol) { wallVol = hist[i]; wallIdx = i; }
  }
  const overheadWall = wallIdx >= 0 ? +(minP + (wallIdx + 0.5) * step).toFixed(2) : +maxP.toFixed(2);

  // Unified tactical pivot, Max_Chase, and tight stop anchor (>= 0.35x ADR)
  const pivot = +(insideDay ? prevBar.h : h3).toFixed(2);
  const buyStop = +(pivot * 1.001).toFixed(2);
  const maxChase = +(buyStop + 0.25 * adrD).toFixed(2);
  const rawAnchorLow = (insideDay || nr7 ? Math.min(...lows.slice(-2)) : l3) - 0.02;
  const maxStopByFloor = buyStop - Math.max(0.35 * adrD, 0.02);
  const hardStop = +Math.min(rawAnchorLow, maxStopByFloor).toFixed(2);
  const stopPct = buyStop > 0 ? +(((buyStop - hardStop) / buyStop) * 100).toFixed(2) : 0;
  const stopAdr = +(stopPct / Math.max(adrClean, 0.5)).toFixed(2);
  const rps = Math.max(0.01, buyStop - hardStop);
  const stage2Ok = Boolean(sma50 > 0 && sma200 > 0 && px > sma50 && sma50 > sma200);

  const newsItems = (newsRes && newsRes.results) || [];
  const headlines = newsItems.slice(0, 5).map((x) => ({ title: String(x.title || ""), date: String(x.published_utc || "").slice(0, 10) }));
  const dilHit = headlines.find((h) => detectDilution(h.title));

  return jsonResp({
    status: "ok",
    ticker: tk,
    price: +px.toFixed(2),
    chg_1d_pct: chg1d,
    clean_adr20_pct: adrClean,
    rvol,
    dollar_vol_20d_m: dvol20m,
    ema9, ema21, sma50, sma200,
    dist_ema9_pct: ema9 > 0 ? +(((px / ema9) - 1) * 100).toFixed(2) : 0,
    dist_ema21_pct: ema21 > 0 ? +(((px / ema21) - 1) * 100).toFixed(2) : 0,
    dist_sma50_pct: sma50 > 0 ? +(((px / sma50) - 1) * 100).toFixed(2) : 0,
    dist_sma200_pct: sma200 > 0 ? +(((px / sma200) - 1) * 100).toFixed(2) : 0,
    stage2_ok: stage2Ok,
    vcp_score: vcpScore,
    tight_3d_pct: tight3dPct,
    inside_day: insideDay,
    nr7,
    tight_pattern: insideDay ? "Inside Day" : (nr7 ? "NR7" : (tight3dPct <= adrClean * 0.65 ? "3D Tight" : "Normal")),
    poc_price: pocPrice,
    overhead_wall_price: overheadWall,
    tactical_pivot: pivot,
    buy_stop_price: buyStop,
    max_chase_limit: maxChase,
    hard_stop_price: hardStop,
    stop_pct: stopPct,
    stop_adr: stopAdr,
    be_1_5r: +(buyStop + 1.5 * rps).toFixed(2),
    target_2r: +(buyStop + 2.0 * rps).toFixed(2),
    dilution_flag: Boolean(dilHit),
    dilution_headline: dilHit ? dilHit.title.slice(0, 120) : "",
    headlines,
  }, 200, 30);
}

async function handleAppBarsRoute(url, apiKey) {
  const rawSym = (url.searchParams.get("sym") || "").trim().toUpperCase();
  if (!SYM_RE.test(rawSym)) {
    return jsonResp({ ok: false, error: "Invalid symbol" }, 400, 0);
  }
  const tf = normalizeTf(url.searchParams.get("tf") || "1D");
  if (!tf || !BAR_TF_CONFIG[tf]) {
    return jsonResp({ ok: false, error: "Unsupported timeframe" }, 400, 0);
  }
  const cfg = BAR_TF_CONFIG[tf];
  const etInfo = getEtClockInfo();
  const utcToday = new Date().toISOString().slice(0, 10);
  const defaultTo = utcToday >= etInfo.dateStr ? utcToday : etInfo.dateStr;
  const fromParam = (url.searchParams.get("from") || "").trim();
  const toParam = (url.searchParams.get("to") || "").trim();
  if (fromParam && !ISO_DATE_RE.test(fromParam)) {
    return jsonResp({ ok: false, error: "Invalid from date (expected YYYY-MM-DD)" }, 400, 0);
  }
  if (toParam && !ISO_DATE_RE.test(toParam)) {
    return jsonResp({ ok: false, error: "Invalid to date (expected YYYY-MM-DD)" }, 400, 0);
  }
  const fromD = fromParam || isoDateDaysAgo(cfg.defaultDays);
  const toD = toParam || defaultTo;
  if (fromD > toD) {
    return jsonResp({ ok: false, error: "from date must be <= to date" }, 400, 0);
  }

  const sortOrder = cfg.intraday ? "desc" : "asc";
  const aggPath = `/v2/aggs/ticker/${encodeURIComponent(rawSym)}/range/${cfg.mult}/${cfg.span}/${fromD}/${toD}?adjusted=true&sort=${sortOrder}&limit=${cfg.limit}`;
  const includeLiveSnap = !cfg.intraday && etInfo.isTradingHours && toD >= etInfo.dateStr;
  const [aggRes, snapRes] = await Promise.all([
    fetchMassive(aggPath, apiKey),
    includeLiveSnap
      ? fetchMassive(`/v2/snapshot/locale/us/markets/stocks/tickers/${encodeURIComponent(rawSym)}`, apiKey).catch(() => null)
      : Promise.resolve(null),
  ]);

  let rawResults = Array.isArray(aggRes.results) ? aggRes.results.slice() : [];
  if (cfg.intraday && aggRes.next_url) {
    let currentNextUrl = aggRes.next_url;
    const maxExtraPages = Math.max(1, (cfg.maxPages || 2) - 1);
    for (let page = 0; page < maxExtraPages && currentNextUrl; page++) {
      try {
        const nextUrl = new URL(currentNextUrl);
        if (nextUrl.origin !== MASSIVE_BASE) break;
        const nextRes = await fetchMassive(`${nextUrl.pathname}${nextUrl.search}`, apiKey);
        if (nextRes && Array.isArray(nextRes.results) && nextRes.results.length) {
          rawResults = rawResults.concat(nextRes.results);
        }
        currentNextUrl = (nextRes && nextRes.next_url) || null;
      } catch (_) {
        break;
      }
    }
  }

  let bars;
  if (cfg.intraday) {
    const byTs = new Map();
    for (const b of rawResults) {
      const tsMs = Number(b.t);
      if (!Number.isFinite(tsMs) || byTs.has(tsMs)) continue;
      const v = Math.round(Number(b.v || 0));
      const c = +Number(b.c).toFixed(4);
      const vw = b.vw != null && Number(b.vw) > 0 ? +Number(b.vw).toFixed(4) : undefined;
      const out = {
        timestamp: tsMs,
        time: Math.floor(tsMs / 1000),
        open: +Number(b.o).toFixed(4),
        high: +Number(b.h).toFixed(4),
        low: +Number(b.l).toFixed(4),
        close: c,
        volume: v,
        turnover: vw !== undefined ? +(Number(b.vw) * Number(b.v || 0)).toFixed(2) : +(Number(b.c) * Number(b.v || 0)).toFixed(2),
      };
      if (vw !== undefined) out.vw = vw;
      byTs.set(tsMs, out);
    }
    bars = Array.from(byTs.values()).sort((a, b) => a.timestamp - b.timestamp);
  } else {
    const dailyBars = rawResults.map((b) => {
      const dateStr = new Date(b.t).toISOString().slice(0, 10);
      const tsMs = utcMidnightMsFromIso(dateStr);
      const v = Math.round(Number(b.v || 0));
      const c = +Number(b.c).toFixed(4);
      const vw = b.vw != null && Number(b.vw) > 0 ? +Number(b.vw).toFixed(4) : undefined;
      const out = {
        timestamp: tsMs,
        time: dateStr,
        open: +Number(b.o).toFixed(4),
        high: +Number(b.h).toFixed(4),
        low: +Number(b.l).toFixed(4),
        close: c,
        volume: v,
        turnover: vw !== undefined ? +(Number(b.vw) * Number(b.v || 0)).toFixed(2) : +(Number(b.c) * Number(b.v || 0)).toFixed(2),
      };
      if (vw !== undefined) out.vw = vw;
      return out;
    });

    const snapTicker = snapRes && snapRes.ticker;
    if (snapTicker && snapTicker.day && Number(snapTicker.day.v || 0) > 0 && Number(snapTicker.day.o || 0) > 0) {
      const liveClose = +resolveSnapshotPrice(snapTicker, snapTicker.day.o).toFixed(4);
      const liveVol = Math.round(Number(snapTicker.day.v || 0));
      const liveVw = snapTicker.day.vw != null && Number(snapTicker.day.vw) > 0 ? +Number(snapTicker.day.vw).toFixed(4) : undefined;
      const liveBar = {
        timestamp: utcMidnightMsFromIso(etInfo.dateStr),
        time: etInfo.dateStr,
        open: +Number(snapTicker.day.o).toFixed(4),
        high: +Number(snapTicker.day.h || snapTicker.day.o).toFixed(4),
        low: +Number(snapTicker.day.l || snapTicker.day.o).toFixed(4),
        close: liveClose,
        volume: liveVol,
        turnover: liveVw !== undefined ? +(Number(snapTicker.day.vw) * liveVol).toFixed(2) : +(liveClose * liveVol).toFixed(2),
      };
      if (liveVw !== undefined) liveBar.vw = liveVw;
      if (dailyBars.length > 0 && dailyBars[dailyBars.length - 1].time === liveBar.time) {
        dailyBars[dailyBars.length - 1] = liveBar;
      } else if (!dailyBars.length || dailyBars[dailyBars.length - 1].time < liveBar.time) {
        dailyBars.push(liveBar);
      }
    }

    bars = cfg.resampleWeekly ? resampleWeeklyWFri(dailyBars) : dailyBars;
  }

  let maxAgeSec = 0;
  if (tf === "1m" || tf === "5m") {
    maxAgeSec = etInfo.isTradingHours ? 0 : 10;
  } else if (tf === "15m" || tf === "1H" || tf === "4H") {
    maxAgeSec = etInfo.isTradingHours ? 10 : 60;
  } else {
    maxAgeSec = etInfo.isTradingHours ? 15 : 120;
  }

  return jsonResp({ ok: true, symbol: rawSym, tf, bars }, 200, maxAgeSec);
}

async function handleAppQuoteRoute(url, apiKey) {
  const etInfo = getEtClockInfo();
  const etTimeStr = `${etInfo.dateStr} ${String(etInfo.hh).padStart(2, "0")}:${String(etInfo.mm).padStart(2, "0")} ET`;
  const seen = new Set();
  const syms = [];
  for (const part of String(url.searchParams.get("syms") || "").split(",")) {
    const s = part.trim().toUpperCase();
    if (!s) continue;
    if (!SYM_RE.test(s)) {
      return jsonResp({ ok: false, error: `Invalid symbol: ${s}` }, 400, 0);
    }
    if (!seen.has(s)) {
      seen.add(s);
      syms.push(s);
      if (syms.length >= 45) break;
    }
  }
  if (!syms.length) {
    return jsonResp({
      ok: true,
      et_time: etTimeStr,
      is_regular_open: etInfo.isRegularOpen,
      is_trading_hours: etInfo.isTradingHours,
      quotes: {},
    }, 200, 0);
  }

  const data = await fetchMassive(
    `/v2/snapshot/locale/us/markets/stocks/tickers?tickers=${encodeURIComponent(syms.join(","))}`,
    apiKey
  );
  const quotes = {};
  for (const t of (data.tickers || [])) {
    const sym = String(t.ticker || "").toUpperCase();
    if (!sym) continue;
    const day = t.day || {};
    const prev = t.prevDay || {};
    const price = resolveSnapshotPrice(t, 0);
    const prevClose = Number(prev.c || 0);
    const chgPct = t.todaysChangePerc != null && Number.isFinite(Number(t.todaysChangePerc))
      ? +Number(t.todaysChangePerc).toFixed(2)
      : (prevClose > 0 && price > 0 ? +(((price / prevClose) - 1) * 100).toFixed(2) : null);
    const updatedNs = Number(t.updated || 0);
    const updatedMs = updatedNs > 1e15
      ? Math.floor(updatedNs / 1e6)
      : (updatedNs > 1e12 ? Math.floor(updatedNs) : (t.min && t.min.t ? Number(t.min.t) : Date.now()));
    const minBar = t.min && t.min.t ? {
      timestamp: Number(t.min.t),
      open: +Number(t.min.o || 0).toFixed(4),
      high: +Number(t.min.h || 0).toFixed(4),
      low: +Number(t.min.l || 0).toFixed(4),
      close: +Number(t.min.c || 0).toFixed(4),
      volume: Math.round(Number(t.min.v || 0)),
      vw: t.min.vw != null && Number(t.min.vw) > 0 ? +Number(t.min.vw).toFixed(4) : undefined,
    } : null;

    quotes[sym] = {
      symbol: sym,
      price: +price.toFixed(4),
      chg_pct: chgPct,
      open: day.o ? +Number(day.o).toFixed(4) : 0,
      high: day.h ? +Number(day.h).toFixed(4) : 0,
      low: day.l ? +Number(day.l).toFixed(4) : 0,
      prev_close: prevClose ? +prevClose.toFixed(4) : 0,
      volume: Math.round(Number(day.v || 0)),
      vwap: day.vw ? +Number(day.vw).toFixed(4) : 0,
      updated_ms: updatedMs,
      min_bar: minBar,
      source: "MASSIVE",
    };
  }

  return jsonResp({
    ok: true,
    et_time: etTimeStr,
    is_regular_open: etInfo.isRegularOpen,
    is_trading_hours: etInfo.isTradingHours,
    quotes,
  }, 200, 0);
}

async function handleAppDrawingsRoute(request, url, env) {
  let rawSegment;
  try {
    rawSegment = decodeURIComponent(url.pathname.slice("/drawings/".length));
  } catch (_) {
    return jsonResp({ ok: false, error: "Invalid symbol encoding" }, 400, 0);
  }
  if (!rawSegment || rawSegment.includes("/")) {
    return jsonResp({ ok: false, error: "Invalid symbol" }, 400, 0);
  }
  const sym = rawSegment.trim().toUpperCase();
  if (!SYM_RE.test(sym)) {
    return jsonResp({ ok: false, error: "Invalid symbol" }, 400, 0);
  }
  if (!env || !env.WARROOM_KV) {
    return jsonResp({ ok: false, error: "Missing WARROOM_KV binding" }, 500, 0);
  }
  const kvKey = `drawings:${sym}`;

  if (request.method === "GET") {
    const raw = await env.WARROOM_KV.get(kvKey, { type: "text" });
    if (!raw) {
      return jsonResp({
        ok: true,
        symbol: sym,
        exists: false,
        data: {
          symbol: sym,
          version: 1,
          updated_at: "",
          items: [],
          avwap_anchors: [],
        },
      }, 200, 0);
    }
    let parsed;
    try {
      parsed = JSON.parse(raw);
    } catch (_) {
      return jsonResp({ ok: false, error: "Corrupted drawing bundle" }, 500, 0);
    }
    return jsonResp({
      ok: true,
      symbol: sym,
      exists: true,
      data: {
        symbol: sym,
        version: Number.isFinite(Number(parsed.version)) ? Number(parsed.version) : 1,
        updated_at: typeof parsed.updated_at === "string" ? parsed.updated_at : "",
        items: Array.isArray(parsed.items) ? parsed.items : [],
        avwap_anchors: Array.isArray(parsed.avwap_anchors) ? parsed.avwap_anchors : [],
      },
    }, 200, 0);
  }

  if (request.method === "PUT") {
    const contentLength = Number(request.headers.get("Content-Length") || 0);
    if (contentLength > MAX_DRAWING_BODY_BYTES) {
      return jsonResp({ ok: false, error: "Payload too large (max 256 KB)" }, 413, 0);
    }
    const bodyText = await request.text();
    const byteLen = new TextEncoder().encode(bodyText).byteLength;
    if (byteLen > MAX_DRAWING_BODY_BYTES) {
      return jsonResp({ ok: false, error: "Payload too large (max 256 KB)" }, 413, 0);
    }
    let payload;
    try {
      payload = JSON.parse(bodyText);
    } catch (_) {
      return jsonResp({ ok: false, error: "Invalid JSON body" }, 400, 0);
    }
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
      return jsonResp({ ok: false, error: "Body must be a JSON object" }, 400, 0);
    }
    if (!Array.isArray(payload.items) || !Array.isArray(payload.avwap_anchors)) {
      return jsonResp({ ok: false, error: "items and avwap_anchors must be arrays" }, 400, 0);
    }
    const updatedAt = new Date().toISOString();
    const version = Number.isFinite(Number(payload.version)) && Number(payload.version) >= 1
      ? Math.floor(Number(payload.version))
      : 1;
    const bundle = {
      symbol: sym,
      version,
      updated_at: updatedAt,
      items: payload.items,
      avwap_anchors: payload.avwap_anchors,
    };
    await env.WARROOM_KV.put(kvKey, JSON.stringify(bundle));
    return jsonResp({
      ok: true,
      symbol: sym,
      updated_at: updatedAt,
      count: bundle.items.length,
    }, 200, 0);
  }

  return jsonResp({ ok: false, error: "Method not allowed" }, 405, 0);
}

function getHktDateParts(ms = Date.now()) {
  const shifted = new Date(ms + 8 * 3600 * 1000);
  const iso = shifted.toISOString();
  return {
    dateStr: iso.slice(0, 10),
    hhmm: iso.slice(11, 16),
    hh: shifted.getUTCHours(),
    mm: shifted.getUTCMinutes(),
    minsFromMidnight: shifted.getUTCHours() * 60 + shifted.getUTCMinutes(),
    formatted: `${iso.slice(0, 10)} ${iso.slice(11, 19)} HKT`,
  };
}

function isInHktQuietHours(nowMs, startHHMM, endHHMM) {
  const sMatch = HHMM_RE.exec(String(startHHMM || "").trim());
  const eMatch = HHMM_RE.exec(String(endHHMM || "").trim());
  if (!sMatch || !eMatch) return false;
  const startMin = Number(sMatch[1]) * 60 + Number(sMatch[2]);
  const endMin = Number(eMatch[1]) * 60 + Number(eMatch[2]);
  if (startMin === endMin) return false;
  const curMin = getHktDateParts(nowMs).minsFromMidnight;
  if (startMin < endMin) {
    return curMin >= startMin && curMin < endMin;
  }
  return curMin >= startMin || curMin < endMin;
}

function toBool(val, fallback = false) {
  if (typeof val === "boolean") return val;
  if (val === undefined || val === null) return fallback;
  if (val === 1 || val === "1" || val === "true") return true;
  if (val === 0 || val === "0" || val === "false") return false;
  return Boolean(val);
}

function defaultPushSettings(updatedAt = "") {
  return {
    version: 1,
    updated_at: updatedAt,
    mute_all: false,
    quiet_hours_enabled: false,
    quiet_start_hkt: "05:00",
    quiet_end_hkt: "08:30",
    topics: {
      orb: true,
      stop: true,
      pending: true,
      report: true,
      gate: true,
      engine: true,
      price: true,
    },
    telegram_enabled: true,
  };
}

function mergePushSettings(raw) {
  const def = defaultPushSettings("");
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return def;
  const topics = { ...def.topics };
  if (raw.topics && typeof raw.topics === "object" && !Array.isArray(raw.topics)) {
    for (const t of PUSH_TOPICS) {
      if (Object.prototype.hasOwnProperty.call(raw.topics, t)) {
        topics[t] = toBool(raw.topics[t], true);
      }
    }
  }
  const startRaw = typeof raw.quiet_start_hkt === "string" ? raw.quiet_start_hkt.trim() : "";
  const endRaw = typeof raw.quiet_end_hkt === "string" ? raw.quiet_end_hkt.trim() : "";
  return {
    version: 1,
    updated_at: typeof raw.updated_at === "string" ? raw.updated_at : "",
    mute_all: toBool(raw.mute_all, false),
    quiet_hours_enabled: toBool(raw.quiet_hours_enabled, false),
    quiet_start_hkt: HHMM_RE.test(startRaw) ? startRaw : def.quiet_start_hkt,
    quiet_end_hkt: HHMM_RE.test(endRaw) ? endRaw : def.quiet_end_hkt,
    topics,
    telegram_enabled: toBool(raw.telegram_enabled, def.telegram_enabled),
  };
}

async function readJsonBodyLimited(request, maxBytes) {
  const contentLength = Number(request.headers.get("Content-Length") || 0);
  if (contentLength > maxBytes) {
    return { ok: false, status: 413, error: `Payload too large (max ${Math.floor(maxBytes / 1024)} KB)` };
  }
  const bodyText = await request.text();
  const byteLen = new TextEncoder().encode(bodyText).byteLength;
  if (byteLen > maxBytes) {
    return { ok: false, status: 413, error: `Payload too large (max ${Math.floor(maxBytes / 1024)} KB)` };
  }
  let payload;
  try {
    payload = JSON.parse(bodyText);
  } catch (_) {
    return { ok: false, status: 400, error: "Invalid JSON body" };
  }
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    return { ok: false, status: 400, error: "Body must be a JSON object" };
  }
  return { ok: true, payload };
}

async function readPushSettings(env) {
  if (!env || !env.WARROOM_KV) return defaultPushSettings("");
  try {
    const raw = await env.WARROOM_KV.get(PUSH_SETTINGS_KEY, { type: "text" });
    if (!raw) return defaultPushSettings("");
    return mergePushSettings(JSON.parse(raw));
  } catch (_) {
    return defaultPushSettings("");
  }
}

async function readPushInbox(env) {
  if (!env || !env.WARROOM_KV) return { head_seq: 0, items: [] };
  try {
    const raw = await env.WARROOM_KV.get(PUSH_INBOX_KEY, { type: "text" });
    if (!raw) return { head_seq: 0, items: [] };
    const parsed = JSON.parse(raw);
    const items = Array.isArray(parsed && parsed.items) ? parsed.items : [];
    const maxItemSeq = items.reduce((mx, it) => Math.max(mx, Number((it && it.seq) || 0)), 0);
    const headSeq = Math.max(Number((parsed && parsed.head_seq) || 0) || 0, maxItemSeq);
    return { head_seq: headSeq, items };
  } catch (_) {
    return { head_seq: 0, items: [] };
  }
}

function sanitizePublicInboxItem(item) {
  return {
    seq: Number(item.seq || 0),
    id: String(item.id || ""),
    topic: String(item.topic || ""),
    title: String(item.title || ""),
    body: String(item.body || ""),
    symbol: item.symbol ? String(item.symbol).toUpperCase() : null,
    severity: PUSH_SEVERITIES.has(item.severity) ? item.severity : "info",
    created_at_hkt: String(item.created_at_hkt || ""),
    created_ms: Number(item.created_ms || 0),
  };
}

async function readPriceAlerts(env) {
  if (!env || !env.WARROOM_KV) return { version: 1, updated_at: "", items: [] };
  try {
    const raw = await env.WARROOM_KV.get(PUSH_ALERTS_KEY, { type: "text" });
    if (!raw) return { version: 1, updated_at: "", items: [] };
    const parsed = JSON.parse(raw);
    return {
      version: 1,
      updated_at: typeof (parsed && parsed.updated_at) === "string" ? parsed.updated_at : "",
      items: Array.isArray(parsed && parsed.items) ? parsed.items : [],
    };
  } catch (_) {
    return { version: 1, updated_at: "", items: [] };
  }
}

function base64UrlEncodeBytes(bytes) {
  let bin = "";
  for (let i = 0; i < bytes.length; i++) {
    bin += String.fromCharCode(bytes[i]);
  }
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

function base64UrlEncodeJson(obj) {
  return base64UrlEncodeBytes(new TextEncoder().encode(JSON.stringify(obj)));
}

function pemToArrayBuffer(pem) {
  const cleaned = String(pem || "")
    .replace(/\\n/g, "\n")
    .replace(/-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/g, "")
    .replace(/-----END [A-Z0-9 ]*PRIVATE KEY-----/g, "")
    .replace(/\s+/g, "");
  const bin = atob(cleaned);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) {
    bytes[i] = bin.charCodeAt(i);
  }
  return bytes.buffer;
}

async function getFcmAccessToken(sa, nowMs = Date.now()) {
  const cacheKey = `${sa.client_email}:${sa.project_id}`;
  if (_fcmTokenCache.cacheKey === cacheKey && _fcmTokenCache.accessToken && nowMs < _fcmTokenCache.expiresAtMs) {
    return _fcmTokenCache.accessToken;
  }

  const nowSec = Math.floor(nowMs / 1000);
  const headerB64 = base64UrlEncodeJson({ alg: "RS256", typ: "JWT" });
  const claimB64 = base64UrlEncodeJson({
    iss: sa.client_email,
    scope: FCM_SCOPE,
    aud: GOOGLE_OAUTH_TOKEN_URL,
    iat: nowSec,
    exp: nowSec + 3600,
  });
  const signingInput = `${headerB64}.${claimB64}`;

  const cryptoKey = await crypto.subtle.importKey(
    "pkcs8",
    pemToArrayBuffer(sa.private_key),
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" },
    false,
    ["sign"]
  );
  const sigBuf = await crypto.subtle.sign(
    "RSASSA-PKCS1-v1_5",
    cryptoKey,
    new TextEncoder().encode(signingInput)
  );
  const jwt = `${signingInput}.${base64UrlEncodeBytes(new Uint8Array(sigBuf))}`;

  const tokenBody = new URLSearchParams({
    grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer",
    assertion: jwt,
  }).toString();

  const tokenRes = await fetch(GOOGLE_OAUTH_TOKEN_URL, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: tokenBody,
  });
  if (!tokenRes || !tokenRes.ok) return null;

  const tokenData = await tokenRes.json();
  const accessToken = tokenData && typeof tokenData.access_token === "string" ? tokenData.access_token : "";
  if (!accessToken) return null;

  const expiresInSec = Number((tokenData && tokenData.expires_in) || 3600);
  const ttlMs = Math.min(Math.max(60, expiresInSec - 60) * 1000, FCM_TOKEN_CACHE_MAX_MS);
  _fcmTokenCache = {
    cacheKey,
    accessToken,
    expiresAtMs: nowMs + ttlMs,
  };
  return accessToken;
}

async function sendFcmTopicMessage(env, item, nowMs = Date.now()) {
  if (!env || !env.FIREBASE_SERVICE_ACCOUNT_JSON) return false;
  try {
    const rawSa = env.FIREBASE_SERVICE_ACCOUNT_JSON;
    const sa = typeof rawSa === "string" ? JSON.parse(rawSa) : rawSa;
    if (!sa || !sa.project_id || !sa.client_email || !sa.private_key) return false;

    const accessToken = await getFcmAccessToken(sa, nowMs);
    if (!accessToken) return false;

    const fcmUrl = `https://fcm.googleapis.com/v1/projects/${encodeURIComponent(sa.project_id)}/messages:send`;
    const res = await fetch(fcmUrl, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        message: {
          topic: `warroom_${item.topic}`,
          notification: {
            title: item.title,
            body: item.body,
          },
          data: {
            seq: String(item.seq),
            id: String(item.id),
            topic: String(item.topic),
            symbol: item.symbol ? String(item.symbol) : "",
            severity: String(item.severity),
            created_at_hkt: String(item.created_at_hkt),
            created_ms: String(item.created_ms),
          },
          android: {
            priority: item.severity === "critical" ? "high" : "normal",
            notification: {
              channel_id: `warroom_${item.topic}`,
              sound: "default",
            },
          },
        },
      }),
    });
    if (res && res.status === 401) {
      _fcmTokenCache = { cacheKey: "", accessToken: "", expiresAtMs: 0 };
    }
    return Boolean(res && res.ok);
  } catch (_) {
    return false;
  }
}

async function sendTelegramPush(env, item) {
  if (!env || !env.TG_BOT_TOKEN || !env.TG_CHAT_ID) return false;
  try {
    const prefix = item.severity === "critical"
      ? "🚨"
      : (item.severity === "warn" ? "⚠️" : (item.severity === "success" ? "✅" : "🔔"));
    const header = item.symbol
      ? `${prefix} [${item.topic.toUpperCase()} · ${item.symbol}] ${item.title}`
      : `${prefix} [${item.topic.toUpperCase()}] ${item.title}`;
    const text = `${header}\n${item.body}\n(${item.created_at_hkt})`;
    const tgRes = await fetch(`https://api.telegram.org/bot${env.TG_BOT_TOKEN}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        chat_id: env.TG_CHAT_ID,
        text,
        disable_web_page_preview: true,
      }),
    });
    return Boolean(tgRes && tgRes.ok);
  } catch (_) {
    return false;
  }
}

async function dispatchPushNotification(env, input, nowMs = Date.now()) {
  if (!input || typeof input !== "object" || Array.isArray(input)) {
    return { ok: false, status: 400, error: "Body must be a JSON object" };
  }
  const topic = String(input.topic || "").trim().toLowerCase();
  if (!PUSH_TOPIC_SET.has(topic)) {
    return { ok: false, status: 400, error: `Invalid topic (expected one of ${PUSH_TOPICS.join(", ")})` };
  }
  const title = typeof input.title === "string" ? input.title.trim() : "";
  const body = typeof input.body === "string" ? input.body.trim() : "";
  if (!title || !body) {
    return { ok: false, status: 400, error: "title and body must be non-empty strings" };
  }
  const severity = input.severity === undefined || input.severity === null || input.severity === ""
    ? "info"
    : String(input.severity).trim().toLowerCase();
  if (!PUSH_SEVERITIES.has(severity)) {
    return { ok: false, status: 400, error: "Invalid severity (expected info, warn, critical, or success)" };
  }

  const symbolRaw = typeof input.symbol === "string" ? input.symbol.trim().toUpperCase() : "";
  const symbol = symbolRaw ? symbolRaw.slice(0, 12) : null;
  const idempotencyKey = typeof input.idempotency_key === "string" ? input.idempotency_key.trim().slice(0, 128) : "";
  const forceTest = input.force_test === true;
  const ephemeral = input.ephemeral === true;
  const createdAtHkt = getHktDateParts(nowMs).formatted;

  const settings = await readPushSettings(env);
  if (!forceTest) {
    if (settings.mute_all === true) {
      return { ok: true, delivered: false, suppressed: true, reason: "mute_all", item: null, fcm_sent: false, telegram_sent: false };
    }
    if (settings.topics[topic] === false) {
      return { ok: true, delivered: false, suppressed: true, reason: "topic_disabled", item: null, fcm_sent: false, telegram_sent: false };
    }
    if (settings.quiet_hours_enabled === true && isInHktQuietHours(nowMs, settings.quiet_start_hkt, settings.quiet_end_hkt)) {
      return { ok: true, delivered: false, suppressed: true, reason: "quiet_hours", item: null, fcm_sent: false, telegram_sent: false };
    }
  }

  if (ephemeral) {
    return {
      ok: true,
      delivered: true,
      suppressed: false,
      reason: "ephemeral_selftest",
      item: {
        seq: 0,
        id: `ephemeral-${nowMs}`,
        topic,
        title,
        body,
        symbol,
        severity,
        created_at_hkt: createdAtHkt,
        created_ms: nowMs,
      },
      fcm_sent: false,
      telegram_sent: false,
    };
  }

  if (!env || !env.WARROOM_KV) {
    return { ok: false, status: 500, error: "Missing WARROOM_KV binding" };
  }

  const inbox = await readPushInbox(env);
  if (idempotencyKey) {
    const existing = inbox.items.find(
      (it) => it && ((it.idempotency_key && it.idempotency_key === idempotencyKey) || it.id === idempotencyKey)
    );
    if (existing) {
      return {
        ok: true,
        delivered: false,
        suppressed: true,
        reason: "duplicate",
        item: sanitizePublicInboxItem(existing),
        fcm_sent: false,
        telegram_sent: false,
      };
    }
  }

  const seq = (Number(inbox.head_seq) || 0) + 1;
  const storedItem = {
    seq,
    id: `n-${nowMs}-${seq}`,
    topic,
    title,
    body,
    symbol,
    severity,
    created_at_hkt: createdAtHkt,
    created_ms: nowMs,
  };
  if (idempotencyKey) {
    storedItem.idempotency_key = idempotencyKey;
  }

  const nextItems = inbox.items.concat([storedItem]).slice(-PUSH_INBOX_MAX_ITEMS);
  await env.WARROOM_KV.put(PUSH_INBOX_KEY, JSON.stringify({ head_seq: seq, items: nextItems }));

  const publicItem = sanitizePublicInboxItem(storedItem);
  const fcmPromise = env.FIREBASE_SERVICE_ACCOUNT_JSON
    ? sendFcmTopicMessage(env, publicItem, nowMs)
    : Promise.resolve(false);
  const tgPromise = settings.telegram_enabled && env.TG_BOT_TOKEN && env.TG_CHAT_ID
    ? sendTelegramPush(env, publicItem)
    : Promise.resolve(false);
  const [fcmSent, telegramSent] = await Promise.all([fcmPromise, tgPromise]);

  return {
    ok: true,
    delivered: true,
    suppressed: false,
    reason: null,
    item: publicItem,
    fcm_sent: fcmSent,
    telegram_sent: telegramSent,
  };
}

async function handleNotifySettingsRoute(request, env) {
  if (!env || !env.WARROOM_KV) {
    return jsonResp({ ok: false, error: "Missing WARROOM_KV binding" }, 500, 0);
  }
  if (request.method === "GET") {
    const data = await readPushSettings(env);
    return jsonResp({
      ok: true,
      data,
      fcm_configured: Boolean(env.FIREBASE_SERVICE_ACCOUNT_JSON),
      telegram_configured: Boolean(env.TG_BOT_TOKEN && env.TG_CHAT_ID),
    }, 200, 0);
  }
  if (request.method === "PUT") {
    const parsed = await readJsonBodyLimited(request, MAX_PUSH_BODY_BYTES);
    if (!parsed.ok) {
      return jsonResp({ ok: false, error: parsed.error }, parsed.status, 0);
    }
    const payload = parsed.payload;
    const current = await readPushSettings(env);

    let quietStart = current.quiet_start_hkt;
    if (payload.quiet_start_hkt !== undefined) {
      if (typeof payload.quiet_start_hkt !== "string" || !HHMM_RE.test(payload.quiet_start_hkt.trim())) {
        return jsonResp({ ok: false, error: "quiet_start_hkt must be HH:MM (24h)" }, 400, 0);
      }
      quietStart = payload.quiet_start_hkt.trim();
    }
    let quietEnd = current.quiet_end_hkt;
    if (payload.quiet_end_hkt !== undefined) {
      if (typeof payload.quiet_end_hkt !== "string" || !HHMM_RE.test(payload.quiet_end_hkt.trim())) {
        return jsonResp({ ok: false, error: "quiet_end_hkt must be HH:MM (24h)" }, 400, 0);
      }
      quietEnd = payload.quiet_end_hkt.trim();
    }

    const topics = { ...current.topics };
    if (payload.topics !== undefined) {
      if (!payload.topics || typeof payload.topics !== "object" || Array.isArray(payload.topics)) {
        return jsonResp({ ok: false, error: "topics must be a JSON object" }, 400, 0);
      }
      for (const t of PUSH_TOPICS) {
        if (Object.prototype.hasOwnProperty.call(payload.topics, t)) {
          topics[t] = toBool(payload.topics[t], topics[t]);
        }
      }
    }

    const updatedAt = new Date().toISOString();
    const saved = {
      version: 1,
      updated_at: updatedAt,
      mute_all: payload.mute_all !== undefined ? toBool(payload.mute_all, current.mute_all) : current.mute_all,
      quiet_hours_enabled: payload.quiet_hours_enabled !== undefined
        ? toBool(payload.quiet_hours_enabled, current.quiet_hours_enabled)
        : current.quiet_hours_enabled,
      quiet_start_hkt: quietStart,
      quiet_end_hkt: quietEnd,
      topics,
      telegram_enabled: payload.telegram_enabled !== undefined
        ? toBool(payload.telegram_enabled, current.telegram_enabled)
        : current.telegram_enabled,
    };
    await env.WARROOM_KV.put(PUSH_SETTINGS_KEY, JSON.stringify(saved));
    return jsonResp({ ok: true, data: saved, updated_at: updatedAt }, 200, 0);
  }
  return jsonResp({ ok: false, error: "Method not allowed" }, 405, 0);
}

async function handleNotifyRoute(request, env) {
  if (request.method !== "POST") {
    return jsonResp({ ok: false, error: "Method not allowed" }, 405, 0);
  }
  const parsed = await readJsonBodyLimited(request, MAX_PUSH_BODY_BYTES);
  if (!parsed.ok) {
    return jsonResp({ ok: false, error: parsed.error }, parsed.status, 0);
  }
  const result = await dispatchPushNotification(env, parsed.payload, Date.now());
  if (!result.ok) {
    return jsonResp({ ok: false, error: result.error }, result.status || 400, 0);
  }
  return jsonResp(result, 200, 0);
}

async function handleNotifyInboxRoute(url, env) {
  if (!env || !env.WARROOM_KV) {
    return jsonResp({ ok: false, error: "Missing WARROOM_KV binding" }, 500, 0);
  }
  const sinceRaw = Number.parseInt(url.searchParams.get("since") || "0", 10);
  const since = Number.isFinite(sinceRaw) && sinceRaw > 0 ? sinceRaw : 0;
  const limitRaw = Number.parseInt(url.searchParams.get("limit") || "50", 10);
  const limit = Number.isFinite(limitRaw) && limitRaw > 0
    ? Math.min(limitRaw, PUSH_INBOX_MAX_ITEMS)
    : 50;

  const inbox = await readPushInbox(env);
  const items = inbox.items
    .filter((it) => it && Number(it.seq || 0) > since)
    .sort((a, b) => Number(a.seq || 0) - Number(b.seq || 0))
    .slice(0, limit)
    .map(sanitizePublicInboxItem);

  return jsonResp({ ok: true, head_seq: inbox.head_seq, items }, 200, 0);
}

async function handleAlertsRoute(request, env) {
  if (!env || !env.WARROOM_KV) {
    return jsonResp({ ok: false, error: "Missing WARROOM_KV binding" }, 500, 0);
  }
  if (request.method === "GET") {
    const bundle = await readPriceAlerts(env);
    return jsonResp({ ok: true, data: bundle }, 200, 0);
  }
  if (request.method === "PUT") {
    const parsed = await readJsonBodyLimited(request, MAX_PUSH_BODY_BYTES);
    if (!parsed.ok) {
      return jsonResp({ ok: false, error: parsed.error }, parsed.status, 0);
    }
    const payload = parsed.payload;
    if (!Array.isArray(payload.items)) {
      return jsonResp({ ok: false, error: "items must be an array" }, 400, 0);
    }
    if (payload.items.length > PUSH_ALERTS_MAX_ITEMS) {
      return jsonResp({ ok: false, error: `Too many alerts (max ${PUSH_ALERTS_MAX_ITEMS})` }, 400, 0);
    }
    const nowMs = Date.now();
    const hktNow = getHktDateParts(nowMs).formatted;
    const sanitized = [];
    for (let i = 0; i < payload.items.length; i++) {
      const raw = payload.items[i];
      if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
        return jsonResp({ ok: false, error: `Invalid alert item at index ${i}` }, 400, 0);
      }
      const symbol = String(raw.symbol || "").trim().toUpperCase();
      if (!ALERT_SYM_RE.test(symbol)) {
        return jsonResp({ ok: false, error: `Invalid alert symbol at index ${i}` }, 400, 0);
      }
      const condition = String(raw.condition || "").trim().toLowerCase();
      if (condition !== "gte" && condition !== "lte") {
        return jsonResp({ ok: false, error: `Invalid alert condition at index ${i} (expected gte or lte)` }, 400, 0);
      }
      const targetPrice = Number(raw.target_price);
      if (!Number.isFinite(targetPrice) || targetPrice <= 0) {
        return jsonResp({ ok: false, error: `Invalid target_price at index ${i} (must be > 0)` }, 400, 0);
      }
      const id = typeof raw.id === "string" && raw.id.trim()
        ? raw.id.trim().slice(0, 80)
        : `al-${nowMs}-${i}`;
      const note = typeof raw.note === "string" ? raw.note.trim().slice(0, 200) : "";
      const enabled = raw.enabled === undefined ? true : toBool(raw.enabled, true);
      const triggered = raw.triggered === undefined ? false : toBool(raw.triggered, false);
      const triggeredAtHkt = triggered && typeof raw.triggered_at_hkt === "string" && raw.triggered_at_hkt.trim()
        ? raw.triggered_at_hkt.trim()
        : null;
      const rawTrigPx = raw.triggered_price;
      const triggeredPrice = triggered && rawTrigPx !== null && rawTrigPx !== undefined
        && Number.isFinite(Number(rawTrigPx)) && Number(rawTrigPx) > 0
        ? +Number(rawTrigPx).toFixed(4)
        : null;
      const createdAtHkt = typeof raw.created_at_hkt === "string" && raw.created_at_hkt.trim()
        ? raw.created_at_hkt.trim()
        : hktNow;

      sanitized.push({
        id,
        symbol,
        condition,
        target_price: +targetPrice.toFixed(4),
        note,
        enabled,
        triggered,
        triggered_at_hkt: triggeredAtHkt,
        triggered_price: triggeredPrice,
        created_at_hkt: createdAtHkt,
      });
    }

    const updatedAt = new Date(nowMs).toISOString();
    const bundle = {
      version: 1,
      updated_at: updatedAt,
      items: sanitized,
    };
    await env.WARROOM_KV.put(PUSH_ALERTS_KEY, JSON.stringify(bundle));
    return jsonResp({ ok: true, data: bundle, updated_at: updatedAt, count: sanitized.length }, 200, 0);
  }
  return jsonResp({ ok: false, error: "Method not allowed" }, 405, 0);
}

async function fetchJsonWithTimeout(url, timeoutMs = 8000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, {
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
    if (!res || !res.ok) return null;
    return await res.json();
  } catch (_) {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

async function fetchSnapshotPricesMap(symbols, apiKey) {
  const prices = {};
  if (!Array.isArray(symbols) || !symbols.length || !apiKey) return prices;
  for (let i = 0; i < symbols.length; i += 45) {
    const batch = symbols.slice(i, i + 45);
    try {
      const snap = await fetchMassive(
        `/v2/snapshot/locale/us/markets/stocks/tickers?tickers=${encodeURIComponent(batch.join(","))}`,
        apiKey
      );
      for (const t of (snap && snap.tickers) || []) {
        const sym = String((t && t.ticker) || "").trim().toUpperCase();
        const px = resolveSnapshotPrice(t, 0);
        if (sym && px > 0) prices[sym] = px;
      }
    } catch (_) {}
  }
  return prices;
}

async function runPushAlertMonitorCron(env, nowMs = Date.now()) {
  if (!env || !env.WARROOM_KV) return { ok: false, skipped: "NO_WARROOM_KV" };

  const hkt = getHktDateParts(nowMs);
  const et = getEtClockInfo(new Date(nowMs));
  const summaryEvents = [];
  let alertsTriggered = 0;
  let stopsTriggered = 0;
  let pendingTriggered = 0;

  const [alertsBundle, paperData, summaryData, lastSummaryRaw] = await Promise.all([
    readPriceAlerts(env),
    fetchJsonWithTimeout(PAPER_TRADE_JSON_URL, 8000),
    fetchJsonWithTimeout(SUMMARY_JSON_URL, 8000),
    env.WARROOM_KV.get(PUSH_LAST_SUMMARY_KEY, { type: "text" }).catch(() => null),
  ]);

  if (summaryData && typeof summaryData === "object") {
    const latestDate = String(summaryData.latest_date || "").trim();
    const verdict = String(((summaryData.trading_system_gates || {}).verdict_v24) || "").trim().toUpperCase();
    let prevState = null;
    if (lastSummaryRaw) {
      try { prevState = JSON.parse(lastSummaryRaw); } catch (_) { prevState = null; }
    }
    if (!prevState || typeof prevState !== "object") {
      if (latestDate || verdict) {
        await env.WARROOM_KV.put(PUSH_LAST_SUMMARY_KEY, JSON.stringify({
          latest_date: latestDate,
          verdict_v24: verdict,
          updated_at: new Date(nowMs).toISOString(),
        }));
      }
    } else {
      let stateChanged = false;
      const prevDate = String(prevState.latest_date || "").trim();
      const prevVerdict = String(prevState.verdict_v24 || "").trim().toUpperCase();
      if (latestDate && latestDate !== prevDate) {
        stateChanged = true;
        summaryEvents.push("report");
        await dispatchPushNotification(env, {
          topic: "report",
          title: `盤後日報已更新 (${latestDate})`,
          body: verdict ? `最新戰報已發佈，GATE-08：${verdict}` : `最新美股動能日報已發佈 (${latestDate})。`,
          severity: "success",
          idempotency_key: `report:${latestDate}`,
        }, nowMs);
      }
      if (verdict && verdict !== prevVerdict) {
        stateChanged = true;
        summaryEvents.push("gate");
        const gateSeverity = verdict === "HARD_LOCK" ? "critical" : (verdict === "OPEN" ? "success" : "warn");
        await dispatchPushNotification(env, {
          topic: "gate",
          title: `市場大閘轉燈：${prevVerdict || "N/A"} → ${verdict}`,
          body: `GATE-08 狀態已由 ${prevVerdict || "未知"} 轉為 ${verdict}${latestDate ? ` (${latestDate})` : ""}。`,
          severity: gateSeverity,
          idempotency_key: `gate:${latestDate || et.dateStr}:${prevVerdict}->${verdict}`,
        }, nowMs);
      }
      if (stateChanged) {
        await env.WARROOM_KV.put(PUSH_LAST_SUMMARY_KEY, JSON.stringify({
          latest_date: latestDate || prevDate,
          verdict_v24: verdict || prevVerdict,
          updated_at: new Date(nowMs).toISOString(),
        }));
      }
    }
  }

  const symSet = new Set();
  const alertItems = Array.isArray(alertsBundle.items) ? alertsBundle.items : [];
  for (const a of alertItems) {
    if (!a || a.enabled === false || a.triggered === true) continue;
    const sym = String(a.symbol || "").trim().toUpperCase();
    if (ALERT_SYM_RE.test(sym)) symSet.add(sym);
  }

  const trades = paperData && Array.isArray(paperData.trades) ? paperData.trades : [];
  const openTrades = [];
  const pendingTrades = [];
  for (const t of trades) {
    if (!t || typeof t !== "object") continue;
    const st = String(t.status || "").trim().toUpperCase();
    const sym = String(t.ticker || t.Ticker || t.symbol || "").trim().toUpperCase();
    if (!sym) continue;
    if (st === "OPEN") {
      openTrades.push(t);
      symSet.add(sym);
    } else if (st === "PENDING") {
      pendingTrades.push(t);
      symSet.add(sym);
    }
  }

  const pendingOrders = paperData && Array.isArray(paperData.pending_orders) ? paperData.pending_orders : [];
  const allPending = pendingOrders.concat(pendingTrades);
  for (const o of pendingOrders) {
    if (!o || typeof o !== "object") continue;
    const sym = String(o.ticker || o.Ticker || o.symbol || "").trim().toUpperCase();
    if (sym) symSet.add(sym);
  }

  const symbols = Array.from(symSet);
  const priceMap = symbols.length && env.MASSIVE_API_KEY
    ? await fetchSnapshotPricesMap(symbols, env.MASSIVE_API_KEY)
    : {};

  let alertsDirty = false;
  for (const a of alertItems) {
    if (!a || a.enabled === false || a.triggered === true) continue;
    const sym = String(a.symbol || "").trim().toUpperCase();
    const targetPx = Number(a.target_price || 0);
    const price = Number(priceMap[sym] || 0);
    if (!(price > 0 && targetPx > 0)) continue;
    const hit = a.condition === "gte" ? price >= targetPx : price <= targetPx;
    if (!hit) continue;

    a.triggered = true;
    a.triggered_at_hkt = hkt.formatted;
    a.triggered_price = +price.toFixed(4);
    alertsDirty = true;
    alertsTriggered++;

    const dirLabel = a.condition === "gte" ? "升穿" : "跌穿";
    const noteSuffix = a.note ? ` · ${a.note}` : "";
    await dispatchPushNotification(env, {
      topic: "price",
      symbol: sym,
      severity: "warn",
      title: `到價提醒：${sym} ${dirLabel} $${targetPx.toFixed(2)}`,
      body: `現價 $${price.toFixed(2)}${noteSuffix}`,
      idempotency_key: `price:${a.id}:${targetPx}:${Math.floor(nowMs / 60000)}`,
    }, nowMs);
  }
  if (alertsDirty) {
    alertsBundle.updated_at = new Date(nowMs).toISOString();
    await env.WARROOM_KV.put(PUSH_ALERTS_KEY, JSON.stringify(alertsBundle));
  }

  if (openTrades.length || allPending.length) {
    const dedupKvKey = `push:dedup:${et.dateStr}`;
    let dedupMap = {};
    try {
      const dedupRaw = await env.WARROOM_KV.get(dedupKvKey, { type: "text" });
      if (dedupRaw) {
        const parsed = JSON.parse(dedupRaw);
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) dedupMap = parsed;
      }
    } catch (_) {}
    let dedupDirty = false;

    for (const t of openTrades) {
      const sym = String(t.ticker || t.Ticker || t.symbol || "").trim().toUpperCase();
      const stopPrice = Number(t.current_stop || t.init_stop || 0);
      const price = Number(priceMap[sym] || 0);
      if (!(price > 0 && stopPrice > 0 && price <= stopPrice)) continue;
      const dedupKey = `stop:${sym}:${stopPrice}`;
      if (dedupMap[dedupKey]) continue;

      dedupMap[dedupKey] = hkt.formatted;
      dedupDirty = true;
      stopsTriggered++;
      await dispatchPushNotification(env, {
        topic: "stop",
        symbol: sym,
        severity: "critical",
        title: `止損警報：${sym} 跌穿 $${stopPrice.toFixed(2)}`,
        body: `模擬倉 ${sym} 現價 $${price.toFixed(2)} 已觸及或跌穿止損位 $${stopPrice.toFixed(2)}。`,
        idempotency_key: `${et.dateStr}:${dedupKey}`,
      }, nowMs);
    }

    for (const o of allPending) {
      if (!o || typeof o !== "object") continue;
      const sym = String(o.ticker || o.Ticker || o.symbol || "").trim().toUpperCase();
      const triggerPx = Number(o.buy_stop_price || o.Buy_Stop_Price || o.entry_price || o.trigger_price || o.pivot || 0);
      const price = Number(priceMap[sym] || 0);
      if (!(price > 0 && triggerPx > 0 && price >= triggerPx)) continue;
      const dedupKey = `pending:${sym}:${triggerPx}`;
      if (dedupMap[dedupKey]) continue;

      dedupMap[dedupKey] = hkt.formatted;
      dedupDirty = true;
      pendingTriggered++;
      await dispatchPushNotification(env, {
        topic: "pending",
        symbol: sym,
        severity: "warn",
        title: `掛單到價：${sym} 升穿 $${triggerPx.toFixed(2)}`,
        body: `模擬倉掛單 ${sym} 現價 $${price.toFixed(2)} 已達買入觸發價 $${triggerPx.toFixed(2)}。`,
        idempotency_key: `${et.dateStr}:${dedupKey}`,
      }, nowMs);
    }

    if (dedupDirty) {
      await env.WARROOM_KV.put(dedupKvKey, JSON.stringify(dedupMap), { expirationTtl: 7 * 86400 });
    }
  }

  return {
    ok: true,
    symbols_checked: symbols.length,
    summary_events: summaryEvents,
    alerts_triggered: alertsTriggered,
    stops_triggered: stopsTriggered,
    pending_triggered: pendingTriggered,
  };
}

export default {
  async fetch(request, env, ctx) {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    const url = new URL(request.url);
    const pathname = url.pathname;
    const isDrawingsRoute = pathname.startsWith("/drawings/");
    const isBarsRoute = pathname === "/bars";
    const isQuoteRoute = pathname === "/quote";
    const isNotifySettingsRoute = pathname === "/notify/settings";
    const isNotifyRoute = pathname === "/notify";
    const isNotifyInboxRoute = pathname === "/notify/inbox";
    const isAlertsRoute = pathname === "/alerts";

    if (request.method !== "GET" && request.method !== "PUT" && request.method !== "POST") {
      return jsonResp({ ok: false, error: "Method not allowed" }, 405, 0);
    }
    if (request.method === "PUT" && !isDrawingsRoute && !isNotifySettingsRoute && !isAlertsRoute) {
      return jsonResp({ ok: false, error: "Method not allowed" }, 405, 0);
    }
    if (request.method === "POST" && !isNotifyRoute) {
      return jsonResp({ ok: false, error: "Method not allowed" }, 405, 0);
    }

    try {
      // Authenticated War Room App routes (check auth BEFORE any cache lookup or upstream call)
      if (isNotifySettingsRoute) {
        if (!isAuthorized(request, env)) {
          return jsonResp({ ok: false, error: "Unauthorized" }, 401, 0);
        }
        return await handleNotifySettingsRoute(request, env);
      }

      if (isNotifyRoute) {
        if (!isAuthorized(request, env)) {
          return jsonResp({ ok: false, error: "Unauthorized" }, 401, 0);
        }
        return await handleNotifyRoute(request, env);
      }

      if (isNotifyInboxRoute) {
        if (!isAuthorized(request, env)) {
          return jsonResp({ ok: false, error: "Unauthorized" }, 401, 0);
        }
        return await handleNotifyInboxRoute(url, env);
      }

      if (isAlertsRoute) {
        if (!isAuthorized(request, env)) {
          return jsonResp({ ok: false, error: "Unauthorized" }, 401, 0);
        }
        return await handleAlertsRoute(request, env);
      }

      if (isDrawingsRoute) {
        if (!isAuthorized(request, env)) {
          return jsonResp({ ok: false, error: "Unauthorized" }, 401, 0);
        }
        return await handleAppDrawingsRoute(request, url, env);
      }

      if (isQuoteRoute) {
        if (!isAuthorized(request, env)) {
          return jsonResp({ ok: false, error: "Unauthorized" }, 401, 0);
        }
        if (!env.MASSIVE_API_KEY) {
          return jsonResp({ ok: false, error: "Missing MASSIVE_API_KEY in Worker Secrets" }, 500, 0);
        }
        return await handleAppQuoteRoute(url, env.MASSIVE_API_KEY);
      }

      if (isBarsRoute) {
        if (!isAuthorized(request, env)) {
          return jsonResp({ ok: false, error: "Unauthorized" }, 401, 0);
        }
        if (!env.MASSIVE_API_KEY) {
          return jsonResp({ ok: false, error: "Missing MASSIVE_API_KEY in Worker Secrets" }, 500, 0);
        }
        const barTf = normalizeTf(url.searchParams.get("tf") || "1D");
        const skipBarCache = barTf === "1m" || barTf === "5m";
        const cacheKey = new Request(url.toString(), { method: "GET" });
        let cache = null;
        if (!skipBarCache) {
          try {
            cache = caches.default;
            const cached = await cache.match(cacheKey);
            if (cached) return cached;
          } catch (_) {}
        }
        const response = await handleAppBarsRoute(url, env.MASSIVE_API_KEY);
        if (cache && response.status === 200 && ctx && typeof ctx.waitUntil === "function") {
          try {
            ctx.waitUntil(cache.put(cacheKey, response.clone()));
          } catch (_) {}
        }
        return response;
      }

      // Public GitHub Pages routes (no app token required)
      const apiKey = env.MASSIVE_API_KEY;
      if (!apiKey) {
        return jsonResp({ error: "Missing MASSIVE_API_KEY in Worker Secrets" }, 500);
      }

      const mode = (url.searchParams.get("mode") || "").trim().toLowerCase();
      const cacheKey = new Request(url.toString(), { method: "GET" });
      let cache = null;
      if (mode !== "reclaim_radar" && mode !== "premarket_guard") {
        try {
          cache = caches.default;
          const cached = await cache.match(cacheKey);
          if (cached) return cached;
        } catch (_) {}
      }

      let response;
      if (mode === "pace") response = await handlePaceMode(url, apiKey);
      else if (mode === "live_ep") response = await handleLiveEpMode(apiKey);
      else if (mode === "live_breadth") response = await handleLiveBreadthMode(apiKey);
      else if (mode === "peers") response = await handlePeersMode(url, apiKey);
      else if (mode === "reclaim_radar") response = await handleReclaimRadarMode(url, env);
      else if (mode === "premarket_guard") response = await handlePremarketGuardMode(url, apiKey);
      else if (mode === "xray") response = await handleXrayMode(url, apiKey);
      else response = await handleDefaultBars(url, apiKey);

      if (cache && response.status === 200 && ctx && typeof ctx.waitUntil === "function") {
        try {
          ctx.waitUntil(cache.put(cacheKey, response.clone()));
        } catch (_) {}
      }
      return response;
    } catch (err) {
      return jsonResp({ ok: false, error: err && err.message ? err.message : "Worker Proxy Error" }, 502, 0);
    }
  },
  async scheduled(event, env, ctx) {
    const cronExpr = String((event && event.cron) || "").trim();
    if (cronExpr === "* 13-21 * * 1-5") {
      const monitorJob = runPushAlertMonitorCron(env);
      if (ctx && typeof ctx.waitUntil === "function") {
        ctx.waitUntil(monitorJob);
      } else {
        await monitorJob;
      }
      return;
    }
    if (!env.MASSIVE_API_KEY) return;
    const et = getEtClockInfo();
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: "America/New_York",
      weekday: "short",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).formatToParts(new Date());
    const getP = (t) => (parts.find((p) => p.type === t) || {}).value || "";
    const wd = getP("weekday");
    if (wd === "Sat" || wd === "Sun") return;
    const hr = Number(getP("hour")) % 24;
    const mn = Number(getP("minute"));
    const curMin = hr * 60 + mn;
    const halfDay = isUsHalfDayEt(et.dateStr);
    const screenerRepo = env.SCREENER_REPO || "logg1314/qm-screener-auto";

    const tasks = [];
    if (curMin >= 537 && curMin <= 545) {
      // 09:00 ET (22:00 HKT winter / 21:00 HKT summer)
      tasks.push(dispatchGithubWorkflow(env, screenerRepo, "intraday_combat_sessions.yml", { phase: "premarket" }));
    } else if (curMin >= 582 && curMin <= 590) {
      // 09:45 ET (22:45 HKT winter / 21:45 HKT summer)
      tasks.push(dispatchGithubWorkflow(env, screenerRepo, "intraday_combat_sessions.yml", { phase: "opening_orb" }));
    } else if (curMin >= 936 && curMin <= 945) {
      // 15:40 ET (or half-day handled separately) -> Worker radar + unified combat session feed
      const dummyUrl = new URL("https://massive-proxy.local/?mode=reclaim_radar");
      tasks.push(handleReclaimRadarMode(dummyUrl, env));
      tasks.push(dispatchGithubWorkflow(env, screenerRepo, "intraday_combat_sessions.yml", { phase: "reclaim_close" }));
    } else if (halfDay && curMin >= 756 && curMin <= 765) {
      // 12:40 ET on US half-days
      tasks.push(dispatchGithubWorkflow(env, screenerRepo, "intraday_combat_sessions.yml", { phase: "reclaim_close" }));
    } else if ((halfDay && curMin >= 813 && curMin <= 822) || (!halfDay && curMin >= 993 && curMin <= 1002)) {
      // 16:36 ET (or 13:36 ET on US half-days)
      tasks.push(dispatchGithubWorkflow(env, screenerRepo, "daily_qm_screener.yml", { setup_style: "qm_default", run_mode: "live" }));
    } else {
      const cronExpr = String((event && event.cron) || "");
      const isMultiHourDstCron = cronExpr.includes(",");
      if (!isMultiHourDstCron) {
        // Legacy single-cron fallback only
        const dummyUrl = new URL("https://massive-proxy.local/?mode=reclaim_radar");
        tasks.push(handleReclaimRadarMode(dummyUrl, env));
      }
    }

    const runAll = Promise.allSettled(tasks);
    if (ctx && typeof ctx.waitUntil === "function") {
      ctx.waitUntil(runAll);
    } else {
      await runAll;
    }
  },
};
