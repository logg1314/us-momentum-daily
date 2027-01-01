/**
 * TACTICAL WAR ROOM V5.6 — Cloudflare Worker Massive API Proxy (v6)
 *
 * Security: Never hardcode API keys or tokens here! Set secrets in Cloudflare Worker:
 *   - `MASSIVE_API_KEY`: Massive API key
 *   - `WARROOM_APP_TOKEN`: Shared app bearer token for /bars, /quote, /drawings/:sym
 *   - `WARROOM_KV`: KV namespace binding for drawing bundle sync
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
 */

const MASSIVE_BASE = "https://api.massive.com";
const SYM_RE = /^[A-Z0-9.\-]{1,12}$/;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const MAX_DRAWING_BODY_BYTES = 256 * 1024;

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

    if (request.method !== "GET" && request.method !== "PUT") {
      return jsonResp({ ok: false, error: "Method not allowed" }, 405, 0);
    }
    if (request.method === "PUT" && !isDrawingsRoute) {
      return jsonResp({ ok: false, error: "Method not allowed" }, 405, 0);
    }

    try {
      // Authenticated War Room App routes (check auth BEFORE any cache lookup or upstream call)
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
