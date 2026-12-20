/**
 * TACTICAL WAR ROOM V5.6 — Cloudflare Worker Massive API Proxy (v6)
 *
 * Security: Never hardcode API keys here! Set `MASSIVE_API_KEY` in Cloudflare Dashboard:
 * Workers & Pages -> massive-proxy -> Settings -> Variables and Secrets -> Add Secret.
 *
 * Supported Query Modes:
 *   1) Default bars:   ?ticker=NVDA&tf=1D (supports 1D, 1H, 15m, 5m; preserves vw & n)
 *   2) Pace RVOL:      ?mode=pace&tickers=NVDA,PLTR,ASTS
 *   3) Live EP & ORB:  ?mode=live_ep
 *   4) Live Breadth:   ?mode=live_breadth
 *   5) Peer Chain:     ?mode=peers&ticker=NVDA
 */

const MASSIVE_BASE = "https://api.massive.com";

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Authorization",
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

  if (tf === "1H") {
    const fromD = isoDateDaysAgo(75);
    const data = await fetchMassive(
      `/v2/aggs/ticker/${encodeURIComponent(sym)}/range/1/hour/${fromD}/${today}?adjusted=true&sort=asc&limit=800`,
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
    return jsonResp({ ticker: sym, tf: "1H", "1H": bars }, 200, 20);
  }

  // Default 1D (5Y daily + live session day-bar merge when market open)
  const fromD = isoDateDaysAgo(1825);
  const aggPromise = fetchMassive(
    `/v2/aggs/ticker/${encodeURIComponent(sym)}/range/1/day/${fromD}/${today}?adjusted=true&sort=asc&limit=5000`,
    apiKey
  );
  const snapPromise = etInfo.isTradingHours
    ? fetchMassive(`/v2/snapshot/locale/us/market/stocks/tickers/${encodeURIComponent(sym)}`, apiKey).catch(() => null)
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
      close: +Number((snapTicker.lastTrade && snapTicker.lastTrade.p) || snapTicker.day.c || snapTicker.day.o).toFixed(4),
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
    `/v2/snapshot/locale/us/market/stocks/tickers?tickers=${encodeURIComponent(rawList.join(","))}`,
    apiKey
  );

  const results = {};
  for (const item of (data.tickers || [])) {
    const sym = String(item.ticker || "").toUpperCase();
    const day = item.day || {};
    const prev = item.prevDay || {};
    const lastP = (item.lastTrade && item.lastTrade.p) || day.c || prev.c || 0;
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
  const gainersRes = await fetchMassive("/v2/snapshot/locale/us/market/stocks/gainers?include_otc=false", apiKey);
  const rawTickers = gainersRes.tickers || [];
  const filtered = rawTickers.filter((t) => {
    const sym = String(t.ticker || "").toUpperCase();
    if (!isLikelyCommonStock(sym)) return false;
    const day = t.day || {};
    const prev = t.prevDay || {};
    const price = Number((t.lastTrade && t.lastTrade.p) || day.c || 0);
    const vol = Number(day.v || 0);
    const chg = Number(t.todaysChangePerc || 0);
    const gap = prev.c > 0 && day.o > 0 ? ((day.o - prev.c) / prev.c) * 100 : chg;
    return price >= 5 && vol >= 80000 && (chg >= 5.5 || gap >= 5.0);
  }).slice(0, 12);

  const enriched = await Promise.all(filtered.map(async (t) => {
    const sym = String(t.ticker || "").toUpperCase();
    const day = t.day || {};
    const prev = t.prevDay || {};
    const price = Number((t.lastTrade && t.lastTrade.p) || day.c || 0);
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
  const data = await fetchMassive("/v2/snapshot/locale/us/market/stocks/tickers?include_otc=false", apiKey);
  const all = data.tickers || [];
  let up4 = 0, dn4 = 0, adv = 0, dec = 0, totalActive = 0;
  const pulseMap = {};
  const pulseSet = new Set(SECTOR_PULSE_SYMS);

  for (const t of all) {
    const sym = String(t.ticker || "").toUpperCase();
    const day = t.day || {};
    const price = Number((t.lastTrade && t.lastTrade.p) || day.c || 0);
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
      `/v2/snapshot/locale/us/market/stocks/tickers?tickers=${encodeURIComponent(peerSyms.join(","))}`,
      apiKey
    ).catch(() => ({ tickers: [] }));
    peers = (snap.tickers || []).map((t) => {
      const day = t.day || {};
      const price = Number((t.lastTrade && t.lastTrade.p) || day.c || (t.prevDay && t.prevDay.c) || 0);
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
  const snap = await fetchMassive(`/v2/snapshot/locale/us/market/stocks/tickers?tickers=${encodeURIComponent(syms.join(","))}`, env.MASSIVE_API_KEY);
  const qMap = {};
  for (const t of (snap.tickers || [])) {
    const day = t.day || {};
    const px = Number((t.lastTrade && t.lastTrade.p) || day.c || 0);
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

export default {
  async fetch(request, env, ctx) {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }
    if (request.method !== "GET") {
      return jsonResp({ error: "Method not allowed" }, 405);
    }

    const apiKey = env.MASSIVE_API_KEY;
    if (!apiKey) {
      return jsonResp({ error: "Missing MASSIVE_API_KEY in Worker Secrets" }, 500);
    }

    const url = new URL(request.url);
    const mode = (url.searchParams.get("mode") || "").trim().toLowerCase();

    try {
      const cacheKey = new Request(url.toString(), { method: "GET" });
      let cache = null;
      if (mode !== "reclaim_radar") {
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
      else response = await handleDefaultBars(url, apiKey);

      if (cache && response.status === 200 && ctx && typeof ctx.waitUntil === "function") {
        try {
          ctx.waitUntil(cache.put(cacheKey, response.clone()));
        } catch (_) {}
      }
      return response;
    } catch (err) {
      return jsonResp({ error: err && err.message ? err.message : "Worker Proxy Error" }, 502);
    }
  },
  async scheduled(event, env, ctx) {
    if (!env.MASSIVE_API_KEY) return;
    const dummyUrl = new URL("https://massive-proxy.local/?mode=reclaim_radar");
    if (ctx && typeof ctx.waitUntil === "function") {
      ctx.waitUntil(handleReclaimRadarMode(dummyUrl, env).catch(() => null));
    } else {
      await handleReclaimRadarMode(dummyUrl, env).catch(() => null);
    }
  },
};
