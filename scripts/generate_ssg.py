#!/usr/bin/env python3
"""〈딱 한 바퀴 / Close the Loop〉 SSG 생성기 (v4).

public/data/puzzles.json 을 읽어
  public/data/insights.json    데이터 인사이트(경합 질문·허브 브랜드·카테고리 밀도) — build_insights.py
  public/index.html            JS 없이도 읽히는 홈 정적 본문(용도 1줄 · 데이터 인사이트 · 원문 링크 · 절대 URL 메타)
  public/play/{id}/index.html   전체 판(117) 각각의 개별 URL 페이지
                                (고유 <title>·description·canonical·OG·Twitter Card·JSON-LD·경합 질문/브랜드 원문 링크)
  public/og/default.png         기본 OG 카드 1200×630 (종이색 인쇄 퍼즐 톤)
  public/og/{id}.png            대표 12판 OG 카드 1200×630 (나머지 판은 default.png 사용)
  public/sitemap.xml            메인 + 전체 판
  public/robots.txt             Allow: / (noindex 없음)

경로 규칙:
  --base-url https://user.github.io/repo  → canonical·og:url·og:image·sitemap 이 절대 URL
  지정하지 않으면 DEFAULT_BASE_URL(공개 저장소 Pages 주소)을 쓴다.

단독 실행:
  python3 scripts/generate_ssg.py
  python3 scripts/generate_ssg.py --base-url https://hongyeongchan50-collab.github.io/close-the-loop
build_puzzles.py 가 직접 호출하고, fetch_weekly.py 는 원자적 교체 뒤에 호출한다.
"""
from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import shutil
import sys
import urllib.parse
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_insights  # noqa: E402

DEFAULT_BASE_URL = "https://hongyeongchan50-collab.github.io/close-the-loop"
TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
PURPOSE_TEXT = ("AI 추천이 정말 같은 답을 내는지 궁금한 사람이 매일 1분, "
                "같은 답변에 함께 나온 브랜드 묶음을 맞춰 보는 일일 퍼즐.")

PAPER = "#F6F3EC"
PAPER_DEEP = "#EFEADF"
INK = "#181818"
INK_SOFT = "#5A554C"
INK_FAINT = "#8B857A"
LINE_SOFT = "#C9C2B4"
VERMILION = "#C83E2B"
GREEN = "#1E5B45"
GREEN_WASH = "#E6EEE9"
VERMILION_WASH = "#FBF0EC"

FONT_SEARCH_DIRS = [
    os.environ.get("NOTO_FONT_DIR", ""),
    "/usr/share/fonts/pickle-hwp",
    "/usr/share/fonts/opentype/noto",
    "/usr/share/fonts/truetype/noto",
    "/usr/share/fonts/noto-cjk",
    "/Library/Fonts",
    "/System/Library/Fonts",
    str(Path.home() / ".fonts"),
]
FONT_FILES = {
    "serif": ["NotoSerifCJKkr-Regular.ttf", "NotoSerifCJKkr-Regular.otf", "NotoSerifKR-Regular.otf",
              "NanumMyeongjo.otf", "NanumMyeongjo.ttf", "AppleMyungjo.ttf"],
    "sans": ["NotoSansCJKkr-Regular.ttf", "NotoSansCJKkr-Regular.otf", "NotoSansKR-Regular.otf",
             "NanumGothic.ttf", "AppleSDGothicNeo.ttc", "Malgun.ttf"],
    "mono": ["NotoSansMonoCJKkr-Regular.ttf", "NotoSansMonoCJKkr-Regular.otf", "NotoSansMonoCJKkr-Bold.otf",
             "LiberationMono-Regular.ttf", "DejaVuSansMono.ttf"],
}


def find_font(kind: str):
    for d in FONT_SEARCH_DIRS:
        if not d:
            continue
        dd = Path(d)
        if not dd.is_dir():
            continue
        for name in FONT_FILES[kind]:
            p = dd / name
            if p.exists():
                return str(p)
        # 이름이 조금 다른 Noto 계열도 찾아본다
        for p in sorted(dd.glob("*")):
            if kind == "serif" and ("Serif" in p.name and ("CJK" in p.name or "KR" in p.name)):
                return str(p)
            if kind == "sans" and ("Sans" in p.name and "Mono" not in p.name and ("CJK" in p.name or "KR" in p.name)):
                return str(p)
            if kind == "mono" and "Mono" in p.name and ("CJK" in p.name or "KR" in p.name or "Liberation" in p.name):
                return str(p)
    return None


def _esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def resolve_base_url(base_url: str | None) -> str:
    """canonical·og·sitemap 에 쓸 절대 기준 URL. 비어 있으면 공개 Pages 주소."""
    val = (base_url or os.environ.get("PUBLIC_BASE_URL") or DEFAULT_BASE_URL).strip()
    return val.rstrip("/")


def site_root(base_url: str) -> str:
    return base_url.rstrip("/") + "/" if base_url else "/"


def page_url(base_url: str, puzzle_id: str) -> str:
    if base_url:
        return f"{base_url.rstrip('/')}/play/{puzzle_id}/"
    return f"../../play/{puzzle_id}/"


def og_image_url(base_url: str, name: str) -> str:
    if base_url:
        return f"{base_url.rstrip('/')}/og/{name}"
    return f"../../og/{name}"


def question_url(slug: str) -> str:
    return f"https://www.genrank.com/ko-kr/q/{slug}"


def conflict_slugs(p) -> list[str]:
    return sorted({s for v in (p.get("initial", {}).get("conflict") or []) for s in (v.get("slugs") or [])})


def start_names(p) -> list:
    return [p["nodes"][p["start"][pos]]["label"] for pos in range(p["size"])]


def short_name(data, p) -> str:
    cat = data["meta"].get("categories", {}).get(p["key"], {})
    return cat.get("shortName") or p["categoryName"]


def initial_conflict_summary(p) -> tuple[int, int]:
    """초기 배치의 빨간 점선 틈 수(gapCount)와 부족 질문 장수(deficit).

    gapCount = Hall 위반 틈의 고유 수(빨간 점선·경합 배지 수)
    deficit  = gapCount - 그 틈들이 나눠 쓰는 질문 합집합 수
    예: sw-6-01 은 틈 2·3·6 세 곳이 질문 2장을 나눠 써서 (3, 1).
    """
    gap_slugs = {g["i"]: g.get("slugs", []) for g in p.get("initial", {}).get("gaps", [])}
    gaps = set()
    slugs = set()
    for v in p.get("initial", {}).get("conflict", []):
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


def page_title(data, p) -> str:
    names = start_names(p)
    return f"{p['tier']} {p['size']}칸 {short_name(data, p)} — {' → '.join(names)} | 딱 한 바퀴"


def page_description(data, p) -> str:
    names = " · ".join(start_names(p))
    return (f"원 위의 이름 둘을 바꿔 최소 {p['minSwaps']}번 만에 모든 틈에 서로 다른 질문 한 장을 꽂아 원을 닫는 퍼즐. "
            f"{p['tier']} {p['size']}칸 · {short_name(data, p)} · {names}. "
            f"측정 주 {data['meta']['weekStart']} · 출처: GenRank.com")


# ----------------------------------------------------------------- OG cards
def _dashed_line(draw, a, b, fill, width=4, dash=18, gap=12):
    (x1, y1), (x2, y2) = a, b
    length = math.hypot(x2 - x1, y2 - y1)
    if length <= 0:
        return
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    pos = 0.0
    while pos < length:
        end = min(pos + dash, length)
        draw.line([(x1 + ux * pos, y1 + uy * pos), (x1 + ux * end, y1 + uy * end)], fill=fill, width=width)
        pos += dash + gap


def _fit_font(font_path, text, max_width, start_size, min_size=11):
    size = start_size
    while size >= min_size:
        f = ImageFont.truetype(font_path, size)
        if f.getlength(text) <= max_width:
            return f
        size -= 1
    return ImageFont.truetype(font_path, min_size)


def _fit_node_font(font_path, lines, node_r, start_size, min_size=9, pad=9):
    """원(반지름 node_r) 안에 줄마다 글자 사각형이 pad 만큼 안쪽에 들도록 단계 축소."""
    inner = max(1.0, node_r - pad)
    size = start_size
    while size >= min_size:
        f = ImageFont.truetype(font_path, size)
        lh = size * 1.16
        fits = True
        for i, ln in enumerate(lines):
            dy = abs((i - (len(lines) - 1) / 2) * lh)
            bbox = f.getbbox(ln)
            h = bbox[3] - bbox[1]
            far_y = dy + h / 2 + 1
            if far_y >= inner:
                fits = False
                break
            half_chord = math.sqrt(inner * inner - far_y * far_y)
            if f.getlength(ln) > 2 * half_chord:
                fits = False
                break
        if fits:
            return f
        size -= 1
    return ImageFont.truetype(font_path, min_size)


def _draw_centered(draw, cx, cy, text, font, fill):
    w = font.getlength(text)
    bbox = font.getbbox(text)
    h = bbox[3] - bbox[1]
    draw.text((cx - w / 2, cy - h / 2 - bbox[1]), text, font=font, fill=fill)


def _draw_ring(im, draw, p, fonts, cx, cy, R, node_r):
    n = p["size"]
    start = p["start"]
    pts = []
    for pos in range(n):
        ang = -math.pi / 2 + pos * 2 * math.pi / n
        pts.append((cx + R * math.cos(ang), cy + R * math.sin(ang)))
    conflict_gaps = set()
    for c in p["initial"]["conflict"]:
        conflict_gaps.update(c["gaps"])
    # 간선
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        if i in conflict_gaps:
            _dashed_line(draw, a, b, VERMILION, width=4, dash=14, gap=10)
        else:
            draw.line([a, b], fill=INK, width=3)
    # 노드
    for pos in range(n):
        node = p["nodes"][start[pos]]
        x, y = pts[pos]
        draw.ellipse([x - node_r, y - node_r, x + node_r, y + node_r], fill=PAPER, outline=INK, width=3)
        lines = node.get("lines") or [node["label"]]
        lines = lines[:2]
        font_size = {4: 24, 5: 20, 6: 17}[n]
        f = _fit_node_font(fonts["sans"], lines, node_r, font_size)
        lh = f.size * 1.16
        for li, ln in enumerate(lines):
            _draw_centered(draw, x, y + (li - (len(lines) - 1) / 2) * lh, ln, f, INK)
    # 가운데: 빨간 점선 틈 수(경합)·부족 질문 장수
    gap_count, deficit = initial_conflict_summary(p)
    label = f"{gap_count}곳 경합" if gap_count else "연결 부족"
    sub = f"{deficit}장 부족" if gap_count else f"최소 {p['minSwaps']}수"
    max_label_w = max(60, 2 * (R - node_r) - 34)
    f_num = _fit_font(fonts["serif"], label, max_label_w, 40, 16)
    f_small = ImageFont.truetype(fonts["sans"], 20)
    _draw_centered(draw, cx, cy - f_num.size * 0.42, label, f_num, VERMILION if gap_count else INK_SOFT)
    _draw_centered(draw, cx, cy + f_num.size * 0.46 + 12, sub, f_small, INK_SOFT)


def make_puzzle_og(p, data, fonts, out_path: Path):
    W, H = 1200, 630
    im = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(im)
    # 테두리 (인쇄물 이중 괘선)
    d.rectangle([18, 18, W - 18, H - 18], outline=INK, width=4)
    d.rectangle([28, 28, W - 28, H - 28], outline=INK, width=1)

    f_mono = ImageFont.truetype(fonts["mono"], 20)
    f_mono_s = ImageFont.truetype(fonts["mono"], 18)
    f_kicker = ImageFont.truetype(fonts["sans"], 22)
    f_title = ImageFont.truetype(fonts["serif"], 58)
    f_sub = ImageFont.truetype(fonts["sans"], 28)
    f_name = ImageFont.truetype(fonts["sans"], 27)
    f_small = ImageFont.truetype(fonts["sans"], 21)

    d.text((64, 52), "딱 한 바퀴 · CLOSE THE LOOP", font=f_kicker, fill=INK)
    wk = f"측정 주 {data['meta']['weekStart']}"
    d.text((W - 64 - f_mono.getlength(wk), 56), wk, font=f_mono, fill=INK_SOFT)

    title = f"{p['tier']} {p['size']}칸 · {short_name(data, p)}"
    d.text((64, 76), title, font=f_title, fill=INK)
    d.text((66, 150), "다 이어졌는데, 한 장이 겹쳤어요.", font=f_sub, fill=VERMILION)

    n = p["size"]
    R = {4: 121, 5: 126, 6: 128}[n]
    node_r = {4: 52, 5: 46, 6: 44}[n]
    cx, cy = 286, 372
    _draw_ring(im, d, p, fonts, cx, cy, R, node_r)

    # 오른쪽: 이름 목록 (start 순서) + 안내
    x0 = 592
    d.line([(x0 - 30, 220), (x0 - 30, 528)], fill=LINE_SOFT, width=2)
    names = start_names(p)
    y = 232
    step = {4: 62, 5: 56, 6: 48}[n]
    for i, nm in enumerate(names):
        num = f"{i + 1:02d}"
        d.text((x0, y + 4), num, font=f_mono_s, fill=VERMILION)
        f = _fit_font(fonts["sans"], nm, W - 80 - (x0 + 44), 27, 16)
        d.text((x0 + 44, y), nm, font=f, fill=INK)
        y += step
    d.text((x0, 534), f"이름 둘을 바꿔 원을 닫는 퍼즐 · 최소 {p['minSwaps']}수", font=f_small, fill=INK_SOFT)

    # 아래쪽 출처
    d.line([(64, 566), (W - 64, 566)], fill=LINE_SOFT, width=1)
    d.text((64, 574), "출처: GenRank.com", font=f_mono_s, fill=INK_SOFT)
    tail = "genrank.com · 딱 한 바퀴 / Close the Loop"
    d.text((W - 64 - f_mono_s.getlength(tail), 574), tail, font=f_mono_s, fill=INK_SOFT)
    im.save(out_path, "PNG", optimize=True)


def make_default_og(data, fonts, out_path: Path):
    W, H = 1200, 630
    im = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(im)
    d.rectangle([18, 18, W - 18, H - 18], outline=INK, width=4)
    d.rectangle([28, 28, W - 28, H - 28], outline=INK, width=1)

    f_kicker = ImageFont.truetype(fonts["sans"], 24)
    f_title = ImageFont.truetype(fonts["serif"], 112)
    f_title2 = ImageFont.truetype(fonts["serif"], 64)
    f_sub = ImageFont.truetype(fonts["sans"], 36)
    f_rule = ImageFont.truetype(fonts["sans"], 24)
    f_mono = ImageFont.truetype(fonts["mono"], 22)

    d.text((72, 66), "딱 한 바퀴 · CLOSE THE LOOP · GENRANK.COM", font=f_kicker, fill=INK)
    d.text((68, 116), "딱 한 바퀴", font=f_title, fill=INK)
    d.text((72, 260), "다 이어졌는데, 한 장이 겹쳤어요.", font=f_title2, fill=VERMILION)
    d.text((74, 356), "원 위의 이름 둘을 바꿔 틈마다 다른 질문 한 장을 꽂아 원을 닫는 퍼즐.", font=f_sub, fill=INK)
    rule2 = "같은 측정 주의 단일 AI 답변에 함께 나온 이름만 이웃입니다. 질문 한 장은 한 번만 씁니다."
    d.text((74, 414), rule2, font=f_rule, fill=INK_SOFT)

    # 오른쪽 위 미니 원 모티프
    cx, cy, R = 1010, 190, 96
    pts = []
    for i in range(5):
        ang = -math.pi / 2 + i * 2 * math.pi / 5
        pts.append((cx + R * math.cos(ang), cy + R * math.sin(ang)))
    for i in range(5):
        a, b = pts[i], pts[(i + 1) % 5]
        if i in (2, 3):
            _dashed_line(d, a, b, VERMILION, width=4, dash=12, gap=8)
        else:
            d.line([a, b], fill=INK, width=2)
    for x, y in pts:
        d.ellipse([x - 17, y - 17, x + 17, y + 17], fill=PAPER, outline=INK, width=2)
    f_c = ImageFont.truetype(fonts["serif"], 24)
    _draw_centered(d, cx, cy - 8, "2곳 경합", f_c, VERMILION)
    f_cs = ImageFont.truetype(fonts["sans"], 14)
    _draw_centered(d, cx, cy + 14, "1장 부족", f_cs, INK_SOFT)

    counts = data["meta"]["counts"]
    d.line([(72, 548), (W - 72, 548)], fill=LINE_SOFT, width=1)
    line1 = f"측정 주 {data['meta']['weekStart']} · {counts['puzzles']}판 · {counts['categories']}개 카테고리 · 대표 {counts['featured']}판"
    d.text((72, 562), line1, font=f_mono, fill=INK_SOFT)
    right = "출처: GenRank.com"
    d.text((W - 72 - f_mono.getlength(right), 562), right, font=f_mono, fill=INK_SOFT)
    im.save(out_path, "PNG", optimize=True)


# ------------------------------------------------------------------- HTML
# ------------------------------------------------------------------- HTML
PAGE_TEMPLATE = """<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <meta name="description" content="{description}">
  <meta name="robots" content="index,follow">
  <meta name="theme-color" content="{paper}">
  <link rel="canonical" href="{canonical}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="딱 한 바퀴 — Close the Loop">
  <meta property="og:locale" content="ko_KR">
  <meta property="og:title" content="{og_title}">
  <meta property="og:description" content="{og_desc}">
  <meta property="og:url" content="{og_url}">
  <meta property="og:image" content="{og_image}">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:image:alt" content="{og_alt}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{og_title}">
  <meta name="twitter:description" content="{og_desc}">
  <meta name="twitter:image" content="{og_image}">
  <link rel="icon" href="../../favicon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="../../styles.css">
  <script type="application/ld+json">{jsonld}</script>
</head>
<body>
  <a class="skip-link" href="#board-wrap">보드로 바로 가기</a>

  <header class="masthead">
    <div class="masthead__row">
      <p class="kicker"><a href="../../">딱 한 바퀴 · Close the Loop</a> · {tier} {size}칸 {short}</p>
      <p class="week-tag">측정 주 <time datetime="{week}">{week}</time> 시작 · KST</p>
    </div>
    <h1>{h1}</h1>
    <p class="purpose">{purpose}</p>
    <p class="rule">
      <strong>다 이어졌는데, 한 장이 겹쳤어요.</strong>
      원 위의 이름 둘을 바꿔 틈마다 다른 질문 한 장을 꽂아 원을 닫으세요.
      한 답변에 함께 나온 이름만 이웃이고, 질문 한 장은 한 번만 씁니다.
      이 판은 최소 <strong>{min_swaps}번</strong> 바꾸면 닫힙니다.
    </p>
  </header>

  <main class="layout">
    <section class="game" aria-label="퍼즐 보드">
      <div class="daily-strip" id="daily-strip">
        <p class="daily-strip__label"><span class="daily-strip__tag">오늘의 판</span> <time id="daily-date" datetime="{week}">KST 날짜 기준 매일 새 판</time></p>
        <p class="daily-strip__stats">푼 판 <strong id="solved-count">0</strong> / <span id="total-count">{total_puzzles}</span> · 연속 <strong id="streak-count">0</strong>일</p>
        <button type="button" class="btn" id="btn-daily" hidden>오늘의 판 열기</button>
      </div>
      <div class="game__bar">
        <div class="meters" aria-live="polite">
          <span class="meter"><span class="meter__label">연결</span> <strong id="match-count">– / –</strong></span>
          <span class="meter"><span class="meter__label">이동</span> <strong id="moves">0</strong></span>
        </div>
        <div class="tools" role="group" aria-label="조작">
          <button type="button" class="btn" id="btn-hint">힌트</button>
          <button type="button" class="btn" id="btn-undo" disabled>되돌리기</button>
          <button type="button" class="btn" id="btn-reset" disabled>초기화</button>
        </div>
      </div>

      <p class="howto" id="howto">바꿀 이름 2개를 차례로 누르세요.</p>

      <div class="board-wrap" id="board-wrap">
        <svg id="board" viewBox="0 0 640 640" role="group" aria-label="원형 퍼즐 보드"></svg>
      </div>

      <div id="load-error" class="load-error" role="alert" hidden></div>
      <div id="hint-line" class="hint-line" hidden></div>
      <div id="status" class="status" role="status" aria-live="polite"></div>
    </section>

    <aside class="side" aria-label="판 안내와 고르기">
      <section class="panel evidence" id="evidence" aria-live="polite" hidden></section>

      <section class="panel info" id="info">
        <div class="panel__head">
          <h2>이 판</h2>
          <p class="panel__count" id="info-tier"></p>
        </div>
        <p class="info__text" id="info-text">원을 닫으면 틈마다 배정된 질문과 GenRank.com 원문 링크가 여기에 열립니다.</p>
        <p class="info__src">
          출처: <a href="https://www.genrank.com" target="_blank" rel="noopener">GenRank.com</a>
          · <a id="cat-link" href="https://www.genrank.com" target="_blank" rel="noopener">카테고리</a>
          · 측정 주 {week}
        </p>
      </section>

      <section class="panel picker" aria-label="다른 판 고르기">
        <div class="panel__head">
          <h2>판 고르기</h2>
          <p class="panel__count" id="picker-count"></p>
        </div>
        <div class="tabs" id="tabs" role="tablist" aria-label="난이도"></div>
        <div class="cat-filter" id="cat-filter" role="group" aria-label="카테고리 거르기"></div>
        <ol class="puzzle-list" id="puzzle-list"></ol>
      </section>
    </aside>
  </main>

  <article class="ssg-article" aria-label="이 판 안내">
    <h2>{tier} {size}칸 {short} 퍼즐 안내</h2>
    <p>{description}</p>
    <p>원 위의 이름: {names_line}. 틈마다 서로 다른 질문 한 장을 꽂으면 원이 닫힙니다. 최소 교환 횟수는 {min_swaps}번입니다.</p>
    <p><strong>이 판의 경합 질문</strong><br>{conflict_links}</p>
    <p><strong>원 위의 브랜드 원문</strong><br>{brand_links}</p>
    <p>원문 데이터: <a href="https://www.genrank.com" target="_blank" rel="noopener">GenRank.com</a>
      · 카테고리: <a href="{category_url}" target="_blank" rel="noopener">{category_url}</a>
      · 측정 주 {week}.
      <a href="../../#insights">데이터에서 찾은 사실</a> · <a href="../../">전체 판 목록으로 돌아가기</a></p>
  </article>

  <footer class="site-foot">
    <p>
      출처: <a href="https://www.genrank.com" target="_blank" rel="noopener">GenRank.com</a>
      · 측정 주 {week} · GenRank.com 공개 API v2(오프라인 스냅샷)의 질문·브랜드·공동 언급 정보만 정제해 만들었습니다.
      원본 답변 전문과 API 키는 이 사이트에 들어 있지 않습니다.
    </p>
    <p>
      데이터 정제와 화면 제작에 AI 코딩 도구(피클 AI 비서)를 사용했습니다. 기획·검증 기준일 {week}.
    </p>
  </footer>

  <noscript>
    <p class="noscript">이 퍼즐은 JavaScript로 동작합니다. 브라우저에서 JavaScript를 켜 주세요.
      이름: {names_line} · 질문 원문: <a href="https://www.genrank.com" target="_blank" rel="noopener">GenRank.com</a></p>
  </noscript>

  <script>window.__GENRANK_BOOT__ = {boot_json};</script>
  <script src="../../app.js"></script>
</body>
</html>
"""


def render_conflict_links(data, p) -> str:
    qs = data.get("questions", {})
    out = []
    for slug in conflict_slugs(p):
        q = qs.get(slug, {})
        text = q.get("text") or slug
        url = q.get("url") or question_url(slug)
        out.append(f'<a href="{_esc(url)}" target="_blank" rel="noopener">{_esc(url)}</a> ({_esc(text)})')
    return "<br>".join(out) or "경합 질문 없음"


def render_brand_links(p) -> str:
    out = []
    for nd in p["nodes"]:
        url = nd.get("url")
        if url:
            out.append(f'<a href="{_esc(url)}" target="_blank" rel="noopener">{_esc(nd["label"])}</a>')
        else:
            out.append(_esc(nd["label"]))
    return " · ".join(out)


def render_page(data, p, base_url: str) -> str:
    base = resolve_base_url(base_url)
    title = page_title(data, p)
    desc = page_description(data, p)
    canonical = page_url(base, p["id"])
    ogimg = og_image_url(base, f"{p['id']}.png" if p.get("featured") else "default.png")
    short = short_name(data, p)
    names = start_names(p)
    names_line = " → ".join(names)
    root = site_root(base)
    h1 = f"{p['tier']} {p['size']}칸 {short} — {names_line}"
    jsonld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebPage",
                "@id": canonical + "#webpage",
                "url": canonical,
                "name": title,
                "description": desc,
                "inLanguage": "ko",
                "isPartOf": {"@type": "WebSite", "name": "딱 한 바퀴 — Close the Loop", "url": root},
                "about": {"@id": canonical + "#quiz"},
            },
            {
                "@type": "Quiz",
                "@id": canonical + "#quiz",
                "name": f"딱 한 바퀴 {p['tier']} {p['size']}칸 {short}",
                "description": desc,
                "educationalLevel": p["tier"],
                "isAccessibleForFree": True,
                "inLanguage": "ko",
                "numberOfQuestions": p["size"],
                "keywords": ["딱 한 바퀴", "Close the Loop", "GenRank", short, p["tier"]],
                "about": [{"@type": "Thing", "name": nm} for nm in names],
                "provider": {"@type": "Organization", "name": "GenRank.com", "url": "https://www.genrank.com"},
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "딱 한 바퀴", "item": root},
                    {"@type": "ListItem", "position": 2, "name": f"{p['tier']} {p['size']}칸 {short}", "item": canonical},
                ],
            },
        ],
    }
    jsonld_text = json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/")
    boot_json = json.dumps({"dataUrl": "../../data/puzzles.json", "puzzleId": p["id"]}, ensure_ascii=False)
    return PAGE_TEMPLATE.format(
        title=_esc(title),
        description=_esc(desc),
        paper=PAPER,
        canonical=_esc(canonical),
        og_title=_esc(title),
        og_desc=_esc(desc),
        og_url=_esc(canonical),
        og_image=_esc(ogimg),
        og_alt=_esc(f"딱 한 바퀴 {p['tier']} {p['size']}칸 {short} OG 카드"),
        jsonld=jsonld_text,
        tier=_esc(p["tier"]),
        size=p["size"],
        short=_esc(short),
        week=_esc(data["meta"]["weekStart"]),
        h1=_esc(h1),
        purpose=_esc(PURPOSE_TEXT),
        min_swaps=p["minSwaps"],
        names_line=_esc(names_line),
        total_puzzles=len(data["puzzles"]),
        conflict_links=render_conflict_links(data, p),
        brand_links=render_brand_links(p),
        category_url=_esc(p["categoryUrl"]),
        category_name=_esc(p["categoryName"]),
        boot_json=boot_json,
    )


# ------------------------------------------------------------------ 홈 초기 HTML (JS 없이도 읽히는 정적 본문)
def render_insights_html(insights: dict) -> str:
    week = insights.get("weekStart", "")
    totals = insights.get("totals", {})
    n = totals.get("puzzles", 0)
    out = []
    out.append('<section class="insights" id="insights" aria-labelledby="insights-title">')
    out.append('  <div class="insights__head">')
    out.append(f'    <p class="kicker">DATA NOTES · 측정 주 {_esc(week)} · 출처: GenRank.com</p>')
    out.append('    <h2 id="insights-title">데이터에서 찾은 사실</h2>')
    out.append(f'    <p class="insights__lead">GenRank.com 공개 API v2의 측정 주 <strong>{_esc(week)}</strong> 응답으로 만든 '
               f'{n}판을 계산한 값입니다. 같은 답변에서 두 브랜드가 함께 나온 질문을 세었습니다. '
               f'계산 결과 JSON: <a href="data/insights.json"><code>data/insights.json</code></a></p>')
    out.append('    <ul class="insights__summary">')
    for s in insights.get("summary", []):
        out.append(f'      <li>{_esc(s)}</li>')
    out.append('    </ul>')
    out.append('  </div>')
    out.append('  <div class="insights__grid">')

    # 1) 경합 질문 TOP 5
    out.append('    <article class="insight-card" id="insight-conflict">')
    out.append('      <h3>경합을 가장 많이 만드는 질문 TOP 5</h3>')
    out.append(f'      <p class="insight-card__note">{n}판 가운데 이 질문이 경합 틈에 등장한 판 수와 비율 · '
               '질문을 누르면 GenRank.com 원문이 열립니다</p>')
    out.append('      <ol class="insight-list">')
    for it in insights.get("topConflictQuestions", []):
        url = it["url"]
        oid = it["openPuzzleId"]
        out.append('        <li class="insight-item">')
        out.append(f'          <span class="insight-item__no">{it["rank"]:02d}</span>')
        out.append('          <div class="insight-item__body">')
        out.append(f'            <p class="insight-item__title"><a href="{_esc(url)}" target="_blank" rel="noopener">'
                   f'{_esc(it["text"])}</a><span class="insight-item__n">{it["count"]}판 · {it["sharePct"]}%</span></p>')
        out.append(f'            <p class="insight-item__url"><a href="{_esc(url)}" target="_blank" rel="noopener">'
                   f'{_esc(url)}</a></p>')
        out.append(f'            <p class="insight-item__go"><a href="play/{_esc(oid)}/" data-open-puzzle="{_esc(oid)}">'
                   f'이 질문이 얽힌 판 열기 · {_esc(oid)}</a></p>')
        out.append('          </div>')
        out.append('        </li>')
    out.append('      </ol>')
    out.append('    </article>')

    # 2) 허브 브랜드 TOP 5
    out.append('    <article class="insight-card" id="insight-brands">')
    out.append('      <h3>가장 많은 원에 등장한 허브 브랜드 TOP 5</h3>')
    out.append(f'      <p class="insight-card__note">{n}판 중 이 브랜드가 원 위에 놓인 판 수와 비율 · '
               '브랜드 이름을 누르면 GenRank.com 원문이 열립니다</p>')
    out.append('      <ol class="insight-list">')
    for it in insights.get("topHubBrands", []):
        url = it.get("url") or "https://www.genrank.com"
        shown = urllib.parse.unquote(url)
        oid = it["openPuzzleId"]
        out.append('        <li class="insight-item">')
        out.append(f'          <span class="insight-item__no">{it["rank"]:02d}</span>')
        out.append('          <div class="insight-item__body">')
        out.append(f'            <p class="insight-item__title"><a href="{_esc(url)}" target="_blank" rel="noopener">'
                   f'{_esc(it["label"])}</a><span class="insight-item__n">{it["count"]}판 · {it["sharePct"]}%</span></p>')
        out.append(f'            <p class="insight-item__url"><a href="{_esc(url)}" target="_blank" rel="noopener">'
                   f'{_esc(shown)}</a></p>')
        out.append(f'            <p class="insight-item__go"><a href="play/{_esc(oid)}/" data-open-puzzle="{_esc(oid)}">'
                   f'이 브랜드가 나온 판 열기 · {_esc(oid)}</a></p>')
        out.append('          </div>')
        out.append('        </li>')
    out.append('      </ol>')
    out.append('    </article>')
    out.append('  </div>')

    # 3) 카테고리별 루프 생성 밀도
    den = insights.get("categoryDensity", {})
    rows = den.get("rows", [])
    out.append('  <div class="insight-table" id="insight-density">')
    out.append('    <h3>카테고리별 루프 생성 밀도</h3>')
    out.append('    <p class="insight-card__note">후보 브랜드 부분집합 2,211개(4·5·6칸 전수) 중 이웃이 모두 이어지고 '
               '난이도 규칙(입문 1수 · 중급/상급 2~3수)을 만족해 판이 될 수 있는 비율. '
               '선별 판은 다양성 캡을 적용한 이번 주 최종 판 수입니다.</p>')
    out.append('    <div class="table-scroll" tabindex="0" role="region" aria-label="카테고리별 루프 생성 밀도 표">')
    out.append('      <table>')
    out.append('        <thead>')
    out.append('          <tr><th scope="col">카테고리</th><th scope="col" class="num">문항</th>'
               '<th scope="col" class="num">완성 원</th><th scope="col" class="num">노이즈 제외</th>'
               '<th scope="col" class="num">조건 충족</th><th scope="col">생성 밀도</th>'
               '<th scope="col" class="num">선별 판</th><th scope="col">원문</th></tr>')
    out.append('        </thead>')
    out.append('        <tbody>')
    for r in rows:
        cls = ' class="is-dropped"' if r["status"] == "dropped" else ""
        out.append(f'          <tr{cls}>')
        out.append(f'            <th scope="row">{_esc(r["shortName"])}<br>'
                   f'<span class="insight-table__full">{_esc(r["name"])}</span></th>')
        out.append(f'            <td class="num">{r["questionsUsed"]}</td>')
        out.append(f'            <td class="num">{r["subsetsWithComplete"]:,}</td>')
        out.append(f'            <td class="num">{r["subsetsNoiseRejected"]:,}</td>')
        out.append(f'            <td class="num">{r["allowedTotal"]:,} / {r["subsetsTotal"]:,}</td>')
        out.append(f'            <td><span class="density-bar" aria-hidden="true"><span '
                   f'style="width:{r["densityBarPct"]}%"></span></span>{r["densityPct"]:.2f}%</td>')
        out.append(f'            <td class="num"><strong>{r["puzzles"]}</strong></td>')
        out.append(f'            <td><a href="{_esc(r["url"])}" target="_blank" rel="noopener">{_esc(r["url"])}</a></td>')
        out.append('          </tr>')
    out.append('        </tbody>')
    out.append('      </table>')
    out.append('    </div>')
    out.append('    <p class="table-hint">표가 넓어 작은 화면에서는 좌우로 밀어 볼 수 있습니다.</p>')
    noise_notes = []
    for r in rows:
        if r["subsetsNoiseRejected"] > 0:
            nr = r.get("noiseReasons") or {}
            noise_notes.append(f'{r["shortName"]} {r["subsetsNoiseRejected"]:,}개 제외'
                               f'(중복 {nr.get("duplicate", 0):,} · TV 혼재 {nr.get("tvMix", 0):,})')
    if noise_notes:
        out.append(f'    <p class="insight-card__note insight-card__note--tight">노이즈 규칙 ⑤로 제외한 부분집합 — '
                   f'{_esc(" / ".join(noise_notes))}</p>')
    drop_rows = den.get("droppedReasons", [])
    if drop_rows:
        drops = " / ".join(f'{d["shortName"]}: {d["reason"]}' for d in drop_rows)
        out.append(f'    <p class="insight-card__note insight-card__note--drop">자동 탈락 사유 — {_esc(drops)}</p>')
    out.append('  </div>')

    # 4) GenRank.com 원문 링크 (카테고리 · 질문)
    out.append('  <nav class="source-links" aria-label="GenRank.com 원문 링크">')
    out.append('    <h3>GenRank.com 원문 링크</h3>')
    out.append('    <p class="source-links__label">카테고리 원문</p>')
    out.append('    <ul class="source-links__list">')
    for r in rows:
        out.append(f'      <li><a href="{_esc(r["url"])}" target="_blank" rel="noopener">{_esc(r["url"])}</a>'
                   f' <span class="source-links__note">{_esc(r["shortName"])} · {r["puzzles"]}판</span></li>')
    out.append('    </ul>')
    out.append('    <p class="source-links__label">질문 원문 (경합이 많은 순)</p>')
    out.append('    <ul class="source-links__list">')
    for it in insights.get("conflictQuestionIndex", [])[:10]:
        out.append(f'      <li><a href="{_esc(it["url"])}" target="_blank" rel="noopener">{_esc(it["url"])}</a>'
                   f' <span class="source-links__note">{_esc(it["text"])} · {it["count"]}판</span></li>')
    out.append('    </ul>')
    out.append('  </nav>')
    out.append('</section>')
    return "\n".join(out)


def render_index_html(data, insights, base_url) -> str:
    base = resolve_base_url(base_url)
    root = site_root(base)
    week = data["meta"]["weekStart"]
    counts = data["meta"]["counts"]
    tpl = (TEMPLATE_DIR / "index.html").read_text(encoding="utf-8")
    featured = [p for p in data["puzzles"] if p.get("featured")]
    title = "딱 한 바퀴 — AI가 함께 추천한 브랜드를 잇는 GenRank.com 일일 퍼즐"
    description = (f"원 위의 브랜드 둘을 바꿔 모든 틈에 서로 다른 GenRank.com 질문 한 장을 꽂아 원을 닫는 일일 퍼즐. "
                   f"측정 주 {week} · {counts['puzzles']}판 · {counts['categories']}개 카테고리 · "
                   f"{counts['brands']}개 브랜드 · {counts['questions']}개 질문. 출처: GenRank.com")
    counts_line = (f"측정 주 {week} · {counts['puzzles']}판 · {counts['categories']}개 카테고리 · "
                   f"{counts['brands']}개 브랜드 · {counts['questions']}개 질문 · 출처: GenRank.com")
    jsonld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "@id": root + "#website",
                "url": root,
                "name": "딱 한 바퀴 — Close the Loop",
                "description": description,
                "inLanguage": "ko",
            },
            {
                "@type": "ItemList",
                "@id": root + "#featured",
                "name": "대표 판",
                "numberOfItems": len(featured),
                "itemListElement": [
                    {"@type": "ListItem", "position": i + 1, "name": page_title(data, p),
                     "url": page_url(base, p["id"])}
                    for i, p in enumerate(featured)
                ],
            },
            {
                "@type": "Dataset",
                "@id": root + "#insights",
                "name": "딱 한 바퀴 데이터에서 찾은 사실",
                "description": " ".join(insights.get("summary", [])),
                "url": root + "data/insights.json",
                "isAccessibleForFree": True,
                "inLanguage": "ko",
                "isBasedOn": {"@type": "Dataset", "name": f"GenRank.com 공개 API v2 (측정 주 {week})",
                              "url": "https://www.genrank.com"},
            },
        ],
    }
    jsonld_text = json.dumps(jsonld, ensure_ascii=False).replace("</", "<\\/")
    featured_links = " · ".join(
        f'<a href="play/{_esc(p["id"])}/">{_esc(p["tier"])} {p["size"]}칸 {_esc(short_name(data, p))}</a>'
        for p in featured
    )
    replacements = {
        "title": _esc(title),
        "description": _esc(description),
        "canonical": _esc(root),
        "og_url": _esc(root),
        "og_image": _esc(og_image_url(base, "default.png")),
        "og_image_alt": _esc("딱 한 바퀴 — 다 이어졌는데, 한 장이 겹쳤어요."),
        "week": _esc(week),
        "purpose": _esc(PURPOSE_TEXT),
        "counts_line": _esc(counts_line),
        "puzzle_count": str(counts["puzzles"]),
        "insights_html": render_insights_html(insights),
        "featured_links": featured_links,
        "jsonld": jsonld_text,
    }

    def repl(m):
        key = m.group(1)
        if key not in replacements:
            raise KeyError(f"index 템플릿의 알 수 없는 자리표시자: {key}")
        return replacements[key]

    return re.sub(r"\{\{(\w+)\}\}", repl, tpl)


def build_sitemap(data, base_url: str) -> str:
    base = resolve_base_url(base_url)
    week = data["meta"]["weekStart"]
    urls = [(base + "/", "daily", "1.0")]
    for p in data["puzzles"]:
        urls.append((f"{base}/play/{p['id']}/", "weekly", "0.8" if p.get("featured") else "0.6"))
    body = []
    for loc, freq, prio in urls:
        body.append(f"  <url>\n    <loc>{_esc(loc)}</loc>\n    <lastmod>{_esc(week)}</lastmod>\n"
                    f"    <changefreq>{freq}</changefreq>\n    <priority>{prio}</priority>\n  </url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(body) + "\n</urlset>\n")


def build_robots(base_url: str) -> str:
    base = resolve_base_url(base_url)
    return f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n"


def generate(public_dir: Path, data: dict, base_url: str = "", make_og: bool = True) -> dict:
    public_dir = Path(public_dir)
    base = resolve_base_url(base_url)
    insights = build_insights.write_insights(public_dir, data)

    play_dir = public_dir / "play"
    og_dir = public_dir / "og"
    play_dir.mkdir(parents=True, exist_ok=True)
    if make_og:
        og_dir.mkdir(parents=True, exist_ok=True)

    puzzles = data["puzzles"]
    featured = [p for p in puzzles if p.get("featured")]
    keep_ids = {p["id"] for p in puzzles}
    # 오래된 판 페이지 정리
    for d in sorted(play_dir.iterdir()):
        if d.is_dir() and d.name not in keep_ids:
            shutil.rmtree(d, ignore_errors=True)

    # 전체 판 SSG (대표 + 비대표 모두)
    for p in puzzles:
        d = play_dir / p["id"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(render_page(data, p, base), encoding="utf-8")

    og_count = 0
    if make_og:
        fonts = {"serif": find_font("serif"), "sans": find_font("sans"), "mono": find_font("mono")}
        missing = [k for k, v in fonts.items() if not v]
        if missing:
            raise RuntimeError(f"OG 이미지용 한글 폰트를 찾지 못함: {missing} (NOTO_FONT_DIR 로 지정)")
        make_default_og(data, fonts, og_dir / "default.png")
        og_count += 1
        for p in featured:
            make_puzzle_og(p, data, fonts, og_dir / f"{p['id']}.png")
            og_count += 1
        keep_og = {"default.png"} | {f"{p['id']}.png" for p in featured}
        for f in sorted(og_dir.glob("*.png")):
            if f.name not in keep_og:
                f.unlink()

    (public_dir / "index.html").write_text(render_index_html(data, insights, base), encoding="utf-8")
    (public_dir / "sitemap.xml").write_text(build_sitemap(data, base), encoding="utf-8")
    (public_dir / "robots.txt").write_text(build_robots(base), encoding="utf-8")
    return {"pages": len(puzzles), "featured": len(featured), "ogImages": og_count,
            "insights": "data/insights.json", "index": "index.html",
            "sitemap": "sitemap.xml", "robots": "robots.txt", "baseUrl": base,
            "ids": [p["id"] for p in puzzles]}


def main(argv=None):
    base = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description="〈딱 한 바퀴〉 SSG + OG + insights + sitemap 생성")
    ap.add_argument("--data", default=str(base / "public" / "data" / "puzzles.json"))
    ap.add_argument("--public", default=str(base / "public"))
    ap.add_argument("--base-url", default=os.environ.get("PUBLIC_BASE_URL", ""))
    ap.add_argument("--no-og", action="store_true")
    args = ap.parse_args(argv)
    data_path = Path(args.data)
    data = json.loads(data_path.read_text(encoding="utf-8"))
    res = generate(Path(args.public), data, base_url=args.base_url, make_og=not args.no_og)
    print(f"[ssg] index 1개 · play 페이지 {res['pages']}개(대표 {res['featured']}) · OG {res['ogImages']}개 · "
          f"insights {res['insights']} · sitemap {res['sitemap']} · robots {res['robots']} · base {res['baseUrl']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
