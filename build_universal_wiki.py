#!/usr/bin/env python3
"""
Parallel Universal Cantonese Ticker Wiki Backfiller (V6.4.2)

Enriches data/ticker_wiki_zh.json across either:
  - active_universe: data/universe_screener.json (~2,454 liquid US stocks, sorted by 20D dvol desc)
  - all_us: active_universe first, then all remaining valid US stocks in data/industry_sector_map.json (~5,621)

Features:
  - 16x parallel Massive /v3/reference/tickers metadata fetcher (with optional yfinance fallback capped at 250)
  - Anti-hallucination guard (never asks LLM to guess bare ticker letters with zero metadata)
  - 6x parallel OpenRouter Cantonese batch generator (batch_size=20, max_tokens=4500, USD cost cap + wall clock cap)
  - Atomic checkpoint saves every 120 newly generated tickers
  - Conflict-free --merge-from mode to union-merge into latest origin/main data/ticker_wiki_zh.json & enrich universe_screener.json
  - Offline --self-test suite
"""

import argparse
import concurrent.futures
import json
import math
import os
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE_URL = os.environ.get("MASSIVE_BASE_URL", "https://api.massive.com").rstrip("/")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

DATA_DIR = "data"
WIKI_FILE = os.path.join(DATA_DIR, "ticker_wiki_zh.json")
UNI_FILE = os.path.join(DATA_DIR, "universe_screener.json")
IND_MAP_FILE = os.path.join(DATA_DIR, "industry_sector_map.json")
META_FILE = os.path.join(DATA_DIR, "ticker_meta.json")

_SYM_RE = re.compile(r"^[A-Z.\-]{1,6}$")
_HOST_RE = re.compile(r"^[a-z0-9.-]+$")
_FILLER_RE = re.compile(r"^(?:這是一家|該公司是一家|該公司為|該公司主要|該公司|這間公司係|這間公司|本公司)[，,：:\s]*")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_SKIP_SET = {
    "SPY", "QQQ", "IWM", "RSP", "DIA", "VOO", "VTI", "IVV", "TLT", "IEF", "SHY", "SLV", "GLD", "USO", "UNG",
    "XLK", "XLC", "XLY", "XLI", "XLF", "XLV", "XLE", "XLB", "XLRE", "XLU", "XLP", "MAGS", "SOXX", "SMH",
    "ES", "NQ", "YM", "RTY", "ZB", "ZN", "ZF", "ZT", "GC", "SI", "HG", "PL", "PA", "CL", "NG", "RB", "HO",
    "6E", "6J", "6B", "6A", "6C", "6N", "6M", "6S", "ZC", "ZS", "ZW", "SB", "KC", "CC", "LE", "MBT",
}

_EST_RATES = {
    "qwen/qwen3.8-flash": (0.15, 0.47),
    "qwen/qwen3.7-flash": (0.03, 0.13),
    "qwen/qwen3.7-plus": (0.32, 1.28),
    "deepseek/deepseek-v4-flash": (0.09, 0.18),
    "z-ai/glm-5.3-flash": (0.075, 0.25),
    "minimax/minimax-m3.1-flash": (0.15, 0.60),
}

_BLOCKED_NAME_KEYWORDS = (
    "ETF", "ETN", "PROSHARES", "DIREXION", "ISHARES", "VANGUARD", "SPDR", "YIELDMAX",
    "ROUNDHILL", "GRANITESHARES", "T-REX", "DEFIANCE",
)


def _load_json(path, default):
    if path and os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            pass
    return default


def _save_json_atomic(path, obj):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp_path = f"{path}.tmp.{os.getpid()}.{threading.get_ident()}"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp_path, path)


def _is_stub_zh(desc_zh, name="", desc_src=""):
    if str(desc_src or "").strip().lower() == "stub":
        return True
    s = str(desc_zh or "").strip()
    if not s:
        return True
    if "（美股普通股）" in s:
        return True
    n = str(name or "").strip()
    if n and s.startswith(f"{n}（"):
        return True
    return len(s) < 12


def _extract_domain(url_str):
    s = str(url_str or "").strip()
    if not s:
        return ""
    if "://" not in s:
        if " " in s or "." not in s:
            return ""
        s = "https://" + s
    try:
        parsed = urllib.parse.urlparse(s)
        host = (parsed.hostname or "").strip().lower()
        if host.startswith("www."):
            host = host[4:]
        if not host or "." not in host or " " in host:
            return ""
        if host.startswith(".") or host.endswith(".") or ".." in host or not _HOST_RE.match(host):
            return ""
        return host
    except Exception:
        return ""


_OPENCC_S2HK = None
_OPENCC_INIT_DONE = False
_HK_SIMP_FALLBACK_MAP = str.maketrans(
    "线盘广动转罗显标强抛恶仅涨净认驱权独讯块调撑带绩评资荡枢纽软业专户订电费疗药单发证险损个价创变后实应张开总战报担拥拟择据数时智极构检气没泽点热营环现画码稳竞筑签筹紧组终经绘统缓编缩网置联胜脑脚脱艺虚融补表见观规解计设许识译详语误说请谈谢负财账质购赛趋势车轮轻输边过运进远适选逻遗重钥镇链锁销错长门闪问间阅队阵限院除随隐难震面项顺预频题风飞首馆验高",
    "線盤廣動轉羅顯標強拋惡僅漲淨認驅權獨訊塊調撐帶績評資蕩樞紐軟業專戶訂電費療藥單發證險損個價創變後實應張開總戰報擔擁擬擇據數時智極構檢氣沒澤點熱營環現畫碼穩競築簽籌緊組終經繪統緩編縮網置聯勝腦腳脫藝虛融補表見觀規解計設許識譯詳語誤說請談謝負財賬質購賽趨勢車輪輕輸邊過運進遠適選邏遺重鑰鎮鏈鎖銷錯長門閃問間閱隊陣限院除隨隱難震面項順預頻題風飛首館驗高",
)
_HK_IDIOM_FIXES = (
    ("户", "戶"),
    ("平臺", "平台"), ("臺積電", "台積電"), ("臺灣", "台灣"), ("後臺", "後台"), ("舞臺", "舞台"), ("櫃臺", "櫃台"),
    ("中小盤股", "中細價股"), ("小盤股", "細價股"), ("大盤股", "大型股"), ("大盤", "大市"),
    ("市場廣度", "市場寬度"), ("廣度極差", "寬度極差"), ("廣度惡化", "寬度惡化"),
    ("廣度比率", "寬度比率"), ("廣度回升", "寬度回升"), ("個股上漲", "個股上升"),
    ("權重股", "重磅股"), ("拋壓", "沽壓"),
)


def to_hk_traditional(text):
    global _OPENCC_S2HK, _OPENCC_INIT_DONE
    if not text or not isinstance(text, str):
        return text
    if not _OPENCC_INIT_DONE:
        _OPENCC_INIT_DONE = True
        try:
            from opencc import OpenCC  # type: ignore
            _OPENCC_S2HK = OpenCC("s2hk")
        except Exception:
            _OPENCC_S2HK = None
    out = _OPENCC_S2HK.convert(text) if _OPENCC_S2HK is not None else text.translate(_HK_SIMP_FALLBACK_MAP)
    for src_t, dst_t in _HK_IDIOM_FIXES:
        if src_t in out:
            out = out.replace(src_t, dst_t)
    return out


def _clean_zh_text(val):
    if not isinstance(val, str):
        return ""
    txt = re.sub(r"\s+", " ", val.strip()).strip("\"'「」")
    txt = _FILLER_RE.sub("", txt).strip()
    return to_hk_traditional(txt)[:220]


def _parse_llm_json_map(raw_text, allowed_syms):
    if not raw_text or not isinstance(raw_text, str):
        return {}
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.S | re.I).strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    parsed = None
    for cand in (cleaned,):
        try:
            parsed = json.loads(cand)
            break
        except Exception:
            pass
    if parsed is None:
        m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, flags=re.I)
        if m:
            try:
                parsed = json.loads(m.group(1).strip())
            except Exception:
                pass
    if parsed is None:
        i, j = cleaned.find("{"), cleaned.rfind("}")
        if i != -1 and j > i:
            try:
                parsed = json.loads(cleaned[i:j + 1])
            except Exception:
                pass
    if not isinstance(parsed, dict):
        return {}

    allowed_u = {str(s).strip().upper() for s in allowed_syms}
    intro_map = parsed
    if not any(str(k or "").strip().upper() in allowed_u for k in intro_map.keys()):
        unwrapped = None
        for pref_key in ("tickers", "intros", "results", "data", "items"):
            c = parsed.get(pref_key)
            if isinstance(c, dict) and any(str(k or "").strip().upper() in allowed_u for k in c.keys()):
                unwrapped = c
                break
        if unwrapped is None:
            dvals = [v for v in parsed.values() if isinstance(v, dict)]
            if len(dvals) == 1:
                unwrapped = dvals[0]
        if unwrapped is not None:
            intro_map = unwrapped

    out = {}
    for k, v in intro_map.items():
        sym = str(k or "").strip().upper()
        if sym not in allowed_u or not isinstance(v, str):
            continue
        txt = _clean_zh_text(v)
        if len(txt) >= 16 and not _is_stub_zh(txt, "", "ai"):
            out[sym] = txt
    return out


def _estimate_cost(model_id, prompt_tok, comp_tok):
    in_r, out_r = _EST_RATES.get(str(model_id or "").lower(), (0.15, 0.47))
    return (max(0, prompt_tok) * in_r + max(0, comp_tok) * out_r) / 1_000_000.0


def _merge_iso_dates(*groups, limit=8):
    uniq = set()
    for g in groups:
        if not isinstance(g, (list, tuple)):
            continue
        for d in g:
            ds = str(d or "").strip()[:10]
            if _ISO_DATE_RE.match(ds):
                uniq.add(ds)
    return sorted(uniq)[-limit:]


def _is_mandatory_reasoning_model(model_id):
    low = str(model_id or "").lower()
    return any(tok in low for tok in ("z-ai/", "glm-", "-pro", "-r1", "-max"))


def _http_json(url, payload=None, headers=None, timeout=15, retries=2):
    hdrs = {"User-Agent": "WarRoomUniversalWiki/6.4.2"}
    if headers:
        hdrs.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace").strip()
                if raw.startswith("<"):
                    raise ValueError("Returned HTML instead of JSON")
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(1.0 * (attempt + 1))
                continue
            raise
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise
    raise last_err


def _enrich_universe_file_from_wiki(uni_path, wiki_tickers):
    uni = _load_json(uni_path, None)
    if not isinstance(uni, dict) or not isinstance(uni.get("rows"), list) or not isinstance(uni.get("cols"), list):
        return 0
    cols = uni["cols"]
    if len(cols) < 4 or cols[0] != "tk":
        return 0
    updated_rows = 0
    for row in uni["rows"]:
        if not isinstance(row, list) or len(row) < 4:
            continue
        sym = str(row[0] or "").strip().upper()
        wk = wiki_tickers.get(sym)
        if not isinstance(wk, dict):
            continue
        changed = False
        if not str(row[1] or "").strip() and str(wk.get("n") or "").strip():
            row[1] = str(wk["n"]).strip()[:36]
            changed = True
        if not str(row[2] or "").strip() and str(wk.get("s") or "").strip():
            row[2] = str(wk["s"]).strip()
            changed = True
        if not str(row[3] or "").strip() and str(wk.get("sub") or "").strip():
            row[3] = str(wk["sub"]).strip()
            changed = True
        if changed:
            updated_rows += 1
    if updated_rows > 0:
        _save_json_atomic(uni_path, uni)
    return updated_rows


def merge_wiki_files(base_wiki_path, merge_from_path, uni_path=UNI_FILE):
    base = _load_json(base_wiki_path, {"version": "6.2", "updated": "", "count": 0, "tickers": {}})
    if not isinstance(base, dict):
        base = {"version": "6.2", "updated": "", "count": 0, "tickers": {}}
    base_tk = dict(base.get("tickers") or {}) if isinstance(base.get("tickers"), dict) else {}

    src = _load_json(merge_from_path, {})
    src_tk = (src.get("tickers") or {}) if isinstance(src, dict) and isinstance(src.get("tickers"), dict) else {}

    added = 0
    updated = 0
    for raw_sym, ent in src_tk.items():
        sym = str(raw_sym or "").strip().upper()
        if not sym or not isinstance(ent, dict):
            continue
        zh = _clean_zh_text(ent.get("zh") or "")
        nm = str(ent.get("n") or sym).strip()
        if not zh or _is_stub_zh(zh, nm, ent.get("src") or "ai"):
            continue
        prev = base_tk.get(sym) if isinstance(base_tk.get(sym), dict) else {}
        prev_zh = str(prev.get("zh") or "").strip()
        prev_ok = bool(prev_zh and not _is_stub_zh(prev_zh, prev.get("n") or sym, prev.get("src") or ""))
        merged = {
            "n": nm if (nm and nm != sym) else (str(prev.get("n") or nm or sym).strip()),
            "m": ent.get("m") if ent.get("m") is not None else prev.get("m"),
            "d": str(ent.get("d") or prev.get("d") or "").strip(),
            "s": str(ent.get("s") or prev.get("s") or "").strip(),
            "sub": str(ent.get("sub") or prev.get("sub") or "").strip(),
            "zh": prev_zh if (prev_ok and str(prev.get("src") or "").lower() == "ai") else zh,
            "ne": str(prev.get("ne") or ent.get("ne") or "").strip(),
            "pe": _merge_iso_dates(prev.get("pe"), ent.get("pe")),
            "src": "ai" if (not prev_ok or str(ent.get("src") or "").lower() == "ai") else str(prev.get("src") or "ai"),
        }
        if not prev_ok:
            added += 1
            base_tk[sym] = merged
        elif merged != prev:
            updated += 1
            base_tk[sym] = merged

    if added > 0 or updated > 0:
        base["version"] = str(base.get("version") or "6.2")
        base["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        base["count"] = len(base_tk)
        base["tickers"] = dict(sorted(base_tk.items()))
        _save_json_atomic(base_wiki_path, base)

    uni_enriched = _enrich_universe_file_from_wiki(uni_path, base_tk) if os.path.exists(uni_path) else 0
    print(f"[MERGE OK] added={added}, updated={updated}, total={len(base_tk)}, uni_enriched={uni_enriched}")
    return added, updated, len(base_tk), uni_enriched


def _collect_pool_and_hints(scope, uni_path, ind_map_path, meta_path):
    uni = _load_json(uni_path, {})
    ind_map = _load_json(ind_map_path, {})
    tmeta = _load_json(meta_path, {})
    hints = {}
    active_syms = []
    seen = set()

    cols = uni.get("cols") or [] if isinstance(uni, dict) else []
    rows = uni.get("rows") or [] if isinstance(uni, dict) else []
    tk_i = cols.index("tk") if "tk" in cols else 0
    nm_i = cols.index("name") if "name" in cols else -1
    sc_i = cols.index("sec") if "sec" in cols else -1
    in_i = cols.index("ind") if "ind" in cols else -1
    dv_i = cols.index("dvol") if "dvol" in cols else -1

    def _dv(r):
        if dv_i < 0 or dv_i >= len(r) or r[dv_i] is None:
            return 0.0
        try:
            v = float(r[dv_i])
            return v if math.isfinite(v) else 0.0
        except Exception:
            return 0.0

    for r in sorted(rows, key=lambda a: -_dv(a)):
        if not isinstance(r, list) or tk_i >= len(r):
            continue
        sym = str(r[tk_i] or "").strip().upper()
        if not sym or not _SYM_RE.match(sym) or sym in _SKIP_SET or sym in seen:
            continue
        seen.add(sym)
        active_syms.append(sym)
        hints[sym] = {
            "n": str(r[nm_i] or "").strip() if (0 <= nm_i < len(r)) else "",
            "s": str(r[sc_i] or "").strip() if (0 <= sc_i < len(r)) else "",
            "sub": str(r[in_i] or "").strip() if (0 <= in_i < len(r)) else "",
        }

    pool = list(active_syms)
    if scope == "all_us" and isinstance(ind_map, dict):
        for raw_sym, pair in sorted(ind_map.items()):
            sym = str(raw_sym or "").strip().upper()
            if not sym or not _SYM_RE.match(sym) or sym in _SKIP_SET:
                continue
            if sym not in hints:
                sec_v = str(pair[0] or "").strip() if isinstance(pair, list) and len(pair) >= 1 else ""
                sub_v = str(pair[1] or "").strip() if isinstance(pair, list) and len(pair) >= 2 else ""
                hints[sym] = {"n": "", "s": sec_v, "sub": sub_v}
            if sym not in seen:
                seen.add(sym)
                pool.append(sym)

    if isinstance(ind_map, dict):
        for sym, h in hints.items():
            pair = ind_map.get(sym)
            if isinstance(pair, list):
                if not h.get("s") and len(pair) >= 1:
                    h["s"] = str(pair[0] or "").strip()
                if not h.get("sub") and len(pair) >= 2:
                    h["sub"] = str(pair[1] or "").strip()

    if isinstance(tmeta, dict):
        for sym, h in hints.items():
            tm = tmeta.get(sym)
            if isinstance(tm, dict):
                if not h.get("n") and str(tm.get("name") or "").strip():
                    h["n"] = str(tm["name"]).strip()
                if h.get("m") is None and tm.get("mcap_usd") is not None:
                    h["m"] = tm.get("mcap_usd")
                if not h.get("d") and tm.get("domain"):
                    h["d"] = _extract_domain(tm.get("domain"))
                if not h.get("s") and str(tm.get("industry") or "").strip():
                    h["s"] = str(tm["industry"]).strip()
                if not h.get("sub") and str(tm.get("sub_industry") or "").strip():
                    h["sub"] = str(tm["sub_industry"]).strip()
                if not h.get("description") and str(tm.get("desc_en") or "").strip():
                    h["description"] = str(tm["desc_en"]).strip()[:360]
                if not h.get("ne") and str(tm.get("next_earnings") or "").strip():
                    h["ne"] = str(tm["next_earnings"]).strip()[:10]
                if not h.get("pe") and isinstance(tm.get("past_earnings"), list):
                    h["pe"] = tm["past_earnings"]
    return pool, hints


def _has_enough_meta_for_llm(sym, meta):
    desc = str(meta.get("description") or "").strip()
    if desc:
        return True
    nm = str(meta.get("n") or "").strip()
    ind = str(meta.get("s") or meta.get("sub") or meta.get("sic") or "").strip()
    return bool(nm and nm.upper() != sym.upper() and ind)


def _fetch_massive_meta(sym, api_key, base_hint):
    rec = dict(base_hint or {})
    if not api_key:
        return sym, rec
    u = f"{BASE_URL}/v3/reference/tickers/{urllib.parse.quote(sym)}?apiKey={api_key}"
    try:
        res = (_http_json(u, timeout=12, retries=2) or {}).get("results") or {}
    except Exception:
        return sym, rec
    if isinstance(res, dict) and res:
        nm = str(res.get("name") or "").strip()
        if nm:
            rec["n"] = nm
        mc = res.get("market_cap")
        if mc is not None:
            try:
                mv = float(mc)
                if math.isfinite(mv) and mv > 0:
                    rec["m"] = round(mv, 0)
            except Exception:
                pass
        dom = _extract_domain(res.get("homepage_url") or "")
        if dom:
            rec["d"] = dom
        sic = str(res.get("sic_description") or "").strip()
        if sic:
            rec["sic"] = sic
        desc = str(res.get("description") or "").strip()[:360]
        if desc:
            rec["description"] = desc
        rec["asset_type"] = str(res.get("type") or "").strip().upper()
    return sym, rec


def _fetch_yfinance_meta(sym, base_hint):
    rec = dict(base_hint or {})
    try:
        import yfinance as yf  # type: ignore
        info = yf.Ticker(sym).info or {}
        if not info:
            return sym, rec
        nm = str(info.get("shortName") or info.get("longName") or "").strip()
        if nm and (not rec.get("n") or rec.get("n") == sym):
            rec["n"] = nm
        mc = info.get("marketCap")
        if rec.get("m") is None and mc is not None:
            try:
                mv = float(mc)
                if math.isfinite(mv) and mv > 0:
                    rec["m"] = round(mv, 0)
            except Exception:
                pass
        dom = _extract_domain(info.get("website") or "")
        if dom and not rec.get("d"):
            rec["d"] = dom
        if info.get("sector") and not rec.get("s"):
            rec["s"] = str(info["sector"]).strip()
        if info.get("industry") and not rec.get("sub"):
            rec["sub"] = str(info["industry"]).strip()
        summ = str(info.get("longBusinessSummary") or "").strip()[:360]
        if summ and not rec.get("description"):
            rec["description"] = summ
    except Exception:
        pass
    return sym, rec


def _build_cantonese_prompt(compact_rows):
    return (
        "你係專幫香港散戶朋友用日常廣東話解釋美股嘅研究員。請為以下每隻美股寫一段貼地易明、真正「講人話」嘅【香港廣東話（繁體中文）】公司簡介：\n"
        "1. 每隻寫 2 至 3 句，長度約 75 至 120 個中文字（可保留必要英文簡稱如 AI、GPU、ETF、SaaS）。\n"
        "2. 必須用普通人都聽得明嘅日常講法交代：(a) 間公司究竟賣咩產品／提供咩服務（唔好淨係拋行內術語）、(b) 佢點樣賺錢同主要客群係邊類人、(c) 市場地位或賣點。\n"
        "3. 好似寫 CRWD 嘅標準例子：「美國大型企業防毒同防黑客軟件龍頭，專門幫公司保護電腦、伺服器同雲端系統，防止中勒索病毒同資料外洩。主力透過單一雲端平台 Falcon 按月收訂閱費，好多美國大企業同政府機構都係佢長客，一用慣就唔會輕易轉會。」\n"
        "4. 禁止引號、編號、廢話開頭（「這是一家」「該公司」等），亦禁止寫任何過時季度營收、股價或目標價。\n"
        "5. 嚴禁輸出任何簡體字或內地A股術語，必須 100% 使用香港繁體中文及港式粵語（如：細價股、大市、市場寬度、沽壓、支持位）。\n"
        "只回傳一個 JSON object，key 為大寫股票代號，value 為廣東話簡介字串：\n"
        + json.dumps(compact_rows, ensure_ascii=False)
    )


def _call_openrouter_batch(chunk_rows, model_chain, api_key, max_tokens=4500):
    allowed_syms = [r["ticker"] for r in chunk_rows]
    prompt = _build_cantonese_prompt(chunk_rows)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "HTTP-Referer": "https://logg1314.github.io/us-momentum-daily/",
        "X-Title": "Tactical War Room Universal Wiki",
    }
    sys_msg = "你係香港專業美股及期貨研究員。如要求輸出 JSON，必須只回傳一個合法純 JSON object，不可加入任何解釋文字或 markdown 標記。"
    for model_id in model_chain:
        is_free = (":free" in model_id.lower()) or (model_id.lower() == "openrouter/free")
        payload = {
            "model": model_id,
            "messages": [
                {"role": "system", "content": sys_msg},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.25,
            "max_tokens": max_tokens,
            "reasoning": {"effort": "low"} if (is_free or _is_mandatory_reasoning_model(model_id)) else {"enabled": False},
        }
        if not is_free:
            payload["response_format"] = {"type": "json_object"}
        try:
            resp = _http_json(OPENROUTER_URL, payload=payload, headers=headers, timeout=75, retries=2)
            choices = (resp or {}).get("choices") or []
            msg = (choices[0].get("message") or {}) if choices and isinstance(choices[0], dict) else {}
            content = msg.get("content")
            if isinstance(content, list):
                content = "".join(str(p.get("text") or "") if isinstance(p, dict) else str(p) for p in content)
            usage = (resp or {}).get("usage") or {}
            pt = int(usage.get("prompt_tokens") or 0)
            ct = int(usage.get("completion_tokens") or 0)
            cost = _estimate_cost(model_id, pt, ct)
            parsed = _parse_llm_json_map(str(content or ""), allowed_syms)
            if parsed:
                return parsed, pt, ct, cost, model_id, ""
        except urllib.error.HTTPError as e:
            if e.code in (401, 402):
                return {}, 0, 0, 0.0, model_id, f"FATAL HTTP {e.code}"
            continue
        except Exception:
            continue
    return {}, 0, 0, 0.0, "", "all models failed"


def run_backfill(args):
    t_start = time.monotonic()
    massive_key = os.environ.get("MASSIVE_API_KEY", "").strip()
    openrouter_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not openrouter_key:
        print("ERR: OPENROUTER_API_KEY is required for backfill.", file=sys.stderr)
        sys.exit(2)

    raw_chain = [
        os.environ.get("OPENROUTER_MODEL", "").strip() or "qwen/qwen3.8-flash",
        "qwen/qwen3.7-flash",
        "deepseek/deepseek-v4-flash",
    ]
    model_chain = []
    for m in raw_chain:
        if m and m not in model_chain:
            model_chain.append(m)

    wiki = _load_json(WIKI_FILE, {"version": "6.2", "updated": "", "count": 0, "tickers": {}})
    if not isinstance(wiki, dict):
        wiki = {"version": "6.2", "updated": "", "count": 0, "tickers": {}}
    wiki_tk = dict(wiki.get("tickers") or {}) if isinstance(wiki.get("tickers"), dict) else {}

    pool, hints = _collect_pool_and_hints(args.scope, UNI_FILE, IND_MAP_FILE, META_FILE)
    missing = [
        s for s in pool
        if _is_stub_zh((wiki_tk.get(s) or {}).get("zh"), (wiki_tk.get(s) or {}).get("n") or s, (wiki_tk.get(s) or {}).get("src") or "")
    ]
    todo = missing[: max(0, args.max_tickers)]
    print(f"[PLAN] scope={args.scope} | pool={len(pool)} | existing_wiki={len(wiki_tk)} | missing={len(missing)} | this_run={len(todo)}")
    if not todo:
        print("✅ 0 missing tickers in scope — nothing to do.")
        if os.path.abspath(args.out_wiki) != os.path.abspath(WIKI_FILE):
            _save_json_atomic(args.out_wiki, {"version": str(wiki.get("version") or "6.2"), "updated": wiki.get("updated") or "", "count": len(wiki_tk), "tickers": dict(sorted(wiki_tk.items()))})
        return 0

    # Stage 1: Parallel Massive metadata fetch
    meta_map = {}
    t_m = time.monotonic()
    if massive_key:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers_meta)) as ex:
            futs = [ex.submit(_fetch_massive_meta, sym, massive_key, hints.get(sym, {})) for sym in todo]
            for fut in concurrent.futures.as_completed(futs):
                sym, rec = fut.result()
                meta_map[sym] = rec
        print(f"[META] Massive fetched {len(meta_map)} tickers in {time.monotonic()-t_m:.1f}s (workers={args.workers_meta})")
    else:
        print("[META] MASSIVE_API_KEY not set; using local hints only.")
        for sym in todo:
            meta_map[sym] = dict(hints.get(sym, {}))

    # Stage 1b: Optional yfinance fallback (capped at 250 tickers lacking description & sic)
    need_yf = [s for s in todo if not (meta_map.get(s) or {}).get("description") and not (meta_map.get(s) or {}).get("sic")][:250]
    if need_yf:
        try:
            import yfinance  # noqa: F401
            t_y = time.monotonic()
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
                futs = [ex.submit(_fetch_yfinance_meta, sym, meta_map.get(sym, {})) for sym in need_yf]
                for fut in concurrent.futures.as_completed(futs):
                    sym, rec = fut.result()
                    meta_map[sym] = rec
            print(f"[META] yfinance fallback checked {len(need_yf)} tickers in {time.monotonic()-t_y:.1f}s")
        except ImportError:
            print("[META] yfinance not installed; skipping fallback.")

    # Anti-hallucination filter & skip ETFs accidentally included
    llm_items = []
    skipped_no_meta = 0
    for sym in todo:
        rec = meta_map.get(sym) or {}
        if rec.get("asset_type") in ("ETF", "ETN", "WARRANT", "UNIT", "RIGHT", "PFD"):
            continue
        nm_up = str(rec.get("n") or "").upper()
        if any(kw in nm_up for kw in _BLOCKED_NAME_KEYWORDS):
            continue
        if not _has_enough_meta_for_llm(sym, rec):
            skipped_no_meta += 1
            continue
        ind_txt = " / ".join(x for x in (str(rec.get("s") or "").strip(), str(rec.get("sub") or "").strip()) if x)
        if not ind_txt and rec.get("sic"):
            ind_txt = str(rec["sic"]).strip()[:80]
        item = {"ticker": sym}
        if rec.get("n"):
            item["name"] = str(rec["n"]).strip()[:80]
        if ind_txt:
            item["industry"] = ind_txt[:100]
        if rec.get("description"):
            item["description"] = re.sub(r"\s+", " ", str(rec["description"]).strip())[:280]
        llm_items.append(item)

    print(f"[LLM QUEUE] eligible={len(llm_items)} | skipped_no_meta={skipped_no_meta} | batch_size={args.batch_size} | workers={args.workers_llm} | models={model_chain}")

    chunks = [llm_items[i:i + args.batch_size] for i in range(0, len(llm_items), args.batch_size)]
    lock = threading.Lock()
    state = {"added": 0, "prompt_tok": 0, "comp_tok": 0, "cost_usd": 0.0, "last_ckpt": 0, "fatal": "", "models": set()}
    stop_evt = threading.Event()

    def _save_snapshot():
        snap = {
            "version": str(wiki.get("version") or "6.2"),
            "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "count": len(wiki_tk),
            "tickers": dict(sorted(wiki_tk.items())),
        }
        _save_json_atomic(args.out_wiki, snap)

    def _run_chunk(idx_chunk):
        idx, ch = idx_chunk
        if stop_evt.is_set():
            return 0
        with lock:
            if state["cost_usd"] >= args.max_cost_usd or (time.monotonic() - t_start) >= args.max_minutes * 60.0:
                stop_evt.set()
                return 0
        parsed, pt, ct, cost, used_m, err = _call_openrouter_batch(ch, model_chain, openrouter_key)
        if err.startswith("FATAL"):
            with lock:
                state["fatal"] = err
            stop_evt.set()
            print(f"[FATAL] batch {idx}: {err}", file=sys.stderr)
            return 0
        added_now = 0
        with lock:
            state["prompt_tok"] += pt
            state["comp_tok"] += ct
            state["cost_usd"] += cost
            if used_m:
                state["models"].add(used_m)
            for sym, zh in parsed.items():
                rec = meta_map.get(sym) or {}
                prev = wiki_tk.get(sym) if isinstance(wiki_tk.get(sym), dict) else {}
                wiki_tk[sym] = {
                    "n": str(rec.get("n") or prev.get("n") or sym).strip(),
                    "m": rec.get("m") if rec.get("m") is not None else prev.get("m"),
                    "d": str(rec.get("d") or prev.get("d") or "").strip(),
                    "s": str(rec.get("s") or prev.get("s") or "").strip(),
                    "sub": str(rec.get("sub") or prev.get("sub") or "").strip(),
                    "zh": zh,
                    "ne": str(prev.get("ne") or rec.get("ne") or "").strip(),
                    "pe": _merge_iso_dates(prev.get("pe"), rec.get("pe")),
                    "src": "ai",
                }
                added_now += 1
            state["added"] += added_now
            if state["added"] - state["last_ckpt"] >= 120:
                _save_snapshot()
                state["last_ckpt"] = state["added"]
                print(f"[CKPT] added={state['added']}/{len(llm_items)} | cost=${state['cost_usd']:.4f} | elapsed={time.monotonic()-t_start:.1f}s")
            if state["cost_usd"] >= args.max_cost_usd or (time.monotonic() - t_start) >= args.max_minutes * 60.0:
                stop_evt.set()
        return added_now

    t_llm = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers_llm)) as ex:
        list(ex.map(_run_chunk, enumerate(chunks)))

    _save_snapshot()
    print(
        f"[DONE] added={state['added']}/{len(llm_items)} | total_wiki={len(wiki_tk)} | "
        f"cost=${state['cost_usd']:.4f} (cap=${args.max_cost_usd:.2f}) | "
        f"tokens={state['prompt_tok']}+{state['comp_tok']} | models={sorted(state['models'])} | "
        f"llm_time={time.monotonic()-t_llm:.1f}s | total_time={time.monotonic()-t_start:.1f}s"
    )
    if state["fatal"]:
        return 1
    if os.path.abspath(args.out_wiki) == os.path.abspath(WIKI_FILE) and os.path.exists(UNI_FILE):
        enr = _enrich_universe_file_from_wiki(UNI_FILE, wiki_tk)
        print(f"[UNI] Enriched {enr} blank rows in {UNI_FILE}")
    return 0


def run_self_test():
    # 1. JSON unwrapping & filler stripping
    raw = '<think>plan</think>```json\n{"intros": {"ZS": "這是一家美國雲端網絡安全龍頭，專門幫大企業職員安全上網同保護內部資料，按月收訂閱費，大公司轉會成本高。", "BAD": "太短"}}\n```'
    m = _parse_llm_json_map(raw, ["ZS", "BAD"])
    assert "ZS" in m and "這是一家" not in m["ZS"] and "BAD" not in m, f"Parse test failed: {m}"

    # 2. Stub rejection
    assert _is_stub_zh("", "Apple") is True
    assert _is_stub_zh("Apple Inc.（科技）", "Apple Inc.") is True
    assert _is_stub_zh("美國消費電子巨頭，主力賣 iPhone 同收 App Store 訂閱服務費。", "Apple Inc.", "ai") is False

    # 3. Anti-hallucination guard
    assert _has_enough_meta_for_llm("XYZQ", {"n": "XYZQ"}) is False
    assert _has_enough_meta_for_llm("XYZQ", {"n": "Xyz Corp", "s": "Technology"}) is True
    assert _has_enough_meta_for_llm("XYZQ", {"description": "Makes semiconductors."}) is True

    # 4. Cost cap helper check
    c = _estimate_cost("qwen/qwen3.8-flash", 1_000_000, 1_000_000)
    assert abs(c - 0.62) < 1e-6, f"Cost calc mismatch: {c}"

    # 5. Merge-from & universe enrichment
    with tempfile.TemporaryDirectory() as td:
        bp = os.path.join(td, "base.json")
        sp = os.path.join(td, "src.json")
        up = os.path.join(td, "uni.json")
        json.dump({"version": "6.2", "updated": "2026-12-30", "count": 1, "tickers": {
            "NVDA": {"n": "NVIDIA", "m": 1000, "d": "nvidia.com", "s": "Tech", "sub": "Semi", "zh": "美國人工智能顯示卡龍頭，主力賣數據中心 GPU 晶片同軟件生態。", "ne": "2027-02-20", "pe": ["2026-11-20"], "src": "ai"}
        }}, open(bp, "w"))
        json.dump({"tickers": {
            "ZS": {"n": "Zscaler, Inc.", "m": 30000, "d": "zscaler.com", "s": "Technology", "sub": "Software - Infrastructure", "zh": "美國雲端網安公司，主力幫企業職員安全存取雲端系統並按年收訂閱費。", "src": "ai"},
            "NVDA": {"n": "NVDA", "zh": "太短", "src": "stub"},
        }}, open(sp, "w"))
        json.dump({"cols": ["tk", "name", "sec", "ind", "px"], "rows": [["ZS", "", "", "", 210.5]]}, open(up, "w"))
        added, updated, total, enr = merge_wiki_files(bp, sp, up)
        assert added == 1 and total == 2 and enr == 1, f"Merge mismatch: {(added, updated, total, enr)}"
        uni_after = json.load(open(up))
        assert uni_after["rows"][0][1] == "Zscaler, Inc." and uni_after["rows"][0][2] == "Technology"
        base_after = json.load(open(bp))
        assert base_after["tickers"]["NVDA"]["ne"] == "2027-02-20"

    print("SELF_TEST_OK")
    return 0


def main():
    p = argparse.ArgumentParser(description="Parallel Universal Cantonese Ticker Wiki Backfiller")
    p.add_argument("--scope", choices=["active_universe", "all_us"], default="active_universe")
    p.add_argument("--max-tickers", type=int, default=2000)
    p.add_argument("--batch-size", type=int, default=20)
    p.add_argument("--workers-meta", type=int, default=16)
    p.add_argument("--workers-llm", type=int, default=6)
    p.add_argument("--max-cost-usd", type=float, default=0.35)
    p.add_argument("--max-minutes", type=float, default=12.0)
    p.add_argument("--out-wiki", default=WIKI_FILE)
    p.add_argument("--merge-from", default="")
    p.add_argument("--self-test", action="store_true")
    args = p.parse_args()

    if args.self_test:
        sys.exit(run_self_test())
    if args.merge_from:
        merge_wiki_files(WIKI_FILE, args.merge_from, UNI_FILE)
        sys.exit(0)
    sys.exit(run_backfill(args))


if __name__ == "__main__":
    main()
