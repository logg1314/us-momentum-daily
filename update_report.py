import base64
import csv
import ftplib
import gzip
import io
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta, timezone
try:
    from zoneinfo import ZoneInfo
    US_EASTERN = ZoneInfo("America/New_York")
except Exception:
    US_EASTERN = timezone(timedelta(hours=-5))

try:
    import yfinance as yf
except ImportError:
    yf = None

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None
    ImageDraw = None

API_KEY = os.environ.get("MASSIVE_API_KEY", "").strip()
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
OPENROUTER_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "").strip()
OPENROUTER_FALLBACK_MODEL = os.environ.get("OPENROUTER_FALLBACK_MODEL", "").strip()
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_FALLBACK_MODELS = (
    "qwen/qwen3.8-flash",
    "qwen/qwen3.7-flash",
    "deepseek/deepseek-v4-flash",
)
_LLM_STATS = {
    "provider": "none",
    "calls": 0,
    "ok": 0,
    "last_model": "",
    "models_used": [],
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "cost_usd": 0.0,
}
_LLM_CIRCUIT_OPEN = False
_LLM_LAST_CALL_TS = 0.0
_LLM_BUDGET_SECS = 240.0
_LLM_ELAPSED_SECS = 0.0
_LLM_FAIL_STREAK = 0
_LLM_DAILY_COST_CAP_USD = float(os.environ.get("OPENROUTER_DAILY_CAP_USD") or 0.45)
_LLM_DOWNGRADE_USD = _LLM_DAILY_COST_CAP_USD * 0.68
_LLM_BLOCKED_MODELS = set()


def has_llm_key():
    return bool(OPENROUTER_KEY or GEMINI_KEY)


def is_paid_openrouter_active():
    if not OPENROUTER_KEY:
        return False
    target = OPENROUTER_MODEL or OPENROUTER_FALLBACK_MODELS[0]
    return (":free" not in target.lower()) and (target.lower() != "openrouter/free")
DRIVE_BRIDGE_URL = os.environ.get("DRIVE_BRIDGE_URL", "").strip()
PAPER_BRIDGE_URL = os.environ.get("PAPER_BRIDGE_URL", "").strip()
PAPER_SHEET_ID = os.environ.get("PAPER_SHEET_ID", "1jJ7GDm2wqs80Qs1BApVnGryVpa_TvsGV7f8x3Oq3-bs").strip()
SCREENER_TOKEN = os.environ.get("SCREENER_REPO_TOKEN", "").strip()
SCREENER_REPO = os.environ.get("SCREENER_REPO", "logg1314/qm-screener-auto").strip()
PAPER_REPO = os.environ.get("PAPER_REPO", "").strip()
BASE_URL = os.environ.get("MASSIVE_BASE_URL", "https://api.massive.com").rstrip("/")

DATA_DIR = "data"
CANDLES_DIR = os.path.join(DATA_DIR, "candles")
SUMMARY_FILE = os.path.join(DATA_DIR, "summary.json")
FUTURES_FILE = os.path.join(DATA_DIR, "futures.json")
SCREENER_FILE = os.path.join(DATA_DIR, "screener.json")
PAPER_FILE = os.path.join(DATA_DIR, "paper_trade.json")
TICKER_META_FILE = os.path.join(DATA_DIR, "ticker_meta.json")
TICKER_WIKI_FILE = os.path.join(DATA_DIR, "ticker_wiki_zh.json")
MACRO_CALENDAR_FILE = os.path.join(DATA_DIR, "macro_calendar.json")
FUTURES_SPECS_FILE = os.path.join(DATA_DIR, "futures_specs.json")
FUTURES_VIEWS_LEDGER_FILE = os.path.join(DATA_DIR, "futures_views_ledger.json")
SIGNAL_LEDGER_FILE = os.path.join(DATA_DIR, "signal_ledger.json")
TICKER_CARDS_FILE = os.path.join(DATA_DIR, "ticker_cards.json")
REPORT_CALLS_FILE = os.path.join(DATA_DIR, "report_calls_ledger.json")
GATE3_BACKTEST_FILE = os.path.join(DATA_DIR, "gate3_backtest_summary.json")
UNIVERSE_SCREENER_FILE = os.path.join(DATA_DIR, "universe_screener.json")
INDUSTRY_SECTOR_MAP_FILE = os.path.join(DATA_DIR, "industry_sector_map.json")

MAX_HISTORY_DAYS = 30
BREADTH_BACKFILL_DAYS = 20
DAILY_CALENDAR_DAYS = 1820
HOURLY_CALENDAR_DAYS = 40
KNOWN_US_HALF_DAYS = {"2026-11-27", "2026-12-24", "2027-07-02", "2027-11-26"}

INDICES = [
    ("SPY", "標普500"),
    ("QQQ", "納指100"),
    ("IWM", "羅素2000"),
    ("RSP", "等權標普"),
]

SECTORS = [
    ("XLE", "能源", True), ("XLU", "公用事業", True), ("XLP", "必需消費", True),
    ("XLF", "金融", True), ("XLRE", "房地產", True), ("XLK", "科技", True),
    ("XLV", "醫療保健", True), ("XLI", "工業", True), ("XLB", "原材料", True),
    ("XLC", "通訊服務", True), ("XLY", "非必需消費", True),
    ("MAGS", "科技七巨頭", True), ("VOO", "標普基準", True),
    ("RSP", "等權標普", False), ("IWM", "羅素2000", False),
    ("SOXX", "半導體", False), ("SMH", "晶片ETF", False),
    ("SLV", "白銀ETF", False),
    ("IEF", "7-10年美債", False), ("TLT", "20年美債", False),
]

CORE_WATCHLIST = [
    ("PANW", "網絡安全", "XLK"),
    ("WMT", "必需消費", "XLP"),
    ("COST", "量販零售", "XLP"),
    ("XOM", "能源石油", "XLE"),
    ("SLV", "白銀貴金屬", "XLB"),
    ("LLY", "醫藥生科", "XLV"),
    ("NVDA", "半導體", "SOXX"),
    ("AMD", "半導體", "SOXX"),
    ("AVGO", "半導體", "SOXX"),
    ("META", "通訊平台", "XLC"),
    ("AAPL", "消費科技", "XLK"),
]

BLOCKED_NAME_KEYWORDS = (
    "ETF", "ETN", "ULTRA", "INVERSE", "SHORT", "BEAR", "BULL",
    "2X", "3X", "1.5X", "-1X", "-2X", "-3X", "DAILY ",
    "DIREXION", "PROSHARES", "GRANITESHARES", "T-REX", "DEFIANCE",
    "LEVERAGED", "YIELDMAX", "ROUNDHILL", "INVESCO", "ISHARES",
    "VANGUARD", "SPDR", "TRUST", "FUND", "SHARES", "SWAP", "LONG ",
)

FUTURES_SPECS = [
    ("DXY", "美元指數 (基準)", "FX", "DX-Y.NYB", "098662", 2),
    ("6E", "歐元期貨 (EUR)", "FX", "6E=F", "099741", 4),
    ("6J", "日圓期貨 (JPY)", "FX", "6J=F", "097741", 6),
    ("6B", "英鎊期貨 (GBP)", "FX", "6B=F", "096742", 4),
    ("6A", "澳元期貨 (AUD)", "FX", "6A=F", "232741", 4),
    ("6C", "加元期貨 (CAD)", "FX", "6C=F", "090741", 4),
    ("6N", "紐元期貨 (NZD)", "FX", "6N=F", "112741", 4),
    ("6M", "墨西哥披索 (MXN)", "FX", "6M=F", "095741", 5),
    ("6S", "瑞郎期貨 (CHF)", "FX", "6S=F", "092741", 4),
    ("GC", "黃金期貨 (Gold)", "METALS", "GC=F", "088691", 2),
    ("SI", "白銀期貨 (Silver)", "METALS", "SI=F", "084691", 3),
    ("HG", "精煉銅期貨 (Copper)", "METALS", "HG=F", "085692", 4),
    ("PL", "鉑金期貨 (Platinum)", "METALS", "PL=F", "076651", 2),
    ("PA", "鈀金期貨 (Palladium)", "METALS", "PA=F", "075651", 2),
    ("CL", "WTI 原油 (Crude)", "ENERGY", "CL=F", "067651", 2),
    ("NG", "天然氣 (NatGas)", "ENERGY", "NG=F", "023651", 3),
    ("RB", "RBOB 汽油", "ENERGY", "RB=F", "111659", 4),
    ("HO", "取暖油 (Heating Oil)", "ENERGY", "HO=F", "022651", 4),
    ("ZC", "粟米期貨 (Corn)", "AGRI", "ZC=F", "002602", 2),
    ("ZS", "大豆期貨 (Soybeans)", "AGRI", "ZS=F", "005602", 2),
    ("ZW", "小麥期貨 (Wheat)", "AGRI", "ZW=F", "001602", 2),
    ("SB", "原糖期貨 (Sugar #11)", "AGRI", "SB=F", "080732", 2),
    ("KC", "咖啡期貨 (Coffee)", "AGRI", "KC=F", "083731", 2),
    ("CC", "可可期貨 (Cocoa)", "AGRI", "CC=F", "073732", 1),
    ("LE", "活牛期貨 (Live Cattle)", "AGRI", "LE=F", "057642", 2),
    ("ES", "標普500期貨 (E-mini)", "INDEX", "ES=F", "13874A", 2),
    ("NQ", "納指100期貨 (E-mini)", "INDEX", "NQ=F", "209742", 2),
    ("YM", "道指期貨 (E-mini Dow)", "INDEX", "YM=F", "124603", 0),
    ("RTY", "羅素2000期貨 (E-mini)", "INDEX", "RTY=F", "239742", 2),
    ("ZB", "30年美債期貨 (T-Bond)", "RATES", "ZB=F", "020601", 3),
    ("ZN", "10年美債期貨 (10Y Note)", "RATES", "ZN=F", "043602", 3),
    ("ZF", "5年美債期貨 (5Y Note)", "RATES", "ZF=F", "044601", 3),
    ("ZT", "2年美債期貨 (2Y Note)", "RATES", "ZT=F", "042601", 3),
    ("MBT", "微型比特幣期貨 (Micro BTC)", "CRYPTO", "BTC=F", "133742", 0),
]

# CME FTP daily_volume_*.xlsx Commodity Indicator mapping (Future/Option == 'F')
# NOTE: CBOT Treasuries use legacy clearing codes 17/21/25/26, FX uses EC/J1/BP/AD/C1/NE/MP/E1
CME_FTP_CODE_MAP = {
    "ES": ("ES",),
    "NQ": ("NQ",),
    "YM": ("YM",),
    "RTY": ("RTY",),
    "ZB": ("17", "ZB"),
    "ZN": ("21", "ZN"),
    "ZF": ("25", "ZF"),
    "ZT": ("26", "ZT"),
    "GC": ("GC",),
    "SI": ("SI",),
    "HG": ("HG",),
    "PL": ("PL",),
    "PA": ("PA",),
    "CL": ("CL",),
    "NG": ("NG",),
    "RB": ("RB",),
    "HO": ("HO",),
    "6E": ("EC", "6E"),
    "6J": ("J1", "6J"),
    "6B": ("BP", "6B"),
    "6A": ("AD", "6A"),
    "6C": ("C1", "6C"),
    "6N": ("NE", "6N"),
    "6M": ("MP", "6M"),
    "6S": ("E1", "6S"),
    "ZC": ("C", "ZC"),
    "ZS": ("S", "ZS"),
    "ZW": ("W", "ZW"),
    "LE": ("48", "LE"),
    "MBT": ("MBT", "BTC"),
}


def http_json(url, payload=None, headers=None, retries=3, timeout=45, wall_timeout=None):
    for attempt in range(retries):
        hdrs = {"User-Agent": "TacticalHubV4.0"}
        if headers:
            hdrs.update(headers)
        req = urllib.request.Request(url, headers=hdrs)
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            req.add_header("Content-Type", "application/json")
        try:
            if wall_timeout is None:
                with urllib.request.urlopen(req, data=data, timeout=timeout) as resp:
                    raw_text = resp.read().decode("utf-8", errors="replace").strip()
            else:
                box = {"raw": None, "err": None, "resp": None}

                def _worker():
                    try:
                        eff_to = min(timeout, wall_timeout)
                        with urllib.request.urlopen(req, data=data, timeout=eff_to) as resp:
                            box["resp"] = resp
                            box["raw"] = resp.read()
                    except BaseException as exc:
                        box["err"] = exc

                thr = threading.Thread(target=_worker, daemon=True)
                thr.start()
                thr.join(wall_timeout)
                if thr.is_alive():
                    resp_obj = box.get("resp")
                    if resp_obj is not None:
                        sock = getattr(getattr(getattr(resp_obj, "fp", None), "raw", None), "_sock", None)
                        if sock is not None:
                            try:
                                sock.shutdown(2)
                            except Exception:
                                pass
                            try:
                                sock.close()
                            except Exception:
                                pass
                    raise TimeoutError(f"Wall-clock timeout ({wall_timeout}s) exceeded")
                if box["err"] is not None:
                    raise box["err"]
                raw_text = (box["raw"] or b"").decode("utf-8", errors="replace").strip()
            if raw_text.startswith("<"):
                raise ValueError("Returned HTML instead of JSON.")
            return json.loads(raw_text)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries - 1:
                time.sleep(10)
                continue
            raise
    return {}


def http_text(url, headers=None):
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
    hdrs = {"User-Agent": "Mozilla/5.0 TacticalHubV4.0"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with opener.open(req, timeout=35) as resp:
        return resp.read().decode("utf-8", errors="replace")


def parse_llm_json(raw_text):
    """Safely parse a JSON object/array from LLM output, stripping <think> blocks and markdown fences."""
    if not raw_text or not isinstance(raw_text, str):
        return None
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.S | re.I).strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    try:
        return json.loads(cleaned)
    except Exception:
        pass
    # Also handle fences appearing after prose
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, flags=re.I)
    if fence_match:
        try:
            return json.loads(fence_match.group(1).strip())
        except Exception:
            pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(cleaned[start:end + 1])
        except Exception:
            pass
    return None


def _extract_openrouter_text(resp):
    """Extract stripped assistant message text from an OpenAI-compatible OpenRouter response."""
    if not isinstance(resp, dict):
        return ""
    choices = resp.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    msg = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(msg, dict):
        return ""
    content = msg.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for p in content:
            if isinstance(p, dict):
                t = p.get("text")
                if t:
                    parts.append(str(t))
            elif isinstance(p, str):
                parts.append(p)
        return "".join(parts).strip()
    return ""


def _is_mandatory_reasoning_model(model_id):
    low = str(model_id or "").lower()
    return any(tok in low for tok in ("z-ai/", "glm-", "-pro", "-r1", "-max"))


_OPENCC_S2HK = None
_OPENCC_INIT_DONE = False
_HK_SIMP_FALLBACK_MAP = str.maketrans(
    "线盘广动转罗显标强抛恶仅涨净认驱权独讯块调撑带绩评资荡枢纽软业专户订电费疗药单发证险损个价创国发变后国实应张开总战户报担拥拟择据损数时智极构标检气没泽涨点热营环现电画盘码稳竞筑签筹紧线组终经绘统缓编缩绩网置联胜脑脚脱艺虚融补表见观规解计设许证评识译详语误说请调谈谢负财账质购赛趋势车轮轻输转边过运进远适选逻遗重钥镇链锁销错长门闪问间阅队阵限院除险随隐难震面项顺预频题风飞首馆验高",
    "線盤廣動轉羅顯標強拋惡僅漲淨認驅權獨訊塊調撐帶績評資蕩樞紐軟業專戶訂電費療藥單發證險損個價創國發變後國實應張開總戰戶報擔擁擬擇據損數時智極構標檢氣沒澤漲點熱營環現電畫盤碼穩競築簽籌緊線組終經繪統緩編縮績網置聯勝腦腳脫藝虛融補表見觀規解計設許證評識譯詳語誤說請調談謝負財賬質購賽趨勢車輪輕輸轉邊過運進遠適選邏遺重鑰鎮鏈鎖銷錯長門閃問間閱隊陣限院除險隨隱難震面項順預頻題風飛首館驗高",
)
_HK_IDIOM_FIXES = (
    ("户", "戶"),
    ("平臺", "平台"),
    ("臺積電", "台積電"),
    ("臺灣", "台灣"),
    ("後臺", "後台"),
    ("舞臺", "舞台"),
    ("櫃臺", "櫃台"),
    ("中小盤股", "中細價股"),
    ("小盤股", "細價股"),
    ("大盤股", "大型股"),
    ("大盤", "大市"),
    ("市場廣度", "市場寬度"),
    ("廣度極差", "寬度極差"),
    ("廣度惡化", "寬度惡化"),
    ("廣度比率", "寬度比率"),
    ("廣度回升", "寬度回升"),
    ("個股上漲", "個股上升"),
    ("權重股", "重磅股"),
    ("拋壓", "沽壓"),
)


def to_hk_traditional(text):
    """Convert any Simplified Chinese & Mainland equity terms into authentic HK Traditional Chinese."""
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


def call_llm_text(
    prompt,
    expect_json=False,
    temperature=0.2,
    max_tokens=2400,
    system_prompt=None,
    model_override=None,
    fallback_chain=None,
    image_data_url=None,
    wall_timeout=None,
):
    """Unified LLM helper: HK-safe OpenRouter (T2 multi-model + vision + daily USD cap) with Gemini fallback."""
    global _LLM_CIRCUIT_OPEN, _LLM_LAST_CALL_TS, _LLM_ELAPSED_SECS, _LLM_FAIL_STREAK
    if _LLM_CIRCUIT_OPEN or not has_llm_key():
        return ""
    if _LLM_STATS["cost_usd"] >= _LLM_DAILY_COST_CAP_USD:
        print(f"WARN [LLM Cost Cap]: ${_LLM_STATS['cost_usd']:.4f} >= ${_LLM_DAILY_COST_CAP_USD:.2f} daily cap; skipping optional LLM calls.")
        return ""
    if _LLM_ELAPSED_SECS >= _LLM_BUDGET_SECS:
        _LLM_CIRCUIT_OPEN = True
        print(f"WARN [LLM Circuit Open]: total LLM time {_LLM_ELAPSED_SECS:.1f}s >= {_LLM_BUDGET_SECS:.0f}s budget; skipping remaining optional LLM calls.")
        return ""

    if OPENROUTER_KEY:
        _LLM_STATS["provider"] = "openrouter"
        downgraded = _LLM_STATS["cost_usd"] >= _LLM_DOWNGRADE_USD
        if downgraded and not image_data_url:
            candidates = ["qwen/qwen3.8-flash", "qwen/qwen3.7-flash"]
        elif model_override or fallback_chain:
            candidates = [model_override] + list(fallback_chain or []) + [OPENROUTER_MODEL or OPENROUTER_FALLBACK_MODELS[0]]
        else:
            primary_m = OPENROUTER_MODEL or OPENROUTER_FALLBACK_MODELS[0]
            primary_low = primary_m.lower()
            primary_is_free = (":free" in primary_low) or (primary_low == "openrouter/free")
            candidates = [primary_m]
            if OPENROUTER_FALLBACK_MODEL:
                candidates.append(OPENROUTER_FALLBACK_MODEL)
            if primary_is_free:
                candidates.append("openrouter/free" if primary_low != "openrouter/free" else OPENROUTER_FALLBACK_MODELS[1])
            candidates.extend(OPENROUTER_FALLBACK_MODELS)

        models = []
        for m in candidates:
            ms = str(m or "").strip()
            if ms and ms not in models and ms not in _LLM_BLOCKED_MODELS:
                models.append(ms)
        models = models[:3]
        if not models:
            return ""

        sys_msg = system_prompt or (
            "你係香港專業美股及期貨研究員。嚴禁輸出任何簡體字或內地A股術語，必須 100% 使用香港繁體中文及港式美股粵語（如：細價股、大市、市場寬度、沽壓、支持位）。如要求輸出 JSON，必須只回傳一個合法純 JSON object，不可加入任何解釋文字或 markdown 標記。"
            if expect_json
            else "你係香港專業美股及期貨研究員。嚴禁輸出任何簡體字或內地A股術語，請 100% 使用簡潔地道香港繁體中文及港式廣東話作答。"
        )
        user_content = (
            [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": image_data_url}},
            ]
            if image_data_url
            else prompt
        )
        messages = [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": user_content},
        ]
        headers = {
            "Authorization": f"Bearer {OPENROUTER_KEY}",
            "HTTP-Referer": "https://logg1314.github.io/us-momentum-daily/",
            "X-Title": "Tactical War Room V6.2",
        }
        fatal_markers = ("free-models-per-day", "per-day", "insufficient", "credits", "quota", "invalid api key", "unauthorized")
        est_rates = {
            "qwen/qwen3.8-flash": (0.15, 0.47),
            "qwen/qwen3.7-flash": (0.03, 0.13),
            "qwen/qwen3.7-plus": (0.32, 1.28),
            "qwen/qwen3.8-max-0902": (2.00, 6.00),
            "deepseek/deepseek-v4-flash": (0.09, 0.18),
            "deepseek/deepseek-v4-pro": (0.89, 1.50),
            "z-ai/glm-5.3-flash": (0.075, 0.25),
            "z-ai/glm-5.4": (1.40, 4.40),
            "minimax/minimax-m3.1-flash": (0.15, 0.60),
        }

        only_geo_blocked = True
        for idx, model_id in enumerate(models):
            if idx > 0 and _LLM_ELAPSED_SECS >= _LLM_BUDGET_SECS:
                break
            is_free_model = (":free" in model_id.lower()) or (model_id.lower() == "openrouter/free")
            min_gap = 1.5 if is_free_model else 0.4
            if _LLM_LAST_CALL_TS > 0:
                wait_s = min_gap - (time.time() - _LLM_LAST_CALL_TS)
                if wait_s > 0:
                    time.sleep(wait_s)
            _LLM_STATS["calls"] += 1
            _LLM_LAST_CALL_TS = time.time()
            eff_timeout = int(wall_timeout or (35 if is_free_model else 60))
            is_reas = _is_mandatory_reasoning_model(model_id) or any(k in model_id.lower() for k in ("deepseek-v4", "-r1", "/r1"))
            eff_max_tok = max(4096, int(max_tokens or 4096)) if is_reas else max(1200, int(max_tokens or 3200))
            payload = {
                "model": model_id,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": eff_max_tok,
            }
            if is_free_model or _is_mandatory_reasoning_model(model_id):
                payload["reasoning"] = {"effort": "low"}
            else:
                payload["reasoning"] = {"enabled": False}
            if expect_json and not is_free_model:
                payload["response_format"] = {"type": "json_object"}
            t0 = time.monotonic()
            try:
                res = http_json(OPENROUTER_URL, payload=payload, headers=headers, retries=1, timeout=eff_timeout, wall_timeout=eff_timeout)
            except urllib.error.HTTPError as e:
                err_body = ""
                try:
                    err_body = e.read().decode("utf-8", errors="replace").replace("\n", " ")[:260]
                except Exception:
                    pass
                print(f"WARN [OpenRouter {model_id} HTTP {e.code}]: {err_body}")
                low_err = err_body.lower()
                if e.code in (401, 402) or (
                    e.code == 429 and any(k in low_err for k in ("per-day", "daily", "credits", "quota"))
                ):
                    _LLM_CIRCUIT_OPEN = True
                    return ""
                if e.code in (403, 404):
                    _LLM_BLOCKED_MODELS.add(model_id)
                    print(f"INFO [OpenRouter]: blocking {model_id} for rest of run (HTTP {e.code}); trying fallback.")
                    continue
                only_geo_blocked = False
                if e.code == 400 and any(k in low_err for k in ("reasoning", "response_format", "unsupported", "image")) and (_LLM_ELAPSED_SECS + (time.monotonic() - t0)) < _LLM_BUDGET_SECS:
                    payload_retry = {k: v for k, v in payload.items() if k != "response_format"}
                    if "reasoning" in low_err:
                        payload_retry.pop("reasoning", None)
                    elif not is_free_model:
                        payload_retry["reasoning"] = {"effort": "low"}
                    t1 = time.monotonic()
                    try:
                        res = http_json(OPENROUTER_URL, payload=payload_retry, headers=headers, retries=1, timeout=min(45, eff_timeout), wall_timeout=min(45, eff_timeout))
                    except Exception as e2:
                        print(f"WARN [OpenRouter {model_id} HTTP 400 retry]: {e2}")
                        if idx + 1 < len(models):
                            time.sleep(1.5)
                        continue
                    finally:
                        _LLM_ELAPSED_SECS += time.monotonic() - t1
                else:
                    if idx + 1 < len(models):
                        time.sleep(2.0 if is_free_model else 1.0)
                    continue
            except Exception as e:
                only_geo_blocked = False
                print(f"WARN [OpenRouter {model_id}]: {e}")
                if idx + 1 < len(models):
                    time.sleep(2.0 if is_free_model else 1.0)
                continue
            finally:
                _LLM_ELAPSED_SECS += time.monotonic() - t0

            if isinstance(res, dict) and res.get("error"):
                err_obj = res.get("error")
                err_txt = json.dumps(err_obj, ensure_ascii=False)[:240] if isinstance(err_obj, (dict, list)) else str(err_obj)[:240]
                print(f"WARN [OpenRouter {model_id} error]: {err_txt}")
                err_code = err_obj.get("code") if isinstance(err_obj, dict) else None
                if err_code in (401, 402) or any(k in err_txt.lower() for k in fatal_markers):
                    _LLM_CIRCUIT_OPEN = True
                    return ""
                if err_code in (403, 404):
                    _LLM_BLOCKED_MODELS.add(model_id)
                    continue
                only_geo_blocked = False
                if idx + 1 < len(models):
                    time.sleep(2.0 if is_free_model else 1.0)
                continue

            only_geo_blocked = False
            txt = _extract_openrouter_text(res)
            if not txt:
                ch0 = (res.get("choices") or [{}])[0] if isinstance(res, dict) and isinstance(res.get("choices"), list) and res.get("choices") else {}
                msg0 = ch0.get("message") if isinstance(ch0, dict) and isinstance(ch0.get("message"), dict) else {}
                res_model = (res.get("model") if isinstance(res, dict) else "") or model_id
                fin_reason = ch0.get("finish_reason") if isinstance(ch0, dict) else None
                has_reasoning = bool(msg0.get("reasoning") or msg0.get("reasoning_details"))
                print(f"WARN [OpenRouter {model_id}]: empty response content (model={res_model}, finish_reason={fin_reason}, has_reasoning={has_reasoning})")
                if idx + 1 < len(models):
                    time.sleep(2.0 if is_free_model else 1.0)
                continue

            if expect_json and parse_llm_json(txt) is None:
                print(f"WARN [OpenRouter {model_id}]: unparseable JSON response")
                if idx + 1 < len(models):
                    time.sleep(2.0 if is_free_model else 1.0)
                    continue
                break

            usage = res.get("usage") if isinstance(res, dict) and isinstance(res.get("usage"), dict) else {}
            p_tok = int(usage.get("prompt_tokens") or 0)
            c_tok = int(usage.get("completion_tokens") or 0)
            _LLM_STATS["prompt_tokens"] += p_tok
            _LLM_STATS["completion_tokens"] += c_tok
            raw_cost = usage.get("cost")
            used_model = str((res or {}).get("model") or model_id)
            if isinstance(raw_cost, (int, float)) and not isinstance(raw_cost, bool):
                _LLM_STATS["cost_usd"] += float(raw_cost)
            elif not is_free_model and (p_tok > 0 or c_tok > 0):
                rate = est_rates.get(model_id.lower()) or est_rates.get(used_model.lower())
                if rate:
                    _LLM_STATS["cost_usd"] += (p_tok * rate[0] + c_tok * rate[1]) / 1e6

            _LLM_FAIL_STREAK = 0
            _LLM_STATS["ok"] += 1
            _LLM_STATS["last_model"] = used_model
            if used_model not in _LLM_STATS["models_used"]:
                _LLM_STATS["models_used"].append(used_model)
            return to_hk_traditional(txt)

        if not only_geo_blocked:
            _LLM_FAIL_STREAK += 1
            if _LLM_FAIL_STREAK >= 3 or _LLM_ELAPSED_SECS >= _LLM_BUDGET_SECS:
                _LLM_CIRCUIT_OPEN = True
                print(f"WARN [LLM Circuit Open]: fail_streak={_LLM_FAIL_STREAK}, elapsed={_LLM_ELAPSED_SECS:.1f}s — skipping remaining optional LLM calls.")
        return ""

    if GEMINI_KEY:
        _LLM_STATS["provider"] = "gemini"
        _LLM_STATS["calls"] += 1
        gen_cfg = {"temperature": temperature}
        if expect_json:
            gen_cfg["responseMimeType"] = "application/json"
        if max_tokens:
            gen_cfg["maxOutputTokens"] = max_tokens
        g_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_KEY}"
        g_body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": gen_cfg,
        }
        try:
            g_res = http_json(g_url, payload=g_body, retries=1, timeout=35, wall_timeout=35)
            txt = g_res["candidates"][0]["content"]["parts"][0]["text"].strip()
            if txt:
                _LLM_FAIL_STREAK = 0
                _LLM_STATS["ok"] += 1
                _LLM_STATS["last_model"] = "gemini-2.5-flash"
                return to_hk_traditional(txt)
        except Exception as e:
            print(f"WARN [Gemini]: {e}")
    return ""


def map_sic_to_sector_etf(sic_upper):
    if any(k in sic_upper for k in ("SEMICONDUCTOR", "CHIP", "INTEGRATED CIRCUIT")):
        return "半導體", "SOXX"
    if any(k in sic_upper for k in ("SOFTWARE", "COMPUTER", "DATA PROCESSING", "ELECTRONIC", "PREPACKAGED")):
        return "科技軟件", "XLK"
    if any(k in sic_upper for k in ("PHARMACEUTICAL", "BIOLOGICAL", "MEDICAL", "SURGICAL", "HEALTH", "HOSPITAL")):
        return "醫療生科", "XLV"
    if any(k in sic_upper for k in ("PETROLEUM", "CRUDE", "OIL", "NATURAL GAS", "ENERGY")):
        return "能源石油", "XLE"
    if any(k in sic_upper for k in ("BANK", "INSURANCE", "FINANC", "INVESTMENT", "CREDIT", "SECURITY BROKER")):
        return "金融保險", "XLF"
    if any(k in sic_upper for k in ("RETAIL", "GROCERY", "FOOD", "BEVERAGE", "SUPERMARKET", "SOAP", "COSMETIC")):
        return "消費零售", "XLP"
    if any(k in sic_upper for k in ("MOTOR VEHICLE", "RESTAURANT", "HOTEL", "APPAREL", "ENTERTAINMENT", "TRAVEL")):
        return "可選消費", "XLY"
    if any(k in sic_upper for k in ("TELECOM", "BROADCAST", "COMMUNICATION", "MEDIA", "ADVERTISING")):
        return "通訊傳媒", "XLC"
    if any(k in sic_upper for k in ("AEROSPACE", "DEFENSE", "MACHINERY", "AIRLINE", "RAILROAD", "CONSTRUCTION", "INDUSTRIAL")):
        return "工業基建", "XLI"
    if any(k in sic_upper for k in ("MINING", "GOLD", "SILVER", "COPPER", "STEEL", "CHEMICAL", "METAL")):
        return "金屬材料", "XLB"
    if any(k in sic_upper for k in ("REAL ESTATE", "REIT")):
        return "房地產", "XLRE"
    if any(k in sic_upper for k in ("ELECTRIC", "UTILITIES", "WATER SUPPLY")):
        return "公用事業", "XLU"
    return "美股普通股", "SPY"


def get_ticker_profile(ticker):
    try:
        url = f"{BASE_URL}/v3/reference/tickers/{ticker}?apiKey={API_KEY}"
        res = http_json(url).get("results") or {}
        t_type = (res.get("type") or "").upper()
        name = (res.get("name") or "").upper()
        if t_type not in ("CS", "ADRC"):
            return None
        for kw in BLOCKED_NAME_KEYWORDS:
            if kw in name:
                return None
        sic = (res.get("sic_description") or "").upper()
        sec_label, etf = map_sic_to_sector_etf(sic)
        return {"ticker": ticker, "type": t_type, "sector": sec_label, "etf": etf}
    except Exception:
        return None


def is_us_session_closed_for_date(bar_date, now_et=None):
    now_et = now_et or datetime.now(US_EASTERN)
    today_et = now_et.date().isoformat()
    if bar_date < today_et:
        return True
    if bar_date > today_et:
        return False
    cutoff = (13, 30) if bar_date in KNOWN_US_HALF_DAYS else (16, 30)
    return (now_et.hour, now_et.minute) >= cutoff


def get_daily_bars(ticker, calendar_days=DAILY_CALENDAR_DAYS):
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=calendar_days)
    url = (
        f"{BASE_URL}/v2/aggs/ticker/{ticker}/range/1/day/"
        f"{start.isoformat()}/{end.isoformat()}?adjusted=true&sort=asc&limit=5000&apiKey={API_KEY}"
    )
    raw = http_json(url).get("results", [])
    now_et = datetime.now(US_EASTERN)
    out = []
    for b in raw:
        if "t" in b:
            b_dt = datetime.fromtimestamp(b["t"] / 1000.0, timezone.utc).strftime("%Y-%m-%d")
            if not is_us_session_closed_for_date(b_dt, now_et=now_et):
                continue
        out.append(b)
    return out


def get_hourly_bars(ticker, calendar_days=HOURLY_CALENDAR_DAYS):
    try:
        end = datetime.now(timezone.utc).date()
        start = end - timedelta(days=calendar_days)
        url = (
            f"{BASE_URL}/v2/aggs/ticker/{ticker}/range/1/hour/"
            f"{start.isoformat()}/{end.isoformat()}?adjusted=true&sort=asc&limit=5000&apiKey={API_KEY}"
        )
        raw = http_json(url).get("results", [])[-220:]
        out_h = []
        for b in raw:
            item = {
                "time": int(b["t"] // 1000),
                "open": round(float(b["o"]), 2),
                "high": round(float(b["h"]), 2),
                "low": round(float(b["l"]), 2),
                "close": round(float(b["c"]), 2),
                "volume": int(b.get("v", 0)),
            }
            if b.get("vw"):
                item["vw"] = round(float(b["vw"]), 4)
            if b.get("n"):
                item["n"] = int(b["n"])
            out_h.append(item)
        return out_h
    except Exception:
        return []


def format_daily_candles(bars, limit=1300, decimals=2):
    out_d = []
    for b in bars[-limit:]:
        item = {
            "time": b["time"] if isinstance(b.get("time"), str) else datetime.fromtimestamp(b["t"] / 1000, timezone.utc).strftime("%Y-%m-%d"),
            "open": round(float(b.get("o", b.get("open", 0))), decimals),
            "high": round(float(b.get("h", b.get("high", 0))), decimals),
            "low": round(float(b.get("l", b.get("low", 0))), decimals),
            "close": round(float(b.get("c", b.get("close", 0))), decimals),
            "volume": int(b.get("v", b.get("volume", 0)) or 0),
        }
        if b.get("vw"):
            item["vw"] = round(float(b["vw"]), decimals)
        if b.get("n"):
            item["n"] = int(b["n"])
        out_d.append(item)
    return out_d


def calc_ema_list(closes, period):
    if not closes:
        return []
    k = 2.0 / (period + 1.0)
    out = [closes[0]]
    for c in closes[1:]:
        out.append(c * k + out[-1] * (1.0 - k))
    return out


def build_mini_candle_payload(daily_bars, tail=120, decimals=2):
    if not daily_bars:
        return []
    closes = [float(b.get("c", b.get("close", 0))) for b in daily_bars]
    ema10 = calc_ema_list(closes, 10)
    ema21 = calc_ema_list(closes, 21)
    ema50 = calc_ema_list(closes, 50)
    start_idx = max(0, len(daily_bars) - tail)
    out = []
    for i in range(start_idx, len(daily_bars)):
        b = daily_bars[i]
        out.append([
            round(float(b.get("o", b.get("open", 0))), decimals),
            round(float(b.get("h", b.get("high", 0))), decimals),
            round(float(b.get("l", b.get("low", 0))), decimals),
            round(float(b.get("c", b.get("close", 0))), decimals),
            round(ema21[i], decimals),
            round(ema50[i], decimals),
            round(ema10[i], decimals),
        ])
    return out


def calc_rsi14(closes):
    if len(closes) < 16:
        return 50.0
    gains, losses = [], []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_g = sum(gains[:14]) / 14.0
    avg_l = sum(losses[:14]) / 14.0
    for i in range(14, len(gains)):
        avg_g = (avg_g * 13 + gains[i]) / 14.0
        avg_l = (avg_l * 13 + losses[i]) / 14.0
    if avg_l == 0:
        return 100.0
    return round(100.0 - (100.0 / (1.0 + avg_g / avg_l)), 1)


def calc_atr14_series(bars):
    if len(bars) < 2:
        return [1.0] * len(bars)
    trs = [bars[0]["h"] - bars[0]["l"]]
    for i in range(1, len(bars)):
        h, l, pc = bars[i]["h"], bars[i]["l"], bars[i - 1]["c"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    atrs = []
    for i in range(len(trs)):
        w = trs[max(0, i - 13): i + 1]
        atrs.append(sum(w) / len(w))
    return atrs


def calc_metrics(bars, decimals=2):
    closes = [b["c"] for b in bars]
    c = closes[-1]
    prev = closes[-2] if len(closes) >= 2 else c
    c20 = closes[-21] if len(closes) >= 21 else closes[0]
    c60 = closes[-61] if len(closes) >= 61 else closes[0]
    chg1d = ((c - prev) / prev) * 100.0 if prev else 0.0
    chg20d = ((c - c20) / c20) * 100.0 if c20 else 0.0
    chg60d = ((c - c60) / c60) * 100.0 if c60 else 0.0

    ema10 = calc_ema_list(closes, 10)[-1]
    ema21 = calc_ema_list(closes, 21)[-1]
    ma50 = sum(closes[-50:]) / min(len(closes), 50)
    atr14 = calc_atr14_series(bars)[-1]
    atr_pct = round((atr14 / c) * 100.0, 2) if c > 0 else 1.5
    atr_dist50 = round((c - ma50) / atr14, 2) if atr14 > 0 else 0.0
    low10 = min(b["l"] for b in bars[-10:])
    stop = round(min(low10, c - 1.5 * atr14), decimals)

    dvols = [b["c"] * b.get("v", 0) for b in bars]
    avg_dv20 = (sum(dvols[-21:-1]) / 20.0) if len(dvols) >= 21 else max(1.0, dvols[-1])
    vol_ratio = round(dvols[-1] / avg_dv20, 2) if avg_dv20 > 0 else 1.0
    dollar_vol_m = round(dvols[-1] / 1_000_000.0, 1)

    ranges = [((b["h"] - b["l"]) / b["c"]) for b in bars[-20:] if b["c"] > 0]
    r5_avg = sum(ranges[-5:]) / max(1, len(ranges[-5:]))
    r20_avg = sum(ranges) / max(1, len(ranges))
    tightness = round(r5_avg / r20_avg, 2) if r20_avg > 0 else 1.0

    high20 = max(b["h"] for b in bars[-20:])
    dist_high20 = round(((high20 - c) / high20) * 100.0, 1) if high20 > 0 else 0.0
    high252 = max(b["h"] for b in bars[-252:])
    dist_52w_high = round(((high252 - c) / high252) * 100.0, 1) if high252 > 0 else 0.0
    adr_vals = [((b["h"] - b["l"]) / b["l"]) * 100.0 for b in bars[-20:] if b["l"] > 0]
    adr_pct = round(sum(adr_vals) / max(1, len(adr_vals)), 2) if adr_vals else atr_pct
    ext_ema10_adr = round((((c - ema10) / ema10) * 100.0) / max(0.5, adr_pct), 2) if ema10 > 0 else 0.0
    last_rng = bars[-1]["h"] - bars[-1]["l"]
    dcr = round(((c - bars[-1]["l"]) / last_rng) * 100.0, 0) if last_rng > 0 else 50.0

    # V5.6 Institutional Order Footprint using Massive vw (True VWAP) & n (Trade Count)
    trade_sizes = []
    for b_item in bars[-21:]:
        n_tr = float(b_item.get("n") or 0)
        v_sh = float(b_item.get("v", b_item.get("volume", 0)) or 0)
        px_vw = float(b_item.get("vw") or b_item.get("c", b_item.get("close", 0)) or 0)
        if n_tr > 0 and v_sh > 0 and px_vw > 0:
            trade_sizes.append((v_sh * px_vw) / n_tr)
    inst_order_ratio = 1.0
    if len(trade_sizes) >= 6 and bars[-1].get("n"):
        last_ts = trade_sizes[-1]
        prev_ts = trade_sizes[:-1]
        avg_ts = sum(prev_ts) / max(1, len(prev_ts))
        if avg_ts > 0:
            inst_order_ratio = round(last_ts / avg_ts, 2)
    true_vwap = round(float(bars[-1].get("vw") or c), decimals)
    above_true_vwap = bool(c >= true_vwap)
    inst_accum = bool(inst_order_ratio >= 1.65 and above_true_vwap and dcr >= 55 and chg1d >= -0.5)

    return {
        "close": round(c, decimals), "chg1d": round(chg1d, 2),
        "chg20d": round(chg20d, 2), "chg60d": round(chg60d, 2),
        "rsi14": calc_rsi14(closes), "atr14": round(atr14, decimals),
        "atr_pct": atr_pct, "adr_pct": adr_pct, "atr_dist50": atr_dist50,
        "ext_ema10_adr": ext_ema10_adr,
        "above_ema10": c >= ema10, "above_ema21": c >= ema21, "above_ma50": c >= ma50,
        "stop": stop, "vol_ratio": vol_ratio,
        "dollar_vol_m": dollar_vol_m, "tightness": tightness,
        "dist_high20": dist_high20, "dist_52w_high": dist_52w_high, "dcr": dcr,
        "inst_order_ratio": inst_order_ratio, "inst_accum": inst_accum,
        "true_vwap": true_vwap, "above_true_vwap": above_true_vwap,
    }


_DIVIDEND_CACHE = {}


def get_dividends(ticker, lookback_days=400):
    """Fetch cash dividends via Massive /v3/reference/dividends for Adj Close REL calculation."""
    if ticker in _DIVIDEND_CACHE:
        return _DIVIDEND_CACHE[ticker]
    if not API_KEY:
        _DIVIDEND_CACHE[ticker] = []
        return []
    try:
        start = (datetime.now(timezone.utc).date() - timedelta(days=lookback_days)).isoformat()
        url = (
            f"{BASE_URL}/v3/reference/dividends?ticker={urllib.parse.quote(ticker)}"
            f"&ex_dividend_date.gte={start}&limit=50&apiKey={API_KEY}"
        )
        res = http_json(url, retries=2).get("results", []) or []
        out = []
        for item in res:
            ex_d = str(item.get("ex_dividend_date") or "")[:10]
            amt = float(item.get("cash_amount") or 0.0)
            if ex_d and amt > 0:
                out.append((ex_d, amt))
        _DIVIDEND_CACHE[ticker] = out
        return out
    except Exception as e:
        print(f"WARN [Dividends {ticker}]: {e}")
        _DIVIDEND_CACHE[ticker] = []
        return []


def _bar_date_str(b):
    if isinstance(b.get("time"), str):
        return b["time"][:10]
    if "t" in b:
        return datetime.fromtimestamp(b["t"] / 1000.0, timezone.utc).strftime("%Y-%m-%d")
    return ""


def build_adj_close_map(bars, dividends=None):
    """
    Build {YYYY-MM-DD: adj_close} using CRSP / Yahoo Finance backward dividend factor.
    Split-only Close is preserved separately for price/EMA/stop calculations (V2.2 dual-price spec).
    """
    date_close = []
    for b in bars:
        d = _bar_date_str(b)
        c = float(b.get("c", b.get("close", 0.0)) or 0.0)
        if d and c > 0:
            date_close.append((d, c))
    if not date_close:
        return {}
    div_by_date = {}
    for ex_d, amt in (dividends or []):
        if ex_d and amt > 0:
            div_by_date[ex_d] = div_by_date.get(ex_d, 0.0) + float(amt)

    # Walk backward: if date_close[i] is an ex-div date, bars < i multiply by (1 - div / close[i-1])
    n = len(date_close)
    adj_map = {}
    cum_factor = 1.0
    for i in range(n - 1, -1, -1):
        d, c = date_close[i]
        adj_map[d] = c * cum_factor
        if d in div_by_date and i > 0:
            prev_c = date_close[i - 1][1]
            if prev_c > div_by_date[d] and prev_c > 0:
                cum_factor *= (1.0 - div_by_date[d] / prev_c)
    return adj_map


def _rolling_z_100(series, window=50, scale=2.0, min_sd=0.0075):
    out = []
    for i in range(len(series)):
        w = series[max(0, i - window + 1): i + 1]
        if len(w) < 5:
            out.append(100.0)
            continue
        mu = sum(w) / len(w)
        var = sum((x - mu) ** 2 for x in w) / len(w)
        sd = math.sqrt(var)
        sd_eff = max(sd, min_sd)
        out.append(100.0 + ((series[i] - mu) / sd_eff) * scale if sd > 1e-9 else 100.0)
    return out


def calc_rel_metrics(bars, spy_bars, rsp_bars=None, divs=None, spy_divs=None, rsp_divs=None, vol_ratio=1.0):
    """
    Unified date-aligned dividend-adjusted REL & RRG engine (V5.1).
    Guarantees trail[-1] == [rel60, rel20] with zero intermediate rounding drift.
    """
    adj_a = build_adj_close_map(bars, divs)
    adj_s = build_adj_close_map(spy_bars, spy_divs)
    adj_r = build_adj_close_map(rsp_bars, rsp_divs) if rsp_bars else {}

    common = sorted(d for d in adj_a.keys() if d in adj_s)
    if len(common) < 22:
        return {
            "rel5": 0.0, "rel20": 0.0, "rel60": 0.0, "drel": 0.0,
            "rel20_rsp": 0.0, "beta120": 1.0, "alpha20": 0.0, "rel20_z": 0.0,
            "rs_20d_high": False, "early_turn": False,
            "trail": [], "jdk_trail": [], "rs_ratio": 100.0, "rs_momentum": 100.0,
        }

    def _rel_at(end_idx, n_days):
        if end_idx - n_days < 0:
            return 0.0
        d1, d0 = common[end_idx], common[end_idx - n_days]
        r_a = (adj_a[d1] / adj_a[d0] - 1.0) * 100.0
        r_s = (adj_s[d1] / adj_s[d0] - 1.0) * 100.0
        return r_a - r_s

    last_i = len(common) - 1
    rel5_raw = _rel_at(last_i, 5)
    rel20_raw = _rel_at(last_i, 20)
    rel60_raw = _rel_at(last_i, 60) if last_i >= 60 else _rel_at(last_i, last_i)
    rel5 = round(rel5_raw, 2)
    rel20 = round(rel20_raw, 2)
    rel60 = round(rel60_raw, 2)
    drel = round(rel20_raw - rel60_raw, 2)

    # REL20 vs RSP (Equal Weight S&P 500)
    rel20_rsp = 0.0
    if adj_r:
        common_r = sorted(d for d in adj_a.keys() if d in adj_r)
        if len(common_r) >= 21:
            d1, d0 = common_r[-1], common_r[-21]
            rel20_rsp = round(((adj_a[d1] / adj_a[d0]) - (adj_r[d1] / adj_r[d0])) * 100.0, 2)

    # 120D Beta & Beta-Adjusted Alpha20
    ret_a, ret_s = [], []
    start_b = max(1, len(common) - 120)
    for i in range(start_b, len(common)):
        d1, d0 = common[i], common[i - 1]
        ret_a.append(adj_a[d1] / adj_a[d0] - 1.0)
        ret_s.append(adj_s[d1] / adj_s[d0] - 1.0)
    beta120 = 1.0
    if len(ret_s) >= 20:
        ma = sum(ret_a) / len(ret_a)
        ms = sum(ret_s) / len(ret_s)
        var_s = sum((x - ms) ** 2 for x in ret_s)
        if var_s > 1e-12:
            cov = sum((a - ma) * (s - ms) for a, s in zip(ret_a, ret_s))
            beta120 = round(cov / var_s, 2)

    r_a20 = (adj_a[common[-1]] / adj_a[common[-21]] - 1.0) * 100.0
    r_s20 = (adj_s[common[-1]] / adj_s[common[-21]] - 1.0) * 100.0
    alpha20 = round(r_a20 - beta120 * r_s20, 2)

    # Volatility-normalized REL20 (20D active return z-score)
    rel20_z = 0.0
    if len(ret_a) >= 20:
        act20 = [(a - s) for a, s in zip(ret_a[-20:], ret_s[-20:])]
        mu_act = sum(act20) / len(act20)
        var_act = sum((x - mu_act) ** 2 for x in act20) / len(act20)
        sigma_20d = math.sqrt(var_act) * math.sqrt(20.0) * 100.0
        if sigma_20d > 0.05:
            rel20_z = round(rel20_raw / sigma_20d, 2)

    # RS Line 20D High & Early Turn 4-Gate Radar (SYSTEM_BRAIN V2.2)
    rs_series = [adj_a[d] / adj_s[d] for d in common]
    rs_20d_high = False
    if len(rs_series) >= 20:
        prev19_max = max(rs_series[-20:-1])
        rs_20d_high = prev19_max > 0 and (rs_series[-1] >= prev19_max * 0.9999)

    closes_raw = [float(b.get("c", b.get("close", 0.0)) or 0.0) for b in bars]
    ema21_last = calc_ema_list(closes_raw, 21)[-1] if closes_raw else 0.0
    dist_ema21_pct = ((closes_raw[-1] - ema21_last) / ema21_last * 100.0) if ema21_last > 0 else 99.0
    early_turn = bool(
        (-5.0 <= rel60 <= 8.0)
        and (rel5 >= 1.5)
        and ((0.0 <= dist_ema21_pct < 2.0) or rs_20d_high)
        and (vol_ratio >= 1.15)
    )

    # Classic REL60 x REL20 trail (5 daily steps, strictly matching [rel60, rel20] at endpoint)
    trail = []
    if len(common) >= 65:
        for offset in range(4, -1, -1):
            idx = last_i - offset
            trail.append([round(_rel_at(idx, 60), 2), round(_rel_at(idx, 20), 2)])

    # JdK-style RRG (RS-Ratio & RS-Momentum, 5 weekly points)
    jdk_trail = []
    rs_ratio_last, rs_mom_last = 100.0, 100.0
    if len(rs_series) >= 90:
        rs_norm = []
        for i in range(len(rs_series)):
            w = rs_series[max(0, i - 49): i + 1]
            sma50 = sum(w) / len(w)
            rs_norm.append(rs_series[i] / sma50 if sma50 > 0 else 1.0)
        ratio_s = _rolling_z_100(rs_norm, window=50, scale=2.0, min_sd=0.0075)
        roc10 = [0.0] * len(ratio_s)
        for i in range(10, len(ratio_s)):
            roc10[i] = (ratio_s[i] / ratio_s[i - 10] - 1.0) * 100.0 if ratio_s[i - 10] > 0 else 0.0
        mom_s = _rolling_z_100(roc10, window=50, scale=2.0, min_sd=0.75)
        for k in range(4, -1, -1):
            idx = len(ratio_s) - 1 - k * 5
            if idx >= 0:
                jdk_trail.append([round(ratio_s[idx], 2), round(mom_s[idx], 2)])
        if jdk_trail:
            rs_ratio_last, rs_mom_last = jdk_trail[-1][0], jdk_trail[-1][1]

    return {
        "rel5": rel5,
        "rel20": rel20,
        "rel60": rel60,
        "drel": drel,
        "rel20_rsp": rel20_rsp,
        "beta120": beta120,
        "alpha20": alpha20,
        "rel20_z": rel20_z,
        "rs_20d_high": rs_20d_high,
        "early_turn": early_turn,
        "trail": trail,
        "jdk_trail": jdk_trail,
        "rs_ratio": rs_ratio_last,
        "rs_momentum": rs_mom_last,
    }


def calc_rrg_trail(bars, spy_bars, steps=5):
    return calc_rel_metrics(bars, spy_bars)["trail"]


def calc_5d_regime_score(r5, r10, t2108, idx_ma_pass, spy_atr_pct, up4, dn4):
    s_r5 = max(0.0, min(1.0, (r5 - 0.2) / 1.4)) * 20.0
    s_r10 = max(0.0, min(1.0, (r10 - 0.3) / 1.1)) * 10.0
    f_ratio = round(s_r5 + s_r10, 1)
    f_t2108 = round(max(0.0, min(1.0, (t2108 - 15.0) / 55.0)) * 25.0, 1)
    f_ma = round((max(0, min(8, idx_ma_pass)) / 8.0) * 25.0, 1)
    f_vol = round(max(0.0, min(1.0, (2.7 - spy_atr_pct) / 2.0)) * 10.0, 1)
    f_pulse = round(((up4 / (up4 + dn4)) if (up4 + dn4) > 0 else 0.5) * 10.0, 1)
    total = round(f_ratio + f_t2108 + f_ma + f_vol + f_pulse)
    return max(0, min(100, total))


def filter_common_stocks(candidates, limit):
    verified = []
    for _, sym in candidates:
        if len(verified) >= limit:
            break
        prof = get_ticker_profile(sym)
        if prof:
            verified.append(prof)
    return verified


def build_index_ma_history(index_bars_map, dates):
    date_ma_pass = {d: 0 for d in dates}
    spy_atr_pct_by_date = {d: 1.5 for d in dates}
    for sym, bars in index_bars_map.items():
        if len(bars) < 50:
            continue
        closes = [b["c"] for b in bars]
        ema21 = calc_ema_list(closes, 21)
        atrs = calc_atr14_series(bars)
        bar_dates = [datetime.fromtimestamp(b["t"] / 1000, timezone.utc).strftime("%Y-%m-%d") for b in bars]
        idx_map = {bd: i for i, bd in enumerate(bar_dates)}
        for d in dates:
            i = idx_map.get(d)
            if i is None or i < 49:
                continue
            c = closes[i]
            ma50 = sum(closes[i - 49: i + 1]) / 50.0
            if c >= ema21[i]:
                date_ma_pass[d] += 1
            if c >= ma50:
                date_ma_pass[d] += 1
            if sym == "SPY" and c > 0:
                spy_atr_pct_by_date[d] = round((atrs[i] / c) * 100.0, 2)
    return date_ma_pass, spy_atr_pct_by_date


def fetch_grouped_market_scan(spy_bars, index_bars_map):
    need_days = BREADTH_BACKFILL_DAYS + 11
    dates = [datetime.fromtimestamp(b["t"] / 1000, timezone.utc).strftime("%Y-%m-%d") for b in spy_bars[-need_days:]]
    if len(dates) < 2:
        empty_br = {"up4": 0, "dn4": 0, "adv_pct": 50.0, "ratio5d": 1.0, "ratio10d": 1.0, "t2108": 50.0, "pct_above50": 50.0, "pct_above200": 50.0, "net_nhnl": 0, "total_scanned": 0, "idx_ma_pass": 4, "spy_atr_pct": 1.5, "score": 50, "score_ema5": 50.0, "score_sma10": 50.0}
        return empty_br, [], [], []

    grouped_cache = {}
    for d in dates:
        try:
            u = f"{BASE_URL}/v2/aggs/grouped/locale/us/market/stocks/{d}?adjusted=true&apiKey={API_KEY}"
            rows = http_json(u).get("results", [])
            grouped_cache[d] = {r["T"]: r for r in rows if "T" in r and "c" in r}
        except Exception:
            grouped_cache[d] = {}

    date_ma_pass, spy_atr_pct_map = build_index_ma_history(index_bars_map, dates)

    daily_stats = []
    for idx in range(1, len(dates)):
        d0, d1 = dates[idx], dates[idx - 1]
        m0, m1 = grouped_cache.get(d0, {}), grouped_cache.get(d1, {})
        u4 = dn4 = adv = total = 0
        for sym, r0 in m0.items():
            r1 = m1.get(sym)
            if not r1:
                continue
            if r0["c"] >= 5 and r0.get("v", 0) >= 100000 and r1["c"] > 0:
                total += 1
                pct = (r0["c"] - r1["c"]) / r1["c"]
                if pct > 0:
                    adv += 1
                if pct >= 0.04:
                    u4 += 1
                elif pct <= -0.04:
                    dn4 += 1
        adv_pct = round((adv / max(1, total)) * 100.0, 1)
        daily_stats.append({
            "full_date": d0, "date": d0[5:], "up4": u4, "dn4": dn4,
            "adv_pct": adv_pct, "total": total,
            "idx_ma_pass": date_ma_pass.get(d0, 4),
            "spy_atr_pct": spy_atr_pct_map.get(d0, 1.5),
        })

    raw_history = []
    for i in range(len(daily_stats)):
        win5 = daily_stats[max(0, i - 4): i + 1]
        win10 = daily_stats[max(0, i - 9): i + 1]
        r5 = round(sum(x["up4"] for x in win5) / max(1, sum(x["dn4"] for x in win5)), 2)
        r10 = round(sum(x["up4"] for x in win10) / max(1, sum(x["dn4"] for x in win10)), 2)
        # Phase 0 (V5.3): Never fabricate synthetic T2108/MA50/MA200/NHNL.
        # Real historical MA/NHNL comes from Screener breadth_dual.history.
        sc = calc_5d_regime_score(r5, r10, 50.0, daily_stats[i]["idx_ma_pass"], daily_stats[i]["spy_atr_pct"], daily_stats[i]["up4"], daily_stats[i]["dn4"])
        raw_history.append({
            "full_date": daily_stats[i]["full_date"],
            "date": daily_stats[i]["date"], "up4": daily_stats[i]["up4"], "dn4": daily_stats[i]["dn4"],
            "r5": r5, "r10": r10, "t2108": None, "ma50": None, "ma200": None, "nhnl": None, "score": sc,
        })

    scores_all = [x["score"] for x in raw_history]
    ema5_scores = calc_ema_list(scores_all, 5)
    for i in range(len(raw_history)):
        raw_history[i]["score_ema5"] = round(ema5_scores[i], 1)
        w10 = scores_all[max(0, i - 9): i + 1]
        raw_history[i]["score_sma10"] = round(sum(w10) / len(w10), 1)

    breadth_history = raw_history[-BREADTH_BACKFILL_DAYS:]
    latest_h = breadth_history[-1]
    latest_raw = daily_stats[-1]

    m_now = grouped_cache.get(dates[-1], {})
    m_prev = grouped_cache.get(dates[-2], {})
    m_10d = grouped_cache.get(dates[-10], {}) if len(dates) >= 10 else m_prev

    ep_raw, rs_raw = [], []
    for sym, r0 in m_now.items():
        if not sym.isalpha() or len(sym) > 5:
            continue
        r1 = m_prev.get(sym)
        if not r1 or r1["c"] <= 0:
            continue
        c, v = r0["c"], r0.get("v", 0)
        if c < 8 or v < 250000 or (c * v) < 5_000_000:
            continue
        pct1d = (c - r1["c"]) / r1["c"]
        if pct1d >= 0.08 and v >= 500000:
            ep_raw.append((pct1d * (v * c), sym))
        r10_row = m_10d.get(sym)
        if r10_row and r10_row["c"] > 0:
            pct10 = (c - r10_row["c"]) / r10_row["c"]
            if pct10 >= 0.12 and pct1d > -0.03:
                rs_raw.append((pct10, sym))

    ep_profiles = filter_common_stocks(sorted(ep_raw, reverse=True)[:50], limit=10)
    ep_syms = {p["ticker"] for p in ep_profiles}
    rs_filtered_raw = [(sc, s) for sc, s in sorted(rs_raw, reverse=True)[:65] if s not in ep_syms]
    rs_profiles = filter_common_stocks(rs_filtered_raw, limit=12)

    breadth_today = {
        "up4": latest_h["up4"], "dn4": latest_h["dn4"], "adv_pct": latest_raw["adv_pct"],
        "ratio5d": latest_h["r5"], "ratio10d": latest_h["r10"], "t2108": None,
        "pct_above50": None, "pct_above200": None, "net_nhnl": None,
        "total_scanned": latest_raw["total"], "idx_ma_pass": latest_raw["idx_ma_pass"],
        "spy_atr_pct": latest_raw["spy_atr_pct"], "score": latest_h["score"],
        "score_ema5": latest_h["score_ema5"], "score_sma10": latest_h["score_sma10"],
        "_date_ma_pass": date_ma_pass,
        "_spy_atr_pct_map": spy_atr_pct_map,
        "_grouped_cache": grouped_cache,
    }
    return breadth_today, breadth_history, ep_profiles, rs_profiles


def fetch_yield_curve():
    fallback = {"labels": ["3M", "2Y", "5Y", "10Y", "30Y"], "latest": [4.50, 4.25, 4.18, 4.35, 4.55], "month_ago": [4.62, 4.02, 3.95, 4.12, 4.38]}
    try:
        url = f"{BASE_URL}/fed/v1/treasury-yields?limit=30&sort=date.desc&apiKey={API_KEY}"
        rows = http_json(url).get("results", [])
        if len(rows) >= 2:
            cur, old = rows[0], rows[-1]
            keys = ["yield_3_month", "yield_2_year", "yield_5_year", "yield_10_year", "yield_30_year"]
            latest_vals = [round(float(cur.get(k) or 0), 2) for k in keys]
            old_vals = [round(float(old.get(k) or 0), 2) for k in keys]
            if all(v > 0 for v in latest_vals):
                return {"labels": ["3M", "2Y", "5Y", "10Y", "30Y"], "latest": latest_vals, "month_ago": old_vals}
    except Exception:
        pass
    return fallback


import re as _re_news

_DILUTION_RE = _re_news.compile(
    r"public offering|underwritten offering|registered direct|at-the-market|atm program|atm equity|"
    r"convertible senior notes|convertible notes|shelf registration|share dilution|secondary offering|"
    r"going concern|delisting|non-compliance|delayed 10-k|delayed 10-q",
    _re_news.IGNORECASE,
)


def detect_dilution_trap(text):
    if not text:
        return ""
    m = _DILUTION_RE.search(str(text))
    return m.group(0) if m else ""


def fetch_ticker_news_intel(ticker):
    headlines = []
    dilution_flag = False
    dilution_reason = ""
    sentiment = ""
    sym_u = str(ticker or "").upper()
    cutoff_dt = (datetime.now(timezone.utc) - timedelta(days=21)).strftime("%Y-%m-%d")
    try:
        url = f"{BASE_URL}/v2/reference/news?ticker={ticker}&limit=4&order=desc&apiKey={API_KEY}"
        for item in http_json(url).get("results", []):
            title = str(item.get("title") or "").strip()
            desc = str(item.get("description") or "").strip()
            pub_date = str(item.get("published_utc") or "")[:10]
            if title and len(headlines) < 2:
                headlines.append(title)
            if not pub_date or pub_date >= cutoff_dt:
                hit = detect_dilution_trap(f"{title} {desc}")
                if hit and not dilution_flag:
                    dilution_flag = True
                    dilution_reason = hit
            if not sentiment and isinstance(item.get("insights"), list):
                for ins in item["insights"]:
                    if str(ins.get("ticker") or "").upper() == sym_u and ins.get("sentiment"):
                        sentiment = str(ins["sentiment"]).lower()
                        break
    except Exception:
        pass
    news_line = headlines[0][:95] if headlines else "暫無最新官方異動新聞，以價量結構為主。"
    return {
        "news": news_line,
        "headlines": headlines,
        "dilution_flag": dilution_flag,
        "dilution_reason": dilution_reason,
        "news_sentiment": sentiment,
    }


def fetch_ticker_news_cantonese(ticker):
    return fetch_ticker_news_intel(ticker)["news"]


def _batch_summarize_watchlist_news(watchlist_items, headlines_by_ticker):
    """Batch-summarize watchlist news headlines into concise HK Cantonese in a single LLM request."""
    if not has_llm_key() or not watchlist_items or not headlines_by_ticker:
        return 0
    rows = []
    allowed_syms = set()
    for item in watchlist_items:
        sym = str((item or {}).get("ticker") or "").strip().upper()
        hds = headlines_by_ticker.get(sym) or []
        if not sym or sym in allowed_syms or not hds:
            continue
        allowed_syms.add(sym)
        rows.append({"ticker": sym, "headlines": [str(h)[:140] for h in hds[:2]]})
        if len(rows) >= 35:
            break
    if not rows:
        return 0
    prompt = (
        "請為以下每隻美股嘅英文新聞標題，各寫一句精簡地道香港廣東話重點（25字內，唔好加引號或股票代號前綴）。\n"
        "只回傳一個純 JSON object，key 為大寫股票代號，value 為廣東話摘要字串：\n"
        + json.dumps(rows, ensure_ascii=False)
    )
    raw_txt = call_llm_text(prompt, expect_json=True, temperature=0.2, max_tokens=2400)
    parsed = parse_llm_json(raw_txt)
    if not isinstance(parsed, dict):
        return 0
    summary_map = parsed
    if not any(str(k or "").strip().upper() in allowed_syms for k in summary_map.keys()):
        for wrap_key in ("summaries", "news", "items", "results"):
            cand = parsed.get(wrap_key)
            if isinstance(cand, dict) and any(str(k or "").strip().upper() in allowed_syms for k in cand.keys()):
                summary_map = cand
                break
    norm_map = {}
    for k, v in summary_map.items():
        sym_u = str(k or "").strip().upper()
        if sym_u not in allowed_syms or not isinstance(v, str):
            continue
        txt = re.sub(r"\s+", " ", v.strip()).strip("\"'「」")
        if txt:
            norm_map[sym_u] = txt[:75]
    updated = 0
    for item in watchlist_items:
        sym_u = str((item or {}).get("ticker") or "").strip().upper()
        if sym_u in norm_map:
            item["news"] = norm_map[sym_u]
            updated += 1
    return updated


def fetch_drive_pdfs():
    if not DRIVE_BRIDGE_URL:
        return []
    try:
        raw = http_text(DRIVE_BRIDGE_URL).strip()
        if raw.startswith("<"):
            return []
        res = json.loads(raw)
        files = res if isinstance(res, list) else (res.get("files") if isinstance(res, dict) else [])
        return files[:60]
    except Exception:
        return []


def save_ticker_candle_file(sym, daily_candles, hourly_candles=None):
    os.makedirs(CANDLES_DIR, exist_ok=True)
    path = os.path.join(CANDLES_DIR, f"{sym}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"ticker": sym, "1D": daily_candles, "1H": hourly_candles or []}, f, separators=(",", ":"))


# ==============================================================================
# MODULE A: CFTC COT + YFINANCE FUTURES & 10-YEAR SEASONALITY
# ==============================================================================
def fetch_cftc_cot_3y():
    cot_by_code = {spec[4]: [] for spec in FUTURES_SPECS}
    cot_by_code.setdefault("133741", [])  # Fallback standard BTC if Micro BTC sparse
    cur_year = datetime.now(timezone.utc).year
    years = [cur_year - 3, cur_year - 2, cur_year - 1, cur_year]

    for yr in years:
        url = f"https://www.cftc.gov/files/dea/history/deacot{yr}.zip"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "TacticalHubV5.7"})
            with urllib.request.urlopen(req, timeout=45) as resp:
                zbytes = resp.read()
            with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
                txt_names = [n for n in zf.namelist() if n.lower().endswith(".txt")]
                if not txt_names:
                    continue
                with zf.open(txt_names[0]) as f:
                    reader = csv.reader(io.TextIOWrapper(f, encoding="utf-8", errors="replace"))
                    header = next(reader, None)
                    if not header:
                        continue
                    idx_code = idx_date = idx_oi = idx_nc_l = idx_nc_s = idx_c_l = idx_c_s = -1
                    for idx, col in enumerate(header):
                        c_low = col.strip().lower()
                        if "cftc contract market code" in c_low:
                            idx_code = idx
                        elif "as of date in form yyyy-mm-dd" in c_low:
                            idx_date = idx
                        elif "open interest (all)" in c_low:
                            idx_oi = idx
                        elif "noncommercial positions-long (all)" in c_low:
                            idx_nc_l = idx
                        elif "noncommercial positions-short (all)" in c_low:
                            idx_nc_s = idx
                        elif "commercial positions-long (all)" in c_low:
                            idx_c_l = idx
                        elif "commercial positions-short (all)" in c_low:
                            idx_c_s = idx
                    if min(idx_code, idx_date, idx_oi, idx_nc_l, idx_nc_s, idx_c_l, idx_c_s) < 0:
                        continue
                    for row in reader:
                        if len(row) <= max(idx_code, idx_c_s):
                            continue
                        code = row[idx_code].strip()
                        if code not in cot_by_code:
                            continue
                        try:
                            dt_str = row[idx_date].strip()
                            oi = float(row[idx_oi].replace(",", "") or 0)
                            nc_net = float(row[idx_nc_l].replace(",", "") or 0) - float(row[idx_nc_s].replace(",", "") or 0)
                            comm_net = float(row[idx_c_l].replace(",", "") or 0) - float(row[idx_c_s].replace(",", "") or 0)
                            cot_by_code[code].append((dt_str, int(comm_net), int(nc_net), int(oi)))
                        except Exception:
                            continue
        except Exception as e:
            print(f"WARN [COT {yr}]: {e}")

    def pct_rank(arr, val):
        if len(arr) < 2:
            return 50
        lo, hi = min(arr), max(arr)
        return round(((val - lo) / (hi - lo)) * 100) if hi > lo else 50

    out = {}
    for code, rows in cot_by_code.items():
        if not rows:
            continue
        rows.sort(key=lambda x: x[0])
        dedup = {r[0]: r for r in rows}
        s_rows = [dedup[k] for k in sorted(dedup.keys())]
        n = len(s_rows)
        comm_all = [x[1] for x in s_rows]
        spec_all = [x[2] for x in s_rows]
        oi_all = [x[3] for x in s_rows]

        c_now, s_now, oi_now = comm_all[-1], spec_all[-1], oi_all[-1]
        cot_05y = pct_rank(comm_all[-26:], c_now)
        cot_1y = pct_rank(comm_all[-52:], c_now)
        cot_3y = pct_rank(comm_all[-156:], c_now)
        spec_05y = pct_rank(spec_all[-26:], s_now)
        spec_1y = pct_rank(spec_all[-52:], s_now)
        spec_3y = pct_rank(spec_all[-156:], s_now)

        if n >= 2:
            c_prev, s_prev = comm_all[-2], spec_all[-2]
            cot_05y_chg = cot_05y - pct_rank(comm_all[max(0, n - 27):n - 1], c_prev)
            cot_1y_chg = cot_1y - pct_rank(comm_all[max(0, n - 53):n - 1], c_prev)
            cot_3y_chg = cot_3y - pct_rank(comm_all[max(0, n - 157):n - 1], c_prev)
            spec_05y_chg = spec_05y - pct_rank(spec_all[max(0, n - 27):n - 1], s_prev)
            spec_1y_chg = spec_1y - pct_rank(spec_all[max(0, n - 53):n - 1], s_prev)
            spec_3y_chg = spec_3y - pct_rank(spec_all[max(0, n - 157):n - 1], s_prev)
            oi_chg_w = oi_now - oi_all[-2]
        else:
            cot_05y_chg = cot_1y_chg = cot_3y_chg = 0
            spec_05y_chg = spec_1y_chg = spec_3y_chg = 0
            oi_chg_w = 0

        # Rolling 52-week 0-100 index history for last 12 weeks (cards) & full 3-4Y (chart sub-pane)
        trail_12w_idx = []
        history_weekly = []
        start_hist = max(0, n - 210)
        for i in range(start_hist, n):
            w_start = max(0, i - 51)
            ci = pct_rank(comm_all[w_start:i + 1], comm_all[i])
            si = pct_rank(spec_all[w_start:i + 1], spec_all[i])
            history_weekly.append([s_rows[i][0], ci, si])
            if i >= n - 12:
                trail_12w_idx.append([s_rows[i][0][5:], ci, si, comm_all[i], spec_all[i]])

        out[code] = {
            "report_date": s_rows[-1][0],
            "comm_net": c_now, "comm_chg": c_now - comm_all[-2] if n >= 2 else 0,
            "spec_net": s_now, "spec_chg": s_now - spec_all[-2] if n >= 2 else 0,
            "oi": oi_now, "oi_chg_w": oi_chg_w,
            "cot_05y": cot_05y, "cot_05y_chg": cot_05y_chg,
            "cot_1y": cot_1y, "cot_1y_chg": cot_1y_chg,
            "cot_3y": cot_3y, "cot_3y_chg": cot_3y_chg,
            "spec_05y": spec_05y, "spec_05y_chg": spec_05y_chg,
            "spec_1y": spec_1y, "spec_1y_chg": spec_1y_chg,
            "spec_3y": spec_3y, "spec_3y_chg": spec_3y_chg,
            "whale_shift_flag": bool(abs(cot_05y_chg) >= 20 or abs(cot_1y_chg) >= 15),
            "trail_12w": [[x[0][5:], x[1], x[2]] for x in s_rows[-12:]],
            "trail_12w_idx": trail_12w_idx,
            "_history_weekly": history_weekly,
        }
    return out


def _parse_cme_daily_xlsx(xlsx_bytes):
    """Parse CME FTP daily_volume_YYYYMMDD.xlsx sheet2.xml (Futures rows only) using stdlib."""
    out = {}
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes)) as zf:
        if "xl/worksheets/sheet2.xml" not in zf.namelist():
            return out
        ss = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss = ["".join(si.itertext()) for si in ET.fromstring(zf.read("xl/sharedStrings.xml")).findall("m:si", ns)]
        ws = ET.fromstring(zf.read("xl/worksheets/sheet2.xml"))
        for r in ws.findall(".//m:row", ns):
            vals = []
            for c in r.findall("m:c", ns):
                v = c.find("m:v", ns)
                if v is None or v.text is None:
                    vals.append("")
                elif c.attrib.get("t") == "s":
                    idx = int(v.text)
                    vals.append(ss[idx] if 0 <= idx < len(ss) else "")
                else:
                    vals.append(v.text)
            if len(vals) < 12:
                continue
            fo_ind = str(vals[4]).strip().upper()
            if fo_ind != "F":
                continue
            comm_ind = str(vals[2]).strip().upper()
            if not comm_ind:
                continue
            try:
                tot_vol = int(round(float(vals[9] or 0)))
                mtd_adv = float(vals[10] or 0)
                oi = int(round(float(vals[11] or 0)))
            except Exception:
                continue
            # Keep the primary/largest-OI contract if duplicate indicator appears
            prev = out.get(comm_ind)
            if prev is None or oi > prev["oi"]:
                out[comm_ind] = {
                    "code": comm_ind,
                    "desc": str(vals[3]).strip(),
                    "vol": tot_vol,
                    "mtd_adv": mtd_adv,
                    "oi": oi,
                }
    return out


def fetch_cme_daily_positioning(items):
    """Fetch latest 2 CME daily_volume_*.xlsx via official anonymous FTP and classify 4-quadrant flow."""
    res = {"trade_date": "", "prev_date": "", "by_ticker": {}, "highlights": []}
    try:
        ftp = ftplib.FTP("ftp.cmegroup.com", timeout=20)
        ftp.login()
        files = sorted(
            f for f in ftp.nlst("daily_volume")
            if re.search(r"daily_volume_\d{8}\.xlsx$", f)
        )
        if len(files) < 2:
            ftp.close()
            return res
        f_prev, f_now = files[-2], files[-1]
        m_now = re.search(r"(\d{4})(\d{2})(\d{2})", f_now)
        m_prev = re.search(r"(\d{4})(\d{2})(\d{2})", f_prev)
        res["trade_date"] = f"{m_now.group(1)}-{m_now.group(2)}-{m_now.group(3)}" if m_now else ""
        res["prev_date"] = f"{m_prev.group(1)}-{m_prev.group(2)}-{m_prev.group(3)}" if m_prev else ""

        buf_now, buf_prev = io.BytesIO(), io.BytesIO()
        ftp.retrbinary(f"RETR {f_now}", buf_now.write)
        ftp.retrbinary(f"RETR {f_prev}", buf_prev.write)
        ftp.close()

        now_map = _parse_cme_daily_xlsx(buf_now.getvalue())
        prev_map = _parse_cme_daily_xlsx(buf_prev.getvalue())
    except Exception as e:
        print(f"WARN [CME FTP]: {e}")
        return res

    priority_syms = ("ES", "NQ", "YM", "RTY", "GC", "SI", "HG", "CL", "NG", "ZN", "ZT", "ZB", "6E", "6J", "MBT")
    for it in items:
        tk = it["ticker"]
        codes = CME_FTP_CODE_MAP.get(tk)
        if not codes:
            continue
        cur_row = next((now_map[c] for c in codes if c in now_map), None)
        prv_row = next((prev_map[c] for c in codes if c in prev_map), None)
        if not cur_row:
            continue
        oi_now = cur_row["oi"]
        oi_prev = prv_row["oi"] if prv_row else oi_now
        oi_chg = oi_now - oi_prev
        oi_chg_pct = round((oi_chg / oi_prev) * 100.0, 2) if oi_prev > 0 else 0.0
        vol_now = cur_row["vol"]
        vol_adv = round(vol_now / cur_row["mtd_adv"], 2) if cur_row["mtd_adv"] > 0 else 1.0
        chg1d = float(it.get("chg1d") or 0.0)
        roll_days = it.get("roll_days_left")
        roll_distorted = bool(roll_days is not None and roll_days <= 8)

        # 4-Quadrant Order Flow + Flat-Accumulation Offside Trap
        trapped_level = None
        offside_broken = False
        if abs(chg1d) <= 0.25 and oi_chg > 0 and oi_chg_pct >= 0.35:
            flow_q = "FLAT_ACCUM"
            flow_zh = "🪤 橫行大增倉（留意破位變蟹貨燃料）"
            trapped_level = it.get("close")
        elif chg1d > 0.15 and oi_chg > 0:
            flow_q = "NEW_LONGS"
            flow_zh = "🟢 真新多進場"
        elif chg1d > 0.15 and oi_chg < 0:
            flow_q = "SHORT_COVERING"
            flow_zh = "🟡 假挾淡倉回補"
        elif chg1d < -0.15 and oi_chg > 0:
            flow_q = "NEW_SHORTS"
            flow_zh = "🔴 真新空壓盤"
        elif chg1d < -0.15 and oi_chg < 0:
            flow_q = "LONG_LIQUIDATION"
            flow_zh = "⚪ 多頭斬倉離場"
        else:
            flow_q = "NEUTRAL"
            flow_zh = "➖ 籌碼平穩"

        note_zh = f"{flow_zh}（價 {chg1d:+.2f}% / OI {oi_chg:+,}）"
        if roll_distorted:
            note_zh += " · 🔄 轉倉期 OI 失真"

        entry = {
            "ticker": tk,
            "vol": vol_now,
            "vol_adv_ratio": vol_adv,
            "oi": oi_now,
            "oi_chg": oi_chg,
            "oi_chg_pct": oi_chg_pct,
            "chg1d": chg1d,
            "flow_quadrant": flow_q,
            "flow_zh": flow_zh,
            "roll_distorted": roll_distorted,
            "trapped_level": trapped_level,
            "offside_broken": offside_broken,
            "note_zh": note_zh,
        }
        res["by_ticker"][tk] = entry
        it["cme_flow"] = entry

    for tk in priority_syms:
        if tk in res["by_ticker"]:
            res["highlights"].append(res["by_ticker"][tk])
    return res


def fetch_stocktwits_crowd(symbols=("BTC.X", "SPY", "QQQ")):
    """Fetch public no-key Stocktwits sentiment & message velocity for contrarian crowd check."""
    out = []
    hdr = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/125.0.0.0 Safari/537.36"}
    for sym in symbols:
        try:
            url = f"https://api.stocktwits.com/api/2/streams/symbol/{urllib.parse.quote(sym)}.json"
            req = urllib.request.Request(url, headers=hdr)
            with urllib.request.urlopen(req, timeout=10) as r:
                j = json.loads(r.read().decode("utf-8", "replace"))
            msgs = j.get("messages") or []
            bull = sum(1 for m in msgs if (m.get("entities", {}).get("sentiment") or {}).get("basic") == "Bullish")
            bear = sum(1 for m in msgs if (m.get("entities", {}).get("sentiment") or {}).get("basic") == "Bearish")
            tagged = bull + bear
            bear_pct = round((bear / tagged) * 100) if tagged > 0 else 50
            bull_pct = 100 - bear_pct
            # Attention score (0-100) from time span of latest 30 posts
            attn = 50
            if len(msgs) >= 10:
                try:
                    t_new = datetime.fromisoformat(str(msgs[0]["created_at"]).replace("Z", "+00:00"))
                    t_old = datetime.fromisoformat(str(msgs[-1]["created_at"]).replace("Z", "+00:00"))
                    hrs = max(0.05, (t_new - t_old).total_seconds() / 3600.0)
                    mph = len(msgs) / hrs
                    attn = min(100, max(10, round(min(1.0, mph / 60.0) * 100)))
                except Exception:
                    attn = 50
            if bear_pct >= 62:
                lbl = "恐慌偏空（潛在反向支撐，待技術確認）"
            elif bull_pct >= 72:
                lbl = "散戶極度亢奮（小心擁擠回吐）"
            else:
                lbl = "散戶情緒中性"
            out.append({
                "symbol": sym.replace(".X", ""),
                "bearish_pct": bear_pct,
                "bullish_pct": bull_pct,
                "attention_score": attn,
                "msg_count": len(msgs),
                "label_zh": lbl,
            })
        except Exception as e:
            print(f"WARN [Stocktwits {sym}]: {e}")
    return out


def evaluate_and_update_prior_views(futures_data, macro_events=None):
    """Stateful Prior Views thesis tracker: Python hard-rule engine + optional Gemini HK Cantonese synthesis."""
    ledger = load_json_safe(FUTURES_VIEWS_LEDGER_FILE, {"updated_at": "", "views": []})
    views = ledger.get("views") or []
    if not views:
        return []

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    by_tk = {it["ticker"]: it for it in (futures_data.get("items") or [])}
    cme_map = (futures_data.get("cme_positioning") or {}).get("by_ticker") or {}

    # Check if major macro event (CPI / NFP / FOMC) is within 2 calendar days
    near_macro = ""
    if macro_events:
        today_d = datetime.now(timezone.utc).date()
        for ev in macro_events:
            try:
                ev_d = datetime.fromisoformat(str(ev.get("date", ""))[:10]).date()
                diff = (ev_d - today_d).days
                ev_name = str(ev.get("title") or ev.get("event") or "")
                if 0 <= diff <= 2 and any(k in ev_name.upper() for k in ("CPI", "NFP", "FOMC", "PAYROLL", "FED")):
                    near_macro = f"{ev_name} ({ev_d.isoformat()})"
                    break
            except Exception:
                continue

    updated_views = []
    for v in views:
        v = dict(v)
        tk = str(v.get("asset") or "").upper()
        it = by_tk.get(tk)
        cme = cme_map.get(tk)
        if not it:
            updated_views.append(v)
            continue

        cl = float(it.get("close") or 0)
        atr = float(it.get("atr14") or 1.0)
        direction = str(v.get("direction") or "LONG").upper()
        t_type = str(v.get("trigger_type") or "")
        t_lvl = float(v.get("trigger_level") or 0)
        inv_type = str(v.get("invalidation_type") or "")
        inv_lvl = float(v.get("invalidation_level") or 0)
        prev_status = str(v.get("status") or "WATCH").upper()

        new_status = prev_status
        reason_parts = []

        # 1. Hard Invalidation Check
        if inv_lvl > 0 and ((inv_type == "CLOSE_ABOVE" and cl > inv_lvl) or (inv_type == "CLOSE_BELOW" and cl < inv_lvl)):
            new_status = "INVALIDATED"
            reason_parts.append(f"收市價 {cl:g} 已突破失效位 {inv_lvl:g}，原劇本正式作廢。")
        # 2. Opposite Fresh CME Flow -> Proactive Withdraw
        elif cme and not cme.get("roll_distorted") and (
            (direction == "SHORT" and cme.get("flow_quadrant") == "NEW_LONGS" and it.get("chg1d", 0) >= 0.8) or
            (direction == "LONG" and cme.get("flow_quadrant") == "NEW_SHORTS" and it.get("chg1d", 0) <= -0.8)
        ):
            new_status = "WITHDRAWN"
            reason_parts.append(f"CME 出現強勢對手盤（{cme.get('flow_zh')}，OI {cme.get('oi_chg', 0):+,}），主動撤回原劇本避險。")
        # 3. Trigger Check
        elif t_lvl > 0 and ((t_type == "CLOSE_BELOW" and cl < t_lvl) or (t_type == "CLOSE_ABOVE" and cl > t_lvl)):
            new_status = "TRIGGERED" if prev_status in ("WATCH", "DORMANT", "CHANGED") else "HOLDS"
            reason_parts.append(f"現價 {cl:g} 已達觸發條件（{t_lvl:g}），劇本正式生效推進中。")
        else:
            dist = abs(cl - t_lvl) if t_lvl > 0 else 999999
            if dist <= max(atr * 1.5, cl * 0.012):
                new_status = "WATCH"
                reason_parts.append(f"現價 {cl:g} 逼近觸發位 {t_lvl:g}（約 {round(dist / max(atr, 0.0001), 1)}x ATR），進入重點待命區。")
            else:
                new_status = "DORMANT"
                reason_parts.append(f"現價 {cl:g} 離觸發位 {t_lvl:g} 尚遠，繼續休眠等待極端機會。")

        if cme:
            if cme.get("roll_distorted"):
                reason_parts.append("正值轉倉期 OI 訊號失真，唔好盲追。")
            elif cme.get("flow_quadrant") == "FLAT_ACCUM":
                reason_parts.append(f"橫行大增倉（OI {cme.get('oi_chg', 0):+,}），破位將引爆蟹貨止蝕燃料。")
            elif cme.get("flow_quadrant") in ("NEW_LONGS", "SHORT_COVERING", "NEW_SHORTS", "LONG_LIQUIDATION"):
                reason_parts.append(f"盤後流向：{cme.get('flow_zh')}。")
        if near_macro and tk in ("ES", "NQ", "YM", "RTY", "ZN", "ZT", "ZB", "DXY", "GC"):
            if new_status == "WATCH":
                new_status = "CHANGED"
            reason_parts.append(f"臨近 {near_macro}，數據公佈前控制注碼唔搶跑。")

        v["status"] = new_status
        v["status_reason"] = "".join(reason_parts)
        v["last_checked"] = today_str
        v["last_price"] = cl
        updated_views.append(v)

    # Optional LLM HK Cantonese tactical polish (strictly preserving Python-verified statuses)
    if has_llm_key() and updated_views:
        try:
            prompt_payload = [
                {
                    "id": v["id"], "asset": v["asset"], "direction": v["direction"],
                    "status": v["status"], "last_price": v.get("last_price"),
                    "trigger_level": v.get("trigger_level"), "draft": v["status_reason"],
                }
                for v in updated_views
            ]
            sys_prompt = (
                "你係香港專業期貨交易員。請將以下每個期貨劇本嘅 draft 狀態理由，改寫成一句極簡潔地道香港廣東話實戰判詞（30–55字內，唔好堆砌英文術語，直白講明觸發／止損／真新買盤／假挾淡倉／蟹貨燃料／轉倉失真）。"
                "嚴格只回傳 JSON object: {\"reasons\": {\"<id>\": \"<廣東話判詞>\", ...}}，不可改動 id。"
            )
            raw_txt = call_llm_text(
                sys_prompt + "\n\n" + json.dumps(prompt_payload, ensure_ascii=False),
                expect_json=True,
                temperature=0.2,
                max_tokens=2400,
            )
            parsed = parse_llm_json(raw_txt) or {}
            reasons_map = parsed.get("reasons") if isinstance(parsed, dict) and isinstance(parsed.get("reasons"), dict) else (parsed if isinstance(parsed, dict) else {})
            for v in updated_views:
                if v["id"] in reasons_map and isinstance(reasons_map[v["id"]], str) and reasons_map[v["id"]].strip():
                    v["status_reason"] = reasons_map[v["id"]].strip()
        except Exception as e:
            print(f"WARN [PriorViews LLM fallback]: {e}")

    try:
        with open(FUTURES_VIEWS_LEDGER_FILE, "w", encoding="utf-8") as f:
            json.dump({"updated_at": today_str, "views": updated_views}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"WARN [Save PriorViews ledger]: {e}")
    return updated_views


def calc_10y_seasonality(closes_10y, dates_10y, forward_days=20):
    if len(closes_10y) < 300:
        return {"win_rate": 50, "avg_ret": 0.0, "samples": 0}
    today_doy = datetime.now(timezone.utc).timetuple().tm_yday
    cur_year = datetime.now(timezone.utc).year
    rets = []
    used_years = set()
    for i in range(len(closes_10y) - forward_days):
        dt = datetime.strptime(dates_10y[i], "%Y-%m-%d")
        if dt.year >= cur_year or dt.year in used_years:
            continue
        doy = dt.timetuple().tm_yday
        diff = min(abs(doy - today_doy), 365 - abs(doy - today_doy))
        if diff <= 5 and closes_10y[i] > 0:
            used_years.add(dt.year)
            rets.append(((closes_10y[i + forward_days] - closes_10y[i]) / closes_10y[i]) * 100.0)
    if not rets:
        return {"win_rate": 50, "avg_ret": 0.0, "samples": 0}
    wins = sum(1 for r in rets if r > 0)
    return {"win_rate": round((wins / len(rets)) * 100), "avg_ret": round(sum(rets) / len(rets), 2), "samples": len(rets)}


def calc_roll_days_left(roll_cycle, ref_date=None):
    """Estimate calendar days until the next front-month futures roll window."""
    today = ref_date or datetime.now(timezone.utc).date()
    y, m = today.year, today.month
    if roll_cycle == "QUARTERLY":
        # Mar, Jun, Sep, Dec: roll ~8 days before 3rd Friday (usually around 8th–11th)
        for yr in (y, y + 1):
            for mo in (3, 6, 9, 12):
                first_day = datetime(yr, mo, 1).date()
                first_fri = 1 + ((4 - first_day.weekday()) % 7)
                third_fri = datetime(yr, mo, first_fri + 14).date()
                roll_d = third_fri - timedelta(days=8)
                if roll_d >= today:
                    return (roll_d - today).days, roll_d.isoformat()
    elif roll_cycle in ("MONTHLY_20", "MONTHLY_25"):
        target_day = 15 if roll_cycle == "MONTHLY_20" else 21
        for offset in (0, 1):
            mo = ((m - 1 + offset) % 12) + 1
            yr = y + ((m - 1 + offset) // 12)
            roll_d = datetime(yr, mo, target_day).date()
            if roll_d >= today:
                return (roll_d - today).days, roll_d.isoformat()
    elif roll_cycle == "METALS_BI":
        # Active Gold months: Feb, Apr, Jun, Aug, Dec -> roll ~28th of prior month
        for yr in (y, y + 1):
            for mo in (1, 3, 5, 7, 11):
                roll_d = datetime(yr, mo, 26).date()
                if roll_d >= today:
                    return (roll_d - today).days, roll_d.isoformat()
    elif roll_cycle == "SILVER":
        # Mar, May, Jul, Sep, Dec -> roll ~26th of prior month
        for yr in (y, y + 1):
            for mo in (2, 4, 6, 8, 11):
                roll_d = datetime(yr, mo, 26).date()
                if roll_d >= today:
                    return (roll_d - today).days, roll_d.isoformat()
    elif roll_cycle == "PLATINUM":
        for yr in (y, y + 1):
            for mo in (12, 3, 6, 9):
                roll_d = datetime(yr, mo, 26).date()
                if roll_d >= today:
                    return (roll_d - today).days, roll_d.isoformat()
    # Default AGRI / fallback
    for yr in (y, y + 1):
        for mo in (2, 4, 6, 8, 11):
            roll_d = datetime(yr, mo, 25).date()
            if roll_d >= today:
                return (roll_d - today).days, roll_d.isoformat()
    return None, ""


def fetch_futures_and_cot(universe_tickers, macro_events=None):
    cot_map = fetch_cftc_cot_3y()
    specs_cfg = load_json_safe(FUTURES_SPECS_FILE, {})
    specs_map = specs_cfg.get("specs") or {}
    default_favs = specs_cfg.get("default_favorites") or ["DXY", "ES", "NQ", "YM", "RTY", "ZN", "GC", "SI", "CL", "6E", "6J", "MBT"]
    items = []
    mini_fut = {}
    cot_weekly_map = {}

    if yf is None:
        return {"updated_at": "", "items": [], "mini_candles": {}, "ratios": {}, "equity_cot_alerts": [], "default_favorites": default_favs}

    yf_syms = [s[3] for s in FUTURES_SPECS]
    try:
        df_all = yf.download(yf_syms, period="10y", interval="1d", group_by="ticker", auto_adjust=True, progress=False, threads=True)
    except Exception as e:
        print(f"ERROR [Futures yfinance]: {e}")
        df_all = None

    prev_fut_json = load_json_safe(FUTURES_FILE, {})
    prev_items_map = {
        str(it.get("ticker") or "").upper(): it
        for it in (prev_fut_json.get("items") or [])
        if isinstance(it, dict) and it.get("ticker")
    }
    prev_mini_map = (prev_fut_json.get("mini_candles") or {}) if isinstance(prev_fut_json, dict) else {}

    def _use_cached_future(sym_key, reason):
        prev_it = prev_items_map.get(sym_key)
        if not prev_it:
            return False
        cloned = dict(prev_it)
        cloned["stale_fallback"] = True
        items.append(cloned)
        if sym_key in prev_mini_map:
            mini_fut[sym_key] = prev_mini_map[sym_key]
        if sym_key not in universe_tickers:
            universe_tickers.append(sym_key)
        price_lookup[sym_key] = safe_float(cloned.get("close"))
        print(f"INFO [Futures {sym_key}]: 使用快取回退 ({reason})")
        return True

    price_lookup = {}
    for disp_sym, name_zh, grp, yf_sym, cftc_code, decimals in FUTURES_SPECS:
        try:
            if df_all is None:
                _use_cached_future(disp_sym, "df_all is None")
                continue
            sub = df_all[yf_sym].dropna(subset=["Close"]) if len(yf_syms) > 1 else df_all.dropna(subset=["Close"])
            if len(sub) < 65:
                _use_cached_future(disp_sym, f"rows={len(sub)}")
                continue
            closes_10y = [float(x) for x in sub["Close"].tolist()]
            dates_10y = [idx.strftime("%Y-%m-%d") for idx in sub.index]
            seas = calc_10y_seasonality(closes_10y, dates_10y, forward_days=20)

            sub_2y = sub.tail(1265)
            bars = []
            for idx, row in sub_2y.iterrows():
                o_v = float(row["Open"]) if row["Open"] == row["Open"] else float(row["Close"])
                h_v = float(row["High"]) if row["High"] == row["High"] else float(row["Close"])
                l_v = float(row["Low"]) if row["Low"] == row["Low"] else float(row["Close"])
                c_v = float(row["Close"])
                if c_v <= 0:
                    continue
                bars.append({
                    "t": int(idx.timestamp() * 1000),
                    "o": o_v, "h": h_v, "l": l_v, "c": c_v,
                    "v": int(row["Volume"]) if row["Volume"] == row["Volume"] else 0,
                })

            if len(bars) < 20:
                _use_cached_future(disp_sym, f"bars={len(bars)}")
                continue

            save_ticker_candle_file(disp_sym, format_daily_candles(bars, decimals=decimals), [])
            mini_fut[disp_sym] = build_mini_candle_payload(bars, tail=48, decimals=decimals)
            if disp_sym not in universe_tickers:
                universe_tickers.append(disp_sym)

            m = calc_metrics(bars, decimals=decimals)
            price_lookup[disp_sym] = m["close"]
            raw_cot = cot_map.get(cftc_code)
            if raw_cot is None and disp_sym == "MBT":
                raw_cot = cot_map.get("133741")
            cot = None
            if raw_cot:
                cot = {k: v for k, v in raw_cot.items() if k != "_history_weekly"}
                if raw_cot.get("_history_weekly"):
                    cot_weekly_map[disp_sym] = raw_cot["_history_weekly"]

            long_conf = bool(cot and cot["cot_1y"] >= 80 and cot.get("spec_1y", 50) <= 25 and seas["win_rate"] >= 60 and m["above_ema21"])
            short_conf = bool(cot and cot["cot_1y"] <= 20 and cot.get("spec_1y", 50) >= 75 and seas["win_rate"] <= 45 and not m["above_ema21"])
            confluence_dir = "LONG" if long_conf else ("SHORT" if short_conf else None)
            confluence = bool(long_conf or short_conf)

            spec = specs_map.get(disp_sym) or {}
            roll_days, roll_date = calc_roll_days_left(spec.get("roll_cycle", "QUARTERLY"))
            mom_z = round(m["chg20d"] / max(0.3, m["atr_pct"]), 2)
            trend_pts = (15 if m["above_ema21"] else -10) + (15 if m["above_ma50"] else -10)
            cot_pts = ((cot["cot_1y"] - 50) * 0.3) if cot else 0.0
            seas_pts = ((seas["win_rate"] - 50) * 0.25) if seas else 0.0
            mom_score = round(max(0.0, min(100.0, 50.0 + mom_z * 6.0 + trend_pts + cot_pts + seas_pts)), 1)

            items.append({
                "ticker": disp_sym, "name": name_zh, "group": grp, "yf_sym": yf_sym,
                "decimals": decimals, "close": m["close"], "chg1d": m["chg1d"],
                "chg20d": m["chg20d"], "chg60d": m["chg60d"], "rsi14": m["rsi14"],
                "atr14": m["atr14"], "atr_pct": m["atr_pct"], "atr_dist50": m["atr_dist50"],
                "above_ema21": m["above_ema21"], "above_ma50": m["above_ma50"],
                "tightness": m["tightness"], "seasonality": seas, "cot": cot,
                "confluence": confluence,
                "confluence_dir": confluence_dir,
                "spec": spec,
                "roll_days_left": roll_days,
                "roll_date": roll_date,
                "mom_z": mom_z,
                "mom_score": mom_score,
            })
        except Exception as e:
            print(f"WARN [Futures {disp_sym}]: {e}")

    # Macro 5-class COT summary (Patreon top summary table)
    macro_groups = [
        ("INDEX", "股指 (Equities)"),
        ("RATES", "美債 (Fixed Income)"),
        ("METALS", "金屬 (Metals)"),
        ("ENERGY", "能源 (Energy)"),
        ("FX", "外匯 (FX)"),
    ]
    cot_macro_summary = []
    for g_key, g_lbl in macro_groups:
        g_items = [it["cot"] for it in items if it["group"] == g_key and it.get("cot")]
        if not g_items:
            continue
        def _avg(fld):
            return round(sum(float(x.get(fld, 0)) for x in g_items) / len(g_items))
        cot_macro_summary.append({
            "group": g_key,
            "label": g_lbl,
            "count": len(g_items),
            "cot_05y": _avg("cot_05y"), "cot_05y_chg": _avg("cot_05y_chg"),
            "spec_05y": _avg("spec_05y"), "spec_05y_chg": _avg("spec_05y_chg"),
            "cot_1y": _avg("cot_1y"), "cot_1y_chg": _avg("cot_1y_chg"),
            "spec_1y": _avg("spec_1y"), "spec_1y_chg": _avg("spec_1y_chg"),
            "cot_3y": _avg("cot_3y"), "cot_3y_chg": _avg("cot_3y_chg"),
            "spec_3y": _avg("spec_3y"), "spec_3y_chg": _avg("spec_3y_chg"),
        })

    # Daily CME FTP Vol & OI 4-Quadrant Positioning + Stocktwits Crowd Gauge
    cme_positioning = fetch_cme_daily_positioning(items)
    crowd_sentiment = fetch_stocktwits_crowd(("BTC.X", "SPY", "QQQ"))

    ratios = {}
    if price_lookup.get("GC") and price_lookup.get("SI"):
        ratios["gold_silver"] = round(price_lookup["GC"] / price_lookup["SI"], 2)
    if price_lookup.get("HG") and price_lookup.get("GC"):
        ratios["copper_gold_x1000"] = round((price_lookup["HG"] / price_lookup["GC"]) * 1000.0, 3)

    eq_alerts = []
    for it in items:
        if it["group"] == "INDEX" and it.get("cot"):
            c = it["cot"]
            if c["cot_1y"] <= 20 and c["spec_1y"] >= 80:
                eq_alerts.append(f"⚠️ {it['ticker']} 期貨投機極擁擠 (Spec {c['spec_1y']}% / COT {c['cot_1y']}%)")
            elif c["cot_1y"] >= 80 and c["spec_1y"] <= 20:
                eq_alerts.append(f"🟢 {it['ticker']} 期貨商業主力極度吸納 (COT {c['cot_1y']}%)")

    hkt_now = (datetime.now(timezone.utc) + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M HKT")
    fut_out = {
        "updated_at": f"自動更新於 {hkt_now}",
        "default_favorites": default_favs,
        "items": items,
        "mini_candles": mini_fut,
        "ratios": ratios,
        "equity_cot_alerts": eq_alerts,
        "cot_macro_summary": cot_macro_summary,
        "cot_weekly_map": cot_weekly_map,
        "cme_positioning": cme_positioning,
        "crowd_sentiment": crowd_sentiment,
    }
    fut_out["prior_views"] = evaluate_and_update_prior_views(fut_out, macro_events=macro_events)
    return fut_out


# ==============================================================================
# MODULE B: FETCH QM SCREENER + OHLCV FROM PRIVATE GITHUB REPO (ROUTE B)
# ==============================================================================
def fetch_github_repo_text(repo, path, token):
    url = f"https://api.github.com/repos/{repo}/contents/{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    meta = http_json(url, headers=headers)
    if isinstance(meta, dict) and meta.get("content"):
        raw_bytes = base64.b64decode(meta["content"])
        return raw_bytes.decode("utf-8", errors="replace")
    if isinstance(meta, dict) and meta.get("download_url"):
        req = urllib.request.Request(meta["download_url"], headers=headers)
        with urllib.request.urlopen(req, timeout=45) as resp:
            return resp.read().decode("utf-8", errors="replace")
    return ""


def fetch_github_repo_json(repo, path, token):
    raw = fetch_github_repo_text(repo, path, token)
    return json.loads(raw) if raw.strip() else {}


def fetch_github_repo_csv(repo, path, token):
    raw = fetch_github_repo_text(repo, path, token)
    if not raw.strip() or raw.lstrip().startswith("<"):
        return []
    reader = csv.DictReader(io.StringIO(raw))
    return [dict(r) for r in reader if any(v and str(v).strip() for v in r.values())]


def parse_ohlcv_map(ohlcv_raw):
    out = {}
    if isinstance(ohlcv_raw, list):
        for r in ohlcv_raw:
            if isinstance(r, dict):
                tk = (r.get("Ticker") or r.get("ticker") or r.get("symbol") or "").upper()
                if tk:
                    out.setdefault(tk, []).append(r)
        return out
    if isinstance(ohlcv_raw, dict):
        matched_container = False
        for container_key in ("candidates", "indices", "bars", "candles", "data", "ohlcv", "history", "tickers"):
            sub = ohlcv_raw.get(container_key)
            if isinstance(sub, dict):
                matched_container = True
                for k, v in sub.items():
                    if isinstance(v, list) and v:
                        out[k.upper()] = v
                    elif isinstance(v, dict) and isinstance(v.get("daily_130"), list) and v["daily_130"]:
                        out[k.upper()] = v["daily_130"]
            elif isinstance(sub, list):
                matched_container = True
                for r in sub:
                    if isinstance(r, dict):
                        tk = (r.get("Ticker") or r.get("ticker") or r.get("symbol") or "").upper()
                        if tk:
                            out.setdefault(tk, []).append(r)
        if out or matched_container:
            return out
        for k, v in ohlcv_raw.items():
            if isinstance(v, list) and v:
                out[k.upper()] = v
    return out


def normalize_bar_item(h):
    if isinstance(h, dict):
        d_str = str(h.get("d") or h.get("Date") or h.get("date") or h.get("time") or h.get("t") or "")[:10]
        if not d_str:
            return None
        o = float(h.get("Open") if h.get("Open") is not None else (h.get("open") if h.get("open") is not None else h.get("o", 0)))
        hi = float(h.get("High") if h.get("High") is not None else (h.get("high") if h.get("high") is not None else h.get("h", 0)))
        lo = float(h.get("Low") if h.get("Low") is not None else (h.get("low") if h.get("low") is not None else h.get("l", 0)))
        c = float(h.get("Close") if h.get("Close") is not None else (h.get("close") if h.get("close") is not None else h.get("c", 0)))
        v = int(float(h.get("Volume") if h.get("Volume") is not None else (h.get("volume") if h.get("volume") is not None else h.get("v", 0)) or 0))
        if c <= 0:
            return None
        return {"time": d_str, "open": round(o, 2), "high": round(hi, 2), "low": round(lo, 2), "close": round(c, 2), "volume": v}
    if isinstance(h, (list, tuple)) and len(h) >= 5:
        return {"time": str(h[0])[:10], "open": round(float(h[1]), 2), "high": round(float(h[2]), 2), "low": round(float(h[3]), 2), "close": round(float(h[4]), 2), "volume": int(float(h[5]) if len(h) > 5 and h[5] else 0)}
    return None


def _is_suspect_intraday_bar(bars):
    if not bars or len(bars) < 6:
        return False
    last_dt = str(bars[-1].get("time") or "")[:10]
    if last_dt in KNOWN_US_HALF_DAYS:
        return False
    prev_vols = [int(x.get("volume") or 0) for x in bars[-6:-1]]
    avg5 = sum(prev_vols) / 5.0
    last_v = int(bars[-1].get("volume") or 0)
    return avg5 >= 30000 and last_v < avg5 * 0.28


def _merge_candle_series(older_bars, newer_bars, limit=1300):
    if not older_bars:
        return newer_bars[-limit:]
    if not newer_bars:
        return older_bars[-limit:]
    by_dt = {}
    for b in older_bars:
        dt = str(b.get("time") or "")[:10]
        if dt:
            by_dt[dt] = b
    for b in newer_bars:
        dt = str(b.get("time") or "")[:10]
        if dt:
            by_dt[dt] = b
    return [by_dt[k] for k in sorted(by_dt.keys())][-limit:]


def ensure_ticker_cached(tk, universe_tickers, ohlcv_by_sym=None, latest_date=""):
    """Ensure data/candles/{tk}.json exists, is up-to-date (>= latest_date), and free of partial intraday bars."""
    tk = tk.upper()
    path = os.path.join(CANDLES_DIR, f"{tk}.json")
    cached_bars = []
    cached_hourly = []
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                j = json.load(f)
            cached_hourly = j.get("1H") or []
            if j.get("1D") and len(j["1D"]) >= 5:
                cached_bars = j["1D"]
        except Exception:
            pass

    sym_bars = []
    if ohlcv_by_sym and tk in ohlcv_by_sym:
        sym_bars = [nb for nb in (normalize_bar_item(h) for h in ohlcv_by_sym[tk]) if nb is not None]
        sym_bars.sort(key=lambda x: x["time"])

    if cached_bars:
        last_dt = str(cached_bars[-1].get("time") or "")[:10]
        suspect_intraday = _is_suspect_intraday_bar(cached_bars)
        sym_newer_or_cleaner = bool(
            sym_bars
            and str(sym_bars[-1].get("time") or "")[:10] >= last_dt
            and (
                str(sym_bars[-1].get("time") or "")[:10] > last_dt
                or abs(sym_bars[-1]["close"] - cached_bars[-1]["close"]) > 0.02
                or sym_bars[-1]["volume"] > int(cached_bars[-1].get("volume") or 0) * 1.25
            )
        )
        if (not latest_date or last_dt >= latest_date) and not suspect_intraday and not sym_newer_or_cleaner:
            if tk not in universe_tickers:
                universe_tickers.append(tk)
            return cached_bars

    bars = _merge_candle_series(cached_bars[:-1] if _is_suspect_intraday_bar(cached_bars) else cached_bars, sym_bars)

    # Fetch full 5Y history from Massive API if missing, stale, or still suspect
    need_api = (
        (len(bars) < 250 and len(cached_bars) < 250)
        or (latest_date and (not bars or str(bars[-1].get("time") or "")[:10] < latest_date))
        or _is_suspect_intraday_bar(bars)
    )
    if need_api and API_KEY:
        try:
            m_bars = get_daily_bars(tk, calendar_days=DAILY_CALENDAR_DAYS)
            if m_bars:
                bars = format_daily_candles(m_bars, limit=1300, decimals=2)
        except Exception:
            pass

    if not bars:
        bars = cached_bars

    if bars:
        save_ticker_candle_file(tk, bars, cached_hourly)
        if tk not in universe_tickers:
            universe_tickers.append(tk)
    return bars


def refresh_stale_candle_files_from_grouped(grouped_cache, latest_date, universe_tickers):
    """Top up cached data/candles/*.json files contiguously using already-fetched grouped daily bars (0 extra API calls)."""
    if not grouped_cache or not os.path.isdir(CANDLES_DIR):
        return 0
    grouped_dates = sorted(d for d, m in grouped_cache.items() if isinstance(m, dict) and m)
    if not grouped_dates:
        return 0
    min_gdate = grouped_dates[0]
    uni_set = set(universe_tickers) if universe_tickers is not None else set()
    topped_up = 0

    for fn in sorted(os.listdir(CANDLES_DIR)):
        if not fn.endswith(".json"):
            continue
        sym = fn[:-5].strip().upper()
        if not sym or sym in _FUTURES_SKIP_SET:
            continue
        path = os.path.join(CANDLES_DIR, fn)
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except Exception:
            continue
        bars = payload.get("1D") if isinstance(payload, dict) else None
        cached_hourly = (payload.get("1H") or []) if isinstance(payload, dict) else []
        if not isinstance(bars, list) or not bars:
            continue
        last_dt = str((bars[-1] or {}).get("time") or "")[:10]
        if not last_dt:
            continue
        if not latest_date or last_dt >= latest_date:
            if sym not in uni_set and universe_tickers is not None:
                universe_tickers.append(sym)
                uni_set.add(sym)
            continue
        if last_dt < min_gdate:
            continue

        prev_c = safe_float((bars[-1] or {}).get("close"), 0.0)
        new_bars = []
        split_abort = False
        for d in grouped_dates:
            if d <= last_dt:
                continue
            row = grouped_cache[d].get(sym)
            if not isinstance(row, dict):
                continue
            c = safe_float(row.get("c"), 0.0)
            if c <= 0:
                continue
            o = safe_float(row.get("o"), c)
            if prev_c > 0 and abs(o - prev_c) / prev_c > 0.45:
                split_abort = True
                break
            h = safe_float(row.get("h"), max(o, c))
            l = safe_float(row.get("l"), min(o, c))
            v = int(safe_float(row.get("v"), 0.0))
            vw = safe_float(row.get("vw"), c)
            n = int(safe_float(row.get("n"), 0.0))
            new_bars.append({
                "time": d,
                "open": round(o, 2),
                "high": round(h, 2),
                "low": round(l, 2),
                "close": round(c, 2),
                "volume": v,
                "vw": round(vw, 2),
                "n": n,
            })
            prev_c = c

        if split_abort or not new_bars:
            continue
        merged = (bars + new_bars)[-1300:]
        save_ticker_candle_file(sym, merged, cached_hourly)
        topped_up += 1
        merged_last_dt = str((merged[-1] or {}).get("time") or "")[:10]
        if (not latest_date or merged_last_dt >= latest_date) and sym not in uni_set and universe_tickers is not None:
            universe_tickers.append(sym)
            uni_set.add(sym)

    print(f"Refreshed {topped_up} cached candle files from grouped daily bars (0 extra API calls).")
    return topped_up


def sync_qm_screener(universe_tickers, massive_dyn_tickers, latest_date=""):
    scr_meta = {"screener_date": "", "screener_stale": False}
    if not SCREENER_TOKEN:
        scr_meta["screener_stale"] = True
        return None, {}, scr_meta
    try:
        wait_secs = int(os.environ.get("SCREENER_WAIT_SECS", "300" if os.environ.get("GITHUB_ACTIONS") == "true" else "0"))
        max_attempts = 4 if (latest_date and wait_secs > 0) else 1
        scr = None
        for attempt in range(max_attempts):
            scr = fetch_github_repo_json(SCREENER_REPO, "latest/screener.json", SCREENER_TOKEN)
            if not scr:
                break
            sb = scr.get("market_breadth") or {}
            scr_d = str(sb.get("Last_US_Bar_Date") or scr.get("as_of_date") or scr.get("trade_date") or "")[:10]
            scr_meta["screener_date"] = scr_d
            if not latest_date or (scr_d and scr_d >= latest_date):
                scr_meta["screener_stale"] = False
                break
            scr_meta["screener_stale"] = True
            if attempt < max_attempts - 1:
                print(f"WAIT [Screener Freshness]: screener_date={scr_d} < trade_date={latest_date}, sleeping {wait_secs}s (attempt {attempt + 1}/{max_attempts - 1})...")
                time.sleep(wait_secs)
        if not scr:
            return None, {}, scr_meta
        ohlcv_by_sym = {}
        try:
            ohlcv_raw = fetch_github_repo_json(SCREENER_REPO, "latest/ohlcv.json", SCREENER_TOKEN)
            ohlcv_by_sym.update(parse_ohlcv_map(ohlcv_raw))
        except Exception as e:
            print(f"WARN [QM Screener ohlcv.json]: {e}")
        try:
            hold_raw = fetch_github_repo_json(SCREENER_REPO, "data/ledger/holdings_ohlcv_latest.json", SCREENER_TOKEN)
            for k, v in parse_ohlcv_map(hold_raw).items():
                if k not in ohlcv_by_sym:
                    ohlcv_by_sym[k] = v
        except Exception:
            pass

        cand_list = scr.get("candidates") or scr.get("Candidates") or []
        mini_scr = {}

        for row in cand_list:
            tk = (row.get("Ticker") or "").upper()
            if not tk:
                continue
            bars = ensure_ticker_cached(tk, universe_tickers, ohlcv_by_sym, latest_date=latest_date)
            if bars:
                closes = [b["close"] for b in bars]
                e10 = calc_ema_list(closes, 10)
                e20 = calc_ema_list(closes, 20)
                slice_start = max(0, len(bars) - 48)
                mini_scr[tk] = [
                    [bars[i]["open"], bars[i]["high"], bars[i]["low"], bars[i]["close"], round(e10[i], 2), round(e20[i], 2)]
                    for i in range(slice_start, len(bars))
                ]
            theme_rs = float(row.get("Theme_RS_Proxy") or 0)
            row["_confluence"] = (theme_rs > 0) or (tk in massive_dyn_tickers)

        scr["mini_candles"] = mini_scr
        return scr, ohlcv_by_sym, scr_meta
    except Exception as e:
        print(f"ERROR [QM Screener Route B]: {e}")
        scr_meta["screener_stale"] = True
        return None, {}, scr_meta


# ==============================================================================
# MODULE C: V5.0 AI PAPER TRADE WAR ROOM (SYNC + LIVE MTM + MAE/MFE + ATTRIBUTION)
# ==============================================================================
def fetch_google_sheet_tab_csv(sheet_id, tab_name):
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&sheet={urllib.parse.quote(tab_name)}"
    raw = http_text(url)
    if raw.lstrip().startswith("<"):
        raise ValueError(f"Sheet tab {tab_name} returned HTML (not public or bridge needed).")
    reader = csv.DictReader(io.StringIO(raw))
    return [dict(r) for r in reader if any(v and str(v).strip() for v in r.values())]


def load_paper_trade_sources():
    """
    Tries automatic channels in priority order:
    1) Settled ground-truth CSVs in SCREENER_REPO (`data/ledger/trade_ledger.csv`, `daily_snapshots.csv`, `control_pass.csv`)
       + live unsynced `Pending_Orders` / `Control_Queue` from `QM_Paper_Command_Center` Google Sheet
    2) PAPER_BRIDGE_URL (Apps Script JSON returning {ledger, pending, control, snapshots})
    3) Public/Link-viewable Google Sheet `QM_Paper_Command_Center` via gviz CSV export
    4) Optional PAPER_REPO GitHub JSON
    """
    if SCREENER_REPO and SCREENER_TOKEN:
        try:
            ledger = fetch_github_repo_csv(SCREENER_REPO, "data/ledger/trade_ledger.csv", SCREENER_TOKEN)
            snapshots = fetch_github_repo_csv(SCREENER_REPO, "data/ledger/daily_snapshots.csv", SCREENER_TOKEN)
            control = fetch_github_repo_csv(SCREENER_REPO, "data/ledger/control_pass.csv", SCREENER_TOKEN)
            shadow_exits = {}
            try:
                shadow_exits = fetch_github_repo_json(SCREENER_REPO, "data/ledger/shadow_exits_latest.json", SCREENER_TOKEN) or {}
            except Exception:
                shadow_exits = {}
            if ledger or snapshots:
                pending = []
                if PAPER_SHEET_ID:
                    try:
                        pending = fetch_google_sheet_tab_csv(PAPER_SHEET_ID, "Pending_Orders")
                        sheet_ctrl = fetch_google_sheet_tab_csv(PAPER_SHEET_ID, "Control_Queue")
                        seen_ctrl = {(str(c.get("scan_date") or "")[:10], str(c.get("ticker") or "").upper()) for c in control}
                        for sc in sheet_ctrl:
                            ck = (str(sc.get("scan_date") or "")[:10], str(sc.get("ticker") or "").upper())
                            if ck[0] and ck[1] and ck not in seen_ctrl:
                                control.append(sc)
                                seen_ctrl.add(ck)
                    except Exception:
                        pass
                return {
                    "source": "qm-screener-auto (Paper Lab v3.4) + Command Sheet",
                    "ledger": ledger,
                    "pending": pending,
                    "control": control,
                    "snapshots": snapshots,
                    "shadow_exit_comparison": shadow_exits,
                }
        except Exception as e:
            print(f"WARN [Screener Repo Paper Ledger]: {e}")

    if PAPER_BRIDGE_URL:
        try:
            raw = http_text(PAPER_BRIDGE_URL).strip()
            if not raw.startswith("<"):
                j = json.loads(raw)
                if isinstance(j, dict) and (j.get("ledger") or j.get("Ledger_Mirror")):
                    return {
                        "source": "Apps Script Bridge",
                        "ledger": j.get("ledger") or j.get("Ledger_Mirror") or [],
                        "pending": j.get("pending") or j.get("Pending_Orders") or [],
                        "control": j.get("control") or j.get("Control_Queue") or [],
                        "snapshots": j.get("snapshots") or j.get("Daily_Snapshots") or [],
                    }
        except Exception as e:
            print(f"WARN [Paper Bridge]: {e}")

    if PAPER_SHEET_ID:
        try:
            ledger = fetch_google_sheet_tab_csv(PAPER_SHEET_ID, "Ledger_Mirror")
            pending = fetch_google_sheet_tab_csv(PAPER_SHEET_ID, "Pending_Orders")
            control = fetch_google_sheet_tab_csv(PAPER_SHEET_ID, "Control_Queue")
            snapshots = fetch_google_sheet_tab_csv(PAPER_SHEET_ID, "Daily_Snapshots")
            return {
                "source": "QM_Paper_Command_Center (Google Sheet)",
                "ledger": ledger,
                "pending": pending,
                "control": control,
                "snapshots": snapshots,
            }
        except Exception as e:
            print(f"WARN [Paper Sheet gviz]: {e}")

    if PAPER_REPO and SCREENER_TOKEN:
        try:
            j = fetch_github_repo_json(PAPER_REPO, "latest/paper_trade.json", SCREENER_TOKEN)
            if j:
                return {
                    "source": f"GitHub ({PAPER_REPO})",
                    "ledger": j.get("ledger") or [],
                    "pending": j.get("pending") or [],
                    "control": j.get("control") or [],
                    "snapshots": j.get("snapshots") or [],
                }
        except Exception as e:
            print(f"WARN [Paper GitHub]: {e}")

    return None



def calc_adr20_pct(bars):
    if not bars:
        return 3.0
    sub = bars[-20:]
    vals = []
    for b in sub:
        lo = float(b.get("low", b.get("l", 0)) or 0)
        hi = float(b.get("high", b.get("h", 0)) or 0)
        if lo > 0:
            vals.append(((hi - lo) / lo) * 100.0)
    return round(sum(vals) / len(vals), 2) if vals else 3.0


def build_breadth_regime_split(trades, breadth_history):
    r5_by_mmdd = {}
    for bh in (breadth_history or []):
        dt_k = str(bh.get("date") or "")
        if dt_k:
            r5_by_mmdd[dt_k] = safe_float(bh.get("r5"), 0.5)

    locked = {"label": "Stockbee r5d < 1.0 (鎖倉 0.3%)", "count": 0, "wins": 0, "sum_r": 0.0, "sum_mfe": 0.0, "sum_mae": 0.0}
    unlocked = {"label": "Stockbee r5d >= 1.0 (解鎖 0.5%+)", "count": 0, "wins": 0, "sum_r": 0.0, "sum_mfe": 0.0, "sum_mae": 0.0}

    for t in (trades or []):
        ed = str(t.get("entry_date") or "")
        mmdd = ed[5:10] if len(ed) >= 10 else ""
        r5_val = r5_by_mmdd.get(mmdd)
        if r5_val is None:
            reg_str = str(t.get("market_regime") or "").lower()
            is_locked = any(k in reg_str for k in ("defensive", "caution", "risk-off", "bear", "locked"))
        else:
            is_locked = (r5_val < 1.0)
        bkt = locked if is_locked else unlocked
        eff_r = safe_float(t.get("realized_r")) if str(t.get("status") or "").upper() != "OPEN" else safe_float(t.get("unrealized_r"))
        bkt["count"] += 1
        if eff_r > 0:
            bkt["wins"] += 1
        bkt["sum_r"] += eff_r
        bkt["sum_mfe"] += safe_float(t.get("mfe_r"))
        bkt["sum_mae"] += safe_float(t.get("mae_r"))

    def fin(b):
        c = b["count"]
        return {
            "label": b["label"],
            "count": c,
            "win_rate": round((b["wins"] / c) * 100.0, 1) if c > 0 else None,
            "avg_r": round(b["sum_r"] / c, 2) if c > 0 else 0.0,
            "total_r": round(b["sum_r"], 2),
            "avg_mfe": round(b["sum_mfe"] / c, 2) if c > 0 else 0.0,
            "avg_mae": round(b["sum_mae"] / c, 2) if c > 0 else 0.0,
        }

    return {"locked": fin(locked), "unlocked": fin(unlocked)}

def safe_float(val, default=0.0):
    try:
        if val is None:
            return default
        s = str(val).replace("$", "").replace("%", "").replace(",", "").strip()
        return float(s) if s else default
    except Exception:
        return default


def fetch_ai_context_from_screener_repo():
    if not SCREENER_TOKEN or not SCREENER_REPO:
        return None
    for path in (
        "data/ledger/ai_context_latest.json",
        "data/AI_Context_LATEST.json",
        "latest/AI_Context_LATEST.json",
        "AI_Context_LATEST.json",
    ):
        try:
            j = fetch_github_repo_json(SCREENER_REPO, path, SCREENER_TOKEN)
            if isinstance(j, dict) and (j.get("account_stats") or j.get("active_book")):
                return j
        except Exception:
            continue
    return None


def convert_ai_context_to_paper_war_room(ctx, universe_tickers, spy_bars, ohlcv_by_sym, breadth_history=None):
    latest_us_dt = datetime.fromtimestamp(spy_bars[-1]["t"] / 1000, timezone.utc).strftime("%Y-%m-%d") if spy_bars else ""
    acc_raw = ctx.get("account_stats") or {}
    active_book = ctx.get("active_book") or []
    closed_recent = ctx.get("recent_closed_10") or []
    pending_raw = list(ctx.get("pending_orders") or [])
    ctrl_raw = ctx.get("control_group_summary") or ctx.get("control_group") or []
    snaps = ctx.get("daily_snapshots") or ctx.get("equity_curve") or []

    enriched_trades = []
    active_pending = []
    regime_buckets, setup_buckets, tier_buckets = {}, {}, {}
    total_realized = safe_float(acc_raw.get("realized_pnl_usd"), 0.0)
    total_unrealized = 0.0
    total_open_risk = 0.0

    for item in active_book + closed_recent:
        tk = str(item.get("ticker") or "").upper()
        if not tk:
            continue
        st_upper = str(item.get("status") or "OPEN").upper()
        if st_upper == "PENDING_TRIGGER":
            pending_raw.append(item)
            continue
        if st_upper != "OPEN" and not st_upper.startswith("CLOSED"):
            continue
        bars = ensure_ticker_cached(tk, universe_tickers, ohlcv_by_sym, latest_date=latest_us_dt)
        fill_p = safe_float(item.get("fill_price") or item.get("entry_price"))
        last_c = bars[-1]["close"] if bars else safe_float(item.get("last_close") or item.get("current_price"), fill_p)
        init_st = safe_float(item.get("stop_loss") or item.get("init_stop"))
        cur_st = safe_float(item.get("current_stop"), init_st)
        t2r = safe_float(item.get("partial_2r_target") or item.get("target_2r"))
        sh = int(safe_float(item.get("shares")))
        rem_sh = int(safe_float(item.get("remaining_shares"), sh if st_upper == "OPEN" else 0))
        init_r_ps = abs(fill_p - init_st) if (fill_p > 0 and init_st > 0 and fill_p != init_st) else 1.0
        ur = round((last_c - fill_p) / init_r_ps, 2) if st_upper == "OPEN" else 0.0
        upnl = round((last_c - fill_p) * rem_sh, 2) if st_upper == "OPEN" else 0.0
        rpnl = safe_float(item.get("realized_pnl_usd"), 0.0)
        rr = safe_float(item.get("realized_r"), 0.0)
        mfe_r = safe_float(item.get("mfe_r"), max(0.0, ur if st_upper == "OPEN" else rr))
        mae_r = safe_float(item.get("mae_r"), min(0.0, ur if st_upper == "OPEN" else rr))
        open_risk = round(max(0.0, (fill_p - cur_st) * rem_sh), 2) if st_upper == "OPEN" else 0.0
        if st_upper == "OPEN":
            total_unrealized += upnl
            total_open_risk += open_risk

        setup_tag = str(item.get("setup_tag") or "Post_EP_Flag_A+")
        tier = str(item.get("screener_tier") or item.get("tier") or "S").upper()
        regime_short = str(item.get("market_regime") or ctx.get("market_regime") or "Defensive_Caution").split("(")[0].strip()
        eff_r = ur if st_upper == "OPEN" else rr

        for grp_map, grp_key in ((regime_buckets, regime_short), (setup_buckets, setup_tag), (tier_buckets, f"Tier {tier}")):
            bkt = grp_map.setdefault(grp_key, {"name": grp_key, "count": 0, "wins": 0, "sum_r": 0.0, "sum_mfe": 0.0, "sum_mae": 0.0})
            bkt["count"] += 1
            if eff_r > 0:
                bkt["wins"] += 1
            bkt["sum_r"] += eff_r
            bkt["sum_mfe"] += mfe_r
            bkt["sum_mae"] += mae_r

        dist_st = round(((last_c - cur_st) / last_c) * 100.0, 2) if last_c > 0 and cur_st > 0 else 0.0
        dist_2r = round(((t2r - last_c) / last_c) * 100.0, 2) if last_c > 0 and t2r > 0 else 0.0

        enriched_trades.append({
            "order_id": item.get("order_id", ""),
            "ticker": tk,
            "status": st_upper,
            "setup_tag": setup_tag,
            "tier": tier,
            "market_regime": regime_short,
            "entry_date": str(item.get("entry_date") or "")[:10],
            "exit_date": str(item.get("exit_date") or "")[:10],
            "fill_price": round(fill_p, 2),
            "last_close": round(last_c, 2),
            "init_stop": round(init_st, 2),
            "current_stop": round(cur_st, 2),
            "target_2r": round(t2r, 2),
            "shares": sh,
            "remaining_shares": rem_sh,
            "open_risk_usd": open_risk,
            "unrealized_pnl": round(upnl, 2),
            "unrealized_r": round(ur, 2),
            "realized_pnl": round(rpnl, 2),
            "realized_r": round(rr, 2),
            "mfe_r": round(mfe_r, 2),
            "mae_r": round(mae_r, 2),
            "dist_stop_pct": dist_st,
            "dist_2r_pct": dist_2r,
            "holding_days": int(safe_float(item.get("holding_days"), 1)),
            "notes": item.get("notes", ""),
        })

    seen_pend = set()
    for p in pending_raw:
        tk = str(p.get("ticker") or "").upper()
        trig = safe_float(p.get("trigger_price"))
        if not tk or (tk, round(trig, 2)) in seen_pend:
            continue
        seen_pend.add((tk, round(trig, 2)))
        p_bars = ensure_ticker_cached(tk, universe_tickers, ohlcv_by_sym, latest_date=latest_us_dt)
        adr20 = calc_adr20_pct(p_bars)
        explicit_mc = safe_float(p.get("max_chase_limit") or p.get("Max_Chase_Limit") or p.get("max_chase_price"))
        max_chase = round(explicit_mc, 2) if explicit_mc > 0 else (round(trig + 0.25 * (trig * adr20 / 100.0), 2) if trig > 0 else 0.0)
        plan_dt = str(p.get("valid_from") or p.get("plan_date") or "")[:10]
        active_pending.append({
            "order_id": p.get("order_id", ""),
            "plan_date": plan_dt,
            "ticker": tk,
            "setup_tag": p.get("setup_tag", ""),
            "tier": p.get("screener_tier") or p.get("tier") or "",
            "action": str(p.get("action") or p.get("entry_order_type") or "BUY_STOP").upper(),
            "zone_low": safe_float(p.get("zone_low")),
            "zone_high": safe_float(p.get("zone_high")),
            "recommended_risk_mult": safe_float(p.get("recommended_risk_mult"), 1.0),
            "trigger_price": trig,
            "stop_loss": safe_float(p.get("stop_loss")),
            "shares": int(safe_float(p.get("shares"))),
            "risk_usd": safe_float(p.get("risk_usd")),
            "partial_2r_target": safe_float(p.get("partial_2r_target")),
            "adr20_pct": adr20,
            "max_chase_price": max_chase,
            "gap_status": "READY",
            "sync_status": "PENDING_TRIGGER",
            "notes": p.get("notes", ""),
        })

    base_cap = safe_float(acc_raw.get("starting_capital"), 100000.0)
    live_eq = round(base_cap + total_realized + total_unrealized, 2)
    deployed = sum(t["last_close"] * t["remaining_shares"] for t in enriched_trades if t["status"] == "OPEN")
    cash_usd = round(live_eq - deployed, 2)
    cash_pct = round(max(0.0, (cash_usd / live_eq) * 100.0), 1) if live_eq > 0 else 100.0

    curve = [{"date": "Start", "equity": base_cap, "spy_equity": base_cap, "cash_pct": 100.0, "dd_pct": 0.0}]
    for s in snaps:
        dt_s = str(s.get("date") or "")[:10]
        if not dt_s:
            continue
        curve.append({
            "date": dt_s,
            "equity": round(safe_float(s.get("equity_usd") or s.get("equity"), live_eq), 2),
            "spy_equity": round(safe_float(s.get("spy_equity"), base_cap), 2),
            "cash_pct": safe_float(s.get("cash_pct"), cash_pct),
            "dd_pct": safe_float(s.get("dd_pct"), 0.0),
        })
    if len(curve) == 1:
        curve.append({"date": str(ctx.get("as_of_us_date") or ctx.get("as_of_date") or latest_us_dt or "Latest")[:10], "equity": live_eq, "spy_equity": base_cap, "cash_pct": cash_pct, "dd_pct": safe_float(acc_raw.get("max_dd_pct") or acc_raw.get("max_drawdown_pct"), 0.0)})

    ctrl_out = []
    for c in (ctrl_raw if isinstance(ctrl_raw, list) else []):
        tk = str(c.get("ticker") or "").upper()
        scan_c = safe_float(c.get("scan_close"))
        if not tk or scan_c <= 0:
            continue
        c_bars = ensure_ticker_cached(tk, universe_tickers, ohlcv_by_sym, latest_date=latest_us_dt)
        cur_c = c_bars[-1]["close"] if c_bars else safe_float(c.get("cur_close") or c.get("last_close"), scan_c)
        ret_p = round(((cur_c - scan_c) / scan_c) * 100.0, 2)
        ctrl_out.append({
            "scan_date": str(c.get("scan_date") or "")[:10],
            "ticker": tk,
            "tier": str(c.get("screener_tier") or c.get("tier") or "S").upper(),
            "decision": str(c.get("ai_decision") or c.get("decision") or "WATCH").upper(),
            "reason": str(c.get("pass_reason") or c.get("reason") or ""),
            "scan_close": round(scan_c, 2),
            "cur_close": round(cur_c, 2),
            "ret_pct": ret_p,
            "max_up_pct": round(safe_float(c.get("max_gain_20d_pct") or c.get("max_up_pct"), ret_p), 2),
            "max_dd_pct": round(safe_float(c.get("max_dd_20d_pct") or c.get("max_dd_pct"), ret_p), 2),
        })

    def fin_b(bmap):
        out = []
        for _, v in bmap.items():
            cnt = max(1, v["count"])
            out.append({"name": v["name"], "count": v["count"], "win_rate": round((v["wins"]/cnt)*100.0, 1), "avg_r": round(v["sum_r"]/cnt, 2), "total_r": round(v["sum_r"], 2), "avg_mfe": round(v["sum_mfe"]/cnt, 2), "avg_mae": round(v["sum_mae"]/cnt, 2)})
        return sorted(out, key=lambda x: x["total_r"], reverse=True)

    open_only = [t for t in enriched_trades if t["status"] == "OPEN"]
    hkt_now = (datetime.now(timezone.utc) + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M HKT")
    return {
        "updated_at": f"自動同步於 {hkt_now}",
        "source": "qm-screener-auto (AI_Context_LATEST.json)",
        "account": {
            "starting_capital": base_cap,
            "live_equity": live_eq,
            "total_return_pct": round(((live_eq - base_cap) / base_cap) * 100.0, 2),
            "realized_pnl_usd": round(total_realized, 2),
            "unrealized_pnl_usd": round(total_unrealized, 2),
            "cash_usd": cash_usd,
            "cash_pct": cash_pct,
            "open_positions": len(open_only),
            "open_risk_usd": round(total_open_risk, 2),
            "open_risk_pct": round((total_open_risk / live_eq) * 100.0, 2) if live_eq > 0 else 0.0,
            "max_dd_pct": safe_float(acc_raw.get("max_dd_pct") or acc_raw.get("max_drawdown_pct"), 0.0),
            "closed_count": int(safe_float(acc_raw.get("closed_trades"), 0)),
            "win_rate": acc_raw.get("win_rate_pct") if acc_raw.get("win_rate_pct") is not None else acc_raw.get("win_rate"),
            "expectancy_r": round(sum(t["unrealized_r"] for t in open_only) / max(1, len(open_only)), 2),
        },
        "trades": enriched_trades,
        "pending_orders": active_pending,
        "control_group": ctrl_out,
        "equity_curve": curve,
        "shadow_exit_comparison": raw.get("shadow_exit_comparison") or {},
        "leader_lists": raw.get("leader_lists") or {},
        "breadth_regime_split": build_breadth_regime_split(enriched_trades, breadth_history),
        "attribution": {
            "by_regime": fin_b(regime_buckets),
            "by_setup": fin_b(setup_buckets),
            "by_tier": fin_b(tier_buckets),
        },
    }


def build_paper_trade_war_room(universe_tickers, spy_bars, ohlcv_by_sym, existing_paper, breadth_history=None):
    raw_src = load_paper_trade_sources()
    if not raw_src:
        ai_ctx = fetch_ai_context_from_screener_repo()
        if ai_ctx:
            print("SUCCESS [Paper Trade V5.0]: Synced from ai_context_latest.json fallback!")
            return convert_ai_context_to_paper_war_room(ai_ctx, universe_tickers, spy_bars, ohlcv_by_sym, breadth_history=breadth_history)
        print("WARN [Paper Trade V5.0]: Could not fetch live Ledger/Sheet/Bridge; keeping cached paper_trade.json if present.")
        return existing_paper

    ledger_rows = raw_src.get("ledger") or []
    pending_rows = list(raw_src.get("pending") or [])
    control_rows = raw_src.get("control") or []
    snap_rows = raw_src.get("snapshots") or []

    enriched_trades = []
    ledger_pending_rows = []
    total_realized_usd = 0.0
    total_unrealized_usd = 0.0
    total_open_risk_usd = 0.0
    total_deployed_usd = 0.0
    closed_r_list = []
    wins_r = []
    losses_r = []

    regime_buckets = {}
    setup_buckets = {}
    tier_buckets = {}

    latest_us_dt = datetime.fromtimestamp(spy_bars[-1]["t"] / 1000, timezone.utc).strftime("%Y-%m-%d") if spy_bars else ""
    ledger_order_ids = set()
    active_open_tickers = set()
    for row in ledger_rows:
        oid = (row.get("order_id") or "").strip().upper()
        tk = (row.get("ticker") or "").strip().upper()
        if not tk:
            continue
        status = (row.get("status") or "OPEN").strip().upper()
        if status == "PENDING_TRIGGER":
            ledger_pending_rows.append(row)
            if oid:
                ledger_order_ids.add(oid)
            continue
        if oid:
            ledger_order_ids.add(oid)
        if status == "OPEN":
            active_open_tickers.add(tk)
        elif not status.startswith("CLOSED"):
            # Skip EXPIRED_NO_FILL, CANCELLED_*, SKIPPED_GAP_UP, etc. so they never pollute active/closed stats
            continue
        entry_date = (row.get("entry_date") or row.get("plan_date") or "").strip()[:10]
        fill_price = safe_float(row.get("fill_price") or row.get("trigger_price"))
        init_stop = safe_float(row.get("stop_loss"))
        cur_stop = safe_float(row.get("current_stop") or init_stop)
        target_2r = safe_float(row.get("partial_2r_target"))
        shares = int(safe_float(row.get("shares")))
        rem_shares = int(safe_float(row.get("remaining_shares"), shares if status == "OPEN" else 0))
        risk_usd = safe_float(row.get("risk_usd"))
        realized_pnl = safe_float(row.get("realized_pnl_usd"))
        realized_r = safe_float(row.get("realized_r"))
        exit_price = safe_float(row.get("exit_price"))
        exit_date = (row.get("exit_date") or "").strip()[:10]
        setup_tag = (row.get("setup_tag") or "Unknown").strip()
        tier = (row.get("screener_tier") or "-").strip().upper()
        regime_raw = (row.get("market_regime") or "Unknown").strip()
        regime_short = regime_raw.split("(")[0].strip()

        bars = ensure_ticker_cached(tk, universe_tickers, ohlcv_by_sym, latest_date=latest_us_dt)
        last_close = bars[-1]["close"] if bars else (exit_price if exit_price > 0 else fill_price)
        last_bar_date = bars[-1]["time"] if bars else ""

        # Compute holding window bars for MAE / MFE
        hold_bars = []
        if bars and entry_date:
            for b in bars:
                if b["time"] >= entry_date and (not exit_date or b["time"] <= exit_date):
                    hold_bars.append(b)
        if not hold_bars and bars:
            hold_bars = [bars[-1]]

        init_r_per_share = abs(fill_price - init_stop) if (fill_price > 0 and init_stop > 0 and fill_price != init_stop) else (risk_usd / max(1, shares) if risk_usd > 0 else 1.0)
        max_high = max((b["high"] for b in hold_bars), default=fill_price)
        min_low = min((b["low"] for b in hold_bars), default=fill_price)
        mfe_r = round((max_high - fill_price) / init_r_per_share, 2) if init_r_per_share > 0 else 0.0
        mae_r = round((min_low - fill_price) / init_r_per_share, 2) if init_r_per_share > 0 else 0.0

        unrealized_pnl = 0.0
        unrealized_r = 0.0
        open_risk_usd = 0.0
        if status == "OPEN" and rem_shares > 0 and fill_price > 0:
            unrealized_pnl = round((last_close - fill_price) * rem_shares, 2)
            unrealized_r = round((last_close - fill_price) / init_r_per_share, 2) if init_r_per_share > 0 else 0.0
            open_risk_usd = round(max(0.0, (fill_price - cur_stop) * rem_shares), 2)
            total_deployed_usd += round(last_close * rem_shares, 2)

        total_realized_usd += realized_pnl
        total_unrealized_usd += unrealized_pnl
        total_open_risk_usd += open_risk_usd

        effective_r = realized_r if status != "OPEN" else unrealized_r
        if status.startswith("CLOSED"):
            closed_r_list.append(realized_r)
            if realized_r > 0:
                wins_r.append(realized_r)
            elif realized_r < 0:
                losses_r.append(realized_r)

        # Attribution buckets (include both closed & live MTM so day-1/2 data already visualizes)
        for grp_map, grp_key in ((regime_buckets, regime_short), (setup_buckets, setup_tag), (tier_buckets, f"Tier {tier}")):
            bkt = grp_map.setdefault(grp_key, {"name": grp_key, "count": 0, "wins": 0, "sum_r": 0.0, "sum_mfe": 0.0, "sum_mae": 0.0})
            bkt["count"] += 1
            if effective_r > 0:
                bkt["wins"] += 1
            bkt["sum_r"] += effective_r
            bkt["sum_mfe"] += mfe_r
            bkt["sum_mae"] += mae_r

        dist_stop_pct = round(((last_close - cur_stop) / last_close) * 100.0, 2) if last_close > 0 and cur_stop > 0 else 0.0
        dist_2r_pct = round(((target_2r - last_close) / last_close) * 100.0, 2) if last_close > 0 and target_2r > 0 else 0.0

        enriched_trades.append({
            "order_id": row.get("order_id", ""),
            "ticker": tk,
            "status": status,
            "setup_tag": setup_tag,
            "tier": tier,
            "market_regime": regime_short,
            "entry_date": entry_date,
            "exit_date": exit_date,
            "fill_price": round(fill_price, 2),
            "last_close": round(last_close, 2),
            "last_bar_date": last_bar_date,
            "init_stop": round(init_stop, 2),
            "current_stop": round(cur_stop, 2),
            "target_2r": round(target_2r, 2),
            "exit_price": round(exit_price, 2),
            "shares": shares,
            "remaining_shares": rem_shares,
            "risk_usd": round(risk_usd, 2),
            "open_risk_usd": open_risk_usd,
            "unrealized_pnl": unrealized_pnl,
            "unrealized_r": unrealized_r,
            "realized_pnl": round(realized_pnl, 2),
            "realized_r": round(realized_r, 2),
            "mfe_r": mfe_r,
            "mae_r": mae_r,
            "dist_stop_pct": dist_stop_pct,
            "dist_2r_pct": dist_2r_pct,
            "holding_days": max(1, len(hold_bars)),
            "notes": row.get("notes", ""),
        })

    # Pending Orders (combine settled PENDING_TRIGGER rows from trade_ledger + unsynced NEW rows from Command Sheet)
    active_pending = []
    seen_pending_keys = set()
    combined_pending = [(p, True) for p in ledger_pending_rows] + [(p, False) for p in pending_rows]
    for p, from_settled_ledger in combined_pending:
        st = (p.get("sync_status") or p.get("status") or "").strip().upper()
        ctype = (p.get("cmd_type") or p.get("action_type") or "NEW_ORDER").strip().upper()
        oid = (p.get("order_id") or "").strip().upper()
        tk = (p.get("ticker") or "").strip().upper()
        plan_dt = (p.get("plan_date") or "").strip()[:10]
        valid_dt = (p.get("valid_from") or plan_dt or "").strip()[:10]
        if not tk or ctype not in ("", "NEW_ORDER"):
            continue
        if (not from_settled_ledger) and oid and oid in ledger_order_ids:
            continue
        if st and st not in ("NEW", "PENDING", "QUEUED", "ACTIVE", "PENDING_TRIGGER"):
            continue
        if (not from_settled_ledger) and latest_us_dt and valid_dt and valid_dt <= latest_us_dt:
            continue
        trig = safe_float(p.get("trigger_price"))
        dedup_key = (tk, round(trig, 2))
        if dedup_key in seen_pending_keys:
            continue
        seen_pending_keys.add(dedup_key)
        p_bars = ensure_ticker_cached(tk, universe_tickers, ohlcv_by_sym, latest_date=latest_us_dt)
        adr20 = calc_adr20_pct(p_bars)
        explicit_mc = safe_float(p.get("max_chase_limit") or p.get("Max_Chase_Limit") or p.get("max_chase_price"))
        max_chase = round(explicit_mc, 2) if explicit_mc > 0 else (round(trig + 0.25 * (trig * adr20 / 100.0), 2) if trig > 0 else 0.0)
        last_open = safe_float(p_bars[-1].get("open")) if p_bars else 0.0
        eff_dt = valid_dt or plan_dt
        gap_skipped = bool(trig > 0 and max_chase > 0 and last_open > max_chase and p_bars and eff_dt and str(p_bars[-1].get("time") or "")[:10] >= eff_dt)
        active_pending.append({
            "order_id": p.get("order_id", ""),
            "plan_date": eff_dt,
            "ticker": tk,
            "setup_tag": p.get("setup_tag", ""),
            "tier": p.get("screener_tier", ""),
            "trigger_price": trig,
            "stop_loss": safe_float(p.get("stop_loss")),
            "shares": int(safe_float(p.get("shares"))),
            "risk_usd": safe_float(p.get("risk_usd")),
            "action": str(p.get("action") or p.get("entry_order_type") or "BUY_STOP").upper(),
            "zone_low": safe_float(p.get("zone_low")),
            "zone_high": safe_float(p.get("zone_high")),
            "recommended_risk_mult": safe_float(p.get("recommended_risk_mult"), 1.0),
            "partial_2r_target": safe_float(p.get("partial_2r_target")),
            "adr20_pct": adr20,
            "max_chase_price": max_chase,
            "gap_status": "SKIPPED_GAP_TOO_WIDE" if gap_skipped else "READY",
            "sync_status": "SKIPPED_GAP_TOO_WIDE" if gap_skipped else (st or "NEW"),
            "notes": p.get("notes", ""),
        })

    # Control Group (PASS / WATCH counterfactual performance)
    control_items = []
    for c in control_rows:
        tk = (c.get("ticker") or "").strip().upper()
        scan_dt = (c.get("scan_date") or "").strip()[:10]
        scan_close = safe_float(c.get("scan_close"))
        if not tk or scan_close <= 0:
            continue
        bars = ensure_ticker_cached(tk, universe_tickers, ohlcv_by_sym, latest_date=latest_us_dt)
        cur_close = bars[-1]["close"] if bars else scan_close
        fwd_bars = [b for b in bars if b["time"] > scan_dt] if bars else []
        max_after = max((b["high"] for b in fwd_bars), default=cur_close)
        min_after = min((b["low"] for b in fwd_bars), default=cur_close)
        ret_pct = round(((cur_close - scan_close) / scan_close) * 100.0, 2)
        max_up_pct = round(((max_after - scan_close) / scan_close) * 100.0, 2)
        max_dd_pct = round(((min_after - scan_close) / scan_close) * 100.0, 2)
        control_items.append({
            "scan_date": scan_dt,
            "ticker": tk,
            "tier": (c.get("screener_tier") or "-").upper(),
            "decision": (c.get("ai_decision") or "WATCH").upper(),
            "reason": c.get("pass_reason", ""),
            "scan_close": round(scan_close, 2),
            "cur_close": round(cur_close, 2),
            "ret_pct": ret_pct,
            "max_up_pct": max_up_pct,
            "max_dd_pct": max_dd_pct,
            "days_elapsed": len(fwd_bars),
        })

    # Equity Curve vs SPY normalized to $100,000
    base_capital = 100000.0
    curve = [{"date": "Start", "equity": base_capital, "spy_equity": base_capital, "cash_pct": 100.0, "dd_pct": 0.0}]
    spy_by_date = {}
    if spy_bars:
        for b in spy_bars[-60:]:
            d_s = datetime.fromtimestamp(b["t"] / 1000, timezone.utc).strftime("%Y-%m-%d")
            spy_by_date[d_s] = float(b["c"])

    first_spy = None
    peak_eq = base_capital
    for s in snap_rows:
        dt_s = (s.get("date") or "").strip()[:10]
        eq_v = safe_float(s.get("equity_usd"), base_capital)
        if not dt_s:
            continue
        if first_spy is None and dt_s in spy_by_date:
            first_spy = spy_by_date[dt_s]
        spy_eq = round(base_capital * (spy_by_date[dt_s] / first_spy), 2) if (first_spy and dt_s in spy_by_date) else base_capital
        peak_eq = max(peak_eq, eq_v)
        dd_v = round(((eq_v - peak_eq) / peak_eq) * 100.0, 2)
        curve.append({
            "date": dt_s,
            "equity": round(eq_v, 2),
            "spy_equity": spy_eq,
            "cash_pct": safe_float(s.get("cash_pct"), 100.0),
            "dd_pct": dd_v,
        })

    # Append live MTM point if latest US trade date is newer than last snapshot
    live_equity = round(base_capital + total_realized_usd + total_unrealized_usd, 2)
    latest_spy_dt = datetime.fromtimestamp(spy_bars[-1]["t"] / 1000, timezone.utc).strftime("%Y-%m-%d") if spy_bars else ""
    if latest_spy_dt and (len(curve) == 1 or curve[-1]["date"] < latest_spy_dt):
        if first_spy is None and latest_spy_dt in spy_by_date:
            first_spy = spy_by_date[latest_spy_dt]
        spy_eq_now = round(base_capital * (spy_by_date[latest_spy_dt] / first_spy), 2) if (first_spy and latest_spy_dt in spy_by_date) else base_capital
        peak_eq = max(peak_eq, live_equity)
        curve.append({
            "date": latest_spy_dt + " (MTM)",
            "equity": live_equity,
            "spy_equity": spy_eq_now,
            "cash_pct": round(max(0.0, ((live_equity - total_deployed_usd) / live_equity) * 100.0), 1),
            "dd_pct": round(((live_equity - peak_eq) / peak_eq) * 100.0, 2),
        })

    def finalize_buckets(bmap):
        out_list = []
        for k, v in bmap.items():
            cnt = max(1, v["count"])
            out_list.append({
                "name": v["name"],
                "count": v["count"],
                "win_rate": round((v["wins"] / cnt) * 100.0, 1),
                "avg_r": round(v["sum_r"] / cnt, 2),
                "total_r": round(v["sum_r"], 2),
                "avg_mfe": round(v["sum_mfe"] / cnt, 2),
                "avg_mae": round(v["sum_mae"] / cnt, 2),
            })
        return sorted(out_list, key=lambda x: x["total_r"], reverse=True)

    closed_cnt = len(closed_r_list)
    win_rate = round((len(wins_r) / closed_cnt) * 100.0, 1) if closed_cnt > 0 else None
    avg_win_r = round(sum(wins_r) / len(wins_r), 2) if wins_r else 0.0
    avg_loss_r = round(abs(sum(losses_r) / len(losses_r)), 2) if losses_r else 0.0
    expectancy_r = round(sum(closed_r_list) / closed_cnt, 2) if closed_cnt > 0 else round(sum(t["unrealized_r"] for t in enriched_trades) / max(1, len(enriched_trades)), 2)

    hkt_now = (datetime.now(timezone.utc) + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M HKT")
    out_paper = {
        "updated_at": f"自動同步於 {hkt_now}",
        "source": raw_src["source"],
        "account": {
            "starting_capital": base_capital,
            "live_equity": live_equity,
            "total_return_pct": round(((live_equity - base_capital) / base_capital) * 100.0, 2),
            "realized_pnl_usd": round(total_realized_usd, 2),
            "unrealized_pnl_usd": round(total_unrealized_usd, 2),
            "cash_usd": round(live_equity - total_deployed_usd, 2),
            "cash_pct": round(max(0.0, ((live_equity - total_deployed_usd) / live_equity) * 100.0), 1),
            "open_positions": sum(1 for t in enriched_trades if t["status"] == "OPEN"),
            "open_risk_usd": round(total_open_risk_usd, 2),
            "open_risk_pct": round((total_open_risk_usd / live_equity) * 100.0, 2),
            "max_dd_pct": min((pt["dd_pct"] for pt in curve), default=0.0),
            "closed_count": closed_cnt,
            "win_rate": win_rate,
            "avg_win_r": avg_win_r,
            "avg_loss_r": avg_loss_r,
            "expectancy_r": expectancy_r,
        },
        "trades": enriched_trades,
        "pending_orders": active_pending,
        "control_group": control_items,
        "equity_curve": curve,
        "breadth_regime_split": build_breadth_regime_split(enriched_trades, breadth_history),
        "attribution": {
            "by_regime": finalize_buckets(regime_buckets),
            "by_setup": finalize_buckets(setup_buckets),
            "by_tier": finalize_buckets(tier_buckets),
        },
    }
    print(f"SUCCESS [Paper Trade V5.1]: Equity=${live_equity:,.2f}, Trades={len(enriched_trades)}, Pending={len(active_pending)}, Control={len(control_items)}.")
    return out_paper


def build_war_room_decision_intel(paper_data, breadth_out, spy_m, screener_data, macro_events, trade_date):
    """
    Phase C & E intelligence for War Room Tab 04:
    - action_list (STOP_HIT / NEAR_STOP / TARGET_2R / TRAIL_EMA10 / TIME_STOP / EARNINGS_GATE / MACRO_GATE)
    - portfolio_heat (open risk, projected risk incl. pending, sector concentration, 60D correlation > 0.70)
    - exposure_dial (ADVISORY 0/25/50/100% + equity-curve brake)
    - setup_scorecard_v2 (per-track + Control comparison)
    """
    if not paper_data:
        return paper_data
    acct = paper_data.get("account") or {}
    equity = safe_float(acct.get("live_equity"), 100000.0) or 100000.0
    trades = paper_data.get("trades") or []
    pending = paper_data.get("pending_orders") or []
    control = paper_data.get("control_group") or []

    # Map earnings & sector from screener.json if available
    earnings_map = {}
    sector_map = {}
    if screener_data:
        for row in (screener_data.get("candidates") or screener_data.get("Candidates") or []):
            tk = str(row.get("Ticker") or "").upper()
            if not tk:
                continue
            ed = str(row.get("Earnings_Date") or row.get("Next_Earnings") or "")[:10]
            if ed:
                earnings_map[tk] = ed
            sec = str(row.get("Theme") or row.get("Sector") or "")
            if sec:
                sector_map[tk] = sec

    # Upcoming macro events within 3 calendar days
    upcoming_macro = []
    try:
        td_obj = datetime.fromisoformat(trade_date).date()
        for ev in (macro_events or []):
            ed_s = str(ev.get("date") or "")[:10]
            if not ed_s:
                continue
            ed_obj = datetime.fromisoformat(ed_s).date()
            dd = (ed_obj - td_obj).days
            if 0 <= dd <= 4:
                upcoming_macro.append({
                    "date": ed_s,
                    "days": dd,
                    "name": ev.get("name", ""),
                    "type": ev.get("type", ""),
                })
    except Exception:
        pass

    action_list = []
    for ev in upcoming_macro:
        if ev["days"] <= 2:
            action_list.append({
                "severity": "AMBER",
                "ticker": "MACRO",
                "rule": "MACRO_GATE",
                "msg": f"{ev['days']} 日後 {ev['name']} ({ev['date']})，注意開倉風險",
            })

    open_trades = [t for t in trades if t.get("status") == "OPEN"]
    closed_trades = [t for t in trades if str(t.get("status") or "").startswith("CLOSED")]

    open_risk_usd = 0.0
    sector_counts = {}
    ret_series_map = {}
    for t in open_trades:
        tk = str(t.get("ticker") or "").upper()
        last_c = safe_float(t.get("last_close"), 0.0)
        cur_stop = safe_float(t.get("current_stop"), safe_float(t.get("init_stop"), 0.0))
        ur = safe_float(t.get("unrealized_r"), 0.0)
        hdays = int(safe_float(t.get("holding_days"), 0))
        open_risk_usd += max(0.0, safe_float(t.get("open_risk_usd"), 0.0))

        # Load local candle cache for ATR14, EMA10 & 60D correlation
        c_path = os.path.join(CANDLES_DIR, f"{tk}.json")
        c_data = load_json_safe(c_path, {})
        c_bars = c_data.get("1D") or []
        atr14 = 0.0
        ema10 = 0.0
        if len(c_bars) >= 16:
            closes = [float(x["close"]) for x in c_bars if x.get("close", 0) > 0]
            if closes:
                ema10 = calc_ema_list(closes, 10)[-1]
                rets = [(closes[i] / closes[i - 1] - 1.0) for i in range(max(1, len(closes) - 60), len(closes))]
                if len(rets) >= 20:
                    ret_series_map[tk] = rets
            tr_vals = []
            for i in range(max(1, len(c_bars) - 14), len(c_bars)):
                h, l, pc = float(c_bars[i]["high"]), float(c_bars[i]["low"]), float(c_bars[i - 1]["close"])
                tr_vals.append(max(h - l, abs(h - pc), abs(l - pc)))
            if tr_vals:
                atr14 = sum(tr_vals) / len(tr_vals)

        if last_c > 0 and cur_stop > 0:
            if last_c <= cur_stop:
                action_list.append({"severity": "RED", "ticker": tk, "rule": "STOP_HIT", "msg": f"收市 ${last_c:.2f} ≤ 止損 ${cur_stop:.2f}，確認出場"})
            elif atr14 > 0 and (last_c - cur_stop) < 0.5 * atr14:
                action_list.append({"severity": "RED", "ticker": tk, "rule": "NEAR_STOP", "msg": f"距止損僅 ${(last_c - cur_stop):.2f} (<0.5 ATR)，高度警戒"})
        if ur >= 2.0:
            action_list.append({"severity": "GREEN", "ticker": tk, "rule": "TARGET_2R", "msg": f"浮盈 {ur:+.2f}R (≥2R)，建議減半倉並將止損移至保本"})
        if ema10 > 0 and last_c > 0 and last_c < ema10 and ur >= 1.0:
            action_list.append({"severity": "AMBER", "ticker": tk, "rule": "TRAIL_EMA10", "msg": f"收市 ${last_c:.2f} 跌穿 EMA10 ${ema10:.2f}，留意移動止損"})
        if len(c_bars) >= 12 and last_c > 0:
            _cls_p = [float(x["close"]) for x in c_bars if x.get("close", 0) > 0]
            _ema9_p = calc_ema_list(_cls_p, 9)[-1] if _cls_p else 0.0
            _adr_vals = [((float(x["high"]) - float(x["low"])) / float(x["low"])) * 100.0 for x in c_bars[-20:] if float(x.get("low") or 0) > 0]
            _adr_pct_p = (sum(_adr_vals) / len(_adr_vals)) if _adr_vals else 4.5
            _adr_d_p = max(last_c * _adr_pct_p / 100.0, 0.01)
            if _ema9_p > 0 and (last_c - _ema9_p) / _adr_d_p >= 2.5:
                _lo1 = float(c_bars[-1]["low"])
                _lo2 = min(_lo1, float(c_bars[-2]["low"])) if len(c_bars) >= 2 else _lo1
                action_list.append({"severity": "GREEN", "ticker": tk, "rule": "PARABOLIC_1OR2BAR", "msg": f"急升拋離 9EMA ≥2.5×ADR，建議收緊止損至 1-Bar低 ${_lo1:.2f} / 2-Bar低 ${_lo2:.2f}"})
        if hdays >= 5 and ur < 0.5:
            action_list.append({"severity": "AMBER", "ticker": tk, "rule": "TIME_STOP", "msg": f"持倉 {hdays} 日仍 {ur:+.2f}R (<0.5R)，檢視是否時間止損"})

        e_date = earnings_map.get(tk, "")
        if e_date and trade_date:
            try:
                dd = (datetime.fromisoformat(e_date).date() - datetime.fromisoformat(trade_date).date()).days
                if 0 <= dd <= 5:
                    action_list.append({"severity": "AMBER", "ticker": tk, "rule": "EARNINGS_GATE", "msg": f"{dd} 日後業績 ({e_date})，留意跳空風險"})
                    t["earnings_warning"] = f"業績 {e_date} ({dd}D)"
            except Exception:
                pass

        sec_lbl = sector_map.get(tk) or t.get("setup_tag") or "Other"
        sector_counts[sec_lbl] = sector_counts.get(sec_lbl, 0) + 1

    # Flag pending orders with upcoming earnings
    pending_risk_usd = 0.0
    for p in pending:
        pending_risk_usd += max(0.0, safe_float(p.get("risk_usd"), 0.0))
        tk = str(p.get("ticker") or "").upper()
        e_date = earnings_map.get(tk, "")
        if e_date and trade_date:
            try:
                dd = (datetime.fromisoformat(e_date).date() - datetime.fromisoformat(trade_date).date()).days
                if 0 <= dd <= 14:
                    p["earnings_warning"] = f"業績 {e_date} ({dd}D)"
            except Exception:
                pass

    # Pairwise 60D return correlation among open positions
    high_corr_pairs = []
    tks = sorted(ret_series_map.keys())
    for i in range(len(tks)):
        for j in range(i + 1, len(tks)):
            a, b = tks[i], tks[j]
            ra, rb = ret_series_map[a], ret_series_map[b]
            n = min(len(ra), len(rb))
            if n < 20:
                continue
            xa, xb = ra[-n:], rb[-n:]
            ma, mb = sum(xa) / n, sum(xb) / n
            va = sum((x - ma) ** 2 for x in xa)
            vb = sum((x - mb) ** 2 for x in xb)
            if va > 1e-12 and vb > 1e-12:
                corr = sum((x - ma) * (y - mb) for x, y in zip(xa, xb)) / math.sqrt(va * vb)
                if corr >= 0.70:
                    high_corr_pairs.append({"pair": f"{a}/{b}", "corr60": round(corr, 2)})

    open_risk_pct = round(open_risk_usd / equity * 100.0, 2)
    projected_heat_pct = round((open_risk_usd + pending_risk_usd) / equity * 100.0, 2)
    conc_warnings = [f"{k} ({v}隻)" for k, v in sector_counts.items() if v >= 3]
    portfolio_heat = {
        "open_risk_usd": round(open_risk_usd, 2),
        "open_risk_pct": open_risk_pct,
        "pending_risk_usd": round(pending_risk_usd, 2),
        "projected_heat_pct": projected_heat_pct,
        "heat_cap_pct": 2.0,
        "heat_breach": open_risk_pct > 2.0,
        "projected_breach": projected_heat_pct > 2.0,
        "sector_concentration_warnings": conc_warnings,
        "high_corr_pairs": high_corr_pairs,
    }

    # Advisory Exposure Dial (V5.3: adds Dual Breadth confirm + Momentum Share zone)
    score = safe_float((breadth_out or {}).get("score"), 50.0)
    above_ma50 = bool((spy_m or {}).get("above_ma50", True))
    above_ema21 = bool((spy_m or {}).get("above_ema21", True))
    dual_obj = (breadth_out or {}).get("dual") or {}
    c_status = str((dual_obj.get("confirm") or {}).get("status") or "ALIGNED")
    mom_share = (dual_obj.get("B") or {}).get("mom_share")
    if score < 30 or (not above_ma50 and score < 40):
        dial_idx = 0
    elif score < 50:
        dial_idx = 1
    elif score < 70 or not above_ema21:
        dial_idx = 2
    else:
        dial_idx = 3

    confirm_brake = False
    if c_status in ("DIVERGE_HOLLOW_RALLY", "DIVERGE_HIDDEN_SELLING") and dial_idx > 0:
        dial_idx -= 1
        confirm_brake = True

    mom_zone = "N/A"
    if mom_share is not None:
        ms_v = safe_float(mom_share, 0.0)
        mom_zone = "WASHOUT_WATCH" if ms_v <= 6.3 else ("BELOW_MEDIAN" if ms_v < 15.4 else ("HEALTHY" if ms_v < 31.1 else "OVERHEATED"))

    leader_lists = (screener_data or {}).get("leader_lists") or ((screener_data or {}).get("market_regime") or {}).get("leader_lists") or paper_data.get("leader_lists") or {}

    equity_brake = False
    loss_streak = 0
    for t in reversed(closed_trades):
        if safe_float(t.get("realized_r"), 0.0) < 0:
            loss_streak += 1
        else:
            break
    brake_reason = ""
    if len(closed_trades) >= 4:
        r_vals = [safe_float(t.get("realized_r"), 0.0) for t in closed_trades[-10:]]
        stop_cnt = sum(1 for t in closed_trades[-10:] if "STOP" in str(t.get("exit_reason") or "").upper() or safe_float(t.get("realized_r"), 0.0) < 0)
        if loss_streak >= 4:
            equity_brake = True
            brake_reason = f"連輸 {loss_streak} 單觸發資金曲線減半剎車 (0.5x)"
        elif len(r_vals) >= 10:
            wr10 = sum(1 for x in r_vals if x > 0) / len(r_vals)
            if stop_cnt / len(r_vals) > 0.70 or wr10 < 0.30:
                equity_brake = True
                brake_reason = f"近 10 單勝率 {wr10*100:.0f}% (止損 {stop_cnt}/10)，降一級"
    if equity_brake and dial_idx > 0:
        dial_idx -= 1
    leader_brake = bool(leader_lists.get("contracting"))
    if leader_brake and dial_idx > 0:
        dial_idx -= 1
    if leader_brake:
        brake_reason = (brake_reason + "；" if brake_reason else "") + f"領頭股名單 5D 收縮 {leader_lists.get('delta_5d_pct', '')}% 降一級"
    if confirm_brake:
        brake_reason = (brake_reason + "；" if brake_reason else "") + f"Dual Breadth 背離 ({c_status}) 降一級"

    dial_table = [(0, 0.0, 0), (25, 0.25, 40), (50, 0.35, 70), (100, 0.50, 100)]
    dial_pct, risk_pct, max_gross = dial_table[dial_idx]
    exposure_dial = {
        "mode": "ADVISORY",
        "dial_pct": dial_pct,
        "risk_per_trade_pct": risk_pct,
        "max_gross_pct": max_gross,
        "regime_score": round(score, 1),
        "spy_above_ema21": above_ema21,
        "spy_above_ma50": above_ma50,
        "equity_brake": equity_brake,
        "leader_brake": leader_brake,
        "loss_streak": loss_streak,
        "recommended_risk_mult": 0.5 if loss_streak >= 4 else 1.0,
        "confirm_brake": confirm_brake,
        "confirm_status": c_status,
        "mom_share": mom_share,
        "mom_share_zone": mom_zone,
        "brake_reason": brake_reason,
    }

    # Setup Scorecard v2
    tracks = {}
    for t in trades:
        tag = str(t.get("setup_tag") or "Unknown").strip()
        b = tracks.setdefault(tag, {"setup_tag": tag, "trades": 0, "closed": 0, "wins": 0, "r_list": [], "mfe_list": [], "mae_list": [], "control_count": 0, "control_rets": []})
        b["trades"] += 1
        if str(t.get("status") or "").startswith("CLOSED"):
            b["closed"] += 1
            rr = safe_float(t.get("realized_r"), 0.0)
            b["r_list"].append(rr)
            if rr > 0:
                b["wins"] += 1
        mfe, mae = safe_float(t.get("mfe_r"), 0.0), safe_float(t.get("mae_r"), 0.0)
        if mfe != 0:
            b["mfe_list"].append(mfe)
        if mae != 0:
            b["mae_list"].append(mae)
    for c in control:
        tag = str(c.get("setup_tag") or "Unclassified_Control").strip()
        b = tracks.setdefault(tag, {"setup_tag": tag, "trades": 0, "closed": 0, "wins": 0, "r_list": [], "mfe_list": [], "mae_list": [], "control_count": 0, "control_rets": []})
        b["control_count"] += 1
        if c.get("ret_pct") is not None:
            b["control_rets"].append(safe_float(c.get("ret_pct"), 0.0))

    scorecard_v2 = []
    for tag, b in sorted(tracks.items()):
        cl = b["closed"]
        scorecard_v2.append({
            "setup_tag": tag,
            "trades": b["trades"],
            "closed": cl,
            "win_rate": round(b["wins"] / cl * 100.0, 1) if cl > 0 else None,
            "avg_r": round(sum(b["r_list"]) / cl, 2) if cl > 0 else None,
            "avg_mfe_r": round(sum(b["mfe_list"]) / len(b["mfe_list"]), 2) if b["mfe_list"] else None,
            "avg_mae_r": round(sum(b["mae_list"]) / len(b["mae_list"]), 2) if b["mae_list"] else None,
            "sample_ok": cl >= 20,
            "control_count": b["control_count"],
            "control_avg_ret_pct": round(sum(b["control_rets"]) / len(b["control_rets"]), 2) if b["control_rets"] else None,
        })

    paper_data["action_list"] = action_list
    paper_data["portfolio_heat"] = portfolio_heat
    paper_data["exposure_dial"] = exposure_dial
    paper_data["setup_scorecard_v2"] = scorecard_v2
    paper_data["upcoming_macro"] = upcoming_macro
    paper_data["leader_lists"] = leader_lists
    # V5.9: Preserve upstream decision_funnel_v59 & track_allocator_v59 from AI_Context / sibling repo
    if not paper_data.get("decision_funnel_v59") or not paper_data.get("track_allocator_v59"):
        ai_ctx = None
        if SCREENER_REPO and SCREENER_TOKEN:
            try:
                ai_ctx = fetch_github_repo_json(SCREENER_REPO, "data/ledger/ai_context_latest.json", SCREENER_TOKEN)
            except Exception:
                ai_ctx = None
        if not ai_ctx:
            sib_ai = "/home/antigravity/logg1314/qm-screener-auto/data/ledger/ai_context_latest.json"
            if os.path.exists(sib_ai):
                try:
                    with open(sib_ai, "r", encoding="utf-8") as _f:
                        ai_ctx = json.load(_f)
                except Exception:
                    ai_ctx = None
        if isinstance(ai_ctx, dict):
            if not paper_data.get("decision_funnel_v59") and ai_ctx.get("decision_funnel_v59"):
                paper_data["decision_funnel_v59"] = ai_ctx["decision_funnel_v59"]
            if not paper_data.get("track_allocator_v59") and ai_ctx.get("track_allocator_v59"):
                paper_data["track_allocator_v59"] = ai_ctx["track_allocator_v59"]
            if isinstance(ai_ctx.get("portfolio_heat"), dict) and ai_ctx["portfolio_heat"].get("gap_stress_1_5x_adr"):
                paper_data["portfolio_heat"]["single_theme_cap_pct"] = ai_ctx["portfolio_heat"].get("single_theme_cap_pct", 0.80)
                paper_data["portfolio_heat"]["theme_heat_pct_map"] = ai_ctx["portfolio_heat"].get("theme_heat_pct_map", {})
                paper_data["portfolio_heat"]["theme_breaches"] = ai_ctx["portfolio_heat"].get("theme_breaches", [])
                paper_data["portfolio_heat"]["gap_stress_1_5x_adr"] = ai_ctx["portfolio_heat"]["gap_stress_1_5x_adr"]
    if not paper_data.get("shadow_exit_comparison") and SCREENER_REPO and SCREENER_TOKEN:
        try:
            paper_data["shadow_exit_comparison"] = fetch_github_repo_json(SCREENER_REPO, "data/ledger/shadow_exits_latest.json", SCREENER_TOKEN) or {}
        except Exception:
            paper_data["shadow_exit_comparison"] = {}
    else:
        paper_data["shadow_exit_comparison"] = paper_data.get("shadow_exit_comparison") or {}

    # V6.5 #2: Attach Lockout Shadow Book (top-3/day defensive/locked signals from paper_ledger.csv)
    _ai_lsb = ai_ctx.get("lockout_shadow_book") if isinstance(locals().get("ai_ctx"), dict) else None
    if isinstance(_ai_lsb, dict) and _ai_lsb.get("total_shadow_orders", 0) > 0:
        paper_data["lockout_shadow_book"] = _ai_lsb
    else:
        paper_data["lockout_shadow_book"] = build_lockout_shadow_book(paper_data, trade_date)

    # V6.5 #1: Attach Exit-Rule Lab 70/30 OOS summary into single paper_trade.json payload
    _exit_lab_path = os.path.join(DATA_DIR, "exit_lab_summary.json")
    _exit_lab = load_json_safe(_exit_lab_path, {})
    if isinstance(_exit_lab, dict) and _exit_lab.get("results"):
        paper_data["exit_lab_summary"] = _exit_lab

    return paper_data


def build_lockout_shadow_book(paper_data, latest_date):
    """Parse data/paper_ledger.csv from screener repo (or local sibling) for $0 defensive/locked shadow tracking."""
    import io, csv as _csv
    funnel_l1 = ((paper_data or {}).get("decision_funnel_v59") or {}).get("layer1_gate08") or {}
    verdict = str(funnel_l1.get("verdict") or "OPEN").upper()
    cap_pct = safe_float(funnel_l1.get("cap_risk_pct"), 0.0)
    is_locked = bool(verdict == "HARD_LOCK" or cap_pct <= 0.0)
    empty = {
        "is_locked_now": is_locked,
        "gate_verdict": verdict,
        "as_of_date": latest_date,
        "total_shadow_orders": 0,
        "triggered_count": 0,
        "closed_count": 0,
        "open_count": 0,
        "no_fill_count": 0,
        "win_rate_pct": None,
        "avg_r": None,
        "cum_shadow_r": 0.0,
        "saved_loss_r": 0.0,
        "recent5_avg_r": None,
        "recent5_win_pct": None,
        "thaw_watch": False,
        "verdict_zh": "暫無防守／鎖倉期影子單記錄。",
        "today_orders": [],
        "recent_triggered": [],
    }
    raw_csv = _fetch_screener_raw_text("data/paper_ledger.csv")
    if not raw_csv:
        return empty
    rows = list(_csv.DictReader(io.StringIO(raw_csv)))
    if not rows:
        return empty

    def _row_sort_key(r):
        return (1 if str(r.get("Tier") or "").upper() == "S" else 0, safe_float(r.get("Score"), 0.0))

    by_date_def = {}
    by_date_all = {}
    for r in rows:
        sd = str(r.get("Signal_Date") or "")[:10]
        if not sd:
            continue
        by_date_all.setdefault(sd, []).append(r)
        reg_u = str(r.get("Market_Regime") or "").upper()
        if (cap_pct <= 0.0) or any(k in reg_u for k in ("DEFENSIVE", "BEAR", "LOCK", "CAUTION")):
            by_date_def.setdefault(sd, []).append(r)

    if not by_date_def:
        return empty

    top3 = []
    for sd in sorted(by_date_def.keys()):
        day_sorted = sorted(by_date_def[sd], key=_row_sort_key, reverse=True)[:3]
        top3.extend(day_sorted)

    closed_r = []
    trig_rows = []
    open_cnt = 0
    no_fill_cnt = 0
    for r in top3:
        st_u = str(r.get("Status") or "").upper()
        is_tr = str(r.get("Triggered") or "").strip().lower() in ("true", "1", "yes")
        if is_tr:
            trig_rows.append(r)
        if st_u == "CLOSED":
            rm = r.get("R_Multiple")
            if rm is not None and str(rm).strip() != "":
                closed_r.append(safe_float(rm, 0.0))
        elif st_u == "OPEN":
            open_cnt += 1
        elif st_u == "NO_FILL":
            no_fill_cnt += 1

    cl_n = len(closed_r)
    cum_r = round(sum(closed_r), 2) if cl_n else 0.0
    avg_r = round(cum_r / cl_n, 2) if cl_n else None
    wr = round(sum(1 for x in closed_r if x > 0) / cl_n * 100.0, 1) if cl_n else None
    saved_r = round(max(0.0, -cum_r), 2)
    rec5 = closed_r[-5:]
    rec5_avg = round(sum(rec5) / len(rec5), 2) if rec5 else None
    rec5_wr = round(sum(1 for x in rec5 if x > 0) / len(rec5) * 100.0, 1) if rec5 else None
    thaw_watch = bool(len(rec5) >= 5 and rec5_avg is not None and rec5_avg >= 0.35 and rec5_wr is not None and rec5_wr >= 60.0)

    if cum_r < 0:
        verdict_zh = f"🛡️ 鎖倉功勞驗證：防守／鎖倉期影子單累計 {cum_r:+.2f}R（勝率 {wr}%，已平 {cl_n} 單），成功幫真倉避開 {saved_r:.2f}R 虧損。"
    elif cl_n > 0:
        verdict_zh = f"🌱 影子單累計轉正（{cum_r:+.2f}R · 勝率 {wr}%，已平 {cl_n} 單），留意大市寬度解鎖訊號。"
    else:
        verdict_zh = "👻 影子觀察簿已啟動，等待首批防守期影子單結算。"

    dates_all = sorted(by_date_all.keys())
    latest_sig_dt = latest_date if latest_date in by_date_all else (dates_all[-1] if dates_all else latest_date)
    today_sorted = sorted(by_date_all.get(latest_sig_dt, []), key=_row_sort_key, reverse=True)[:5]
    today_orders = [
        {
            "signal_date": str(r.get("Signal_Date") or "")[:10],
            "ticker": str(r.get("Ticker") or "").upper(),
            "track": str(r.get("Primary_Track") or ""),
            "tier": str(r.get("Tier") or ""),
            "score": int(safe_float(r.get("Score"), 0)),
            "order_type": str(r.get("Entry_Order_Type") or "BUY_STOP"),
            "trigger_price": round(safe_float(r.get("Buy_Stop_Price"), 0.0), 2),
            "zone_low": round(safe_float(r.get("Zone_Low"), 0.0), 2) if str(r.get("Zone_Low") or "").strip() != "" else None,
            "zone_high": round(safe_float(r.get("Zone_High"), 0.0), 2) if str(r.get("Zone_High") or "").strip() != "" else None,
            "hard_stop": round(safe_float(r.get("Hard_Stop_Price"), 0.0), 2),
            "status": str(r.get("Status") or "OPEN"),
        }
        for r in today_sorted
    ]

    trig_sorted = sorted(trig_rows, key=lambda r: (str(r.get("Signal_Date") or ""), safe_float(r.get("Score"), 0.0)), reverse=True)[:12]
    recent_triggered = [
        {
            "signal_date": str(r.get("Signal_Date") or "")[:10],
            "ticker": str(r.get("Ticker") or "").upper(),
            "track": str(r.get("Primary_Track") or ""),
            "tier": str(r.get("Tier") or ""),
            "status": str(r.get("Status") or ""),
            "entry_price": round(safe_float(r.get("Entry_Price"), safe_float(r.get("Buy_Stop_Price"), 0.0)), 2),
            "hard_stop": round(safe_float(r.get("Hard_Stop_Price"), 0.0), 2),
            "r_multiple": round(safe_float(r.get("R_Multiple"), 0.0), 2) if str(r.get("R_Multiple") or "").strip() != "" else None,
            "mfe_r": round(safe_float(r.get("MFE_R"), 0.0), 2) if str(r.get("MFE_R") or "").strip() != "" else None,
            "exit_reason": str(r.get("Exit_Reason") or ""),
        }
        for r in trig_sorted
    ]

    return {
        "is_locked_now": is_locked,
        "gate_verdict": verdict,
        "as_of_date": latest_sig_dt,
        "total_shadow_orders": len(top3),
        "triggered_count": len(trig_rows),
        "closed_count": cl_n,
        "open_count": open_cnt,
        "no_fill_count": no_fill_cnt,
        "win_rate_pct": wr,
        "avg_r": avg_r,
        "cum_shadow_r": cum_r,
        "saved_loss_r": saved_r,
        "recent5_avg_r": rec5_avg,
        "recent5_win_pct": rec5_wr,
        "thaw_watch": thaw_watch,
        "verdict_zh": verdict_zh,
        "today_orders": today_orders,
        "recent_triggered": recent_triggered,
    }


def _fetch_screener_raw_text(rel_path):
    """Fetch raw text file from SCREENER_REPO via GitHub API, fallback to local sibling checkout."""
    if SCREENER_REPO and SCREENER_TOKEN:
        try:
            url = f"https://api.github.com/repos/{SCREENER_REPO}/contents/{rel_path}"
            req = urllib.request.Request(
                url,
                headers={
                    "Authorization": f"Bearer {SCREENER_TOKEN}",
                    "Accept": "application/vnd.github.raw",
                    "User-Agent": "us-momentum-daily-v59",
                },
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                if resp.status == 200:
                    return resp.read().decode("utf-8", errors="ignore")
        except Exception:
            pass
    sib_p = os.path.join("/home/antigravity/logg1314/qm-screener-auto", rel_path)
    if os.path.exists(sib_p):
        try:
            with open(sib_p, "r", encoding="utf-8", errors="ignore") as f:
                return f.read()
        except Exception:
            pass
    return None


def export_gates_history_2y(breadth_history_fallback=None):
    """Export compact trailing 504D GATE-08 history for B5 Blind Replay Trainer & 20D Scrubber."""
    out_path = os.path.join(DATA_DIR, "gates_history_2y.json")
    rows = []
    txt = _fetch_screener_raw_text("data/gates_history.csv")
    if txt:
        import csv, io
        rd = csv.DictReader(io.StringIO(txt))
        for r in rd:
            d = str(r.get("date") or "")[:10]
            if not d:
                continue
            g1 = safe_float(r.get("g1_net_pct"), None)
            g2 = safe_float(r.get("g2_spread_pct"), None)
            u4 = int(safe_float(r.get("up4"), 0)) if r.get("up4") not in (None, "") else None
            d4 = int(safe_float(r.get("dn4"), 0)) if r.get("dn4") not in (None, "") else None
            rows.append([d, round(g1, 2) if g1 is not None else None, round(g2, 2) if g2 is not None else None, u4, d4])
    if not rows and breadth_history_fallback:
        for h in breadth_history_fallback:
            d = str(h.get("full_date") or h.get("date") or "")[:10]
            if not d:
                continue
            nn = safe_float(h.get("b_nhnl"), safe_float(h.get("nhnl"), 0.0))
            rows.append([d, round(nn / 2600.0 * 100.0, 2), None, h.get("up4"), h.get("dn4")])
    rows = rows[-504:]
    payload = {"version": "5.9", "count": len(rows), "cols": ["date", "g1_net_pct", "g2_spread_pct", "up4", "dn4"], "rows": rows}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    return len(rows)


def _fetch_industry_history():
    txt = _fetch_screener_raw_text("data/industry_history.json")
    if not txt:
        return None
    try:
        j = json.loads(txt)
        return j if isinstance(j, dict) else None
    except Exception:
        return None


def _normalize_industry_history(hist):
    """Normalize industry_history.json (real {'dates': [...]} OR legacy {date: {ind: ...}}) into sorted [(date, {ind: row})]."""
    if not isinstance(hist, dict) or not hist:
        return []
    out = []
    if isinstance(hist.get("dates"), list):
        for snap in hist["dates"]:
            if not isinstance(snap, dict):
                continue
            d = str(snap.get("date") or "")[:10]
            inds = snap.get("industries")
            if not d or not isinstance(inds, list):
                continue
            by_ind = {}
            for row in inds:
                if isinstance(row, dict) and row.get("industry"):
                    by_ind[str(row["industry"])] = row
            if by_ind:
                out.append((d, by_ind))
    else:
        for k, v in hist.items():
            d = str(k)[:10]
            if len(d) == 10 and isinstance(v, dict):
                out.append((d, v))
    out.sort(key=lambda x: x[0])
    return out


def enrich_industry_quad_trail(industry_momentum_out, hist_override=None):
    """Attach up to 5-point quad_trail [[lift, delta_lift], ...] per industry from industry_history.json."""
    if not isinstance(industry_momentum_out, dict) or not industry_momentum_out.get("industries"):
        return industry_momentum_out
    hist = hist_override if hist_override is not None else _fetch_industry_history()
    norm = _normalize_industry_history(hist)
    if len(norm) < 2:
        return industry_momentum_out

    n = len(norm)
    if n <= 5:
        idxs = list(range(n))
    else:
        # 5 evenly-spaced indices including earliest & latest
        idxs = sorted(set(int(round(i * (n - 1) / 4.0)) for i in range(5)))
    trail_dates = [norm[ix][0] for ix in idxs]

    filled = 0
    for row in industry_momentum_out["industries"]:
        existing_qt = row.get("quad_trail")
        if isinstance(existing_qt, list) and len(existing_qt) >= 3:
            continue
        ind_nm = row.get("industry")
        trail = []
        for ix in idxs:
            ent = norm[ix][1].get(ind_nm)
            if isinstance(ent, dict) and ent.get("lift") is not None:
                dl = ent.get("delta_lift")
                trail.append([
                    round(safe_float(ent.get("lift"), 0.0), 2),
                    round(safe_float(dl, 0.0) if dl is not None else 0.0, 2),
                ])
        if len(trail) >= 2:
            row["quad_trail"] = trail
            filled += 1
    if filled > 0 or not industry_momentum_out.get("quad_trail_dates"):
        industry_momentum_out["quad_trail_dates"] = trail_dates
    return industry_momentum_out


def _load_candle_close_map(sym, cache_dict):
    su = str(sym or "").upper()
    if not su:
        return None
    if su in cache_dict:
        return cache_dict[su]
    p = os.path.join(CANDLES_DIR, f"{su}.json")
    if not os.path.exists(p):
        cache_dict[su] = None
        return None
    try:
        j = load_json_safe(p, {})
        bars = j.get("1D") or []
        dates = []
        closes = {}
        for b in bars:
            dt = str(b.get("time") or "")[:10]
            cl = safe_float(b.get("close"), None)
            if dt and cl is not None and cl > 0:
                dates.append(dt)
                closes[dt] = cl
        val = (sorted(set(dates)), closes) if dates else None
        cache_dict[su] = val
        return val
    except Exception:
        cache_dict[su] = None
        return None


def enrich_theme_atlas_etf(theme_atlas_out, sectors_out):
    """Fill missing etf_ret21 on Theme Atlas entries using sectors_out or cached data/candles/{ETF}.json."""
    if not isinstance(theme_atlas_out, dict) or not theme_atlas_out.get("themes"):
        return theme_atlas_out
    sec_ret = {}
    for s in (sectors_out or []):
        tk = str(s.get("ticker") or "").upper()
        if tk and s.get("chg20d") is not None:
            sec_ret[tk] = round(safe_float(s.get("chg20d"), 0.0), 1)
    c_cache = {}
    for th in theme_atlas_out["themes"]:
        if th.get("etf_ret21") is not None:
            continue
        etf = str(th.get("etf") or "").upper()
        if not etf:
            continue
        if etf in sec_ret:
            th["etf_ret21"] = sec_ret[etf]
            continue
        cm = _load_candle_close_map(etf, c_cache)
        if cm and len(cm[0]) >= 22:
            ds, mp = cm
            c0, c1 = mp.get(ds[-22]), mp.get(ds[-1])
            if c0 and c0 > 0 and c1 is not None:
                th["etf_ret21"] = round((c1 / c0 - 1.0) * 100.0, 1)
    return theme_atlas_out


def update_signal_ledger(
    trade_date,
    spy_close,
    gate_verdict,
    breadth_score,
    industry_momentum_out,
    theme_atlas_out,
    themes_emergent_out,
    sectors_out,
    reports_by_date,
    hist_override=None,
    ledger_path=None,
):
    """Maintain rolling 365D data/signal_ledger.json and auto-score T+5 / T+20 alpha vs SPY."""
    out_path = ledger_path or SIGNAL_LEDGER_FILE
    ledger = load_json_safe(out_path, {"version": "6.0", "days": {}, "scorecard": {}})
    if not isinstance(ledger, dict):
        ledger = {"version": "6.0", "days": {}, "scorecard": {}}
    days = dict(ledger.get("days") or {})

    # Bootstrap historical days from reports_by_date & industry_history.json when starting fresh
    if len(days) < 5:
        for d_key, rep in sorted((reports_by_date or {}).items()):
            dk = str(d_key)[:10]
            if not dk or dk in days or not isinstance(rep, dict):
                continue
            sp_c = None
            for idx_r in (rep.get("indices") or []):
                if str(idx_r.get("ticker") or "").upper() == "SPY":
                    sp_c = round(safe_float(idx_r.get("close"), 0.0), 2)
                    break
            gv = str((rep.get("trading_system_gates") or {}).get("verdict_v24") or (rep.get("trading_system_gates") or {}).get("verdict") or "")
            bs = round(safe_float((rep.get("breadth") or {}).get("score"), 0.0), 1)
            sec_rrg = {}
            for s in (rep.get("sectors") or []):
                tk = str(s.get("ticker") or "").upper()
                if tk:
                    sec_rrg[tk] = [
                        round(safe_float(s.get("rs_ratio"), 100.0), 2),
                        round(safe_float(s.get("rs_momentum"), 100.0), 2),
                        round(safe_float(s.get("rel20"), 0.0), 2),
                    ]
            days[dk] = {
                "spy_close": sp_c,
                "gate_verdict": gv,
                "breadth_score": bs,
                "leaders_ind": [],
                "early_ind": [],
                "top_themes": [],
                "sectors_rrg": sec_rrg,
            }
        hist = hist_override if hist_override is not None else _fetch_industry_history()
        for dk, by_ind in _normalize_industry_history(hist):
            ent = days.setdefault(dk, {
                "spy_close": None, "gate_verdict": "", "breadth_score": None,
                "leaders_ind": [], "early_ind": [], "top_themes": [], "sectors_rrg": {},
            })
            if not ent.get("leaders_ind"):
                leaders = []
                earlies = []
                for nm, r in by_ind.items():
                    z_v = safe_float(r.get("z"), 0.0)
                    l_v = safe_float(r.get("lift"), 0.0)
                    dl_v = safe_float(r.get("delta_lift"), 0.0)
                    p_v = safe_float(r.get("pace"), 0.0)
                    if z_v > 1.96 and dl_v >= 0:
                        leaders.append({"name": nm, "lift": round(l_v, 2), "delta_lift": round(dl_v, 2), "med21": None, "top": []})
                    elif l_v < 1.0 and dl_v > 0 and p_v > 0:
                        earlies.append({"name": nm, "lift": round(l_v, 2), "delta_lift": round(dl_v, 2), "med21": None, "top": []})
                ent["leaders_ind"] = sorted(leaders, key=lambda x: x["lift"], reverse=True)[:8]
                ent["early_ind"] = sorted(earlies, key=lambda x: x["delta_lift"], reverse=True)[:6]

    # Upsert today's snapshot
    inds = (industry_momentum_out or {}).get("industries") or []
    leaders_today = [
        {
            "name": r.get("industry"),
            "lift": round(safe_float(r.get("lift"), 0.0), 2),
            "delta_lift": round(safe_float(r.get("delta_lift"), 0.0), 2),
            "med21": round(safe_float(r.get("med21"), 0.0), 1) if r.get("med21") is not None else None,
            "top": list(r.get("top_tickers") or [])[:5],
        }
        for r in inds if r.get("quadrant") == "LEADER"
    ][:8]
    early_today = [
        {
            "name": r.get("industry"),
            "lift": round(safe_float(r.get("lift"), 0.0), 2),
            "delta_lift": round(safe_float(r.get("delta_lift"), 0.0), 2),
            "med21": round(safe_float(r.get("med21"), 0.0), 1) if r.get("med21") is not None else None,
            "top": list(r.get("top_tickers") or [])[:5],
        }
        for r in inds if r.get("quadrant") in ("EARLY_TURN", "EARLY_TURN_WATCH")
    ][:6]
    ta_themes = (theme_atlas_out or {}).get("themes") or []
    if ta_themes:
        top_themes_today = [
            {
                "id": t.get("id"),
                "name_zh": t.get("name_zh"),
                "rel21": t.get("rel21"),
                "rs_rank": t.get("rs_rank"),
                "lifecycle": t.get("lifecycle"),
                "top": list(t.get("top_tickers") or [])[:5],
            }
            for t in ta_themes[:8]
        ]
    else:
        top_themes_today = [
            {
                "id": str(c.get("name") or ""),
                "name_zh": str(c.get("name") or ""),
                "rel21": c.get("med_ret21"),
                "rs_rank": c.get("med_rs"),
                "lifecycle": "EMERGING",
                "top": list(c.get("top_tickers") or [])[:5],
            }
            for c in (themes_emergent_out or [])[:5]
        ]
    sec_rrg_today = {}
    for s in (sectors_out or []):
        tk = str(s.get("ticker") or "").upper()
        if tk:
            sec_rrg_today[tk] = [
                round(safe_float(s.get("rs_ratio"), 100.0), 2),
                round(safe_float(s.get("rs_momentum"), 100.0), 2),
                round(safe_float(s.get("rel20"), 0.0), 2),
            ]
    if trade_date:
        days[str(trade_date)[:10]] = {
            "spy_close": round(safe_float(spy_close, 0.0), 2) if spy_close is not None else None,
            "gate_verdict": str(gate_verdict or ""),
            "breadth_score": round(safe_float(breadth_score, 0.0), 1) if breadth_score is not None else None,
            "leaders_ind": leaders_today,
            "early_ind": early_today,
            "top_themes": top_themes_today,
            "sectors_rrg": sec_rrg_today,
        }

    # Trim to last 365 trading days
    sorted_d = sorted(days.keys())[-365:]
    days = {d: days[d] for d in sorted_d}

    # Auto-score T+5 / T+20 forward equal-weight alpha vs SPY using cached candles
    c_cache = {}
    spy_cm = _load_candle_close_map("SPY", c_cache)
    spy_dates = spy_cm[0] if spy_cm else []
    spy_map = spy_cm[1] if spy_cm else {}
    spy_idx = {d: i for i, d in enumerate(spy_dates)}

    def _fwd_alpha(sym_list, d0, horizon):
        i0 = spy_idx.get(d0)
        if i0 is None or i0 + horizon >= len(spy_dates):
            return None
        d1 = spy_dates[i0 + horizon]
        sc0, sc1 = spy_map.get(d0), spy_map.get(d1)
        if not sc0 or not sc1 or sc0 <= 0:
            return None
        spy_r = (sc1 / sc0 - 1.0) * 100.0
        rets = []
        for tk in sym_list:
            cm = _load_candle_close_map(tk, c_cache)
            if not cm:
                continue
            p0, p1 = cm[1].get(d0), cm[1].get(d1)
            if p0 and p1 and p0 > 0:
                rets.append((p1 / p0 - 1.0) * 100.0)
        if not rets:
            return None
        return (sum(rets) / len(rets)) - spy_r

    buckets = {
        "leaders_ind": {"5d": [], "20d": []},
        "early_ind": {"5d": [], "20d": []},
        "top_themes": {"5d": [], "20d": []},
    }
    for dk in sorted_d:
        ent = days[dk]
        for bkey in ("leaders_ind", "early_ind", "top_themes"):
            for item in (ent.get(bkey) or []):
                tks = item.get("top") or []
                if not tks:
                    continue
                for h_days, h_lbl in ((5, "5d"), (20, "20d")):
                    al = _fwd_alpha(tks, dk, h_days)
                    if al is not None:
                        buckets[bkey][h_lbl].append(al)

    scorecard = {}
    for bkey, vals in buckets.items():
        v5, v20 = vals["5d"], vals["20d"]
        scorecard[bkey] = {
            "n_5d": len(v5),
            "avg_alpha_5d": round(sum(v5) / len(v5), 2) if v5 else None,
            "hit_5d_pct": round(sum(1 for x in v5 if x > 0) / len(v5) * 100.0, 1) if v5 else None,
            "n_20d": len(v20),
            "avg_alpha_20d": round(sum(v20) / len(v20), 2) if v20 else None,
            "hit_20d_pct": round(sum(1 for x in v20 if x > 0) / len(v20) * 100.0, 1) if v20 else None,
        }

    ledger_out = {
        "version": "6.0",
        "updated_at": trade_date,
        "days_count": len(days),
        "days": days,
        "scorecard": scorecard,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(ledger_out, f, ensure_ascii=False, separators=(",", ":"))
    return ledger_out


def compute_gate3_breakout_ft_from_candles(
    candles_dir=CANDLES_DIR,
    trade_date=None,
    min_samples=12,
    lock_thr=0.60,
    lock_streak_req=2,
    unlock_thr=0.45,
):
    """
    Pure-Python Option A (V2.7_OPTION_A) causal Breakout Follow-Through Rate engine
    computed directly from data/candles/*.json (matches backtest_gate3_alternatives.py).
    Used when screener.json has not yet emitted gate3_breakout_ft (SSOT fallback).
    """
    def _empty():
        return {
            "engine": "OPTION_A_V27",
            "source": "candles_universe_3_18d",
            "window_days": "3..18",
            "min_samples": int(min_samples),
            "lock_threshold_pct": round(lock_thr * 100.0, 1),
            "lock_streak_days": int(lock_streak_req),
            "unlock_threshold_pct": round(unlock_thr * 100.0, 1),
            "sample_size": 0,
            "failed_count": 0,
            "fail_rate_pct": None,
            "follow_through_pct": None,
            "fail_streak": 0,
            "hysteresis_locked": False,
            "closed": False,
            "state": "STANDBY",
            "prev_closed": False,
            "prev_fail_rate_pct": None,
            "history_20d": [],
            "recent_signals": [],
        }

    if not candles_dir or not os.path.isdir(candles_dir):
        return _empty()

    spy_path = os.path.join(candles_dir, "SPY.json")
    if not os.path.exists(spy_path):
        return _empty()
    try:
        spy_bars = (json.load(open(spy_path, "r", encoding="utf-8")) or {}).get("1D") or []
    except Exception:
        return _empty()
    if trade_date:
        td_s = str(trade_date)[:10]
        spy_bars = [b for b in spy_bars if str(b.get("time") or "")[:10] <= td_s]
    spy_bars = spy_bars[-310:]
    all_dates = []
    seen_d = set()
    for b in spy_bars:
        ds = str(b.get("time") or "")[:10]
        if ds and ds not in seen_d:
            seen_d.add(ds)
            all_dates.append(ds)
    all_dates.sort()
    n_dates = len(all_dates)
    if n_dates < 230:
        return _empty()
    d2i = {d: idx for idx, d in enumerate(all_dates)}

    skip_syms = {
        "SPY", "QQQ", "IWM", "DIA", "RSP", "VOO", "MAGS", "TLT", "HYG", "SMH", "SOXX", "IGV",
        "XLK", "XLC", "XLY", "XLI", "XLF", "XLV", "XLE", "XLB", "XLRE", "XLU", "XLP",
        "UVXY", "VXX", "SQQQ", "TQQQ", "SH", "PSQ", "GLD", "SLV", "USO", "UNG", "UUP",
        "6A", "6B", "6C", "6E", "6J", "6M", "6N", "6S", "CL", "DXY", "ES", "GC", "HG",
        "HO", "KC", "MBT", "NG", "NQ", "PA", "PL", "RB", "RTY", "SB", "SI", "YM",
        "ZB", "ZC", "ZF", "ZN", "ZS", "ZT", "ZW",
    }

    start_pool_idx = max(205, n_dates - 65)
    replay_start_idx = max(start_pool_idx + 4, n_dates - 30)
    k21 = 2.0 / 22.0
    k50 = 2.0 / 51.0

    # Align per-symbol OHLCV arrays over all_dates (only keep liquid stocks with >=215 valid bars)
    per_sym = {}
    r63_by_day = [[] for _ in range(n_dates)]
    for fn in sorted(os.listdir(candles_dir)):
        if not fn.endswith(".json"):
            continue
        sym = fn[:-5].upper()
        if sym in skip_syms or (len(sym) >= 2 and sym[0].isdigit()):
            continue
        fpath = os.path.join(candles_dir, fn)
        try:
            bars = (json.load(open(fpath, "r", encoding="utf-8")) or {}).get("1D") or []
        except Exception:
            continue
        if len(bars) < 215:
            continue
        o_arr = [None] * n_dates
        h_arr = [None] * n_dates
        l_arr = [None] * n_dates
        c_arr = [None] * n_dates
        v_arr = [None] * n_dates
        valid_cnt = 0
        for b in bars[-330:]:
            ds = str(b.get("time") or "")[:10]
            ti = d2i.get(ds)
            if ti is None:
                continue
            ov = b.get("open")
            hv = b.get("high")
            lv = b.get("low")
            cv = b.get("close")
            vv = b.get("volume")
            if ov is None or hv is None or lv is None or cv is None or vv is None:
                continue
            try:
                ov_f, hv_f, lv_f, cv_f, vv_f = float(ov), float(hv), float(lv), float(cv), float(vv)
            except Exception:
                continue
            if cv_f <= 0 or ov_f <= 0:
                continue
            o_arr[ti] = ov_f
            h_arr[ti] = hv_f
            l_arr[ti] = lv_f
            c_arr[ti] = cv_f
            v_arr[ti] = vv_f
            valid_cnt += 1
        if valid_cnt < 215:
            continue

        e21_arr = [None] * n_dates
        e50_arr = [None] * n_dates
        s200_arr = [None] * n_dates
        r63_arr = [None] * n_dates
        e21_v = None
        e50_v = None
        c_win200 = []
        c_win_all = []
        for ti in range(n_dates):
            cv = c_arr[ti]
            if cv is None:
                continue
            e21_v = cv if e21_v is None else (cv * k21 + e21_v * (1.0 - k21))
            e50_v = cv if e50_v is None else (cv * k50 + e50_v * (1.0 - k50))
            e21_arr[ti] = e21_v
            e50_arr[ti] = e50_v
            c_win200.append(cv)
            if len(c_win200) > 200:
                c_win200.pop(0)
            if len(c_win200) == 200:
                s200_arr[ti] = sum(c_win200) / 200.0
            c_win_all.append((ti, cv))
            # Match 63-bar shift on aligned index
            if ti >= 63 and c_arr[ti - 63] is not None and c_arr[ti - 63] > 0:
                rv = cv / c_arr[ti - 63] - 1.0
                r63_arr[ti] = rv
                if ti >= start_pool_idx:
                    r63_by_day[ti].append(rv)

        per_sym[sym] = (o_arr, h_arr, l_arr, c_arr, v_arr, e21_arr, e50_arr, s200_arr, r63_arr)

    if not per_sym:
        return _empty()

    rs_q75 = [None] * n_dates
    for ti in range(start_pool_idx, n_dates - 1):
        vals = sorted(r63_by_day[ti])
        if len(vals) >= 20:
            pos = int(0.75 * (len(vals) - 1))
            rs_q75[ti] = vals[pos]

    signals = []
    last_fire = {}
    for ti in range(start_pool_idx, n_dates - 1):
        thr = rs_q75[ti]
        if thr is None:
            continue
        day_cands = []
        for sym, arrs in per_sym.items():
            if ti - last_fire.get(sym, -999) < 5:
                continue
            o_arr, h_arr, l_arr, c_arr, v_arr, e21_arr, e50_arr, s200_arr, r63_arr = arrs
            ct, e21, e50, s200, r63 = c_arr[ti], e21_arr[ti], e50_arr[ti], s200_arr[ti], r63_arr[ti]
            if ct is None or e21 is None or e50 is None or s200 is None or r63 is None:
                continue
            if not (ct > e50 > s200 and ct >= 10.0 and r63 >= thr):
                continue

            dv_vals = [c_arr[j] * v_arr[j] for j in range(max(0, ti - 19), ti + 1) if c_arr[j] is not None and v_arr[j] is not None]
            if len(dv_vals) < 15 or (sum(dv_vals) / len(dv_vals)) < 15_000_000.0:
                continue

            vs_vals = [v_arr[j] for j in range(max(0, ti - 19), ti + 1) if v_arr[j] is not None]
            hi20_vals = [h_arr[j] for j in range(max(0, ti - 20), ti) if h_arr[j] is not None]
            vt = v_arr[ti]
            lt_m1, ht_m1, e21_m1 = l_arr[ti - 1], h_arr[ti - 1], e21_arr[ti - 1]

            brk = bool(len(hi20_vals) >= 15 and len(vs_vals) >= 15 and vt is not None and ct > max(hi20_vals) and vt >= 1.3 * (sum(vs_vals) / len(vs_vals)))
            reclaim = bool(lt_m1 is not None and e21_m1 is not None and ht_m1 is not None and lt_m1 <= e21_m1 * 1.015 and ct > e21 and ct > ht_m1)
            if not (brk or reclaim):
                continue

            entry_idx = ti + 1
            entry_px = o_arr[entry_idx]
            lo5_vals = [l_arr[j] for j in range(max(0, ti - 4), ti + 1) if l_arr[j] is not None]
            if entry_px is None or entry_px <= 0 or len(lo5_vals) < 5:
                continue
            stop_px = max(min(lo5_vals), entry_px * 0.92)
            risk = entry_px - stop_px
            if risk <= entry_px * 0.012 or risk >= entry_px * 0.10:
                continue

            last_fire[sym] = ti
            day_cands.append({
                "signal_date": all_dates[ti],
                "entry_idx": entry_idx,
                "ticker": sym,
                "setup": "BRK20" if brk else "RECLAIM21",
                "rs63": r63,
                "entry_px": entry_px,
                "stop_px": stop_px,
                "risk": risk,
            })

        day_cands.sort(key=lambda x: x["rs63"], reverse=True)
        for sc in day_cands[:5]:
            signals.append(sc)

    locked = False
    fail_streak = 0
    hist_all = []
    latest_n = 0
    latest_fails = 0
    latest_fr_pct = None
    latest_state = "STANDBY"
    latest_recent = []

    for ti in range(replay_start_idx, n_dates):
        d_str = all_dates[ti]
        matured = [s for s in signals if (ti - 18) <= s["entry_idx"] <= (ti - 3)]
        n_mat = len(matured)
        fails = 0
        day_recent = []

        for s in matured:
            _, _, l_arr, c_arr, _, _, _, _, _ = per_sym[s["ticker"]]
            eidx = s["entry_idx"]
            ep, sp, risk = s["entry_px"], s["stop_px"], s["risk"]
            hit_stop = False
            for k in range(eidx, ti + 1):
                lk = l_arr[k]
                if lk is not None and lk <= sp:
                    hit_stop = True
                    break
            ck = c_arr[ti]
            r_now = round((ck - ep) / risk, 2) if (ck is not None and risk > 0) else None
            is_failed = hit_stop or (r_now is not None and r_now < -0.5)
            reason = "STOP_HIT" if hit_stop else ("BELOW_HALF_R" if is_failed else "HOLDING_OK")
            if is_failed:
                fails += 1
            if ti == n_dates - 1:
                day_recent.append({
                    "date": s["signal_date"],
                    "ticker": s["ticker"],
                    "tier": "A",
                    "setup": s["setup"],
                    "age_d": int(ti - eidx),
                    "r_now": r_now,
                    "failed": bool(is_failed),
                    "reason": reason,
                })

        if n_mat >= min_samples:
            fr = fails / n_mat
            fr_pct = round(fr * 100.0, 1)
            if not locked:
                if fr >= lock_thr:
                    fail_streak += 1
                    if fail_streak >= lock_streak_req:
                        locked = True
                else:
                    fail_streak = 0
            else:
                if fr < unlock_thr:
                    locked = False
                    fail_streak = 0
            day_state = "RED_LOCK" if locked else ("AMBER_WARN" if fr >= lock_thr else "OPEN")
        else:
            fr_pct = None
            day_state = "RED_LOCK" if locked else "STANDBY"

        hist_all.append([d_str, fr_pct, bool(locked)])
        if ti == n_dates - 1:
            latest_n = int(n_mat)
            latest_fails = int(fails)
            latest_fr_pct = fr_pct
            latest_state = day_state
            day_recent.sort(key=lambda item: (item["date"], item["ticker"]), reverse=True)
            latest_recent = day_recent[:12]

    prev_closed = bool(hist_all[-2][2]) if len(hist_all) >= 2 else False
    prev_fr_pct = hist_all[-2][1] if len(hist_all) >= 2 else None
    hist_20d = [[h[0], h[1], h[2]] for h in hist_all[-20:] if h[1] is not None]
    ft_pct = round(100.0 - latest_fr_pct, 1) if latest_fr_pct is not None else None

    return {
        "engine": "OPTION_A_V27",
        "source": "candles_universe_3_18d",
        "window_days": "3..18",
        "min_samples": int(min_samples),
        "lock_threshold_pct": round(lock_thr * 100.0, 1),
        "lock_streak_days": int(lock_streak_req),
        "unlock_threshold_pct": round(unlock_thr * 100.0, 1),
        "sample_size": latest_n,
        "failed_count": latest_fails,
        "fail_rate_pct": latest_fr_pct,
        "follow_through_pct": ft_pct,
        "fail_streak": int(fail_streak),
        "hysteresis_locked": bool(locked),
        "closed": bool(locked),
        "state": latest_state,
        "prev_closed": prev_closed,
        "prev_fail_rate_pct": prev_fr_pct,
        "history_20d": hist_20d,
        "recent_signals": latest_recent,
    }


def _apply_gate3_option_a_verdict(out, g3_ft):
    """Apply canonical V2.7_OPTION_A Gate 3 fields & recompute GATE-08 top-level verdict."""
    g1_b = out.get("gate1_breadth") or {}
    g2_m = out.get("gate2_momentum_crash") or {}
    g1_closed = bool(g1_b.get("closed"))
    g1_state = str(g1_b.get("state") or ("RED_LOCK" if g1_b.get("extreme_closed") else ("CONDITIONAL" if g1_closed else "OPEN")))
    g2_closed = bool(g2_m.get("closed"))
    g2_state = str(g2_m.get("state") or ("RED_LOCK" if g2_closed else "OPEN"))
    g3_closed = bool((g3_ft or {}).get("closed"))
    g3_state = str((g3_ft or {}).get("state") or "STANDBY")
    g3_fr = (g3_ft or {}).get("fail_rate_pct")

    out["engine_version"] = "V2.7_OPTION_A"
    out["gate3_breakout_ft"] = g3_ft
    out["gate3_objective_fallback"] = {
        "source": (g3_ft or {}).get("source") or "candles_universe_3_18d",
        "sample_size": int((g3_ft or {}).get("sample_size") or 0),
        "failed_count": int((g3_ft or {}).get("failed_count") or 0),
        "fail_rate_pct": float(g3_fr) if g3_fr is not None else 0.0,
        "state": "SQUAT_ALERT" if g3_closed else ("STANDBY" if g3_state == "STANDBY" else "PASS"),
        "recent_signals": list((g3_ft or {}).get("recent_signals") or [])[:10],
    }
    if isinstance(out.get("prev_day"), dict):
        pr_g3_c = bool((g3_ft or {}).get("prev_closed"))
        pr_g3_fr = (g3_ft or {}).get("prev_fail_rate_pct")
        out["prev_day"]["g3_closed"] = pr_g3_c
        out["prev_day"]["g3_fail_rate_pct"] = pr_g3_fr
        out["prev_day"]["g3_state"] = "RED_LOCK" if pr_g3_c else ("AMBER_WARN" if (pr_g3_fr is not None and pr_g3_fr >= 60.0) else ("STANDBY" if pr_g3_fr is None else "OPEN"))

    if g1_state == "RED_LOCK" or g2_state == "RED_LOCK" or (g1_closed and g3_closed) or (g2_closed and g3_closed):
        verdict_v24 = "HARD_LOCK"
        buy_stop_allowed = False
        reclaim_zone_allowed = False
    elif g1_state in ("CONDITIONAL", "RESOLVING"):
        verdict_v24 = "CONDITIONAL"
        buy_stop_allowed = False
        reclaim_zone_allowed = True
    elif g3_closed:
        verdict_v24 = "PORTFOLIO_BRAKE"
        buy_stop_allowed = False
        reclaim_zone_allowed = True
    elif g2_state == "AMBER_CATCHDOWN":
        verdict_v24 = "RESTRICTED"
        buy_stop_allowed = False
        reclaim_zone_allowed = True
    else:
        verdict_v24 = "OPEN"
        buy_stop_allowed = True
        reclaim_zone_allowed = True

    out["verdict_v24"] = verdict_v24
    out["verdict_strict"] = "MARKET_HALT" if (g1_closed or g2_closed or g3_closed) else "OPEN"
    out["buy_stop_allowed"] = buy_stop_allowed
    out["reclaim_zone_allowed"] = reclaim_zone_allowed
    return out


def build_trading_system_gates(screener_data, breadth_out, indices_out, prev_reports, trade_date, paper_data=None, index_bars_map=None):
    """Extract GATE-08 V2.7_OPTION_A telemetry from screener_data (public-safe only) with local Option A + prev_day fallback."""
    trades_src = ((paper_data or {}).get("trades") or []) if isinstance(paper_data, dict) else []
    open_trades = [t for t in trades_src if str(t.get("status") or "").upper() == "OPEN"]
    g3_open = len(open_trades)
    g3_uw = 0
    for t in open_trades:
        lc = safe_float(t.get("last_close"), 0.0)
        fp = safe_float(t.get("fill_price"), 0.0)
        if lc > 0 and fp > 0 and lc < fp:
            g3_uw += 1
    g3_ref = {
        "note": "僅供 Paper Lab AI 參考；公開網站前端使用 localStorage 個人私密倉位自檢",
        "open_positions": g3_open,
        "underwater_positions": g3_uw,
        "closed": bool(g3_open >= 4 and (g3_uw / max(1, g3_open)) >= 0.5),
    }

    def _prior_day_summary():
        if not isinstance(prev_reports, dict):
            return None
        prior_dates = sorted([d for d in prev_reports.keys() if str(d) < str(trade_date)])
        if not prior_dates:
            return None
        pd_key = prior_dates[-1]
        pr_rep = prev_reports.get(pd_key) or {}
        pr_g = pr_rep.get("trading_system_gates") or {}
        if pr_g.get("gate1_breadth"):
            g1p = pr_g.get("gate1_breadth") or {}
            g2p = pr_g.get("gate2_momentum_crash") or {}
            g3p = pr_g.get("gate3_breakout_ft") or {}
            return {
                "as_of_date": pd_key,
                "g1_closed": bool(g1p.get("closed")),
                "g1_state": g1p.get("state") or ("RED_LOCK" if g1p.get("closed") else "OPEN"),
                "g1_net_pct": g1p.get("net_pct"),
                "g2_closed": bool(g2p.get("closed")),
                "g2_state": g2p.get("state") or ("RED_LOCK" if g2p.get("closed") else "OPEN"),
                "g2_pctile": g2p.get("percentile_3y"),
                "g3_closed": bool(g3p.get("closed")) if g3p else False,
                "g3_state": g3p.get("state") if g3p else "STANDBY",
                "g3_fail_rate_pct": g3p.get("fail_rate_pct") if g3p else None,
            }
        pr_br = pr_rep.get("breadth") or {}
        pr_bd_b = (pr_br.get("dual") or {}).get("B") or {}
        pr_n = int(safe_float(pr_bd_b.get("n"), 2600) or 2600)
        pr_nhnl = safe_float(pr_bd_b.get("nhnl"), pr_br.get("net_nhnl"))
        pr_net = round(float(pr_nhnl) / max(1, pr_n) * 100.0, 2) if pr_nhnl is not None else None
        return {
            "as_of_date": pd_key,
            "g1_closed": bool(pr_net is not None and pr_net < -2.0),
            "g1_state": "RED_LOCK" if (pr_net is not None and pr_net < -4.0) else ("CONDITIONAL" if (pr_net is not None and pr_net < -2.0) else "OPEN"),
            "g1_net_pct": pr_net,
            "g2_closed": False,
            "g2_state": "OPEN",
            "g2_pctile": None,
            "g3_closed": False,
            "g3_state": "STANDBY",
            "g3_fail_rate_pct": None,
        }

    sc_gates = (screener_data or {}).get("trading_system_gates") if isinstance(screener_data, dict) else None
    if isinstance(sc_gates, dict) and sc_gates.get("gate1_breadth"):
        out = json.loads(json.dumps(sc_gates))
        out["gate3_paper_lab_ref"] = g3_ref
        if not out.get("prev_day"):
            pd_est = _prior_day_summary()
            if pd_est:
                out["prev_day"] = pd_est
        sc_g3 = out.get("gate3_breakout_ft") or {}
        if sc_g3.get("engine") == "OPTION_A_V27":
            out["engine_version"] = "V2.7_OPTION_A"
            return out
        g3_ft = compute_gate3_breakout_ft_from_candles(CANDLES_DIR, trade_date)
        return _apply_gate3_option_a_verdict(out, g3_ft)

    # Local fallback estimate if screener.json hasn't emitted trading_system_gates yet
    bd_b = (breadth_out.get("dual") or {}).get("B") or {}
    liq_n = int(safe_float(bd_b.get("n"), 2600) or 2600)
    if bd_b.get("nh") is not None and bd_b.get("nl") is not None:
        nh_v = int(safe_float(bd_b.get("nh"), 0))
        nl_v = int(safe_float(bd_b.get("nl"), 0))
        net_pct = round((nh_v - nl_v) / max(1, liq_n) * 100.0, 2)
    else:
        net_nhnl = int(safe_float(bd_b.get("nhnl"), safe_float(breadth_out.get("net_nhnl"), 0)))
        nh_v = max(0, net_nhnl)
        nl_v = max(0, -net_nhnl)
        net_pct = round(net_nhnl / max(1, liq_n) * 100.0, 2)

    p_day = _prior_day_summary()
    prev_net = p_day.get("g1_net_pct") if p_day else None
    u4 = int(safe_float(bd_b.get("up4"), safe_float(breadth_out.get("up4"), 0)))
    d4 = int(safe_float(bd_b.get("dn4"), safe_float(breadth_out.get("dn4"), 0)))
    s20 = round(safe_float(bd_b.get("p20"), safe_float(breadth_out.get("above_sma20_pct"), 50.0)), 1)

    g1_closed = bool(net_pct < -2.0)
    g1_ext = bool(net_pct < -4.0)
    cond_open = bool((not g1_ext) and g1_closed and prev_net is not None and net_pct > float(prev_net) and u4 > d4)
    res_amber = bool((not g1_closed) and net_pct < -1.0 and prev_net is not None and float(prev_net) < -2.0 and s20 < 35.0)
    g1_state = "RED_LOCK" if (g1_ext or (g1_closed and not cond_open)) else ("CONDITIONAL" if cond_open else ("RESOLVING" if res_amber else "OPEN"))

    def _bar_close_sma200(sym):
        bars = (index_bars_map or {}).get(sym) or []
        if len(bars) >= 200:
            c_arr = [safe_float(b.get("close"), 0.0) for b in bars[-200:] if b.get("close") is not None]
            if len(c_arr) >= 200:
                return round(float(c_arr[-1]), 2), round(sum(c_arr) / len(c_arr), 2)
        item = next((x for x in (indices_out or []) if x.get("ticker") == sym), None)
        return (round(safe_float(item.get("close"), 0.0), 2) if item else None), None

    spy_c, spy_200 = _bar_close_sma200("SPY")
    iwm_c, iwm_200 = _bar_close_sma200("IWM")
    if spy_c and spy_200:
        if spy_c > spy_200 and (not iwm_c or not iwm_200 or iwm_c >= iwm_200):
            g4_state, g4_label, g4_div = "DUAL_BULL", "雙牛共振", False
        elif spy_c > spy_200 and iwm_c < iwm_200:
            g4_state, g4_label, g4_div = "CAP_DIVERGENCE", "大細分歧 (禁均值回歸)", True
        else:
            g4_state, g4_label, g4_div = "BELOW_SMA200", "年線失守 (弱勢)", False
    else:
        g4_state, g4_label, g4_div = "UNKNOWN", "待同步", False

    out_fb = {
        "engine_version": "V2.7_OPTION_A",
        "as_of_date": trade_date,
        "source": "fallback_estimated",
        "liquid_universe_count": liq_n,
        "gate1_breadth": {
            "nh_52w": nh_v,
            "nl_52w": nl_v,
            "net_pct": net_pct,
            "prev_net_pct": prev_net,
            "threshold_pct": -2.0,
            "extreme_pct": -4.0,
            "closed": g1_closed,
            "extreme_closed": g1_ext,
            "conditional_open": cond_open,
            "resolving_amber": res_amber,
            "state": g1_state,
            "up4": u4,
            "dn4": d4,
            "above_sma20_pct": s20,
            "closed_since": trade_date if g1_closed else None,
            "history_60d": [[trade_date, net_pct]],
        },
        "gate2_momentum_crash": {
            "top10_median_ret21": None,
            "all_median_ret21": None,
            "top10_vs_all_median_pct": None,
            "mom_spread_5d": None,
            "percentile_3y": None,
            "history_days": 0,
            "threshold_pctile": 5,
            "unlock_pctile": 12,
            "p5_threshold_spread_pct": None,
            "hysteresis_locked": False,
            "catchdown_amber": False,
            "state": "OPEN",
            "closed": False,
        },
        "gate3_paper_lab_ref": g3_ref,
        "gate4_cap_divergence": {
            "spy_close": spy_c,
            "spy_sma200": spy_200,
            "iwm_close": iwm_c,
            "iwm_sma200": iwm_200,
            "mean_reversion_closed": g4_div,
            "state": g4_state,
            "label": g4_label,
        },
        "prev_day": p_day,
    }
    g3_ft = compute_gate3_breakout_ft_from_candles(CANDLES_DIR, trade_date)
    return _apply_gate3_option_a_verdict(out_fb, g3_ft)



def build_ai_brief(trade_date, indices, breadth, sectors):
    spy = indices[0]
    top_sec = sorted(sectors, key=lambda x: x["rel20"], reverse=True)[:2]
    bot_sec = sorted(sectors, key=lambda x: x["rel20"])[:2]
    diff5 = round(breadth["score"] - breadth["score_ema5"], 1)
    dir_txt = "企上5D均轉強" if diff5 >= 0 else "低於5D均偏弱"
    fallback = {
        "tldr": f"{trade_date} 收市：Regime {breadth['score']}/100（{dir_txt} {diff5:+.1f}），SPY {spy['chg1d']:+.2f}%，升4%+ {breadth['up4']} vs 跌4%+ {breadth['dn4']}。",
        "invalidation": f"若下日 SPY 轉弱且升跌4%比失守或 Regime 明顯回落低於 5D 均（目前 {breadth['score_ema5']}），今日判斷失效。",
        "bullets": [
            f"[事實] (信心:高) 五維寬度：5D/10D比 {breadth['ratio5d']}/{breadth['ratio10d']}、T2108 {breadth['t2108']}%、四大指數均線達標 {breadth['idx_ma_pass']}/8、SPY ATR% {breadth['spy_atr_pct']}%。",
            f"[事實] (信心:高) 強勢領先：{top_sec[0]['name']}({top_sec[0]['ticker']} REL20 {top_sec[0]['rel20']:+.1f}%) 與 {top_sec[1]['name']}({top_sec[1]['ticker']} REL20 {top_sec[1]['rel20']:+.1f}%)；弱勢落後：{bot_sec[0]['name']}({bot_sec[0]['ticker']}) 及 {bot_sec[1]['name']}({bot_sec[1]['ticker']})。",
            f"[推論] (信心:中) Regime 較 5D 均 {diff5:+.1f}，建議跟 RRG 箭咀方向配置強弱，並按倉位風控嚴守止損。",
            f"[待驗證] (信心:中) 失效條件：若後市寬度轉弱令 Regime 跌破 5D 均（{breadth['score_ema5']}）且跌4%+ 股數反超升4%+，須重新評估多頭倉位。",
        ],
    }
    if not has_llm_key():
        return fallback
    try:
        prompt = (
            "你係香港資深量化美股動能交易員兼紅隊分析師。嚴格根據以下已核實 JSON 數據，用貼地香港廣東話輸出純 JSON：\n"
            '{"tldr": "一句38字內總定調", "invalidation": "一句具體失效條件", "bullets": ["[事實] (信心:高) ...", "[推論] (信心:中) ...", "[待驗證] (信心:低/中) 失效條件：..."]}\n'
            "鐵律：\n"
            "1. 每條 bullet 必須以 [事實] / [推論] / [待驗證] 開頭並標註 (信心:高/中/低)。\n"
            "2. 嚴禁出現輸入 JSON 以外嘅任何數字、價位或年份，唔准捏造數據。\n"
            "3. 必須包含至少 1 條具體「失效條件」。\n"
            "4. 嚴禁輸出任何簡體字或內地A股術語（如：小盘股、大盘、市场广度、抛压），必須 100% 使用香港繁體中文及港式美股粵語（如：細價股、大市、市場寬度、沽壓、支持位）。\n"
            + json.dumps({"date": trade_date, "indices": indices, "breadth": breadth, "top_sectors": top_sec, "bottom_sectors": bot_sec}, ensure_ascii=False)
        )
        raw_txt = call_llm_text(prompt, expect_json=True, temperature=0.2, max_tokens=2400)
        parsed = parse_llm_json(raw_txt)
        if isinstance(parsed, dict) and parsed.get("tldr") and isinstance(parsed.get("bullets"), list) and parsed["bullets"]:
            return parsed
    except Exception as e:
        print(f"WARN [AI Brief LLM fallback]: {e}")
    return fallback



_FUTURES_SKIP_SET = {s[0] for s in FUTURES_SPECS} | {
    "6A", "6B", "6C", "6E", "6J", "6M", "6N", "6S",
    "CL", "DXY", "ES", "GC", "HG", "HO", "KC", "LE",
    "NG", "NQ", "PL", "RB", "RTY", "SB", "SI",
    "ZC", "ZS", "ZW", "CC",
}
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HOST_RE = re.compile(r"^[a-z0-9.-]+$")


def _is_stub_zh(desc_zh, name, desc_src=""):
    """Return True if desc_zh is empty, explicitly flagged as stub, or a placeholder template."""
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
    return False


def _extract_domain(url_str):
    """Parse a clean domain (stripping leading www.) from a URL or hostname; return '' if invalid."""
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


def _batch_generate_cantonese_intros(items):
    """Generate concise Hong Kong Cantonese business intros (25/batch on paid OpenRouter, 15/batch on free)."""
    if not has_llm_key() or not items:
        return {}
    results = {}
    batch_size = 15
    batch_max_tok = 4500
    filler_re = re.compile(r"^(?:這是一家|該公司是一家|該公司為|該公司主要|該公司|這間公司係|這間公司|本公司)[，,：:\s]*")
    for start_idx in range(0, len(items), batch_size):
        chunk = items[start_idx: start_idx + batch_size]
        compact_rows = []
        allowed_syms = set()
        for it in chunk:
            if not isinstance(it, dict):
                continue
            sym = str(it.get("ticker") or "").strip().upper()
            if not sym:
                continue
            allowed_syms.add(sym)
            row = {"ticker": sym}
            if it.get("name"):
                row["name"] = str(it["name"]).strip()[:80]
            ind_txt = " / ".join(
                x for x in (str(it.get("industry") or "").strip(), str(it.get("sub_industry") or "").strip()) if x
            )
            if not ind_txt and it.get("sic"):
                ind_txt = str(it["sic"]).strip()[:80]
            if ind_txt:
                row["industry"] = ind_txt[:100]
            if it.get("description"):
                row["description"] = re.sub(r"\s+", " ", str(it["description"]).strip())[:260]
            compact_rows.append(row)
        if not compact_rows:
            continue
        prompt = (
            "你係專幫香港散戶朋友用日常廣東話解釋美股嘅研究員。請為以下每隻美股寫一段貼地易明、真正「講人話」嘅【香港廣東話（繁體中文）】公司簡介：\n"
            "1. 每隻寫 2 至 3 句，長度約 75 至 120 個中文字（可保留必要英文簡稱如 AI、GPU、ETF、SaaS）。\n"
            "2. 必須用普通人都聽得明嘅日常講法交代：(a) 間公司究竟賣咩產品／提供咩服務（唔好淨係拋行內術語）、(b) 佢點樣賺錢同主要客群係邊類人、(c) 市場地位或賣點。\n"
            "3. 好似寫 CRWD 嘅標準例子：「美國大型企業防毒同防黑客軟件龍頭，專門幫公司保護電腦、伺服器同雲端系統，防止中勒索病毒同資料外洩。主力透過單一雲端平台 Falcon 按月收訂閱費，好多美國大企業同政府機構都係佢長客，一用慣就唔會輕易轉會。」\n"
            "4. 禁止引號、編號、廢話開頭（「這是一家」「該公司」等），亦禁止寫任何過時季度營收、股價或目標價。\n"
            "只回傳一個 JSON object，key 為大寫股票代號，value 為廣東話簡介字串：\n"
            + json.dumps(compact_rows, ensure_ascii=False)
        )
        try:
            raw_txt = call_llm_text(prompt, expect_json=True, temperature=0.25, max_tokens=batch_max_tok)
            parsed = parse_llm_json(raw_txt)
            if not isinstance(parsed, dict):
                print(f"WARN [Cantonese intros batch {start_idx}]: invalid JSON dict")
                continue
            intro_map = parsed
            if not any(str(k or "").strip().upper() in allowed_syms for k in intro_map.keys()):
                unwrapped = None
                for pref_key in ("tickers", "intros", "results", "data", "items"):
                    cand = parsed.get(pref_key)
                    if isinstance(cand, dict) and any(str(k or "").strip().upper() in allowed_syms for k in cand.keys()):
                        unwrapped = cand
                        break
                if unwrapped is None:
                    dict_vals = [v for v in parsed.values() if isinstance(v, dict)]
                    if len(dict_vals) == 1:
                        unwrapped = dict_vals[0]
                if unwrapped is not None:
                    intro_map = unwrapped
            for k, v in intro_map.items():
                sym = str(k or "").strip().upper()
                if sym not in allowed_syms or not isinstance(v, str):
                    continue
                txt = re.sub(r"\s+", " ", v.strip()).strip("\"'「」")
                txt = filler_re.sub("", txt).strip()
                if len(txt) >= 16:
                    results[sym] = txt[:220]
        except Exception as e:
            print(f"WARN [Cantonese intros batch {start_idx}]: {e}")
            continue
    return results


def _build_dynamic_catalyst_zh(scr_row):
    """Build a crisp 1-line Hong Kong Cantonese dynamic highlight for an active Screener candidate."""
    if not isinstance(scr_row, dict) or not scr_row:
        return ""
    parts = []
    rev = scr_row.get("Rev_YoY_Pct")
    if rev is not None and str(rev).strip() != "":
        try:
            rev_f = float(rev)
            if math.isfinite(rev_f):
                parts.append(f"營收YoY {rev_f:+.1f}%")
        except (TypeError, ValueError):
            pass
    eps = scr_row.get("EPS_Latest")
    if eps is not None and str(eps).strip() != "":
        try:
            eps_f = float(eps)
            if math.isfinite(eps_f):
                parts.append(f"最新EPS {eps_f:.2f}")
        except (TypeError, ValueError):
            pass
    cat_news = re.sub(r"\s+", " ", str(scr_row.get("Catalyst_News") or "").strip())
    if cat_news:
        head = cat_news.split("|")[0].strip() or cat_news
        if len(head) > 70:
            head = head[:69].rstrip() + "…"
        parts.append(f"催化：{head}")
    setup = str(scr_row.get("Setup") or scr_row.get("Primary_Track") or "").strip()
    theme = str(scr_row.get("Theme") or "").strip()
    if not parts:
        fallback_bits = []
        if setup:
            fallback_bits.append(f"形態：{setup}")
        if theme and theme.lower() != "other":
            fallback_bits.append(f"主題：{theme}")
        return "｜".join(fallback_bits)
    if setup and not cat_news and len("｜".join(parts)) < 45:
        parts.append(f"形態：{setup}")
    return "｜".join(parts)


def _fetch_past_earnings_massive(sym):
    """Fetch up to 4 sorted quarterly filing_date strings (YYYY-MM-DD) from Massive financials."""
    tk = str(sym or "").strip().upper()
    if not API_KEY or not tk:
        return []
    try:
        url = (
            f"{BASE_URL}/vX/reference/financials"
            f"?ticker={urllib.parse.quote(tk)}&timeframe=quarterly&limit=4&apiKey={API_KEY}"
        )
        rows = http_json(url, retries=2).get("results") or []
        dates = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            fd = str(r.get("filing_date") or "")[:10]
            if _ISO_DATE_RE.match(fd) and fd not in dates:
                dates.append(fd)
        return sorted(dates)
    except Exception:
        return []


def _merge_iso_dates(*groups, limit=8):
    uniq = set()
    for grp in groups:
        if not isinstance(grp, (list, tuple)):
            continue
        for d in grp:
            ds = str(d or "").strip()[:10]
            if _ISO_DATE_RE.match(ds):
                uniq.add(ds)
    return sorted(uniq)[-limit:]


def _percentiles_99(values):
    """Compute P1..P99 percentiles using linear interpolation, rounded to 2 decimal places."""
    if not values:
        return []
    sv = sorted(values)
    n = len(sv)
    if n == 1:
        return [round(sv[0], 2)] * 99
    out = []
    for p in range(1, 100):
        idx = (p / 100.0) * (n - 1)
        lo = int(math.floor(idx))
        hi = min(n - 1, lo + 1)
        frac = idx - lo
        out.append(round(sv[lo] * (1.0 - frac) + sv[hi] * frac, 2))
    return out


def compute_rs_benchmarks_from_candles(candles_dir=CANDLES_DIR):
    """Compute 21D/63D/126D return percentile distributions (P1..P99) across non-futures daily candles."""
    r1m, r3m, r6m = [], [], []
    latest_date = ""
    if not candles_dir or not os.path.isdir(candles_dir):
        return {
            "as_of": "", "source": "candles_fallback",
            "n_1m": 0, "n_3m": 0, "n_6m": 0,
            "p_1m": [], "p_3m": [], "p_6m": [],
        }
    for fn in sorted(os.listdir(candles_dir)):
        if not fn.endswith(".json"):
            continue
        sym = fn[:-5].strip().upper()
        if not sym or sym in _FUTURES_SKIP_SET:
            continue
        path = os.path.join(candles_dir, fn)
        try:
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except Exception:
            continue
        bars = payload.get("1D") if isinstance(payload, dict) else None
        if not isinstance(bars, list) or len(bars) < 22:
            continue
        closes = []
        last_bar_date = ""
        for b in bars:
            if not isinstance(b, dict):
                continue
            raw_c = b.get("close") if b.get("close") is not None else b.get("c")
            try:
                cv = float(raw_c)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(cv) or cv <= 0:
                continue
            closes.append(cv)
            bd = _bar_date_str(b)
            if _ISO_DATE_RE.match(bd):
                last_bar_date = bd
        if len(closes) < 22:
            continue
        c_now = closes[-1]
        if not math.isfinite(c_now) or c_now < 1.0:
            continue
        if last_bar_date > latest_date:
            latest_date = last_bar_date
        for win, bucket in ((21, r1m), (63, r3m), (126, r6m)):
            if len(closes) >= win + 1:
                c_prev = closes[-(win + 1)]
                if math.isfinite(c_prev) and c_prev > 0:
                    ret = (c_now / c_prev - 1.0) * 100.0
                    if math.isfinite(ret):
                        bucket.append(ret)
    return {
        "as_of": latest_date,
        "source": "candles_fallback",
        "n_1m": len(r1m),
        "n_3m": len(r3m),
        "n_6m": len(r6m),
        "p_1m": _percentiles_99(r1m),
        "p_3m": _percentiles_99(r3m),
        "p_6m": _percentiles_99(r6m),
    }


def fetch_and_update_ticker_meta(tickers, existing_meta, screener_data=None, wiki_data=None):
    """Enrich ticker metadata from ticker_wiki_zh.json, Screener rows, Massive API, and batched Gemini intros."""
    meta = {k: dict(v) for k, v in (existing_meta or {}).items() if isinstance(v, dict)}
    wiki_tickers = {}
    if isinstance(wiki_data, dict) and isinstance(wiki_data.get("tickers"), dict):
        wiki_tickers = wiki_data["tickers"]

    scr_map = {}
    if isinstance(screener_data, dict):
        for r in (screener_data.get("extended_watch") or []):
            if isinstance(r, dict):
                st = str(r.get("Ticker") or "").strip().upper()
                if st:
                    scr_map[st] = r
        for r in (screener_data.get("candidates") or screener_data.get("Candidates") or []):
            if isinstance(r, dict):
                st = str(r.get("Ticker") or "").strip().upper()
                if st:
                    scr_map[st] = r

    ordered_tickers = []
    seen = set()
    for raw_tk in (tickers or []):
        tk = str(raw_tk or "").strip().upper()
        if not tk or tk in _FUTURES_SKIP_SET or tk in seen:
            continue
        seen.add(tk)
        ordered_tickers.append(tk)

    # Pass 1: Apply free local base layer (existing_meta + ticker_wiki_zh.json + Screener fields)
    for tk in ordered_tickers:
        cur = dict(meta.get(tk) or {})
        w = wiki_tickers.get(tk) if isinstance(wiki_tickers.get(tk), dict) else {}
        sr = scr_map.get(tk) if isinstance(scr_map.get(tk), dict) else {}

        cur_name = str(cur.get("name") or "").strip()
        w_name = str(w.get("n") or "").strip()
        sr_name = str(sr.get("Company_Name") or "").strip()
        name = (cur_name if cur_name and cur_name != tk else "") or w_name or sr_name or cur_name or tk

        mcap_usd = cur.get("mcap_usd")
        if mcap_usd is None and w.get("m") is not None:
            try:
                mv = float(w["m"])
                if math.isfinite(mv) and mv > 0:
                    mcap_usd = round(mv, 0)
            except (TypeError, ValueError):
                pass
        if mcap_usd is None and sr.get("Market_Cap_B") is not None:
            try:
                mb = float(sr["Market_Cap_B"])
                if math.isfinite(mb) and mb > 0:
                    mcap_usd = round(mb * 1_000_000_000.0, 0)
            except (TypeError, ValueError):
                pass

        domain = _extract_domain(cur.get("domain") or "") or _extract_domain(w.get("d") or "")
        industry = str(cur.get("industry") or "").strip() or str(w.get("s") or "").strip() or str(sr.get("Industry") or "").strip()
        sub_industry = str(cur.get("sub_industry") or "").strip() or str(w.get("sub") or "").strip() or str(sr.get("Sub_Industry") or "").strip()

        desc_zh = str(cur.get("desc_zh") or "").strip()
        desc_src = str(cur.get("desc_src") or "").strip().lower()
        cur_is_stub = _is_stub_zh(desc_zh, name, desc_src)

        w_zh = str(w.get("zh") or "").strip()
        w_src_raw = str(w.get("src") or "").strip().lower()
        if w_zh and not _is_stub_zh(w_zh, name, w_src_raw):
            w_eff_src = "ai" if w_src_raw == "ai" else "wiki"
            if cur_is_stub or (w_eff_src == "ai" and desc_src != "ai"):
                desc_zh = w_zh
                desc_src = w_eff_src
                cur_is_stub = False

        if cur_is_stub:
            desc_src = "stub"
        elif desc_src not in ("ai", "wiki"):
            desc_src = "wiki"

        sr_ne = str(sr.get("Next_Earnings_Date") or "").strip()
        w_ne = str(w.get("ne") or "").strip()
        cur_ne = str(cur.get("next_earnings") or "").strip()
        next_earnings = (sr_ne[:10] if _ISO_DATE_RE.match(sr_ne[:10]) else sr_ne) or (
            w_ne[:10] if _ISO_DATE_RE.match(w_ne[:10]) else w_ne
        ) or cur_ne
        past_earnings = _merge_iso_dates(cur.get("past_earnings"), w.get("pe"))

        entry = {
            "name": name,
            "mcap_usd": mcap_usd,
            "domain": domain,
            "industry": industry,
            "sub_industry": sub_industry,
            "desc_zh": desc_zh,
            "desc_src": desc_src,
            "next_earnings": next_earnings,
            "past_earnings": past_earnings,
        }
        cur_desc_en = str(cur.get("desc_en") or "").strip()[:180]
        if cur_desc_en and desc_src == "stub":
            entry["desc_en"] = cur_desc_en
        if tk in scr_map:
            cat_zh = _build_dynamic_catalyst_zh(sr)
            if cat_zh:
                entry["catalyst_zh"] = cat_zh
        meta[tk] = entry

    if not API_KEY:
        return meta

    # Pass 2: Refresh missing Massive details concurrently & queue stub intros (150/run on paid OpenRouter, 45/run on free)
    intro_cap = 150 if is_paid_openrouter_active() else 45
    gemini_queue = []
    sic_fallback = {}
    desc_en_map = {}
    ref_targets = []
    for tk in ordered_tickers:
        if len(ref_targets) >= intro_cap:
            break
        entry = meta[tk]
        is_stub = _is_stub_zh(entry.get("desc_zh"), entry.get("name"), entry.get("desc_src"))
        wants_gemini = is_stub
        has_cached_desc = bool(entry.get("desc_en"))
        needs_ref = (entry.get("mcap_usd") is None) or (not entry.get("domain")) or (wants_gemini and not has_cached_desc)
        if needs_ref:
            ref_targets.append(tk)

    ref_results = {}
    if ref_targets:
        from concurrent.futures import ThreadPoolExecutor

        def _fetch_ref_one(sym):
            try:
                url = f"{BASE_URL}/v3/reference/tickers/{urllib.parse.quote(sym)}?apiKey={API_KEY}"
                return sym, (http_json(url, timeout=15).get("results") or {})
            except Exception:
                return sym, {}

        with ThreadPoolExecutor(max_workers=8) as _ref_ex:
            for sym, res in _ref_ex.map(_fetch_ref_one, ref_targets):
                if isinstance(res, dict) and res:
                    ref_results[sym] = res

    pe_cnt = 0
    refreshed_syms = set()
    for tk in ordered_tickers:
        entry = meta[tk]
        is_stub = _is_stub_zh(entry.get("desc_zh"), entry.get("name"), entry.get("desc_src"))
        wants_gemini = is_stub and (len(gemini_queue) < intro_cap)
        res = ref_results.get(tk) or {}
        if res:
            refreshed_syms.add(tk)
            mcap = res.get("market_cap")
            if mcap is not None:
                try:
                    mv = float(mcap)
                    if math.isfinite(mv) and mv > 0:
                        entry["mcap_usd"] = round(mv, 0)
                except (TypeError, ValueError):
                    pass
            res_name = str(res.get("name") or "").strip()
            if res_name:
                entry["name"] = res_name
            res_dom = _extract_domain(res.get("homepage_url") or "")
            if res_dom:
                entry["domain"] = res_dom
            sic = str(res.get("sic_description") or "").strip()
            desc_en = str(res.get("description") or "").strip()[:360]
            if desc_en:
                desc_en_map[tk] = desc_en[:180]
            if sic:
                sic_fallback[tk] = sic
                if not entry.get("industry"):
                    sec_lbl, _ = map_sic_to_sector_etf(sic.upper())
                    if sec_lbl != "美股普通股":
                        entry["industry"] = sec_lbl
            if wants_gemini and (desc_en or sic or entry.get("name")):
                gemini_queue.append({
                    "ticker": tk,
                    "name": entry["name"],
                    "industry": entry.get("industry", ""),
                    "sub_industry": entry.get("sub_industry", ""),
                    "sic": sic,
                    "description": desc_en,
                })
        elif wants_gemini and (entry.get("name") or entry.get("industry") or entry.get("desc_en")):
            gemini_queue.append({
                "ticker": tk,
                "name": entry["name"],
                "industry": entry.get("industry", ""),
                "sub_industry": entry.get("sub_industry", ""),
                "description": str(entry.get("desc_en") or ""),
            })

        if (
            pe_cnt < 25
            and not entry.get("past_earnings")
            and (tk in scr_map or tk in refreshed_syms)
        ):
            pe_dates = _fetch_past_earnings_massive(tk)
            pe_cnt += 1
            if pe_dates:
                entry["past_earnings"] = _merge_iso_dates(entry.get("past_earnings"), pe_dates)

    # Pass 3: Batch generate Cantonese intros (10x15=150 on paid OpenRouter, 3x15=45 on free)
    if gemini_queue and has_llm_key():
        generated = _batch_generate_cantonese_intros(gemini_queue[:intro_cap])
        for sym, zh in generated.items():
            if sym in meta and zh and not _is_stub_zh(zh, meta[sym].get("name"), "ai"):
                meta[sym]["desc_zh"] = zh
                meta[sym]["desc_src"] = "ai"
                meta[sym].pop("desc_en", None)

    for item in gemini_queue:
        sym = item["ticker"]
        entry = meta.get(sym)
        if not entry:
            continue
        if _is_stub_zh(entry.get("desc_zh"), entry.get("name"), entry.get("desc_src")):
            if not entry.get("desc_zh"):
                sec_lbl, _ = map_sic_to_sector_etf(sic_fallback.get(sym, "").upper())
                entry["desc_zh"] = f"{entry['name']}（{sec_lbl}）"
            entry["desc_src"] = "stub"
            if desc_en_map.get(sym):
                entry["desc_en"] = desc_en_map[sym]

    return meta


def load_json_safe(path, default_val):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default_val


# ==============================================================================
# V6.2 T2 OPENROUTER INTELLIGENCE SUITE + SEC EDGAR + REPORT CALL SCORECARD
# ==============================================================================
_SEC_HEADERS = {
    "User-Agent": "QMWarRoomResearch/6.2 (research@qm-warroom.org)",
    "Accept-Encoding": "gzip, deflate",
    "Accept": "application/json",
}
_SEC_HIGH_FORMS = {"424B5", "424B4", "424B3", "424B2", "S-1", "S-1/A", "F-1"}
_SEC_WATCH_FORMS = {"S-3", "S-3/A", "S-3ASR", "F-3", "EFFECT"}
_SEC_MATERIAL_FORMS = {"10-Q", "10-K", "8-K", "6-K", "10-Q/A", "10-K/A"}


def _sec_fetch_json(url, timeout=15):
    req = urllib.request.Request(url, headers=_SEC_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        if str(resp.headers.get("Content-Encoding") or "").lower() == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw.decode("utf-8", errors="replace"))


def _days_between(d_old, d_new):
    try:
        a = datetime.strptime(str(d_old)[:10], "%Y-%m-%d").date()
        b = datetime.strptime(str(d_new)[:10], "%Y-%m-%d").date()
        return (b - a).days
    except Exception:
        return 9999


def fetch_sec_edgar_intel(tickers, trade_date):
    """Inspect recent SEC EDGAR filings for dilution risk (S-3/424B/S-1) and material 10-Q/10-K/8-K."""
    clean = []
    seen = set()
    for t in (tickers or []):
        tu = str(t or "").strip().upper()
        if tu and re.match(r"^[A-Z]{1,5}$", tu) and tu not in seen:
            seen.add(tu)
            clean.append(tu)
    clean = clean[:15]
    if not clean:
        return {}

    try:
        tk_map_raw = _sec_fetch_json("https://www.sec.gov/files/company_tickers.json", timeout=20)
        cik_map = {}
        if isinstance(tk_map_raw, dict):
            for v in tk_map_raw.values():
                sym = str((v or {}).get("ticker") or "").upper()
                cik = (v or {}).get("cik_str")
                if sym in seen and cik is not None:
                    cik_map[sym] = str(cik).zfill(10)
    except Exception as exc:
        print(f"WARN [SEC EDGAR ticker map]: {exc}")
        return {}

    out = {}
    for sym in clean:
        cik = cik_map.get(sym)
        if not cik:
            continue
        try:
            time.sleep(0.18)
            sub = _sec_fetch_json(f"https://data.sec.gov/submissions/CIK{cik}.json", timeout=15)
            recent = ((sub or {}).get("filings") or {}).get("recent") or {}
            forms = recent.get("form") or []
            fdates = recent.get("filingDate") or []
            accs = recent.get("accessionNumber") or []
            pdocs = recent.get("primaryDocument") or []
            items_list = recent.get("items") or []

            dilution_risk = "CLEAR"
            dilution_hits = []
            material_filing = None

            for i in range(min(len(forms), len(fdates), 80)):
                form = str(forms[i] or "").strip().upper()
                fdate = str(fdates[i] or "").strip()[:10]
                age = _days_between(fdate, trade_date)
                if age < -2 or age > 95:
                    continue
                acc_clean = str(accs[i] or "").replace("-", "") if i < len(accs) else ""
                pdoc = str(pdocs[i] or "") if i < len(pdocs) else ""
                doc_url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc_clean}/{pdoc}" if (acc_clean and pdoc) else ""

                if form in _SEC_HIGH_FORMS and age <= 60:
                    dilution_risk = "HIGH"
                    dilution_hits.append({"form": form, "date": fdate, "url": doc_url})
                elif form in _SEC_WATCH_FORMS and age <= 90:
                    if dilution_risk != "HIGH":
                        dilution_risk = "WATCH"
                    dilution_hits.append({"form": form, "date": fdate, "url": doc_url})

                if material_filing is None and form in _SEC_MATERIAL_FORMS and age <= 30:
                    it_raw = items_list[i] if i < len(items_list) else []
                    it_str = ", ".join(str(x) for x in it_raw) if isinstance(it_raw, list) else str(it_raw or "")
                    material_filing = {"form": form, "date": fdate, "items": it_str[:80], "url": doc_url}

            out[sym] = {
                "cik": cik,
                "dilution_risk": dilution_risk,
                "dilution_hits": dilution_hits[:3],
                "recent_material_filing": material_filing,
            }
        except Exception as exc:
            print(f"WARN [SEC EDGAR {sym}]: {exc}")
            continue
    return out


def _calc_ema_list(vals, span):
    out = []
    if not vals:
        return out
    k = 2.0 / (span + 1.0)
    ema = float(vals[0])
    out.append(ema)
    for v in vals[1:]:
        ema = float(v) * k + ema * (1.0 - k)
        out.append(ema)
    return out


def render_candidates_contact_sheet_b64(candidates_info):
    """Render up to 5 candidate 90D candlestick charts into a single 1080x960 PNG contact sheet."""
    if Image is None or ImageDraw is None or not candidates_info:
        return ""
    try:
        items = candidates_info[:5]
        cell_w, cell_h = 360, 480
        sheet = Image.new("RGB", (cell_w * 3, cell_h * 2), (7, 12, 9))
        draw = ImageDraw.Draw(sheet)

        for idx, info in enumerate(items):
            sym = str(info.get("ticker") or "")
            bars = info.get("bars") or []
            if len(bars) < 15:
                continue
            bars = bars[-90:]
            pivot = float(info.get("pivot") or 0)
            stop5 = float(info.get("stop_5d") or 0)

            col = idx % 3
            row = idx // 3
            x0 = col * cell_w + 10
            y0 = row * cell_h + 10
            pw = cell_w - 20
            ph = cell_h - 20

            # Panel border & header
            draw.rectangle([x0, y0, x0 + pw, y0 + ph], fill=(11, 20, 15), outline=(36, 59, 46), width=2)
            draw.text((x0 + 10, y0 + 8), f"{idx + 1}: {sym}  P:{pivot:.2f}  S:{stop5:.2f}", fill=(229, 193, 88))

            closes = [float(b["close"]) for b in bars]
            highs = [float(b["high"]) for b in bars]
            lows = [float(b["low"]) for b in bars]
            vols = [float(b.get("volume") or 0) for b in bars]
            e9 = _calc_ema_list(closes, 9)
            e21 = _calc_ema_list(closes, 21)
            e50 = _calc_ema_list(closes, 50)

            p_hi = max(highs + ([pivot] if pivot > 0 else []))
            p_lo = min(lows + ([stop5] if stop5 > 0 else []))
            if p_hi <= p_lo:
                p_hi = p_lo + 1.0
            pad_p = (p_hi - p_lo) * 0.08
            p_hi += pad_p
            p_lo -= pad_p

            chart_top = y0 + 34
            chart_bot = y0 + int(ph * 0.74)
            vol_top = chart_bot + 10
            vol_bot = y0 + ph - 12
            n = len(bars)
            step = (pw - 20) / max(1, n)

            def py(price):
                return int(chart_bot - (price - p_lo) / (p_hi - p_lo) * (chart_bot - chart_top))

            # Grid lines
            for gi in range(4):
                gy = int(chart_top + (chart_bot - chart_top) * gi / 3)
                draw.line([(x0 + 8, gy), (x0 + pw - 8, gy)], fill=(20, 35, 27), width=1)

            # Volume bars
            vmax = max(vols) if vols and max(vols) > 0 else 1.0
            for i, b in enumerate(bars):
                cx = x0 + 10 + int(i * step + step * 0.5)
                up = float(b["close"]) >= float(b["open"])
                vcol = (16, 185, 129) if up else (244, 63, 94)
                vy = int(vol_bot - (vols[i] / vmax) * (vol_bot - vol_top))
                bw = max(1, int(step * 0.6))
                draw.rectangle([cx - bw // 2, vy, cx + bw // 2, vol_bot], fill=vcol)

            # Pivot & Stop dashed lines
            if pivot > 0:
                pvy = py(pivot)
                for dx in range(x0 + 10, x0 + pw - 12, 8):
                    draw.line([(dx, pvy), (min(dx + 4, x0 + pw - 12), pvy)], fill=(16, 185, 129), width=1)
            if stop5 > 0:
                sty = py(stop5)
                for dx in range(x0 + 10, x0 + pw - 12, 8):
                    draw.line([(dx, sty), (min(dx + 4, x0 + pw - 12), sty)], fill=(244, 63, 94), width=1)

            # Candlesticks
            bw = max(1, int(step * 0.6))
            for i, b in enumerate(bars):
                cx = x0 + 10 + int(i * step + step * 0.5)
                op, hi, lo, cl = float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"])
                ccol = (16, 185, 129) if cl >= op else (244, 63, 94)
                draw.line([(cx, py(hi)), (cx, py(lo))], fill=ccol, width=1)
                yt, yb = py(max(op, cl)), py(min(op, cl))
                if yb == yt:
                    yb = yt + 1
                draw.rectangle([cx - bw // 2, yt, cx + bw // 2, yb], fill=ccol)

            # EMAs (9E white, 21E teal, 50E yellow)
            for arr, ecol in ((e50, (251, 191, 36)), (e21, (45, 212, 191)), (e9, (255, 255, 255))):
                pts = [(x0 + 10 + int(i * step + step * 0.5), py(arr[i])) for i in range(len(arr))]
                if len(pts) >= 2:
                    draw.line(pts, fill=ecol, width=2)

        # Legend box in slot 6 (bottom-right)
        lx, ly = 2 * cell_w + 20, cell_h + 40
        draw.text((lx, ly), "T2 VISION BASE GRADER", fill=(229, 193, 88))
        draw.text((lx, ly + 28), "White  = EMA9", fill=(255, 255, 255))
        draw.text((lx, ly + 52), "Teal   = EMA21", fill=(45, 212, 191))
        draw.text((lx, ly + 76), "Yellow = EMA50", fill=(251, 191, 36))
        draw.text((lx, ly + 100), "Green Dash = PIVOT", fill=(16, 185, 129))
        draw.text((lx, ly + 124), "Red Dash   = 5D STOP", fill=(244, 63, 94))
        draw.text((lx, ly + 156), "Bars: 90D Daily + Vol", fill=(148, 163, 184))

        buf = io.BytesIO()
        sheet.save(buf, format="PNG", optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/png;base64,{b64}"
    except Exception as exc:
        print(f"WARN [PIL contact sheet]: {exc}")
        return ""


def _safe_load_bars(sym):
    path = os.path.join(CANDLES_DIR, f"{str(sym).upper()}.json")
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            return (json.load(f) or {}).get("1D") or []
    except Exception:
        return []


def build_t2_ai_reviews(screener_data, sec_intel, regime_score, gates_out, trade_date, existing_reviews=None):
    """V6.2 T2 Intelligence Suite: Catalysts + SEC Dilution + Tri-Model Council + Red-Team + Vision Base Grader."""
    existing_reviews = existing_reviews if isinstance(existing_reviews, dict) else {}
    cands_all = (screener_data or {}).get("candidates") or (screener_data or {}).get("Candidates") or []
    if not cands_all:
        return existing_reviews

    # Sort S/A priority by Score descending
    def _cand_key(r):
        tier = str(r.get("Tier") or r.get("tier") or "C").upper()
        trank = {"S": 0, "A": 1, "B": 2, "C": 3}.get(tier, 3)
        return (trank, -safe_float(r.get("Score"), 0))

    sorted_cands = sorted(cands_all, key=_cand_key)
    top12 = sorted_cands[:12]
    top5 = sorted_cands[:5]

    if not has_llm_key():
        return existing_reviews
    if existing_reviews.get("trade_date") == trade_date and len(existing_reviews.get("items") or {}) >= 3:
        # Still refresh SEC info if newly fetched
        return existing_reviews

    gate_verdict = str((gates_out or {}).get("verdict_v24") or (gates_out or {}).get("verdict") or "OPEN")
    items_out = {}

    def _build_ctx(r):
        sym = str(r.get("Ticker") or "").upper()
        sec = sec_intel.get(sym) or {}
        mat = sec.get("recent_material_filing")
        return {
            "ticker": sym,
            "tier": str(r.get("Tier") or r.get("tier") or ""),
            "score": safe_float(r.get("Score"), 0),
            "price": safe_float(r.get("Price"), 0),
            "pivot": safe_float(r.get("Buy_Stop_Price") or r.get("Pivot_Price") or r.get("Price"), 0),
            "stop_5d": safe_float(r.get("Hard_Stop_Price") or r.get("Swing_Low_5D"), 0),
            "stop_pct": safe_float(r.get("Stop_5D_Pct"), 0),
            "adr_pct": safe_float(r.get("ADR_PCT"), 0),
            "rs_rating": safe_float(r.get("RSRating"), 0),
            "vcp_ratio": safe_float(r.get("VCP_Ratio"), 0),
            "vol_dryup": safe_float(r.get("Vol_Dryup_Ratio"), 0),
            "dvol_m": safe_float(r.get("DollarVol_M"), 0),
            "track": str(r.get("Primary_Track") or r.get("Setup") or ""),
            "order_type": str(r.get("Entry_Order_Type") or "BUY_STOP"),
            "industry_quadrant": str(r.get("Industry_Quadrant") or ""),
            "binary_event": bool(r.get("Binary_Event_Flag")),
            "news": str(r.get("Catalyst_News") or "")[:220],
            "sec_dilution": sec.get("dilution_risk") or "UNKNOWN",
            "sec_dilution_forms": [h["form"] + " " + h["date"] for h in (sec.get("dilution_hits") or [])],
            "sec_recent_filing": f"{mat['form']} ({mat['date']} items:{mat['items']})" if mat else "",
            "regime_score": regime_score,
            "gate08_verdict": gate_verdict,
        }

    ctx12 = [_build_ctx(r) for r in top12]
    ctx5 = ctx12[:5]
    for c in ctx12:
        sym = c["ticker"]
        sec = sec_intel.get(sym) or {}
        items_out[sym] = {
            "ticker": sym,
            "catalyst_tag": "TECH",
            "catalyst_zh": "",
            "dilution_risk": sec.get("dilution_risk") or "UNKNOWN",
            "dilution_hits": sec.get("dilution_hits") or [],
            "dilution_note_zh": "",
            "sec_preview_bullets": [],
            "council_votes": [],
            "council_tally": None,
            "bear_case_zh": "",
            "invalidation_zh": "",
            "vision_grade": "",
            "chase_risk": "",
            "vision_comment_zh": "",
        }

    # --- Step 1: Catalyst Classification + Dilution Note + SEC 3-Bullet Preview (Top 12, 1 batched call) ---
    cat_prompt = (
        "你係香港專業美股動能研究員。根據以下 12 隻候選股嘅新聞同 SEC EDGAR 申報資料，"
        "嚴格只根據提供數據分類（嚴禁捏造未提供數字、股價或財報業績）。\n"
        "請輸出 JSON object，key 為大寫代號，value 欄位：\n"
        "- catalyst_tag: 只限 'EARNINGS'|'FDA'|'CONTRACT'|'MNA'|'GUIDANCE'|'DILUTION'|'TECH'\n"
        "- catalyst_zh: 1 句簡潔廣東話（<=28字）講主要催化\n"
        "- dilution_note_zh: 若 sec_dilution 為 HIGH 或 WATCH，寫 1 句風險提示（<=30字）；否則空字串\n"
        "- sec_preview_bullets: 若 binary_event 為 true 或有 sec_recent_filing，寫 3 點簡短廣東話預覽陣列（各<=28字）；否則 []\n"
        "候選數據：\n" + json.dumps(ctx12, ensure_ascii=False)
    )
    raw_cat = call_llm_text(
        cat_prompt, expect_json=True, temperature=0.15, max_tokens=3600,
        model_override="deepseek/deepseek-v4-flash", fallback_chain=["qwen/qwen3.8-flash", "qwen/qwen3.7-flash"],
        wall_timeout=50,
    )
    cat_json = parse_llm_json(raw_cat)
    if isinstance(cat_json, dict):
        for sym, v in cat_json.items():
            su = str(sym or "").upper()
            if su in items_out and isinstance(v, dict):
                tag = str(v.get("catalyst_tag") or "TECH").upper()
                if tag not in {"EARNINGS", "FDA", "CONTRACT", "MNA", "GUIDANCE", "DILUTION", "TECH"}:
                    tag = "TECH"
                items_out[su]["catalyst_tag"] = tag
                items_out[su]["catalyst_zh"] = str(v.get("catalyst_zh") or "").strip()[:80]
                items_out[su]["dilution_note_zh"] = str(v.get("dilution_note_zh") or "").strip()[:100]
                bl = v.get("sec_preview_bullets")
                if isinstance(bl, list):
                    items_out[su]["sec_preview_bullets"] = [str(x).strip()[:90] for x in bl[:3] if str(x).strip()]

    # --- Step 2: Tri-Model Council + Red-Team Bear Case (Top 5, 3 batched calls) ---
    council_seats = [
        ("DEEPSEEK", "deepseek/deepseek-v4-pro", ["deepseek/deepseek-v4-flash", "qwen/qwen3.8-flash"]),
        ("QWEN", "qwen/qwen3.7-plus", ["qwen/qwen3.8-flash", "qwen/qwen3.7-flash"]),
        ("GLM", "z-ai/glm-5.4", ["minimax/minimax-m3.1-flash", "deepseek/deepseek-v4-flash"]),
    ]
    council_prompt = (
        "你係「T2 三核審議團」嘅獨立評審，角色係紅隊風控官。請嚴格只根據以下 5 隻候選股提供嘅客觀數字審核，"
        "絕對禁止捏造任何額外價格、營收、目標價或未提供嘅指標。"
        "嚴禁輸出任何簡體字或內地A股術語，必須 100% 使用香港繁體中文及港式美股粵語（如：細價股、大市、市場寬度、沽壓、支持位）。\n"
        "請輸出 JSON object，key 為大寫代號，value 欄位：\n"
        "- vote: 只限 'BULL'|'CAUTION'|'PASS'\n"
        "- reason_zh: 1 句地道廣東話理由（<=36字）\n"
        "- bear_case_zh: 2 句最關鍵淡友反對理由／可能失敗點（追高、止損、量能、板塊、事件、攤薄；<=85字）\n"
        "- invalidation_zh: 1 句「咩情況證明呢個 setup 失敗」（<=40字）\n"
        "候選數據：\n" + json.dumps(ctx5, ensure_ascii=False)
    )
    top5_syms = [c["ticker"] for c in ctx5]
    for seat_name, m_pri, m_fb in council_seats:
        raw_c = call_llm_text(
            council_prompt, expect_json=True, temperature=0.25, max_tokens=2800,
            model_override=m_pri, fallback_chain=m_fb, wall_timeout=60,
        )
        c_json = parse_llm_json(raw_c)
        used_m = _LLM_STATS.get("last_model") or m_pri
        if isinstance(c_json, dict):
            for sym in top5_syms:
                ent = c_json.get(sym) or c_json.get(sym.lower())
                if not isinstance(ent, dict):
                    continue
                vt = str(ent.get("vote") or "CAUTION").upper()
                if vt not in ("BULL", "CAUTION", "PASS"):
                    vt = "CAUTION"
                items_out[sym]["council_votes"].append({
                    "seat": seat_name,
                    "model": used_m,
                    "vote": vt,
                    "reason_zh": str(ent.get("reason_zh") or "").strip()[:90],
                })
                bc = str(ent.get("bear_case_zh") or "").strip()
                inv = str(ent.get("invalidation_zh") or "").strip()
                # Prefer DeepSeek-Pro / first available non-empty bear case
                if bc and (seat_name == "DEEPSEEK" or not items_out[sym]["bear_case_zh"]):
                    items_out[sym]["bear_case_zh"] = bc[:180]
                if inv and (seat_name == "DEEPSEEK" or not items_out[sym]["invalidation_zh"]):
                    items_out[sym]["invalidation_zh"] = inv[:100]

    for sym in top5_syms:
        votes = items_out[sym]["council_votes"]
        if votes:
            b_cnt = sum(1 for v in votes if v["vote"] == "BULL")
            c_cnt = sum(1 for v in votes if v["vote"] == "CAUTION")
            p_cnt = sum(1 for v in votes if v["vote"] == "PASS")
            tot = len(votes)
            if b_cnt == tot:
                v_zh = f"{b_cnt}:0 一致睇好"
            elif p_cnt >= 2:
                v_zh = f"建議略過 ({p_cnt}/{tot} PASS)"
            elif b_cnt >= 2:
                v_zh = f"{b_cnt}:{tot - b_cnt} 偏好看好"
            else:
                v_zh = f"分歧審慎 ({b_cnt}好/{c_cnt}慎/{p_cnt}過)"
            items_out[sym]["council_tally"] = {
                "bull": b_cnt, "caution": c_cnt, "pass": p_cnt, "total": tot, "verdict_zh": v_zh
            }

    # --- Step 3: Vision Chart Base Grader (1 single multimodal contact-sheet call) ---
    sheet_inputs = []
    for c in ctx5:
        bars = _safe_load_bars(c["ticker"])
        if len(bars) >= 20:
            sheet_inputs.append({"ticker": c["ticker"], "bars": bars, "pivot": c["pivot"], "stop_5d": c["stop_5d"]})
    sheet_b64 = render_candidates_contact_sheet_b64(sheet_inputs)
    if sheet_b64:
        sym_legend = ", ".join(f"{i+1}:{it['ticker']}" for i, it in enumerate(sheet_inputs))
        vis_prompt = (
            f"呢張拼圖包含 {len(sheet_inputs)} 隻美股 90 日 K 線圖（白=9EMA, 青=21EMA, 黃=50EMA, 綠虛線=Pivot, 紅虛線=5日止損，底部=成交量）。"
            f"對應編號：{sym_legend}。\n"
            "請以專業動能交易員角度評估每隻圖嘅 base 質素、收窄程度、量縮同追高風險。"
            "嚴禁輸出任何簡體字，必須 100% 使用香港繁體中文及港式粵語。\n"
            "只回傳純 JSON object，key 為大寫代號，value 欄位：\n"
            "- vision_grade: 只限 'A+'|'A'|'B'|'C'\n"
            "- chase_risk: 只限 'LOW'|'MED'|'HIGH'\n"
            "- vision_comment_zh: 1 句簡潔廣東話圖表評語（<=40字）"
        )
        raw_v = call_llm_text(
            vis_prompt, expect_json=True, temperature=0.15, max_tokens=1600,
            model_override="qwen/qwen3.7-plus", fallback_chain=["qwen/qwen3.8-flash"],
            image_data_url=sheet_b64, wall_timeout=60,
        )
        v_json = parse_llm_json(raw_v)
        if isinstance(v_json, dict):
            for it in sheet_inputs:
                sym = it["ticker"]
                ent = v_json.get(sym) or v_json.get(sym.lower())
                if not isinstance(ent, dict):
                    continue
                vg = str(ent.get("vision_grade") or "").upper()
                cr = str(ent.get("chase_risk") or "").upper()
                if vg in ("A+", "A", "B", "C"):
                    items_out[sym]["vision_grade"] = vg
                if cr in ("LOW", "MED", "HIGH"):
                    items_out[sym]["chase_risk"] = cr
                items_out[sym]["vision_comment_zh"] = str(ent.get("vision_comment_zh") or "").strip()[:100]

    return {
        "version": "6.2",
        "trade_date": trade_date,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "top5_tickers": top5_syms,
        "sec_scanned_count": len(sec_intel),
        "vision_enabled": bool(sheet_b64),
        "items": items_out,
    }


def build_weekly_ai_memo(trade_date, breadth_history, gates_out, sectors_out, paper_data, report_calls_summary, existing_memo=None):
    """Generate weekly deep strategy memo via qwen3.8-max-0902 (fallback deepseek-v4-pro / qwen3.7-plus)."""
    existing_memo = existing_memo if isinstance(existing_memo, dict) else {}
    if not has_llm_key():
        return existing_memo
    try:
        dt_obj = datetime.strptime(str(trade_date)[:10], "%Y-%m-%d").date()
        is_fri = dt_obj.weekday() == 4
    except Exception:
        is_fri = False
    age = _days_between(existing_memo.get("trade_date") or "", trade_date)
    if existing_memo.get("headline_zh") and (existing_memo.get("trade_date") == trade_date or (age < 5 and not is_fri)):
        return existing_memo

    top_sec = sorted(sectors_out or [], key=lambda x: safe_float(x.get("rel20"), 0), reverse=True)[:3]
    bot_sec = sorted(sectors_out or [], key=lambda x: safe_float(x.get("rel20"), 0))[:3]
    acc = (paper_data or {}).get("account") or {}
    payload = {
        "trade_date": trade_date,
        "recent_5d_breadth": (breadth_history or [])[-5:],
        "gate08_verdict": (gates_out or {}).get("verdict_v24") or (gates_out or {}).get("verdict"),
        "top_sectors_rel20": [{"t": x.get("ticker"), "n": x.get("name"), "r20": x.get("rel20")} for x in top_sec],
        "bot_sectors_rel20": [{"t": x.get("ticker"), "n": x.get("name"), "r20": x.get("rel20")} for x in bot_sec],
        "paper_account": {k: acc.get(k) for k in ("live_equity", "cash_pct", "ytd_pct", "max_dd_pct", "win_rate")},
        "report_calls_scorecard": (report_calls_summary or {}).get("scorecard") or {},
    }
    prompt = (
        "你係資深美股動能基金策略總監。請嚴格根據以下本週客觀數據寫一份簡潔精闢嘅【香港廣東話每週深度策略備忘】。"
        "嚴禁輸出任何簡體字或內地A股術語，必須 100% 使用香港繁體中文及港式美股粵語（如：細價股、大市、市場寬度、沽壓、支持位）。"
        "不可捏造未提供數字。只回傳純 JSON object，欄位：\n"
        "- headline_zh: 1 句本週總結標題（<=35字）\n"
        "- market_structure_zh: 2-3 句剖析大市寬度同板塊輪動（<=160字）\n"
        "- what_worked_zh: 2 句講邊類做法/點名有效（<=120字）\n"
        "- red_flags_zh: 2 句講目前最大風險或要注意位（<=120字）\n"
        "- next_week_plan_zh: 2-3 句具體執行紀律（<=150字）\n"
        "數據：\n" + json.dumps(payload, ensure_ascii=False)
    )
    raw = call_llm_text(
        prompt, expect_json=True, temperature=0.25, max_tokens=2000,
        model_override="qwen/qwen3.8-max-0902",
        fallback_chain=["deepseek/deepseek-v4-pro", "qwen/qwen3.7-plus"],
        wall_timeout=60,
    )
    parsed = parse_llm_json(raw)
    if not isinstance(parsed, dict) or not parsed.get("headline_zh"):
        return existing_memo
    return {
        "trade_date": trade_date,
        "model": _LLM_STATS.get("last_model") or "qwen/qwen3.8-max-0902",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "headline_zh": str(parsed.get("headline_zh") or "").strip()[:100],
        "market_structure_zh": str(parsed.get("market_structure_zh") or "").strip()[:400],
        "what_worked_zh": str(parsed.get("what_worked_zh") or "").strip()[:300],
        "red_flags_zh": str(parsed.get("red_flags_zh") or "").strip()[:300],
        "next_week_plan_zh": str(parsed.get("next_week_plan_zh") or "").strip()[:350],
    }


def sync_and_evaluate_report_calls(trade_date, paper_data, screener_data=None):
    """Sync new forward-looking Paper/Control calls into report_calls_ledger.json and re-score 5D/20D alpha vs SPY."""
    ledger = load_json_safe(REPORT_CALLS_FILE, {"version": "6.2", "calls": [], "by_ticker": {}, "scorecard": {}})
    if not isinstance(ledger, dict):
        ledger = {"version": "6.2", "calls": [], "by_ticker": {}, "scorecard": {}}
    calls = list(ledger.get("calls") or [])
    seen_keys = {(str(c.get("date") or ""), str(c.get("ticker") or "").upper()) for c in calls if isinstance(c, dict)}

    # Append new pending orders (public forward setups, never personal holdings) & control group WATCH/SKIP
    if isinstance(paper_data, dict):
        for po in (paper_data.get("pending_orders") or [])[:10]:
            tk = str(po.get("ticker") or "").strip().upper()
            d0 = str(po.get("plan_date") or trade_date)[:10]
            if tk and (d0, tk) not in seen_keys:
                calls.append({
                    "date": d0, "report_date": trade_date, "ticker": tk,
                    "source": "Paper_Queue", "tag": "條件單", "stance": "BULL",
                    "reason": str(po.get("setup_tag") or "Pending_Orders 突破/回踩單")[:60],
                })
                seen_keys.add((d0, tk))
        for cg in (paper_data.get("control_group") or [])[:20]:
            tk = str(cg.get("ticker") or "").strip().upper()
            d0 = str(cg.get("scan_date") or trade_date)[:10]
            dec = str(cg.get("ai_decision") or "").upper()
            if dec in ("WATCH", "SKIP") and tk and (d0, tk) not in seen_keys:
                calls.append({
                    "date": d0, "report_date": trade_date, "ticker": tk,
                    "source": "Paper_Queue", "tag": f"審計{dec}", "stance": dec,
                    "reason": str(cg.get("pass_reason") or f"Control_Queue {dec}")[:60],
                })
                seen_keys.add((d0, tk))

    spy_bars = _safe_load_bars("SPY")
    spy_idx_map = {b["time"]: i for i, b in enumerate(spy_bars)}
    c_cache = {}

    for c in calls:
        if not isinstance(c, dict):
            continue
        tk = str(c.get("ticker") or "").upper()
        if tk not in c_cache:
            c_cache[tk] = _safe_load_bars(tk)
        bars = c_cache[tk]
        d0 = str(c.get("date") or "")
        ei = None
        for i, b in enumerate(bars):
            if b["time"] >= d0:
                ei = i
                break
        if ei is None or not bars:
            c.setdefault("status", "NO_CANDLE")
            continue
        e_px = float(bars[ei]["close"])
        a_date = bars[ei]["time"]
        elapsed = (len(bars) - 1) - ei
        si = spy_idx_map.get(a_date)

        def _wret(bl, i0, off):
            if i0 is None or i0 + off >= len(bl):
                return None
            p0, p1 = float(bl[i0]["close"]), float(bl[i0 + off]["close"])
            return round((p1 / p0 - 1.0) * 100.0, 2) if p0 > 0 else None

        r5, r20 = _wret(bars, ei, 5), _wret(bars, ei, 20)
        s5, s20 = _wret(spy_bars, si, 5), _wret(spy_bars, si, 20)
        a5 = round(r5 - s5, 2) if (r5 is not None and s5 is not None) else None
        a20 = round(r20 - s20, 2) if (r20 is not None and s20 is not None) else None
        rnow = round((float(bars[-1]["close"]) / e_px - 1.0) * 100.0, 2) if (elapsed >= 1 and e_px > 0) else 0.0
        snow = None
        if elapsed >= 1 and si is not None:
            s_end = min(len(spy_bars) - 1, si + elapsed)
            snow = round((float(spy_bars[s_end]["close"]) / float(spy_bars[si]["close"]) - 1.0) * 100.0, 2)
        anow = round(rnow - snow, 2) if snow is not None else None
        stance = str(c.get("stance") or "BULL").upper()
        c.update({
            "anchor_date": a_date, "entry_close": round(e_px, 2), "days_elapsed": elapsed,
            "ret_5d_pct": r5, "ret_20d_pct": r20, "spy_5d_pct": s5, "spy_20d_pct": s20,
            "alpha_5d_pct": a5, "alpha_20d_pct": a20, "ret_now_pct": rnow, "alpha_now_pct": anow,
            "hit_5d": ((a5 if a5 is not None else r5) > 0) if (r5 is not None and stance == "BULL") else ((r5 < 0) if (r5 is not None and stance in ("SKIP", "AVOID")) else None),
            "hit_20d": ((a20 if a20 is not None else r20) > 0) if (r20 is not None and stance == "BULL") else ((r20 < 0) if (r20 is not None and stance in ("SKIP", "AVOID")) else None),
            "status": "COMPLETED_20D" if elapsed >= 20 else ("COMPLETED_5D" if elapsed >= 5 else "TRACKING"),
        })

    def _sb(rows):
        r5 = [x for x in rows if x.get("ret_5d_pct") is not None]
        r20 = [x for x in rows if x.get("ret_20d_pct") is not None]
        h5 = [x for x in r5 if x.get("hit_5d") is not None]
        h20 = [x for x in r20 if x.get("hit_20d") is not None]
        mtm = [x for x in rows if x.get("status") != "NO_CANDLE" and int(x.get("days_elapsed") or 0) >= 1 and x.get("ret_now_pct") is not None]
        a5s = [x["alpha_5d_pct"] for x in r5 if x.get("alpha_5d_pct") is not None]
        a20s = [x["alpha_20d_pct"] for x in r20 if x.get("alpha_20d_pct") is not None]
        anows = [x["alpha_now_pct"] for x in mtm if x.get("alpha_now_pct") is not None]
        return {
            "total": len(rows), "n_5d": len(r5),
            "avg_ret_5d_pct": round(sum(x["ret_5d_pct"] for x in r5) / len(r5), 2) if r5 else None,
            "avg_alpha_5d_pct": round(sum(a5s) / len(a5s), 2) if a5s else None,
            "hit_5d_pct": round(sum(1 for x in h5 if x["hit_5d"]) / len(h5) * 100.0, 1) if h5 else None,
            "n_20d": len(r20),
            "avg_ret_20d_pct": round(sum(x["ret_20d_pct"] for x in r20) / len(r20), 2) if r20 else None,
            "avg_alpha_20d_pct": round(sum(a20s) / len(a20s), 2) if a20s else None,
            "hit_20d_pct": round(sum(1 for x in h20 if x["hit_20d"]) / len(h20) * 100.0, 1) if h20 else None,
            "n_mtm": len(mtm),
            "avg_ret_now_pct": round(sum(x["ret_now_pct"] for x in mtm) / len(mtm), 2) if mtm else None,
            "avg_alpha_now_pct": round(sum(anows) / len(anows), 2) if anows else None,
        }

    bull_r = [x for x in calls if x.get("stance") == "BULL"]
    mtm_bull = [x for x in bull_r if x.get("status") != "NO_CANDLE" and int(x.get("days_elapsed") or 0) >= 1 and x.get("ret_now_pct") is not None]
    ranked = sorted(mtm_bull, key=lambda x: (x["alpha_5d_pct"] if x.get("alpha_5d_pct") is not None else (x["alpha_now_pct"] if x.get("alpha_now_pct") is not None else x["ret_now_pct"])), reverse=True)
    by_ticker = {}
    for x in sorted(calls, key=lambda z: str(z.get("date") or "")):
        tk = str(x.get("ticker") or "").upper()
        if tk:
            by_ticker[tk] = {
                "date": x.get("date"), "stance": x.get("stance"), "tag": x.get("tag"),
                "source": x.get("source"), "alpha_5d_pct": x.get("alpha_5d_pct"),
                "alpha_now_pct": x.get("alpha_now_pct"), "ret_now_pct": x.get("ret_now_pct"),
                "days_elapsed": x.get("days_elapsed"),
            }
    scorecard = {
        "total_calls": len(calls),
        "bull": _sb(bull_r),
        "watch": _sb([x for x in calls if x.get("stance") == "WATCH"]),
        "skip_avoid": _sb([x for x in calls if x.get("stance") in ("SKIP", "AVOID")]),
        "best_calls": [{"date": x["date"], "ticker": x["ticker"], "tag": x["tag"], "ret_pct": x.get("ret_5d_pct") if x.get("ret_5d_pct") is not None else x.get("ret_now_pct"), "alpha_pct": x.get("alpha_5d_pct") if x.get("alpha_5d_pct") is not None else x.get("alpha_now_pct")} for x in ranked[:3]],
        "worst_calls": [{"date": x["date"], "ticker": x["ticker"], "tag": x["tag"], "ret_pct": x.get("ret_5d_pct") if x.get("ret_5d_pct") is not None else x.get("ret_now_pct"), "alpha_pct": x.get("alpha_5d_pct") if x.get("alpha_5d_pct") is not None else x.get("alpha_now_pct")} for x in ranked[-3:][::-1]],
    }
    calls_sorted = sorted(calls, key=lambda x: (str(x.get("date") or ""), str(x.get("ticker") or "")), reverse=True)
    ledger.update({
        "version": "6.2",
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scorecard": scorecard,
        "by_ticker": by_ticker,
        "calls": calls_sorted,
    })
    with open(REPORT_CALLS_FILE, "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=2)
    return {
        "updated_at": ledger["updated_at"],
        "reports_scanned": ledger.get("reports_scanned") or 0,
        "scorecard": scorecard,
        "by_ticker": by_ticker,
        "recent_calls": calls_sorted[:60],
    }


COLUMNS_V63 = [
    "tk", "name", "sec", "ind", "px", "dv_m",
    "r1", "r5", "r21", "r63", "r126",
    "rs", "rs1m", "rs3m", "rs6m", "mrank", "mrank_d5",
    "d_e10", "d_s20", "d_e21", "d_s50", "d_s200",
    "ext10_adr", "ext10_atr", "ext20_atr",
    "adr", "atr_r", "vcp", "t3d", "v5v20", "rvol", "dcr",
    "d_piv", "d_52h", "piv", "stop5d",
    "flags", "track", "earn_d",
]

_SKIP_UNIVERSE_ETFS = {
    "SPY", "QQQ", "IWM", "DIA", "RSP", "VOO", "MAGS", "TLT", "HYG", "SMH", "SOXX", "IGV",
    "XLK", "XLC", "XLY", "XLI", "XLF", "XLV", "XLE", "XLB", "XLRE", "XLU", "XLP",
    "UVXY", "VXX", "SQQQ", "TQQQ", "SH", "PSQ", "GLD", "SLV", "USO", "UNG", "UUP",
    "IEF", "GDX", "GDXJ", "SIL", "SILJ", "URA", "XBI", "XHB", "XRT", "KRE", "ARKK",
    "EEM", "EWZ", "FXI", "KWEB", "VTI", "SOXL", "SOXS", "SPXL", "SPXS", "TNA", "TZA",
    "LABU", "LABD", "VIXY", "TMF", "TMV", "SGOV", "BIL", "BND", "LQD", "JNK",
}


def _v63_pct_rank_vec(arr, valid_mask, np_mod):
    out = np_mod.full(arr.shape, np_mod.nan, dtype=np_mod.float64)
    idx = np_mod.where(valid_mask & np_mod.isfinite(arr))[0]
    if idx.size == 0:
        return out
    vals = arr[idx]
    if idx.size == 1:
        out[idx[0]] = 50.0
        return out
    order = np_mod.argsort(vals, kind="mergesort")
    ranks = np_mod.empty(idx.size, dtype=np_mod.float64)
    ranks[order] = np_mod.arange(idx.size, dtype=np_mod.float64) / (idx.size - 1) * 99.0
    out[idx] = ranks
    return out


def _v63_zscore_win(arr, valid_mask, np_mod):
    out = np_mod.zeros(arr.shape, dtype=np_mod.float64)
    m = valid_mask & np_mod.isfinite(arr)
    if m.sum() < 5:
        return out
    vals = arr[m]
    mu = float(np_mod.mean(vals))
    sd = float(np_mod.std(vals))
    if sd <= 1e-8:
        return out
    out[m] = np_mod.clip((vals - mu) / sd, -3.0, 3.0)
    return out


def _v63_days_to_earnings(ne_str, trade_date_str):
    s = str(ne_str or "").strip()[:10]
    td = str(trade_date_str or "").strip()[:10]
    if len(s) != 10 or len(td) != 10:
        return None
    try:
        dt_ne = datetime.strptime(s, "%Y-%m-%d").date()
        dt_td = datetime.strptime(td, "%Y-%m-%d").date()
        diff = (dt_ne - dt_td).days
        return int(diff) if -1 <= diff <= 365 else None
    except Exception:
        return None


def _v63_enrich_row_meta(row, cand_map, ticker_meta, wiki_tickers, ind_sec_map, trade_date):
    sym = str(row[0] or "").upper()
    cm_row = cand_map.get(sym) or {}
    tm_row = ticker_meta.get(sym) if isinstance(ticker_meta.get(sym), dict) else {}
    wk_row = wiki_tickers.get(sym) if isinstance(wiki_tickers.get(sym), dict) else {}
    im = ind_sec_map.get(sym)
    if not row[1]:
        row[1] = str(cm_row.get("Company_Name") or tm_row.get("name") or wk_row.get("n") or "")[:36]
    if not row[2] and isinstance(im, list) and len(im) >= 1:
        row[2] = str(im[0] or "")
    if not row[2]:
        row[2] = str(tm_row.get("industry") or wk_row.get("s") or "")
    if not row[3] and isinstance(im, list) and len(im) >= 2:
        row[3] = str(im[1] or "")
    if not row[3]:
        row[3] = str(tm_row.get("sub_industry") or wk_row.get("sub") or "")
    if not row[37]:
        row[37] = str(cm_row.get("Primary_Track") or cm_row.get("Tight_Pattern") or "")
    if row[38] is None:
        ed_raw = cm_row.get("Days_To_Earnings")
        if ed_raw is not None and str(ed_raw).strip() not in ("", "None", "nan"):
            try:
                row[38] = int(float(ed_raw))
            except Exception:
                row[38] = None
        else:
            ne = tm_row.get("next_earnings") or wk_row.get("ne") or ""
            row[38] = _v63_days_to_earnings(ne, trade_date)
    return row


def _compute_universe_screener_from_mats(
    dates, syms, C, H, L, V, source_label,
    ind_sec_map, cand_map, ticker_meta, wiki_tickers,
    min_price=5.0, min_dv_m=8.0,
):
    import numpy as np
    import pandas as pd

    n_dates, n_syms = C.shape
    trade_date = str(dates[-1])[:10]
    close_df = pd.DataFrame(C, index=dates, columns=syms)
    vol_df = pd.DataFrame(V, index=dates, columns=syms)

    ema10_df = close_df.ewm(span=10, adjust=False, min_periods=10).mean()
    ema21_df = close_df.ewm(span=21, adjust=False, min_periods=21).mean()
    sma20_df = close_df.rolling(20, min_periods=15).mean()
    sma50_df = close_df.rolling(50, min_periods=35).mean()
    sma200_df = close_df.rolling(200, min_periods=150).mean()
    vol20_df = vol_df.rolling(20, min_periods=15).mean()
    vol5_df = vol_df.rolling(5, min_periods=4).mean()
    dv20_df = (close_df * vol_df).rolling(20, min_periods=15).mean()

    prev_c = np.vstack([np.full((1, n_syms), np.nan), C[:-1]])
    with np.errstate(divide="ignore", invalid="ignore"):
        tr = np.fmax(H - L, np.fmax(np.abs(H - prev_c), np.abs(L - prev_c)))
        dr_pct = np.where((L > 0) & np.isfinite(H) & np.isfinite(L), (H / L - 1.0) * 100.0, np.nan)
    tr_df = pd.DataFrame(tr, index=dates, columns=syms)
    dr_df = pd.DataFrame(dr_pct, index=dates, columns=syms)
    atr5_df = tr_df.rolling(5, min_periods=4).mean()
    atr14_df = tr_df.rolling(14, min_periods=10).mean()
    atr20_df = tr_df.rolling(20, min_periods=15).mean()
    adr20_df = dr_df.rolling(20, min_periods=12).mean()

    c_now, h_now, l_now, v_now = C[-1], H[-1], L[-1], V[-1]
    e10 = ema10_df.iloc[-1].to_numpy(dtype=np.float64)
    e21 = ema21_df.iloc[-1].to_numpy(dtype=np.float64)
    s20 = sma20_df.iloc[-1].to_numpy(dtype=np.float64)
    s50 = sma50_df.iloc[-1].to_numpy(dtype=np.float64)
    s200 = sma200_df.iloc[-1].to_numpy(dtype=np.float64)
    s200_p20 = sma200_df.iloc[-21].to_numpy(dtype=np.float64) if n_dates >= 21 else s200
    v20 = vol20_df.iloc[-1].to_numpy(dtype=np.float64)
    v5 = vol5_df.iloc[-1].to_numpy(dtype=np.float64)
    dv_m = dv20_df.iloc[-1].to_numpy(dtype=np.float64) / 1e6
    atr5 = atr5_df.iloc[-1].to_numpy(dtype=np.float64)
    atr14 = atr14_df.iloc[-1].to_numpy(dtype=np.float64)
    atr20 = atr20_df.iloc[-1].to_numpy(dtype=np.float64)
    adr20 = adr20_df.iloc[-1].to_numpy(dtype=np.float64)

    def _ret_at(end_i, lb):
        if end_i - lb < 0:
            return np.full(n_syms, np.nan)
        base, cur = C[end_i - lb], C[end_i]
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where((base > 0) & np.isfinite(base) & np.isfinite(cur), (cur / base - 1.0) * 100.0, np.nan)

    r1 = _ret_at(n_dates - 1, 1)
    r5 = _ret_at(n_dates - 1, 5)
    r21 = _ret_at(n_dates - 1, 21)
    r63 = _ret_at(n_dates - 1, 63)
    r126 = _ret_at(n_dates - 1, 126)

    rank_mask = np.isfinite(c_now) & (c_now >= 1.0)
    rs1m = _v63_pct_rank_vec(r21, rank_mask, np)
    rs3m = _v63_pct_rank_vec(r63, rank_mask, np)
    rs6m = _v63_pct_rank_vec(r126, rank_mask, np)

    with np.errstate(divide="ignore", invalid="ignore"):
        comp_ret = (
            0.40 * np.nan_to_num(r63, nan=0.0)
            + 0.25 * np.nan_to_num(r21, nan=0.0)
            + 0.20 * np.nan_to_num(r126, nan=0.0)
            + 0.15 * np.nan_to_num(r5, nan=0.0)
        )
        comp_ret[~(rank_mask & (np.isfinite(r21) | np.isfinite(r63)))] = np.nan
    rs_comp = _v63_pct_rank_vec(comp_ret, rank_mask, np)

    def _mrank_at(end_i):
        if end_i < 22:
            return np.full(n_syms, np.nan)
        ci = C[end_i]
        m_i = np.isfinite(ci) & (ci >= 1.0)
        e10_i = ema10_df.iloc[end_i].to_numpy(dtype=np.float64)
        e21_i = ema21_df.iloc[end_i].to_numpy(dtype=np.float64)
        s50_i = sma50_df.iloc[end_i].to_numpy(dtype=np.float64)
        atr14_i = atr14_df.iloc[end_i].to_numpy(dtype=np.float64)
        e10_p5 = ema10_df.iloc[end_i - 5].to_numpy(dtype=np.float64) if end_i >= 5 else e10_i
        e21_p5 = ema21_df.iloc[end_i - 5].to_numpy(dtype=np.float64) if end_i >= 5 else e21_i
        with np.errstate(divide="ignore", invalid="ignore"):
            stack = (ci > e10_i).astype(float) + (e10_i > e21_i).astype(float) + (e21_i > s50_i).astype(float)
            slp10 = np.where(atr14_i > 0, (e10_i - e10_p5) / atr14_i, 0.0)
            slp21 = np.where(atr14_i > 0, (e21_i - e21_p5) / atr14_i, 0.0)
            s_trend = 0.5 * stack + 0.3 * slp10 + 0.2 * slp21
            r5_i = _ret_at(end_i, 5)
            r10_i = _ret_at(end_i, 10)
            r21_i = _ret_at(end_i, 21)
            s_rs = 0.6 * np.nan_to_num(r10_i, nan=0.0) + 0.4 * np.nan_to_num(r21_i, nan=0.0)
            h20_i = np.nanmax(H[max(0, end_i - 19): end_i + 1], axis=0)
            l20_i = np.nanmin(L[max(0, end_i - 19): end_i + 1], axis=0)
            pos20 = np.where((h20_i - l20_i) > 0, (ci - l20_i) / (h20_i - l20_i), 0.5)
            s_mom = 0.4 * np.nan_to_num(r5_i, nan=0.0) + 0.4 * np.nan_to_num(r21_i, nan=0.0) + 0.2 * pos20 * 10.0
            w_start = max(1, end_i - 9)
            up_m = C[w_start: end_i + 1] > C[w_start - 1: end_i]
            dn_m = C[w_start: end_i + 1] < C[w_start - 1: end_i]
            vw = np.nan_to_num(V[w_start: end_i + 1], nan=0.0)
            up_v = (vw * up_m).sum(axis=0)
            dn_v = (vw * dn_m).sum(axis=0)
            ud_log = np.log((up_v + 1.0) / (dn_v + 1.0))
            hi52_i = np.nanmax(H[max(0, end_i - 251): end_i + 1], axis=0)
            dd52_i = np.where(hi52_i > 0, (ci / hi52_i - 1.0) * 100.0, -30.0)
            s_vol = 0.65 * ud_log + 0.35 * (dd52_i / 15.0)
        raw = (
            0.30 * _v63_zscore_win(s_trend, m_i, np)
            + 0.30 * _v63_zscore_win(s_rs, m_i, np)
            + 0.20 * _v63_zscore_win(s_mom, m_i, np)
            + 0.20 * _v63_zscore_win(s_vol, m_i, np)
        )
        return _v63_pct_rank_vec(raw, m_i, np)

    mrank = _mrank_at(n_dates - 1)
    mrank_p5 = _mrank_at(n_dates - 6) if n_dates >= 28 else np.full(n_syms, np.nan)

    prior20_hi = np.nanmax(H[max(0, n_dates - 21): max(1, n_dates - 1)], axis=0) if n_dates >= 2 else h_now
    hi20 = np.nanmax(H[max(0, n_dates - 20):], axis=0)
    hi52 = np.nanmax(H[max(0, n_dates - 252):], axis=0)
    piv_5d = np.nanmax(H[max(0, n_dates - 5):], axis=0)
    sw5_lo = np.nanmin(L[max(0, n_dates - 5):], axis=0)
    prev5_lo = np.nanmin(L[max(0, n_dates - 10): max(1, n_dates - 5)], axis=0) if n_dates >= 10 else sw5_lo
    c3 = C[max(0, n_dates - 3):]
    prev_h = H[-2] if n_dates >= 2 else h_now
    prev_l = L[-2] if n_dates >= 2 else l_now
    ranges_7 = H[max(0, n_dates - 7):] - L[max(0, n_dates - 7):]

    pp_start = max(1, n_dates - 11)
    pp_dn_m = C[pp_start: n_dates - 1] < C[pp_start - 1: n_dates - 2] if n_dates >= 3 else np.zeros((0, n_syms), dtype=bool)
    pp_v_slice = np.nan_to_num(V[pp_start: n_dates - 1], nan=0.0) if n_dates >= 3 else np.zeros((0, n_syms))
    max_dn_v10 = (pp_v_slice * pp_dn_m).max(axis=0) if pp_v_slice.shape[0] > 0 else np.zeros(n_syms)

    ret5_w = np.zeros_like(C[max(0, n_dates - 5):])
    if n_dates >= 6:
        with np.errstate(divide="ignore", invalid="ignore"):
            ret5_w = np.abs(np.where(C[-6:-1] > 0, (C[-5:] / C[-6:-1] - 1.0) * 100.0, 99.0))
    rng5_pct_w = dr_pct[max(0, n_dates - 5):]
    adr_b = np.where(np.isfinite(adr20) & (adr20 > 0.1), adr20, 4.0)
    quiet5 = ((ret5_w <= 1.5) | (rng5_pct_w <= 0.65 * adr_b)).sum(axis=0)

    def _rf(val, nd=1):
        return round(float(val), nd) if (val is not None and np.isfinite(val)) else None

    rows = []
    for j, sym in enumerate(syms):
        px = float(c_now[j]) if np.isfinite(c_now[j]) else 0.0
        dv = float(dv_m[j]) if np.isfinite(dv_m[j]) else 0.0
        is_cand = sym in cand_map
        if not ((px >= min_price and dv >= min_dv_m) or is_cand):
            continue
        if px <= 0:
            continue

        adr_j = float(adr20[j]) if np.isfinite(adr20[j]) and adr20[j] > 0.1 else 3.5
        adr_dol = max(px * adr_j / 100.0, 1e-4)
        a5 = float(atr5[j]) if np.isfinite(atr5[j]) else np.nan
        a14 = float(atr14[j]) if np.isfinite(atr14[j]) and atr14[j] > 1e-4 else adr_dol
        a20 = float(atr20[j]) if np.isfinite(atr20[j]) and atr20[j] > 1e-4 else a14
        atr_r = (a5 / a20) if (np.isfinite(a5) and a20 > 1e-4) else 1.0

        d_e10 = (px / e10[j] - 1.0) * 100.0 if np.isfinite(e10[j]) and e10[j] > 0 else np.nan
        d_s20 = (px / s20[j] - 1.0) * 100.0 if np.isfinite(s20[j]) and s20[j] > 0 else np.nan
        d_e21 = (px / e21[j] - 1.0) * 100.0 if np.isfinite(e21[j]) and e21[j] > 0 else np.nan
        d_s50 = (px / s50[j] - 1.0) * 100.0 if np.isfinite(s50[j]) and s50[j] > 0 else np.nan
        d_s200 = (px / s200[j] - 1.0) * 100.0 if np.isfinite(s200[j]) and s200[j] > 0 else np.nan

        ext10_adr = (px - e10[j]) / adr_dol if np.isfinite(e10[j]) else np.nan
        ext10_atr = (px - e10[j]) / a14 if np.isfinite(e10[j]) else np.nan
        ext20_atr = (px - e21[j]) / a14 if np.isfinite(e21[j]) else np.nan

        rvol = (v_now[j] / v20[j]) if (np.isfinite(v_now[j]) and np.isfinite(v20[j]) and v20[j] > 0) else 1.0
        v5v20 = (v5[j] / v20[j]) if (np.isfinite(v5[j]) and np.isfinite(v20[j]) and v20[j] > 0) else 1.0
        dcr = ((px - l_now[j]) / (h_now[j] - l_now[j]) * 100.0) if (np.isfinite(h_now[j]) and np.isfinite(l_now[j]) and h_now[j] > l_now[j]) else 50.0

        c3_j = c3[:, j]
        c3_v = c3_j[np.isfinite(c3_j)]
        t3d = ((np.max(c3_v) - np.min(c3_v)) / px * 100.0) if c3_v.size >= 2 else 9.9
        m5_j = float(np.nanmean(rng5_pct_w[:, j])) if np.isfinite(rng5_pct_w[:, j]).any() else adr_j

        is_in = bool(np.isfinite(h_now[j]) and np.isfinite(l_now[j]) and np.isfinite(prev_h[j]) and np.isfinite(prev_l[j]) and h_now[j] <= prev_h[j] and l_now[j] >= prev_l[j])
        nr7 = False
        if ranges_7.shape[0] >= 7 and np.isfinite(ranges_7[:, j]).all():
            nr7 = bool(ranges_7[-1, j] <= float(np.min(ranges_7[:, j])) * (1.0 + 1e-6))
        is_hl = bool(np.isfinite(sw5_lo[j]) and np.isfinite(prev5_lo[j]) and sw5_lo[j] >= prev5_lo[j] * 0.99)
        is_pp = bool(np.isfinite(r1[j]) and r1[j] > 0 and max_dn_v10[j] > 0 and v_now[j] > max_dn_v10[j])
        is_stk = bool(np.isfinite(e10[j]) and np.isfinite(e21[j]) and np.isfinite(s50[j]) and px > e10[j] > e21[j] > s50[j])
        is_s2 = bool(np.isfinite(s50[j]) and np.isfinite(s200[j]) and px > s50[j] > s200[j] and s200[j] >= (s200_p20[j] if np.isfinite(s200_p20[j]) else s200[j]) * 0.998)
        is_brk = bool(np.isfinite(prior20_hi[j]) and px > prior20_hi[j] and rvol >= 1.5 and dcr >= 65.0)

        piv_val = float(prev_h[j]) if (is_in and np.isfinite(prev_h[j]) and prev_h[j] > 0) else (float(piv_5d[j]) if np.isfinite(piv_5d[j]) else px)
        d_piv = (px / piv_val - 1.0) * 100.0 if piv_val > 0 else 0.0
        d_52h = (px / hi52[j] - 1.0) * 100.0 if np.isfinite(hi52[j]) and hi52[j] > 0 else 0.0
        stop5d = float(sw5_lo[j]) if np.isfinite(sw5_lo[j]) and sw5_lo[j] > 0 else round(px * 0.95, 2)

        sc_t = (18 if atr_r <= 0.55 else (15 if atr_r <= 0.68 else (12 if atr_r <= 0.78 else (7 if atr_r <= 0.88 else max(0, int(round((1.0 - atr_r) * 25)))))))
        r5_ar = m5_j / max(0.5, adr_j)
        sc_t += (12 if r5_ar <= 0.55 else (9 if r5_ar <= 0.70 else (5 if r5_ar <= 0.85 else 0)))
        t3_ar = t3d / max(0.5, adr_j)
        sc_t += (7 if t3_ar <= 0.35 else (5 if t3_ar <= 0.55 else (3 if t3_ar <= 0.75 else 0)))
        if is_in or nr7:
            sc_t += 3
        sc_t = min(40, sc_t)

        sc_v = (22 if v5v20 <= 0.55 else (17 if v5v20 <= 0.70 else (11 if v5v20 <= 0.85 else (5 if v5v20 <= 0.98 else 0))))
        q5_j = int(quiet5[j])
        sc_v += (13 if q5_j >= 4 else (9 if q5_j == 3 else (5 if q5_j == 2 else 0)))
        sc_v = min(35, sc_v)

        hi20_j = float(hi20[j]) if np.isfinite(hi20[j]) and hi20[j] > 0 else px
        off20 = max(0.0, (hi20_j - px) / hi20_j * 100.0)
        sc_p = (5 if (np.isfinite(e21[j]) and px > e21[j]) else 0) + (5 if (np.isfinite(e21[j]) and np.isfinite(s50[j]) and e21[j] > s50[j]) else 0)
        sc_p += (15 if off20 <= 2.5 else (12 if off20 <= 5.0 else (8 if off20 <= 8.0 else (4 if off20 <= 12.0 else 0))))
        sc_p = min(25, sc_p)
        vcp_score = int(sc_t + sc_v + sc_p)

        flag_parts = []
        if is_in: flag_parts.append("IN")
        if nr7: flag_parts.append("NR7")
        if is_pp: flag_parts.append("PP")
        if is_hl: flag_parts.append("HL")
        if is_stk: flag_parts.append("STK")
        if is_s2: flag_parts.append("S2")
        if is_brk: flag_parts.append("BRK")
        if is_s2 and t3d <= min(2.5, 0.55 * adr_j) and np.isfinite(ext10_adr) and abs(ext10_adr) <= 0.90:
            flag_parts.append("SHLF")
        if vcp_score >= 70 and atr_r <= 0.85 and v5v20 <= 0.90:
            flag_parts.append("VCP")

        mr_d5 = (mrank[j] - mrank_p5[j]) if (np.isfinite(mrank[j]) and np.isfinite(mrank_p5[j])) else None
        row = [
            sym, "", "", "", _rf(px, 2), _rf(dv, 1),
            _rf(r1[j], 2), _rf(r5[j], 1), _rf(r21[j], 1), _rf(r63[j], 1), _rf(r126[j], 1),
            int(round(rs_comp[j])) if np.isfinite(rs_comp[j]) else None,
            int(round(rs1m[j])) if np.isfinite(rs1m[j]) else None,
            int(round(rs3m[j])) if np.isfinite(rs3m[j]) else None,
            int(round(rs6m[j])) if np.isfinite(rs6m[j]) else None,
            _rf(mrank[j], 1), _rf(mr_d5, 1),
            _rf(d_e10, 2), _rf(d_s20, 2), _rf(d_e21, 2), _rf(d_s50, 2), _rf(d_s200, 2),
            _rf(ext10_adr, 2), _rf(ext10_atr, 2), _rf(ext20_atr, 2),
            _rf(adr_j, 2), _rf(atr_r, 2), vcp_score, _rf(t3d, 2), _rf(v5v20, 2), _rf(rvol, 2), _rf(dcr, 0),
            _rf(d_piv, 2), _rf(d_52h, 1), _rf(piv_val, 2), _rf(stop5d, 2),
            ",".join(flag_parts), "", None,
        ]
        _v63_enrich_row_meta(row, cand_map, ticker_meta, wiki_tickers, ind_sec_map, trade_date)
        rows.append(row)

    rows.sort(key=lambda r: (r[11] if r[11] is not None else -1, r[5] if r[5] is not None else 0), reverse=True)
    return {
        "version": "6.3",
        "source": source_label,
        "trade_date": trade_date,
        "universe_ranked": int(rank_mask.sum()),
        "count": len(rows),
        "cols": list(COLUMNS_V63),
        "rows": rows,
    }


def build_universe_screener_payload(
    spy_bars, grouped_cache, trade_date, screener_data, ticker_meta,
    screener_uni_pop=None,
):
    """
    V6.3 full-market TradingView-style screener JSON builder.
    Order: (1) SSOT from screener_data, (2) same-day disk cache reuse,
           (3) live Massive grouped 255D concurrent fetch, (4) local candles fallback.
    """
    t0 = time.time()
    ind_sec_map = load_json_safe(INDUSTRY_SECTOR_MAP_FILE, {})
    if not isinstance(ind_sec_map, dict):
        ind_sec_map = {}
    wiki_raw = load_json_safe(TICKER_WIKI_FILE, {})
    wiki_tickers = (wiki_raw.get("tickers") or {}) if isinstance(wiki_raw, dict) else {}
    tmeta = ticker_meta if isinstance(ticker_meta, dict) else {}
    cand_map = {}
    if isinstance(screener_data, dict):
        for r in (screener_data.get("candidates") or screener_data.get("Candidates") or []):
            tk = str(r.get("Ticker") or "").strip().upper()
            if tk:
                cand_map[tk] = r

    # Path 1: SSOT from private screener repo
    if (
        isinstance(screener_uni_pop, dict)
        and isinstance(screener_uni_pop.get("rows"), list)
        and len(screener_uni_pop["rows"]) >= 500
        and str(screener_uni_pop.get("trade_date") or "")[:10] == str(trade_date)[:10]
        and screener_uni_pop.get("cols") == COLUMNS_V63
    ):
        for row in screener_uni_pop["rows"]:
            if isinstance(row, list) and len(row) == len(COLUMNS_V63):
                _v63_enrich_row_meta(row, cand_map, tmeta, wiki_tickers, ind_sec_map, trade_date)
        screener_uni_pop["source"] = "screener_ssot"
        screener_uni_pop["count"] = len(screener_uni_pop["rows"])
        with open(UNIVERSE_SCREENER_FILE, "w", encoding="utf-8") as f:
            json.dump(screener_uni_pop, f, ensure_ascii=False, separators=(",", ":"))
        print(f"UniverseScreener V6.3 [SSOT]: count={screener_uni_pop['count']} ({time.time()-t0:.2f}s)")
        return screener_uni_pop["count"]

    # Path 2: Cache reuse on same trade_date
    cached = load_json_safe(UNIVERSE_SCREENER_FILE, None)
    if (
        isinstance(cached, dict)
        and str(cached.get("trade_date") or "")[:10] == str(trade_date)[:10]
        and int(cached.get("count") or 0) >= 800
        and cached.get("cols") == COLUMNS_V63
        and cached.get("source") in ("screener_ssot", "massive_grouped_252d")
        and isinstance(cached.get("rows"), list)
    ):
        for row in cached["rows"]:
            if isinstance(row, list) and len(row) == len(COLUMNS_V63):
                _v63_enrich_row_meta(row, cand_map, tmeta, wiki_tickers, ind_sec_map, trade_date)
        cached["count"] = len(cached["rows"])
        with open(UNIVERSE_SCREENER_FILE, "w", encoding="utf-8") as f:
            json.dump(cached, f, ensure_ascii=False, separators=(",", ":"))
        print(f"UniverseScreener V6.3 [CACHE]: count={cached['count']} src={cached.get('source')} ({time.time()-t0:.2f}s)")
        return cached["count"]

    def _is_eligible_sym(sym):
        if not sym or sym in _SKIP_UNIVERSE_ETFS or sym in _FUTURES_SKIP_SET:
            return False
        if sym in ind_sec_map:
            return True
        return sym.isalpha() and 1 <= len(sym) <= 4

    # Path 3: Live Massive Grouped 255D builder
    if API_KEY and isinstance(spy_bars, list) and len(spy_bars) >= 200:
        import numpy as np
        from concurrent.futures import ThreadPoolExecutor, as_completed

        target_dates = sorted({
            datetime.fromtimestamp(b["t"] / 1000, timezone.utc).strftime("%Y-%m-%d")
            for b in spy_bars[-255:]
        })
        day_compact = {}
        gc = grouped_cache if isinstance(grouped_cache, dict) else {}
        missing_dates = []
        for d in target_dates:
            existing_d = gc.get(d)
            if isinstance(existing_d, dict) and len(existing_d) > 500:
                m = {}
                for sym, r in existing_d.items():
                    if _is_eligible_sym(sym) and r.get("c") is not None:
                        m[sym] = (
                            float(r.get("h") or r["c"]),
                            float(r.get("l") or r["c"]),
                            float(r["c"]),
                            float(r.get("v") or 0.0),
                        )
                day_compact[d] = m
            else:
                missing_dates.append(d)

        def _fetch_grouped_day(d_str):
            u = f"{BASE_URL}/v2/aggs/grouped/locale/us/market/stocks/{d_str}?adjusted=true&apiKey={API_KEY}"
            last_err = None
            for attempt in range(3):
                try:
                    rows = http_json(u, timeout=25).get("results", []) or []
                    m = {}
                    for r in rows:
                        sym = r.get("T")
                        c = r.get("c")
                        if not sym or c is None or not _is_eligible_sym(sym):
                            continue
                        cf = float(c)
                        if cf <= 0:
                            continue
                        m[sym] = (
                            float(r.get("h") or cf),
                            float(r.get("l") or cf),
                            cf,
                            float(r.get("v") or 0.0),
                        )
                    return d_str, m, None
                except Exception as exc:
                    last_err = exc
                    if attempt < 2:
                        time.sleep(0.8 * (attempt + 1))
            return d_str, {}, str(last_err)

        fetched_ok = 0
        fail_cnt = 0
        if missing_dates:
            t_fetch = time.time()
            with ThreadPoolExecutor(max_workers=8) as ex:
                futs = [ex.submit(_fetch_grouped_day, d) for d in missing_dates]
                for fut in as_completed(futs):
                    d_str, m, err = fut.result()
                    if m:
                        day_compact[d_str] = m
                        fetched_ok += 1
                    else:
                        fail_cnt += 1
            print(
                f"UniverseScreener V6.3 [MASSIVE]: fetched={fetched_ok}/{len(missing_dates)} "
                f"(cached={len(target_dates)-len(missing_dates)}, fail={fail_cnt}) in {time.time()-t_fetch:.1f}s"
            )

        valid_dates = sorted(d for d, m in day_compact.items() if len(m) > 500)
        if len(valid_dates) >= 40:
            last_m = day_compact[valid_dates[-1]]
            syms = sorted(sym for sym, tup in last_m.items() if tup[2] >= 1.0 or sym in cand_map)
            sym_idx = {s: i for i, s in enumerate(syms)}
            n_d, n_s = len(valid_dates), len(syms)
            C = np.full((n_d, n_s), np.nan, dtype=np.float64)
            H = np.full((n_d, n_s), np.nan, dtype=np.float64)
            L = np.full((n_d, n_s), np.nan, dtype=np.float64)
            V = np.full((n_d, n_s), np.nan, dtype=np.float64)
            for ti, d in enumerate(valid_dates):
                dm = day_compact[d]
                for sym, (hf, lf, cf, vf) in dm.items():
                    j = sym_idx.get(sym)
                    if j is not None:
                        H[ti, j] = hf
                        L[ti, j] = lf
                        C[ti, j] = cf
                        V[ti, j] = vf
            day_compact.clear()
            payload = _compute_universe_screener_from_mats(
                valid_dates, syms, C, H, L, V, "massive_grouped_252d",
                ind_sec_map, cand_map, tmeta, wiki_tickers,
            )
            with open(UNIVERSE_SCREENER_FILE, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
            print(
                f"UniverseScreener V6.3 [MASSIVE DONE]: ranked={payload['universe_ranked']} "
                f"exported={payload['count']} dates={n_d} ({time.time()-t0:.1f}s)"
            )
            return payload["count"]

    # Path 4: Offline local candles fallback
    if os.path.isdir(CANDLES_DIR):
        import numpy as np

        per_sym = {}
        all_dates = set()
        for fn in sorted(os.listdir(CANDLES_DIR)):
            if not fn.endswith(".json"):
                continue
            sym = fn[:-5].upper()
            if not _is_eligible_sym(sym):
                continue
            raw = load_json_safe(os.path.join(CANDLES_DIR, fn), None)
            bars = (raw.get("1D") or []) if isinstance(raw, dict) else []
            if len(bars) < 35:
                continue
            b_tail = bars[-260:]
            m = {}
            for b in b_tail:
                d_s = str(b.get("time") or "")[:10]
                c = b.get("close")
                if len(d_s) == 10 and c is not None and float(c) > 0:
                    cf = float(c)
                    m[d_s] = (
                        float(b.get("high") or cf),
                        float(b.get("low") or cf),
                        cf,
                        float(b.get("volume") or 0.0),
                    )
                    all_dates.add(d_s)
            if len(m) >= 35:
                per_sym[sym] = m
        valid_dates = sorted(all_dates)[-260:]
        if len(valid_dates) >= 35 and len(per_sym) >= 10:
            syms = sorted(per_sym.keys())
            d_idx = {d: i for i, d in enumerate(valid_dates)}
            n_d, n_s = len(valid_dates), len(syms)
            C = np.full((n_d, n_s), np.nan, dtype=np.float64)
            H = np.full((n_d, n_s), np.nan, dtype=np.float64)
            L = np.full((n_d, n_s), np.nan, dtype=np.float64)
            V = np.full((n_d, n_s), np.nan, dtype=np.float64)
            for j, sym in enumerate(syms):
                for d_s, (hf, lf, cf, vf) in per_sym[sym].items():
                    ti = d_idx.get(d_s)
                    if ti is not None:
                        H[ti, j] = hf
                        L[ti, j] = lf
                        C[ti, j] = cf
                        V[ti, j] = vf
            payload = _compute_universe_screener_from_mats(
                valid_dates, syms, C, H, L, V, "local_candles_fallback",
                ind_sec_map, cand_map, tmeta, wiki_tickers,
                min_price=1.0, min_dv_m=0.0,
            )
            with open(UNIVERSE_SCREENER_FILE, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
            print(
                f"UniverseScreener V6.3 [LOCAL FALLBACK]: ranked={payload['universe_ranked']} "
                f"exported={payload['count']} dates={n_d} ({time.time()-t0:.2f}s)"
            )
            return payload["count"]

    print("WARN UniverseScreener V6.3: no source available.")
    return 0


def main():
    if not API_KEY:
        raise SystemExit("ERROR: MASSIVE_API_KEY 未設定！請於 GitHub Settings -> Secrets 加入。")

    os.makedirs(CANDLES_DIR, exist_ok=True)
    existing = load_json_safe(SUMMARY_FILE, {"reports_by_date": {}, "breadth_history": [], "pdf_reports": [], "scanner_history": []})
    existing_paper = load_json_safe(PAPER_FILE, None)
    prev_reports = existing.get("reports_by_date") or {}

    spy_bars = get_daily_bars("SPY")
    if len(spy_bars) < 35:
        raise SystemExit("ERROR: 無法從 Massive API 讀取足夠 SPY 歷史數據。")

    trade_date = datetime.fromtimestamp(spy_bars[-1]["t"] / 1000, timezone.utc).strftime("%Y-%m-%d")
    print(f"Verified latest US trade date: {trade_date}")

    prev_dates = sorted([d for d in prev_reports.keys() if d < trade_date])
    prev_dyn_set = set()
    if prev_dates:
        prev_wl = prev_reports[prev_dates[-1]].get("watchlist") or []
        prev_dyn_set = {x["ticker"] for x in prev_wl if x.get("bucket") in ("EP", "RS_LEADER")}

    index_bars_map = {"SPY": spy_bars}
    save_ticker_candle_file("SPY", format_daily_candles(spy_bars), get_hourly_bars("SPY"))
    spy_m = calc_metrics(spy_bars)
    indices_out = [{
        "ticker": "SPY", "name": "標普500", "close": spy_m["close"],
        "chg1d": spy_m["chg1d"], "chg20d": spy_m["chg20d"], "atr_dist50": spy_m["atr_dist50"],
        "above_ema21": spy_m["above_ema21"], "above_ma50": spy_m["above_ma50"],
    }]

    for sym, name in INDICES[1:]:
        b = get_daily_bars(sym)
        if not b:
            continue
        index_bars_map[sym] = b
        save_ticker_candle_file(sym, format_daily_candles(b), get_hourly_bars(sym))
        m = calc_metrics(b)
        indices_out.append({
            "ticker": sym, "name": name, "close": m["close"],
            "chg1d": m["chg1d"], "chg20d": m["chg20d"], "atr_dist50": m["atr_dist50"],
            "above_ema21": m["above_ema21"], "above_ma50": m["above_ma50"],
        })

    mini_candles = {}
    sectors_out = []
    sec_chg20_map = {}
    sec_rel20_map = {}
    sec_alpha20_map = {}
    spy_divs = get_dividends("SPY")
    rsp_bars = index_bars_map.get("RSP")
    rsp_divs = get_dividends("RSP") if rsp_bars else []
    for sym, name, is_core11 in SECTORS:
        b = get_daily_bars(sym)
        if not b:
            continue
        save_ticker_candle_file(sym, format_daily_candles(b), get_hourly_bars(sym))
        mini_candles[sym] = build_mini_candle_payload(b, tail=120)
        m = calc_metrics(b)
        sym_divs = get_dividends(sym)
        rm = calc_rel_metrics(b, spy_bars, rsp_bars=rsp_bars, divs=sym_divs, spy_divs=spy_divs, rsp_divs=rsp_divs, vol_ratio=m["vol_ratio"])
        sec_chg20_map[sym] = m["chg20d"]
        sec_rel20_map[sym] = rm["rel20"]
        sec_alpha20_map[sym] = rm["alpha20"]
        sectors_out.append({
            "ticker": sym, "name": name, "core11": is_core11,
            "close": m["close"], "chg1d": m["chg1d"], "chg20d": m["chg20d"],
            "vol_ratio": m["vol_ratio"],
            "rel5": rm["rel5"], "rel20": rm["rel20"], "rel60": rm["rel60"],
            "drel": rm["drel"], "rel20_rsp": rm["rel20_rsp"],
            "beta120": rm["beta120"], "alpha20": rm["alpha20"], "rel20_z": rm["rel20_z"],
            "rs_20d_high": rm["rs_20d_high"], "early_turn": rm["early_turn"],
            "rsi14": m["rsi14"],
            "trail": rm["trail"], "jdk_trail": rm["jdk_trail"],
            "rs_ratio": rm["rs_ratio"], "rs_momentum": rm["rs_momentum"],
        })

    breadth_out, breadth_history_20d, ep_profiles, rs_profiles = fetch_grouped_market_scan(spy_bars, index_bars_map)
    grouped_cache = breadth_out.pop("_grouped_cache", {}) or {}
    yields_out = fetch_yield_curve()

    seen_wl = set()
    wl_specs = []
    for p in ep_profiles:
        if p["ticker"] not in seen_wl:
            seen_wl.add(p["ticker"])
            wl_specs.append((p["ticker"], "EP", p["sector"], p["etf"]))
    for p in rs_profiles:
        if p["ticker"] not in seen_wl:
            seen_wl.add(p["ticker"])
            wl_specs.append((p["ticker"], "RS_LEADER", p["sector"], p["etf"]))
    for sym, sec_name, etf_sym in CORE_WATCHLIST:
        if sym not in seen_wl:
            seen_wl.add(sym)
            wl_specs.append((sym, "CORE", sec_name, etf_sym))

    today_dyn_set = {s for s, bkt, _, _ in wl_specs if bkt in ("EP", "RS_LEADER")}
    dropped_tickers = sorted(list(prev_dyn_set - today_dyn_set)) if prev_dyn_set else []

    watchlist_out = []
    wl_headlines_map = {}
    universe_tickers = sorted(list({x["ticker"] for x in indices_out} | {x["ticker"] for x in sectors_out}))
    spy_close_by_d = {_bar_date_str(sb): float(sb["c"]) for sb in spy_bars if sb.get("c", 0) > 0}

    for sym, bucket, sec_name, etf_sym in wl_specs:
        b = get_daily_bars(sym)
        if len(b) < 20:
            continue
        save_ticker_candle_file(sym, format_daily_candles(b), get_hourly_bars(sym))
        mini_candles[sym] = build_mini_candle_payload(b, tail=120)
        if sym not in universe_tickers:
            universe_tickers.append(sym)
        m = calc_metrics(b)
        rs_ratios = []
        for bar_item in b[-65:]:
            bd = _bar_date_str(bar_item)
            sc = spy_close_by_d.get(bd)
            if sc and sc > 0:
                rs_ratios.append(float(bar_item["c"]) / sc)
        rs_60d_high = bool(len(rs_ratios) >= 20 and rs_ratios[-1] >= max(rs_ratios[-60:]) * 0.998)
        etf_20 = sec_chg20_map.get(etf_sym, spy_m["chg20d"])
        alpha20 = round(m["chg20d"] - etf_20, 2)
        sec_strong = (sec_rel20_map.get(etf_sym, 0.0) > 0) and (sec_alpha20_map.get(etf_sym, 0.0) > 0)
        is_new = (bucket in ("EP", "RS_LEADER")) and (bool(prev_dyn_set) and sym not in prev_dyn_set)
        grp = "LEADER" if (bucket in ("EP", "RS_LEADER") or (alpha20 >= 4 and m["atr_dist50"] >= 0)) else ("AVOID" if m["rsi14"] < 35 else "WATCH")
        intel = fetch_ticker_news_intel(sym)
        if intel.get("headlines"):
            wl_headlines_map[sym] = intel["headlines"]
        watchlist_out.append({
            "ticker": sym, "bucket": bucket, "group": grp, "is_new": is_new,
            "sector": sec_name, "etf": etf_sym, "sec_strong": sec_strong, "alpha20": alpha20,
            "close": m["close"], "chg1d": m["chg1d"], "chg20d": m["chg20d"],
            "vol_ratio": m["vol_ratio"], "dollar_vol_m": m["dollar_vol_m"],
            "tightness": m["tightness"], "dist_high20": m["dist_high20"],
            "dist_52w_high": m["dist_52w_high"], "rsi14": m["rsi14"],
            "atr14": m["atr14"], "atr_pct": m["atr_pct"], "adr_pct": m["adr_pct"],
            "atr_dist50": m["atr_dist50"], "ext_ema10_adr": m["ext_ema10_adr"],
            "above_ema10": m["above_ema10"], "above_ema21": m["above_ema21"],
            "above_ma50": m["above_ma50"], "dcr": m["dcr"], "rs_60d_high": rs_60d_high,
            "inst_order_ratio": m["inst_order_ratio"], "inst_accum": m["inst_accum"],
            "true_vwap": m["true_vwap"], "above_true_vwap": m["above_true_vwap"],
            "dilution_flag": intel["dilution_flag"], "dilution_reason": intel["dilution_reason"],
            "news_sentiment": intel["news_sentiment"],
            "stop": m["stop"], "news": intel["news"],
        })
    _batch_summarize_watchlist_news(watchlist_out, wl_headlines_map)

    # Tab 2: Futures + CFTC COT + 10Y Seasonality + CME Daily Vol/OI + Prior Views
    _cal_cfg = load_json_safe(MACRO_CALENDAR_FILE, {})
    _cal_events = _cal_cfg.get("events") if isinstance(_cal_cfg, dict) else (_cal_cfg if isinstance(_cal_cfg, list) else [])
    futures_data = fetch_futures_and_cot(universe_tickers, macro_events=_cal_events)
    with open(FUTURES_FILE, "w", encoding="utf-8") as f:
        json.dump(futures_data, f, ensure_ascii=False, separators=(",", ":"))

    macro_strip = []
    for sym in ("DXY", "CL", "GC", "SI", "HG"):
        it = next((x for x in futures_data.get("items", []) if x["ticker"] == sym), None)
        if it:
            macro_strip.append({
                "ticker": it["ticker"], "name": it["name"], "close": it["close"],
                "chg1d": it["chg1d"], "chg20d": it["chg20d"], "above_ma50": it["above_ma50"],
                "cot_1y": it["cot"]["cot_1y"] if it.get("cot") else None,
            })

    # Tab 3: Private Repo QM Screener + OHLCV (with freshness guard)
    date_ma_pass_map = breadth_out.pop("_date_ma_pass", {}) or {}
    spy_atr_pct_hist = breadth_out.pop("_spy_atr_pct_map", {}) or {}
    breadth_source = "fallback_grouped"
    breadth_dual_out = {}
    industry_momentum_out = {}
    themes_emergent_out = []
    theme_atlas_out = {}
    ticker_cards_out = {}
    screener_uni_pop = None

    screener_data, ohlcv_by_sym, scr_meta = sync_qm_screener(universe_tickers, today_dyn_set, latest_date=trade_date)
    if screener_data:
        ticker_cards_out = screener_data.pop("ticker_cards", None) or {}
        screener_uni_pop = screener_data.pop("universe_screener", None)
        with open(SCREENER_FILE, "w", encoding="utf-8") as f:
            json.dump(screener_data, f, ensure_ascii=False, separators=(",", ":"))
        bd = screener_data.get("breadth_dual") or {}
        industry_momentum_out = screener_data.get("industry_momentum") or {}
        themes_emergent_out = screener_data.get("themes_emergent") or []
        theme_atlas_out = screener_data.get("theme_atlas") or {}

        if bd.get("history"):
            # V5.3: Build continuous true breadth history (A Stockbee + B Kelileo) with zero synthetic estimates
            breadth_source = "screener_v53_dual"
            dual_hist_rows = []
            for h in bd["history"][-60:]:
                hd = str(h.get("date") or "")[:10]
                a = h.get("A") or {}
                b = h.get("B") or {}
                cf = h.get("confirm") or {}
                is_hd = bool(cf.get("half_day"))
                # Regime Score uses A (Stockbee) by default, auto-switching to B on half-days
                src = b if is_hd else a
                t2108_v = src.get("p40") if src.get("p40") is not None else (src.get("p50") if src.get("p50") is not None else 50.0)
                ma_p = date_ma_pass_map.get(hd, breadth_out.get("idx_ma_pass", 4))
                atr_p = spy_atr_pct_hist.get(hd, breadth_out.get("spy_atr_pct", 1.5))
                sc_v = calc_5d_regime_score(
                    safe_float(src.get("r5"), 1.0),
                    safe_float(src.get("r10"), 1.0),
                    safe_float(t2108_v, 50.0),
                    ma_p, atr_p,
                    int(safe_float(src.get("up4"), 0)),
                    int(safe_float(src.get("dn4"), 0)),
                )
                dual_hist_rows.append({
                    "full_date": hd,
                    "date": hd[5:] if len(hd) >= 10 else hd,
                    "up4": int(safe_float(a.get("up4"), 0)),
                    "dn4": int(safe_float(a.get("dn4"), 0)),
                    "r5": round(safe_float(a.get("r5"), 0.0), 2),
                    "r10": round(safe_float(a.get("r10"), 0.0), 2),
                    "p20": a.get("p20"),
                    "t2108": a.get("p40"),
                    "ma50": a.get("p50"),
                    "ma200": a.get("p200"),
                    "nhnl": a.get("nhnl"),
                    "b_up4": int(safe_float(b.get("up4"), 0)),
                    "b_dn4": int(safe_float(b.get("dn4"), 0)),
                    "b_r5": round(safe_float(b.get("r5"), 0.0), 2),
                    "b_r10": round(safe_float(b.get("r10"), 0.0), 2),
                    "b_p20": b.get("p20"),
                    "b_p40": b.get("p40"),
                    "b_ma50": b.get("p50"),
                    "b_ma200": b.get("p200"),
                    "b_nhnl": b.get("nhnl"),
                    "b_mom_share": b.get("mom_share"),
                    "b_mom_n": b.get("mom_n"),
                    "spy_atr": h.get("spy_atr"),
                    "qqq_atr": h.get("qqq_atr"),
                    "confirm_status": cf.get("status", "ALIGNED"),
                    "half_day": is_hd,
                    "score": sc_v,
                })
            if dual_hist_rows:
                sc_all = [x["score"] for x in dual_hist_rows]
                ema5_all = calc_ema_list(sc_all, 5)
                for idx_h, row_h in enumerate(dual_hist_rows):
                    row_h["score_ema5"] = round(ema5_all[idx_h], 1)
                    w10 = sc_all[max(0, idx_h - 9): idx_h + 1]
                    row_h["score_sma10"] = round(sum(w10) / len(w10), 1)
                breadth_history_20d = dual_hist_rows
                lh = dual_hist_rows[-1]
                breadth_dual_out = {k: v for k, v in bd.items() if k != "history"}
                breadth_out.update({
                    "up4": lh["b_up4"] if lh["half_day"] else lh["up4"],
                    "dn4": lh["b_dn4"] if lh["half_day"] else lh["dn4"],
                    "ratio5d": lh["b_r5"] if lh["half_day"] else lh["r5"],
                    "ratio10d": lh["b_r10"] if lh["half_day"] else lh["r10"],
                    "pct_above20": lh["b_p20"] if lh["half_day"] else lh["p20"],
                    "t2108": lh["b_p40"] if lh["half_day"] else lh["t2108"],
                    "pct_above50": lh["b_ma50"] if lh["half_day"] else lh["ma50"],
                    "pct_above200": lh["b_ma200"] if lh["half_day"] else lh["ma200"],
                    "net_nhnl": lh["b_nhnl"] if lh["half_day"] else lh["nhnl"],
                    "score": lh["score"],
                    "score_ema5": lh["score_ema5"],
                    "score_sma10": lh["score_sma10"],
                    "dual": breadth_dual_out,
                    "source": breadth_source,
                })
        else:
            sb = screener_data.get("market_breadth") or {}
            if str(sb.get("Last_US_Bar_Date") or "")[:10] == trade_date:
                breadth_source = "screener_legacy_cs"
                s40 = safe_float(sb.get("Above_SMA40_Pct"), safe_float(sb.get("Above_SMA50_Pct"), 50.0))
                s50 = safe_float(sb.get("Above_SMA50_Pct"), 50.0)
                s200 = safe_float(sb.get("Above_SMA200_Pct"), 50.0)
                u4_cs = int(safe_float(sb.get("UP4_Count"), breadth_out["up4"]))
                d4_cs = int(safe_float(sb.get("DN4_Count"), breadth_out["dn4"]))
                r5_cs = round(safe_float(sb.get("UP4_DN4_Ratio_5D"), breadth_out["ratio5d"]), 2)
                r10_cs = round(safe_float(sb.get("UP4_DN4_Ratio_10D"), breadth_out["ratio10d"]), 2)
                nhnl_cs = int(safe_float(sb.get("Net_52W_Highs"), 0))
                sc_cs = calc_5d_regime_score(r5_cs, r10_cs, s40, breadth_out["idx_ma_pass"], breadth_out["spy_atr_pct"], u4_cs, d4_cs)
                breadth_out.update({
                    "up4": u4_cs, "dn4": d4_cs, "ratio5d": r5_cs, "ratio10d": r10_cs,
                    "t2108": round(s40, 1), "pct_above50": round(s50, 1), "pct_above200": round(s200, 1),
                    "net_nhnl": nhnl_cs, "score": sc_cs, "source": breadth_source,
                })

    macro_cal = load_json_safe(MACRO_CALENDAR_FILE, {"events": []})
    macro_events = macro_cal.get("events") or []

    # Tab 4: V5.1 AI Paper Trade War Room + Decision Intelligence
    paper_data = build_paper_trade_war_room(universe_tickers, spy_bars, ohlcv_by_sym, existing_paper, breadth_history=breadth_history_20d)
    refresh_stale_candle_files_from_grouped(grouped_cache, trade_date, universe_tickers)
    if paper_data:
        paper_data = build_war_room_decision_intel(paper_data, breadth_out, spy_m, screener_data, macro_events, trade_date)
    trading_system_gates_out = build_trading_system_gates(
        screener_data, breadth_out, indices_out, prev_reports, trade_date,
        paper_data=paper_data, index_bars_map=index_bars_map,
    )
    if paper_data:
        paper_data["trading_system_gates"] = trading_system_gates_out
        with open(PAPER_FILE, "w", encoding="utf-8") as f:
            json.dump(paper_data, f, ensure_ascii=False, separators=(",", ":"))

    # Export sectioned TradingView watchlist (data/tv_watchlist.txt) for 1-click Import
    tv_secs = []
    def _tv_sec(title, syms):
        uniq = []
        for s in syms:
            tk = str(s or "").strip().upper()
            if tk and tk not in uniq:
                uniq.append(tk)
        if uniq:
            tv_secs.append(f"###{title}\n" + ",".join(uniq))

    if paper_data:
        _tv_sec("Open Positions", [t.get("ticker") for t in (paper_data.get("trades") or []) if t.get("status") == "OPEN"])
        _tv_sec("Pending Orders", [p.get("ticker") for p in (paper_data.get("pending_orders") or [])])
    if screener_data:
        cands = screener_data.get("candidates") or screener_data.get("Candidates") or []
        t_w, t_l, t_m, t_q, t_d, t_o = [], [], [], [], [], []
        for r in cands:
            tk = str(r.get("Ticker") or "").upper()
            if not tk:
                continue
            tr = str(r.get("Primary_Track") or r.get("Setup") or "").upper()
            if "WEINSTEIN" in tr or r.get("Weinstein_Early_S2") is True:
                t_w.append(tk)
            elif "LAUNCHPAD" in tr or r.get("QM_Launchpad") is True:
                t_l.append(tk)
            elif "MARTIN" in tr or r.get("Martin_Luk_Pullback") is True or tr.startswith("ML_"):
                t_m.append(tk)
            elif "QUIET" in tr or r.get("Stockbee_Quiet_EP") is True:
                t_q.append(tk)
            elif "DELAYED" in tr or r.get("Is_Post_EP") is True:
                t_d.append(tk)
            else:
                t_o.append(tk)
        _tv_sec("Weinstein Early S2", t_w)
        _tv_sec("QM Launchpad", t_l)
        _tv_sec("Martin Luk Pullback", t_m)
        _tv_sec("Stockbee Quiet EP", t_q)
        _tv_sec("Delayed EP", t_d)
        _tv_sec("Other Candidates", t_o)
    if themes_emergent_out:
        lg_syms = []
        for cl in themes_emergent_out[:3]:
            lg_syms.extend(cl.get("top_tickers") or [])
        _tv_sec("Leading Groups", lg_syms)
    with open(os.path.join(DATA_DIR, "tv_watchlist.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(tv_secs) + "\n")

    scan_hist = [x for x in (existing.get("scanner_history") or []) if x.get("date") != trade_date]
    for w in watchlist_out:
        if w["bucket"] in ("EP", "RS_LEADER"):
            scan_hist.append({"date": trade_date, "ticker": w["ticker"], "bucket": w["bucket"], "entry_close": w["close"]})
    scan_hist = scan_hist[-600:]

    ai_brief = build_ai_brief(trade_date, indices_out, breadth_out, sectors_out)
    hkt_now = (datetime.now(timezone.utc) + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M HKT")

    # Data Health Telemetry (V5.3)
    expected_fut = [s[0] for s in FUTURES_SPECS]
    got_fut = {x["ticker"] for x in (futures_data.get("items") or [])}
    missing_fut = [s for s in expected_fut if s not in got_fut]
    cal_days_left = 0
    if macro_events:
        try:
            max_ev_d = max(datetime.fromisoformat(str(e["date"])[:10]).date() for e in macro_events if e.get("date"))
            cal_days_left = (max_ev_d - datetime.now(timezone.utc).date()).days
        except Exception:
            cal_days_left = 0
    ind_cov = (industry_momentum_out.get("summary") or {}).get("coverage_pct")
    health_warnings = []
    if scr_meta.get("screener_stale"):
        health_warnings.append(f"Screener 日期落後 ({scr_meta.get('screener_date') or 'NONE'} < {trade_date})")
    if breadth_source == "fallback_grouped":
        health_warnings.append("寬度使用 Grouped 後備（MA/NHNL 暫缺）")
    if ind_cov is not None and ind_cov < 90.0:
        health_warnings.append(f"行業分類覆蓋率 {ind_cov}% < 90%（請執行 industry_map_refresh）")
    if missing_fut:
        health_warnings.append(f"期貨缺失: {','.join(missing_fut[:6])}")
    if cal_days_left <= 14:
        health_warnings.append(f"宏觀事件表剩餘 {cal_days_left} 日，請更新 macro_calendar.json")
    if not paper_data:
        health_warnings.append("Paper Trade 數據未能同步")
    health_status = "ERROR" if (not paper_data or len(sectors_out) < 10) else ("WARN" if health_warnings else "OK")
    data_health = {
        "status": health_status,
        "trade_date": trade_date,
        "screener_date": scr_meta.get("screener_date", ""),
        "screener_stale": bool(scr_meta.get("screener_stale")),
        "breadth_source": breadth_source,
        "industry_map_coverage": ind_cov,
        "paper_updated_at": (paper_data or {}).get("updated_at", ""),
        "futures_count": len(got_fut),
        "futures_expected": len(expected_fut),
        "missing_futures": missing_fut,
        "macro_calendar_days_left": cal_days_left,
        "warnings": health_warnings,
    }

    prev_reports[trade_date] = {
        "trade_date": trade_date,
        "updated_at": f"自動更新於 {hkt_now}",
        "indices": indices_out,
        "breadth": breadth_out,
        "trading_system_gates": trading_system_gates_out,
        "yields": yields_out,
        "ai_brief": ai_brief,
        "sectors": sectors_out,
        "watchlist": watchlist_out,
        "dropped_tickers": dropped_tickers,
        "macro_strip": macro_strip,
        "equity_cot_alerts": futures_data.get("equity_cot_alerts", []),
    }
    sorted_dates = sorted(prev_reports.keys())[-MAX_HISTORY_DAYS:]
    reports_by_date = {k: prev_reports[k] for k in sorted_dates}

    ind_hist_raw = _fetch_industry_history()
    industry_momentum_out = enrich_industry_quad_trail(industry_momentum_out, hist_override=ind_hist_raw)
    theme_atlas_out = enrich_theme_atlas_etf(theme_atlas_out, sectors_out)
    spy_c_now = next((safe_float(x.get("close"), None) for x in indices_out if str(x.get("ticker") or "").upper() == "SPY"), None)
    gate_v_now = str(trading_system_gates_out.get("verdict_v24") or trading_system_gates_out.get("verdict") or "")
    signal_ledger_out = update_signal_ledger(
        trade_date=trade_date,
        spy_close=spy_c_now,
        gate_verdict=gate_v_now,
        breadth_score=breadth_out.get("score"),
        industry_momentum_out=industry_momentum_out,
        theme_atlas_out=theme_atlas_out,
        themes_emergent_out=themes_emergent_out,
        sectors_out=sectors_out,
        reports_by_date=reports_by_date,
        hist_override=ind_hist_raw,
    )
    ind_qt_cnt = sum(1 for r in (industry_momentum_out.get("industries") or []) if isinstance(r.get("quad_trail"), list) and len(r["quad_trail"]) >= 2)
    gh_2y_cnt = export_gates_history_2y(breadth_history_20d)
    pdf_list = fetch_drive_pdfs()
    with open(TICKER_CARDS_FILE, "w", encoding="utf-8") as f:
        json.dump(
            {"version": "6.0", "updated_at": trade_date, "count": len(ticker_cards_out), "cards": ticker_cards_out},
            f, ensure_ascii=False, separators=(",", ":"),
        )
    _existing_meta_for_uni = load_json_safe(TICKER_META_FILE, {})
    try:
        uni_scr_cnt = build_universe_screener_payload(
            spy_bars=spy_bars,
            grouped_cache=grouped_cache,
            trade_date=trade_date,
            screener_data=screener_data,
            ticker_meta=_existing_meta_for_uni,
            screener_uni_pop=screener_uni_pop,
        )
    except Exception as _uni_exc:
        print(f"WARN UniverseScreener V6.3 failed: {_uni_exc}")
        uni_scr_cnt = 0
    sc_rs_bench = (screener_data or {}).get("rs_benchmarks") if isinstance(screener_data, dict) else None
    if (
        isinstance(sc_rs_bench, dict)
        and isinstance(sc_rs_bench.get("p_3m"), list)
        and len(sc_rs_bench["p_3m"]) == 99
    ):
        rs_benchmarks_out = sc_rs_bench
    else:
        rs_benchmarks_out = compute_rs_benchmarks_from_candles()

    # V6.2: Sync Report Call Scorecard & run T2 AI Suite BEFORE optional wiki intros so T2 has priority budget
    report_calls_out = sync_and_evaluate_report_calls(trade_date, paper_data, screener_data=screener_data)
    sec_targets = []
    if screener_data:
        cands_tmp = sorted(
            (screener_data.get("candidates") or screener_data.get("Candidates") or []),
            key=lambda r: ({"S": 0, "A": 1, "B": 2, "C": 3}.get(str(r.get("Tier") or r.get("tier") or "C").upper(), 3), -safe_float(r.get("Score"), 0)),
        )
        sec_targets.extend([r.get("Ticker") for r in cands_tmp[:12]])
    if paper_data:
        sec_targets.extend([(p.get("ticker") or p.get("Ticker")) for p in (paper_data.get("active_positions") or [])[:4]])
    sec_intel_out = fetch_sec_edgar_intel(sec_targets, trade_date) if sec_targets else {}
    t2_ai_reviews_out = build_t2_ai_reviews(
        screener_data=screener_data,
        sec_intel=sec_intel_out,
        regime_score=breadth_out.get("score"),
        gates_out=trading_system_gates_out,
        trade_date=trade_date,
        existing_reviews=existing.get("t2_ai_reviews"),
    )
    weekly_ai_memo_out = build_weekly_ai_memo(
        trade_date=trade_date,
        breadth_history=breadth_history_20d,
        gates_out=trading_system_gates_out,
        sectors_out=sectors_out,
        paper_data=paper_data,
        report_calls_summary=report_calls_out,
        existing_memo=existing.get("weekly_ai_memo"),
    )
    gate3_backtest_out = load_json_safe(GATE3_BACKTEST_FILE, {})

    summary_out = {
        "version": "6.3",
        "latest_date": sorted_dates[-1],
        "universe_tickers": sorted(universe_tickers),
        "universe_screener_count": uni_scr_cnt,
        "data_health": data_health,
        "reports_by_date": reports_by_date,
        "breadth_history": breadth_history_20d,
        "breadth_dual": breadth_dual_out,
        "trading_system_gates": trading_system_gates_out,
        "industry_momentum": industry_momentum_out,
        "themes_emergent": themes_emergent_out,
        "theme_atlas": theme_atlas_out,
        "ticker_cards_count": len(ticker_cards_out),
        "rs_benchmarks": rs_benchmarks_out,
        "signal_ledger_meta": {
            "days": len(signal_ledger_out.get("days") or {}),
            "scorecard": signal_ledger_out.get("scorecard") or {},
        },
        "mini_candles": mini_candles,
        "pdf_reports": pdf_list if pdf_list else existing.get("pdf_reports", []),
        "scanner_history": scan_hist,
        "report_calls": report_calls_out,
        "t2_ai_reviews": t2_ai_reviews_out,
        "weekly_ai_memo": weekly_ai_memo_out,
        "gate3_backtest": gate3_backtest_out,
    }

    existing_meta = load_json_safe(TICKER_META_FILE, {})
    wiki_data = load_json_safe(TICKER_WIKI_FILE, {"version": "6.2", "updated": trade_date, "count": 0, "tickers": {}})
    if not isinstance(wiki_data, dict):
        wiki_data = {"version": "6.2", "updated": trade_date, "count": 0, "tickers": {}}
    if not isinstance(wiki_data.get("tickers"), dict):
        wiki_data["tickers"] = {}

    meta_targets = []
    meta_seen = set()
    def _push_meta_target(raw_tk):
        tk_u = str(raw_tk or "").strip().upper()
        if tk_u and tk_u not in _FUTURES_SKIP_SET and tk_u not in meta_seen:
            meta_seen.add(tk_u)
            meta_targets.append(tk_u)

    # 1. Current Screener candidates
    if screener_data:
        for r in (screener_data.get("candidates") or screener_data.get("Candidates") or []):
            _push_meta_target(r.get("Ticker"))
    # 2. Paper Trade active positions + pending orders
    if paper_data:
        for r in (paper_data.get("active_positions") or []) + (paper_data.get("pending_orders") or []):
            _push_meta_target(r.get("ticker") or r.get("Ticker"))
    # 3. Today's watchlist
    for r in (watchlist_out or []):
        _push_meta_target(r.get("ticker"))
    # 4. All 41 Theme Atlas themes (top_tickers[:12]) + emergent themes
    for th in ((theme_atlas_out or {}).get("themes") or []):
        for t in (th.get("top_tickers") or [])[:12]:
            _push_meta_target(t)
    for th in (themes_emergent_out or []):
        for t in (th.get("top_tickers") or []):
            _push_meta_target(t)
    # 5. Remaining universe_tickers
    for t in universe_tickers:
        _push_meta_target(t)

    core_meta_keys = set(meta_seen) | set(existing_meta.keys())

    # 6. Missing-wiki stocks from universe_screener.json (sorted by 20D dollar volume desc, max 150/run)
    try:
        _uni_q = load_json_safe(UNIVERSE_SCREENER_FILE, {})
        if isinstance(_uni_q, dict) and isinstance(_uni_q.get("rows"), list):
            _u_cols = _uni_q.get("cols") or []
            _tk_i = _u_cols.index("tk") if "tk" in _u_cols else 0
            _dv_i = _u_cols.index("dvol") if "dvol" in _u_cols else -1
            def _u_dv(row):
                if _dv_i < 0 or not isinstance(row, list) or _dv_i >= len(row) or row[_dv_i] is None:
                    return 0.0
                try:
                    return float(row[_dv_i])
                except (TypeError, ValueError):
                    return 0.0
            _wk_cur = wiki_data["tickers"]
            _queued_u = 0
            for _row in sorted(_uni_q["rows"], key=lambda a: -_u_dv(a)):
                if _queued_u >= 150:
                    break
                if not isinstance(_row, list) or _tk_i >= len(_row):
                    continue
                _sym = str(_row[_tk_i] or "").strip().upper()
                if not _sym or _sym in meta_seen or _sym in _FUTURES_SKIP_SET:
                    continue
                _w_ent = _wk_cur.get(_sym) if isinstance(_wk_cur.get(_sym), dict) else {}
                if _is_stub_zh(_w_ent.get("zh"), _w_ent.get("n") or _sym, _w_ent.get("src") or ""):
                    _push_meta_target(_sym)
                    _queued_u += 1
    except Exception as _uq_exc:
        print(f"WARN [Wiki queue from universe_screener]: {_uq_exc}")

    ticker_meta = fetch_and_update_ticker_meta(
        meta_targets, existing_meta, screener_data=screener_data, wiki_data=wiki_data
    )

    wiki_tickers_map = wiki_data["tickers"]
    wiki_added = 0
    for tk_u, ent in ticker_meta.items():
        if not isinstance(ent, dict):
            continue
        zh_txt = str(ent.get("desc_zh") or "").strip()
        if ent.get("desc_src") != "ai" or not zh_txt or _is_stub_zh(zh_txt, ent.get("name"), "ai"):
            continue
        prev_w = wiki_tickers_map.get(tk_u) if isinstance(wiki_tickers_map.get(tk_u), dict) else None
        if prev_w and prev_w.get("src") == "ai" and prev_w.get("zh") == zh_txt:
            continue
        wiki_tickers_map[tk_u] = {
            "n": str(ent.get("name") or (prev_w or {}).get("n") or tk_u).strip(),
            "m": ent.get("mcap_usd") if ent.get("mcap_usd") is not None else (prev_w or {}).get("m"),
            "d": str(ent.get("domain") or (prev_w or {}).get("d") or "").strip(),
            "s": str(ent.get("industry") or (prev_w or {}).get("s") or "").strip(),
            "sub": str(ent.get("sub_industry") or (prev_w or {}).get("sub") or "").strip(),
            "zh": zh_txt,
            "ne": str(ent.get("next_earnings") or (prev_w or {}).get("ne") or "").strip(),
            "pe": ent.get("past_earnings") if isinstance(ent.get("past_earnings"), list) else ((prev_w or {}).get("pe") or []),
            "src": "ai",
        }
        wiki_added += 1
    if wiki_added > 0:
        wiki_data["updated"] = trade_date
        wiki_data["count"] = len(wiki_tickers_map)
        with open(TICKER_WIKI_FILE, "w", encoding="utf-8") as f:
            json.dump(wiki_data, f, ensure_ascii=False, separators=(",", ":"))
        print(f"Persisted {wiki_added} AI Cantonese intros into ticker_wiki_zh.json (total={len(wiki_tickers_map)}).")
        if os.path.exists(UNIVERSE_SCREENER_FILE):
            try:
                _uni_enr = load_json_safe(UNIVERSE_SCREENER_FILE, None)
                if isinstance(_uni_enr, dict) and isinstance(_uni_enr.get("rows"), list):
                    _enr_cnt = 0
                    for _row in _uni_enr["rows"]:
                        if not isinstance(_row, list) or len(_row) < 4:
                            continue
                        _wk_e = wiki_tickers_map.get(str(_row[0] or "").strip().upper())
                        if not isinstance(_wk_e, dict):
                            continue
                        _ch = False
                        if not str(_row[1] or "").strip() and str(_wk_e.get("n") or "").strip():
                            _row[1] = str(_wk_e["n"]).strip()[:36]; _ch = True
                        if not str(_row[2] or "").strip() and str(_wk_e.get("s") or "").strip():
                            _row[2] = str(_wk_e["s"]).strip(); _ch = True
                        if not str(_row[3] or "").strip() and str(_wk_e.get("sub") or "").strip():
                            _row[3] = str(_wk_e["sub"]).strip(); _ch = True
                        if _ch:
                            _enr_cnt += 1
                    if _enr_cnt > 0:
                        with open(UNIVERSE_SCREENER_FILE, "w", encoding="utf-8") as f:
                            json.dump(_uni_enr, f, ensure_ascii=False, separators=(",", ":"))
            except Exception as _ue_exc:
                print(f"WARN [Universe enrich from wiki]: {_ue_exc}")

    # Keep data/ticker_meta.json scoped strictly to core watched tickers (never bloat with 2,500+ rows)
    core_ticker_meta = {k: v for k, v in ticker_meta.items() if k in core_meta_keys}
    with open(TICKER_META_FILE, "w", encoding="utf-8") as f:
        json.dump(core_ticker_meta, f, ensure_ascii=False, separators=(",", ":"))

    summary_out["llm_telemetry"] = {
        "provider": _LLM_STATS["provider"],
        "calls": _LLM_STATS["calls"],
        "ok": _LLM_STATS["ok"],
        "prompt_tokens": _LLM_STATS["prompt_tokens"],
        "completion_tokens": _LLM_STATS["completion_tokens"],
        "cost_usd": round(_LLM_STATS["cost_usd"], 5),
        "daily_cap_usd": round(_LLM_DAILY_COST_CAP_USD, 2),
        "models_used": list(_LLM_STATS["models_used"]),
        "blocked_models": sorted(_LLM_BLOCKED_MODELS),
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    with open(SUMMARY_FILE, "w", encoding="utf-8") as f:
        json.dump(summary_out, f, ensure_ascii=False, separators=(",", ":"))

    # V6.4: Objective Grok Battle Feed (morning_brief — zero personal capital or holdings)
    try:
        grok_path = os.path.join(DATA_DIR, "grok_battle_feed.json")
        grok_obj = load_json_safe(grok_path, {}) if os.path.exists(grok_path) else {}
        if not isinstance(grok_obj, dict):
            grok_obj = {}
        dial_g = (((paper_data or {}).get("decision_intel") or {}).get("exposure_dial") or (paper_data or {}).get("exposure_dial") or {})
        fun_g = ((paper_data or {}).get("decision_funnel_v59") or (((paper_data or {}).get("decision_intel") or {}).get("decision_funnel_v59")) or {})
        l1_g = (fun_g.get("layer1_gate08") or {}) if isinstance(fun_g, dict) else {}
        l3_g = (fun_g.get("layer3_multiplier") or {}) if isinstance(fun_g, dict) else {}
        verdict_g = str(l1_g.get("verdict") or dial_g.get("gate_verdict_v24") or ((trading_system_gates_out or {}).get("verdict_v24")) or "OPEN").upper()
        if verdict_g == "HARD_LOCK":
            rec_1r_g = 0.0
        else:
            l3_s_g = safe_float(l3_g.get("final_risk_tier_s_pct"), -1.0)
            rec_1r_g = round(l3_s_g, 2) if l3_s_g > 0 else (0.45 if verdict_g == "OPEN" else 0.30)
        sc_cands = [c for c in ((screener_data or {}).get("candidates") or []) if str(c.get("Tier") or "") in ("S", "A") and not bool(c.get("Is_Extended", False))]
        sc_cands.sort(key=lambda r: (int(safe_float(r.get("Actionable_Rank"), 0)) <= 0, int(safe_float(r.get("Actionable_Rank"), 99)), -safe_float(r.get("Score"), 0)))
        top_focus = []
        for c in sc_cands[:10]:
            bs = safe_float(c.get("Buy_Stop_Price"), safe_float(c.get("Tactical_Pivot"), safe_float(c.get("Price"), 0)))
            hs = safe_float(c.get("Hard_Stop_Price"), 0)
            adr_p = safe_float(c.get("ADR_Clean"), safe_float(c.get("ADR_PCT"), 4.0))
            mc = safe_float(c.get("Max_Chase_Limit"), 0) or (round(bs + 0.25 * (bs * adr_p / 100.0), 2) if bs > 0 else 0)
            rps = max(0.01, bs - hs) if (bs > 0 and hs > 0 and bs > hs) else 0
            dte_raw = c.get("Days_To_Earnings")
            top_focus.append({
                "ticker": str(c.get("Ticker") or "").upper(),
                "tier": str(c.get("Tier") or ""),
                "track": str(c.get("Primary_Track") or ""),
                "order_type": str(c.get("Entry_Order_Type") or "BUY_STOP"),
                "actionable_rank": int(safe_float(c.get("Actionable_Rank"), 0)),
                "buy_stop": round(bs, 2),
                "max_chase": round(mc, 2),
                "hard_stop": round(hs, 2),
                "be_1_5r": round(bs + 1.5 * rps, 2) if rps > 0 else 0.0,
                "target_2r": round(bs + 2.0 * rps, 2) if rps > 0 else 0.0,
                "adr_clean_pct": round(adr_p, 2),
                "days_to_earnings": int(dte_raw) if dte_raw not in (None, "") and str(dte_raw) != "nan" else None,
                "binary_event": bool(c.get("Binary_Event_Flag")),
            })
        grok_obj["us_date"] = trade_date
        grok_obj["updated_at_hkt"] = str(hkt_now) if str(hkt_now).strip().endswith("HKT") else f"{hkt_now} HKT"
        grok_obj["morning_brief"] = {
            "as_of_date": trade_date,
            "gate08_verdict": verdict_g,
            "recommended_1r_pct": rec_1r_g,
            "focus_quota": 0 if verdict_g == "HARD_LOCK" else (2 if verdict_g in ("CONDITIONAL", "PORTFOLIO_BRAKE") else (3 if verdict_g == "RESTRICTED" else 4)),
            "top_focus_setups": top_focus,
        }
        with open(grok_path, "w", encoding="utf-8") as gf:
            json.dump(grok_obj, gf, ensure_ascii=False, indent=2)
    except Exception as _ge:
        print(f"WARN [grok_battle_feed.json]: {_ge}")

    llm_extra = ""
    if _LLM_STATS["calls"] > 0:
        llm_extra = (
            f", model={_LLM_STATS['last_model'] or 'none'}, "
            f"used={len(_LLM_STATS['models_used'])}, "
            f"tok={_LLM_STATS['prompt_tokens']}+{_LLM_STATS['completion_tokens']}, "
            f"cost=${_LLM_STATS['cost_usd']:.4f}/${_LLM_DAILY_COST_CAP_USD:.2f}"
        )
    print(
        f"SUCCESS: V6.4 built! health={health_status}, breadth={breadth_source}, "
        f"gates2y={gh_2y_cnt}, ind_qt={ind_qt_cnt}/{len(industry_momentum_out.get('industries') or [])}, "
        f"themes={len((theme_atlas_out or {}).get('themes') or [])}, cards={len(ticker_cards_out or {})}, "
        f"uni_scr={uni_scr_cnt}, "
        f"rs_bench={rs_benchmarks_out.get('source', 'none')}(n1m={rs_benchmarks_out.get('n_1m', 0)},n3m={rs_benchmarks_out.get('n_3m', 0)},n6m={rs_benchmarks_out.get('n_6m', 0)}), "
        f"ledger_days={len(signal_ledger_out.get('days') or {})}, "
        f"calls={len((report_calls_out.get('recent_calls') or []))}, sec={len(sec_intel_out)}, "
        f"t2={len((t2_ai_reviews_out or {}).get('items') or {})}, "
        f"summary={os.path.getsize(SUMMARY_FILE)/1024:.1f}KB, paper={'OK' if paper_data else 'NONE'}, "
        f"llm={_LLM_STATS['provider']}({_LLM_STATS['ok']}/{_LLM_STATS['calls']}{llm_extra})."
    )


if __name__ == "__main__":
    main()
