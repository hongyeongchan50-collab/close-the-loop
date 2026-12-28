#!/usr/bin/env python3
"""〈딱 한 바퀴〉 주간 자동 갱신 파이프라인 — GenRank.com 공개 API v2 호출 코드 (v4.1).

이 파일이 실제로 호출하는 GenRank.com API v2 경로 5개는 아래 ENDPOINTS 상수와 같다.
  runs              GET https://www.genrank.com/api/v2/runs?language=ko&weeks=4
  categories        GET https://www.genrank.com/api/v2/categories?language=ko&limit=1000&offset=0   (초기 수집 전용)
  category          GET https://www.genrank.com/api/v2/categories/{key}?language=ko
  categoryQuestions GET https://www.genrank.com/api/v2/categories/{key}/questions?language=ko&limit=200&offset=0
  questionResults   GET https://www.genrank.com/api/v2/questions/{slug}/results?language=ko

흐름(모두 로컬/CI에서 실행, 브라우저는 API를 부르지 않음):
  1. GET /runs?language=ko&weeks=4 로 최신 'completed' 국내(ko) 측정 주를 확인한다.
     지금 public/data/puzzles.json 의 meta.weekStart 와 같으면 아무것도 바꾸지 않고 끝난다(호출 1건).
  2. 새 주라면 scripts/selection.json 의 큐레이션 문항(카테고리 6개 · 문항 70개)만
     카테고리 상세 · 문항 목록 · 문항 결과(/questions/{slug}/results)로 받아
     .cache/raw/<week>/ 에 원시 응답을 저장한다(저장소 밖 · gitignore).
  3. scripts/build_puzzles.py 를 그 주의 raw만으로 돌려 임시 파일(public/data/.puzzles.json.tmp)에 만든다.
     빌드는 판 검증(초기 단순 충돌 1건 · 1회 교환 해법 · 배정 유효)과 누출 검사를 스스로 통과해야만
     임시 파일에 쓴다.
  4. fetch_weekly가 임시 파일을 한 번 더 독립 검증한다:
     · meta.weekStart == 새 주 · 판 수 >= --min-puzzles · 모든 판 initial.conflict 1건 · 해법 배정 유효
     · 누출 0건(금지 패턴 · 원문 발췌 · 160자 초과 문자열)
     모두 PASS일 때만 os.replace(tmp, puzzles.json)로 원자적 교체한다.
  5. 어느 단계에서든 실패(네트워크·429/5xx·예산 초과·빌드 실패·검증 실패)하면 tmp를 지우고
     기존 public/data/puzzles.json 을 그대로 둔 채 0이 아닌 코드로 끝난다.

안전 장치:
  - 키는 환경변수 GENRANK_API_KEY 에서만 읽는다(출력·로그·파일에 쓰지 않음).
  - ETag / If-Modified-Since 캐시: .cache/http_meta.json (+ 본문 .cache/bodies/). 304면 캐시 본문을 쓴다.
  - 요청 간 최소 간격 --min-gap(기본 6.5초: 일요일 분당 10건 한도 대응), 총 호출 상한 --max-calls(기본 90).
  - 요청마다 명시적 timeout(--timeout, 기본 45초). 초과하면 재시도 없이 '응답 시간 초과'로 중단한다.
  - 응답이 --slow-threshold(기본 5초)보다 느리면 호출 로그에 '느린 응답' 안내를 남긴다.
  - 429/5xx(500·502·503·504)는 백오프 뒤 최대 2회 재시도: 429 는 Retry-After(없으면 30초),
    5xx 는 Retry-After 또는 1초→2초 지수 백오프. QUOTA_EXCEEDED 이거나 대기가 --max-retry-wait 초과면 중단.

사용:
  GENRANK_API_KEY="$GENRANK_API_KEY" python3 scripts/fetch_weekly.py
  python3 scripts/fetch_weekly.py --force                 # 같은 주라도 강제 재수집·재빌드
  python3 scripts/fetch_weekly.py --timeout 45 --slow-threshold 5   # 느린 응답·타임아웃 기준(초)
  python3 scripts/fetch_weekly.py --api-base http://127.0.0.1:8765/api/v2   # 모의 테스트
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent  # mvp/
KST = timezone(timedelta(hours=9))

# ── GenRank.com 공개 API v2 호출 경로 (이 파이프라인이 쓰는 5개 전부) ─────────────────
API_BASE_URL = "https://www.genrank.com/api/v2"
ENDPOINTS = {
    "runs": "/runs?language=ko&weeks=4",
    "categories": "/categories?language=ko&limit=1000&offset=0",
    "category": "/categories/{key}?language=ko",
    "categoryQuestions": "/categories/{key}/questions?language=ko&limit=200&offset=0",
    "questionResults": "/questions/{slug}/results?language=ko",
}
DEFAULT_API_BASE = API_BASE_URL  # --api-base 미지정 시 기본값(모의 테스트에서만 덮어씀)
RETRY_STATUSES = (429, 500, 502, 503, 504)  # 429 요청 한도 · 5xx 서버 오류는 백오프 뒤 재시도


def endpoint(name, **params):
    """ENDPOINTS[name] 경로를 완성한다. 예: endpoint("questionResults", slug="ai-best-general")."""
    path = ENDPOINTS[name]
    return path.format(**params) if params else path

BANNED_PUBLIC = [
    ("API 키 접두사", re.compile(r"grk_[A-Za-z0-9]")),
    ("Bearer 인증 헤더", re.compile(r"\bBearer\b")),
    ("Authorization 헤더", re.compile(r"\bAuthorization\b")),
    ("원문 답변 필드", re.compile(r'"(response_text|citations|raw_answer|answer_text)"')),
]


class FetchError(RuntimeError):
    pass


class BudgetExceeded(FetchError):
    pass


def now_kst():
    return datetime.now(KST).isoformat(timespec="seconds")


class ApiClient:
    """ETag/If-Modified-Since 캐시 · 속도 제한 · 백오프 · 호출 상한을 지키는 최소 클라이언트."""

    def __init__(self, api_base, key, cache_dir, min_gap, max_calls, timeout=45,
                 slow_threshold=5.0, max_retry_wait=120, quiet=False):
        self.api_base = api_base.rstrip("/")
        self.key = key
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.bodies_dir = self.cache_dir / "bodies"
        self.bodies_dir.mkdir(parents=True, exist_ok=True)
        self.meta_path = self.cache_dir / "http_meta.json"
        self.log_path = self.cache_dir / "calls.jsonl"
        self.cache = {}
        if self.meta_path.exists():
            try:
                self.cache = json.loads(self.meta_path.read_text(encoding="utf-8"))
            except Exception:
                self.cache = {}
        self.min_gap = float(min_gap)
        self.max_calls = int(max_calls)
        self.timeout = float(timeout)
        self.slow_threshold = float(slow_threshold)
        self.max_retry_wait = max_retry_wait
        self.quiet = quiet
        self.calls_made = 0
        self.last_req = 0.0
        self.stats = {"http_200": 0, "http_304": 0, "retries": 0, "slow": 0, "timeouts": 0, "statuses": {}}

    def _save_meta(self):
        self.meta_path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def _log_call(self, rec):
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def _wait(self):
        dt = self.min_gap - (time.time() - self.last_req)
        if dt > 0:
            time.sleep(dt)

    def get_json(self, path, save_name, raw_dir):
        url = self.api_base + path
        cached = self.cache.get(url)
        attempt = 0
        while True:
            if self.calls_made >= self.max_calls:
                raise BudgetExceeded(f"호출 상한(--max-calls {self.max_calls}) 도달 — 갱신 중단, 이전 판 유지")
            self._wait()
            headers = {
                "Authorization": "Bearer " + self.key,
                "Accept": "application/json",
                "User-Agent": "genrank-weekly-refresh/1.0",
            }
            if cached:
                if cached.get("etag"):
                    headers["If-None-Match"] = cached["etag"]
                if cached.get("last_modified"):
                    headers["If-Modified-Since"] = cached["last_modified"]
            req = urllib.request.Request(url, headers=headers)
            self.calls_made += 1
            self.last_req = time.time()
            t0 = self.last_req
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    status = r.status
                    body = r.read()
                    h = r.headers
            except urllib.error.HTTPError as e:
                status = e.code
                body = e.read()
                h = e.headers
            except Exception as e:  # 네트워크 오류 · 타임아웃
                if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError):
                    self.stats["timeouts"] += 1
                    self._log_call({"time": now_kst(), "path": path, "status": 0, "error": "Timeout",
                                    "timeout_s": self.timeout})
                    print(f"[api] 응답 시간 초과 {self.timeout:g}s — {path} (재시도 없이 중단, 이전 판 유지)",
                          file=sys.stderr, flush=True)
                    raise FetchError(f"응답 시간 초과(timeout {self.timeout:g}s): {path} — 이전 판 유지")
                self._log_call({"time": now_kst(), "path": path, "status": 0, "error": type(e).__name__})
                raise FetchError(f"네트워크 오류: {type(e).__name__}: {e} — 이전 판 유지")
            hs = {}
            for k in ("X-RateLimit-Limit", "X-RateLimit-Remaining", "X-Quota-Limit", "X-Quota-Remaining",
                      "X-Quota-Month-Limit", "X-Quota-Month-Remaining", "Retry-After", "ETag",
                      "Cache-Control", "X-GenRank-Stale"):
                if k in h:
                    hs[k] = h.get(k)
            latency = round((time.time() - t0) * 1000)
            self.stats["statuses"][str(status)] = self.stats["statuses"].get(str(status), 0) + 1
            if latency >= self.slow_threshold * 1000:
                self.stats["slow"] += 1
                print(f"[api] 느린 응답 {latency}ms (기준 {self.slow_threshold:g}s 초과) — {path} · timeout {self.timeout:g}s",
                      flush=True)

            if status == 304 and cached and cached.get("body_sha1"):
                bp = self.bodies_dir / cached["body_sha1"]
                if not bp.exists():
                    raise FetchError("304 응답이지만 .cache 캐시 본문이 없음 — --force로 재수집 필요")
                data = json.loads(bp.read_text(encoding="utf-8"))
                if raw_dir is not None:
                    Path(raw_dir).mkdir(parents=True, exist_ok=True)
                    (Path(raw_dir) / f"{save_name}.json").write_text(
                        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
                cached["checked_at"] = now_kst()
                self._save_meta()
                self.stats["http_304"] += 1
                self._log_call({"time": now_kst(), "path": path, "status": 304, "latency_ms": latency, "headers": hs})
                if not self.quiet:
                    print(f"[api] 304 캐시 사용 {path}")
                return data

            if status == 200:
                data = json.loads(body.decode("utf-8"))
                if raw_dir is not None:
                    Path(raw_dir).mkdir(parents=True, exist_ok=True)
                    (Path(raw_dir) / f"{save_name}.json").write_text(
                        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
                sha = hashlib.sha1(body).hexdigest()
                (self.bodies_dir / sha).write_bytes(body)
                self.cache[url] = {
                    "etag": h.get("ETag"),
                    "last_modified": h.get("Last-Modified"),
                    "body_sha1": sha,
                    "fetched_at": now_kst(),
                    "status": 200,
                }
                self._save_meta()
                self.stats["http_200"] += 1
                self._log_call({"time": now_kst(), "path": path, "status": 200, "bytes": len(body),
                                "latency_ms": latency, "headers": hs})
                return data

            if status in RETRY_STATUSES and attempt < 2:
                code = None
                try:
                    code = json.loads(body.decode("utf-8")).get("code")
                except Exception:
                    pass
                ra = h.get("Retry-After")
                try:
                    wait_s = float(ra)
                except Exception:
                    # 429 는 기본 30초, 5xx 는 1초 → 2초 지수 백오프
                    wait_s = 30.0 if status == 429 else float(2 ** attempt)
                self._log_call({"time": now_kst(), "path": path, "status": status, "code": code,
                                "backoff_s": wait_s, "attempt": attempt + 1, "headers": hs})
                if code == "QUOTA_EXCEEDED" or wait_s > self.max_retry_wait:
                    raise FetchError(f"HTTP {status} {code or ''} — 재시도 불가(대기 {wait_s:.0f}s > {self.max_retry_wait:.0f}s), 이전 판 유지")
                if not self.quiet:
                    print(f"[api] HTTP {status} {code or ''} — 백오프 {wait_s:.1f}s 뒤 재시도 ({attempt + 1}/2) {path}",
                          flush=True)
                time.sleep(wait_s + (1.0 if status == 429 else 0.25))
                attempt += 1
                self.stats["retries"] += 1
                continue

            raise FetchError(f"HTTP {status} {path} — 갱신 중단, 이전 판 유지")


def latest_completed_week(runs_data):
    """runs 응답에서 national·ko·completed 최신 주."""
    weeks = []
    for r in runs_data.get("runs", []):
        if r.get("status") != "completed":
            continue
        if r.get("scope", "national") != "national":
            continue
        if r.get("language") not in ("ko", None):
            continue
        if r.get("week_start"):
            weeks.append(r["week_start"])
    return max(weeks) if weeks else None


def load_build_module(build_script: Path):
    spec = importlib.util.spec_from_file_location("build_puzzles_mod", str(build_script))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def independent_verify(data, raw_dir, data_path: Path, week: str, min_puzzles: int, build_mod):
    """임시 파일 독립 검증: 최소 판 수 · 초기 충돌 · minSwaps/해법 · 누출 0건."""
    problems = []
    if data.get("meta", {}).get("weekStart") != week:
        problems.append(f"weekStart {data.get('meta', {}).get('weekStart')} != {week}")
    puzzles = data.get("puzzles", [])
    if len(puzzles) < min_puzzles:
        problems.append(f"판 수 {len(puzzles)} < 최소 {min_puzzles}")
    if not data.get("meta", {}).get("categories"):
        problems.append("카테고리 0개")
    vr = build_mod.verify_output(data)
    if not vr["ok"]:
        problems.extend(vr["errors"][:10])
    for p in puzzles:
        conflicts = p.get("initial", {}).get("conflict", [])
        if not conflicts:
            problems.append(f"{p.get('id')}: 초기 충돌 0건")
            continue
        if not p.get("solutions") and not p.get("solution"):
            problems.append(f"{p.get('id')}: 해법 없음")
    # 누출: 데이터 + 공개 디렉터리 텍스트 + 금지 패턴
    leak = build_mod.leak_scan(data_path.parent.parent, data, [raw_dir])
    if not leak["ok"]:
        problems.extend(leak["problems"][:10])
    blob = json.dumps(data, ensure_ascii=False)
    for label, rx in BANNED_PUBLIC:
        if rx.search(blob):
            problems.append(f"데이터에서 {label} 패턴")
    return problems, vr, leak


def run_build(build_script: Path, raw_dir: Path, week: str, tmp_out: Path, cache_dir: Path):
    cmd = [
        sys.executable, str(build_script),
        "--from-raw", str(raw_dir),
        "--week", week,
        "--out", str(tmp_out),
        "--skip-ssg",
        "--link-check", str(cache_dir / "__no_link_check__.json"),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.stdout:
        sys.stdout.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    return proc.returncode


def run_ssg(base: Path, data_path: Path):
    """교체가 끝난 최종 데이터로 SSG 페이지·OG·sitemap 재생성 (실패해도 데이터 교체는 유지)."""
    ssg_script = base / "scripts" / "generate_ssg.py"
    if not ssg_script.exists():
        return None
    cmd = [sys.executable, str(ssg_script), "--data", str(data_path),
           "--public", str(data_path.parent.parent),
           "--base-url", os.environ.get("PUBLIC_BASE_URL", "")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.stdout:
        sys.stdout.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    return proc.returncode


def main(argv=None):
    ap = argparse.ArgumentParser(description="〈딱 한 바퀴〉 주간 자동 갱신")
    ap.add_argument("--api-base", default=os.environ.get("GENRANK_API_BASE", DEFAULT_API_BASE))
    ap.add_argument("--data-path", default=str(BASE / "public" / "data" / "puzzles.json"))
    ap.add_argument("--selection", default=str(BASE / "scripts" / "selection.json"))
    ap.add_argument("--build-script", default=str(BASE / "scripts" / "build_puzzles.py"))
    ap.add_argument("--cache-dir", default=str(BASE / ".cache"))
    ap.add_argument("--min-gap", type=float, default=6.5, help="요청 간 최소 간격(초). 일요일 분당 10건 한도 대응")
    ap.add_argument("--max-calls", type=int, default=90, help="이번 실행의 총 HTTP 호출 상한")
    ap.add_argument("--min-puzzles", type=int, default=12, help="검증: 최소 판 수")
    ap.add_argument("--max-retry-wait", type=float, default=120.0)
    ap.add_argument("--timeout", type=float, default=45.0, help="요청 1건의 타임아웃(초) — 초과 시 재시도 없이 중단")
    ap.add_argument("--slow-threshold", type=float, default=5.0, help="이 시간(초)을 넘는 응답은 '느린 응답' 안내 로그")
    ap.add_argument("--force", action="store_true", help="같은 주라도 재수집·재빌드")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    def log(msg):
        if not args.quiet:
            print(msg, flush=True)

    key = os.environ.get("GENRANK_API_KEY", "")
    if not key:
        print("[weekly] GENRANK_API_KEY 환경변수가 없음 — 중단", file=sys.stderr)
        return 3

    data_path = Path(args.data_path).resolve()
    cache_dir = Path(args.cache_dir).resolve()
    build_script = Path(args.build_script).resolve()
    selection = json.loads(Path(args.selection).read_text(encoding="utf-8"))
    tmp_out = data_path.parent / ".puzzles.json.tmp"

    current = None
    current_week = None
    if data_path.exists():
        try:
            current = json.loads(data_path.read_text(encoding="utf-8"))
            current_week = current.get("meta", {}).get("weekStart")
        except Exception as e:
            log(f"[weekly] 기존 puzzles.json 읽기 실패({type(e).__name__}) — 새 판 검증 뒤 교체를 시도한다")

    client = ApiClient(args.api_base, key, cache_dir, args.min_gap, args.max_calls,
                       timeout=args.timeout, slow_threshold=args.slow_threshold,
                       max_retry_wait=args.max_retry_wait, quiet=args.quiet)
    staging = cache_dir / "raw" / "_runs"
    raw_dir = None
    replaced = False
    try:
        runs = client.get_json(endpoint("runs"), "runs_ko", staging)
        week = latest_completed_week(runs)
        if not week:
            raise FetchError("/runs 에서 완료된 국내 측정 주를 찾지 못함")
        log(f"[weekly] 최신 완료 측정 주: {week} · 현재 puzzles.json 측정 주: {current_week} · 호출 {client.calls_made}건")

        if current_week == week and current is not None and not args.force:
            log(f"[weekly] 이미 최신 주({week}) — 변경 없음. 호출 {client.calls_made}건")
            return 0

        raw_dir = cache_dir / "raw" / week
        if raw_dir.exists():
            shutil.rmtree(raw_dir)
        raw_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(staging / "runs_ko.json", raw_dir / "runs_ko.json")

        q_fetched = 0
        cats_done = []
        for cat in selection["categories"]:
            ck = cat["key"]
            cd = client.get_json(endpoint("category", key=ck), f"category_{ck}", raw_dir)
            latest = (cd.get("rollup") or {}).get("latest_week")
            if latest != week:
                log(f"[weekly] {ck}: rollup.latest_week={latest} ≠ {week} — 이번 주 건너뜀")
                continue
            qs = client.get_json(endpoint("categoryQuestions", key=ck), f"questions_{ck}", raw_dir)
            by_slug = {q["slug"]: q for q in qs.get("questions", [])}
            usable = []
            for slug in cat["slugs"]:
                q = by_slug.get(slug)
                if q is None:
                    log(f"[weekly] {ck}: 문항 목록에 없음 → 건너뜀 {slug}")
                    continue
                if q.get("status") != "active" or (q.get("weeks_measured") or 0) < 1:
                    log(f"[weekly] {ck}: active/weeks_measured 조건 미달 → 건너뜀 {slug}")
                    continue
                usable.append(slug)
            for slug in usable:
                res = client.get_json(endpoint("questionResults", slug=slug), f"qresults_{slug}", raw_dir)
                if res.get("week_start") != week:
                    log(f"[weekly] {ck}: {slug} week_start={res.get('week_start')} ≠ {week}")
                q_fetched += 1
            cats_done.append(f"{ck}({len(usable)})")
        log(f"[weekly] 수집 완료: 카테고리 {', '.join(cats_done)} · 문항 결과 {q_fetched}건 · 누적 호출 {client.calls_made}건")

        # 빌드(임시 파일)
        if tmp_out.exists():
            tmp_out.unlink()
        rc = run_build(build_script, raw_dir, week, tmp_out, cache_dir)
        if rc != 0 or not tmp_out.exists():
            raise FetchError(f"build_puzzles 실패(exit {rc}) — 이전 판 유지")

        # 임시 파일 독립 검증
        data = json.loads(tmp_out.read_text(encoding="utf-8"))
        build_mod = load_build_module(build_script)
        problems, vr, leak = independent_verify(data, raw_dir, tmp_out, week, args.min_puzzles, build_mod)
        if problems:
            for p in problems[:15]:
                print("   -", p, file=sys.stderr)
            raise FetchError(f"임시 판 검증 실패 {len(problems)}건 — 이전 판 유지")

        # 원자적 교체
        os.replace(tmp_out, data_path)
        replaced = True
        counts = data["meta"]["counts"]
        old_counts = (current or {}).get("meta", {}).get("counts", {})
        log(f"[weekly] 교체 완료: 측정 주 {week} · 판 {counts['puzzles']}개(이전 {old_counts.get('puzzles', '-')}) · "
            f"브랜드 {counts.get('brands')} · 카테고리 {counts.get('categories')} · 충돌 질문 {counts.get('conflictQuestions')} · "
            f"검증 PASS(판 검증 {sum(1 for x in vr['puzzles'] if x['initial_match'] < x['size'])}/{len(vr['puzzles'])}) · "
            f"누출 0건(원문 발췌 {leak['raw_snippets_checked']}건 대조) · 호출 {client.calls_made}건 "
            f"(200={client.stats['http_200']} 304={client.stats['http_304']} 재시도={client.stats['retries']} "
            f"느린 응답={client.stats['slow']} 타임아웃={client.stats['timeouts']})")
        rc_ssg = run_ssg(BASE, data_path)
        if rc_ssg not in (0, None):
            log(f"[weekly] 경고: SSG 재생성 실패(exit {rc_ssg}) — puzzles.json 교체는 완료됨")
        return 0
    except FetchError as e:
        print(f"[weekly] 실패: {e}", file=sys.stderr)
        return 1
    except Exception as e:  # 예상 밖 오류도 이전 판을 지킨다
        print(f"[weekly] 예상 밖 오류: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    finally:
        if not replaced and tmp_out.exists():
            try:
                tmp_out.unlink()
            except OSError:
                pass


if __name__ == "__main__":
    sys.exit(main())
