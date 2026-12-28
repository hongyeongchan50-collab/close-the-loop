#!/usr/bin/env python3
"""〈딱 한 바퀴〉 v4.1 느린 응답·타임아웃 UI 모의 테스트 (Playwright).

로컬 정적 서버(public/)를 띄우고 Playwright route 지연으로
  1) data/puzzles.json 이 느리게 오면(1.5초 기준 초과) 인라인 안내
     "데이터를 불러오는 데 시간이 걸리고 있어요. 잠시만 기다려 주세요…" 가 뜨고,
     응답이 오면 사라지며 보드가 정상 렌더된다.
  2) data/puzzles.json 이 타임아웃(AbortController)되면
     "응답이 너무 늦거나 연결이 불안정해요." + '다시 시도' 버튼이 뜨고,
     '다시 시도' 클릭으로 정상 복구된다.

실행: python3 scripts/test_slow_ui.py
"""
from __future__ import annotations

import functools
import http.server
import os
import socket
import sys
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent.parent
PUBLIC = BASE / "public"
DEFAULT_CHROMIUM = "/workspace/.browser-tools/hs/headless-shell/headless_shell"
DEFAULT_LIBS = "/workspace/.browser-tools/libs"
SLOW_TEXT = "데이터를 불러오는 데 시간이 걸리고 있어요. 잠시만 기다려 주세요…"
LATE_TEXT = "응답이 너무 늦거나 연결이 불안정해요."


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass


def start_server(directory: Path):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    handler = functools.partial(QuietHandler, directory=str(directory))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{port}"


def main():
    results = []

    def check(name, cond, detail=""):
        results.append((name, bool(cond)))
        print(("PASS " if cond else "FAIL ") + name + ((" — " + str(detail)[:200]) if detail else ""))

    srv, base = start_server(PUBLIC)
    try:
        with sync_playwright() as pw:
            exe = os.environ.get("CHROMIUM_PATH", DEFAULT_CHROMIUM)
            libs = os.environ.get("CHROMIUM_LIBS", DEFAULT_LIBS)
            env = dict(os.environ)
            if libs and os.path.isdir(libs) and "LD_LIBRARY_PATH" not in env:
                env["LD_LIBRARY_PATH"] = libs
            browser = pw.chromium.launch(executable_path=exe, args=["--no-sandbox"], env=env)

            # ---------------------------------------------------- 1) 느린 응답 안내
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            ctx.add_init_script("window.__GENRANK_BOOT__ = { slowNoticeMs: 250, fetchTimeoutMs: 8000 };")
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
            page.route("**/data/puzzles.json", lambda route: (time.sleep(0.9), route.continue_()))
            page.goto(base + "/", wait_until="commit")
            page.wait_for_selector("#load-status:not([hidden])", timeout=4000)
            st = page.inner_text("#load-status")
            check("1) 느린 응답: 1.5초 기준 초과 시 인라인 지연 안내 문구 표시", SLOW_TEXT in st, st[:90])
            page.wait_for_selector("#board .node", timeout=8000)
            page.wait_for_function("document.querySelector('#load-status').hidden === true", timeout=4000)
            check("1b) 응답 도착 후 느린 응답 안내 숨김 · 보드 정상 렌더 · 콘솔 에러 0",
                  page.locator("#board .node").count() >= 4 and len(errors) == 0,
                  f"nodes={page.locator('#board .node').count()} errors={errors[:2]}")
            ctx.close()

            # ---------------------------------------------------- 2) puzzles.json 타임아웃 → 다시 시도
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            ctx.add_init_script("window.__GENRANK_BOOT__ = { slowNoticeMs: 120, fetchTimeoutMs: 600 };")
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            flag = {"hang": True}

            def route_puzzles(route):
                if flag["hang"]:
                    time.sleep(1.2)          # 600ms 타임아웃보다 늦게 응답
                    try:
                        route.continue_()
                    except Exception:
                        pass
                else:
                    route.continue_()

            page.route("**/data/puzzles.json", route_puzzles)
            page.goto(base + "/", wait_until="commit")
            page.wait_for_selector("#load-error:not([hidden])", timeout=6000)
            err_text = page.inner_text("#load-error")
            check("2) 타임아웃: '응답이 너무 늦거나 연결이 불안정해요.' + '다시 시도' 버튼",
                  LATE_TEXT in err_text and page.is_visible("#btn-retry") and page.inner_text("#btn-retry") == "다시 시도" and
                  page.locator("#load-status").is_hidden(),
                  err_text[:110])
            flag["hang"] = False
            page.click("#btn-retry")
            page.wait_for_selector("#board .node", timeout=8000)
            check("2b) '다시 시도' 클릭 → 보드 복구 · 오류/지연 안내 숨김 · 페이지 예외 0",
                  page.locator("#load-error").is_hidden() and page.locator("#load-status").is_hidden() and len(errors) == 0,
                  f"nodes={page.locator('#board .node').count()} errors={errors[:2]}")
            ctx.close()

            # ---------------------------------------------------- 3) insights.json 타임아웃 → 다시 시도
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            ctx.add_init_script("window.__GENRANK_BOOT__ = { slowNoticeMs: 120, fetchTimeoutMs: 600 };")
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            iflag = {"fail": True}

            def route_insights(route):
                if iflag["fail"]:
                    route.fulfill(status=500, content_type="application/json", body='{"error":"mock"}')
                else:
                    route.continue_()

            page.route("**/data/insights.json", route_insights)
            page.goto(base + "/", wait_until="load")
            page.wait_for_selector("#board .node", timeout=8000)
            page.wait_for_selector("#insights-status:not([hidden])", timeout=4000)
            ins_text = page.inner_text("#insights-status")
            check("3) insights.json 실패: 인사이트 섹션 인라인 안내 + '다시 시도' · 보드는 정상",
                  "다시 시도" in ins_text and page.is_visible("#btn-insights-retry") and
                  page.locator("#board .node").count() >= 4, ins_text[:110])
            iflag["fail"] = False
            page.click("#btn-insights-retry")
            page.wait_for_function("document.querySelector('#insights-status').hidden === true", timeout=4000)
            check("3b) 인사이트 '다시 시도' → 안내 숨김 · 페이지 예외 0",
                  page.locator("#insights-status").is_hidden() and len(errors) == 0, f"errors={errors[:2]}")
            ctx.close()

            # ---------------------------------------------------- 4) insights.json 타임아웃 문구
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            ctx.add_init_script("window.__GENRANK_BOOT__ = { slowNoticeMs: 100, fetchTimeoutMs: 500 };")
            page = ctx.new_page()

            def route_insights_hang(route):
                time.sleep(1.0)
                try:
                    route.continue_()
                except Exception:
                    pass

            page.route("**/data/insights.json", route_insights_hang)
            page.goto(base + "/", wait_until="commit")
            page.wait_for_selector("#insights-status.is-error:not([hidden])", timeout=5000)
            ins_text = page.inner_text("#insights-status")
            check("4) insights.json 타임아웃: '응답이 너무 늦거나 연결이 불안정해요.' 안내 표시",
                  LATE_TEXT in ins_text and page.locator("#btn-insights-retry").is_visible(), ins_text[:110])
            ctx.close()

            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()

    passed = sum(1 for _, ok in results if ok)
    print(f"\n=== 느린 응답·타임아웃 UI 모의 테스트 {passed}/{len(results)} 통과 ===")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
