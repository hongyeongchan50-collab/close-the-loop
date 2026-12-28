#!/usr/bin/env python3
"""fetch_weekly.py 오프라인 모의 테스트.

로컬 모의 GenRank 서버(127.0.0.1)를 띄우고 실제 fetch_weekly.py 를 서브프로세스로 돌려
  1) 같은 주면 호출 1건으로 끝나고 아무것도 바꾸지 않는다.
  2) 새 주 수집이 실패(HTTP 500)하면 puzzles.json 이 바이트 단위로 그대로이고 tmp 파일도 남지 않는다.
  3) 새 주(2027-01-03 모의) 데이터로 성공하면 임시 파일 검증 뒤 원자적으로 교체된다.
     이어서 같은 서버에 다시 돌리면 ETag 캐시(304)로 최신 주를 확인하고 끝난다.
  4) 429 + Retry-After 를 받으면 자고 재시도해 성공한다.
  5) 5xx(500) 은 지수 백오프로 재시도하고, 계속 실패하면 이전 판을 유지한다.
  6) 느린 응답(--slow-threshold 초과)은 '느린 응답' 안내 로그를 남긴다.
  7) 응답이 --timeout 을 넘으면 '응답 시간 초과'로 중단하고 이전 판을 유지한다.
를 확인한다.

모의 서버 데이터는 ../api_probe/raw · raw_v2 의 2026-12-27 응답을 2027-01-03 으로 옮긴 것이다.
실제 API 호출 0건. 키는 더미 문자열(dummy-test-key)만 쓴다.

실행: python3 scripts/test_fetch_weekly.py
"""
from __future__ import annotations

import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MVP = HERE.parent
PROBE = MVP.parent / "api_probe"
SCRIPT = HERE / "fetch_weekly.py"
OLD_WEEK = "2026-12-27"
NEW_WEEK = "2027-01-03"


def load_source_json(name):
    for d in (PROBE / "raw", PROBE / "raw_v2"):
        p = d / name
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    raise FileNotFoundError(name)


def shift_strings(obj, old, new):
    if isinstance(obj, dict):
        return {k: shift_strings(v, old, new) for k, v in obj.items()}
    if isinstance(obj, list):
        return [shift_strings(v, old, new) for v in obj]
    if isinstance(obj, str):
        return obj.replace(old, new)
    return obj


class MockState:
    def __init__(self):
        self.mode = "unchanged"   # unchanged | fail500 | ok | retry429 | retry500 | slow | hang
        self.hits = []
        self.retry_triggered = False
        self.lock = threading.Lock()
        self.selection = json.loads((MVP / "scripts" / "selection.json").read_text(encoding="utf-8"))
        self.cache = {}

    def reset(self, mode):
        with self.lock:
            self.mode = mode
            self.hits = []
            self.retry_triggered = False


STATE = MockState()


def build_body(path, query):
    """경로 → 모의 응답 JSON."""
    qs = {}
    for kv in query.split("&"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            qs[k] = v
    parts = path.strip("/").split("/")
    # parts: api v2 ...
    route = parts[2:]
    mode = STATE.mode
    week = OLD_WEEK if mode in ("unchanged", "slow", "hang", "retry500") else NEW_WEEK

    if route == ["runs"]:
        base = load_source_json("runs_ko.json")
        if week == NEW_WEEK:
            new_run = None
            for r in base["runs"]:
                if r.get("week_start") == OLD_WEEK and r.get("scope") == "national" and r.get("language") == "ko":
                    new_run = dict(r)
            new_run = dict(new_run)
            new_run["week_start"] = NEW_WEEK
            new_run["id"] = "mock-run-" + NEW_WEEK
            new_run["completed_at"] = "2027-01-02T16:30:00+00:00"
            base["runs"] = [new_run] + [r for r in base["runs"] if r.get("week_start") != NEW_WEEK]
        return base

    if route[0] == "categories" and len(route) == 2:
        key = route[1]
        cat = load_source_json(f"category_{key}.json")
        if week == NEW_WEEK:
            cat["rollup"]["latest_week"] = NEW_WEEK
        return cat

    if route[0] == "categories" and len(route) == 3 and route[2] == "questions":
        key = route[1]
        qsdata = load_source_json(f"questions_{key}.json")
        if week == NEW_WEEK:
            for q in qsdata["questions"]:
                if q.get("weeks_measured"):
                    q["weeks_measured"] = q["weeks_measured"] + 1
        return qsdata

    if route[0] == "questions" and len(route) == 3 and route[2] == "results":
        slug = route[1]
        res = load_source_json(f"qresults_{slug}.json")
        if week == NEW_WEEK:
            res = shift_strings(res, OLD_WEEK, NEW_WEEK)
        return res

    raise KeyError("/".join(route))


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, status, body=b"", extra=None):
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "private, max-age=60")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # 타임아웃으로 클라이언트가 먼저 끊은 경우(모의 hang 테스트)

    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer dummy-test-key":
            self._send(401, json.dumps({"error": "unauthorized", "code": "UNAUTHORIZED"}).encode())
            return
        parsed = self.path.split("?", 1)
        path = parsed[0]
        query = parsed[1] if len(parsed) > 1 else ""
        mode = STATE.mode
        with STATE.lock:
            STATE.hits.append(path)
        # 느린 응답 · 타임아웃 모의 지연
        if path == "/api/v2/runs" and mode == "slow":
            time.sleep(0.35)
        if path == "/api/v2/runs" and mode == "hang":
            time.sleep(2.5)
        if path == "/api/v2/runs" and mode == "retry500" and not STATE.retry_triggered:
            STATE.retry_triggered = True
            self._send(500, json.dumps({"error": "mock failure", "code": "INTERNAL_ERROR"}).encode())
            return
        try:
            data = build_body(path, query)
        except KeyError:
            self._send(404, json.dumps({"error": "not found", "code": "NOT_FOUND"}).encode())
            return
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        etag = '"' + hashlib.md5(body).hexdigest() + '"'

        if mode == "fail500" and path.startswith("/api/v2/questions/"):
            self._send(500, json.dumps({"error": "mock failure", "code": "INTERNAL_ERROR"}).encode())
            return
        if mode == "retry429" and path.startswith("/api/v2/questions/") and not STATE.retry_triggered:
            STATE.retry_triggered = True
            self._send(429, json.dumps({"error": "mock rate limited", "code": "RATE_LIMITED",
                                        "retry_after_seconds": 0}).encode(),
                       {"Retry-After": "0"})
            return
        if self.headers.get("If-None-Match") == etag:
            self._send(304, b"", {"ETag": etag})
            return
        self._send(200, body, {"ETag": etag})


def sha256(p: Path):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run_fetch(api_base, data_path, cache_dir, extra=None, quiet=True):
    env = dict(os.environ)
    env["GENRANK_API_KEY"] = "dummy-test-key"
    cmd = [sys.executable, str(SCRIPT), "--api-base", api_base, "--data-path", str(data_path),
           "--cache-dir", str(cache_dir), "--min-gap", "0.02", "--max-calls", "90",
           "--max-retry-wait", "30"] + (["--quiet"] if quiet else []) + (extra or [])
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=str(MVP))
    return r


def main():
    results = []

    def check(name, cond, detail=""):
        results.append((name, bool(cond), detail))
        print(("PASS " if cond else "FAIL ") + name + ((" — " + str(detail)[:220]) if detail else ""))

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    api_base = f"http://127.0.0.1:{port}/api/v2"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    tmp = Path(tempfile.mkdtemp(prefix="genrank-weekly-test-"))
    try:
        real_data = MVP / "public" / "data" / "puzzles.json"
        # ---------------------------------------------------------- 1) 같은 주
        STATE.reset("unchanged")
        before = sha256(real_data)
        r = run_fetch(api_base, real_data, tmp / "cache-unchanged")
        after = sha256(real_data)
        tmp_left = (real_data.parent / ".puzzles.json.tmp").exists()
        check("1) 같은 주(2026-12-27): exit 0 · 호출 1건 · 파일 불변 · tmp 없음",
              r.returncode == 0 and len(STATE.hits) == 1 and before == after and not tmp_left,
              f"rc={r.returncode} hits={len(STATE.hits)} same={before == after} tmp={tmp_left}")

        # ---------------------------------------------------------- 2) 실패 시 이전 판 유지
        STATE.reset("fail500")
        before = sha256(real_data)
        r = run_fetch(api_base, real_data, tmp / "cache-fail")
        after = sha256(real_data)
        tmp_left = (real_data.parent / ".puzzles.json.tmp").exists()
        cache_meta_ok = (tmp / "cache-fail" / "http_meta.json").exists()
        check("2) 새 주 수집 중 HTTP 500: exit≠0 · puzzles.json 바이트 동일 · tmp 없음",
              r.returncode != 0 and before == after and not tmp_left,
              f"rc={r.returncode} hits={len(STATE.hits)} same={before == after} tmp={tmp_left}")
        check("2b) 실패 메시지에 '이전 판 유지' 포함 · ETag 캐시 파일 생성", "이전 판 유지" in r.stderr and cache_meta_ok,
              r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "")
        check("2c) 실패 후에도 기존 데이터는 2026-12-27 그대로",
              json.loads(real_data.read_text(encoding="utf-8"))["meta"]["weekStart"] == OLD_WEEK)

        # ---------------------------------------------------------- 3) 성공 · 원자적 교체 · ETag 304
        work = tmp / "work"
        (work / "public").parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(MVP / "public", work / "public")
        data_path = work / "public" / "data" / "puzzles.json"
        old_hash = sha256(data_path)
        old_counts = json.loads(data_path.read_text(encoding="utf-8"))["meta"]["counts"]
        STATE.reset("ok")
        r = run_fetch(api_base, data_path, work / ".cache")
        new_data = json.loads(data_path.read_text(encoding="utf-8")) if data_path.exists() else {}
        tmp_left = (data_path.parent / ".puzzles.json.tmp").exists()
        meta_cache = work / ".cache" / "http_meta.json"
        cache_ok = meta_cache.exists() and len(json.loads(meta_cache.read_text(encoding="utf-8"))) > 0
        check("3) 새 주 모의 데이터 성공: exit 0 · weekStart=2027-01-03 · 판 수 유지 · 원자적 교체",
              r.returncode == 0 and new_data.get("meta", {}).get("weekStart") == NEW_WEEK and
              new_data["meta"]["counts"]["puzzles"] == old_counts["puzzles"] and not tmp_left and sha256(data_path) != old_hash,
              f"rc={r.returncode} week={new_data.get('meta', {}).get('weekStart')} puzzles={new_data.get('meta', {}).get('counts', {}).get('puzzles')} (이전 {old_counts['puzzles']})")
        check("3b) ETag 캐시(.cache/http_meta.json) 저장 · 공개 데이터에 키/원문 없음",
              cache_ok and all(p not in json.dumps(new_data) for p in ("grk_", "Bearer", "Authorization", "response_text")),
              f"cache_entries={len(json.loads(meta_cache.read_text(encoding='utf-8'))) if meta_cache.exists() else 0}")
        ssg_page = work / "public" / "play" / "sw-6-01" / "index.html"
        ssg_ok = ssg_page.exists() and NEW_WEEK in ssg_page.read_text(encoding="utf-8", errors="replace") and \
            (work / "public" / "og" / "sw-6-01.png").exists() and (work / "public" / "sitemap.xml").exists()
        check("3b2) 교체 뒤 SSG 재생성(fetch_weekly 연동): play/sw-6-01/index.html 새 측정 주 · OG · sitemap",
              ssg_ok, f"page={ssg_page.exists()}")
        ins_path = work / "public" / "data" / "insights.json"
        idx_path = work / "public" / "index.html"
        ord_page = work / "public" / "play" / "gm-4-13" / "index.html"
        v4_ok = (ins_path.exists() and json.loads(ins_path.read_text(encoding="utf-8")).get("weekStart") == NEW_WEEK and
                 idx_path.exists() and NEW_WEEK in idx_path.read_text(encoding="utf-8", errors="replace") and
                 ord_page.exists() and NEW_WEEK in ord_page.read_text(encoding="utf-8", errors="replace"))
        check("3b3) 교체 뒤 v4 산출물 재생성: data/insights.json 새 측정 주 · index.html 새 측정 주 · 비대표 판(gm-4-13) SSG 갱신",
              v4_ok, f"insights={ins_path.exists()} index={idx_path.exists()} nonFeatured={ord_page.exists()}")
        # 두 번째 실행: /runs 가 304 → 캐시 본문으로 최신 주 확인 → 변경 없음
        hits_before = len(STATE.hits)
        r2 = run_fetch(api_base, data_path, work / ".cache")
        hits2 = STATE.hits[hits_before:]
        check("3c) 두 번째 실행: If-None-Match 304 캐시로 최신 주 확인 · 호출 1건 · 파일 불변",
              r2.returncode == 0 and hits2 == ["/api/v2/runs"] and len(hits2) == 1,
              f"rc={r2.returncode} hits={hits2}")

        # ---------------------------------------------------------- 4) 429 백오프 후 성공
        work2 = tmp / "work2"
        shutil.copytree(work / "public", work2 / "public")
        # 이전 데이터를 2026-12-27로 되돌려 새 주로 인식하게 한다
        shutil.copyfile(real_data, work2 / "public" / "data" / "puzzles.json")
        STATE.reset("retry429")
        r3 = run_fetch(api_base, work2 / "public" / "data" / "puzzles.json", work2 / ".cache")
        d3 = json.loads((work2 / "public" / "data" / "puzzles.json").read_text(encoding="utf-8"))
        check("4) 429 + Retry-After: 재시도 후 성공 · weekStart=2027-01-03",
              r3.returncode == 0 and STATE.retry_triggered and d3.get("meta", {}).get("weekStart") == NEW_WEEK,
              f"rc={r3.returncode} retried={STATE.retry_triggered} week={d3.get('meta', {}).get('weekStart')}")

        # ---------------------------------------------------------- 5) --max-calls 예산 초과 시 중단
        work3 = tmp / "work3"
        shutil.copytree(work / "public", work3 / "public")
        shutil.copyfile(real_data, work3 / "public" / "data" / "puzzles.json")
        before3 = sha256(work3 / "public" / "data" / "puzzles.json")
        STATE.reset("ok")
        r4 = run_fetch(api_base, work3 / "public" / "data" / "puzzles.json", work3 / ".cache", ["--max-calls", "5"])
        after3 = sha256(work3 / "public" / "data" / "puzzles.json")
        check("5) --max-calls 5 예산 초과: exit≠0 · 파일 불변 · tmp 없음",
              r4.returncode != 0 and before3 == after3 and not (work3 / "public" / "data" / ".puzzles.json.tmp").exists(),
              f"rc={r4.returncode} hits={len(STATE.hits)}")

        # ---------------------------------------------------------- 6) 5xx 백오프 재시도
        STATE.reset("retry500")
        r5 = run_fetch(api_base, real_data, tmp / "cache-retry500", quiet=False)
        check("6) HTTP 500 1회 → 지수 백오프(1초) 뒤 재시도 성공 · '백오프' 상태 메시지 출력",
              r5.returncode == 0 and STATE.retry_triggered and"HTTP 500" in r5.stdout and "백오프" in r5.stdout and
              "재시도 (1/2)" in r5.stdout,
              f"rc={r5.returncode} {r5.stdout.strip().splitlines()[0][:160] if r5.stdout.strip() else ''}")

        # ---------------------------------------------------------- 7) 느린 응답 안내
        STATE.reset("slow")
        r6 = run_fetch(api_base, real_data, tmp / "cache-slow", ["--slow-threshold", "0.05"], quiet=False)
        check("7) 느린 응답(350ms > 기준 0.05s): '느린 응답' 안내 로그 · exit 0 · 파일 불변",
              r6.returncode == 0 and "느린 응답" in r6.stdout and sha256(real_data) == before,
              f"rc={r6.returncode} {[l for l in r6.stdout.splitlines() if '느린 응답' in l][:1]}")

        # ---------------------------------------------------------- 8) 타임아웃 중단
        STATE.reset("hang")
        r7 = run_fetch(api_base, real_data, tmp / "cache-hang", ["--timeout", "0.4"])
        check("8) 응답 시간 초과(--timeout 0.4s): exit≠0 · '응답 시간 초과' · 이전 판 유지 · 파일 불변",
              r7.returncode != 0 and "응답 시간 초과" in r7.stderr and "이전 판 유지" in r7.stderr and
              sha256(real_data) == before,
              f"rc={r7.returncode} {r7.stderr.strip().splitlines()[-1][:160] if r7.stderr.strip() else ''}")
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n=== fetch_weekly 모의 테스트 {passed}/{len(results)} 통과 ===")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
