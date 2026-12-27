#!/usr/bin/env python3
"""〈딱 한 바퀴〉 v3 브라우저·데이터·보안 검증 + 스크린샷.

검증 항목:
  [데이터] minSwaps 규칙(입문 1 · 중급/상급 2~3) · solution 경로 · BFS 최소성 · 노이즈 규칙
  [보안]   public/ · qa/ · .github/workflows 에 키·인증 헤더·원문 답변 필드 없음 (누출 검사)
  [SSG]    play/{id}/index.html (title·description·canonical·OG·Twitter·JSON-LD) · og PNG 1200×630 · sitemap · robots
  [브라우저]
    - 새 카피: 헤드라인 · 조작 1줄 안내 · 중앙 'N곳 경합' + 'N장 부족' 문구 · 틈 배지 'N장 공유' · 원시 슬러그 숨김(기본 화면) · details 안에만 슬러그
    - 힌트(다단계 BFS) → 힌트가 가리키는 두 이름을 반복 교환 → 최소 minSwaps 로 완성
    - 결과 복사 버튼(포맷 3줄 · '복사됨' 1.5초) · 되돌리기 · 키보드 · 다음 판
    - 전체 판 왕복: 초기 상태(매칭·겹침 배지·중앙 문구) → solution 을 순서대로 적용 → 마지막에만 완성
    - 합성 데이터: 연결 불가 틈 → '연결 부족' 문구
    - SSG 개별 페이지 실제 렌더
    - 모바일 390px 가로 넘침 0
  [에러] 콘솔 에러 0 · 페이지 예외 0 · 실패 요청 0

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
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent.parent
PUBLIC = BASE / "public"
QA = BASE / "qa"
SCRIPTS = BASE / "scripts"
DEFAULT_CHROMIUM = "/workspace/.browser-tools/hs/headless-shell/headless_shell"
DEFAULT_LIBS = "/workspace/.browser-tools/libs"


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


def security_scan():
    """public/ · qa/ · .github/workflows 에 키·인증 헤더·원문 원문 필드가 없는지."""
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
    targets += [BASE / "README.md"] if (BASE / "README.md").exists() and False else []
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


def main():
    QA.mkdir(parents=True, exist_ok=True)
    data = json.loads((PUBLIC / "data" / "puzzles.json").read_text(encoding="utf-8"))
    puzzles = data["puzzles"]
    by_id = {p["id"]: p for p in puzzles}
    meta = data["meta"]
    tiers = meta["tiers"]
    cats = meta["categories"]
    week = meta["weekStart"]
    featureds = [p for p in puzzles if p.get("featured")]
    bp = load_build_module()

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
    ok("난이도 규칙: 입문 4칸 전부 minSwaps == 1", all(p["minSwaps"] == 1 for p in s4) and len(s4) > 0,
       f"{len(s4)}판")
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

    # ------------------------------------------------------ SSG 산출물
    titles = []
    ssg_problems = []
    og_problems = []
    for p in featureds:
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
            ('<meta property="og:image" content="', "og:image"),
            ('<meta name="twitter:card" content="summary_large_image">', "twitter:card"),
            ('<meta name="twitter:image" content="', "twitter:image"),
            ('<script type="application/ld+json">', "JSON-LD"),
        ]:
            if needle not in h:
                ssg_problems.append(f"{p['id']} {label} 없음")
        if f'og/{p["id"]}.png' not in h:
            ssg_problems.append(f"{p['id']} og:image 경로")
        if f"play/{p['id']}/" not in h:
            ssg_problems.append(f"{p['id']} canonical 경로")
        jm = re.search(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)
        if jm:
            try:
                jd = json.loads(jm.group(1).replace("<\\/", "</"))
                types = [n.get("@type") for n in jd.get("@graph", [])]
                if "Quiz" not in types or "WebPage" not in types or "BreadcrumbList" not in types:
                    ssg_problems.append(f"{p['id']} JSON-LD 타입 {types}")
            except Exception as e:
                ssg_problems.append(f"{p['id']} JSON-LD 파싱 실패 {e}")
        ogp = PUBLIC / "og" / f"{p['id']}.png"
        if not ogp.exists():
            og_problems.append(f"{p['id']} og 이미지 없음")
        else:
            try:
                from PIL import Image
                with Image.open(ogp) as im:
                    if im.size != (1200, 630):
                        og_problems.append(f"{p['id']} og 크기 {im.size}")
            except Exception as e:
                og_problems.append(f"{p['id']} og 열기 실패 {e}")
    ok(f"SSG: 대표 {len(featureds)}판 개별 페이지(고유 title·description·canonical·OG·Twitter·JSON-LD)",
       not ssg_problems and len(set(titles)) == len(featureds),
       "; ".join(ssg_problems[:5]) or f"고유 title {len(set(titles))}/{len(featureds)}")
    ok("SSG: og/default.png + 대표 판별 og PNG 1200×630",
       (PUBLIC / "og" / "default.png").exists() and not og_problems,
       "; ".join(og_problems[:5]) or f"{len(featureds) + 1}개")
    sm = (PUBLIC / "sitemap.xml").read_text(encoding="utf-8") if (PUBLIC / "sitemap.xml").exists() else ""
    ok("SSG: sitemap.xml 에 메인 + 대표 판 전부 포함",
       all(f"/play/{p['id']}/" in sm for p in featureds) and "<urlset" in sm,
       f"{sm.count('<url>')}개 URL")
    rb = (PUBLIC / "robots.txt").read_text(encoding="utf-8") if (PUBLIC / "robots.txt").exists() else ""
    ok("robots.txt: Allow: / · noindex 없음 · Sitemap 표기",
       "Allow: /" in rb and "noindex" not in rb.lower() and "Sitemap:" in rb, rb.replace("\n", " | ")[:120])
    idx_html = (PUBLIC / "index.html").read_text(encoding="utf-8")
    ok("index.html: 새 헤드라인 · 옛 헤드라인 없음 · noindex 없음",
       "다 이어졌는데, 한 장이 겹쳤어요." in idx_html and "한 칸이 비었어요" not in idx_html and
       "noindex" not in idx_html.lower())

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

            def snap(page, name):
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(60)
                page.screenshot(path=str(QA / name))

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

            def solve_by_hints(page, p, expect_moves=None):
                """힌트(1단계 노드 1개 → 2단계 교환 쌍 2개)를 따라가며 최소 횟수로 완성."""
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

            p0 = puzzles[0]
            n0 = p0["size"]
            ok("헤드라인: '다 이어졌는데, 한 장이 겹쳤어요.'", text(page, "h1") == "다 이어졌는데, 한 장이 겹쳤어요.", text(page, "h1"))
            ok("조작 안내 1줄: '바꿀 이름 2개를 차례로 누르세요.' (보드 근처)",
               page.is_visible("#howto") and text(page, "#howto") == "바꿀 이름 2개를 차례로 누르세요.",
               text(page, "#howto") if page.is_visible("#howto") else "안 보임")
            ok(f"기본 판은 {p0['id']}", page.evaluate("location.hash") == "#" + p0["id"], page.evaluate("location.hash"))
            ok(f"초기 매칭 {p0['initial']['matching']} / {n0}",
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
            ok("초기 충돌 안내에 원시 슬러그 없음 · 질문 제목과 '같이 쓰고 있어요' 표시",
               not any(s in status0 for s in slugs_all) and "같이 쓰고 있어요" in status0 and count(page, "#status code") == 0,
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
            expect_chips = 1 + len([k for k in cats if any(p["key"] == k and p["size"] == 4 for p in puzzles)])
            ok("카테고리 필터 칩(전체 + 4칸 내 카테고리)", n_chips == expect_chips, f"{n_chips} vs {expect_chips}")
            ok("판 목록 메타에 '최소 N수' 표시", "최소 1수" in text(page, "#puzzle-list .pz.is-current"), text(page, "#puzzle-list .pz.is-current")[:60])
            snap(page, "desktop_initial.png")
            ok("스크린샷 desktop_initial.png", (QA / "desktop_initial.png").exists())

            # 카테고리 필터 동작
            new_cat_p = next((p for p in featureds if p["key"] not in ("content-film", "software") and p["size"] >= 5), None) \
                or next((p for p in featureds if p["key"] not in ("content-film", "software")), featureds[0])
            new_cat_key = new_cat_p["key"]
            new_cat_short = cats[new_cat_key]["shortName"]
            cat4_count = len([p for p in puzzles if p["key"] == new_cat_key and p["size"] == 4])
            if cat4_count:
                page.click(f'#cat-filter .cat-chip[data-cat="{new_cat_key}"]')
                listed = page.eval_on_selector_all("#puzzle-list .pz", "els => els.map(e => e.getAttribute('data-id'))")
                ok(f"카테고리 필터 '{new_cat_short}' → 그 카테고리 판만",
                   len(listed) == cat4_count and all(i.startswith(cats[new_cat_key]["code"] + "-") for i in listed), f"{len(listed)}판")
                page.click('#cat-filter .cat-chip[data-cat="all"]')
                ok("카테고리 필터 '전체' → 원래 판 수", count(page, "#puzzle-list .pz") == t4["count"])
            else:
                ok(f"카테고리 필터 '{new_cat_short}' 4칸 판", True, "4칸 판 없음 — 생략")

            # 힌트 → 힌트가 가리키는 두 이름 반복 교환 → 완성 (기본 판)
            ok(f"기본 판({p0['id']}) 힌트를 따라 {p0['minSwaps']}회 교환으로 완성",
               *solve_by_hints(page, p0, expect_moves=p0["minSwaps"]))
            page.wait_for_selector("#evidence:not([hidden])")
            ok(f"완성: 도장 · 배너 · 매칭 {n0} / {n0}",
               count(page, ".stamp") == 1 and page.is_visible("#evidence .banner") and "원이 닫혔어요" in text(page, "#evidence .banner")
               and text(page, "#match-count") == f"{n0} / {n0}" and text(page, "#banner-text").find("질문") != -1)
            ok(f"근거 패널 {n0}항목 · 질문 원문 링크 {n0}개 (/ko-kr/q/)",
               count(page, ".evidence__item") == n0 and count(page, ".evidence__q a") == n0 and
               all(h.startswith("https://www.genrank.com/ko-kr/q/") for h in page.eval_on_selector_all(".evidence__q a", "as => as.map(a => a.href)")))
            ok(f"근거 패널 브랜드 원문 링크 {n0 * 2}개 (/ko-kr/e/)",
               count(page, ".evidence__gap a") == n0 * 2 and
               all(h.startswith("https://www.genrank.com/ko-kr/e/") for h in page.eval_on_selector_all(".evidence__gap a", "as => as.map(a => a.href)")))
            ev_text = page.inner_text("#evidence")
            slug_hidden = not any(s in ev_text for s in slugs_all)
            slug_codes = count(page, ".evidence__slug code")
            vis_codes = count(page, ".evidence__slug code:visible")
            ok("완성 근거 기본 화면에 원시 슬러그 없음 (details 닫힘)",
               slug_hidden and slug_codes == n0 * 3 and vis_codes == 0 and count(page, ".evidence__more summary") == n0,
               f"codes={slug_codes} visible={vis_codes} summary={count(page, '.evidence__more summary')}")
            ok("details 요약 문구 '원문 키·상세 보기'", count(page, ".evidence__more summary") == n0 and text(page, ".evidence__more summary") == "원문 키·상세 보기")
            page.click(".evidence__more summary")
            ok("details 를 열면 질문 슬러그가 보임",
               page.is_visible(".evidence__slug code") and text(page, ".evidence__slug code") in slugs_all,
               text(page, ".evidence__slug code") if page.is_visible(".evidence__slug code") else "안 보임")
            page.click(".evidence__more summary")
            ok("완성 맥락 1줄: '실제 AI가 한 답변에 함께 언급한 조합이에요.'",
               "실제 AI가 한 답변에 함께 언급한 조합이에요." in ev_text)
            ok(f"근거 패널에 측정 주 {week} · 출처 GenRank.com · 카테고리 링크",
               week in text(page, "#evidence") and "GenRank.com" in text(page, "#evidence") and
               any(h.startswith("https://www.genrank.com/ko-kr/c/") for h in page.eval_on_selector_all("#evidence a", "as => as.map(a => a.href)")))
            ok("완성 배너 옆 '결과 복사' · '다음 판' 버튼",
               page.is_visible("#btn-copy") and page.is_visible("#btn-next") and text(page, "#btn-copy") == "결과 복사" and
               page.eval_on_selector(".evidence__actions", "el => [!!el.querySelector('#btn-copy'), !!el.querySelector('#btn-next')].every(Boolean)"))
            page.wait_for_timeout(400)
            snap(page, "desktop_solved.png")
            ok("스크린샷 desktop_solved.png", (QA / "desktop_solved.png").exists())

            # 결과 복사
            page.click("#btn-copy")
            copied_label = False
            try:
                page.wait_for_function("document.querySelector('#btn-copy').textContent.trim() === '복사됨'", timeout=1200)
                copied_label = True
            except Exception:
                copied_label = False
            ok("결과 복사: 버튼이 '복사됨' 으로 바뀜", copied_label,
               text(page, "#btn-copy") if page.is_visible("#btn-copy") else "버튼 없음")
            clip = ""
            try:
                clip = page.evaluate("navigator.clipboard.readText()")
            except Exception as e:
                clip = f"ERR {e}"
            expect_line1 = f"딱 한 바퀴 · {p0['tier']} {p0['size']}칸({cats[p0['key']]['shortName']}) · {p0['minSwaps']}회 완성"
            expect_line2 = f"측정 주 {week} · 출처: GenRank.com"
            lines = clip.splitlines() if isinstance(clip, str) else []
            ok("결과 복사 클립보드 3줄 포맷(제목 · 측정 주/출처 · 현재 URL)",
               len(lines) == 3 and lines[0] == expect_line1 and lines[1] == expect_line2 and lines[2].startswith(base + "/"),
               clip.replace("\n", " | ")[:220])
            page.wait_for_timeout(1800)
            ok("'복사됨' 1.5초 뒤 '결과 복사' 로 복원", text(page, "#btn-copy") == "결과 복사", text(page, "#btn-copy"))

            # 되돌리기 → 다시 교환
            page.click("#btn-undo")
            ok(f"되돌리기 → {p0['initial']['matching']} / {n0} · 근거 숨김",
               text(page, "#match-count") == f"{p0['initial']['matching']} / {n0}" and not page.is_visible("#evidence"))
            sw0 = p0["solution"][0]
            click_swap(page, sw0[0], sw0[1])
            page.wait_for_selector("#evidence:not([hidden])")
            ok("다시 교환 → 완성 · 이동 1", text(page, "#match-count") == f"{n0} / {n0}" and text(page, "#moves") == "1")

            page.click("#btn-next")
            ok(f"다음 판 → {puzzles[1]['id']}",
               page.evaluate("location.hash") == "#" + puzzles[1]["id"] and
               text(page, "#match-count") == f"{puzzles[1]['initial']['matching']} / {puzzles[1]['size']}", page.evaluate("location.hash"))

            # 초기화 · 키보드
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
            ok("초기화 → 이동 0 · 초기 매칭",
               text(page, "#moves") == "0" and text(page, "#match-count") == f"{p0['initial']['matching']} / {n0}")

            # 6칸 상급 대표 (3수 우선)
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
               f"edges={count(page, '.edge--conflict')} badges={conf_badge_texts} label={text(page, '.center__label')} sub={text(page, '.center__sub') if count(page, '.center__sub') else ''}")
            cg6, ogc6 = expected_gap_counts(p6)
            ok("6칸 판: 겹침 배지·유효 배지 데이터 일치",
               count(page, ".badge--conflict") == cg6 and count(page, ".badge--ok") == ogc6,
               f"conflict={count(page, '.badge--conflict')}/{cg6} ok={count(page, '.badge--ok')}/{ogc6}")
            no_halo = page.eval_on_selector(".badge__no", "el => { const cs = getComputedStyle(el); return cs.paintOrder + '|' + cs.strokeWidth + '|' + cs.stroke; }")
            ok("‘틈 N’ 라벨 종이색 테두리(paint-order stroke) 유지", no_halo.startswith("stroke") and "6px" in no_halo, no_halo)
            snap(page, "desktop_6node.png")
            ok("스크린샷 desktop_6node.png", (QA / "desktop_6node.png").exists())
            ok(f"6칸 상급({p6['minSwaps']}수) 힌트 반복으로 최소 {p6['minSwaps']}회 완성",
               *solve_by_hints(page, p6, expect_moves=p6["minSwaps"]))
            ok(f"6칸 해법 후 {n0 + 2} / 6 · 근거 6개",
               text(page, "#match-count") == "6 / 6" and count(page, ".evidence__item") == 6)

            # 새 카테고리 대표판
            page.click(f'#tabs [data-size="{new_cat_p["size"]}"]')
            ok(f"새 카테고리 '{new_cat_short}' 칩 표시", count(page, f'#cat-filter .cat-chip[data-cat="{new_cat_key}"]') == 1)
            page.click(f'#puzzle-list [data-id="{new_cat_p["id"]}"]')
            wait_puzzle(page, new_cat_p["id"], f"{new_cat_p['initial']['matching']} / {new_cat_p['size']}")
            ok(f"새 카테고리 대표판 {new_cat_p['id']} 초기 상태",
               count(page, "#board .node") == new_cat_p["size"] and new_cat_p["categoryName"] in page.inner_text("#info-tier") and
               text(page, ".center__label") == expected_center(new_cat_p),
               page.inner_text("#info-tier"))
            snap(page, "desktop_new_category.png")
            ok("스크린샷 desktop_new_category.png", (QA / "desktop_new_category.png").exists())

            # 5칸 대표
            p5 = next(p for p in featureds if p["size"] == 5)
            page.click('#tabs [data-size="5"]')
            t5 = next(t for t in tiers if t["size"] == 5)
            ok(f"중급 5칸 탭 {t5['count']}판", count(page, "#puzzle-list .pz") == t5["count"])
            page.click(f'#puzzle-list [data-id="{p5["id"]}"]')
            wait_puzzle(page, p5["id"], f"{p5['initial']['matching']} / 5")
            ok("5칸 대표 판: 노드 5개 · 최소 2수 이상",
               count(page, "#board .node") == 5 and p5["minSwaps"] >= 2 and f"최소 {p5['minSwaps']}수" in text(page, "#puzzle-list .pz.is-current"))

            # ------------------------------------------- 전체 판 왕복
            page.goto(base + "/#" + puzzles[0]["id"], wait_until="load")
            wait_ready(page)
            all_ok = True
            fail_detail = ""
            slug_sample = slugs_all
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
                        not any(s in st for s in slug_sample) and len(st) > 0)
                if not cond:
                    all_ok = False
                    fail_detail = f"{p['id']} 초기 상태 불일치 nodes={count(page, '#board .node')} label={text(page, '.center__label')} sub={text(page, '.center__sub') if count(page, '.center__sub') else ''} badges={count(page, '.badge--conflict')}/{cg},{count(page, '.badge--ok')}/{ogc} btext={conf_badge_texts[:2]}"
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
                if not (text(page, "#match-count") == f"{n} / {n}" and count(page, ".evidence__item") == n and text(page, "#moves") == str(p["minSwaps"])):
                    all_ok = False
                    fail_detail = f"{p['id']} 해법 후 불일치 match={text(page, '#match-count')} ev={count(page, '.evidence__item')} moves={text(page, '#moves')}"
                    break
            ok(f"{len(puzzles)}판 전체: 초기 상태(매칭·경합 배지·중앙 'N곳 경합/N장 부족') → solution {len(puzzles)}판 순서 적용 → 마지막에만 완성 · 근거 N개 · 이동 == minSwaps",
               all_ok, fail_detail or f"{len(puzzles)}판 통과")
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
            spage.goto(base + "/#" + p0["id"], wait_until="load")
            wait_ready(spage)
            sst = text(spage, "#status")
            ok("합성: 연결 불가 틈 → 중앙 '연결 부족' · 흐린 점선 · 안내 문장",
               text(spage, ".center__label") == "연결 부족" and count(spage, ".center__sub") == 0 and count(spage, ".badge--none") == 1 and count(spage, ".edge--none") == 1 and
               "함께 나온 답변이 이번 주에는 없어요" in sst, sst[:140])
            sctx.close()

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
            ok("SSG 페이지 h1 · 정적 안내 · 출처 링크",
               f"{ssg_p['tier']} {ssg_p['size']}칸" in text(sp2, "h1") and "GenRank.com" in sp2.inner_text(".ssg-article") and
               sp2.eval_on_selector(".ssg-article a[href='https://www.genrank.com']", "a => a.href") == "https://www.genrank.com/")
            snap(sp2, "ssg_play.png")
            ok("SSG 페이지 조작(힌트 반복)로 완성까지 동작", *solve_by_hints(sp2, ssg_p, expect_moves=ssg_p["minSwaps"]))
            sctx2.close()

            # --------------------------------------------------- mobile
            mctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1, is_mobile=True, has_touch=True)
            mpage = mctx.new_page()
            wire(mpage, "mobile")
            mpage.goto(base + "/", wait_until="load")
            wait_ready(mpage)
            ok(f"모바일: 기본 판 {p0['initial']['matching']} / {n0}", text(mpage, "#match-count") == f"{p0['initial']['matching']} / {n0}")
            overflow = mpage.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            ok("모바일 390px: 가로 넘침 없음", overflow <= 0, f"overflow={overflow}")
            box = mpage.eval_on_selector("#board", "el => { const r = el.getBoundingClientRect(); return {x:r.x, w:r.width, h:r.height}; }")
            ok("모바일: 보드가 390px 안에 들어옴", box["x"] >= -1 and box["x"] + box["w"] <= 391 and abs(box["w"] - box["h"]) < 2, box)
            chip_overflow = mpage.evaluate("(() => { const el = document.querySelector('#cat-filter'); return el ? el.scrollWidth - el.clientWidth : 0; })()")
            ok("모바일: 카테고리 필터 가로 넘침 없음", chip_overflow <= 1, f"chip_overflow={chip_overflow}")
            ok("모바일: 조작 안내 1줄 보임", mpage.is_visible("#howto") and text(mpage, "#howto") == "바꿀 이름 2개를 차례로 누르세요.")
            mpage.screenshot(path=str(QA / "mobile_initial.png"))
            ok("스크린샷 mobile_initial.png", (QA / "mobile_initial.png").exists())
            mpage.screenshot(path=str(QA / "mobile_full.png"), full_page=True)
            swm = p0["solution"][0]
            mpage.tap(f'#board [data-pos="{swm[0]}"]')
            mpage.tap(f'#board [data-pos="{swm[1]}"]')
            mpage.wait_for_selector("#evidence:not([hidden])")
            ok(f"모바일 터치 교환 → {n0} / {n0} · 근거 패널", text(mpage, "#match-count") == f"{n0} / {n0}" and count(mpage, ".evidence__item") == n0)
            moverflow = mpage.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            ok("모바일 완성 화면: 가로 넘침 없음", moverflow <= 0, f"overflow={moverflow}")
            mpage.wait_for_timeout(400)
            mpage.screenshot(path=str(QA / "mobile_solved.png"), full_page=False)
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
        "puzzles": len(puzzles),
        "featured": len(featureds),
        "minSwaps": meta["counts"].get("byMinSwaps"),
        "passed": passed,
        "total": len(checks),
        "all_passed": passed == len(checks),
        "console_errors": console_errors,
        "page_errors": page_errors,
        "failed_requests": failed_requests,
        "checks": checks,
        "screenshots": sorted(p.name for p in QA.glob("*.png")),
    })
    (QA / "qa_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n=== QA {passed}/{len(checks)} 통과 · console errors {len(console_errors)} · page errors {len(page_errors)} ===")
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
