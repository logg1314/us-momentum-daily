#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
war_room_smoke_test.py — Automated Broken-Page & Compliance Smoke Guard (V6.5 #9).

Runs static syntax/data/compliance checks plus a headless Chromium render check
across Desktop (1440x900) and Mobile (360x800) so no AI conversation or daily
auto-update can push a broken War Room page live.
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import re
import socketserver
import subprocess
import sys
import threading

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
INDEX_HTML = os.path.join(REPO_ROOT, "index.html")
WORKER_JS = os.path.join(REPO_ROOT, "cloudflare_worker.js")

SIMPLIFIED_PROBE = set("盘广压户权抛转涨线仓观险动击")
REQUIRED_DATA = [
    ("data/summary.json", ["latest_date", "reports_by_date"]),
    ("data/screener.json", ["candidates"]),
    ("data/universe_screener.json", ["cols", "rows"]),
    ("data/paper_trade.json", ["account", "trades", "shadow_exit_comparison"]),
    ("data/ticker_wiki_zh.json", []),
    ("data/exit_lab_summary.json", ["results", "promoted_rule"]),
]


def _fail(msg: str) -> None:
    print(f"[SMOKE_GUARD_FAIL] {msg}", file=sys.stderr)
    sys.exit(1)


def check_inline_js() -> None:
    node_code = r"""
const fs = require("fs");
const vm = require("vm");
const html = fs.readFileSync(process.argv[1], "utf8");
const re = /<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/gi;
let m, i = 0, errs = 0;
while ((m = re.exec(html)) !== null) {
  i++;
  const code = m[1];
  if (!code.trim()) continue;
  try {
    new vm.Script(code, { filename: "inline_" + i + ".js" });
  } catch (e) {
    errs++;
    console.error("INLINE_JS_ERROR #" + i + ": " + e.message);
  }
}
if (i === 0 || errs > 0) process.exit(1);
console.log("INLINE_JS_OK scripts=" + i);
"""
    res = subprocess.run(["node", "-e", node_code, INDEX_HTML], capture_output=True, text=True)
    if res.returncode != 0:
        _fail(f"Inline JS syntax error:\n{res.stdout}\n{res.stderr}")
    print(res.stdout.strip())


def check_worker_js() -> None:
    if not os.path.exists(WORKER_JS):
        return
    with open(WORKER_JS, "r", encoding="utf-8") as f:
        src = f.read()
    res = subprocess.run(["node", "--input-type=module", "--check"], input=src, capture_output=True, text=True)
    if res.returncode != 0:
        _fail(f"Worker JS syntax error:\n{res.stderr}")
    print("WORKER_JS_OK")


def check_data_and_compliance() -> None:
    with open(INDEX_HTML, "r", encoding="utf-8") as f:
        html = f.read()

    # No native blocking alert() calls in JS (allow comments or custom names like toast/showAlert)
    bad_alert = re.search(r"(?<![A-Za-z0-9_$.])(?:window\.)?alert\s*\(", html)
    if bad_alert:
        _fail(f"Forbidden native alert() found near offset {bad_alert.start()}")

    secret_patterns = [
        r"sk-[A-Za-z0-9]{20,}",
        r"ghp_[A-Za-z0-9]{20,}",
        r"AIzaSy[A-Za-z0-9_-]{30,}",
    ]
    for pat in secret_patterns:
        if re.search(pat, html):
            _fail(f"Potential hardcoded secret matched pattern {pat} in index.html")

    for bad_term in ("EVANGELION", "初號機", "新世紀福音"):
        if bad_term in html.upper() or bad_term in html:
            _fail(f"Forbidden copyrighted term found in index.html: {bad_term}")

    for rel, req_keys in REQUIRED_DATA:
        full = os.path.join(REPO_ROOT, rel)
        if not os.path.exists(full):
            _fail(f"Missing required data file: {rel}")
        try:
            with open(full, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:
            _fail(f"Invalid JSON in {rel}: {exc}")
        if not isinstance(data, dict) or not data:
            _fail(f"Empty or non-object JSON in {rel}")
        for k in req_keys:
            if k not in data:
                _fail(f"Missing key '{k}' in {rel}")

    with open(os.path.join(REPO_ROOT, "data/summary.json"), "r", encoding="utf-8") as f:
        summary = json.load(f)
    latest_dt = summary.get("latest_date") or ""
    rep = (summary.get("reports_by_date") or {}).get(latest_dt) or {}
    tldr = str(((rep.get("ai_brief") or {}).get("tldr")) or "")
    simp_hits = sorted(set(tldr) & SIMPLIFIED_PROBE)
    if simp_hits:
        _fail(f"Simplified Chinese detected in summary.json ({latest_dt}) ai_brief.tldr: {''.join(simp_hits)}")
    print(f"DATA_AND_COMPLIANCE_OK latest_date={latest_dt}")


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class _ReuseTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def check_headless_browser() -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        _fail("playwright is not installed in Python environment")

    handler = functools.partial(_QuietHandler, directory=REPO_ROOT)
    httpd = _ReuseTCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    page_errors: list[str] = []
    try:
        with sync_playwright() as p:
            launch_kwargs = {"headless": True, "args": ["--no-sandbox", "--disable-gpu"]}
            chrome_path = "/usr/bin/google-chrome"
            if os.path.exists(chrome_path):
                launch_kwargs["executable_path"] = chrome_path
            browser = p.chromium.launch(**launch_kwargs)
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()

            def _route_guard(route):
                url = route.request.url
                if (
                    url.startswith("http://127.0.0.1")
                    or url.startswith("http://localhost")
                    or url.startswith("data:")
                    or url.startswith("blob:")
                    or "cdn.tailwindcss.com" in url
                ):
                    route.continue_()
                else:
                    route.abort()

            page.route("**/*", _route_guard)
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="domcontentloaded", timeout=20000)
            page.wait_for_function(
                "() => { const el = document.getElementById('ai-tldr'); return el && el.textContent && el.textContent.trim() !== '--' && el.textContent.trim().length > 2; }",
                timeout=15000,
            )

            tldr_txt = (page.locator("#ai-tldr").text_content() or "").strip()
            candle_txt = (page.locator("#candle-title").text_content() or "").strip()
            if not tldr_txt or not candle_txt:
                _fail(f"Empty core DOM text: ai-tldr={tldr_txt!r}, candle-title={candle_txt!r}")

            for tab_key in ("futures", "screener", "paper", "combat"):
                btn = page.locator(f'button[data-rail-tab="{tab_key}"]').first
                btn.click(timeout=5000)
                page.wait_for_timeout(350)

            # Check Tab 04 V6.5 containers populated
            page.locator('button[data-rail-tab="paper"]').first.click(timeout=5000)
            page.wait_for_timeout(500)
            lsb_len = page.eval_on_selector("#pt-lockout-shadow-kpis", "el => el ? el.innerHTML.trim().length : 0")
            el_len = page.eval_on_selector("#pt-exit-lab-box", "el => el ? el.innerHTML.trim().length : 0")
            sh_cards = page.eval_on_selector_all("#pt-shadow-exit-box > div", "els => els.length")
            if lsb_len <= 0 or el_len <= 0 or sh_cards < 4:
                _fail(f"Tab 04 V6.5 check failed: lsb_len={lsb_len}, el_len={el_len}, sh_cards={sh_cards}")

            # Check Tab 05 visible
            page.locator('button[data-rail-tab="combat"]').first.click(timeout=5000)
            page.wait_for_timeout(250)
            combat_hidden = page.eval_on_selector("#view-combat", "el => el.classList.contains('hidden')")
            if combat_hidden:
                _fail("Tab 05 #view-combat remained hidden after click")

            # Mobile 360x800 horizontal overflow check on Tab 04 and Tab 01 (requires Tailwind CSS)
            has_tw = page.evaluate("() => Boolean(window.tailwind)")
            page.set_viewport_size({"width": 360, "height": 800})
            if has_tw:
                for tab_key in ("paper", "equities"):
                    page.evaluate("(t) => { if (typeof switchMainTab === 'function') switchMainTab(t); }", tab_key)
                    page.wait_for_timeout(350)
                    ov = page.evaluate("() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth })")
                    if ov["sw"] > ov["cw"] + 1:
                        _fail(f"Mobile 360px horizontal overflow on tab={tab_key}: scrollWidth={ov['sw']} > clientWidth={ov['cw']}")
            else:
                print("WARN: Tailwind CDN unavailable offline; skipped 360px overflow assertion.")

            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()

    if page_errors:
        _fail("Uncaught JS pageerror(s):\n" + "\n".join(page_errors))
    print("HEADLESS_BROWSER_OK desktop=1440x900 mobile=360x800 page_errors=0")


def main() -> None:
    check_inline_js()
    check_worker_js()
    check_data_and_compliance()
    check_headless_browser()
    print("[SMOKE_GUARD_OK]")


if __name__ == "__main__":
    main()
