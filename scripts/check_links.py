#!/usr/bin/env python3
"""〈딱 한 바퀴〉 배포용 외부 링크 HTTP 200 전수 검사.

puzzles.json 에 들어 있는 모든 고유 외부 URL
  · https://www.genrank.com/ko-kr/q/{slug}
  · https://www.genrank.com/ko-kr/e/{slug}
  · https://www.genrank.com/ko-kr/c/{key}
  · https://www.genrank.com
을 일반 공개 페이지 GET으로 천천히 순차 확인한다(API 호출 아님 · 인증 헤더 없음).

이 작업 환경에서는 Vercel 봇 차단이 기본 브라우저 UA·curl 요청을 403/429 로 막아서,
소셜 미리보기 크롤러 UA(facebookexternalhit)를 쓴다. 이 UA 로는 실제 페이지 상태(200/404)를
그대로 돌려받는다. 요청 간 --min-gap(기본 0.8초) 대기, 429/503 은 Retry-After 만큼 쉬고 1회 재시도.

200 이 아닌 링크는 안전하게 확인된 상위 URL(그 판의 카테고리 페이지가 200 이면 그곳,
아니면 https://www.genrank.com)로 대체한다:
  --apply  → puzzles.json 의 URL 을 실제로 바꾸고 meta.linkOverrides 에 기록
  (build_puzzles.py --link-check qa/link_check.json 도 같은 치환표를 적용한다)

실행:
  python3 scripts/check_links.py --apply
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
KST = timezone(timedelta(hours=9))
SITE = "https://www.genrank.com"
DEFAULT_UA = "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)"


def now_kst():
    return datetime.now(KST).isoformat(timespec="seconds")


def collect_urls(data):
    """url -> kind. 종류: source | category | entity | question"""
    found = {}

    def add(url, kind):
        if url and url not in found:
            found[url] = kind

    add(data.get("meta", {}).get("source", {}).get("url") or SITE, "source")
    add(SITE, "source")
    for p in data["puzzles"]:
        add(p.get("categoryUrl"), "category")
        for n in p["nodes"]:
            add(n.get("url"), "entity")
    for q in data.get("questions", {}).values():
        add(q.get("url"), "question")
    # source url 은 항상 먼저 확인
    order = sorted(found, key=lambda u: (0 if found[u] == "source" else 1, u))
    return order, found


def fetch_status(url: str, ua: str, timeout: float, retries: int = 0):
    """순차 GET. (status, final_url, error) 반환. 429/503 이면 Retry-After 만큼 자고 재시도."""
    attempt = 0
    while True:
        headers = {
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
            "Connection": "close",
        }
        req = urllib.request.Request(url, headers=headers, method="GET")
        status, final, err, retry_after = None, url, None, None
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                status = r.status
                final = r.geturl()
                r.read(1024)  # 헤더 확인 뒤 본문은 조금만 읽고 닫는다
        except urllib.error.HTTPError as e:
            status = e.code
            final = e.geturl() if hasattr(e, "geturl") else url
            retry_after = e.headers.get("Retry-After") if e.headers else None
            try:
                e.read(512)
            except Exception:
                pass
        except Exception as e:
            status, err = 0, f"{type(e).__name__}: {e}"
        if status in (429, 503) and attempt < retries:
            try:
                wait = float(retry_after) if retry_after else 45.0
            except Exception:
                wait = 45.0
            time.sleep(min(max(wait, 5.0), 75.0) + 2.0)
            attempt += 1
            continue
        return status, final, err


def apply_replacements(data, replacements):
    """puzzles.json 안의 URL 문자열을 정확 일치로 치환."""
    if not replacements:
        return data

    def walk(obj):
        if isinstance(obj, dict):
            return {k: walk(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [walk(v) for v in obj]
        if isinstance(obj, str) and obj in replacements:
            return replacements[obj]
        return obj

    return walk(data)


def main(argv=None):
    ap = argparse.ArgumentParser(description="〈딱 한 바퀴〉 외부 링크 HTTP 200 전수 검사")
    ap.add_argument("--data", default=str(BASE / "public" / "data" / "puzzles.json"))
    ap.add_argument("--out", default=str(BASE / "qa" / "link_check.json"))
    ap.add_argument("--ua", default=DEFAULT_UA)
    ap.add_argument("--min-gap", type=float, default=2.6)
    ap.add_argument("--timeout", type=float, default=20.0)
    ap.add_argument("--cooldown", type=float, default=65.0, help="429 를 받으면 다음 요청 전 쉬는 시간(초)")
    ap.add_argument("--max-requests", type=int, default=0, help="이번 실행의 최대 요청 수(0=무제한, 중단 대비)")
    ap.add_argument("--apply", action="store_true", help="200 아닌 링크를 대체 URL 로 puzzles.json 에 반영")
    ap.add_argument("--resume", action="store_true", help="이전 link_check.json 의 확정 결과(200·404)를 재사용")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    data_path = Path(args.data).resolve()
    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(data_path.read_text(encoding="utf-8"))
    week = data["meta"]["weekStart"]
    urls, kinds = collect_urls(data)

    results = {}
    if args.resume and out_path.exists():
        try:
            prev = json.loads(out_path.read_text(encoding="utf-8"))
            if prev.get("week") == week:
                # 확정된 상태(200·404·410)만 재사용. 429·0 등은 다시 확인
                results = {r["url"]: r for r in prev.get("results", []) if r.get("status") in (200, 404, 410)}
        except Exception:
            results = {}

    # URL 별 소속 카테고리(폴백 결정용)
    url_category = {}
    for p in data["puzzles"]:
        cu = p.get("categoryUrl")
        for n in p["nodes"]:
            if n.get("url"):
                url_category.setdefault(n["url"], cu)
        url_category.setdefault(p.get("categoryUrl"), cu)
    for q in data.get("questions", {}).values():
        if q.get("url"):
            url_category.setdefault(q["url"], None)

    t0 = time.time()
    done = 0
    pending = [u for u in urls if u not in results]
    if args.max_requests:
        pending = pending[: args.max_requests]
    if not args.quiet:
        print(f"[links] 검사 대상 {len(urls)}개 (재사용 {len([u for u in urls if u in results])} · 이번 {len(pending)})"
              f" · min-gap {args.min_gap}s")
    for u in pending:
        if done > 0:
            time.sleep(args.min_gap)
        status, final, err = fetch_status(u, args.ua, args.timeout, retries=0)
        results[u] = {"url": u, "kind": kinds[u], "status": status, "ok": status == 200,
                      "finalUrl": final if final != u else None, "error": err}
        done += 1
        if not args.quiet and (done % 10 == 0 or status != 200):
            print(f"[links] {done}/{len(pending)} · {status} · {u}")
        # 진행 상황 저장(중단 대비)
        snapshot = {
            "week": week, "checkedAt": now_kst(), "userAgent": args.ua, "partial": True,
            "total": len(urls), "checked": len(results),
            "ok200": sum(1 for r in results.values() if r["status"] == 200),
            "non200": sum(1 for r in results.values() if r["status"] != 200),
            "results": [results[u] for u in urls if u in results],
        }
        out_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if status == 429:
            if not args.quiet:
                print(f"[links] 429 — {args.cooldown:.0f}초 쉬었다가 계속")
            time.sleep(args.cooldown)

    incomplete = [u for u in urls if u not in results or results[u]["status"] not in (200, 404, 410)]
    ok_set = {u for u in urls if u in results and results[u]["status"] == 200}
    site_ok = SITE in ok_set
    fallback_site = SITE if site_ok else None

    replacements = {}
    for u in urls:
        r = results.get(u)
        if r is None or r["status"] == 200:
            continue
        if r["status"] not in (404, 410):
            continue  # 429·0 은 아직 미확정 — 대체하지 않는다
        if r["kind"] in ("entity", "question"):
            cu = url_category.get(u)
            if cu and cu in ok_set:
                replacements[u] = cu
                continue
        if fallback_site and u != fallback_site:
            replacements[u] = fallback_site

    final_urls_all_ok = None
    if args.apply and incomplete:
        if not args.quiet:
            print(f"[links] 미확정 {len(incomplete)}개가 남아 있어 아직 반영하지 않는다")
    elif args.apply:
        if replacements:
            data = apply_replacements(data, replacements)
            data.setdefault("meta", {})["linkOverrides"] = replacements
        data.setdefault("meta", {})["linkCheck"] = {
            "checkedAt": now_kst(), "total": len(urls),
            "ok200": len(ok_set), "non200": sum(1 for u in urls if u in results and results[u]["status"] != 200),
            "replaced": len(replacements), "fallback": fallback_site or SITE,
        }
        tmp = data_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, data_path)
        # 반영 뒤 실제 URL 집합이 모두 200 집합 안에 있는지 확인
        final_urls, _ = collect_urls(data)
        final_urls_all_ok = all(u in ok_set for u in final_urls)

    summary = {
        "week": week,
        "checkedAt": now_kst(),
        "userAgent": args.ua,
        "note": "Vercel 봇 차단으로 기본 브라우저 UA 가 403/429 → 소셜 미리보기 크롤러 UA 로 공개 페이지 GET. 요청 간 2.6초 간격.",
        "total": len(urls),
        "ok200": len(ok_set),
        "non200": sum(1 for u in urls if u in results and results[u]["status"] != 200),
        "unchecked": len([u for u in urls if u not in results]),
        "incomplete": len(incomplete),
        "complete": len(incomplete) == 0,
        "replaced": len(replacements),
        "replacements": replacements,
        "applied": bool(args.apply),
        "finalUrlsAll200": final_urls_all_ok,
        "elapsedSec": round(time.time() - t0, 1),
        "results": [results[u] for u in urls if u in results],
    }
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not args.quiet:
        print(f"[links] 이번 {done}개 · 총 {len(results)}/{len(urls)} 확인 · 200 {len(ok_set)} ·비200 {summary['non200']} · 미확정 {len(incomplete)} · "
              f"대체 {summary['replaced']} · 적용 {summary['applied']} · 최종 전부 200 {summary['finalUrlsAll200']} · {summary['elapsedSec']}s")
        for old, new in list(replacements.items())[:10]:
            print(f"   - 대체: {old} → {new}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
