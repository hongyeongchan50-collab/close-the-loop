#!/usr/bin/env python3
"""〈딱 한 바퀴〉 v4 브라우저·데이터·보안 검증 + 스크린샷.

검증 항목
  [데이터] minSwaps 규칙(입문 1 · 중급/상급 2~3) · solution 경로 · BFS 최소성 · 노이즈 규칙
           + data/insights.json 이 puzzles.json 에서 다시 계산한 값과 일치하는지
             (경합 질문 TOP 5 · 허브 브랜드 TOP 5 · 카테고리별 루프 생성 밀도 · 자동 탈락 사유)
  [보안]   public/ · qa/ · .github/workflows 에 키·인증 헤더·원문 답변 필드 없음 (누출 검사)
  [SSG]    전체 117판 play/{id}/index.html — 고유 title · description · canonical(절대) · OG · Twitter · JSON-LD
           og/default.png + 대표 12판 og PNG 1200×630 · sitemap(홈 + 117판 = 118) · robots
  [정적 HTML] index.html 만으로(JS 없이) 읽히는 본문 — h1 · 용도 1줄 · 데이터에서 찾은 사실 ·
           경합 질문/허브 브랜드/밀도 표 · GenRank.com 원문 링크(/ko-kr/q/{slug}, /ko-kr/c/{key}) ·
           출처 GenRank.com · 절대 URL canonical/og:url/og:image
  [브라우저] 오늘의 판(KST 날짜 결정적 시드) · localStorage 푼 판 수/연속일 ·
           완성 패널 다음 행동 3가지(다음 단계 도전 · 같은 질문이 얽힌 다른 판 · GenRank 원문 질문) + 결과 복사(/play/{id}/ 절대 URL) ·
           완성 근거의 원문 URL 직접 표시 · 데이터 로드 실패 안내 + 다시 시도 · 빈 필터 안내 + 초기화 ·
           117판 전체 왕복 · SSG 개별 페이지 · 모바일 390px 가로 넘침 0 · 터치 영역
  [에러] 콘솔 에러 0 · 페이지 예외 0 · 실패 요청 0

스크린샷(저장소에 커밋): docs/screenshots/{desktop_initial,desktop_solved,desktop_insights,mobile_initial,mobile_solved,mobile_insights}.png
보조 캡처(로컬 qa/): desktop_6node.png · ssg_play.png · mobile_full.png · mobile_solved_board.png · mobile_density.png

실행: python3 scripts/qa_check.py
"""
from __future__ import annotations

import functools
import http.server
import importlib.util
import json
import os
import re
import socket
import sys
import threading
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent.parent
PUBLIC = BASE / "public"
QA = BASE / "qa"
DOCS_SHOTS = BASE / "docs" / "screenshots"
SCRIPTS = BASE / "scripts"
DEFAULT_CHROMIUM = "/workspace/.browser-tools/hs/headless-shell/headless_shell"
DEFAULT_LIBS = "/workspace/.browser-tools/libs"
BASE_URL = "https://hongyeongchan50-collab.github.io/close-the-loop"
WEEKDAYS_KO = ["일", "월", "화", "수", "목", "금", "토"]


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
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{port}"


def load_build_module():
    spec = importlib.util.spec_from_file_location("build_puzzles_mod", str(SCRIPTS / "build_puzzles.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def conflict_summary(p):
    """빨간 점선 틈 수(gapCount)와 부족 질문 장수(deficit = gapCount - 질문 합집합)."""
    gap_slugs = {g["i"]: g.get("slugs", []) for g in p["initial"].get("gaps", [])}
    gaps, slugs = set(), set()
    for v in p["initial"].get("conflict", []):
        if not v.get("slugs"):
            continue
        hit = False
        for gi in v.get("gaps", []):
            if gap_slugs.get(gi):
                gaps.add(gi)
                hit = True
        if hit:
            slugs.update(v["slugs"])
    gap_count = len(gaps)
    return gap_count, max(0, gap_count - len(slugs))


def expected_center(p):
    gap_count, _ = conflict_summary(p)
    return f"{gap_count}곳 경합" if gap_count else "연결 부족"


def expected_center_sub(p):
    gap_count, deficit = conflict_summary(p)
    return f"{deficit}장 부족" if gap_count and deficit > 0 else ""


def expected_gap_counts(p):
    cg = set()
    for c in p["initial"]["conflict"]:
        cg.update(c["gaps"])
    return len(cg), p["size"] - len(cg)


def fnv1a(s: str) -> int:
    h = 0x811c9dc5
    for ch in s:
        h ^= ord(ch)
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def kst_now():
    return datetime.now(timezone(timedelta(hours=9)))


def kst_key(dt) -> str:
    return dt.strftime("%Y-%m-%d")


def kst_weekday(dt) -> str:
    return WEEKDAYS_KO[(dt.weekday() + 1) % 7]


def expected_daily_id(puzzles, date_key: str) -> str:
    idx = fnv1a("close-the-loop:" + date_key) % len(puzzles)
    return puzzles[idx]["id"]


def conflict_slugs_of(p):
    return sorted({s for v in (p.get("initial", {}).get("conflict") or []) for s in (v.get("slugs") or [])})


def primary_conflict_slug(p):
    for v in (p.get("initial", {}).get("conflict") or []):
        if v.get("slugs"):
            return v["slugs"][0]
    return (p.get("conflictSlug") or "").split("+")[0]


def shares_question(q, slug):
    if slug in conflict_slugs_of(q):
        return True
    return any(slug in (e.get("slugs") or []) for e in q.get("edges", []))


def expected_shared(p, puzzles, solved_ids):
    slug = primary_conflict_slug(p)
    shared = [q for q in puzzles if q["id"] != p["id"] and shares_question(q, slug)]
    best, best_score = None, -1
    for q in shared:
        s = 0
        if q["key"] == p["key"]:
            s += 8
        if slug in conflict_slugs_of(q):
            s += 4
        if q["id"] not in solved_ids:
            s += 2
        if q.get("featured"):
            s += 1
        if s > best_score:
            best_score, best = s, q
    return best, shared


def expected_next_step(p, puzzles, solved_ids):
    def find(pred):
        cands = [q for q in puzzles if q["id"] != p["id"] and pred(q)]
        best, bs = None, -1
        for q in cands:
            s = 0
            if q["key"] == p["key"]:
                s += 8
            if q["id"] not in solved_ids:
                s += 4
            if q.get("featured"):
                s += 2
            if s > bs:
                bs, best = s, q
        return best

    if p["minSwaps"] < 2:
        t = find(lambda q: q["minSwaps"] == 2)
        if t:
            return "step", t
    if p["minSwaps"] < 3:
        t = find(lambda q: q["minSwaps"] == 3)
        if t:
            return "step", t
    nx = find(lambda q: q["id"] not in solved_ids) or find(lambda q: True)
    return ("next", nx) if nx else (None, None)


def security_scan():
    """public/ · qa/ · .github/workflows 에 키·인증 헤더·원문 필드가 없는지."""
    problems = []
    patterns = [
        ("API 키", re.compile(r"grk_[A-Za-z0-9]{6,}")),
        ("Authorization 헤더 값", re.compile(r"Authorization\s*:\s*\S+")),
        ("Bearer 토큰", re.compile(r"Bearer\s+[A-Za-z0-9._\-]{8,}")),
        ("원문 답변 필드", re.compile(r'"(response_text|citations)"\s*:')),
        ("API 키 하드코딩", re.compile(r"GENRANK_API_KEY\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{10,}")),
    ]
    targets = []
    for root in (PUBLIC, QA, BASE / ".github"):
        if root.exists():
            targets += [p for p in root.rglob("*") if p.is_file()]
    checked = 0
    for p in targets:
        if p.suffix.lower() not in {".html", ".css", ".js", ".json", ".svg", ".txt", ".xml", ".yml", ".yaml"}:
            continue
        checked += 1
        t = p.read_text(encoding="utf-8", errors="replace")
        for label, rx in patterns:
            m = rx.search(t)
            if m:
                problems.append(f"{p.relative_to(BASE)}: {label} ({m.group(0)[:40]})")
    return {"ok": not problems, "problems": problems, "filesChecked": checked}


def verify_insights(data, insights):
    """insights.json 이 puzzles.json 에서 다시 계산한 값과 일치하는지."""
    errs = []
    puzzles = data["puzzles"]
    qs = data.get("questions", {})
    n = len(puzzles)
    by_id = {p["id"]: p for p in puzzles}

    # 1) 경합 질문 TOP 5
    from collections import Counter
    cc = Counter()
    for p in puzzles:
        for s in conflict_slugs_of(p):
            cc[s] += 1
    top_expected = sorted(cc.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    top = insights.get("topConflictQuestions", [])
    if len(top) != 5:
        errs.append(f"topConflictQuestions 개수 {len(top)}")
    for i, (slug, cnt) in enumerate(top_expected):
        if i >= len(top):
            break
        it = top[i]
        if it.get("slug") != slug or it.get("count") != cnt:
            errs.append(f"경합 {i + 1}: {it.get('slug')}/{it.get('count')} != {slug}/{cnt}")
        if it.get("url") != f"https://www.genrank.com/ko-kr/q/{slug}":
            errs.append(f"경합 {i + 1} url {it.get('url')}")
        if it.get("text") != qs.get(slug, {}).get("text"):
            errs.append(f"경합 {i + 1} text 불일치")
        oid = it.get("openPuzzleId")
        if oid not in by_id or slug not in conflict_slugs_of(by_id[oid]):
            errs.append(f"경합 {i + 1} openPuzzleId {oid} 가 이 질문 경합 판이 아님")
        if it.get("rank") != i + 1:
            errs.append(f"경합 {i + 1} rank {it.get('rank')}")

    # 2) 허브 브랜드 TOP 5
    bc = Counter()
    for p in puzzles:
        seen = set()
        for nd in p["nodes"]:
            lb = nd.get("label") or nd.get("name")
            if lb not in seen:
                seen.add(lb)
                bc[lb] += 1
    hubs_expected = sorted(bc.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    hubs = insights.get("topHubBrands", [])
    if len(hubs) != 5:
        errs.append(f"topHubBrands 개수 {len(hubs)}")
    for i, (label, cnt) in enumerate(hubs_expected):
        if i >= len(hubs):
            break
        it = hubs[i]
        if it.get("label") != label or it.get("count") != cnt:
            errs.append(f"허브 {i + 1}: {it.get('label')}/{it.get('count')} != {label}/{cnt}")
        oid = it.get("openPuzzleId")
        if oid not in by_id or label not in [nd.get("label") for nd in by_id[oid]["nodes"]]:
            errs.append(f"허브 {i + 1} openPuzzleId {oid} 에 브랜드 없음")
        if not it.get("url") or "/ko-kr/e/" not in it["url"]:
            errs.append(f"허브 {i + 1} url {it.get('url')}")

    # 3) 카테고리 밀도 + 자동 탈락
    den = insights.get("categoryDensity", {})
    rows = {r["key"]: r for r in den.get("rows", [])}
    if len(rows) != 8:
        errs.append(f"카테고리 밀도 행 {len(rows)} != 8")
    for key, r in rows.items():
        if r["puzzles"] != sum(1 for p in puzzles if p["key"] == key):
            errs.append(f"{key} 판 수 불일치 {r['puzzles']}")
        if r["allowedTotal"] != sum(int(v) for v in (r.get("allowedBySize") or {}).values()):
            errs.append(f"{key} allowedTotal 불일치")
        if not (0 <= r["densityPct"] <= 100):
            errs.append(f"{key} densityPct {r['densityPct']}")
    dropped = den.get("droppedReasons", [])
    if sorted(d["key"] for d in dropped) != ["products-electronics", "products-food"]:
        errs.append(f"자동 탈락 목록 {[d['key'] for d in dropped]}")
    for d in dropped:
        if "완성 원 0개" not in (d.get("reason") or ""):
            errs.append(f"{d['key']} 사유 {d.get('reason')}")
        if rows.get(d["key"], {}).get("status") != "dropped":
            errs.append(f"{d['key']} status")
    if den.get("generated") != 6:
        errs.append(f"generated {den.get('generated')} != 6")
    if insights.get("totals", {}).get("puzzles") != n:
        errs.append("totals.puzzles 불일치")
    if len(insights.get("summary", [])) < 4:
        errs.append("summary 부족")
    if insights.get("weekStart") != data["meta"]["weekStart"]:
        errs.append("weekStart 불일치")
    return {"ok": not errs, "errors": errs}


def main():
    QA.mkdir(parents=True, exist_ok=True)
    DOCS_SHOTS.mkdir(parents=True, exist_ok=True)
    data = json.loads((PUBLIC / "data" / "puzzles.json").read_text(encoding="utf-8"))
    insights = json.loads((PUBLIC / "data" / "insights.json").read_text(encoding="utf-8"))
    puzzles = data["puzzles"]
    by_id = {p["id"]: p for p in puzzles}
    meta = data["meta"]
    tiers = meta["tiers"]
    cats = meta["categories"]
    week = meta["weekStart"]
    featureds = [p for p in puzzles if p.get("featured")]
    bp = load_build_module()

    today = kst_now()
    today_key = kst_key(today)
    today_dow = kst_weekday(today)
    yesterday_key = kst_key(today - timedelta(days=1))
    daily_id = expected_daily_id(puzzles, today_key)
    daily_p = by_id[daily_id]

    checks = []

    def ok(name, cond, detail=""):
        checks.append({"name": name, "pass": bool(cond), "detail": str(detail)[:400]})
        print(("PASS " if cond else "FAIL ") + name + ((" — " + str(detail)[:220]) if detail else ""), flush=True)
        return bool(cond)

    # ------------------------------------------------------ 데이터·검증
    ok(f"데이터: 판 {len(puzzles)}개 · 대표 {len(featureds)}개(≥12) · 카테고리 {len(cats)}개",
       len(puzzles) >= 12 and len(featureds) >= 12 and len(cats) >= 5,
       f"{len(puzzles)} / {len(featureds)} / {len(cats)}")
    vr = bp.verify_output(data)
    ok("데이터 검증: start 순열 · initial.conflict · solution 경로 · BFS minSwaps 최소성 · 노이즈 규칙",
       vr["ok"], "; ".join(vr["errors"][:5]) or f"{len(vr['puzzles'])}판 통과")
    s4 = [p for p in puzzles if p["size"] == 4]
    s5 = [p for p in puzzles if p["size"] == 5]
    s6 = [p for p in puzzles if p["size"] == 6]
    ok("난이도 규칙: 입문 4칸 전부 minSwaps == 1", all(p["minSwaps"] == 1 for p in s4) and len(s4) > 0, f"{len(s4)}판")
    ok("난이도 규칙: 중급 5칸 전부 2 ≤ minSwaps ≤ 3", all(2 <= p["minSwaps"] <= 3 for p in s5) and len(s5) > 0,
       f"{len(s5)}판 · {sorted(set(p['minSwaps'] for p in s5))}")
    ok("난이도 규칙: 상급 6칸 전부 2 ≤ minSwaps ≤ 3 (3수 우선)", all(2 <= p["minSwaps"] <= 3 for p in s6) and len(s6) > 0,
       f"{len(s6)}판 · minSwaps 분포 { {k: sum(1 for p in s6 if p['minSwaps'] == k) for k in sorted(set(p['minSwaps'] for p in s6))} }")
    ok("minSwaps 분포·해법 배열 저장", all(isinstance(p["solution"], list) and len(p["solution"]) == p["minSwaps"] for p in puzzles),
       meta["counts"].get("byMinSwaps"))
    ok("노이즈 규칙: 부모·제품명 포함관계 중복 0 · TV 플랫폼/작품 혼재 0",
       all(bp.subset_noise_reason(p["key"], [n["name"] for n in p["nodes"]], [n["label"] for n in p["nodes"]]) is None for p in puzzles))
    tv = [p for p in puzzles if p["key"] == "content-tv"]
    ok("TV 카테고리: 플랫폼 전용 또는 작품 전용만",
       all((all(bp.is_ott_platform(n["name"]) for n in p["nodes"]) or not any(bp.is_ott_platform(n["name"]) for n in p["nodes"]))
           for p in tv), f"{len(tv)}판")
    ok("Aestura 중복 쌍 없음", not any(
        any(("Aestura" == a["label"] and "Aestura" in b["label"]) or ("Aestura" == b["label"] and "Aestura" in a["label"])
            for i, a in enumerate(p["nodes"]) for b in p["nodes"][i + 1:]) for p in puzzles))
    ok("v3 기록: 노이즈 제거 전/후 수치 · 난이도 분포 저장",
       bool(meta.get("v3", {}).get("noiseFilter", {}).get("before")) and bool(meta.get("v3", {}).get("difficulty")),
       f"노이즈 전 {meta['v3']['noiseFilter']['before']['puzzles']} → 후 {meta['v3']['noiseFilter']['after']['puzzles']}")

    # ------------------------------------------------------ v4 데이터 인사이트
    iv = verify_insights(data, insights)
    ok("v4 insights.json: 경합 질문 TOP 5 · 허브 브랜드 TOP 5 · 카테고리 밀도 · 자동 탈락 사유가 puzzles.json 재계산과 일치",
       iv["ok"], "; ".join(iv["errors"][:5]) or
       f"경합 1위 {insights['topConflictQuestions'][0]['slug']} {insights['topConflictQuestions'][0]['count']}판 · "
       f"허브 1위 {insights['topHubBrands'][0]['label']} {insights['topHubBrands'][0]['count']}판 · "
       f"카테고리 {insights['categoryDensity']['generated']}/{insights['totals']['curatedCategories']} · 탈락 {insights['categoryDensity']['dropped']}")

    # ------------------------------------------------------ 보안
    sec = security_scan()
    ok("보안: public/ · qa/ · 워크플로에 키·인증 헤더·원문 필드 없음", sec["ok"],
       "; ".join(sec["problems"][:5]) or f"{sec['filesChecked']}개 파일 검사")
    raw_dirs = [BASE.parent / "api_probe" / "raw", BASE.parent / "api_probe" / "raw_v2"]
    if all(d.is_dir() for d in raw_dirs):
        leak = bp.leak_scan(PUBLIC, data, raw_dirs)
        ok("보안: 공개 파일 금지 패턴·원문 발췌 대조 누출 0", leak["ok"],
           "; ".join(leak["problems"][:5]) or f"{len(leak['files_checked'])}개 파일 · 원문 발췌 {leak['raw_snippets_checked']}건 대조")
    else:
        ok("보안: 공개 파일 금지 패턴 검사", sec["ok"])

    # ------------------------------------------------------ SSG 산출물 (전체 117판)
    ssg_problems = []
    titles = []
    for p in puzzles:
        page_path = PUBLIC / "play" / p["id"] / "index.html"
        if not page_path.exists():
            ssg_problems.append(f"{p['id']} 페이지 없음")
            continue
        h = page_path.read_text(encoding="utf-8")
        tm = re.search(r"<title>(.*?)</title>", h)
        titles.append(tm.group(1) if tm else "")
        for needle, label in [
            ('<meta name="description" content="', "description"),
            ('<link rel="canonical" href="', "canonical"),
            ('<meta property="og:title" content="', "og:title"),
            ('<meta property="og:description" content="', "og:description"),
            ('<meta property="og:url" content="', "og:url"),
            ('<meta property="og:image" content="', "og:image"),
            ('<meta name="twitter:card" content="summary_large_image">', "twitter:card"),
            ('<meta name="twitter:image" content="', "twitter:image"),
            ('<script type="application/ld+json">', "JSON-LD"),
        ]:
            if needle not in h:
                ssg_problems.append(f"{p['id']} {label} 없음")
        # 절대 canonical / og:url
        cm = re.search(r'<link rel="canonical" href="([^"]+)"', h)
        want = f"{BASE_URL}/play/{p['id']}/"
        if not cm or cm.group(1) != want:
            ssg_problems.append(f"{p['id']} canonical {cm.group(1) if cm else None}")
        if f'<meta property="og:url" content="{want}">' not in h:
            ssg_problems.append(f"{p['id']} og:url")
        want_og = f"{BASE_URL}/og/{p['id']}.png" if p.get("featured") else f"{BASE_URL}/og/default.png"
        if f'<meta property="og:image" content="{want_og}">' not in h:
            ssg_problems.append(f"{p['id']} og:image {want_og}")
        # 경합 질문 원문 URL 직접 표시
        for slug in conflict_slugs_of(p):
            if f"https://www.genrank.com/ko-kr/q/{slug}" not in h:
                ssg_problems.append(f"{p['id']} 경합 질문 링크 {slug}")
                break
        if p["categoryUrl"] not in h:
            ssg_problems.append(f"{p['id']} 카테고리 원문 링크")
        jm = re.search(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)
        if jm:
            try:
                jd = json.loads(jm.group(1).replace("<\\/", "</"))
                types = [n.get("@type") for n in jd.get("@graph", [])]
                if "Quiz" not in types or "WebPage" not in types or "BreadcrumbList" not in types:
                    ssg_problems.append(f"{p['id']} JSON-LD 타입 {types}")
            except Exception as e:
                ssg_problems.append(f"{p['id']} JSON-LD 파싱 실패 {e}")
    ok(f"SSG: 전체 {len(puzzles)}판 개별 페이지(고유 title {len(set(titles))} · 절대 canonical/og:url · OG/Twitter/JSON-LD · 경합 질문 원문 링크)",
       not ssg_problems and len(titles) == len(puzzles) and len(set(titles)) == len(puzzles),
       "; ".join(ssg_problems[:6]) or f"{len(puzzles)}페이지")

    og_problems = []
    from PIL import Image
    for name in ["default.png"] + [f"{p['id']}.png" for p in featureds]:
        ogp = PUBLIC / "og" / name
        if not ogp.exists():
            og_problems.append(f"{name} 없음")
        else:
            with Image.open(ogp) as im:
                if im.size != (1200, 630):
                    og_problems.append(f"{name} 크기 {im.size}")
    ok("SSG: og/default.png + 대표 12판 og PNG 1200×630", not og_problems,
       "; ".join(og_problems[:5]) or f"{len(featureds) + 1}개")

    sm = (PUBLIC / "sitemap.xml").read_text(encoding="utf-8") if (PUBLIC / "sitemap.xml").exists() else ""
    sm_locs = re.findall(r"<loc>(.*?)</loc>", sm)
    want_locs = [f"{BASE_URL}/"] + [f"{BASE_URL}/play/{p['id']}/" for p in puzzles]
    ok(f"SSG: sitemap.xml 에 홈 + 전체 {len(puzzles)}판 = {len(puzzles) + 1}개 절대 URL",
       sorted(sm_locs) == sorted(want_locs) and "<urlset" in sm, f"{len(sm_locs)}개 URL")
    rb = (PUBLIC / "robots.txt").read_text(encoding="utf-8") if (PUBLIC / "robots.txt").exists() else ""
    ok("robots.txt: Allow: / · noindex 없음 · 절대 Sitemap 표기",
       "Allow: /" in rb and "noindex" not in rb.lower() and f"Sitemap: {BASE_URL}/sitemap.xml" in rb, rb.replace("\n", " | ")[:140])

    # ------------------------------------------------------ index.html 정적 본문 (JS 없이)
    idx_html = (PUBLIC / "index.html").read_text(encoding="utf-8")
    idx_problems = []
    for needle, label in [
        (f'<link rel="canonical" href="{BASE_URL}/">', "canonical 절대 URL"),
        (f'<meta property="og:url" content="{BASE_URL}/">', "og:url 절대 URL"),
        (f'<meta property="og:image" content="{BASE_URL}/og/default.png">', "og:image 절대 URL"),
        ('<h1>다 이어졌는데, 한 장이 겹쳤어요.</h1>', "h1"),
        ("매일 1분", "용도 1줄(매일 1분)"),
        ("일일 퍼즐", "용도 1줄(일일 퍼즐)"),
        ('id="insights"', "데이터에서 찾은 사실 섹션"),
        ("데이터에서 찾은 사실", "인사이트 제목"),
        (insights["topConflictQuestions"][0]["text"], "경합 1위 질문 텍스트"),
        (f'{insights["topConflictQuestions"][0]["count"]}판', "경합 1위 출현 수"),
        (insights["topConflictQuestions"][0]["url"], "경합 1위 질문 원문 URL"),
        (insights["topHubBrands"][0]["label"], "허브 1위 브랜드"),
        (f'{insights["topHubBrands"][0]["count"]}판', "허브 1위 출현 수"),
        ("카테고리별 루프 생성 밀도", "카테고리 밀도 표"),
        ("완성 원 0개", "자동 탈락 사유"),
        ("https://www.genrank.com/ko-kr/q/games-considered-must-play-classics-ko", "질문 원문 URL 직접 표시"),
        ("https://www.genrank.com/ko-kr/c/content-gaming", "카테고리 원문 URL 직접 표시"),
        ("출처: GenRank.com", "출처 표기"),
        ('href="play/gm-4-01/"', "인사이트 → 판 링크"),
        ('data-open-puzzle="gm-4-01"', "인사이트 판 열기 훅"),
    ]:
        if needle not in idx_html:
            idx_problems.append(label)
    if "noindex" in idx_html.lower():
        idx_problems.append("noindex")
    for slug, cnt in [(it["slug"], it["count"]) for it in insights["topConflictQuestions"]]:
        if f"https://www.genrank.com/ko-kr/q/{slug}" not in idx_html:
            idx_problems.append(f"질문 URL {slug}")
    dropped_reason = insights["categoryDensity"]["droppedReasons"][0]["reason"]
    if dropped_reason not in idx_html.replace("&quot;", '"'):
        idx_problems.append("탈락 사유 문장")
    body_text = re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", idx_html, flags=re.S)
    body_text = re.sub(r"\s+", " ", body_text).strip()
    ok("index.html 정적 본문(JS 없이): h1 · 용도 1줄 · 데이터에서 찾은 사실(TOP 5 · 밀도 표 · 탈락 사유) · 원문 URL 링크 · 절대 canonical/og:url/og:image",
       not idx_problems and len(body_text) >= 2000,
       "; ".join(idx_problems[:6]) or f"본문 텍스트 {len(body_text):,}자")

    srv, base = start_server(PUBLIC)
    console_errors, page_errors, failed_requests = [], [], []
    report = {}
    try:
        with sync_playwright() as pw:
            exe = os.environ.get("CHROMIUM_PATH", DEFAULT_CHROMIUM)
            libs = os.environ.get("CHROMIUM_LIBS", DEFAULT_LIBS)
            env = dict(os.environ)
            if libs and os.path.isdir(libs) and "LD_LIBRARY_PATH" not in os.environ:
                env["LD_LIBRARY_PATH"] = libs
            browser = pw.chromium.launch(executable_path=exe, args=["--no-sandbox"], env=env)
            report["browser_version"] = browser.version

            def wire(page, tag):
                page.on("console", lambda m: console_errors.append(f"[{tag}] console.{m.type}: {m.text}") if m.type == "error" else None)
                page.on("pageerror", lambda e: page_errors.append(f"[{tag}] {e}"))
                page.on("requestfailed", lambda r: failed_requests.append(f"[{tag}] {r.url} {r.failure}"))

            def wait_ready(page):
                page.wait_for_selector("#board .node")
                page.wait_for_function("document.querySelector('#match-count').textContent.trim() !== '– / –'")

            def snap(page, name, docs=False, full=False):
                if not full:
                    page.evaluate("window.scrollTo(0, 0)")
                    page.wait_for_timeout(60)
                target = (DOCS_SHOTS if docs else QA) / name
                page.screenshot(path=str(target), full_page=full)
                return target

            def text(page, sel):
                return page.eval_on_selector(sel, "el => el.textContent.trim()")

            def count(page, sel):
                return page.eval_on_selector_all(sel, "els => els.length")

            def wait_puzzle(page, pid, match_text):
                page.wait_for_function(
                    """([pid, mt]) => {
                        const cur = document.querySelector('#puzzle-list .pz.is-current');
                        return cur && cur.getAttribute('data-id') === pid &&
                               document.querySelector('#match-count').textContent.trim() === mt;
                    }""", arg=[pid, match_text])

            def click_swap(page, i, j):
                page.click(f'#board [data-pos="{i}"]')
                page.click(f'#board [data-pos="{j}"]')

            def solve_by_hints(page, p, expect_moves=None, touch=False):
                n = p["size"]
                moves = 0
                for step in range(6):
                    if page.is_visible("#evidence"):
                        break
                    page.click("#btn-hint")
                    if count(page, ".node.is-hint") != 1 or "자리를 다른 이름과" not in text(page, "#hint-line"):
                        return False, f"힌트 1단계 불일치 (hint nodes={count(page, '.node.is-hint')})"
                    page.click("#btn-hint")
                    if count(page, ".node.is-hint") != 2 or "↔" not in text(page, "#hint-line"):
                        return False, f"힌트 2단계 불일치 (hint nodes={count(page, '.node.is-hint')})"
                    poss = page.eval_on_selector_all(".node.is-hint", "els => els.map(e => e.getAttribute('data-pos'))")
                    if len(poss) != 2:
                        return False, f"힌트 노드 위치 {poss}"
                    if touch:
                        page.tap(f'#board [data-pos="{poss[0]}"]')
                        page.tap(f'#board [data-pos="{poss[1]}"]')
                    else:
                        click_swap(page, poss[0], poss[1])
                    moves += 1
                    done = page.is_visible("#evidence")
                    if step < (expect_moves or p["minSwaps"]) - 1 and done:
                        return False, f"{step + 1}번째 교환에서 이미 완성"
                    if step < 1 and done is False and text(page, "#match-count") == f"{n} / {n}":
                        return False, "매칭은 n/n 인데 완성 배너가 안 뜸"
                if not page.is_visible("#evidence"):
                    return False, "힌트 반복으로 완성되지 않음"
                if expect_moves is not None and moves != expect_moves:
                    return False, f"힌트 해법 {moves}회 != 최소 {expect_moves}회"
                return True, f"{moves}회"

            # --------------------------------------------------- desktop
            ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
            try:
                ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
            except Exception:
                pass
            page = ctx.new_page()
            wire(page, "desktop")
            page.goto(base + "/", wait_until="load")
            wait_ready(page)

            p0 = daily_p
            n0 = p0["size"]
            ok(f"오늘의 판: KST {today_key} ({today_dow}) 결정적 시드 → {daily_id} 로 시작 (기본 열기)",
               page.evaluate("location.hash") == "#" + daily_id,
               f"hash={page.evaluate('location.hash')} expected=#{daily_id}")
            ok("오늘의 판 표시: 날짜·푼 판 0/117·연속 0일 · 오늘의 판일 때 버튼 숨김",
               text(page, "#daily-date") == f"{today_key} ({today_dow})" and
               "푼 판 0" in text(page, "#daily-strip") and "/ 117" in text(page, "#daily-strip") and
               "연속 0일" in text(page, "#daily-strip") and page.eval_on_selector("#btn-daily", "e => e.hidden"),
               text(page, "#daily-strip").replace("\n", " "))
            purpose_box = page.eval_on_selector(".purpose", "el => { const r = el.getBoundingClientRect(); return {top: r.top, bottom: r.bottom, text: el.textContent.trim()}; }")
            ok("첫 화면(스크롤 없이) 용도 1줄: 누가·언제·왜 — 'AI 추천… 매일 1분… 일일 퍼즐'",
               purpose_box["bottom"] > 0 and purpose_box["bottom"] <= 800 and "매일 1분" in purpose_box["text"] and
               "일일 퍼즐" in purpose_box["text"] and "AI 추천" in purpose_box["text"],
               f"bottom={round(purpose_box['bottom'])} · {purpose_box['text'][:70]}")
            ok("헤드라인: '다 이어졌는데, 한 장이 겹쳤어요.'", text(page, "h1") == "다 이어졌는데, 한 장이 겹쳤어요.", text(page, "h1"))
            ok("조작 안내 1줄: '바꿀 이름 2개를 차례로 누르세요.' (보드 근처)",
               page.is_visible("#howto") and text(page, "#howto") == "바꿀 이름 2개를 차례로 누르세요.",
               text(page, "#howto") if page.is_visible("#howto") else "안 보임")
            ok(f"기본 판({p0['id']}) 초기 매칭 {p0['initial']['matching']} / {n0}",
               text(page, "#match-count") == f"{p0['initial']['matching']} / {n0}", text(page, "#match-count"))
            ok("초기 노드 수 · 중앙 문구(경합 틈 수 · 부족 질문 장수)",
               count(page, "#board .node") == n0 and text(page, ".center__label") == expected_center(p0) and
               text(page, ".center__sub") == expected_center_sub(p0),
               f"nodes={count(page, '#board .node')} label={text(page, '.center__label')} sub={text(page, '.center__sub') if count(page, '.center__sub') else ''}")
            ok("단일 질문 충돌 배지에 질문 짧은 이름 표시 · 옛 '겹친 질문' 문구 없음",
               count(page, ".badge--conflict") > 0 and all(
                   t and t != "겹친 질문"
                   for t in page.eval_on_selector_all(".badge--conflict .badge__text", "els => els.map(e => e.textContent.trim())")),
               page.eval_on_selector_all(".badge--conflict .badge__text", "els => els.map(e => e.textContent.trim())"))
            status0 = text(page, "#status")
            slugs_all = list(data["questions"].keys())
            ok("초기 충돌 안내에 원시 슬러그 없음 · 질문 제목과 '같이 쓰고 있어요'/'장뿐이에요' 표시",
               not any(s in status0 for s in slugs_all) and
               ("같이 쓰고 있어요" in status0 or "장뿐이에요" in status0) and count(page, "#status code") == 0,
               status0[:120])
            cg, ogc = expected_gap_counts(p0)
            ok("초기 겹침 배지·유효 배지 수가 데이터와 일치",
               count(page, ".badge--conflict") == cg and count(page, ".badge--ok") == ogc,
               f"conflict={count(page, '.badge--conflict')}/{cg} ok={count(page, '.badge--ok')}/{ogc}")
            ok("초기 주홍 점선·실선 수가 데이터와 일치",
               count(page, ".edge--conflict") == cg and count(page, ".edge--ok") == ogc)
            href0 = page.eval_on_selector("footer a", "a => a.href")
            ok("화면에 출처: GenRank.com · 원본 링크", "출처: GenRank.com" in page.inner_text("body") and href0.rstrip("/") == "https://www.genrank.com", href0)
            ok(f"측정 주 {week} 표기", week in page.inner_text("header"))
            ok("난이도 탭 판 수가 데이터와 일치",
               all(text(page, f'#tabs [data-size="{t["size"]}"]').find(str(t["count"])) != -1 for t in tiers),
               [(t["size"], t["count"]) for t in tiers])
            t4 = next(t for t in tiers if t["size"] == 4)
            ok(f"입문 4칸 목록 {t4['count']}판", count(page, "#puzzle-list .pz") == t4["count"], count(page, "#puzzle-list .pz"))
            n_chips = count(page, "#cat-filter .cat-chip")
            ok("카테고리 필터 칩(전체 + 6개 카테고리 · 0판 카테고리 포함)", n_chips == 1 + len(cats), f"{n_chips} vs {1 + len(cats)}")
            ok("판 목록 메타에 '최소 N수' 표시", f"최소 {p0['minSwaps']}수" in text(page, "#puzzle-list .pz.is-current"), text(page, "#puzzle-list .pz.is-current")[:60])
            snap(page, "desktop_initial.png", docs=True)
            ok("스크린샷 docs/screenshots/desktop_initial.png", (DOCS_SHOTS / "desktop_initial.png").exists())

            # 카테고리 필터 동작 (4칸 게임)
            game4 = len([p for p in puzzles if p["key"] == "content-gaming" and p["size"] == 4])
            page.click('#cat-filter .cat-chip[data-cat="content-gaming"]')
            listed = page.eval_on_selector_all("#puzzle-list .pz", "els => els.map(e => e.getAttribute('data-id'))")
            ok(f"카테고리 필터 '게임' → 게임 4칸 {game4}판만",
               len(listed) == game4 and all(i.startswith("gm-") for i in listed), f"{len(listed)}판")
            page.click('#cat-filter .cat-chip[data-cat="all"]')
            ok("카테고리 필터 '전체' → 원래 판 수", count(page, "#puzzle-list .pz") == t4["count"])

            # 빈 필터 결과 (5칸 + 뷰티 0판) → 안내 + 초기화 버튼
            page.click('#tabs [data-size="5"]')
            t5 = next(t for t in tiers if t["size"] == 5)
            ok("중급 5칸 탭: 뷰티 0판 칩이 보이고 0판 카테고리 칩 표시",
               count(page, '#cat-filter .cat-chip[data-cat="products-beauty"].is-empty') == 1,
               page.eval_on_selector_all(".cat-chip", "els => els.map(e => e.textContent.trim())"))
            page.click('#cat-filter .cat-chip[data-cat="products-beauty"]')
            ok("빈 필터 결과 0건: 안내 문구 + '전체 카테고리 보기' 초기화 버튼",
               page.is_visible("#empty-filter") and "뷰티 판이 없어요" in text(page, "#empty-filter") and
               page.is_visible("#btn-clear-filter") and "0판" in text(page, "#picker-count"),
               text(page, "#empty-filter")[:90])
            page.click("#btn-clear-filter")
            ok("빈 필터 초기화 버튼 → 전체 5칸 목록 복원",
               count(page, "#puzzle-list .pz") == t5["count"] and count(page, '#cat-filter .cat-chip.is-active[data-cat="all"]') == 1,
               count(page, "#puzzle-list .pz"))
            page.click('#tabs [data-size="4"]')
            page.click(f'#puzzle-list [data-id="{p0["id"]}"]')
            wait_puzzle(page, p0["id"], f"{p0['initial']['matching']} / {n0}")

            # 힌트 → 완성 (오늘의 판)
            ok(f"오늘의 판({p0['id']}) 힌트를 따라 {p0['minSwaps']}회 교환으로 완성",
               *solve_by_hints(page, p0, expect_moves=p0["minSwaps"]))
            page.wait_for_selector("#evidence:not([hidden])")
            page.wait_for_timeout(250)
            ok(f"완성: 도장 · 배너 · 매칭 {n0} / {n0}",
               count(page, ".stamp") == 1 and page.is_visible("#evidence .banner") and "원이 닫혔어요" in text(page, "#evidence .banner")
               and text(page, "#match-count") == f"{n0} / {n0}" and text(page, "#banner-text").find("질문") != -1)

            # v4: 완성 패널 다음 행동 3가지 + 결과 복사
            solved_now = {p0["id"]}
            ns_kind, ns_p = expected_next_step(p0, puzzles, solved_now)
            sh_p, sh_list = expected_shared(p0, puzzles, solved_now)
            pq = data["questions"][primary_conflict_slug(p0)]
            ns_sub = f"{ns_p['tier']} {ns_p['size']}칸 {cats[ns_p['key']]['shortName']} · 최소 {ns_p['minSwaps']}수" + (" · 다음 미해결 판" if ns_kind == "next" else "")
            ok("완성 패널 ① '다음 단계 도전' 버튼: 1수→2수→3수/다음 미해결 판 — 예상 대상과 일치",
               page.is_visible("#btn-next-step") and page.get_attribute("#btn-next-step", "data-next-id") == ns_p["id"] and
               text(page, "#btn-next-step .action-btn__main") == "다음 단계 도전" and
               text(page, "#btn-next-step .action-btn__sub") == ns_sub,
               f"{ns_p['id']} · {text(page, '#btn-next-step .action-btn__sub')} vs {ns_sub}")
            ok("완성 패널 ② '같은 질문이 얽힌 다른 판 보기' 버튼: 경합 질문 공유 판으로 이동",
               page.is_visible("#btn-shared-q") and page.get_attribute("#btn-shared-q", "data-next-id") == sh_p["id"] and
               text(page, "#btn-shared-q .action-btn__main") == "같은 질문이 얽힌 다른 판 보기" and
               text(page, "#btn-shared-q .action-btn__sub") == f"‘{pq['text']}’ · {len(sh_list)}판",
               f"{sh_p['id']} · {text(page, '#btn-shared-q .action-btn__sub')}")
            qrank_href = page.get_attribute("#link-q-rank", "href")
            ok("완성 패널 ③ 'GenRank 원문 질문에서 브랜드 순위 비교' 링크 + 원문 질문 URL 직접 표시",
               page.is_visible("#link-q-rank") and qrank_href == f"https://www.genrank.com/ko-kr/q/{primary_conflict_slug(p0)}" and
               text(page, "#link-q-rank .action-btn__main") == "GenRank 원문 질문에서 브랜드 순위 비교" and
               f"https://www.genrank.com/ko-kr/q/{primary_conflict_slug(p0)}" in text(page, ".next-url"),
               f"{qrank_href} · {text(page, '.next-url')[:80]}")
            ev_url_texts = page.eval_on_selector_all(".evidence__url a", "as => as.map(a => a.textContent.trim())")
            ev_q_urls = [t for t in ev_url_texts if "/ko-kr/q/" in t]
            ok(f"근거 패널 {n0}항목 · 질문 원문 링크 {n0}개 (/ko-kr/q/) · 원문 URL 글자로 직접 표시 + 카테고리 원문 URL",
               count(page, ".evidence__item") == n0 and count(page, ".evidence__q a") == n0 and
               page.is_visible(".evidence__url a") and len(ev_q_urls) == n0 and
               all(t.startswith("https://www.genrank.com/ko-kr/q/") for t in ev_q_urls) and
               all(h.startswith("https://www.genrank.com/ko-kr/q/") for h in page.eval_on_selector_all(".evidence__q a", "as => as.map(a => a.href)")) and
               any(t.startswith("https://www.genrank.com/ko-kr/c/") for t in ev_url_texts),
               f"질문 URL {len(ev_q_urls)}/{n0} · {ev_q_urls[:1]}")
            ok(f"근거 패널 브랜드 원문 링크 {n0 * 2}개 (/ko-kr/e/)",
               count(page, ".evidence__gap a") == n0 * 2 and
               all(h.startswith("https://www.genrank.com/ko-kr/e/") for h in page.eval_on_selector_all(".evidence__gap a", "as => as.map(a => a.href)")))
            ev_text = page.inner_text("#evidence")
            ok("완성 근거의 원시 키 details 는 닫힘(기본 비노출)",
               count(page, ".evidence__slug code") == n0 * 3 and count(page, ".evidence__slug code:visible") == 0 and
               count(page, ".evidence__more summary") == n0,
               f"codes={count(page, '.evidence__slug code')} visible={count(page, '.evidence__slug code:visible')}")
            ok("details 요약 문구 '원문 키·상세 보기'", text(page, ".evidence__more summary") == "원문 키·상세 보기")
            page.click(".evidence__more summary")
            ok("details 를 열면 질문 슬러그가 보임",
               page.is_visible(".evidence__slug code") and text(page, ".evidence__slug code") in slugs_all,
               text(page, ".evidence__slug code") if page.is_visible(".evidence__slug code") else "안 보임")
            page.click(".evidence__more summary")
            ok("완성 맥락 1줄: '실제 AI가 한 답변에 함께 언급한 조합이에요.'",
               "실제 AI가 한 답변에 함께 언급한 조합이에요." in ev_text)
            ok(f"근거 패널에 측정 주 {week} · 출처 GenRank.com · 카테고리 원문 링크",
               week in ev_text and "GenRank.com" in ev_text and
               any(h.startswith("https://www.genrank.com/ko-kr/c/") for h in page.eval_on_selector_all("#evidence a", "as => as.map(a => a.href)")))
            page.wait_for_timeout(300)
            snap(page, "desktop_solved.png", docs=True)
            ok("스크린샷 docs/screenshots/desktop_solved.png", (DOCS_SHOTS / "desktop_solved.png").exists())

            # 기록 표시 + localStorage
            store = json.loads(page.evaluate("localStorage.getItem('close-the-loop-progress-v1')")) if page.evaluate("localStorage.getItem('close-the-loop-progress-v1')") else {}
            ok("localStorage 기록: 푼 판 1 · 연속 1일 · 오늘 날짜 저장, 화면 표시 갱신",
               list(store.get("solved", {}).keys()) == [p0["id"]] and store.get("streak") == 1 and store.get("last") == today_key and
               "푼 판 1" in text(page, "#daily-strip") and "연속 1일" in text(page, "#daily-strip"),
               json.dumps(store, ensure_ascii=False)[:140])

            # 결과 복사 (절대 /play/{id}/ URL 포함)
            page.click("#btn-copy")
            copied_label = False
            try:
                page.wait_for_function("document.querySelector('#btn-copy .action-btn__main').textContent.trim() === '복사됨'", timeout=1200)
                copied_label = True
            except Exception:
                copied_label = False
            ok("결과 복사: 버튼이 '복사됨' 으로 바뀜", copied_label, text(page, "#btn-copy .action-btn__main"))
            clip = ""
            try:
                clip = page.evaluate("navigator.clipboard.readText()")
            except Exception as e:
                clip = f"ERR {e}"
            expect_line1 = f"딱 한 바퀴 · {p0['tier']} {p0['size']}칸({cats[p0['key']]['shortName']}) · {p0['minSwaps']}회 완성"
            expect_line2 = f"측정 주 {week} · 출처: GenRank.com"
            expect_line3 = base + f"/play/{p0['id']}/"
            lines = clip.splitlines() if isinstance(clip, str) else []
            ok("결과 복사 클립보드 3줄: 제목 · 측정 주/출처 · /play/{id}/ 절대 URL",
               len(lines) == 3 and lines[0] == expect_line1 and lines[1] == expect_line2 and lines[2] == expect_line3,
               clip.replace("\n", " | ")[:220])
            page.wait_for_timeout(1800)
            ok("'복사됨' 1.5초 뒤 '결과 복사' 로 복원", text(page, "#btn-copy .action-btn__main") == "결과 복사", text(page, "#btn-copy .action-btn__main"))

            # 다음 행동 버튼 실제 동작
            page.click("#btn-next-step")
            page.wait_for_function("(id) => location.hash === '#' + id", arg=ns_p["id"])
            wait_puzzle(page, ns_p["id"], f"{ns_p['initial']['matching']} / {ns_p['size']}")
            ok(f"① '다음 단계 도전' 클릭 → {ns_p['id']} ({ns_p['tier']} {ns_p['size']}칸 최소 {ns_p['minSwaps']}수) 로 이동",
               page.evaluate("location.hash") == "#" + ns_p["id"] and text(page, "#match-count") == f"{ns_p['initial']['matching']} / {ns_p['size']}",
               f"hash={page.evaluate('location.hash')}")
            ok("오늘의 판이 아닐 때 '오늘의 판 열기' 버튼 표시",
               page.is_visible("#btn-daily") and text(page, "#btn-daily") == "오늘의 판 열기")
            page.click("#btn-daily")
            wait_puzzle(page, p0["id"], f"{p0['initial']['matching']} / {n0}")
            ok("'오늘의 판 열기' → 오늘의 판으로 복귀", page.evaluate("location.hash") == "#" + p0["id"])

            # 같은 질문이 얽힌 다른 판 보기 (오늘의 판으로 돌아온 직후라 초기 상태 → 바로 풀이)
            for (i, j) in p0["solution"]:
                click_swap(page, i, j)
            page.wait_for_selector("#evidence:not([hidden])")
            page.click("#btn-shared-q")
            page.wait_for_function("(id) => location.hash === '#' + id", arg=sh_p["id"])
            wait_puzzle(page, sh_p["id"], f"{sh_p['initial']['matching']} / {sh_p['size']}")
            ok(f"② '같은 질문이 얽힌 다른 판 보기' 클릭 → {sh_p['id']} 로 이동 (경합 질문 공유)",
               page.evaluate("location.hash") == "#" + sh_p["id"] and shares_question(sh_p, primary_conflict_slug(p0)))

            # 되돌리기 · 키보드
            page.click('#tabs [data-size="4"]')
            page.click(f'#puzzle-list [data-id="{p0["id"]}"]')
            wait_puzzle(page, p0["id"], f"{p0['initial']['matching']} / {n0}")
            page.focus('#board [data-pos="0"]')
            page.keyboard.press("Enter")
            ok("키보드 Enter로 첫 노드 선택", "선택됨" in text(page, "#status") and count(page, ".node.is-selected") == 1)
            page.keyboard.press("Tab")
            page.keyboard.press("Enter")
            ok("키보드로 교환 → 이동 1 · 힌트/초기화 버튼 활성",
               text(page, "#moves") == "1" and not page.is_disabled("#btn-reset") and not page.is_disabled("#btn-undo"))
            page.click("#btn-reset")
            page.click("#btn-hint")
            ok("힌트 표시", page.is_visible("#hint-line") and "힌트" in text(page, "#hint-line"))
            page.click("#btn-undo") if not page.is_disabled("#btn-undo") else None
            page.click("#btn-reset")
            ok("초기화 → 이동 0 · 초기 매칭",
               text(page, "#moves") == "0" and text(page, "#match-count") == f"{p0['initial']['matching']} / {n0}")

            # 연속일 이어가기: 어제 풀이 기록(연속 2일) + 오늘 완성 → 연속 3일, 푼 판 2
            fake_id = next(p["id"] for p in featureds if p["id"] != p0["id"])
            page.evaluate("""(args) => {
                const solved = {};
                solved[args.f] = { date: args.y, moves: 1 };
                localStorage.setItem('close-the-loop-progress-v1', JSON.stringify({
                    solved: solved, streak: 2, last: args.y, best: 2
                }));
            }""", {"y": yesterday_key, "f": fake_id})
            page.reload(wait_until="load")
            wait_ready(page)
            ok("어제까지 연속 2일 기록을 이어받아 표시 (푼 판 1 · 연속 2일)",
               "푼 판 1" in text(page, "#daily-strip") and "연속 2일" in text(page, "#daily-strip"),
               text(page, "#daily-strip").replace("\n", " "))
            for (i, j) in p0["solution"]:
                click_swap(page, i, j)
            page.wait_for_selector("#evidence:not([hidden])")
            ok("오늘 완성 → 연속 3일 · 푼 판 2 · 저장값 갱신",
               "푼 판 2" in text(page, "#daily-strip") and "연속 3일" in text(page, "#daily-strip") and
               json.loads(page.evaluate("localStorage.getItem('close-the-loop-progress-v1')")).get("streak") == 3,
               text(page, "#daily-strip").replace("\n", " "))
            page.evaluate("localStorage.removeItem('close-the-loop-progress-v1')")

            # 6칸 상급 대표 (3수 우선) — sw-6-01
            p6 = next((p for p in featureds if p["size"] == 6 and p["minSwaps"] == 3), None) \
                or next(p for p in puzzles if p["size"] == 6 and p["minSwaps"] == 3) \
                or next(p for p in puzzles if p["size"] == 6)
            page.click('#tabs [data-size="6"]')
            t6 = next(t for t in tiers if t["size"] == 6)
            ok(f"상급 6칸 탭 {t6['count']}판", count(page, "#puzzle-list .pz") == t6["count"], count(page, "#puzzle-list .pz"))
            page.click(f'#puzzle-list [data-id="{p6["id"]}"]')
            wait_puzzle(page, p6["id"], f"{p6['initial']['matching']} / 6")
            ok(f"6칸 상급 판 {p6['id']}: 노드 6개 · {p6['initial']['matching']} / 6 · 최소 {p6['minSwaps']}수",
               count(page, "#board .node") == 6 and text(page, ".center__label") == expected_center(p6) and
               text(page, ".center__sub") == expected_center_sub(p6) and
               f"최소 {p6['minSwaps']}수" in text(page, "#puzzle-list .pz.is-current"),
               text(page, "#puzzle-list .pz.is-current")[:80])
            cg6_cnt, uq6_cnt = conflict_summary(p6)
            exp_multi = f"{uq6_cnt}장 공유" if uq6_cnt > 1 else None
            conf_badge_texts = page.eval_on_selector_all(".badge--conflict .badge__text", "els => els.map(e => e.textContent.trim())")
            ok(f"6칸 상급 {p6['id']}: 빨간 점선 {cg6_cnt}곳 = 중앙 '{expected_center(p6)}' / '{expected_center_sub(p6)}' · 다중 질문 틈 라벨 'N장 공유'",
               count(page, ".edge--conflict") == cg6_cnt and count(page, ".badge--conflict") == cg6_cnt and
               (exp_multi is None or all(t == exp_multi for t in conf_badge_texts)) and
               all(t != "겹친 질문" and t for t in conf_badge_texts),
               f"edges={count(page, '.edge--conflict')} badges={conf_badge_texts}")
            no_halo = page.eval_on_selector(".badge__no", "el => { const cs = getComputedStyle(el); return cs.paintOrder + '|' + cs.strokeWidth + '|' + cs.stroke; }")
            ok("‘틈 N’ 라벨 종이색 테두리(paint-order stroke) 유지", no_halo.startswith("stroke") and "6px" in no_halo, no_halo)
            snap(page, "desktop_6node.png")
            ok("스크린샷 qa/desktop_6node.png", (QA / "desktop_6node.png").exists())
            ok(f"6칸 상급({p6['minSwaps']}수) 힌트 반복으로 최소 {p6['minSwaps']}회 완성",
               *solve_by_hints(page, p6, expect_moves=p6["minSwaps"]))
            ns6_kind, ns6_p = expected_next_step(p6, puzzles, {p6["id"]})
            ok(f"6칸 완성 후 ① 다음 단계 도전 대상 = {ns6_p['id']} ({ns6_kind})",
               page.get_attribute("#btn-next-step", "data-next-id") == ns6_p["id"],
               f"{page.get_attribute('#btn-next-step', 'data-next-id')} vs {ns6_p['id']}")
            ok(f"6칸 해법 후 6 / 6 · 근거 6개",
               text(page, "#match-count") == "6 / 6" and count(page, ".evidence__item") == 6)

            # ------------------------------------------- 전체 판 왕복
            page.goto(base + "/#cf-4-01", wait_until="load")
            wait_ready(page)
            all_ok = True
            fail_detail = ""
            for idx, p in enumerate(puzzles):
                n = p["size"]
                init_text = f"{p['initial']['matching']} / {n}"
                if idx > 0:
                    page.evaluate("(id) => { location.hash = '#' + id; }", p["id"])
                wait_puzzle(page, p["id"], init_text)
                cg, ogc = expected_gap_counts(p)
                st = text(page, "#status")
                exp_sub = expected_center_sub(p)
                sub_ok = (text(page, ".center__sub") == exp_sub) if exp_sub else (count(page, ".center__sub") == 0)
                conf_badge_texts = page.eval_on_selector_all(".badge--conflict .badge__text", "els => els.map(e => e.textContent.trim())")
                cond = (count(page, "#board .node") == n and text(page, ".center__label") == expected_center(p) and sub_ok and
                        count(page, ".badge--conflict") == cg and count(page, ".badge--ok") == ogc and
                        all(t and t != "겹친 질문" for t in conf_badge_texts) and
                        not any(s in st for s in slugs_all) and len(st) > 0)
                if not cond:
                    all_ok = False
                    fail_detail = f"{p['id']} 초기 상태 불일치 nodes={count(page, '#board .node')} label={text(page, '.center__label')} sub={text(page, '.center__sub') if count(page, '.center__sub') else ''} badges={count(page, '.badge--conflict')}/{cg},{count(page, '.badge--ok')}/{ogc}"
                    break
                sol = p["solution"]
                for k, (i, j) in enumerate(sol):
                    click_swap(page, i, j)
                    if k < len(sol) - 1:
                        if page.is_visible("#evidence") or text(page, "#match-count") == f"{n} / {n}":
                            all_ok = False
                            fail_detail = f"{p['id']} 해법 {k + 1}단계에서 이미 완성"
                            break
                    else:
                        page.wait_for_selector("#evidence:not([hidden])")
                if not all_ok:
                    break
                if not (text(page, "#match-count") == f"{n} / {n}" and count(page, ".evidence__item") == n and
                        text(page, "#moves") == str(p["minSwaps"]) and
                        count(page, ".next-actions > *") == 4 and page.is_visible("#btn-next-step") and
                        page.is_visible("#btn-shared-q") and page.is_visible("#link-q-rank") and page.is_visible("#btn-copy")):
                    all_ok = False
                    fail_detail = (f"{p['id']} 해법 후 불일치 match={text(page, '#match-count')} ev={count(page, '.evidence__item')} "
                                   f"moves={text(page, '#moves')} actions={count(page, '.next-actions > *')}")
                    break
            ok(f"{len(puzzles)}판 전체: 초기 상태 → solution 순서 적용 → 마지막에만 완성 · 근거 N개 · 이동 == minSwaps · 완성 패널 행동 4개",
               all_ok, fail_detail or f"{len(puzzles)}판 통과")
            page.evaluate("localStorage.removeItem('close-the-loop-progress-v1')")

            # ------------------------------------------- 데이터 인사이트(화면) + 클릭으로 판 열기
            page.goto(base + "/", wait_until="load")
            wait_ready(page)
            page.eval_on_selector("#insights", "e => e.scrollIntoView()")
            page.wait_for_timeout(120)
            ok("홈 화면 '데이터에서 찾은 사실' 섹션: 요약 5줄 · 경합 질문 TOP 5 · 허브 브랜드 TOP 5 · 밀도 표 8행 · 원문 링크",
               text(page, "#insights h2") == "데이터에서 찾은 사실" and
               count(page, ".insights__summary li") == len(insights["summary"]) and
               count(page, "#insight-conflict .insight-item") == 5 and count(page, "#insight-brands .insight-item") == 5 and
               count(page, "#insight-density tbody tr") == 8 and count(page, "#insight-density tr.is-dropped") == 2 and
               count(page, "#insight-density .density-bar span") == 8,
               f"summary={count(page, '.insights__summary li')} rows={count(page, '#insight-density tbody tr')}")
            ok("인사이트 카드가 실제 클릭 가능한 GenRank.com 원문 URL 표시 (질문 /ko-kr/q/ · 카테고리 /ko-kr/c/ · 브랜드 /ko-kr/e/)",
               count(page, "#insight-conflict .insight-item__url a") == 5 and
               all(h.startswith("https://www.genrank.com/ko-kr/q/") for h in page.eval_on_selector_all("#insight-conflict .insight-item__url a", "as => as.map(a => a.href)")) and
               count(page, "#insight-brands .insight-item__url a") == 5 and
               all(h.startswith("https://www.genrank.com/ko-kr/e/") for h in page.eval_on_selector_all("#insight-brands .insight-item__url a", "as => as.map(a => a.href)")) and
               count(page, ".source-links__list a") >= 18)
            # 인사이트 섹션이 화면에 보이도록 스크롤한 위치에서 캡처 (snap() 은 맨 위로 되돌리므로 직접 저장)
            page.eval_on_selector("#insights", "e => e.scrollIntoView()")
            page.wait_for_timeout(120)
            page.screenshot(path=str(DOCS_SHOTS / "desktop_insights.png"))
            ok("스크린샷 docs/screenshots/desktop_insights.png", (DOCS_SHOTS / "desktop_insights.png").exists() and
               (DOCS_SHOTS / "desktop_insights.png").stat().st_size != (DOCS_SHOTS / "desktop_initial.png").stat().st_size)
            page.eval_on_selector("#insights", "e => e.scrollIntoView()")
            page.wait_for_timeout(100)
            first_go = page.eval_on_selector("#insight-conflict [data-open-puzzle]", "e => e.getAttribute('data-open-puzzle')")
            page.click("#insight-conflict [data-open-puzzle]")
            page.wait_for_function("(id) => location.hash === '#' + id", arg=first_go)
            wait_puzzle(page, first_go, f"{by_id[first_go]['initial']['matching']} / {by_id[first_go]['size']}")
            ok(f"인사이트의 '이 질문이 얽힌 판 열기' 클릭 → {first_go} 판이 바로 열림 (새로고침 없이)",
               page.evaluate("location.hash") == "#" + first_go,
               f"{first_go}")
            ctx.close()

            # -------------------------------- 합성 데이터: 연결 불가 틈 → '연결 부족'
            syn = json.loads(json.dumps(data))
            sp = syn["puzzles"][0]
            sp["edges"] = [e for e in sp["edges"] if {e["a"], e["b"]} != {2, 3}]
            sctx = browser.new_context(viewport={"width": 1280, "height": 800})
            spage = sctx.new_page()
            wire(spage, "synthetic")
            spage.route("**/data/puzzles.json", lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(syn, ensure_ascii=False)))
            spage.goto(base + "/#cf-4-01", wait_until="load")
            wait_ready(spage)
            sst = text(spage, "#status")
            ok("합성: 연결 불가 틈 → 중앙 '연결 부족' · 흐린 점선 · 안내 문장",
               text(spage, ".center__label") == "연결 부족" and count(spage, ".center__sub") == 0 and count(spage, ".badge--none") == 1 and count(spage, ".edge--none") == 1 and
               "함께 나온 답변이 이번 주에는 없어요" in sst, sst[:140])
            sctx.close()

            # -------------------------------- 데이터 로드 실패 → 안내 + '다시 시도'
            fctx = browser.new_context(viewport={"width": 1280, "height": 800})
            fpage = fctx.new_page()
            f_console, f_errors = [], []
            fpage.on("console", lambda m: f_console.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
            fpage.on("pageerror", lambda e: f_errors.append(str(e)))
            flag = {"fail": True}

            def route_puzzles(route):
                if flag["fail"]:
                    route.fulfill(status=500, content_type="application/json",
                                  body=json.dumps({"error": "mock failure", "code": "INTERNAL_ERROR"}))
                else:
                    route.continue_()

            fpage.route("**/data/puzzles.json", route_puzzles)
            fpage.goto(base + "/", wait_until="load")
            fpage.wait_for_selector("#load-error:not([hidden])")
            ok("데이터 로드 실패: 친절한 오류 안내 + '다시 시도' 버튼",
               fpage.is_visible("#load-error") and "퍼즐 데이터를 불러오지 못했어요" in text(fpage, "#load-error") and
               fpage.is_visible("#btn-retry") and text(fpage, "#btn-retry") == "다시 시도" and
               count(fpage, "#board .node") == 0,
               text(fpage, "#load-error")[:100])
            flag["fail"] = False
            fpage.click("#btn-retry")
            wait_ready(fpage)
            ok("'다시 시도' 클릭 → 데이터 재요청 성공 · 보드 복구 · 오류 안내 숨김",
               fpage.is_hidden("#load-error") and count(fpage, "#board .node") == daily_p["size"] and
               text(fpage, "#match-count") == f"{daily_p['initial']['matching']} / {daily_p['size']}" and
               len(f_errors) == 0,
               f"nodes={count(fpage, '#board .node')} pageerrors={len(f_errors)}")
            fctx.close()

            # -------------------------------- SSG 개별 페이지 실제 렌더
            ssg_p = next((p for p in featureds if p["size"] == 6 and p["minSwaps"] == 3), featureds[0])
            sctx2 = browser.new_context(viewport={"width": 1280, "height": 800})
            sp2 = sctx2.new_page()
            wire(sp2, "ssg")
            sp2.goto(base + f"/play/{ssg_p['id']}/", wait_until="load")
            wait_ready(sp2)
            ok(f"SSG 페이지 /play/{ssg_p['id']}/ 실제 렌더: 해당 판으로 시작",
               sp2.eval_on_selector("#puzzle-list .pz.is-current", "el => el.getAttribute('data-id')") == ssg_p["id"] and
               text(sp2, "#match-count") == f"{ssg_p['initial']['matching']} / {ssg_p['size']}" and count(sp2, "#board .node") == ssg_p["size"] and
               text(sp2, ".center__label") == expected_center(ssg_p) and text(sp2, ".center__sub") == expected_center_sub(ssg_p))
            ok("SSG 페이지 title·canonical·og:image·JSON-LD",
               "딱 한 바퀴" in sp2.title() and f"{ssg_p['tier']} {ssg_p['size']}칸" in sp2.title() and
               sp2.eval_on_selector('link[rel="canonical"]', "el => el.getAttribute('href')").endswith(f"/play/{ssg_p['id']}/") and
               sp2.eval_on_selector('meta[property="og:image"]', "el => el.getAttribute('content')").endswith(f"og/{ssg_p['id']}.png") and
               sp2.eval_on_selector_all('script[type="application/ld+json"]', "els => els.length") == 1, sp2.title())
            art = sp2.inner_text(".ssg-article")
            ok("SSG 페이지 h1 · 정적 안내 · 경합 질문 원문 URL 직접 표시 · 출처 링크",
               f"{ssg_p['tier']} {ssg_p['size']}칸" in text(sp2, "h1") and "GenRank.com" in art and
               f"https://www.genrank.com/ko-kr/q/{primary_conflict_slug(ssg_p)}" in art and
               ssg_p["categoryUrl"] in art and
               sp2.eval_on_selector(".ssg-article a[href='https://www.genrank.com']", "a => a.href") == "https://www.genrank.com/")
            snap(sp2, "ssg_play.png")
            ok("SSG 페이지 조작(힌트 반복)로 완성까지 동작", *solve_by_hints(sp2, ssg_p, expect_moves=ssg_p["minSwaps"]))
            ok("SSG 페이지 완성 패널의 결과 복사도 /play/{id}/ 절대 URL 포함",
               sp2.get_attribute("#btn-copy", "id") == "btn-copy" and sp2.is_visible("#link-q-rank") and
               sp2.eval_on_selector("#btn-copy .action-btn__sub", "el => el.textContent.trim()") == f"/play/{ssg_p['id']}/ 주소 포함")
            sctx2.close()

            # --------------------------------------------------- mobile (390×844)
            mctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1, is_mobile=True, has_touch=True)
            mpage = mctx.new_page()
            wire(mpage, "mobile")
            mpage.goto(base + "/", wait_until="load")
            wait_ready(mpage)
            ok(f"모바일: 오늘의 판 {daily_id} · {daily_p['initial']['matching']} / {daily_p['size']}",
               mpage.evaluate("location.hash") == "#" + daily_id and
               text(mpage, "#match-count") == f"{daily_p['initial']['matching']} / {daily_p['size']}")
            mpurpose = mpage.eval_on_selector(".purpose", "el => { const r = el.getBoundingClientRect(); return {top: r.top, bottom: r.bottom}; }")
            ok("모바일 첫 화면: 용도 1줄·오늘의 판이 스크롤 없이 보임 (390×844)",
               mpurpose["bottom"] > 0 and mpurpose["bottom"] <= 844 and
               mpage.eval_on_selector("#daily-strip", "el => el.getBoundingClientRect().bottom") <= 844 and
               mpage.is_visible("#daily-strip"),
               f"purpose bottom={round(mpurpose['bottom'])}")
            overflow = mpage.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            ok("모바일 390px: 가로 넘침 없음", overflow <= 0, f"overflow={overflow}")
            box = mpage.eval_on_selector("#board", "el => { const r = el.getBoundingClientRect(); return {x:r.x, w:r.width, h:r.height}; }")
            ok("모바일: 보드가 390px 안에 들어옴", box["x"] >= -1 and box["x"] + box["w"] <= 391 and abs(box["w"] - box["h"]) < 2, box)
            chip_overflow = mpage.evaluate("(() => { const el = document.querySelector('#cat-filter'); return el ? el.scrollWidth - el.clientWidth : 0; })()")
            ok("모바일: 카테고리 필터 가로 넘침 없음", chip_overflow <= 1, f"chip_overflow={chip_overflow}")
            ok("모바일: 조작 안내 1줄 보임", mpage.is_visible("#howto") and text(mpage, "#howto") == "바꿀 이름 2개를 차례로 누르세요.")
            touch_sizes = mpage.evaluate("""() => {
                const out = {};
                const sels = {'조작 버튼': '.tools .btn', '난이도 탭': '.tab', '카테고리 칩': '.cat-chip', '판 목록': '.pz'};
                for (const [label, sel] of Object.entries(sels)) {
                    const els = [...document.querySelectorAll(sel)].filter(e => e.offsetParent !== null);
                    out[label] = els.length ? Math.min(...els.map(e => Math.round(e.getBoundingClientRect().height))) : null;
                }
                return out;
            }""")
            ok("모바일 터치 영역: 버튼 ≥40px · 탭 ≥48px · 칩 ≥36px · 판 목록 ≥48px",
               touch_sizes.get("조작 버튼") is not None and touch_sizes["조작 버튼"] >= 40 and
               touch_sizes.get("난이도 탭") is not None and touch_sizes["난이도 탭"] >= 48 and
               touch_sizes.get("카테고리 칩") is not None and touch_sizes["카테고리 칩"] >= 36 and
               touch_sizes.get("판 목록") is not None and touch_sizes["판 목록"] >= 48, touch_sizes)
            snap(mpage, "mobile_initial.png", docs=True)
            ok("스크린샷 docs/screenshots/mobile_initial.png", (DOCS_SHOTS / "mobile_initial.png").exists())
            mpage.screenshot(path=str(QA / "mobile_full.png"), full_page=True)
            ok("스크린샷 qa/mobile_full.png", (QA / "mobile_full.png").exists())

            ok(f"모바일 터치(힌트 반복)로 {daily_p['minSwaps']}회 교환 완성",
               *solve_by_hints(mpage, daily_p, expect_moves=daily_p["minSwaps"], touch=True))
            mpage.wait_for_selector("#evidence:not([hidden])")
            mpage.wait_for_timeout(250)
            moverflow = mpage.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            ok("모바일 완성 화면: 가로 넘침 없음 · 근거·행동 버튼 표시",
               moverflow <= 0 and count(mpage, ".evidence__item") == daily_p["size"] and
               mpage.is_visible("#btn-next-step") and mpage.is_visible("#btn-shared-q") and mpage.is_visible("#link-q-rank") and
               mpage.is_visible("#btn-copy"),
               f"overflow={moverflow}")
            m_actions = mpage.evaluate("""() => {
                const els = [...document.querySelectorAll('.action-btn')].filter(e => e.offsetParent !== null);
                const summ = [...document.querySelectorAll('.evidence__more summary')].filter(e => e.offsetParent !== null);
                return {actionsMin: Math.min(...els.map(e => Math.round(e.getBoundingClientRect().height))),
                        summaryMin: Math.min(...summ.map(e => Math.round(e.getBoundingClientRect().height)))};
            }""")
            ok("모바일 완성 패널 터치 영역: 행동 버튼 ≥48px · 상세 펼침 ≥40px",
               m_actions["actionsMin"] >= 48 and m_actions["summaryMin"] >= 40, m_actions)
            mpage.screenshot(path=str(QA / "mobile_solved_board.png"))
            mpage.eval_on_selector("#evidence", "e => e.scrollIntoView()")
            mpage.wait_for_timeout(150)
            mpage.screenshot(path=str(DOCS_SHOTS / "mobile_solved.png"))
            ok("스크린샷 docs/screenshots/mobile_solved.png", (DOCS_SHOTS / "mobile_solved.png").exists())

            # 모바일 인사이트 화면 + 가로 넘침 0
            mpage.eval_on_selector("#insights", "e => e.scrollIntoView()")
            mpage.wait_for_timeout(150)
            ioverflow = mpage.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            ok("모바일 인사이트 화면: 가로 넘침 없음 · '데이터에서 찾은 사실' 표시",
               ioverflow <= 0 and text(mpage, "#insights h2") == "데이터에서 찾은 사실" and
               count(mpage, ".insight-item") == 10, f"overflow={ioverflow}")
            mpage.eval_on_selector("#insights", "e => e.scrollIntoView()")
            mpage.wait_for_timeout(100)
            mpage.screenshot(path=str(DOCS_SHOTS / "mobile_insights.png"))
            ok("스크린샷 docs/screenshots/mobile_insights.png", (DOCS_SHOTS / "mobile_insights.png").exists())
            mpage.eval_on_selector("#insight-density", "e => e.scrollIntoView()")
            mpage.wait_for_timeout(120)
            snap(mpage, "mobile_density.png")
            ok("스크린샷 qa/mobile_density.png · 밀도 표 가로 넘침 0 (표 안에서만 스크롤)",
               (QA / "mobile_density.png").exists() and mpage.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 0)

            # 모바일 인사이트 링크 탭 → 판 열기
            mpage.eval_on_selector("#insight-conflict", "e => e.scrollIntoView()")
            mgo = mpage.eval_on_selector("#insight-conflict [data-open-puzzle]", "e => e.getAttribute('data-open-puzzle')")
            mpage.tap("#insight-conflict [data-open-puzzle]")
            mpage.wait_for_function("(id) => location.hash === '#' + id", arg=mgo)
            wait_puzzle(mpage, mgo, f"{by_id[mgo]['initial']['matching']} / {by_id[mgo]['size']}")
            ok(f"모바일: 인사이트 판 열기 탭 → {mgo} 판으로 이동", mpage.evaluate("location.hash") == "#" + mgo)

            # 모바일 빈 필터 + 초기화 버튼 터치 영역
            mpage.tap('#tabs [data-size="5"]')
            mpage.wait_for_timeout(120)
            mpage.tap('#cat-filter .cat-chip[data-cat="products-beauty"]')
            mpage.wait_for_timeout(120)
            h_reset = mpage.eval_on_selector("#btn-clear-filter", "e => Math.round(e.getBoundingClientRect().height)")
            ok("모바일 빈 필터: 안내 + 초기화 버튼(터치 영역 ≥40px) → 탭 후 전체 목록 복원",
               mpage.is_visible("#empty-filter") and h_reset >= 40 and
               mpage.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 0)
            mpage.tap("#btn-clear-filter")
            mpage.wait_for_timeout(120)
            ok("모바일 빈 필터 초기화 후 5칸 목록 복원",
               count(mpage, "#puzzle-list .pz") == next(t for t in tiers if t["size"] == 5)["count"], count(mpage, "#puzzle-list .pz"))
            mctx.close()
            browser.close()

        ok("콘솔 에러 0건", len(console_errors) == 0, "; ".join(console_errors[:5]))
        ok("페이지 예외 0건", len(page_errors) == 0, "; ".join(page_errors[:5]))
        ok("실패한 요청 0건", len(failed_requests) == 0, "; ".join(failed_requests[:5]))
    except Exception as e:
        traceback.print_exc()
        checks.append({"name": "예외 없이 완료", "pass": False, "detail": f"{type(e).__name__}: {e}"})
    finally:
        srv.shutdown()
        srv.server_close()

    passed = sum(1 for c in checks if c["pass"])
    report.update({
        "url": base,
        "week": week,
        "today_kst": today_key,
        "dailyPuzzle": daily_id,
        "puzzles": len(puzzles),
        "featured": len(featureds),
        "minSwaps": meta["counts"].get("byMinSwaps"),
        "insights": {
            "topConflictQuestion": insights["topConflictQuestions"][0],
            "topHubBrand": insights["topHubBrands"][0],
            "categoryDensity": [{k: r[k] for k in ("key", "shortName", "status", "puzzles", "allowedTotal", "subsetsTotal", "densityPct")}
                                for r in insights["categoryDensity"]["rows"]],
        },
        "passed": passed,
        "total": len(checks),
        "all_passed": passed == len(checks),
        "console_errors": console_errors,
        "page_errors": page_errors,
        "failed_requests": failed_requests,
        "checks": checks,
        "screenshots_committed": sorted(p.name for p in DOCS_SHOTS.glob("*.png")),
        "screenshots_local": sorted(p.name for p in QA.glob("*.png")),
    })
    (QA / "qa_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n=== QA {passed}/{len(checks)} 통과 · console errors {len(console_errors)} · page errors {len(page_errors)} ===")
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
