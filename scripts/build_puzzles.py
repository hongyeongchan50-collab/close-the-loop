#!/usr/bin/env python3
"""〈딱 한 바퀴 / Close the Loop〉 오프라인 퍼즐 빌드 (v3 — 노이즈 제거·초기 스크램블·minSwaps 검증).

입력(모두 이미 받아 둔 로컬 파일, API 호출 0건):
  ../api_probe/raw/        1차 스냅샷 (content-film, software, products-electronics)
  ../api_probe/raw_v2/     2차 확장 스냅샷 (content-gaming, content-tv, content-music,
                           products-beauty, products-food, categories 전수, runs)
  두 디렉터리를 합쳐서 읽는다(중복 질문·중복 측정 주는 한 번만 반영).

출력:
  ../public/data/puzzles.json  공개 가능한 최소 데이터만(원문 답변·인용·API 키 제외)
  (+ generate_ssg 로 public/play/{id}/, public/og/*.png, sitemap.xml, robots.txt 재생성)

수집기 규칙:
  ① 후보 12개 선택: wdeg12 — 공동 언급 답변 수 내림차순, 동률 ID 순
  ② 문항 필터: weeks_measured >= 1 인 active 문항만 사용
  ③ 밀도 낮은 카테고리 자동 탈락: 완성 원이 0개인 키는 판 후보에서 제외
  ④ 다양성 캡: 카테고리·충돌 질문 슬러그별 균형 선별(한 질문이 판 목록을 독점하지 않게)
     - (충돌 질문, 칸수)당 최대 4판 · 충돌 질문당 최대 12판 · 카테고리당 최대 36판
     - 대표(featured): 카테고리당 최대 3판 · 충돌 질문당 최대 2판 · 총 12판
     - 노출 순서: 칸수별로 대표 먼저, 그 다음 카테고리 라운드로빈(같은 충돌 질문이 연달아 오지 않게)
  ⑤-a 노이즈: 부모 브랜드·제품명 포함관계 중복(정규화 문자열 포함·토큰 부분집합) 차단
  ⑤-b 노이즈: content-tv 에서 OTT 플랫폼과 개별 작품 혼재 차단
  ⑥ 난이도: 초기 배치를 섞어 최소 교환 수(minSwaps)를 BFS 로 검증
     - 입문 4칸 = 1수 · 중급 5칸 = 2~3수(2수 우선) · 상급 6칸 = 3수 우선·최소 2수
     - solution = [[i,j], ...] 최소 교환 경로(자리 인덱스)
"""
from __future__ import annotations

import argparse
import collections
import itertools
import json
import math
import re
import sys
import unicodedata
import urllib.parse
from pathlib import Path

DEFAULT_WEEK = "2026-12-27"
PUBLIC_SITE = "https://www.genrank.com"
SITE_LOCALE = "ko-kr"

# 카테고리 노출 순서(이 순서가 노출 라운드로빈의 기준). products-electronics·products-food는
# 데이터가 밀도 부족으로 자동 탈락하는지 빌드 로그에 남기려고 포함한다.
CATEGORY_ORDER = [
    "content-film",
    "software",
    "content-gaming",
    "content-tv",
    "content-music",
    "products-beauty",
    "products-electronics",
    "products-food",
]
CATEGORY_CODES = {
    "content-film": "cf",
    "software": "sw",
    "content-gaming": "gm",
    "content-tv": "tv",
    "content-music": "mu",
    "products-beauty": "bt",
    "products-electronics": "el",
    "products-food": "fd",
}
CATEGORY_SHORT = {
    "content-film": "영화",
    "software": "AI 서비스",
    "content-gaming": "게임",
    "content-tv": "TV·드라마",
    "content-music": "음악",
    "products-beauty": "뷰티",
    "products-electronics": "전자기기",
    "products-food": "식품",
}

# 다양성 캡 (규칙 ④)
DIVERSITY_CAP = {
    "perConflictSize": 4,
    "perConflictTotal": 12,
    "perCategoryTotal": 36,
    "featuredPerCategory": 3,
    "featuredPerConflict": 2,
    "featuredTotal": 12,
}

# 1차 스냅샷(2026-12-27, raw/)만으로 만든 이전 빌드의 다양성 수치 — before/after 비교 기준
BEFORE_DIVERSITY = {
    "snapshot": "2026-12-27 1차(raw)",
    "puzzles": 43,
    "featured": 8,
    "categories": 2,
    "brands": 13,
    "conflictQuestions": 2,
    "questions": 10,
    "bySize": {"4": 19, "5": 19, "6": 5},
    "byCategory": {"content-film": 2, "software": 41},
    "conflictQuestionCounts": {"ai-best-general": 41, "film-animated-best-general": 2},
    "brandFrequency": {
        "Midjourney": 37, "ChatGPT": 27, "Claude": 27, "Google Gemini": 26,
        "Perplexity AI": 25, "Grok": 20, "DeepSeek": 18, "Microsoft Copilot": 13,
        "마당을 나온 암탉": 2, "코코": 2, "늑대아이": 2,
        "너의 이름은. (2016년 애니메이션 영화)": 1, "센과 치히로의 행방불명": 1,
    },
}

TIERS = {4: "입문", 5: "중급", 6: "상급"}

# 표시용 노드 라벨: GenRank 엔티티 표시명을 화면에 맞게 줄인 것 (원래 이름은 name에 유지)
LABEL_OVERRIDES = {
    "너의 이름은. (2016년 애니메이션 영화)": "너의 이름은.",
    "젤다의 전설: 브레스 오브 더 와일드": "젤다: 브레스 오브 더 와일드",
    "젤다의 전설: 왕국의 눈물": "젤다: 왕국의 눈물",
    "Aestura Atobarrier 365 Cream": "Aestura 아토배리어",
    "에스트라 더마 UV365 장벽수분 무기자차 선크림": "에스트라 UV365 선크림",
    "닥터지 그린 마일드 업 선 플러스": "닥터지 그린 마일드 선",
    "구달 맑은 어성초 진정 수분 선크림": "구달 어성초 선크림",
    "라운드랩 자작나무 수분 선크림": "라운드랩 자작나무 선",
}

# SVG 노드 안에서 줄바꿈할 단위 (한국어는 의미 단위로, 라틴 문자는 단어 단위로)
LABEL_LINES = {
    "마당을 나온 암탉": ["마당을 나온", "암탉"],
    "코코": ["코코"],
    "너의 이름은. (2016년 애니메이션 영화)": ["너의 이름은."],
    "늑대아이": ["늑대아이"],
    "센과 치히로의 행방불명": ["센과 치히로의", "행방불명"],
    "DeepSeek": ["DeepSeek"],
    "ChatGPT": ["ChatGPT"],
    "Claude": ["Claude"],
    "Midjourney": ["Midjourney"],
    "Grok": ["Grok"],
    "Google Gemini": ["Google", "Gemini"],
    "Microsoft Copilot": ["Microsoft", "Copilot"],
    "Perplexity AI": ["Perplexity", "AI"],
    # content-gaming
    "The Witcher 3: Wild Hunt": ["The Witcher 3", "Wild Hunt"],
    "Baldur's Gate 3": ["Baldur's", "Gate 3"],
    "Stardew Valley": ["Stardew", "Valley"],
    "Disco Elysium": ["Disco", "Elysium"],
    "레드 데드 리뎀션 2": ["레드 데드", "리뎀션 2"],
    "리그 오브 레전드": ["리그 오브", "레전드"],
    "젤다의 전설: 브레스 오브 더 와일드": ["젤다: 브레스", "오브 더 와일드"],
    "젤다의 전설: 왕국의 눈물": ["젤다: 왕국의", "눈물"],
    # content-tv
    "Queen of Tears": ["Queen of", "Tears"],
    "천천히 강렬하게": ["천천히", "강렬하게"],
    # products-beauty
    "La Roche-Posay": ["La", "Roche-Posay"],
    "Aestura Atobarrier 365 Cream": ["Aestura", "아토배리어"],
    "에스트라 더마 UV365 장벽수분 무기자차 선크림": ["에스트라", "UV365 선크림"],
    "닥터지 그린 마일드 업 선 플러스": ["닥터지 그린", "마일드 선"],
    "구달 맑은 어성초 진정 수분 선크림": ["구달 어성초", "선크림"],
    "라운드랩 자작나무 수분 선크림": ["라운드랩", "자작나무 선"],
}

# 표시용 질문 배지 (질문 원문 text는 그대로 두고, 원 위의 2줄짜리 작은 표찰만 줄임)
# 값이 없으면 split_lines_balanced()가 원문을 두 줄로 나눠 쓴다.
QUESTION_BADGES = {
    "animated-movies-all-ages-ko": ["온 가족", "애니메이션"],
    "film-animated-best-general": ["어른이 보는", "애니메이션"],
    "film-animated-best-general-2": ["일본 극장판", "애니메이션"],
    "film-animated-best-general-3": ["한국", "애니메이션 영화"],
    "ai-best-general": ["많이 쓰는", "AI 서비스"],
    "ai-assistants-best-general": ["한국어 잘하는", "AI 챗봇"],
    "ai-assistants-best-general-2": ["무료 AI", "챗봇"],
    "ai-assistants-best-general-4": ["스마트폰", "AI 비서"],
    "ai-assistants-businesses-ko": ["기업용", "AI 어시스턴트"],
    "ai-art-tools-professional-designers-ko": ["디자이너용", "AI 아트 도구"],
    # content-gaming
    "console-exclusives-must-play-titles-ko": ["꼭 해봐야 할", "콘솔 독점작"],
    "console-games-all-time-ko": ["역대 최고의", "콘솔 게임"],
    "console-games-newcomers-ko": ["입문자용", "콘솔 게임"],
    "gaming-console-best-general": ["콘솔 파티", "게임"],
    "gaming-console-best-general-2": ["올해 콘솔", "게임"],
    "pc-games-all-time-ko": ["역대 최고의", "PC 게임"],
    "pc-games-newcomers-ko": ["입문자용", "PC 게임"],
    "gaming-pc-best-general": ["PC방 인기", "게임 순위"],
    "gaming-pc-best-general-2": ["친구랑 하기", "PC 게임"],
    "gaming-pc-best-general-4": ["스토리 좋은", "PC 게임"],
    "games-considered-must-play-classics-ko": ["꼭 해봐야 할", "명작 게임"],
    "gaming-best-general": ["요즘 재밌는", "게임"],
    # content-tv
    "k-dramas-popular-globally-ko": ["글로벌 인기", "K-드라마"],
    "korean-dramas-all-time-ko": ["역대 최고의", "한국 드라마"],
    "tv-kdramas-best-general": ["밤새 정주행", "한국 드라마"],
    "tv-kdramas-best-general-2": ["설레는 로코", "드라마"],
    "tv-kdramas-best-general-3": ["몰입감 있는", "한국 스릴러"],
    "tv-kdramas-best-general-4": ["재밌는 사극", "드라마"],
    "tv-kdramas-best-general-5": ["요즘 방영 중", "드라마"],
    "tv-kdramas-best-general-6": ["힐링되는", "드라마"],
    "drama-series-all-time-ko": ["역대 최고의", "드라마 시리즈"],
    "tv-series-all-time-ko": ["역대 최고의", "TV 시리즈"],
    "tv-best-general": ["요즘 OTT", "볼 만한 시리즈"],
    # content-music
    "music-kpop-best-general": ["요즘 인기", "걸그룹"],
    "music-kpop-best-general-2": ["요즘 인기", "보이그룹"],
    "music-kpop-best-general-3": ["역대 레전드", "아이돌 그룹"],
    "music-kpop-best-general-4": ["라이브 잘하는", "아이돌"],
    "music-kpop-best-general-5": ["인기 케이팝", "솔로 가수"],
    "music-kpop-best-general-6": ["올해 데뷔", "신인 아이돌"],
    "popular-k-pop-artists-ko": ["가장 인기 있는", "케이팝 아티스트"],
    "k-pop-groups-influential-globally-ko": ["글로벌 인기", "케이팝 그룹"],
    "music-best-general": ["역대 최고의", "한국 가수"],
    "music-best-general-2": ["요즘 가장", "인기 가수"],
    "music-ballad-best-general-2": ["요즘 인기", "발라드 가수"],
    # products-beauty
    "skincare-products-deliver-results-budget-ko": ["가성비 좋은", "스킨케어"],
    "skincare-products-sensitive-skin-ko": ["민감성 피부", "스킨케어"],
    "sunscreens-ko": ["가장 좋은", "선크림"],
    "sunscreens-offer-value-money-ko": ["가성비 좋은", "선크림"],
    "sunscreens-sensitive-skin-ko": ["민감성 피부", "선크림"],
    "beauty-serum-best-general": ["잡티엔 비타민C", "세럼"],
    "beauty-serum-best-general-2": ["레티놀 입문", "세럼"],
    "beauty-serum-best-general-3": ["미백 기능성", "앰플"],
    "beauty-serum-best-general-4": ["피부 탄력", "앰플"],
    "beauty-serum-best-general-5": ["피부 장벽", "세럼"],
    "beauty-moisturizer-best-general": ["건성 피부", "수분크림"],
    "beauty-derma-best-general": ["더마 화장품", "브랜드"],
}


# ----------------------------------------------------------------- graph input
def norm_name(s: str) -> str:
    return unicodedata.normalize("NFC", s).replace(" ", "").strip().lower()


def list_raw_dirs(paths):
    return [p for p in paths if p.is_dir()]


def find_raw(raw_dirs, filename):
    """여러 raw 디렉터리에서 파일 하나를 찾는다. 뒤에 준 디렉터리(최신)를 먼저 본다."""
    for d in reversed(raw_dirs):
        p = d / filename
        if p.exists():
            return p
    return None


def read_raw_json(raw_dirs, filename):
    p = find_raw(raw_dirs, filename)
    if p is None:
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def detect_latest_week(raw_dirs):
    """runs_*.json 중 national·ko·completed 최신 주. 없으면 None."""
    weeks = []
    for d in raw_dirs:
        for f in sorted(d.glob("runs_*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            for r in data.get("runs", []):
                if r.get("status") == "completed" and r.get("scope", "national") == "national" \
                        and r.get("language") in ("ko", None) and r.get("week_start"):
                    weeks.append(r["week_start"])
    return max(weeks) if weeks else None


def select_questions(raw_dirs, key: str):
    """규칙 ② weeks_measured >= 1 문항 필터. active를 slug 오름차순으로 정렬해 최대 12개.
    오프라인 원시 파일(qresults_<slug>.json)이 있는 문항만 사용한다."""
    d = read_raw_json(raw_dirs, f"questions_{key}.json")
    if d is None:
        return {"slugs": [], "questions": [], "dropped_unmeasured": [], "skipped_no_raw": []}
    active = [q for q in d["questions"] if q.get("status") == "active"]
    active.sort(key=lambda q: q["slug"])
    measured = [q for q in active if (q.get("weeks_measured") or 0) >= 1]
    dropped_unmeasured = [q["slug"] for q in active[:12] if (q.get("weeks_measured") or 0) < 1]
    usable = []
    skipped_no_raw = []
    for q in measured:
        if find_raw(raw_dirs, f"qresults_{q['slug']}.json") is not None:
            usable.append(q)
        else:
            skipped_no_raw.append(q["slug"])
        if len(usable) >= 12:
            break
    return {
        "slugs": [q["slug"] for q in usable],
        "questions": usable,
        "dropped_unmeasured": dropped_unmeasured,
        "skipped_no_raw": skipped_no_raw,
    }


def load_graph(raw_dirs, week: str, slugs):
    """단일 답변 안에서만 브랜드 쌍을 만든다(같은 측정 주·status ok)."""
    evidence = collections.defaultdict(lambda: collections.defaultdict(list))
    names = {}
    slug_of = {}
    categories_of = {}
    texts = {}
    slug_weeks = {}
    methodology = None
    for slug in slugs:
        d = read_raw_json(raw_dirs, f"qresults_{slug}.json")
        if d is None:
            continue
        q = d.get("question", {})
        if d.get("week_start") != week or q.get("status") != "active":
            continue
        if methodology is None:
            methodology = d.get("methodology_version")
        tags = q.get("categories") or []
        slug_weeks[slug] = d.get("week_start")
        texts[slug] = q.get("text")
        categories_of[slug] = tags
        for e in d.get("entities", []):
            slug_of[e["id"]] = e.get("slug")
        for r in d.get("responses", []):
            if r.get("status") != "ok" or r.get("week_start") != week:
                continue
            ids = {}
            for e in r.get("entities", []):
                ids[e["id"]] = e["name"]
                names[e["id"]] = e["name"]
                slug_of.setdefault(e["id"], e.get("slug"))
            if not ids:
                continue
            by_name = collections.defaultdict(list)
            for i, n in ids.items():
                by_name[norm_name(n)].append(i)
            bad = {i for v in by_name.values() if len(v) > 1 for i in v}
            if bad:
                ids = {i: n for i, n in ids.items() if i not in bad}
            if not ids:
                continue
            uid = sorted(ids)
            for a, b in itertools.combinations(uid, 2):
                evidence[frozenset((a, b))][slug].append(r.get("model_id"))
    return {
        "evidence": evidence,
        "names": names,
        "slug_of": slug_of,
        "categories_of": categories_of,
        "texts": texts,
        "slug_weeks": slug_weeks,
        "methodology": methodology,
    }


def graph_stats(evidence):
    deg = collections.Counter()
    wdeg = collections.Counter()
    for pair, by_slug in evidence.items():
        a, b = tuple(pair)
        deg[a] += 1
        deg[b] += 1
        w = sum(len(v) for v in by_slug.values())
        wdeg[a] += w
        wdeg[b] += w
    return {"deg": deg, "wdeg": wdeg, "nodes": set(deg)}


def select_candidates_wdeg12(evidence, stats, limit=12):
    """규칙 ① wdeg12: 공동 언급 답변 수 내림차순, 동률은 엔티티 ID 순."""
    ge2 = [n for n in stats["nodes"] if stats["deg"][n] >= 2]
    return sorted(ge2, key=lambda n: (-stats["wdeg"][n], n))[:limit]


# ------------------------------------------------------------- ring evaluation
def max_matching_size(gsets):
    match_q = {}

    def aug(i, seen):
        for q in gsets[i]:
            if q in seen:
                continue
            seen.add(q)
            if q not in match_q or aug(match_q[q], seen):
                match_q[q] = i
                return True
        return False

    return sum(1 for i in range(len(gsets)) if aug(i, set()))


def all_perfect_assignments(gsets, limit=10000):
    n = len(gsets)
    used = set()
    cur = {}
    out = []

    def rec(i):
        if len(out) >= limit:
            return
        if i == n:
            out.append(dict(cur))
            return
        for q in sorted(gsets[i]):
            if q in used:
                continue
            used.add(q)
            cur[i] = q
            rec(i + 1)
            used.remove(q)
            del cur[i]

    rec(0)
    return out


def minimal_deficient(gsets):
    """Hall 위반 최소집합: len(union) < len(gaps) 이고 진부분집합은 정상인 집합들."""
    n = len(gsets)
    viol = []
    for r in range(1, n + 1):
        for s in itertools.combinations(range(n), r):
            u = set().union(*[gsets[i] for i in s])
            if len(u) < len(s):
                viol.append((s, frozenset(u)))
    minimal = []
    for s, u in viol:
        if any(
            len(set().union(*[gsets[i] for i in sub])) < len(sub)
            for r in range(1, len(s))
            for sub in itertools.combinations(s, r)
        ):
            continue
        minimal.append((s, u))
    return minimal


def swap_pair(seq, i, j):
    arr = list(seq)
    arr[i], arr[j] = arr[j], arr[i]
    return tuple(arr)


def dihedral_classes(subset):
    """노드 집합(정렬 튜플)의 회전·반전 동치류 대표 (n-1)!/2개. 첫 원소=최소."""
    first = subset[0]
    out = []
    seen = set()
    for perm in itertools.permutations(subset[1:]):
        ring = (first,) + perm
        rev = (first,) + tuple(reversed(perm))
        if rev in seen:
            continue
        seen.add(ring)
        out.append(ring)
    return out


def dihedral_variants(seq):
    n = len(seq)
    out = []
    for r in range(n):
        rot = seq[r:] + seq[:r]
        out.append(rot)
        out.append(tuple(reversed(rot)))
    return out


def transposition_distance(a, b):
    """자리 교환(transposition) 최소 횟수: n - 순환 수."""
    pos = {x: i for i, x in enumerate(b)}
    pi = [pos[x] for x in a]
    seen = [False] * len(a)
    cycles = 0
    for i in range(len(a)):
        if not seen[i]:
            cycles += 1
            j = i
            while not seen[j]:
                seen[j] = True
                j = pi[j]
    return len(a) - cycles


def eval_ring(seq, evidence):
    n = len(seq)
    gsets = []
    for i in range(n):
        a, b = seq[i], seq[(i + 1) % n]
        s = frozenset(evidence.get(frozenset((a, b)), {}).keys())
        gsets.append(s)
    empty = [i for i, g in enumerate(gsets) if not g]
    return {"gsets": tuple(gsets), "matching": max_matching_size(tuple(gsets)), "empty": empty}


def is_simple_state(mins):
    return len(mins) == 1 and len(mins[0][0]) == 2 and len(mins[0][1]) == 1


def clean_level(mins):
    """초기 배치의 충돌 구조가 화면에 읽히는 수준인지: 0=1곳(2틈·1질문) · 1=1곳 · 2=2곳 · 3=3곳(각 단일 질문) · 99=복잡."""
    if len(mins) == 1 and len(mins[0][0]) == 2 and len(mins[0][1]) == 1:
        return 0
    if len(mins) == 1:
        return 1
    if len(mins) <= 3 and all(len(u) == 1 for s, u in mins):
        return 2 if len(mins) == 2 else 3
    return 99


def bfs_shortest_path(start, n, evidence):
    """start 배치에서 완성 배치까지의 최소 자리 교환 경로 [[i,j], ...] (BFS 전수)."""
    start = tuple(start)

    def complete(seq):
        return eval_ring(seq, evidence)["matching"] == n

    if complete(start):
        return []
    q = collections.deque([start])
    parent = {start: None}
    while q:
        cur = q.popleft()
        for i in range(n):
            for j in range(i + 1, n):
                nxt = swap_pair(cur, i, j)
                if nxt in parent:
                    continue
                parent[nxt] = (cur, (i, j))
                if complete(nxt):
                    path = []
                    s = nxt
                    while parent[s] is not None:
                        prev, mv = parent[s]
                        path.append([mv[0], mv[1]])
                        s = prev
                    path.reverse()
                    return path
                q.append(nxt)
    return None


def bfs_distance(start, n, gsets_of):
    """독립 검증용: start에서 완성까지 최소 교환 수 (BFS 전수)."""
    start = tuple(start)
    if max_matching_size(gsets_of(start)) == n:
        return 0
    seen = {start}
    q = collections.deque([(start, 0)])
    while q:
        cur, d = q.popleft()
        if d >= n - 1:
            continue
        for i in range(n):
            for j in range(i + 1, n):
                nxt = swap_pair(cur, i, j)
                if nxt in seen:
                    continue
                if max_matching_size(gsets_of(nxt)) == n:
                    return d + 1
                seen.add(nxt)
                q.append((nxt, d + 1))
    return None


# ------------------------------------------------------------- noise filters
# 규칙 ⑤-a: 부모 브랜드·제품명 포함관계 중복 (정규화 문자열 포함 또는 토큰 부분집합)
# 규칙 ⑤-b: content-tv 에서 OTT 플랫폼과 개별 작품 혼재 금지
OTT_PLATFORM_NAMES = {
    "디즈니+", "tving", "wavve", "넷플릭스", "쿠팡플레이", "왓챠", "watcha",
    "티빙", "appletv+", "appletv", "프라임비디오", "primevideo", "disney+",
}


def _tokens(name: str):
    t = unicodedata.normalize("NFC", name).lower()
    t = re.sub(r"[^0-9a-z\uac00-\ud7a3+]+", " ", t)
    return {w for w in t.split() if w}


def _compact(name: str) -> str:
    t = unicodedata.normalize("NFC", name).lower()
    return re.sub(r"[^0-9a-z\uac00-\ud7a3+]+", "", t)


def _dup_string_pair(a: str, b: str) -> bool:
    ca, cb = _compact(a), _compact(b)
    if ca and cb and ca != cb and (ca in cb or cb in ca):
        return True
    ta, tb = _tokens(a), _tokens(b)
    if ta and tb and ta != tb and (ta <= tb or tb <= ta):
        return True
    return False


def is_duplicate_pair(variants_a, variants_b) -> bool:
    for a in variants_a:
        for b in variants_b:
            if _dup_string_pair(a, b):
                return True
    return False


def is_ott_platform(name: str) -> bool:
    return _compact(name) in OTT_PLATFORM_NAMES


def subset_noise_reason(key, names, labels=None):
    """노드 집합이 노이즈 규칙을 어기면 (reason_key, detail), 아니면 None."""
    labels = labels or names
    variants = [[names[i], labels[i]] for i in range(len(names))]
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            if is_duplicate_pair(variants[i], variants[j]):
                return ("duplicate", f"{names[i]} ↔ {names[j]}")
    if key == "content-tv":
        flags = [is_ott_platform(n) for n in names]
        if any(flags) and not all(flags):
            return ("tvMix", "OTT 플랫폼과 개별 작품이 한 원에 섞임")
    return None


# ------------------------------------------------------------- puzzle search
MIN_SWAPS_RULE = {4: (1, 1), 5: (2, 3), 6: (2, 3)}  # (최소, 최대) 허용


def state_pref(n, d, level, matching, ring):
    """같은 노드 집합의 초기 배치 후보 중 하나를 고르는 우선순위(작을수록 좋음)."""
    if n == 4:
        return (level, 0 if matching == n - 1 else 1, ring)
    if n == 5:
        return (abs(d - 2), level, ring)  # 중급: 2수 우선, 3수 허용
    return (-d, level, ring)               # 상급: 3수 우선, 2수 허용


def primary_conflict_slug(mins):
    ordered = sorted(mins, key=lambda su: (len(su[0]), tuple(su[0])))
    for s, u in ordered:
        if len(s) == 2 and len(u) == 1:
            return sorted(u)[0]
    s, u = ordered[0]
    if len(u) == 1:
        return sorted(u)[0]
    return "+".join(sorted(u))


def search_category(key, graph, cands, noise_filter=True):
    """한 카테고리: 4·5·6칸 모든 노드 부분집합 × 원형 배치를 전수 평가해
    조건(난이도 minSwaps·노이즈)을 만족하는 초기 배치 후보를 노드 집합당 1개 고른다."""
    ev = graph["evidence"]
    names = graph["names"]
    c = sorted(cands)
    stats = {
        "subsetsTotal": 0,
        "subsetsNoiseRejected": 0,
        "noiseReasons": {"duplicate": 0, "tvMix": 0},
        "noiseExamples": [],
        "subsetsWithComplete": 0,
        "statesEvaluated": 0,
        "statesByDistance": {},
        "statesBySizeDistance": {},
        "allowedSubsetsBySize": {},
    }
    out = []
    for n in (4, 5, 6):
        allowed_n = 0
        lo, hi = MIN_SWAPS_RULE[n]
        for S in itertools.combinations(c, n):
            stats["subsetsTotal"] += 1
            nm = [names[x] for x in S]
            lb = [LABEL_OVERRIDES.get(x, x) for x in nm]
            reason = subset_noise_reason(key, nm, lb) if noise_filter else None
            if reason is not None:
                stats["subsetsNoiseRejected"] += 1
                stats["noiseReasons"][reason[0]] = stats["noiseReasons"].get(reason[0], 0) + 1
                if len(stats["noiseExamples"]) < 3:
                    stats["noiseExamples"].append(reason[1])
                continue
            classes = dihedral_classes(S)
            complete = []
            states = []
            for ring in classes:
                r = eval_ring(ring, ev)
                if r["empty"]:
                    continue
                if r["matching"] == n:
                    complete.append(ring)
                else:
                    states.append((ring, r))
            if not complete:
                continue
            stats["subsetsWithComplete"] += 1
            comp_dih = set()
            for ring in complete:
                comp_dih.update(dihedral_variants(ring))
            scored = []
            for ring, r in states:
                mins = minimal_deficient(r["gsets"])
                d = min(transposition_distance(ring, b) for b in comp_dih)
                stats["statesEvaluated"] += 1
                stats["statesByDistance"][str(d)] = stats["statesByDistance"].get(str(d), 0) + 1
                sd = stats["statesBySizeDistance"].setdefault(str(n), {})
                sd[str(d)] = sd.get(str(d), 0) + 1
                if not (lo <= d <= hi):
                    continue
                lvl = clean_level(mins)
                if lvl > 3:
                    continue  # 4곳 이상 겹침이나 복수 질문 충돌이 엉킨 초기 배치는 쓰지 않는다
                scored.append((state_pref(n, d, lvl, r["matching"], ring),
                               ring, r, mins, d, lvl))
            if not scored:
                continue
            scored.sort(key=lambda x: x[0])
            _, ring, r, mins, d, lvl = scored[0]
            path = bfs_shortest_path(ring, n, ev)
            if path is None or len(path) != d:
                raise RuntimeError(f"[{key}] BFS 해법 길이 불일치: d={d} path={path} ring={ring}")
            first_moves = 0
            for i in range(n):
                for j in range(i + 1, n):
                    nb = swap_pair(ring, i, j)
                    if min(transposition_distance(nb, b) for b in comp_dih) == d - 1:
                        first_moves += 1
            out.append({
                "N": n,
                "S": S,
                "ring": ring,
                "start": [S.index(x) for x in ring],
                "minSwaps": d,
                "solution": [[int(a), int(b)] for a, b in path],
                "firstMoves": first_moves,
                "simple": is_simple_state(mins),
                "conflictLevel": lvl,
                "matching": r["matching"],
                "conflictSlug": primary_conflict_slug(mins),
                "completeArrangements": len(complete),
                "universe": math.factorial(n - 1) // 2,
            })
            allowed_n += 1
        stats["allowedSubsetsBySize"][str(n)] = allowed_n
    return {"candidates": out, "stats": stats}


# ---------------------------------------------------------- diversity selection
def hardness_key(p):
    """다양성 캡 안에서 '어려운 판'을 먼저 남기는 정렬 키."""
    if p["size"] == 5:
        return (abs(p["minSwaps"] - 2), p["firstMoves"], _label_key(p))
    return (-p["minSwaps"], p["firstMoves"], _label_key(p))


def select_diverse(found, cap):
    """규칙 ④-a: 카테고리 안에서 (충돌 질문, 칸수)별 균형 선별."""
    buckets = collections.defaultdict(list)
    for p in found:
        buckets[(p["conflictSlug"], p["size"])].append(p)
    for k in buckets:
        buckets[k].sort(key=hardness_key)
        buckets[k] = buckets[k][: cap["perConflictSize"]]

    by_conflict = collections.defaultdict(dict)
    for (conflict, n), items in buckets.items():
        by_conflict[conflict][n] = list(items)
    chosen = []
    for conflict in sorted(by_conflict):
        byn = by_conflict[conflict]
        sizes = sorted(byn)
        idx = {s: 0 for s in sizes}
        picked = []
        while len(picked) < cap["perConflictTotal"]:
            added = False
            for s in sizes:
                if idx[s] < len(byn[s]) and len(picked) < cap["perConflictTotal"]:
                    picked.append(byn[s][idx[s]])
                    idx[s] += 1
                    added = True
            if not added:
                break
        chosen.extend(picked)

    if len(chosen) > cap["perCategoryTotal"]:
        byc = collections.defaultdict(list)
        for p in chosen:
            byc[p["conflictSlug"]].append(p)
        for c in byc:
            groups = collections.defaultdict(list)
            for p in byc[c]:
                groups[p["size"]].append(p)
            mixed = []
            sizes = sorted(groups)
            i = 0
            while any(groups[s] for s in sizes):
                s = sizes[i % len(sizes)]
                if groups[s]:
                    mixed.append(groups[s].pop(0))
                i += 1
            byc[c] = mixed
        picked = []
        keys = sorted(byc)
        while len(picked) < cap["perCategoryTotal"] and any(byc.values()):
            for c in keys:
                if byc[c] and len(picked) < cap["perCategoryTotal"]:
                    picked.append(byc[c].pop(0))
        chosen = picked
    return chosen


def _label_key(p):
    return tuple(n["label"] for n in p["nodes"])


def group_by_conflict(items):
    byc = collections.defaultdict(list)
    for p in items:
        byc[p["conflictSlug"]].append(p)
    for c in byc:
        byc[c].sort(key=hardness_key)
    return byc


def select_featured(puzzles, cap):
    """규칙 ④-b: 대표 판 — 카테고리·충돌 질문별 상한, 칸수·카테고리 라운드로빈."""
    chosen = []
    chosen_ids = set()
    used_conf = collections.Counter()
    used_cat = collections.Counter()
    for _round in range(6):
        for size in (4, 5, 6):
            for key in CATEGORY_ORDER:
                if len(chosen) >= cap["featuredTotal"]:
                    return chosen
                if used_cat[key] >= cap["featuredPerCategory"]:
                    continue
                pool = [p for p in puzzles if p["key"] == key and p["size"] == size and p["id"] not in chosen_ids]
                if not pool:
                    continue
                fresh = [p for p in pool if used_conf[p["conflictSlug"]] == 0]
                if fresh:
                    pick = sorted(fresh, key=hardness_key)[0]
                else:
                    allowed = [p for p in pool if used_conf[p["conflictSlug"]] < cap["featuredPerConflict"]]
                    if not allowed:
                        continue
                    least = min(used_conf[p["conflictSlug"]] for p in allowed)
                    pick = sorted([p for p in allowed if used_conf[p["conflictSlug"]] == least],
                                  key=hardness_key)[0]
                chosen.append(pick)
                chosen_ids.add(pick["id"])
                used_conf[pick["conflictSlug"]] += 1
                used_cat[key] += 1
    return chosen


def exposure_order(puzzles, featured_list):
    """규칙 ④-c: 칸수별 노출 순 — 대표 먼저, 그 다음 카테고리 라운드로빈(같은 충돌 질문 연속 방지)."""
    featured_rank = {p["id"]: i for i, p in enumerate(featured_list)}
    result = []
    for size in (4, 5, 6):
        ps = [p for p in puzzles if p["size"] == size]
        feats = sorted([p for p in ps if p["id"] in featured_rank], key=lambda p: featured_rank[p["id"]])
        result.extend(feats)
        rest = [p for p in ps if p["id"] not in featured_rank]
        queues = {}
        for key in CATEGORY_ORDER:
            byc = group_by_conflict([p for p in rest if p["key"] == key])
            if not byc:
                continue
            q = []
            keys = sorted(byc)
            while any(byc.values()):
                for c in keys:
                    if byc[c]:
                        q.append(byc[c].pop(0))
            queues[key] = q
        prev_conf = feats[-1]["conflictSlug"] if feats else None
        while any(queues.values()):
            for key in CATEGORY_ORDER:
                q = queues.get(key)
                if not q:
                    continue
                pick_idx = 0
                if q[0]["conflictSlug"] == prev_conf:
                    for i, p in enumerate(q):
                        if p["conflictSlug"] != prev_conf:
                            pick_idx = i
                            break
                p = q.pop(pick_idx)
                result.append(p)
                prev_conf = p["conflictSlug"]
    return result


def base_sort_key(p):
    return (p["size"], hardness_key(p)[0], p["firstMoves"],
            CATEGORY_ORDER.index(p["key"]), p["conflictSlug"], tuple(n["label"] for n in p["nodes"]))


def assemble(records_by_key, cap, no_caps=False):
    """카테고리별 후보 레코드 → 캡 선별 → 대표 선별 → 노출 순 → ID 부여."""
    selected = {}
    for key, found in records_by_key.items():
        chosen = found if no_caps else select_diverse(found, cap)
        selected[key] = chosen
    allp = [p for key in CATEGORY_ORDER if key in selected for p in selected[key]]
    allp.sort(key=base_sort_key)
    for p in allp:
        p.pop("_featured_tmp", None)
    counters = collections.Counter()
    for p in allp:
        prefix = f"{CATEGORY_CODES[p['key']]}-{p['size']}"
        counters[prefix] += 1
        p["id"] = f"{prefix}-{counters[prefix]:02d}"
    featured_list = [] if no_caps else select_featured(allp, cap)
    for p in featured_list:
        p["_featured_tmp"] = True
    ordered = exposure_order(allp, featured_list)
    counters = collections.Counter()
    for p in ordered:
        prefix = f"{CATEGORY_CODES[p['key']]}-{p['size']}"
        counters[prefix] += 1
        p["id"] = f"{prefix}-{counters[prefix]:02d}"
        p["featured"] = bool(p.pop("_featured_tmp", False))
        p["label"] = f"{p['tier']} {p['size']}칸 · " + " → ".join(
            p["nodes"][p["start"][pos]]["label"] for pos in range(p["size"]))
    return ordered


# --------------------------------------------------------------- public output
def estimate_em(line):
    em = 0.0
    for ch in line:
        if ch.isspace():
            em += 0.34
        elif "\uAC00" <= ch <= "\uD7A3" or "\u3131" <= ch <= "\u318E":
            em += 1.0
        elif "A" <= ch <= "Z":
            em += 0.68
        elif "a" <= ch <= "z" or ch.isdigit():
            em += 0.56
        else:
            em += 0.42
    return em


def split_lines(text, limit=7):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if cur and len(trial) > limit:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines[:2]


def split_lines_balanced(text, max_em=9.0):
    t = (text or "").strip().rstrip("?.!？。")
    words = t.split()
    if not words:
        return None
    if len(words) == 1:
        return [words[0]] if estimate_em(words[0]) <= max_em else None
    best = None
    for k in range(1, len(words)):
        a = " ".join(words[:k])
        b = " ".join(words[k:])
        ea, eb = estimate_em(a), estimate_em(b)
        if ea <= max_em and eb <= max_em:
            score = max(ea, eb) + 0.01 * abs(ea - eb)
            if best is None or score < best[0]:
                best = (score, [a, b])
    return best[1] if best else None


def site_url(kind: str, ident: str) -> str:
    return f"{PUBLIC_SITE}/{SITE_LOCALE}/{kind}/{urllib.parse.quote(ident, safe='-')}"


def build_puzzle_record(raw, key, cat_name, graph, week):
    ev = graph["evidence"]
    names = graph["names"]
    S = raw["S"]
    n = raw["N"]
    start = raw["start"]

    def label_of(name):
        return LABEL_OVERRIDES.get(name, name)

    nodes = []
    for x in S:
        nm = names[x]
        slug = graph["slug_of"].get(x)
        nodes.append({
            "name": nm,
            "label": label_of(nm),
            "lines": LABEL_LINES.get(nm) or [label_of(nm)],
            "slug": slug,
            "url": site_url("e", slug) if slug else None,
        })

    edges = []
    for i, j in itertools.combinations(range(n), 2):
        by = ev.get(frozenset((S[i], S[j])))
        if not by:
            continue
        edges.append({
            "a": i,
            "b": j,
            "slugs": sorted(by.keys()),
            "support": {s: len(by[s]) for s in sorted(by.keys())},
        })

    gsets0 = []
    initial_gaps = []
    for i in range(n):
        a = start[i]
        b = start[(i + 1) % n]
        slugs = sorted(ev.get(frozenset((S[a], S[b])), {}).keys())
        gsets0.append(frozenset(slugs))
        initial_gaps.append({"i": i, "a": a, "b": b, "slugs": slugs})
    m0 = max_matching_size(tuple(gsets0))
    mins0 = minimal_deficient(tuple(gsets0))

    return {
        "key": key,
        "categoryName": cat_name,
        "categoryUrl": site_url("c", key),
        "size": n,
        "tier": TIERS[n],
        "weekStart": week,
        "start": list(start),
        "minSwaps": raw["minSwaps"],
        "solution": [list(x) for x in raw["solution"]],
        "firstMoves": raw["firstMoves"],
        "nodes": nodes,
        "edges": edges,
        "initial": {
            "matching": m0,
            "gaps": initial_gaps,
            "conflict": [{"gaps": list(s), "slugs": sorted(u)} for s, u in mins0],
        },
        "universe": raw["universe"],
        "completeArrangements": raw["completeArrangements"],
    }


def make_records(key, cat_name, graph, candidates, week):
    out = []
    for c in candidates:
        rec = build_puzzle_record(c, key, cat_name, graph, week)
        rec["conflictSlug"] = c["conflictSlug"]
        rec["_ring"] = tuple(c["ring"])
        out.append(rec)
    return out


def apply_link_overrides(obj, replacements):
    """URL 문자열 치환(link_check.json 의 replacements). 전체 문자열에 정확 일치만."""
    if not replacements:
        return obj
    if isinstance(obj, dict):
        return {k: apply_link_overrides(v, replacements) for k, v in obj.items()}
    if isinstance(obj, list):
        return [apply_link_overrides(v, replacements) for v in obj]
    if isinstance(obj, str) and obj in replacements:
        return replacements[obj]
    return obj


def leak_scan(public_dir: Path, data: dict, raw_dirs):
    """키·원문 누출 자동 검사: 공개 디렉터리의 모든 텍스트 + 생성 데이터 + 모든 raw 발췌."""
    problems = []
    checked_files = []
    texts = {}
    for p in sorted(public_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".html", ".css", ".js", ".json", ".svg", ".txt", ".xml", ".webmanifest"}:
            t = p.read_text(encoding="utf-8", errors="replace")
            texts[str(p.relative_to(public_dir))] = t
            checked_files.append(str(p.relative_to(public_dir)))
    banned = [
        ("API 키 접두사", re.compile(r"grk_[A-Za-z0-9]")),
        ("Bearer 인증 헤더", re.compile(r"\bBearer\b")),
        ("Authorization 헤더", re.compile(r"\bAuthorization\b")),
        ("원문 답변 필드", re.compile(r'"(response_text|citations|raw_answer|answer_text)"')),
    ]
    for name, t in texts.items():
        for label, rx in banned:
            if rx.search(t):
                problems.append(f"{name}: {label} 패턴 발견")
    blob = json.dumps(data, ensure_ascii=False)
    snippets_checked = 0
    seen_files = set()
    for rd in raw_dirs:
        for f in sorted(rd.glob("qresults_*.json")):
            if f.name in seen_files:
                continue
            seen_files.add(f.name)
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            for r in d.get("responses", [])[:2]:
                raw_text = r.get("response_text") or ""
                snippet = re.sub(r"\s+", " ", raw_text).strip()[:60]
                if len(snippet) >= 20:
                    snippets_checked += 1
                    if snippet in blob:
                        problems.append(f"원문 답변 발췌 노출: {f.name} '{snippet[:24]}…'")
    long_strings = []
    longest_site_url = [0]
    forbidden_keys = {"response_text", "citations", "entities", "models", "responses", "raw"}

    def walk(obj, path="$"):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in forbidden_keys:
                    problems.append(f"금지 필드 {path}.{k}")
                walk(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for idx, v in enumerate(obj):
                walk(v, f"{path}[{idx}]")
        elif isinstance(obj, str):
            is_site_url = bool(re.match(r"^https://www\.genrank\.com(/|$)", obj))
            if is_site_url:
                longest_site_url[0] = max(longest_site_url[0], len(obj))
                if len(obj) > 200 and len(urllib.parse.unquote(obj)) > 140:
                    long_strings.append((path, len(obj)))
            elif len(obj) > 160:
                long_strings.append((path, len(obj)))
            if "grk_" in obj or "Bearer" in obj:
                problems.append(f"문자열 내 키/인증 패턴 {path}")

    walk(data)
    if long_strings:
        problems.append(f"160자 초과 문자열 {len(long_strings)}개: {long_strings[:3]}")
    if "api_probe" in blob or "qresults_" in blob or "raw_v2" in blob:
        problems.append("데이터에 원시 파일 경로/이름이 포함됨")
    return {
        "ok": not problems,
        "problems": problems,
        "files_checked": checked_files,
        "banned_patterns": [b[0] for b in banned],
        "raw_snippets_checked": snippets_checked,
        "max_string_len": max((len(v) for v in walk_strings(data) if not re.match(r"^https://www\.genrank\.com(/|$)", v)), default=0),
        "longest_site_url_chars": longest_site_url[0],
    }


def walk_strings(obj):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from walk_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_strings(v)
    elif isinstance(obj, str):
        yield obj


# ------------------------------------------------------------------ validation
def verify_output(data):
    """모든 판: start 순열 · 초기 틈 근거 · initial.conflict 일치 · 난이도 규칙 ·
    solution 경로(중간 미완성, 마지막 완성) · BFS 최소성 · 노이즈 규칙."""
    errors = []
    per_puzzle = []
    for p in data["puzzles"]:
        n = p["size"]
        pid = p["id"]
        adj = {}
        for e in p["edges"]:
            adj[(e["a"], e["b"])] = e["slugs"]
            adj[(e["b"], e["a"])] = e["slugs"]

        def gsets_of(arr):
            return tuple(frozenset(adj.get((arr[i], arr[(i + 1) % n]), [])) for i in range(n))

        if sorted(p["start"]) != list(range(n)):
            errors.append(f"{pid}: start 가 순열이 아님")
            continue
        g0 = gsets_of(p["start"])
        if any(not g for g in g0):
            errors.append(f"{pid}: 근거 없는 초기 틈")
        m0 = max_matching_size(g0)
        if m0 >= n:
            errors.append(f"{pid}: 초기 배치가 이미 완성")
        if m0 != p["initial"]["matching"]:
            errors.append(f"{pid}: initial.matching {p['initial']['matching']} != {m0}")
        mins0 = minimal_deficient(g0)
        conf = [{"gaps": sorted(s), "slugs": sorted(u)} for s, u in mins0]
        conf_stored = [{"gaps": sorted(c["gaps"]), "slugs": sorted(c["slugs"])} for c in p["initial"]["conflict"]]
        if conf != conf_stored:
            errors.append(f"{pid}: initial.conflict 불일치")
        if not conf_stored:
            errors.append(f"{pid}: 초기 충돌 없음")
        elif clean_level(mins0) > 3:
            errors.append(f"{pid}: 초기 충돌 구조가 복잡함(level {clean_level(mins0)})")
        ms = p["minSwaps"]
        if n == 4 and ms != 1:
            errors.append(f"{pid}: 입문 4칸 minSwaps {ms} != 1")
        if n == 5 and not (2 <= ms <= 3):
            errors.append(f"{pid}: 중급 5칸 minSwaps {ms} 가 2~3 이 아님")
        if n == 6 and not (2 <= ms <= 3):
            errors.append(f"{pid}: 상급 6칸 minSwaps {ms} 가 2~3 이 아님")
        sol = p["solution"]
        if len(sol) != ms:
            errors.append(f"{pid}: solution 길이 {len(sol)} != minSwaps {ms}")
        arr = list(p["start"])
        for k, (i, j) in enumerate(sol):
            if not (0 <= i < j < n):
                errors.append(f"{pid}: solution 교환 인덱스 오류 {i},{j}")
                break
            arr[i], arr[j] = arr[j], arr[i]
            mk = max_matching_size(gsets_of(arr))
            if k < len(sol) - 1 and mk == n:
                errors.append(f"{pid}: solution {k + 1}단계에서 이미 완성")
            if k == len(sol) - 1 and mk != n:
                errors.append(f"{pid}: solution 최종 매칭 {mk} < {n}")
        best = bfs_distance(p["start"], n, gsets_of)
        if best != ms:
            errors.append(f"{pid}: minSwaps {ms} != BFS 최소 {best}")
        names = [x["name"] for x in p["nodes"]]
        labels = [x["label"] for x in p["nodes"]]
        nr = subset_noise_reason(p["key"], names, labels)
        if nr:
            errors.append(f"{pid}: 노이즈 규칙 위반 {nr[0]} ({nr[1]})")
        per_puzzle.append({"id": pid, "size": n, "minSwaps": ms,
                           "initial_match": m0, "conflicts": len(conf_stored)})
    return {"ok": not errors, "errors": errors, "puzzles": per_puzzle}


# ------------------------------------------------------------------------ main
def main():
    import os

    base = Path(__file__).resolve().parent.parent  # mvp/
    probe_dir = base.parent / "api_probe"
    ap = argparse.ArgumentParser(description="〈딱 한 바퀴〉 오프라인 퍼즐 빌드 (v3)")
    ap.add_argument("--from-raw", nargs="+",
                    default=[str(probe_dir / "raw"), str(probe_dir / "raw_v2")],
                    help="원시 GenRank 응답 디렉터리 여러 개(뒤의 것이 최신)")
    ap.add_argument("--week", default=None, help="대상 측정 주 YYYY-MM-DD (기본: raw의 runs 최신 완료 주)")
    ap.add_argument("--out", default=str(base / "public" / "data" / "puzzles.json"))
    ap.add_argument("--no-caps", action="store_true", help="다양성 캡 없이 전체 판 출력(디버그)")
    ap.add_argument("--no-noise", action="store_true", help="노이즈 필터 끄기(디버그)")
    ap.add_argument("--link-check", default=str(base / "qa" / "link_check.json"),
                    help="링크 200 검사 결과의 replacements 를 URL 에 적용(있으면)")
    ap.add_argument("--skip-ssg", action="store_true", help="SSG 페이지·OG·sitemap 생성 생략")
    ap.add_argument("--base-url", default=os.environ.get("PUBLIC_BASE_URL", ""),
                    help="배포 기본 URL (canonical·og·sitemap 절대 URL). 없으면 상대 경로")
    args = ap.parse_args()

    raw_input = [Path(x).resolve() if not Path(x).is_absolute() else Path(x) for x in args.from_raw]
    raw_dirs = list_raw_dirs(raw_input)
    if not raw_dirs:
        sys.exit(f"raw 디렉터리를 찾을 수 없음: {args.from_raw}")
    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = (Path.cwd() / out_path).resolve()
    public_dir = out_path.parent.parent

    week = args.week or detect_latest_week(raw_dirs) or DEFAULT_WEEK
    print(f"[offline] week={week} · raw dirs={[str(d) for d in raw_dirs]}")

    category_meta = {}
    methodology = None
    for key in CATEGORY_ORDER:
        cd = read_raw_json(raw_dirs, f"category_{key}.json")
        if cd is None:
            continue
        cat = cd.get("category", {})
        category_meta[key] = {
            "name": cat.get("name_ko"),
            "latestWeek": (cd.get("rollup") or {}).get("latest_week"),
            "rawQuestionCount": cat.get("questions"),
        }

    per_category = {}
    dropped = []
    rule_log = []
    noise_on_records = {}
    noise_off_records = {}

    for key in CATEGORY_ORDER:
        meta = category_meta.get(key)
        if meta is None:
            continue
        sel = select_questions(raw_dirs, key)
        slugs = sel["slugs"]
        if meta.get("latestWeek") != week:
            dropped.append({"key": key, "name": meta.get("name"), "reason": f"측정 주 불일치({meta.get('latestWeek')})",
                            "puzzles": 0})
            continue
        if not slugs:
            dropped.append({"key": key, "name": meta.get("name"), "reason": "수집된 문항 없음", "puzzles": 0})
            continue
        graph = load_graph(raw_dirs, week, slugs)
        if methodology is None:
            methodology = graph["methodology"]
        stats = graph_stats(graph["evidence"])
        cands = select_candidates_wdeg12(graph["evidence"], stats)
        res_on = search_category(key, graph, cands, noise_filter=True)
        res_off = search_category(key, graph, cands, noise_filter=False)
        st = res_on["stats"]
        so = res_off["stats"]
        print(f"[{key}] 문항 {len(slugs)}개 · 후보 {len(cands)}개(wdeg12) · "
              f"부분집합 {st['subsetsTotal']}개 중 노이즈 제외 {st['subsetsNoiseRejected']}개"
              f"(중복 {st['noiseReasons']['duplicate']} · TV혼재 {st['noiseReasons']['tvMix']}) · "
              f"완성 원 보유 {st['subsetsWithComplete']}개 · 배치 상태 {st['statesEvaluated']}개 "
              f"거리분포 {dict(sorted(st['statesByDistance'].items(), key=lambda kv: int(kv[0])))} · "
              f"조건 충족(노이즈 후) {st['allowedSubsetsBySize']} → 노이즈 전 {so['allowedSubsetsBySize']}")
        rule_log.append({
            "key": key,
            "questionsUsed": len(slugs),
            "droppedUnmeasuredQuestions": sel["dropped_unmeasured"],
            "candidates": len(cands),
            "subsetsTotal": st["subsetsTotal"],
            "subsetsNoiseRejected": st["subsetsNoiseRejected"],
            "noiseReasons": st["noiseReasons"],
            "noiseExamples": st["noiseExamples"],
            "subsetsWithComplete": st["subsetsWithComplete"],
            "statesEvaluated": st["statesEvaluated"],
            "statesByDistance": st["statesByDistance"],
            "statesBySizeDistance": st["statesBySizeDistance"],
            "allowedSubsetsBySize": st["allowedSubsetsBySize"],
            "allowedSubsetsBySizeNoNoise": so["allowedSubsetsBySize"],
            "noiseFilterApplied": not args.no_noise,
        })
        if not res_on["candidates"]:
            dropped.append({
                "key": key, "name": meta.get("name"),
                "reason": "노이즈 필터·난이도(최소 교환 수) 규칙을 만족하는 초기 배치 0개",
                "puzzles": 0,
                "candidates": len(res_on["candidates"]),
                "allowedBySizeNoNoise": so["allowedSubsetsBySize"],
            })
            continue
        if args.no_noise:
            res_on, res_off = res_off, res_on
        noise_on_records[key] = make_records(key, meta["name"], graph, res_on["candidates"], week)
        noise_off_records[key] = make_records(key, meta["name"], graph, res_off["candidates"], week)
        per_category[key] = {"graph": graph, "meta": meta}

    if not noise_on_records:
        sys.exit("판이 하나도 만들어지지 않음")

    cap = DIVERSITY_CAP
    # 캡 선별 후 최종 레코드
    ordered = assemble(noise_on_records, cap, no_caps=args.no_caps)
    if args.no_caps:
        pass
    # 노이즈 제거 전 비교용
    ordered_no_noise = assemble({k: [dict(x) for x in v] for k, v in noise_off_records.items()}, cap,
                                no_caps=args.no_caps) if noise_off_records else []

    for r in rule_log:
        key = r["key"]
        recs = noise_on_records.get(key, [])
        final_n = sum(1 for p in ordered if p["key"] == key)
        r["selectedPuzzles"] = final_n
        r["selectedFromCandidates"] = len(recs)
        r["diversityCapApplied"] = final_n < len(recs)
        r["selectedNoNoise"] = sum(1 for p in ordered_no_noise if p["key"] == key)
        r["cap"] = cap

    # 질문 풀
    question_pool = {}
    question_category = {}
    question_slug_info = {}
    for p in ordered:
        graph = per_category[p["key"]]["graph"]
        for e in p["edges"]:
            for s in e["slugs"]:
                if s in question_pool:
                    continue
                qtext = graph["texts"].get(s)
                qcats = graph["categories_of"].get(s)
                if not qtext:
                    d = read_raw_json(raw_dirs, f"qresults_{s}.json")
                    qtext = d["question"]["text"]
                    qcats = d["question"].get("categories") or []
                question_pool[s] = qtext
                question_category[s] = (qcats or [None])[0]
                question_slug_info[s] = graph["slug_weeks"].get(s) or week

    field_order = ["id", "key", "categoryName", "categoryUrl", "size", "tier", "weekStart",
                   "featured", "label", "conflictSlug", "start", "minSwaps", "solution", "firstMoves",
                   "nodes", "edges", "initial", "universe", "completeArrangements"]
    puzzles_out = [{k: p[k] for k in field_order} for p in ordered]

    questions_out = {}
    badge_warnings = []
    for s in sorted(question_pool):
        if s in QUESTION_BADGES:
            lines = QUESTION_BADGES[s]
        else:
            lines = split_lines_balanced(question_pool[s])
            if lines is None:
                lines = split_lines(question_pool[s], limit=8)
                badge_warnings.append((s, question_pool[s], lines))
        questions_out[s] = {
            "slug": s,
            "text": question_pool[s],
            "badge": lines,
            "url": site_url("q", s),
            "categoryKey": question_category[s],
            "weekStart": question_slug_info[s],
        }

    brand_freq = collections.Counter()
    conflict_counts = collections.Counter()
    min_swaps_counts = collections.Counter()
    for p in puzzles_out:
        for n in p["nodes"]:
            brand_freq[n["name"]] += 1
        conflict_counts[p["conflictSlug"]] += 1
        min_swaps_counts[str(p["minSwaps"])] += 1

    categories_out = {}
    category_detail = {}
    for key in CATEGORY_ORDER:
        ps = [p for p in puzzles_out if p["key"] == key]
        if not ps:
            continue
        brands = {n["name"] for p in ps for n in p["nodes"]}
        cqs = sorted({p["conflictSlug"] for p in ps})
        ms = collections.Counter(str(p["minSwaps"]) for p in ps)
        categories_out[key] = {
            "key": key,
            "name": category_meta[key]["name"],
            "shortName": CATEGORY_SHORT.get(key, category_meta[key]["name"]),
            "code": CATEGORY_CODES.get(key, key[:2]),
            "url": site_url("c", key),
            "puzzleCount": len(ps),
            "featuredCount": sum(1 for p in ps if p["featured"]),
        }
        category_detail[key] = {
            "name": category_meta[key]["name"],
            "puzzles": len(ps),
            "featured": sum(1 for p in ps if p["featured"]),
            "brands": len(brands),
            "minSwaps": dict(sorted(ms.items(), key=lambda kv: int(kv[0]))),
            "conflictQuestionCounts": dict(sorted(collections.Counter(
                p["conflictSlug"] for p in ps).items(), key=lambda kv: (-kv[1], kv[0]))),
        }

    tiers = []
    for size in (4, 5, 6):
        ps = [p for p in puzzles_out if p["size"] == size]
        mss = sorted({p["minSwaps"] for p in ps})
        tiers.append({"size": size, "name": TIERS[size], "count": len(ps),
                      "minSwapsValues": mss,
                      "minSwaps": dict(sorted(collections.Counter(str(p["minSwaps"]) for p in ps).items(),
                                              key=lambda kv: int(kv[0])))})

    by_size = {str(t["size"]): t["count"] for t in tiers}
    by_key = {k: v["puzzleCount"] for k, v in categories_out.items()}
    before_puzzles = ordered_no_noise
    noise_summary_before = {
        "puzzles": len(before_puzzles),
        "categories": len({p["key"] for p in before_puzzles}),
        "featured": sum(1 for p in before_puzzles if p["featured"]),
        "brands": len({n["name"] for p in before_puzzles for n in p["nodes"]}),
        "byCategory": {k: sum(1 for p in before_puzzles if p["key"] == k) for k in by_key},
        "bySize": {str(s): sum(1 for p in before_puzzles if p["size"] == s) for s in (4, 5, 6)},
        "byMinSwaps": dict(sorted(collections.Counter(str(p["minSwaps"]) for p in before_puzzles).items(),
                                 key=lambda kv: int(kv[0]))),
    }
    after_diversity = {
        "snapshot": f"{week} 1차+2차(확장 수집) + 노이즈 필터 + 초기 스크램블",
        "puzzles": len(puzzles_out),
        "featured": sum(1 for p in puzzles_out if p["featured"]),
        "categories": len(categories_out),
        "brands": len(brand_freq),
        "conflictQuestions": len(conflict_counts),
        "questions": len(questions_out),
        "bySize": by_size,
        "byCategory": by_key,
        "byMinSwaps": dict(sorted(min_swaps_counts.items(), key=lambda kv: int(kv[0]))),
        "conflictQuestionCounts": dict(sorted(conflict_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        "brandFrequency": dict(sorted(brand_freq.items(), key=lambda kv: (-kv[1], kv[0]))),
        "perCategory": category_detail,
    }

    link_replacements = {}
    lc_path = Path(args.link_check)
    if lc_path.exists():
        try:
            lc = json.loads(lc_path.read_text(encoding="utf-8"))
            link_replacements = lc.get("replacements") or {}
        except Exception:
            link_replacements = {}

    data = {
        "meta": {
            "title": "딱 한 바퀴",
            "titleEn": "Close the Loop",
            "weekStart": week,
            "weekLabel": f"측정 주 {week} 시작 · KST",
            "methodologyVersion": methodology or "7.3",
            "source": {"label": "출처: GenRank.com", "url": PUBLIC_SITE},
            "api": "GenRank.com 공개 API v2 오프라인 스냅샷(1차 + 확장 수집)",
            "rules": [
                f"같은 측정 주({week})의 단일 답변 안에서 함께 나온 이름 쌍만 이웃으로 둔다.",
                "이웃 후보가 둘 미만인 이름을 제거하고, 공동 언급 답변 수 내림차순(동률 ID 순) 상위 12개(wdeg12)에서 4~6칸을 고른다.",
                "weeks_measured >= 1 인 active 문항만 쓰고, 완성 원이 0개인 카테고리 키는 자동 탈락시킨다.",
                "노이즈 필터: 부모 브랜드·제품명 포함관계 중복(정규화 문자열 포함·공통 토큰)과 TV 카테고리의 OTT 플랫폼·개별 작품 혼재를 막는다.",
                "난이도: 초기 배치를 섞어 최소 교환 수(minSwaps)로 검증한다. 입문 4칸=1수, 중급 5칸=2~3수(2수 우선), 상급 6칸=3수 우선(최소 2수).",
                "초기 배치의 충돌은 1~3곳 겹침(각 한 질문 충돌)으로 읽히는 배치만 쓴다. 4곳 이상이거나 여러 질문이 엉킨 배치는 제외한다.",
                "다양성 캡: 충돌 질문×칸수당 4판 · 충돌 질문당 12판 · 카테고리당 36판까지 균형 선별하고, 대표 판은 카테고리당 3판·충돌 질문당 2판·총 12판까지 고른다.",
            ],
            "counts": {
                "puzzles": len(puzzles_out),
                "featured": sum(1 for p in puzzles_out if p["featured"]),
                "questions": len(questions_out),
                "categories": len(categories_out),
                "brands": len(brand_freq),
                "conflictQuestions": len(conflict_counts),
                "bySize": by_size,
                "byCategory": by_key,
                "byMinSwaps": dict(sorted(min_swaps_counts.items(), key=lambda kv: int(kv[0]))),
            },
            "tiers": tiers,
            "categories": categories_out,
            "minSwapsRules": {
                "4": "minSwaps == 1 (입문 튜토리얼, 1수)",
                "5": "2 <= minSwaps <= 3 (중급, 2수 우선·3수 허용)",
                "6": "2 <= minSwaps <= 3 (상급, 3수 우선·최소 2수 보장)",
            },
            "solutionFormat": "solution = [[i, j], ...] — start 배치의 자리(i, j)를 차례로 맞바꾸는 최소 교환 경로. minSwaps = solution.length.",
            "v3": {
                "noiseFilter": {
                    "rules": [
                        "부모 브랜드·제품명 포함관계 중복 차단: 정규화 문자열 포함(ca in cb) 또는 토큰 부분집합(ta⊆tb / tb⊆ta)",
                        "content-tv: OTT 플랫폼(디즈니+·TVING·Wavve·넷플릭스·쿠팡플레이 등)과 개별 작품을 한 원에 섞지 않음(플랫폼 전용 또는 작품 전용만)",
                    ],
                    "before": noise_summary_before,
                    "after": {
                        "puzzles": len(puzzles_out),
                        "categories": len(categories_out),
                        "featured": sum(1 for p in puzzles_out if p["featured"]),
                        "byCategory": by_key,
                        "bySize": by_size,
                        "byMinSwaps": dict(sorted(min_swaps_counts.items(), key=lambda kv: int(kv[0]))),
                    },
                    "perCategory": [
                        {
                            "key": r["key"],
                            "subsetsTotal": r["subsetsTotal"],
                            "subsetsNoiseRejected": r["subsetsNoiseRejected"],
                            "noiseReasons": r["noiseReasons"],
                            "subsetsWithComplete": r["subsetsWithComplete"],
                            "statesEvaluated": r["statesEvaluated"],
                            "statesByDistance": r["statesByDistance"],
                            "statesBySizeDistance": r["statesBySizeDistance"],
                            "allowedSubsetsBySize": r["allowedSubsetsBySize"],
                            "allowedSubsetsBySizeNoNoise": r["allowedSubsetsBySizeNoNoise"],
                            "selectedPuzzles": r["selectedPuzzles"],
                            "selectedNoNoise": r["selectedNoNoise"],
                        }
                        for r in rule_log
                    ],
                },
                "difficulty": {
                    "byMinSwaps": dict(sorted(min_swaps_counts.items(), key=lambda kv: int(kv[0]))),
                    "bySizeAndMinSwaps": {str(t["size"]): t["minSwaps"] for t in tiers},
                },
            },
            "diversity": {
                "before": BEFORE_DIVERSITY,
                "after": after_diversity,
                "noiseRemoval": {"before": noise_summary_before, "after": {
                    "puzzles": len(puzzles_out), "categories": len(categories_out),
                    "byCategory": by_key, "bySize": by_size,
                    "byMinSwaps": dict(sorted(min_swaps_counts.items(), key=lambda kv: int(kv[0]))),
                }},
                "caps": cap,
                "featuredIds": [p["id"] for p in puzzles_out if p["featured"]],
                "exposureOrder": [p["id"] for p in puzzles_out],
                "selectionNotes": [
                    "충돌 질문은 판의 initial.conflict 첫 최소집합에서 고른 대표 슬러그 기준.",
                    "같은 (충돌 질문, 칸수) 칸에서는 난이도(hardness_key) 순으로 4판을 남긴다.",
                    "노출 순: 칸수(4→5→6)마다 대표 판 먼저, 그 다음 카테고리 라운드로빈·같은 충돌 질문 연속 방지.",
                ],
            },
            "droppedCategories": dropped,
            "buildLog": rule_log,
            "linkOverrides": link_replacements,
            "urlPaths": {
                "question": f"{PUBLIC_SITE}/{SITE_LOCALE}/q/{{slug}}",
                "category": f"{PUBLIC_SITE}/{SITE_LOCALE}/c/{{key}}",
                "entity": f"{PUBLIC_SITE}/{SITE_LOCALE}/e/{{slug}}",
            },
        },
        "questions": questions_out,
        "puzzles": puzzles_out,
    }

    if link_replacements:
        data = apply_link_overrides(data, link_replacements)

    validation = verify_output(data)
    print(f"[verify] 판 {len(puzzles_out)}개 · start 순열 · initial.conflict · solution 경로 · BFS minSwaps 최소성 · 노이즈 규칙: "
          f"{'PASS' if validation['ok'] else 'FAIL'}")
    if not validation["ok"]:
        for e in validation["errors"][:20]:
            print("   -", e)
        sys.exit(1)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    leak = leak_scan(public_dir, data, raw_dirs)
    print(f"[leak] 공개 파일 {len(leak['files_checked'])}개 · 금지 패턴 {leak['banned_patterns']} · "
          f"원문 발췌 {leak['raw_snippets_checked']}건 대조 · 최대 문자열 {leak['max_string_len']}자 → "
          f"{'PASS' if leak['ok'] else 'FAIL'}")
    if not leak["ok"]:
        for problem in leak["problems"][:20]:
            print("   -", problem)
        sys.exit(1)

    if not args.skip_ssg:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import generate_ssg
        ssg = generate_ssg.generate(public_dir, data, base_url=args.base_url, make_og=True)
        print(f"[ssg] index 1개 · play 페이지 {ssg['pages']}개(대표 {ssg['featured']}) · OG {ssg['ogImages']}개 · "
              f"insights {ssg['insights']} · sitemap {ssg['sitemap']} · robots {ssg['robots']} · base {ssg['baseUrl']}")
        leak2 = leak_scan(public_dir, data, raw_dirs)
        if not leak2["ok"]:
            for problem in leak2["problems"][:20]:
                print("   -", problem)
            sys.exit(1)

    print(f"[out] {out_path}")
    print(f"[out] 판 {len(puzzles_out)}개 · featured {data['meta']['counts']['featured']}개 · "
          f"크기별 {by_size} · 카테고리별 {by_key} · minSwaps별 {dict(min_swaps_counts)} · "
          f"질문 {len(questions_out)}개 · 브랜드 {len(brand_freq)}개 · 충돌 질문 {len(conflict_counts)}개")
    print(f"[noise] 제거 전 판 {len(before_puzzles)}개(카테고리 {noise_summary_before['categories']}) → "
          f"제거 후 판 {len(puzzles_out)}개(카테고리 {len(categories_out)})")
    for d in dropped:
        print(f"[drop] {d['key']} ({d['name']}): {d['reason']}")
    for w in badge_warnings:
        print(f"[badge?] {w[0]}: {w[1]!r} -> {w[2]}")
    start = puzzles_out[0]
    print(f"[first] {start['id']} · {start['label']} · minSwaps {start['minSwaps']} · 해법 {start['solution']}")


if __name__ == "__main__":
    main()
