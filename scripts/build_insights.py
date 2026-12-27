#!/usr/bin/env python3
"""〈딱 한 바퀴 / Close the Loop〉 데이터 인사이트 계산기 (v4).

public/data/puzzles.json 만으로 검증 가능한 사실(인사이트)을 계산해
public/data/insights.json 으로 저장한다. 추가 GenRank API 호출은 없다.

계산하는 사실
  1) topConflictQuestions : 가장 많은 판에서 경합(홀 위반)을 만드는 질문 TOP 5
                            (질문 텍스트 · 출현 판 수 · 비율 · /ko-kr/q/{slug} 원문 링크 · 바로 열 판)
  2) topHubBrands         : 가장 많은 원(판)에 등장하는 허브 브랜드 TOP 5
  3) categoryDensity      : 카테고리별 루프 생성 밀도
                            (문항 수 · 완성 원 보유 부분집합 · 노이즈 제외 · 조건 충족 · 선별 판 수)
                            + 자동 탈락한 products-electronics · products-food 사유

단독 실행:
  python3 scripts/build_insights.py
  python3 scripts/build_insights.py --data public/data/puzzles.json --out public/data/insights.json
generate_ssg.py 가 SSG·sitemap·index.html 을 만들 때 자동으로 호출한다.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

INSIGHTS_VERSION = "4"
PUBLIC_SITE = "https://www.genrank.com"
SITE_LOCALE = "ko-kr"
TOP_N = 5

CATEGORY_ORDER = [
    "content-film", "software", "content-gaming", "content-tv", "content-music",
    "products-beauty", "products-electronics", "products-food",
]
DROPPED_SHORT = {"products-electronics": "전자기기", "products-food": "식품"}


def question_url(slug: str) -> str:
    return f"{PUBLIC_SITE}/{SITE_LOCALE}/q/{slug}"


def category_url(key: str) -> str:
    return f"{PUBLIC_SITE}/{SITE_LOCALE}/c/{key}"


def conflict_slugs_of(p: dict) -> list[str]:
    """initial.conflict 각 최소집합의 slugs 합집합(정렬)."""
    return sorted({s for v in (p.get("initial", {}).get("conflict") or []) for s in (v.get("slugs") or [])})


def primary_conflict_slug(p: dict) -> str:
    """첫 최소집합의 첫 질문 슬러그(앱의 primaryConflictSlug 와 같은 규칙)."""
    for v in (p.get("initial", {}).get("conflict") or []):
        slugs = v.get("slugs") or []
        if slugs:
            return slugs[0]
    return (p.get("conflictSlug") or "").split("+")[0]


def _pct(part: int, total: int, digits: int = 1) -> float:
    if not total:
        return 0.0
    return round(100.0 * part / total, digits)


def build_insights(data: dict) -> dict:
    puzzles = data.get("puzzles", [])
    questions = data.get("questions", {})
    meta = data.get("meta", {})
    n = len(puzzles)
    order = {p["id"]: i for i, p in enumerate(puzzles)}
    q_order = {p["id"]: i for i, p in enumerate(puzzles)}
    week = meta.get("weekStart", "")

    # ---------------------------------------------------------- 1) 경합 질문 TOP 5
    conflict_count = Counter()
    conflict_puzzles = defaultdict(list)
    for p in puzzles:
        for s in conflict_slugs_of(p):
            conflict_count[s] += 1
            conflict_puzzles[s].append(p["id"])

    def open_puzzle_for(slug: str) -> str:
        """이 질문이 대표(첫) 경합 질문인 판 우선, 없으면 이 질문이 경합에 나온 첫 판."""
        cands = conflict_puzzles.get(slug, [])
        primary = [pid for pid in cands if primary_conflict_slug(puzzles[q_order[pid]]) == slug]
        pool = primary or cands
        if not pool:
            return puzzles[0]["id"] if puzzles else ""
        return min(pool, key=lambda pid: order[pid])

    top_conflict = []
    for rank, (slug, cnt) in enumerate(
            sorted(conflict_count.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_N], 1):
        q = questions.get(slug, {})
        text = q.get("text") or slug
        top_conflict.append({
            "rank": rank,
            "slug": slug,
            "text": text,
            "badge": q.get("badge") or [text],
            "count": cnt,
            "puzzleCount": n,
            "share": round(cnt / n, 3) if n else 0.0,
            "sharePct": _pct(cnt, n),
            "url": q.get("url") or question_url(slug),
            "categoryKey": q.get("categoryKey"),
            "puzzleIds": conflict_puzzles[slug],
            "openPuzzleId": open_puzzle_for(slug),
        })

    # ---------------------------------------------------------- 2) 허브 브랜드 TOP 5
    brand_count = Counter()
    brand_puzzles = defaultdict(list)
    brand_info = {}
    for p in puzzles:
        seen = set()
        for nd in p["nodes"]:
            label = nd.get("label") or nd.get("name") or ""
            if not label or label in seen:
                continue
            seen.add(label)
            brand_count[label] += 1
            brand_puzzles[label].append(p["id"])
            if label not in brand_info:
                brand_info[label] = nd

    top_brands = []
    for rank, (label, cnt) in enumerate(
            sorted(brand_count.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_N], 1):
        nd = brand_info[label]
        pids = brand_puzzles[label]
        open_id = min(pids, key=lambda pid: order[pid])
        top_brands.append({
            "rank": rank,
            "label": label,
            "name": nd.get("name") or label,
            "slug": nd.get("slug"),
            "count": cnt,
            "puzzleCount": n,
            "share": round(cnt / n, 3) if n else 0.0,
            "sharePct": _pct(cnt, n),
            "url": nd.get("url"),
            "puzzleIds": pids,
            "openPuzzleId": open_id,
            "categoryKey": puzzles[order[open_id]].get("key") if open_id else None,
        })

    # ---------------------------------------------------------- 3) 카테고리별 루프 생성 밀도
    cat_meta = meta.get("categories", {})
    build_log = {r["key"]: r for r in meta.get("buildLog", [])}
    dropped_meta = {d["key"]: d for d in meta.get("droppedCategories", [])}
    keys = [k for k in CATEGORY_ORDER if k in build_log or k in cat_meta or k in dropped_meta]
    keys += [k for k in build_log if k not in keys]

    rows = []
    for key in keys:
        r = build_log.get(key, {})
        cm = cat_meta.get(key, {})
        dm = dropped_meta.get(key, {})
        total = int(r.get("subsetsTotal") or 0)
        allowed = {str(k): int(v) for k, v in (r.get("allowedSubsetsBySize") or {}).items()}
        allowed_total = sum(allowed.values())
        complete = int(r.get("subsetsWithComplete") or 0)
        noise_rej = int(r.get("subsetsNoiseRejected") or 0)
        noise_reasons = r.get("noiseReasons") or {}
        selected = int(r.get("selectedPuzzles", sum(1 for p in puzzles if p.get("key") == key)))
        is_dropped = (key in dropped_meta) or selected == 0
        name = cm.get("name") or dm.get("name") or key
        short = cm.get("shortName") or DROPPED_SHORT.get(key) or name
        reason = None
        if is_dropped:
            if complete == 0:
                reason = (f"후보 {r.get('candidates', 0)}개 브랜드의 {total:,}개 부분집합에서 "
                          f"이웃이 모두 이어지는 완성 원 0개 → 규칙 ③ 자동 탈락")
            else:
                reason = dm.get("reason") or "노이즈 필터·난이도 규칙을 만족하는 초기 배치 0개"
        rows.append({
            "key": key,
            "name": name,
            "shortName": short,
            "code": cm.get("code") or key[:2],
            "status": "dropped" if is_dropped else "generated",
            "puzzles": selected,
            "featured": int(cm.get("featuredCount") or 0),
            "questionsUsed": int(r.get("questionsUsed") or 0),
            "candidates": int(r.get("candidates") or 0),
            "subsetsTotal": total,
            "subsetsNoiseRejected": noise_rej,
            "noiseReasons": noise_reasons,
            "subsetsWithComplete": complete,
            "statesEvaluated": int(r.get("statesEvaluated") or 0),
            "allowedBySize": allowed,
            "allowedTotal": allowed_total,
            "density": round(allowed_total / total, 4) if total else 0.0,
            "densityPct": _pct(allowed_total, total, 2),
            "diversityCapApplied": bool(r.get("diversityCapApplied", False)),
            "url": cm.get("url") or category_url(key),
            "reason": reason,
        })

    generated_rows = [r for r in rows if r["status"] == "generated"]
    dropped_rows = [r for r in rows if r["status"] == "dropped"]
    density_max = max([r["allowedTotal"] for r in rows] + [1])
    for r in rows:
        r["densityBarPct"] = round(100.0 * r["allowedTotal"] / density_max, 1) if r["allowedTotal"] else 0.0

    # ---------------------------------------------------------- 요약 문장 (초기 HTML·화면 공용)
    summary = []
    if top_conflict:
        t = top_conflict[0]
        summary.append(f"{n}판 가운데 {t['count']}판({t['sharePct']}%)에서 질문 ‘{t['text']}’ 하나가 경합 틈에 걸렸습니다. "
                       f"가장 많은 판에서 틈을 겹치게 만든 질문입니다.")
    if top_brands:
        b = top_brands[0]
        summary.append(f"가장 많은 원에 등장한 허브 브랜드는 {b['label']} — {b['count']}판({b['sharePct']}%)입니다.")
    if generated_rows:
        top3 = sorted(generated_rows, key=lambda r: (-r["puzzles"], r["key"]))[:3]
        top3_sum = sum(r["puzzles"] for r in top3)
        names = "·".join(r["shortName"] for r in top3)
        summary.append(f"{names} 세 카테고리가 {top3_sum}판({_pct(top3_sum, n)}%)을 차지합니다.")
        dens = sorted(generated_rows, key=lambda r: (-r["allowedTotal"], r["key"]))
        hi = dens[0]
        lo = min(dens, key=lambda r: (r["allowedTotal"], r["key"]))
        if hi["key"] != lo["key"]:
            summary.append(f"부분집합 대비 판이 될 조건을 충족한 비율이 가장 높은 카테고리는 {hi['shortName']}"
                           f"({hi['allowedTotal']:,}/{hi['subsetsTotal']:,}, {hi['densityPct']}%)이고, "
                           f"가장 낮은 카테고리는 {lo['shortName']}({lo['allowedTotal']:,}/{lo['subsetsTotal']:,}, {lo['densityPct']}%)입니다.")
    if dropped_rows:
        dnames = "·".join(r["name"] for r in dropped_rows)
        summary.append(f"{dnames} {len(dropped_rows)}개 카테고리는 완성 원이 0개여서 자동 탈락했습니다(규칙 ③).")

    counts = meta.get("counts", {})
    noise_before = (((meta.get("v3") or {}).get("noiseFilter") or {}).get("before") or {})
    noise_after = (((meta.get("v3") or {}).get("noiseFilter") or {}).get("after") or {})

    totals = {
        "puzzles": n,
        "featured": counts.get("featured", sum(1 for p in puzzles if p.get("featured"))),
        "questions": counts.get("questions", len(questions)),
        "conflictQuestions": len(conflict_count),
        "brands": len(brand_count),
        "categories": len(generated_rows),
        "curatedCategories": len(rows),
        "droppedCategories": len(dropped_rows),
        "bySize": counts.get("bySize", {}),
        "byMinSwaps": counts.get("byMinSwaps", {}),
        "byCategory": counts.get("byCategory", {}),
        "noiseBefore": noise_before,
        "noiseAfter": noise_after,
    }

    conflict_index = []
    for slug, cnt in sorted(conflict_count.items(), key=lambda kv: (-kv[1], kv[0])):
        q = questions.get(slug, {})
        conflict_index.append({
            "slug": slug,
            "text": q.get("text") or slug,
            "count": cnt,
            "url": q.get("url") or question_url(slug),
            "openPuzzleId": open_puzzle_for(slug),
        })

    return {
        "version": INSIGHTS_VERSION,
        "title": "딱 한 바퀴 · 데이터에서 찾은 사실",
        "weekStart": week,
        "methodologyVersion": meta.get("methodologyVersion", ""),
        "source": meta.get("source") or {"label": "출처: GenRank.com", "url": PUBLIC_SITE},
        "generatedFrom": "public/data/puzzles.json",
        "note": "public/data/puzzles.json 만으로 계산한 값입니다. 추가 GenRank API 호출은 없습니다.",
        "totals": totals,
        "summary": summary,
        "topConflictQuestions": top_conflict,
        "topHubBrands": top_brands,
        "categoryDensity": {
            "basis": ("후보 브랜드 부분집합(C(12,4)+C(12,5)+C(12,6)=2,211개)을 전수 검사한 빌드 기록"
                      "(meta.buildLog)에서 계산. 밀도 = 조건 충족 부분집합 ÷ 검사 부분집합."),
            "rows": rows,
            "generated": len(generated_rows),
            "dropped": len(dropped_rows),
            "droppedReasons": [
                {"key": r["key"], "name": r["name"], "shortName": r["shortName"], "reason": r["reason"],
                 "subsetsTotal": r["subsetsTotal"], "candidates": r["candidates"],
                 "subsetsWithComplete": r["subsetsWithComplete"]}
                for r in dropped_rows
            ],
        },
        "conflictQuestionIndex": conflict_index,
    }


def write_insights(public_dir: Path, data: dict) -> dict:
    """public_dir/data/insights.json 으로 저장하고 insights dict 를 돌려준다."""
    public_dir = Path(public_dir)
    insights = build_insights(data)
    out = public_dir / "data" / "insights.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(insights, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return insights


def main(argv=None):
    base = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description="〈딱 한 바퀴〉 데이터 인사이트(insights.json) 계산")
    ap.add_argument("--data", default=str(base / "public" / "data" / "puzzles.json"))
    ap.add_argument("--out", default=str(base / "public" / "data" / "insights.json"))
    args = ap.parse_args(argv)
    data = json.loads(Path(args.data).read_text(encoding="utf-8"))
    insights = build_insights(data)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(insights, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    t = insights["totals"]
    print(f"[insights] {out} · 경합 질문 TOP5 · 허브 브랜드 TOP5 · 카테고리 {t['categories']}/{t['curatedCategories']} "
          f"(탈락 {t['droppedCategories']}) · 판 {t['puzzles']}")
    for item in insights["topConflictQuestions"]:
        print(f"  경합 {item['rank']}. {item['count']}판 · {item['slug']} · 판 {item['openPuzzleId']}")
    for item in insights["topHubBrands"]:
        print(f"  허브 {item['rank']}. {item['count']}판 · {item['label']} · 판 {item['openPuzzleId']}")
    for r in insights["categoryDensity"]["rows"]:
        print(f"  밀도 {r['shortName']}({r['key']}): {r['status']} · 판 {r['puzzles']} · "
              f"조건 충족 {r['allowedTotal']}/{r['subsetsTotal']} ({r['densityPct']}%)"
              + (f" · 사유: {r['reason']}" if r["reason"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
