#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
backfill_report_calls.py — Extract forward-looking ticker calls from Google Drive
markdown report archives into public data/report_calls_ledger.json.

Strictly excludes personal holdings (e.g., QM_Daily_Report Section 3 現有持倉)
and never copies raw report prose into the public repo.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
DATA_DIR = os.path.join(REPO_ROOT, "data")
CANDLES_DIR = os.path.join(DATA_DIR, "candles")
OUT_FILE = os.path.join(DATA_DIR, "report_calls_ledger.json")
TMP_DIR = "/tmp/drive_backfill"

FOLDERS = [
    ("qm_archive", "1FlhAb-1PTDGXR6xB_1mrivA_UfMHeZjh"),
    ("pre_post", "15wxAdFxXeiBFXqCTwGa8CecY1KxMkGtX"),
    ("sub_archive", "1hZQ5Q3ZFMnQYdA6ovfPDGNcmzJN4SGOn"),
]

STOP_SYMS = {
    "SPY", "QQQ", "IWM", "DIA", "RSP", "VIX", "SPX", "NDX", "DJI", "SOX", "DXY", "TLT",
    "HYG", "SMH", "SOXX", "IGV", "XLK", "XLC", "XLY", "XLI", "XLF", "XLV", "XLE", "XLB",
    "XLRE", "XLU", "XLP", "VOO", "MAGS", "ARKK", "ES", "NQ", "YM", "RTY", "CL", "GC",
    "SI", "HG", "NG", "ZB", "ZN", "ZT", "WTI", "USD", "EUR", "JPY", "GBP", "CHF", "CAD",
    "AUD", "NZD", "RVOL", "ADR", "EMA", "SMA", "VCP", "DCR", "EPS", "GAAP", "CEO", "CFO",
    "FDA", "IPO", "SEC", "ATM", "ET", "EDT", "EST", "HKT", "UTC", "COT", "YTD", "ATH",
    "QOQ", "YOY", "NR", "ID", "EP", "DV", "RS", "ORD", "OPEN", "PASS", "SKIP", "WATCH",
    "LONG", "SHORT", "BUY", "SELL", "STOP", "HOLD", "EXIT", "HIGH", "LOW", "NEW", "OLD",
    "DAY", "ALL", "MAX", "MIN", "AVG", "PCT", "TIER", "TRACK", "PRE", "POST", "LIVE",
    "ALERT", "WARN", "NOTE", "PDF", "CSV", "MD", "API", "AI", "ML", "GPU", "CPU", "HBM",
    "ETF", "SPAC", "BOJ", "FED", "FOMC", "CPI", "PCE", "GDP", "NFP", "ISM", "PMI", "USA",
    "US", "HK", "CN", "JP", "EU", "UK", "NY", "NYSE", "AMEX", "B", "K", "M", "Q", "S",
    "A", "C", "D", "E", "F", "G", "H", "I", "J", "L", "N", "O", "P", "R", "T", "U", "V",
    "W", "X", "Y", "Z",
}

TICKER_RE = re.compile(r"^[A-Z]{1,5}$")
DATE_8_RE = re.compile(r"(20\d{2})(\d{2})(\d{2})")


def run_cmd(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stderr[:400]}")
    return proc.stdout


def unescape_md(text: str) -> str:
    text = text.replace("\\+", "+").replace("\\-", "-").replace("\\$", "$")
    text = text.replace("\\*", "*").replace("\\_", "_").replace("\\.", ".")
    text = text.replace("\\(", "(").replace("\\)", ")").replace("\\[", "[").replace("\\]", "]")
    text = text.replace("\\&", "&").replace("\\|", "|")
    return text


def list_target_files() -> list[dict]:
    selected: dict[str, dict] = {}
    for label, fid in FOLDERS:
        out = run_cmd(["gdrive", "readonly", "ls", fid, "--max", "0", "--json"])
        items = json.loads(out) if out.strip() else []
        for it in items:
            name = str(it.get("name") or "")
            if not name.endswith(".md"):
                continue
            if not (
                name.startswith("QM_Daily_Report_")
                or name.startswith("US_Market_PostClose_")
                or name.startswith("US_Stock_Momentum_16Charts_V2_")
            ):
                continue
            # Prefer sub_archive / qm_archive cleanly by filename dedup
            if name not in selected:
                selected[name] = {
                    "id": it["id"],
                    "name": name,
                    "mimeType": it.get("mimeType") or "",
                    "folder": label,
                }
    return sorted(selected.values(), key=lambda x: x["name"])


def fetch_markdown(entry: dict) -> str:
    os.makedirs(TMP_DIR, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", entry["name"])
    dest = os.path.join(TMP_DIR, safe_name)
    if entry["mimeType"] == "application/vnd.google-apps.document":
        run_cmd(["gdrive", "readonly", "export", entry["id"], dest, "--format", "md"])
    else:
        run_cmd(["gdrive", "readonly", "download", entry["id"], "--out", dest])
    with open(dest, "r", encoding="utf-8", errors="replace") as f:
        return unescape_md(f.read())


def parse_file_date(name: str) -> str:
    m = DATE_8_RE.search(name)
    if not m:
        return ""
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"


def valid_ticker(sym: str) -> bool:
    s = sym.strip().upper()
    if not TICKER_RE.match(s):
        return False
    if s in STOP_SYMS:
        return False
    if len(s) == 1:
        return False
    return True


def parse_qm_daily(md: str, fname: str) -> list[dict]:
    calls = []
    rep_date = parse_file_date(fname)
    # Use cloud ledger baseline date if explicitly stated (HKT morning report references prior US close)
    bm = re.search(r"雲端帳本基準[^\n]{0,20}(20\d{2}-\d{2}-\d{2})", md)
    call_date = bm.group(1) if bm else rep_date
    if not call_date:
        return calls

    # Split into markdown sections by ## header
    sections = re.split(r"(?m)^##\s+", md)
    for sec in sections:
        header = sec.splitlines()[0] if sec.splitlines() else ""
        # Strictly skip Section 3 現有持倉 (personal / active holdings)
        if "現有持倉" in header or "帳戶總覽" in header or "昨日執行" in header:
            continue

        # Section 4: 今日新增條件單
        if "新增條件單" in header or "Pending_Orders" in header:
            for m in re.finditer(r"ORD_\d+\s+([A-Z]{1,5})", sec):
                tk = m.group(1).upper()
                if valid_ticker(tk):
                    calls.append({
                        "date": call_date,
                        "report_date": rep_date,
                        "ticker": tk,
                        "source": "QM_Daily",
                        "tag": "條件單",
                        "stance": "BULL",
                        "reason": "新增 Pending_Orders 條件單",
                    })
            for m in re.finditer(r"\*\*([A-Z]{2,5})\*\*\s*[（(][^）)]*(?:Pullback|EP|VCP|Flag|Breakout)", sec):
                tk = m.group(1).upper()
                if valid_ticker(tk):
                    calls.append({
                        "date": call_date,
                        "report_date": rep_date,
                        "ticker": tk,
                        "source": "QM_Daily",
                        "tag": "條件單",
                        "stance": "BULL",
                        "reason": "新增條件單候選",
                    })

        # Section 6: 候選股審計 / Fresh Day-1 EP
        if "候選股" in header or "Control_Queue" in header or "審計" in header:
            for line in sec.splitlines():
                ls = line.strip()
                if not ls:
                    continue
                if re.search(r"Extended\s*名單", ls, re.I):
                    continue
                if re.search(r"\bWATCH\b", ls):
                    for m in re.finditer(r"`([A-Z]{2,5})`", ls):
                        tk = m.group(1).upper()
                        if valid_ticker(tk):
                            calls.append({
                                "date": call_date,
                                "report_date": rep_date,
                                "ticker": tk,
                                "source": "QM_Daily",
                                "tag": "審計WATCH",
                                "stance": "WATCH",
                                "reason": "Control_Queue 標記觀察",
                            })
                elif re.search(r"\bSKIP\b", ls):
                    for m in re.finditer(r"`([A-Z]{2,5})`", ls):
                        tk = m.group(1).upper()
                        if valid_ticker(tk):
                            calls.append({
                                "date": call_date,
                                "report_date": rep_date,
                                "ticker": tk,
                                "source": "QM_Daily",
                                "tag": "審計SKIP",
                                "stance": "SKIP",
                                "reason": "Control_Queue 標記略過",
                            })
                elif re.search(r"Fresh\s*Day-1\s*EP|Day-1\s*EP", ls, re.I):
                    for m in re.finditer(r"`([A-Z]{2,5})\s*\(\$[\d.,]+", ls):
                        tk = m.group(1).upper()
                        if valid_ticker(tk):
                            calls.append({
                                "date": call_date,
                                "report_date": rep_date,
                                "ticker": tk,
                                "source": "QM_Daily",
                                "tag": "Day-1 EP",
                                "stance": "BULL",
                                "reason": "Fresh Day-1 EP 首日放量異動",
                            })
                elif re.search(r"BUY_STOP|RECLAIM_ZONE", ls) and "ORD_" not in ls:
                    for m in re.finditer(r"`([A-Z]{2,5})`", ls):
                        tk = m.group(1).upper()
                        if valid_ticker(tk):
                            calls.append({
                                "date": call_date,
                                "report_date": rep_date,
                                "ticker": tk,
                                "source": "QM_Daily",
                                "tag": "候選點名",
                                "stance": "BULL",
                                "reason": "報告點名突破/回踩setup",
                            })
    return calls


def parse_16charts(md: str, fname: str) -> list[dict]:
    calls = []
    call_date = parse_file_date(fname)
    if not call_date:
        return calls
    in_table = False
    for line in md.splitlines():
        ls = line.strip()
        if "雙軌個股實戰表" in ls or "個股實戰表" in ls:
            in_table = True
            continue
        if in_table and ls.startswith("## "):
            in_table = False
            continue
        if ls.startswith("|"):
            cols = [c.strip() for c in ls.strip("|").split("|")]
            if len(cols) >= 4:
                sym_col = re.sub(r"[*`]", "", cols[0]).strip().upper()
                track_col = cols[1]
                if valid_ticker(sym_col) and re.search(r"Track\s*[12]|軌道|T[12]|EP|VCP|Pullback", track_col, re.I):
                    row_txt = " ".join(cols[2:])
                    if any(k in row_txt for k in ("勿追", "暫轉觀察", "觀察企穩", "等回踩")):
                        stance = "WATCH"
                        reason = "16圖雙軌：等回踩/觀察"
                    elif any(k in row_txt for k in ("避開", "剔除", "止損出場", "跌穿")):
                        stance = "AVOID"
                        reason = "16圖雙軌：偏弱警戒"
                    else:
                        stance = "BULL"
                        reason = "16圖雙軌：正向關注"
                    calls.append({
                        "date": call_date,
                        "report_date": call_date,
                        "ticker": sym_col,
                        "source": "16Charts",
                        "tag": "16圖雙軌",
                        "stance": stance,
                        "reason": reason,
                    })
    return calls


def parse_postclose(md: str, fname: str) -> list[dict]:
    calls = []
    call_date = parse_file_date(fname)
    if not call_date:
        return calls

    # Parse both bullet-format and Markdown table-format RVOL >= 2.0x blocks
    m_block = re.search(r"(?:RVOL\s*>=\s*2\.0x|放量捕手|放量成長股)[^\n]*\n(.*?)(?=\n---|\n##\s|$)", md, re.S)
    block = m_block.group(1) if m_block else ""
    if not block:
        lines = md.splitlines()
        capturing = False
        buf = []
        for ln in lines:
            if any(k in ln for k in ("放量捕手", "放量成長股", "RVOL >= 2")):
                capturing = True
                continue
            if capturing:
                if ln.startswith("## ") or ln.startswith("---"):
                    break
                buf.append(ln)
        block = "\n".join(buf)

    for m in re.finditer(r"\*\*([A-Z]{2,5})\*\*\s*`?\$[\d.,]+\s*\(([+-][\d.]+)%", block):
        tk = m.group(1).upper()
        if not valid_ticker(tk):
            continue
        chg = float(m.group(2))
        calls.append({
            "date": call_date,
            "report_date": call_date,
            "ticker": tk,
            "source": "PostClose",
            "tag": "RVOL放量捕手",
            "stance": "BULL" if chg >= 0 else "AVOID",
            "reason": f"盤後 RVOL 放量異動 ({chg:+.1f}%)",
        })

    for line in block.splitlines():
        ls = line.strip()
        if not ls.startswith("|"):
            continue
        cols = [c.strip() for c in ls.strip("|").split("|")]
        if len(cols) < 4:
            continue
        tk = re.sub(r"[*`]", "", cols[0]).strip().upper()
        if not valid_ticker(tk):
            continue
        m_chg = re.search(r"([+-][\d.]+)\s*%", cols[2])
        if not m_chg:
            continue
        chg = float(m_chg.group(1))
        calls.append({
            "date": call_date,
            "report_date": call_date,
            "ticker": tk,
            "source": "PostClose",
            "tag": "RVOL放量捕手",
            "stance": "BULL" if chg >= 0 else "AVOID",
            "reason": f"盤後 RVOL 放量異動 ({chg:+.1f}%)",
        })
    return calls


def load_bars(sym: str, cache: dict[str, list[dict]]) -> list[dict]:
    if sym in cache:
        return cache[sym]
    path = os.path.join(CANDLES_DIR, f"{sym}.json")
    if not os.path.exists(path):
        cache[sym] = []
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            bars = (json.load(f) or {}).get("1D") or []
        cache[sym] = bars
        return bars
    except Exception:
        cache[sym] = []
        return []


def evaluate_calls(raw_calls: list[dict]) -> dict:
    # Deduplicate by (date, ticker), prioritizing BULL > WATCH > SKIP > AVOID if duplicate
    prio = {"BULL": 4, "WATCH": 3, "SKIP": 2, "AVOID": 1}
    dedup: dict[tuple[str, str], dict] = {}
    for c in raw_calls:
        key = (c["date"], c["ticker"])
        if key not in dedup or prio.get(c["stance"], 0) > prio.get(dedup[key]["stance"], 0):
            dedup[key] = dict(c)

    candle_cache: dict[str, list[dict]] = {}
    spy_bars = load_bars("SPY", candle_cache)
    spy_idx_map = {b["time"]: i for i, b in enumerate(spy_bars)}

    evaluated = []
    for c in sorted(dedup.values(), key=lambda x: (x["date"], x["ticker"])):
        bars = load_bars(c["ticker"], candle_cache)
        entry_i = None
        for i, b in enumerate(bars):
            if b["time"] >= c["date"]:
                entry_i = i
                break
        if entry_i is None or not bars:
            c.update({
                "anchor_date": c["date"],
                "entry_close": None,
                "days_elapsed": 0,
                "ret_5d_pct": None,
                "ret_20d_pct": None,
                "spy_5d_pct": None,
                "spy_20d_pct": None,
                "alpha_5d_pct": None,
                "alpha_20d_pct": None,
                "ret_now_pct": None,
                "alpha_now_pct": None,
                "max_gain_20d_pct": None,
                "hit_5d": None,
                "hit_20d": None,
                "status": "NO_CANDLE",
            })
            evaluated.append(c)
            continue

        entry_bar = bars[entry_i]
        entry_close = float(entry_bar["close"])
        anchor_date = entry_bar["time"]
        elapsed = (len(bars) - 1) - entry_i
        spy_i = spy_idx_map.get(anchor_date)

        def win_ret(b_list: list[dict], i0: int | None, offset: int) -> float | None:
            if i0 is None or i0 + offset >= len(b_list):
                return None
            p0 = float(b_list[i0]["close"])
            p1 = float(b_list[i0 + offset]["close"])
            return round((p1 / p0 - 1.0) * 100.0, 2) if p0 > 0 else None

        ret_5d = win_ret(bars, entry_i, 5)
        ret_20d = win_ret(bars, entry_i, 20)
        spy_5d = win_ret(spy_bars, spy_i, 5)
        spy_20d = win_ret(spy_bars, spy_i, 20)
        alpha_5d = round(ret_5d - spy_5d, 2) if (ret_5d is not None and spy_5d is not None) else None
        alpha_20d = round(ret_20d - spy_20d, 2) if (ret_20d is not None and spy_20d is not None) else None

        latest_close = float(bars[-1]["close"])
        ret_now = round((latest_close / entry_close - 1.0) * 100.0, 2) if (elapsed >= 1 and entry_close > 0) else 0.0
        spy_now = None
        if elapsed >= 1 and spy_i is not None and spy_i + elapsed < len(spy_bars):
            spy_now = round((float(spy_bars[spy_i + elapsed]["close"]) / float(spy_bars[spy_i]["close"]) - 1.0) * 100.0, 2)
        elif elapsed >= 1 and spy_i is not None:
            spy_now = round((float(spy_bars[-1]["close"]) / float(spy_bars[spy_i]["close"]) - 1.0) * 100.0, 2)
        alpha_now = round(ret_now - spy_now, 2) if (ret_now is not None and spy_now is not None) else None

        fwd_slice = bars[entry_i + 1: min(len(bars), entry_i + 21)]
        max_gain = round((max(float(b["high"]) for b in fwd_slice) / entry_close - 1.0) * 100.0, 2) if fwd_slice and entry_close > 0 else None

        def is_hit(ret_v: float | None, alpha_v: float | None, stance: str) -> bool | None:
            if ret_v is None:
                return None
            if stance == "BULL":
                return bool((alpha_v if alpha_v is not None else ret_v) > 0)
            if stance in ("SKIP", "AVOID"):
                return bool(ret_v < 0)
            return None

        status = "COMPLETED_20D" if elapsed >= 20 else ("COMPLETED_5D" if elapsed >= 5 else "TRACKING")
        c.update({
            "anchor_date": anchor_date,
            "entry_close": round(entry_close, 2),
            "days_elapsed": elapsed,
            "ret_5d_pct": ret_5d,
            "ret_20d_pct": ret_20d,
            "spy_5d_pct": spy_5d,
            "spy_20d_pct": spy_20d,
            "alpha_5d_pct": alpha_5d,
            "alpha_20d_pct": alpha_20d,
            "ret_now_pct": ret_now,
            "alpha_now_pct": alpha_now,
            "max_gain_20d_pct": max_gain,
            "hit_5d": is_hit(ret_5d, alpha_5d, c["stance"]),
            "hit_20d": is_hit(ret_20d, alpha_20d, c["stance"]),
            "status": status,
        })
        evaluated.append(c)

    def summarize_bucket(rows: list[dict]) -> dict:
        r5 = [x for x in rows if x["ret_5d_pct"] is not None]
        r20 = [x for x in rows if x["ret_20d_pct"] is not None]
        h5 = [x for x in r5 if x["hit_5d"] is not None]
        h20 = [x for x in r20 if x["hit_20d"] is not None]
        mtm = [x for x in rows if x["status"] != "NO_CANDLE" and x["days_elapsed"] >= 1 and x["ret_now_pct"] is not None]
        return {
            "total": len(rows),
            "n_5d": len(r5),
            "avg_ret_5d_pct": round(sum(x["ret_5d_pct"] for x in r5) / len(r5), 2) if r5 else None,
            "avg_alpha_5d_pct": round(sum(x["alpha_5d_pct"] for x in r5 if x["alpha_5d_pct"] is not None) / max(1, sum(1 for x in r5 if x["alpha_5d_pct"] is not None)), 2) if any(x["alpha_5d_pct"] is not None for x in r5) else None,
            "hit_5d_pct": round(sum(1 for x in h5 if x["hit_5d"]) / len(h5) * 100.0, 1) if h5 else None,
            "n_20d": len(r20),
            "avg_ret_20d_pct": round(sum(x["ret_20d_pct"] for x in r20) / len(r20), 2) if r20 else None,
            "avg_alpha_20d_pct": round(sum(x["alpha_20d_pct"] for x in r20 if x["alpha_20d_pct"] is not None) / max(1, sum(1 for x in r20 if x["alpha_20d_pct"] is not None)), 2) if any(x["alpha_20d_pct"] is not None for x in r20) else None,
            "hit_20d_pct": round(sum(1 for x in h20 if x["hit_20d"]) / len(h20) * 100.0, 1) if h20 else None,
            "n_mtm": len(mtm),
            "avg_ret_now_pct": round(sum(x["ret_now_pct"] for x in mtm) / len(mtm), 2) if mtm else None,
            "avg_alpha_now_pct": round(sum(x["alpha_now_pct"] for x in mtm if x["alpha_now_pct"] is not None) / max(1, sum(1 for x in mtm if x["alpha_now_pct"] is not None)), 2) if any(x["alpha_now_pct"] is not None for x in mtm) else None,
        }

    bull_rows = [x for x in evaluated if x["stance"] == "BULL"]
    watch_rows = [x for x in evaluated if x["stance"] == "WATCH"]
    skip_avoid = [x for x in evaluated if x["stance"] in ("SKIP", "AVOID")]

    mtm_bull = [x for x in bull_rows if x["status"] != "NO_CANDLE" and x["days_elapsed"] >= 1 and x["ret_now_pct"] is not None]
    ranked_bull = sorted(mtm_bull, key=lambda x: (x["alpha_5d_pct"] if x["alpha_5d_pct"] is not None else (x["alpha_now_pct"] if x["alpha_now_pct"] is not None else x["ret_now_pct"])), reverse=True)

    by_ticker: dict[str, dict] = {}
    for x in evaluated:
        # Keep most recent call per ticker for chart badge
        tk = x["ticker"]
        prev = by_ticker.get(tk)
        if prev is None or x["date"] >= prev["date"]:
            by_ticker[tk] = {
                "date": x["date"],
                "stance": x["stance"],
                "tag": x["tag"],
                "source": x["source"],
                "alpha_5d_pct": x["alpha_5d_pct"],
                "alpha_now_pct": x["alpha_now_pct"],
                "ret_now_pct": x["ret_now_pct"],
                "days_elapsed": x["days_elapsed"],
            }

    return {
        "version": "6.2",
        "updated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": "僅公開戰報前瞻點名代號、日期與方向，不含個人持倉及原文內容。",
        "scorecard": {
            "total_calls": len(evaluated),
            "bull": summarize_bucket(bull_rows),
            "watch": summarize_bucket(watch_rows),
            "skip_avoid": summarize_bucket(skip_avoid),
            "best_calls": [{"date": x["date"], "ticker": x["ticker"], "tag": x["tag"], "ret_pct": x["ret_5d_pct"] if x["ret_5d_pct"] is not None else x["ret_now_pct"], "alpha_pct": x["alpha_5d_pct"] if x["alpha_5d_pct"] is not None else x["alpha_now_pct"]} for x in ranked_bull[:3]],
            "worst_calls": [{"date": x["date"], "ticker": x["ticker"], "tag": x["tag"], "ret_pct": x["ret_5d_pct"] if x["ret_5d_pct"] is not None else x["ret_now_pct"], "alpha_pct": x["alpha_5d_pct"] if x["alpha_5d_pct"] is not None else x["alpha_now_pct"]} for x in ranked_bull[-3:][::-1]],
        },
        "by_ticker": by_ticker,
        "calls": evaluated[::-1],
    }


def main():
    try:
        entries = list_target_files()
        print(f"Found {len(entries)} candidate Drive markdown reports.")
        raw_calls: list[dict] = []
        processed = 0
        for e in entries:
            try:
                md = fetch_markdown(e)
            except Exception as exc:
                print(f"WARN fetch {e['name']}: {exc}")
                continue
            processed += 1
            if e["name"].startswith("QM_Daily_Report_"):
                got = parse_qm_daily(md, e["name"])
            elif e["name"].startswith("US_Stock_Momentum_16Charts_V2_"):
                got = parse_16charts(md, e["name"])
            elif e["name"].startswith("US_Market_PostClose_"):
                got = parse_postclose(md, e["name"])
            else:
                got = []
            print(f"  {e['name']} -> {len(got)} calls")
            raw_calls.extend(got)

        ledger = evaluate_calls(raw_calls)
        ledger["reports_scanned"] = processed
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(OUT_FILE, "w", encoding="utf-8") as f:
            json.dump(ledger, f, ensure_ascii=False, indent=2)
        print(f"Saved {OUT_FILE}: {ledger['scorecard']}")
    finally:
        if os.path.exists(TMP_DIR):
            shutil.rmtree(TMP_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
