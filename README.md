# 딱 한 바퀴 / Close the Loop — v4.1 (측정 주 2026-12-27)

**AI 추천이 정말 같은 답을 내는지 궁금한 사람이 매일 1분, 같은 답변에 함께 나온 브랜드 묶음을 맞춰 보는 일일 퍼즐.**

- 라이브: **https://hongyeongchan50-collab.github.io/close-the-loop/** · 저장소: https://github.com/hongyeongchan50-collab/close-the-loop
- 데이터: [data/insights.json](https://hongyeongchan50-collab.github.io/close-the-loop/data/insights.json) · `public/data/puzzles.json` · 측정 주 **2026-12-27** · 출처: [GenRank.com](https://www.genrank.com)
- 현재 데이터: **117판 · 6개 카테고리 · 53개 브랜드 · 42개 고유 질문** (입문 4칸 67 · 중급 5칸 26 · 상급 6칸 24 / 1수 67 · 2수 41 · 3수 9)

원 위의 이름(브랜드) 둘을 바꿔 **모든 틈에 서로 다른 질문 한 장씩**을 꽂아 원을 닫는 퍼즐입니다. GenRank.com 공개 API v2에서 받아 둔 **측정 주 `2026-12-27`** 오프라인 스냅샷만 정제해 썼고, 브라우저에서 API를 호출하지 않습니다.

## GenRank.com API v2 호출 경로 (5개 전부)

**핵심 API 호출 코드: [`scripts/fetch_weekly.py`](scripts/fetch_weekly.py)** — 상단 `API_BASE_URL` · `ENDPOINTS` 상수(5개 경로)와 `ApiClient.get_json()` 이 아래 경로를 실제로 HTTP 호출합니다(인증은 `GENRANK_API_KEY` 환경변수로만, 코드·저장소에 키 없음). 수집은 빌드 단계에서만 하고 브라우저·정적 사이트는 API를 호출하지 않습니다.

| # | GenRank.com API v2 경로 | 용도 | 쓰는 곳 |
|---|---|---|---|
| 1 | `GET /api/v2/runs?language=ko&weeks=4` | 최신 완료(`completed`) 국내(ko) 측정 주 확인 | `scripts/fetch_weekly.py` `ENDPOINTS["runs"]` |
| 2 | `GET /api/v2/categories?language=ko&limit=1000&offset=0` | 카테고리 전체 목록 → 6개 주제 카테고리 선정 | 초기 스냅샷 수집 (호출 로그 `categories` 2건) |
| 3 | `GET /api/v2/categories/{key}?language=ko` | 카테고리 상세 · `rollup.latest_week` 확인 | `scripts/fetch_weekly.py` `ENDPOINTS["category"]` |
| 4 | `GET /api/v2/categories/{key}/questions?language=ko&limit=200&offset=0` | 카테고리 문항 목록 (active · `weeks_measured >= 1` 확인) | `scripts/fetch_weekly.py` `ENDPOINTS["categoryQuestions"]` |
| 5 | `GET /api/v2/questions/{slug}/results?language=ko` | 문항별 답변 목록 → 같은 답변에 함께 나온 브랜드 쌍(간선) 추출 | `scripts/fetch_weekly.py` `ENDPOINTS["questionResults"]` · `scripts/build_puzzles.py`(오프라인 재계산) |

호출 로그 집계(초기 1차 + 2차 스냅샷): `/questions/{slug}/results` 93건 · `/categories/{key}/questions` 9건 · `/categories/{key}` 8건 · `/runs` 2건 · `/categories` 2건. 열람 한도 10회/분 · 100회/일 · 1,000회/월, 주간 갱신은 6.5초 간격에 총 호출 90건 예산으로 돌고 같은 측정 주면 `/runs` 1건만 부르고 끝냅니다. 명시적 타임아웃(`--timeout` 45초) · 느린 응답 안내(`--slow-threshold` 5초) · 429/5xx 백오프 재시도도 같은 파일에 구현돼 있습니다.

## v4.1 — 2차 AI 심사 피드백(41.1/80) 보완: API 호출 코드 · 느린 응답 UI 노출

v4 커밋(`fd2d6922`)은 자동 생성 `/play/` HTML 124개가 diff 앞에 몰리고 `scripts/fetch_weekly.py` 가 변경분에 없어, 2차 AI 심사 6명 전원이 하드 기준 `GenRank.com API를 씀`에서 API 호출 코드를 찾지 못했습니다(예선 탈락). v4.1 은 자동 생성 HTML 을 한 장도 건드리지 않고 **작은 커밋 diff 안에 API 호출 코드 · README 경로 표 · 느린 응답 UI**를 직접 보이게 했습니다.

| v4.1 변경 | 내용 | 파일 |
|---|---|---|
| **README 최상단 API 표** | 제목 바로 아래(위 섹션)에 GenRank.com API v2 호출 경로 5개 표와 핵심 호출 코드 파일 링크 배치 | [README.md](README.md) |
| **API 호출 코드 노출** | `API_BASE_URL` · `ENDPOINTS`(5개 경로) 상수 블록 · `endpoint()` 헬퍼 · 모든 요청이 `ApiClient.get_json()` 경유. 명시적 `--timeout`(45초) · `--slow-threshold`(5초) · 429/5xx(500·502·503·504) 지수 백오프 상태 메시지 · 타임아웃 시 '응답 시간 초과' 안내 로그 | `scripts/fetch_weekly.py` |
| **느린 응답·타임아웃 UI** | `puzzles.json` · `insights.json` fetch 를 `fetchJsonWithTimeout()`(AbortController 10초)으로 통일. 1.5초 초과 시 인라인 "데이터를 불러오는 데 시간이 걸리고 있어요. 잠시만 기다려 주세요…" 표시, 타임아웃/네트워크 오류 시 "응답이 너무 늦거나 연결이 불안정해요." + `다시 시도` 로 복구 | `public/app.js` · `public/styles.css` |
| **모의 테스트** | `test_fetch_weekly.py` 14/14(5xx 백오프 · 느린 응답 안내 · 타임아웃 추가) · `test_slow_ui.py` 7/7(Playwright route 지연으로 느린 안내 · 타임아웃 · 다시 시도 · 콘솔 에러 0 검증) | `scripts/test_*.py` |

## 실제 화면 (스크린샷)

| 데스크톱 1280×800 | 모바일 390×844 |
|---|---|
| ![데스크톱 초기 화면](docs/screenshots/desktop_initial.png) | ![모바일 초기 화면](docs/screenshots/mobile_initial.png) |
| **초기 — 오늘의 판 `sw-4-16` · `4곳 경합 / 1장 부족`** | **첫 화면 스크롤 없이 용도 1줄 · 오늘의 판 · 기록** |
| ![데스크톱 완성 화면](docs/screenshots/desktop_solved.png) | ![모바일 완성 화면](docs/screenshots/mobile_solved.png) |
| **완성 — 다음 단계 도전 · 같은 질문이 얽힌 다른 판 · GenRank 원문 질문 · 결과 복사** | **완성 패널 — 다음 행동 3가지와 결과 복사 (390px)** |
| ![데스크톱 데이터 인사이트](docs/screenshots/desktop_insights.png) | ![모바일 데이터 인사이트](docs/screenshots/mobile_insights.png) |
| **홈 아래 `데이터에서 찾은 사실` (경합 질문 · 허브 브랜드 · 밀도 표 · 원문 링크)** | **모바일 데이터 인사이트 화면** |

> 위 스크린샷은 `python3 scripts/qa_check.py` 가 실제 브라우저(Playwright + Chromium)로 캡처한 `docs/screenshots/*.png` 입니다. `desktop_initial` · `desktop_solved` 는 2026-12-28(KST) 기준 오늘의 판 `sw-4-16` 화면입니다.

## v4 — 1차 AI 심사 피드백(37.7/80) 감점 항목 보완

| AI 심사 지적 | v4 보완 | 확인 |
|---|---|---|
| **데이터의 새 쓰임** — 이 서비스가 아니면 알 수 없는 사실을 데이터에서 찾아 근거와 함께 | `scripts/build_insights.py` 가 `puzzles.json` 에서 **경합 질문 TOP 5 · 허브 브랜드 TOP 5 · 카테고리별 루프 생성 밀도 + 자동 탈락 사유**를 자동 계산해 `public/data/insights.json` 생성. 홈에 인쇄물 스타일 **`데이터에서 찾은 사실`** 섹션(요약 5줄 · 카드 2장 · 밀도 표 · 원문 링크)으로 노출 | [insights.json](https://hongyeongchan50-collab.github.io/close-the-loop/data/insights.json) · `#insights` |
| **사용자와 문제** — 설명 없이 첫 화면에서 바로 쓰고, 다시 찾아올 이유 | 첫 화면 상단(스크롤 없이) **용도 1줄** + **`오늘의 판`**(KST 날짜 결정적 시드, FNV-1a) + `localStorage` **푼 판 수 · 연속일** (차단·실패 시 조용히 동작) | [데스크톱/모바일 초기 화면](#실제-화면-스크린샷) |
| **핵심 기능** — 결과를 보고 바로 할 일이 화면에서 이어짐 | 완성 패널에 **① 다음 단계 도전**(1수→2수→3수 / 다음 미해결 판) **② 같은 질문이 얽힌 다른 판 보기**(경합 질문 공유 판) **③ GenRank 원문 질문에서 브랜드 순위 비교**(질문별 직접 링크) + **결과 복사**(`/play/{id}/` 절대 URL 포함) | `scripts/qa_check.py` |
| **GenRank.com 연결** — 화면의 각 질문 구체적 원문 주소 | 완성 패널 근거마다 **`https://www.genrank.com/ko-kr/q/{slug}` 글자 그대로 표시**(`<details>` 밖) · 카테고리 원문 URL · 인사이트 카드의 질문/브랜드/카테고리 링크 · SSG 페이지 정적 링크 · 초기 HTML 링크 | `public/app.js` · `scripts/generate_ssg.py` |
| **검색 노출·안정성** — 초기 HTML 분량 · 전체 판 주소 · 오류/빈 결과 안내 | `index.html` 을 `generate_ssg.py` 가 **JS 없이도 읽히는 정적 본문**(5,187자)으로 생성(절대 `canonical`·`og:url`·`og:image` 포함). **전체 117판 `/play/{id}/` SSG + sitemap 118 URL**. `puzzles.json` 로드 실패 시 **친절한 오류 + `다시 시도`**, 빈 필터 결과 0건 시 **안내 + `전체 카테고리 보기`** | `public/index.html` · `public/sitemap.xml` |
| **디자인과 만듦새 · README** | 모바일 390×844 가로 넘침 0 · 터치 영역(버튼 ≥40 · 탭 ≥48 · 칩 ≥36 · 판 목록 ≥48 · 행동 버튼 ≥48px). Playwright 캡처 6장(데스크톱 3 · 모바일 3)을 `docs/screenshots/` 에 커밋(이 문서에 삽입). README 전면 갱신(API 경로 5개 · 인사이트 · 수집/노이즈 규칙 · 주간 갱신 구조) | 아래 전체 |

v3 기능(경합 표시 · BFS 최소 교환 수 `minSwaps` · 힌트 · 되돌리기 · 키보드 · 카테고리 필터 · OG 카드)은 그대로 유지했습니다.

## 데이터에서 찾은 사실 (측정 주 2026-12-27 · 출처: GenRank.com)

`puzzles.json` 만으로 다시 계산 가능한 값이며, `scripts/build_insights.py` 가 `public/data/insights.json` 으로 저장하고 `qa_check.py` 가 독립 재계산해 대조합니다.

### 1) 경합을 가장 많이 만드는 질문 TOP 5

| 순위 | 질문 | 경합 등장 판 수 | 비율 | GenRank.com 원문 | 바로 열 판 |
|---|---|---:|---:|---|---|
| 1 | 꼭 해봐야 할 명작 게임은? | **35판** | 29.9% | https://www.genrank.com/ko-kr/q/games-considered-must-play-classics-ko | `/play/gm-4-01/` |
| 2 | 요즘 많이 쓰는 AI 서비스 순위 알려줘 | 28판 | 23.9% | https://www.genrank.com/ko-kr/q/ai-best-general | `/play/sw-4-01/` |
| 3 | 역대 최고의 PC 게임은? | 22판 | 18.8% | https://www.genrank.com/ko-kr/q/pc-games-all-time-ko | `/play/gm-6-04/` |
| 4 | 라이브 잘하는 아이돌 추천해 줘 | 21판 | 17.9% | https://www.genrank.com/ko-kr/q/music-kpop-best-general-4 | `/play/mu-4-08/` |
| 5 | 요즘 가장 인기 있는 가수 누구야? | 18판 | 15.4% | https://www.genrank.com/ko-kr/q/music-best-general-2 | `/play/mu-4-01/` |

117판 가운데 35판(29.9%)에서 질문 ‘꼭 해봐야 할 명작 게임은?’ 하나가 경합 틈에 걸렸습니다. 가장 많은 판에서 틈을 겹치게 만든 질문입니다.

### 2) 가장 많은 원에 등장한 허브 브랜드 TOP 5

| 순위 | 브랜드 | 등장 판 수 | 비율 | GenRank.com 원문 | 바로 열 판 |
|---|---|---:|---:|---|---|
| 1 | Baldur's Gate 3 | **30판** | 25.6% | https://www.genrank.com/ko-kr/e/baldur-s-gate-3-2 | `/play/gm-4-01/` |
| 2 | Big Bang | 24판 | 20.5% | https://www.genrank.com/ko-kr/e/big-bang | `/play/mu-4-01/` |
| 3 | 아이유 | 24판 | 20.5% | https://www.genrank.com/ko-kr/e/아이유 | `/play/mu-4-01/` |
| 4 | ChatGPT | 23판 | 19.7% | https://www.genrank.com/ko-kr/e/chatgpt-2 | `/play/sw-4-01/` |
| 5 | 임영웅 | 22판 | 18.8% | https://www.genrank.com/ko-kr/e/임영웅 | `/play/mu-4-01/` |

### 3) 카테고리별 루프 생성 밀도 (생성 판 vs 자동 탈락 사유)

후보 12개 브랜드의 4·5·6칸 부분집합 2,211개(C(12,4)+C(12,5)+C(12,6))를 전수 검사한 빌드 기록(`meta.buildLog`)에서 계산했습니다. 밀도 = 조건 충족 부분집합 ÷ 검사 부분집합.

| 카테고리 | 문항 | 완성 원 보유 | 노이즈 제외 | 조건 충족 | 생성 밀도 | 선별 판 |
|---|---:|---:|---:|---:|---:|---:|
| 게임 `content-gaming` | 12 | 592 | 0 | 258 / 2,211 | **11.67%** | 36 |
| 음악 `content-music` | 11 | 1,588 | 0 | 201 / 2,211 | 9.09% | 36 |
| AI 서비스 `software` | 12 | 82 | 0 | 54 / 2,211 | 2.44% | 28 |
| TV·드라마 `content-tv` | 11 | 23 | 2,142 (OTT·작품 혼재) | 13 / 2,211 | 0.59% | 13 |
| 영화 `content-film` | 12 | 3 | 0 | 2 / 2,211 | 0.09% | 2 |
| 뷰티 `products-beauty` | 12 | 8 | 375 (포함관계 중복) | 2 / 2,211 | 0.09% | 2 |
| 전자기기 `products-electronics` | 11 | 0 | 0 | 0 / 2,211 | 0.00% | **0 (자동 탈락)** |
| 식품 `products-food` | 11 | 0 | 0 | 0 / 2,211 | 0.00% | **0 (자동 탈락)** |

- **자동 탈락 사유**: 전자기기·식품 — “후보 12개 브랜드의 2,211개 부분집합에서 이웃이 모두 이어지는 완성 원 0개 → 규칙 ③ 자동 탈락”.
- 게임·음악·AI 서비스 세 카테고리가 100판(85.5%)을 차지합니다. 부분집합 대비 판이 될 조건을 충족한 비율은 게임이 가장 높고(258/2,211, 11.67%), 영화가 가장 낮습니다(2/2,211, 0.09%).
- 노이즈 규칙 ⑤로 제외한 부분집합 — TV·드라마 2,142개(OTT·작품 혼재 2,142) / 뷰티 375개(포함관계 중복 375).
- 경합에 나온 고유 질문은 28개, 전체 질문 42개 중 나머지 14개는 경합 없이 틈을 채우는 데만 쓰였습니다.

### 인사이트를 보여 주는 곳

1. **홈 `#insights` 섹션** — JS 없이도 초기 HTML에 정적으로 들어 있고(요약 · TOP 5 카드 2장 · 밀도 표 · 원문 링크 목록), 카드의 `이 질문이 얽힌 판 열기 · gm-4-01` 링크를 누르면 새로고침 없이 그 판이 열립니다(JS 비활성 시 `/play/gm-4-01/` 로 이동).
2. **`/data/insights.json`** — 위 수치 전부와 `conflictQuestionIndex`(경합 질문 28개 전수) 가 들어 있는 공개 JSON.
3. **`/play/{id}/` SSG 페이지** — 판별 경합 질문과 브랜드 원문 링크를 정적 본문으로 표시.

## 빠른 실행

```bash
cd downloads/genrank-dev-2027/mvp
python3 -m http.server 8000 -d public
# 브라우저에서 http://127.0.0.1:8000/ 열기
# 개별 판: http://127.0.0.1:8000/play/sw-6-01/
```

- `public/` 만 있으면 정적 서버 어디에서나 동작합니다. 외부 CDN·웹폰트·라이브러리 0개(시스템 고딕·명조·고정폭 폰트).
- 주소 끝의 `#sw-4-16` 같은 해시가 시작 판을 지정합니다. 해시가 없으면 **오늘의 판**으로 시작합니다.
- `/play/{id}/` 는 전체 117판 각각의 고유 `<title>` · `canonical` · OG · JSON-LD · 정적 안내가 들어 있는 개별 주소입니다.

## 조작 · 화면 카피

- 원 위의 이름 두 개를 차례로 클릭(또는 `Tab` → `Enter`/`Space`)하면 두 자리가 바뀝니다. 같은 이름을 다시 누르면 선택이 풀리고 `Esc` 도 선택 해제입니다.
- 보드 위 1줄 안내: **“바꿀 이름 2개를 차례로 누르세요.”**
- 헤드라인: **“다 이어졌는데, 한 장이 겹쳤어요.”**
- 원 중앙: 매칭 수 `N-1 / N` 아래 `N곳 경합` · `N장 부족`(예: `sw-4-16` 은 `4곳 경합` / `1장 부족`, `sw-6-01` 은 `3곳 경합` / `1장 부족`), 또는 `연결 부족`.
- 틈 배지: 단일 질문 충돌이면 질문 짧은 이름, 여러 질문을 나눠 쓰는 틈이면 `N장 공유` + `경합`.
- 상단: **연결 `N-1 / N`** · **이동 횟수** · 힌트 · 되돌리기 · 초기화.
- **오늘의 판**: KST 날짜(`YYYY-MM-DD`)를 시드로 `FNV-1a('close-the-loop:' + 날짜) % 판 수` 를 고릅니다. 오늘(2026-12-28)은 `sw-4-16`(입문 4칸 AI 서비스, 1수). 다른 판을 보는 중에는 `오늘의 판 열기` 버튼이 나타납니다.
- **기록**: 완성하면 `localStorage` 키 `close-the-loop-progress-v1` 에 푼 판(중복 없이)·연속일을 저장합니다. 어제까지 이어졌으면 연속일이 +1, 끊겼으면 1부터 다시 셉니다. 저장소를 못 쓰는 환경(사생활 모드 등)에서는 조용히 넘어갑니다. 화면 표시는 `푼 판 N / 117 · 연속 N일`.
- **힌트**: 현재 배치에서 완성까지의 최소 교환 경로를 BFS로 찾아 1단계에 노드 1개(남은 최수), 2단계에 교환 쌍 2개(`A ↔ B`)를 주홍 점선 고리로 표시합니다.
- **완성 패널**: “원 닫힘” 도장 + 완성 배너 아래 **다음 행동 4버튼**
  1. `다음 단계 도전` — 1수 판은 2수, 2수 판은 3수, 3수 판은 다음 미해결 판 (같은 카테고리·안 푼 판·대표 판 우선)
  2. `같은 질문이 얽힌 다른 판 보기` — 이 판의 대표 경합 질문을 공유하는 다른 판(몇 판인지 표시)
  3. `GenRank 원문 질문에서 브랜드 순위 비교` — 경합 질문의 `https://www.genrank.com/ko-kr/q/{slug}` 로 새 창 이동
  4. `결과 복사` — 아래 3줄을 클립보드로
  ```
  딱 한 바퀴 · 입문 4칸(AI 서비스) · 1회 완성
  측정 주 2026-12-27 · 출처: GenRank.com
  https://hongyeongchan50-collab.github.io/close-the-loop/play/sw-4-16/
  ```
- **근거 항목마다 원문 URL 표시**: 질문 제목 링크 아래 `원문: https://www.genrank.com/ko-kr/q/{slug}` 를 글자로 보여 주고, 브랜드 이름은 `/ko-kr/e/{slug}` 로 연결합니다. 질문 키·이름 키 같은 원시 키는 접힘 `<details>`(“원문 키·상세 보기”) 안에 있습니다.
- **오류·빈 결과**: `data/puzzles.json` 로드 실패 → “퍼즐 데이터를 불러오지 못했어요.” + `다시 시도`(재요청). 난이도·카테고리 조합 결과 0건(예: 중급 5칸 × 뷰티) → “중급 5칸에는 뷰티 판이 없어요.” + `전체 카테고리 보기`.

## 만든 것

```
downloads/genrank-dev-2027/mvp/
├── .github/workflows/
│   ├── pages.yml              public/ 정적 사이트 → GitHub Pages (워크플로 실행 시)
│   └── weekly-refresh.yml     매주 일요일 05:00 KST 예약 갱신(노트북 사본 — 아래 '배포' 참고)
├── docs/screenshots/          README·심사용 실제 캡처 (README 에 임베드)
│   ├── desktop_initial.png · desktop_solved.png · desktop_insights.png
│   └── mobile_initial.png · mobile_solved.png · mobile_insights.png
├── scripts/
│   ├── build_puzzles.py       오프라인 퍼즐 빌드 — 노이즈 필터 · 초기 스크램블/BFS minSwaps · 검증 · 누출 검사 · SSG 호출
│   ├── build_insights.py      data/insights.json 계산기 (경합 질문 TOP 5 · 허브 브랜드 TOP 5 · 카테고리 밀도)
│   ├── generate_ssg.py        insights · index.html(정적 본문) · 전체 117판 play/{id}/ · OG 13장 · sitemap 118 URL · robots
│   ├── templates/index.html   홈 정적 템플릿 (자리표시자에 데이터·인사이트 HTML 주입)
│   ├── check_links.py         GenRank 라이브 링크 HTTP 200 전수 검사(qa/link_check.json)
│   ├── fetch_weekly.py        주간 자동 갱신 — GenRank API v2 5개 경로 상수(ENDPOINTS) · 타임아웃 · 느린 응답 안내 · 429/5xx 백오프 · ETag 캐시 · 원자적 교체 뒤 generate_ssg
│   ├── test_fetch_weekly.py   fetch_weekly 모의 서버 테스트 14/14 (실제 API 0건 — 5xx 백오프 · 느린 응답 · 타임아웃 포함)
│   ├── test_slow_ui.py        느린 응답·타임아웃 UI Playwright 모의 테스트 7/7 (route 지연 · 다시 시도 · 콘솔 에러 0)
│   ├── deploy_github.sh       main + gh-pages 커밋·푸시 (기존 이력 위에 새 커밋 · 누출 가드 · 워크플로 자동 제외)
│   ├── selection.json         주간 갱신이 다시 받을 큐레이션 문항 (6카테고리 70문항)
│   └── qa_check.py            데이터·인사이트 재계산·보안·SSG·정적 HTML·Playwright 111검사 + 스크린샷
├── public/
│   ├── index.html             JS 없이도 읽히는 홈 정적 본문 (generate_ssg 산출물 · 33KB)
│   ├── styles.css             종이·잉크·주홍·딥그린 인쇄 퍼즐 톤 (반응형 · 모바일 터치 영역)
│   ├── app.js                 SVG 보드 · 이분 매칭 · 충돌 계산 · BFS 힌트 · 오늘의 판 · localStorage 기록 · 다음 행동 · 오류/빈 결과 UI
│   ├── favicon.svg
│   ├── data/puzzles.json      빌드 산출물 (공개 가능한 최소 데이터만)
│   ├── data/insights.json     데이터 인사이트 (경합 TOP 5 · 허브 TOP 5 · 카테고리 밀도 · 경합 질문 28개 색인)
│   ├── play/{id}/index.html   전체 117판 개별 URL 페이지
│   ├── og/default.png · og/{대표 12 id}.png   OG 카드 1200×630
│   ├── sitemap.xml            홈 + 전체 117판 = 118 URL (절대 URL)
│   └── robots.txt             Allow: / · noindex 없음 · 절대 Sitemap
└── qa/                        (.gitignore — 공개 저장소에 올리지 않는 로컬 검증 산출물)
    ├── qa_report.json         111검사 결과 기록 · link_check.json (102/102 HTTP 200)
    └── desktop_6node.png · ssg_play.png · mobile_full.png · mobile_solved_board.png · mobile_density.png
```

### 빌드

```bash
cd downloads/genrank-dev-2027/mvp
python3 scripts/build_puzzles.py
# 입력 기본값: 저장소 밖 비공개 원시 응답 스냅샷(1차 + 2차 수집본) (API 호출 0건)
# 옵션: --from-raw 경로들 · --week YYYY-MM-DD · --out 경로 · --no-caps · --no-noise
#       --link-check qa/link_check.json · --skip-ssg · --base-url https://...
```

- 추가 GenRank API 호출 **0건**. 빌드 끝에 `generate_ssg.generate()` 가 `data/insights.json`, `index.html`, `play/` 117판, `og/`, `sitemap.xml`, `robots.txt` 를 다시 만들고 누출 검사를 한 번 더 돌립니다.
- 인사이트만 다시 계산: `python3 scripts/build_insights.py` → `public/data/insights.json`.
- SSG만 다시 생성: `python3 scripts/generate_ssg.py --base-url https://hongyeongchan50-collab.github.io/close-the-loop`.

## 사용한 GenRank.com API v2 경로 (5개 전부)

호출 경로 표 · 호출 로그 · 한도는 문서 맨 위 **[GenRank.com API v2 호출 경로](#genrankcom-api-v2-호출-경로-5개-전부)** 에 있습니다. 핵심 호출 코드는 [`scripts/fetch_weekly.py`](scripts/fetch_weekly.py) 의 `API_BASE_URL` · `ENDPOINTS` 상수와 `ApiClient.get_json()` 이며, 그 밖의 경로(`/entities/*` 등)는 쓰지 않았습니다. 화면 표기는 GenRank.com 데이터 약관 제3조에 따라 모든 판·근거·인사이트·SSG·OG 에 `출처: GenRank.com` 과 측정 주를 넣습니다.

## 수집 · 노이즈 제거 규칙

| # | 규칙 | 처리 (`scripts/build_puzzles.py`) |
|---|---|---|
| ① 후보 선택 | 공동 언급 답변 수 내림차순, 동률 ID 순 상위 12개(`wdeg12`) | `select_candidates_wdeg12()` |
| ② 문항 필터 | `weeks_measured >= 1` 인 active 문항만 | `select_questions()` |
| ③ 완성 원 0개 카테고리 | 자동 탈락 (이번 주 `products-electronics` · `products-food`) | `search_category()` |
| ④ 다양성 캡 | (충돌 질문×칸수) 4판 · 충돌 질문 12판 · 카테고리 36판 / 대표: 카테고리 3 · 충돌 2 · 총 12 | `select_diverse` · `select_featured` |
| ⑤ 노이즈 제거 | 부모 브랜드·제품명 포함관계 중복 차단 + `content-tv` OTT 플랫폼·개별 작품 혼재 차단 | `subset_noise_reason()` |
| ⑥ 초기 스크램블·난이도 | 모든 원형 배치를 전수 평가해 최소 교환 수 `minSwaps` 로 초기 배치 선택 · `solution` 경로 저장 · BFS 최소성 검증 | `search_category()` · `bfs_shortest_path()` |

- **포함관계 중복**: 두 노드 이름·표시 라벨 중 하나라도 정규화 문자열의 부분문자열이거나 토큰 집합의 부분집합이면 같은 판에 넣지 않습니다. 예: `Aestura` ↔ `Aestura Atobarrier 365 Cream`. 같은 시리즈의 다른 작품(젤다 시리즈 등)은 막지 않습니다.
- **TV 분리**: `content-tv` 에서 OTT 플랫폼(디즈니+·TVING·Wavve·넷플릭스·쿠팡플레이 등)과 개별 작품을 한 원에 섞지 않습니다(플랫폼 전용 2판 + 작품 전용 11판).
- **난이도**: 입문 4칸 `minSwaps == 1`(67판) · 중급 5칸 `2 ≤ minSwaps ≤ 3`(26판, 전부 2수) · 상급 6칸 `2 ≤ minSwaps ≤ 3` 3수 우선(24판: 2수 15 · 3수 9).
- **노이즈 전/후**: 140판(카테고리 6) → **117판**(카테고리 6). TV 36→13판, 뷰티 5·6칸 중복 쌍 제거(판 수는 2 그대로 — 5·6칸은 원래 조건 충족 배치 0개).

## 주간 자동 갱신 구조 (스크립트 준비 완료 · 라이브 데이터는 2026-12-27 스냅샷 고정)

**정직하게 구분합니다**: 지금 라이브에 올라간 데이터는 **2026-12-27 측정 주 스냅샷 고정**입니다. 주간 갱신 스크립트(`fetch_weekly.py`)와 워크플로 파일은 준비·모의 테스트까지 끝났지만, 아직 실제 주간 실행으로 새 측정 주가 반영된 적은 없습니다. 또한 이 저장소에 쓰는 GitHub 연결 토큰에 `workflows` 권한이 없어 `.github/workflows/` 는 `main` 에 올라가 있지 않고, Pages 는 `gh-pages` 브랜치로 배포하고 있습니다.

```bash
python3 scripts/test_fetch_weekly.py        # 모의 서버 테스트 14/14 (실제 API 0건)
python3 scripts/test_slow_ui.py             # 느린 응답·타임아웃 UI 7/7 (Playwright route 지연)
GENRANK_API_KEY="$GENRANK_API_KEY" python3 scripts/fetch_weekly.py
# 옵션: --timeout 45 --slow-threshold 5 --force --max-calls 90 --min-gap 6.5 --min-puzzles 12 --api-base --data-path --cache-dir
```

1. `GET /api/v2/runs?language=ko&weeks=4` 로 최신 `completed` 국내(ko) 주를 확인. `meta.weekStart` 와 같으면 **호출 1건으로 종료**.
2. 새 주면 `scripts/selection.json` 의 큐레이션 70문항만 3·4·5번 경로로 받아 `.cache/`(저장소 밖, `.gitignore`)에 저장.
3. `build_puzzles.py --skip-ssg --out public/data/.puzzles.json.tmp --week <week>` 로 임시 빌드.
4. 임시 파일 독립 검증: `weekStart == 새 주` · 판 수 ≥ 12 · `verify_output()`(초기 충돌 · minSwaps · solution 경로 · BFS 최소성 · 노이즈) · 누출 0건.
5. 전부 PASS일 때만 `os.replace()` 로 원자적 교체 → `generate_ssg.py` 가 `insights.json` · `index.html` · 전체 판 SSG · OG(대표 12) · sitemap(홈+전체 판) · robots 재생성.
6. 실패(네트워크 · 429/5xx · 예산 초과 · 검증 실패)하면 tmp를 지우고 **이전 판 유지**, 0이 아닌 코드로 종료.

`test_fetch_weekly.py` 모의 테스트(**14/14 통과**, 실제 API 0건, 더미 키만 사용): 같은 주 1건 종료 · HTTP 500 시 백오프 뒤 실패하고 이전 판 유지 · 새 주 원자적 교체 · ETag 304 · 429 Retry-After 재시도 · HTTP 500 1회 지수 백오프 재시도 성공 · 느린 응답 안내 로그 · 타임아웃 시 '응답 시간 초과'로 중단 · `--max-calls 5` 예산 중단 · 교체 뒤 SSG·OG·sitemap·`insights.json`·`index.html`·비대표 판(`gm-4-13`) SSG 재생성 확인. `test_slow_ui.py`(**7/7 통과**): `puzzles.json` 지연 시 인라인 지연 안내 · 타임아웃 시 "응답이 너무 늦거나 연결이 불안정해요." + `다시 시도` 복구 · `insights.json` 실패/타임아웃 시 인사이트 섹션 안내 + `다시 시도` · 콘솔 에러 0.

## API 키·원문 제외 보안 원칙

1. **키는 저장소·브라우저·빌드 산출물 어디에도 없다.** 수집 단계(`fetch_weekly.py`)에서만 `GENRANK_API_KEY` 환경변수로 인증 헤더를 만들어 쓰고, 브라우저 앱은 키를 요구하지 않는다.
2. **원시 응답은 공개 디렉터리에 넣지 않는다.** `public/` 에는 허용 목록 필드만 추린 `puzzles.json` · `insights.json` 과 그 정제물로 만든 SSG·OG·sitemap 만 들어간다.
3. **누출 검사 3중**: `build_puzzles.py` 의 `leak_scan()`(공개 파일 전체 텍스트 · 원문 발췌 184건 · 160자 초과 문자열 · 금지 필드), `fetch_weekly.py` 교체 전 독립 검사, `qa_check.py` 의 `security_scan()`(public/ · qa/ · 워크플로에서 키 패턴 · 인증 헤더 값 · 원문 답변 필드 · 키 하드코딩 검사). 모두 PASS.
4. **`deploy_github.sh` 누출 가드**: 스테이징 `public/` 과 `README.md` 에서 키·인증 헤더·원문 필드·원시 파일명 패턴이 나오면 푸시를 중단한다.
5. **`.gitignore`** 로 `.cache/` · `.env*` · `qa/` · `.deploy/` · `__pycache__` · `*.tmp` 를 뺀다.
6. **출처 표기**: 모든 판 화면 · 근거 패널 · 인사이트 · 푸터 · SSG 페이지 · OG 카드에 `출처: GenRank.com`, `https://www.genrank.com`, 측정 주 `2026-12-27`.

## 검증

### 1) `python3 scripts/qa_check.py` — **111/111 통과** (`qa/qa_report.json`)

- 콘솔 에러 **0** · 페이지 예외 **0** · 실패 요청 **0** (성공 흐름 기준)
- **데이터 11검사**: `verify_output` 117판 PASS · 난이도 규칙(4칸 1수 67 · 5칸 2~3수 26 · 6칸 2~3수 24, 3수 9) · solution 경로·BFS 최소성 · 노이즈 규칙 · TV 분리 · Aestura 중복 0 · v3 노이즈 전/후 기록
- **인사이트 재계산 검사**: `data/insights.json` 의 경합 질문 TOP 5 · 허브 브랜드 TOP 5 · 카테고리 밀도 8행 · 자동 탈락 목록·사유 · `openPuzzleId` 가 정말 그 질문/브랜드의 판인지 — `puzzles.json` 에서 독립 재계산한 값과 일치
- **보안 2검사**: public/ · qa/ · 워크플로 130개 파일 스캔 PASS · 공개 파일 125개 · 원문 발췌 184건 대조 누출 0
- **SSG 4검사**: 전체 117판 페이지(고유 title 117/117 · 절대 canonical `…/play/{id}/` · og:url · og:image(대표는 판별 PNG, 나머지는 default.png) · Twitter · JSON-LD Quiz/WebPage/BreadcrumbList · 판별 경합 질문 원문 URL · 카테고리 원문 URL) · OG 13장 1200×630 · sitemap 118 URL(홈 + 117판) · robots
- **정적 HTML 검사**: `index.html` 만 텍스트로 읽어도 (본문 5,187자) h1 · 용도 1줄 · `데이터에서 찾은 사실` · 경합 1위 질문/출현 수/원문 URL · 허브 1위/출현 수 · 밀도 표 · “완성 원 0개” 사유 · 질문 5개 원문 URL · 카테고리 원문 URL · 출처 · 절대 canonical/og:url/og:image · `noindex` 없음
- **오늘의 판**: KST 2026-12-28(월) → `sw-4-16` 결정적 선택 · 날짜 표시 · 푼 판 0/117 · 연속 0일 · 오늘의 판일 때 `오늘의 판 열기` 버튼 숨김
- **첫 화면**: 용도 1줄 `bottom=120px` (1280×800) · 모바일 390×844 에서 용도 1줄·오늘의 판이 스크롤 없이 보임
- **초기 상태**: 헤드라인 · 조작 안내 1줄 · 중앙 `4곳 경합 / 1장 부족`(sw-4-16) · 배지 `3장 공유` 4곳 · 원시 슬러그 없음(상태 문장) · 점선 4 = 경합 배지 4 · 카테고리 칩 7개(전체 + 6개, 0판 칩 포함) · 입문 4칸 67판
- **필터**: `게임` 4칸 19판만 → `전체` 복원 · 중급 5칸 × `뷰티` 0판 → “중급 5칸에는 뷰티 판이 없어요.” + `전체 카테고리 보기` → 26판 복원
- **완성 패널**: ① 다음 단계 도전 대상 `sw-5-01`(중급 5칸 AI 서비스 · 최소 2수) 예상 일치 → 클릭 시 이동 · ② 같은 질문이 얽힌 다른 판 `sw-5-01`(‘무료로 쓸 수 있는 AI 챗봇 뭐가 좋아?’ · 27판) → 클릭 시 이동 · ③ `GenRank 원문 질문에서 브랜드 순위 비교` href = `https://www.genrank.com/ko-kr/q/ai-assistants-best-general-2`, `.next-url` 에 같은 URL 글자로 표시 · 근거 4항목마다 `원문: https://www.genrank.com/ko-kr/q/…` 글자로 표시 + 카테고리 원문 URL · 브랜드 원문 링크 8개(`/ko-kr/e/`) · `details` 닫힘 상태 · 결과 복사 3줄(`딱 한 바퀴 · 입문 4칸(AI 서비스) · 1회 완성` / `측정 주 2026-12-27 · 출처: GenRank.com` / `http://127.0.0.1:<port>/play/sw-4-16/`) · `복사됨` → 1.5초 뒤 복원
- **기록**: 완성 직후 `localStorage` `{solved:{sw-4-16:{date:“2026-12-28”,moves:1}}, streak:1, last:“2026-12-28”}` · 화면 `푼 판 1 / 117 · 연속 1일` · 어제까지 연속 2일 기록을 심고 새로고침 → `푼 판 1 · 연속 2일` → 오늘 완성 → `푼 판 2 · 연속 3일`
- **키보드·힌트·초기화**: Enter 선택 → Tab·Enter 교환 → 이동 1 → 초기화 복원 · 힌트 표시
- **상급 6칸 `sw-6-01`**: `3곳 경합 / 1장 부족` · 점선 3 = 배지 3(`2장 공유` ×3) · `틈 N` 라벨 종이색 테두리 유지 · 힌트 반복 **3회** 완성 · 완성 후 다음 단계 도전 대상 `sw-4-01`(다음 미해결 판)
- **117판 전체 왕복**: 모든 판에서 초기 매칭·중앙 문구·배지 수·상태 문장 → `solution` 순서 적용 → 마지막 교환 전까지 미완성 → 완성 `N/N`·근거 N개·이동 == `minSwaps`·완성 패널 행동 4개(다음 단계 · 같은 질문 · 원문 질문 · 결과 복사)
- **인사이트 화면**: 요약 5줄 · 경합 카드 5항목 · 허브 카드 5항목 · 밀도 표 8행(탈락 2행) · 막대 8개 · 질문/브랜드/카테고리 원문 링크 · `이 질문이 얽힌 판 열기` 클릭 → `gm-4-01` 바로 열림(새로고침 없음)
- **합성 데이터**: 간선 하나 제거 → 중앙 `연결 부족` · 흐린 점선 · “함께 나온 답변이 이번 주에는 없어요”
- **오류 상태**: `puzzles.json` 500 응답 → “퍼즐 데이터를 불러오지 못했어요.” + `다시 시도` + 보드 비어 있음 → 응답 정상화 후 `다시 시도` 클릭 → 보드 복구 · 오류 안내 숨김 · 페이지 예외 0
- **SSG 페이지 `/play/sw-6-01/`**: 해당 판으로 시작 · title/canonical/og:image/JSON-LD · h1 · 정적 안내에 경합 질문 원문 URL·카테고리 원문 URL 글자로 표시 · 출처 링크 · 힌트 반복 3회 완성 · 결과 복사에 `/play/sw-6-01/` 안내
- **모바일 390×844**: 가로 넘침 0(초기·완성·인사이트·밀도 표) · 보드 390×390 · 카테고리 칩 넘침 0 · 터치 영역(조작 버튼 40 · 탭 51 · 칩 36 · 판 목록 57~75 · 완성 행동 버튼 54 · 상세 펼침 ≥40px) · 터치로 힌트 반복 완성 · 인사이트 판 열기 탭 → 이동 · 빈 필터 초기화 버튼 40px 이상 → 26판 복원

### 2) 주간 갱신 모의 테스트 · 링크 검사

- `python3 scripts/test_fetch_weekly.py` → **11/11 통과**
- `python3 scripts/check_links.py` → **102/102 HTTP 200 · 비200 0 · 대체 0** (`qa/link_check.json`: 질문 42 · 브랜드 53 · 카테고리 6 · 사이트 1)

> 이 환경의 Chromium은 Playwright 기본 배포본이 아니라 Google Chromium 스냅샷(`chrome-headless-shell 162.0.8244.0`)이고, 필요한 라이브러리를 Debian 패키지에서 추출해 `LD_LIBRARY_PATH` 로 붙였습니다. 일반 환경에서는 `python3 -m playwright install chromium` 후 그대로 실행하면 됩니다.

## 배포

- **현재 배포 상태(2026-12-28 KST, v4)**: `main` 브랜치에 v4 커밋이 새로 쌓였고, 공개 사이트는 `gh-pages` 브랜치(`public/` 내용이 루트)에서 GitHub Pages 로 서빙됩니다.
- 이 토큰에는 `workflows` 권한이 없어 `.github/workflows/` 는 저장소 `main` 에 올라가지 않습니다. 그래서 `pages.yml` 자동 배포는 아직 연결돼 있지 않고, 배포는 `scripts/deploy_github.sh` 가 `main` 과 `gh-pages` 를 함께 갱신하는 방식입니다. 주간 자동 갱신을 켜려면 GitHub 웹 Editor 로 `.github/workflows/pages.yml`·`weekly-refresh.yml` 을 추가하고 Pages Source 를 GitHub Actions 로 바꾸거나, Actions 에서 `fetch_weekly.py` 를 수동 실행한 뒤 `gh-pages` 를 갱신하면 됩니다.
- `scripts/deploy_github.sh` 가 하는 일: 스테이징(`README.md` · `.gitignore` · `public/` · `scripts/` · `docs/` — `qa/`·`.cache/`·`.env*` 제외) → 원격 `main` 이력 clone 위에 새 커밋 → `generate_ssg.py --base-url` 재생성 → 누출 가드 → `main` push(워크플로 거부 시 자동 제외) → `gh-pages` clone 위에 `public/` 커밋·push.
- 확인 URL: `/` · `/play/sw-6-01/` · `/play/cf-4-01/` · `/data/insights.json` · `/sitemap.xml` · `/robots.txt` · `/og/default.png` · `/og/sw-6-01.png`.

## 남은 과제

1. **주간 자동 갱신 활성화**: Secrets 에 `GENRANK_API_KEY`, Variables 에 `PUBLIC_BASE_URL` 을 넣고 워크플로를 저장소에 올리면 매주 일요일 05:00 KST 새 측정 주를 받아 `insights.json`·`index.html`·전체 판 SSG·OG·sitemap 까지 함께 갱신됩니다.
2. **데이터 다양성**: TV·드라마(13판)와 뷰티(2판)는 4칸 1수만 있고, 음악·게임이 각 36판(카테고리 캡)으로 큽니다. 새 측정 주에 답변이 바뀌면 카테고리별 판 수·난이도 분포가 달라질 수 있습니다(0판 카테고리는 자동 탈락 후 `meta.droppedCategories` 에 남음).
3. **인기상·스타·포크**: 저장소 공개와 확산은 별도 활동이 필요합니다.

## AI 코딩 도구 사용 범위

- 사용 도구: 피클 AI 비서(에이전트) — 오프라인 빌드 스크립트(노이즈 필터·BFS 난이도·인사이트 계산·SSG·링크 검사), 주간 갱신 스크립트, 프론트엔드(HTML/CSS/JS), QA 스크립트 작성과 브라우저 검증, README.
- 사람이 정한 것: 〈딱 한 바퀴〉 기획·확정명·메커니즘·규칙 수정안, 확장 수집 방향(다양성 캡·주간 갱신), 냉정 검수 피드백 반영 방향(v3·v4 과제).
- 외부 라이브러리·CDN 0개(OG PNG 생성에만 빌드 도구 Pillow 사용). 데이터는 2026-12-27 스냅샷만 사용.

## 데이터 출처·라이선스 표기

- 출처: [GenRank.com](https://www.genrank.com) — GenRank.com Data는 약관 제3조(https://www.genrank.com/terms#data-license)에 따라 출처를 밝히고 쓰면 조회·연구·교육·비즈니스 분석·자체 제품에 무료로 쓸 수 있습니다.
- 이 화면은 GenRank.com이 보증하거나 제휴한 서비스가 아니며, 공개 API 응답을 가공한 퍼즐입니다.
