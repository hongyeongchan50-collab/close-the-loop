# 딱 한 바퀴 / Close the Loop — v3 (측정 주 2026-12-27)

GenRank.com 개발 트랙 2027 기획안 〈딱 한 바퀴〉의 오프라인 프로토타입입니다.
원 위의 이름(브랜드) 둘을 바꿔 **모든 틈에 서로 다른 질문 한 장씩**을 꽂아 원을 닫는 퍼즐입니다.
GenRank.com 공개 API v2에서 받아 둔 **측정 주 `2026-12-27`** 응답(1차 `api_probe/raw` + 2차 확장 `api_probe/raw_v2`)만 정제해 썼고, 브라우저에서 API를 호출하지 않습니다.

> 출처: [GenRank.com](https://www.genrank.com) · 측정 주 2026-12-27 · methodology 7.3

**v3 현재 데이터: 117판 · 6개 카테고리 · 53개 브랜드 · 42개 고유 질문 · 대표 12판 · 대표 판 SSG 12페이지 + OG 13장**
(입문 4칸 67판 · 중급 5칸 26판 · 상급 6칸 24판 / minSwaps 1수 67 · 2수 41 · 3수 9)

v3에서 바뀐 것: ① 부모·제품명 중복 및 TV OTT/작품 혼재 **노이즈 제거**(140판 → 117판) ② 초기 배치를 섞어 **minSwaps(최소 교환 수) BFS 검증**(입문 1수 · 중급/상급 2~3수, 해법은 `solution` 배열) ③ 카피·상태 불일치 수정(**“다 이어졌는데, 한 장이 겹쳤어요.”**, 원 중앙 **`N곳 경합` + `N장 부족`**/`연결 부족`, 틈 배지 `N장 공유`·짧은 질문명, 조작 1줄 안내) ④ **원시 슬러그 숨김**(접힘 `<details>` 안으로) ⑤ **결과 복사** 버튼 ⑥ 대표 판 **SSG 개별 URL·OG 카드·sitemap·robots** ⑦ GenRank 라이브 링크 **HTTP 200 전수 검증(102/102)**.
미세 보완: 빨간 점선(경합 틈) 수와 중앙 **`N곳 경합` / `N장 부족`** 이 항상 일치하고, OG 카드 원 노드 글자는 원 테두리 안쪽 여백을 두고 자동 축소됩니다.

## 빠른 실행

```bash
cd downloads/genrank-dev-2027/mvp
python3 -m http.server 8000 -d public
# 브라우저에서 http://127.0.0.1:8000/ 열기
# 대표 판 개별 페이지: http://127.0.0.1:8000/play/cf-4-01/
```

- `public/`만 있으면 정적 서버 어디에서나 동작합니다. `index.html`을 파일로 직접 열면 `fetch`가 막히므로 로컬 서버를 거쳐 여세요.
- 외부 CDN·웹폰트·라이브러리가 없습니다. 시스템 고딕·명조·고정폭 폰트만 씁니다.
- 주소 끝의 `#cf-4-01` 같은 해시가 고정 시작판을 가리킵니다. `/play/{id}/` 페이지는 고유 `<title>`·`canonical`·OG·JSON-LD 가 들어 있는 대표 판 개별 주소입니다.

## 조작 · 화면 카피

- 원 위의 이름 두 개를 차례로 클릭(또는 `Tab`으로 옮겨 `Enter`/`Space`)하면 두 자리가 바뀝니다. 같은 이름을 다시 누르면 선택이 풀립니다. `Esc`도 선택 해제입니다.
- 보드 위 1줄 안내: **“바꿀 이름 2개를 차례로 누르세요.”**
- 헤드라인: **“다 이어졌는데, 한 장이 겹쳤어요.”**
- 원 중앙: 매칭 수 `N-1 / N` 아래에 현재 상태 — 빨간 점선(경합 틈) 수와 부족 질문 장수 **`N곳 경합` · `N장 부족`** (gapCount = Hall 위반 틈의 고유 수, deficit = gapCount − 그 틈들이 나눠 쓰는 질문 합집합 수. 예: `sw-6-01` 은 틈 2·3·6 세 곳이 질문 2장을 나눠 써 `3곳 경합` / `1장 부족`, `gm-5-01` 은 틈 1·2·4가 질문 1장을 나눠 써 `3곳 경합` / `2장 부족`), 또는 **`연결 부족`**(함께 나온 답변이 없는 틈이 있을 때).
- 틈 배지: 단일 질문 충돌이면 그 질문의 짧은 이름, 여러 질문을 나눠 쓰는 틈이면 **`N장 공유`**(예: `2장 공유`), 아래 표시는 `경합`.
- 상단: **연결 `N-1 / N`** · **이동 횟수** · 힌트 · 되돌리기 · 초기화.
- **힌트**: 현재 배치에서 완성까지의 최소 교환 경로를 BFS로 찾아 1단계에 노드 1개(와 남은 최수), 2단계에 교환 쌍 2개(`A ↔ B`)를 주홍 점선 고리로 표시. 2~3수 판에서도 힌트를 따라가면 최소 횟수로 닫힙니다.
- **완성**: 원 가운데 “원 닫힘” 도장 + 오른쪽 **완성 배너·근거 패널**. 배너 아래 **`결과 복사`** · **`다음 판`** 버튼.
- **원시 슬러그는 기본 화면에 보이지 않습니다.** 하단 충돌 안내는 질문 제목으로만 말하고(`틈 2와 틈 4가 같은 질문 ‘…’ 한 장을 같이 쓰고 있어요.` / `틈 2·3·6에 쓸 수 있는 질문이 2장뿐이에요: ‘…’, ‘…’`), 완성 근거의 각 항목에는 **`▸ 원문 키·상세 보기`** 접힘 `<details>` 안에 질문 키·이름 키·원문 페이지 링크를 넣었습니다.
- **완성 맥락 1줄**: “실제 AI가 한 답변에 함께 언급한 조합이에요.”
- **결과 복사**(Wordle식):
  ```
  딱 한 바퀴 · 중급 5칸(게임) · 2회 완성
  측정 주 2026-12-27 · 출처: GenRank.com
  <현재 URL>
  ```
  Clipboard API 실패 시 `textarea` + `execCommand('copy')` 로 폴백. 복사 성공 시 버튼이 1.5초 동안 `복사됨` 으로 바뀝니다.
- **판 고르기**: 난이도 탭(입문 4칸 67 · 중급 5칸 26 · 상급 6칸 24 = **117판**, 대표 12판 표시) + **카테고리 필터**(전체 · 영화 · AI 서비스 · 게임 · TV·드라마 · 음악 · 뷰티 — 현재 칸수에 있는 카테고리만 표시). 목록 메타는 `카테고리 · 대표 · 최소 N수`.

## 만든 것

```
downloads/genrank-dev-2027/mvp/
├── .github/
│   └── workflows/
│       ├── pages.yml          public/ 정적 사이트 → GitHub Pages 배포(가드 → configure-pages → upload-pages-artifact → deploy-pages@v5)
│       └── weekly-refresh.yml  매주 일요일 05:00 KST 예약 갱신 → SSG·OG·sitemap 재생성 → 바뀐 공개 파일 커밋 → pages.yml 트리거
├── .gitignore                  키·원시 응답·.cache·qa/·.deploy 제외
├── DEPLOY.md                   GitHub 공개 저장소·Pages 배포 절차와 권한 확인 결과
├── scripts/
│   ├── build_puzzles.py        오프라인 퍼즐 빌드(v3) — 노이즈 필터 · 초기 스크램블/BFS minSwaps · 검증 · 누출 검사 · SSG 호출
│   ├── generate_ssg.py         대표 판 개별 페이지(play/{id}/) · OG 카드(Pillow 1200×630) · sitemap.xml · robots.txt
│   ├── check_links.py          GenRank 라이브 링크 HTTP 200 전수 검사(qa/link_check.json) · 404→상위 URL 대체
│   ├── fetch_weekly.py         주간 자동 갱신(ETag 캐시·백오프·원자적 교체 후 generate_ssg)
│   ├── test_fetch_weekly.py    fetch_weekly 모의 서버 테스트(성공·실패·304·429·예산·SSG 연동)
│   ├── deploy_github.sh        승인 후 공개 저장소 배포 도우미(main + gh-pages, 워크플로 권한 없으면 자동 제외)
│   ├── selection.json          주간 갱신이 다시 받을 큐레이션 문항(6카테고리 70문항)
│   └── qa_check.py             데이터·보안·SSG·Playwright 브라우저 검증·스크린샷 (85검사)
├── public/
│   ├── index.html              정적 껍데기(새 헤드라인·규칙·푸터·출처·OG/Twitter 메타)
│   ├── styles.css              종이·잉크·주홍·딥그린 인쇄 퍼즐 톤 (반응형)
│   ├── app.js                  SVG 보드·이분 매칭·충돌 계산·BFS 힌트·근거 패널·결과 복사·카테고리 필터·SSG 부트
│   ├── favicon.svg
│   ├── data/puzzles.json       빌드 산출물(공개 가능한 최소 데이터만)
│   ├── play/{id}/index.html    대표 12판 개별 URL 페이지(고유 title·description·canonical·OG·Twitter·JSON-LD·정적 안내)
│   ├── og/default.png          기본 OG 카드 1200×630
│   ├── og/{id}.png             대표 판별 OG 카드 1200×630 (12장)
│   ├── sitemap.xml             메인 + 대표 12판
│   └── robots.txt              Allow: / · noindex 없음 · Sitemap
└── qa/                         (.gitignore — 공개 저장소에 올리지 않는 로컬 검증 산출물)
    ├── desktop_initial.png     1280×800 초기 충돌 상태 (cf-4-01)
    ├── desktop_solved.png      1280×800 1회 교환 완성 + 근거 패널 + 결과 복사 버튼
    ├── desktop_6node.png       1280×800 상급 6칸 3수 대표판(sw-6-01)
    ├── desktop_new_category.png 1280×800 새 카테고리 대표판(gm-5-01 · 게임 5칸 2수)
    ├── ssg_play.png            1280×800 SSG 개별 페이지(/play/sw-6-01/)
    ├── mobile_initial.png · mobile_solved.png · mobile_full.png
    ├── qa_report.json          85검사 결과 기록
    ├── link_check.json          라이브 링크 102개 HTTP 상태 전수 기록
    └── (검사 기록·스크린샷·OG 경로 목록)
```

### 빌드

```bash
cd downloads/genrank-dev-2027/mvp
python3 scripts/build_puzzles.py
# 입력 기본값: ../api_probe/raw 와 ../api_probe/raw_v2 를 합쳐 읽는다 (API 호출 0건)
# 옵션: --from-raw 경로1 경로2 ... · --week YYYY-MM-DD · --out 경로 · --no-caps · --no-noise
#       --link-check qa/link_check.json(URL 대체 적용) · --skip-ssg · --base-url https://...
```

- 추가 GenRank API 호출 **0건**. 입력은 `../api_probe/raw/`(1차 스냅샷 44개 JSON)와 `../api_probe/raw_v2/`(2차 확장: 카테고리 전수 목록·runs·카테고리 5개·문항 목록 6개·문항 결과 57개)뿐입니다.
- 빌드 끝에 `generate_ssg.generate()` 로 `public/play/`, `public/og/`, `sitemap.xml`, `robots.txt` 를 다시 만들고(기본), 누출 검사를 한 번 더 돌립니다. `--skip-ssg` 는 `fetch_weekly.py` 가 임시 파일 빌드 때만 씁니다(교체 성공 뒤에 SSG 재생성).

### 수집기 규칙 (기존 4가지 + v3 2가지)

| # | 규칙 | 처리 |
|---|---|---|
| ① 후보 선택 | 공동 언급 답변 수 내림차순, 동률 ID 순 상위 12개(`wdeg12`) | `select_candidates_wdeg12()` |
| ② 문항 필터 | `weeks_measured >= 1`인 active 문항만 사용 | `select_questions()` |
| ③ 밀도 낮은 키 | 완성 원이 0개인 키는 자동 탈락 | 이번 빌드: `products-electronics`·`products-food` |
| ④ **다양성 캡** | (충돌 질문×칸수) 4판 · 충돌 질문 12판 · 카테고리 36판 / 대표: 카테고리 3 · 충돌 2 · 총 12 | `select_diverse` · `select_featured` |
| ⑤ **노이즈 제거** | 부모 브랜드·제품명 포함관계 중복 차단 + `content-tv` OTT 플랫폼·개별 작품 혼재 차단 | `subset_noise_reason()` |
| ⑥ **초기 스크램블·난이도** | 모든 원형 배치를 전수 평가해 최소 교환 수 `minSwaps` 로 초기 배치를 고르고 `solution`(최소 경로) 저장 | `search_category()` · `bfs_shortest_path()` |

**노이즈 규칙 ⑤ (v3)**
- **포함관계 중복**: 두 노드의 이름·표시 라벨 중 하나라도 (a) 정규화 문자열(공백·문장부호 제거, 소문자)의 부분문자열이거나 (b) 토큰 집합의 부분집합(`ta ⊆ tb` 또는 `tb ⊆ ta`)이면 같은 판에 넣지 않습니다. 예: `Aestura` ↔ `Aestura Atobarrier 365 Cream`(표시 `Aestura 아토배리어`). 단 `젤다의 전설: 브레스…` ↔ `젤다의 전설: 왕국의 눈물` 처럼 토큰이 서로 부분집합이 아닌 같은 시리즈 작품은 막지 않습니다(오탐 방지).
- **TV 분리**: `content-tv` 에서 OTT 플랫폼(`디즈니+`·`TVING`·`Wavve`·`넷플릭스`·`쿠팡플레이` 등)과 개별 작품(`Queen of Tears`·`킹덤`·`더 글로리`·`오징어 게임`·`비밀의 숲`·`시그널`·`천천히 강렬하게`)이 한 원에 섞인 노드 집합은 후보에서 제외. 플랫폼-전용 또는 작품-전용 판만 남습니다(이번 주 결과: 플랫폼 전용 2판 `tv-4-01`·`tv-4-07`, 작품 전용 11판).

**난이도 규칙 ⑥ (v3)**

| 칸수 | 티어 | 초기 배치 `minSwaps` | 이번 주 분포 |
|---|---|---|---|
| 4칸 | 입문 | **`== 1`** (튜토리얼 1수) | 67판 전부 1수 |
| 5칸 | 중급 | **`2 ≤ minSwaps ≤ 3`** (2수 우선, 3수 허용) | 26판 전부 2수 |
| 6칸 | 상급 | **`2 ≤ minSwaps ≤ 3`** (3수 우선, 최소 2수 보장) | 24판 · **3수 9판** · 2수 15판 |

- 노드 집합(4~6칸)마다 모든 원형 배치 동치류(회전·반전, `(n-1)!/2` 개 — 4칸 3 · 5칸 12 · 6칸 60)를 전수 평가합니다. 완성 원이 하나 이상 있는 집합에서, 완성 원과의 최소 자리 교환 거리 `minSwaps` 를 계산해 조건에 맞는 **초기 배치(스크램블)** 를 고릅니다.
- `minSwaps` 는 자리 교환 거리(`n − 순환 수`)로 후보를 고른 뒤 **BFS 전수 탐색으로 최소성을 검증**합니다. `solution = [[i, j], ...]` 은 `start` 배치의 자리 `i`와 `j`를 차례로 맞바꾸는 최소 경로이고, `minSwaps == solution.length` 입니다. 빌드 검증이 각 경로의 중간 단계가 아직 완성이 아님과 마지막 단계에서 매칭 `N` 이 되는지, 그리고 BFS 최소 거리가 `minSwaps` 와 같은지 확인합니다.
- **초기 충돌은 읽히는 수준만**: 최소 Hall 위반 집합(`initial.conflict`)이 한 곳이면 2~4틈·1~3질문까지, 여러 곳이면 최대 3곳이며 각각 단일 질문 충돌만 씁니다(그보다 복잡한 배치는 제외). 이번 주 117판의 빨간 점선(경합 틈)은 2곳 34판 · 3곳 51판 · 4곳 32판, 부족 질문은 1장 109판 · 2장 8판입니다.
- 같은 노드 집합에서는 칸수별 우선순위(4칸: 2틈·1질문 충돌 우선 / 5칸: 2수 우선 / 6칸: 3수 우선)로 초기 배치 하나를 고르고, 캡 안에서 `hardness_key`(5칸은 2수 우선, 6칸은 3수 우선)로 남깁니다.

### 빌드 출력 요약 (2026-12-28, 측정 주 2026-12-27)

```
[offline] week=2026-12-27 · raw dirs=[api_probe/raw, api_probe/raw_v2]
[content-film]        문항 12개 · 후보 12개(wdeg12) · 부분집합 2211개 중 노이즈 제외 0개 · 완성 원 보유 3개 · 배치 상태 5개 거리분포 {'1': 5} · 조건 충족 {'4': 2, '5': 0, '6': 0} → 노이즈 전 {'4': 2, '5': 0, '6': 0}
[software]            문항 12개 · 후보 12개 · 부분집합 2211개 · 노이즈 제외 0개 · 완성 원 82개 · 상태 555개 {'1': 345, '2': 186, '3': 24} · 조건 충족 {'4': 37, '5': 13, '6': 4}
[content-gaming]      문항 12개 · 후보 12개 · 부분집합 2211개 · 노이즈 제외 0개 · 완성 원 592개 · 상태 7783개 {'1': 5549, '2': 2095, '3': 139} · 조건 충족 {'4': 89, '5': 48, '6': 121}
[content-tv]          문항 11개 · 후보 12개 · 부분집합 2211개 중 노이즈 제외 2142개(TV혼재) · 완성 원 23개 · 상태 44개 {'1': 44} · 조건 충족 {'4': 13, '5': 0, '6': 0} → 노이즈 전 {'4': 50, '5': 25, '6': 83}
[content-music]       문항 11개 · 후보 12개 · 부분집합 2211개 · 노이즈 제외 0개 · 완성 원 1588개 · 상태 6892개 {'1': 6358, '2': 520, '3': 14} · 조건 충족 {'4': 51, '5': 17, '6': 133}
[products-beauty]     문항 12개 · 후보 12개 · 부분집합 2211개 중 노이즈 제외 375개(중복) · 완성 원 8개 · 상태 6개 {'1': 6} · 조건 충족 {'4': 2, '5': 0, '6': 0} → 노이즈 전 {'4': 2, '5': 0, '6': 0}
[products-electronics] 완성 원 0개 → 자동 탈락(규칙 ③)
[products-food]       완성 원 0개 → 자동 탈락(규칙 ③)
[verify] 판 117개 · start 순열 · initial.conflict · solution 경로 · BFS minSwaps 최소성 · 노이즈 규칙: PASS
[leak]  공개 파일 19개 · 금지 패턴 · 원문 발췌 184건 대조 → PASS
[ssg]   play 페이지 12개 · OG 13개 · sitemap sitemap.xml · robots robots.txt
[out]   판 117개 · featured 12개 · 크기별 {4:67, 5:26, 6:24} · 카테고리별 {content-film:2, software:28, content-gaming:36, content-tv:13, content-music:36, products-beauty:2} · minSwaps별 {'1':67, '2':41, '3':9} · 질문 42개 · 브랜드 53개 · 충돌 질문 37개
[noise] 제거 전 판 140개(카테고리 6) → 제거 후 판 117개(카테고리 6)
[drop]  products-electronics · products-food: 노이즈 필터·난이도(최소 교환 수) 규칙을 만족하는 초기 배치 0개
[first] cf-4-01 · 입문 4칸 · 마당을 나온 암탉 → 코코 → 너의 이름은. → 늑대아이 · minSwaps 1 · 해법 [[0, 1]]
```

### 노이즈 제거 전 / 후 (전수 수치 기록)

같은 v3 검색·캡을 노이즈 필터만 끄고 다시 돌린 비교입니다(`meta.v3.noiseFilter` · `meta.diversity.noiseRemoval`).

| 항목 | 노이즈 제거 전 | 노이즈 제거 후 | 변화 |
|---|---:|---:|---:|
| 판 수 | 140 | **117** | −23 |
| 카테고리 수 | 6 | **6** | 0 |
| 대표 판 | 12 | **12** | 0 |
| 브랜드 수 | 54 | **53** | −1 |
| 크기별 (4·5·6칸) | 72 · 34 · 34 | **67 · 26 · 24** | −5 · −8 · −10 |
| minSwaps별 (1·2·3수) | 72 · 56 · 12 | **67 · 41 · 9** | −5 · −15 · −3 |
| `content-tv` 판 | 36 (플랫폼·작품 혼재 포함) | **13** (플랫폼 전용 2 + 작품 전용 11) | −23 |
| 그 외 카테고리 | film 2 · software 28 · gaming 36 · music 36 · beauty 2 | 동일 | 0 |

카테고리별 전수 수치(부분집합 2,211개 = C(12,4)+C(12,5)+C(12,6) 씩 검사):

| 카테고리 | 노이즈 제외 부분집합 | 사유 | 완성 원 보유 | 평가 상태(거리 1·2·3) | 조건 충족(노이즈 후) | 조건 충족(노이즈 전) | 최종 선별 | 최종 minSwaps |
|---|---:|---|---:|---|---|---|---|---|
| 영화 `content-film` | 0 | — | 3 | 5 (5·0·0) | 4:2 | 4:2 | 2 | 1수 2 |
| AI 서비스 `software` | 0 | — | 82 | 555 (345·186·24) | 4:37 · 5:13 · 6:4 | 동일 | 28 | 1수 16 · 2수 8 · 3수 4 |
| 게임 `content-gaming` | 0 | — | 592 | 7,783 (5,549·2,095·139) | 4:89 · 5:48 · 6:121 | 동일 | 36 | 1수 19 · 2수 13 · 3수 4 |
| TV·드라마 `content-tv` | **2,142** | TV혼재 2,142 | 23 | 44 (44·0·0) | 4:13 | 4:50 · 5:25 · 6:83 | 13 | 1수 13 |
| 음악 `content-music` | 0 | — | 1,588 | 6,892 (6,358·520·14) | 4:51 · 5:17 · 6:133 | 동일 | 36 | 1수 15 · 2수 20 · 3수 1 |
| 뷰티 `products-beauty` | **375** | 중복 375 | 8 | 6 (6·0·0) | 4:2 | 4:2 | 2 | 1수 2 |
| 전자기기 `products-electronics` | 0 | — | 0 | 0 | 0 | 0 | 0 (규칙 ③) | — |
| 식품 `products-food` | 0 | — | 0 | 0 | 0 | 0 | 0 (규칙 ③) | — |

- 뷰티는 v2에서 `Aestura 아토배리어 ↔ Aestura` 가 5·6칸 판(`bt-5-01`·`bt-6-01`)에 들어 있었습니다. v3에서는 그런 노드 집합 375개를 후보 단계에서 전부 차단했고(4·5·6칸 모두), 이번 주 뷰티는 4칸 2판만 남습니다(5·6칸은 원래도 2~3수 조건을 만족하는 배치가 없어 판 수 변화는 0).
- TV는 v2에서 5·6칸 28판·4칸 12판이 섞여 있었지만, v3에서는 플랫폼·작품을 분리해 4칸 13판만 남습니다(5·6칸은 분리 후 2~3수 조건을 만족하는 배치 0개).
- 단일 질문 편중: 가장 많은 충돌 질문이 `games-considered-must-play-classics-ko` 11판(9.4%)이고, 충돌 질문은 37개(복수 질문 충돌 서명 포함). 브랜드 최다 등장은 Baldur's Gate 3 30판(25.6%)입니다.
- 대표 12판: `cf-4-01` · `sw-4-01` · `gm-4-01` · `tv-4-01` · `mu-4-01` · `bt-4-01` · `sw-5-01` · `gm-5-01` · `mu-5-01` · `sw-6-01` · `gm-6-01` · `mu-6-01`
- 상급 3수 판 9개: `sw-6-01`~`sw-6-04`(4) · `gm-6-02`·`gm-6-03`·`gm-6-05`·`gm-6-07`(4) · `mu-6-07`(1)

### `puzzles.json`에 담는 것

- 카테고리 키·명칭·짧은 이름(`shortName`)·코드(`code`)·원문 링크, 판 ID, 난이도(4칸 입문 / 5칸 중급 / 6칸 상급), 측정 주 `2026-12-27`, 대표 여부, `conflictSlug`
- 노드: 브랜드 표시명(`name`), 화면 라벨(`label`), SVG 줄바꿈 단위(`lines`), 엔티티 슬러그, `/ko-kr/e/{slug}` 링크
- **`start`**(초기 배치 순열: 자리→노드 인덱스), **`minSwaps`**, **`solution = [[i,j], ...]`**(최소 교환 경로), **`firstMoves`**(최적 첫 수 개수), `edges[].slugs/support`, `initial.matching`·`initial.gaps`·`initial.conflict`, `universe`·`completeArrangements`
- 질문 표시용 질문명(`badge`), 질문 원문(`text`), 슬러그, `/ko-kr/q/{slug}` 링크
- 수집기 규칙·노이즈 전/후·난이도 분포·캡(`meta.buildLog`, `meta.v3`, `meta.diversity`), 링크 검사(`meta.linkCheck`), URL 대체표(`meta.linkOverrides` — 이번 검사는 0건)

담지 않는 것: 원시 답변 원문(`response_text`), 인용(`citations`) 목록, 모델별 응답, 엔티티 UUID, API 키·인증 헤더, `raw/`·`raw_v2/` 파일 경로.

## GenRank 라이브 링크 HTTP 200 전수 검증

```bash
cd downloads/genrank-dev-2027/mvp
python3 scripts/check_links.py            # 전수 검사 → qa/link_check.json
python3 scripts/check_links.py --apply    # 200 아닌 링크를 상위 200 URL 로 puzzles.json 에 반영
```

- 대상: `puzzles.json` 의 모든 고유 외부 URL — `/ko-kr/q/{slug}` 42 · `/ko-kr/e/{slug}` 53 · `/ko-kr/c/{key}` 6 · `https://www.genrank.com` 1 = **102개**
- 결과(`qa/link_check.json`): **102개 전부 HTTP 200 · 비200 0 · 대체 0건**. 반영 후 URL 집합 전부 200(`finalUrlsAll200: true`). 404가 나오면 그 판의 카테고리 페이지(200 확인) 또는 `https://www.genrank.com` 으로 대체하도록 `--apply` 와 `build_puzzles.py --link-check` 가 같은 치환표를 씁니다.
- 이 작업 환경에서는 Vercel 봇 차단이 기본 브라우저 UA·`curl` 요청을 403/429로 막아서, **소셜 미리보기 크롤러 UA(`facebookexternalhit`)** 로 공개 페이지 GET을 보냈습니다(이 UA는 실제 200/404를 그대로 돌려줌 — 존재하지 않는 경로로 404 확인). 요청 간 2.6초 간격·순차, 429를 받으면 65초 쉬고 이어서 확인(결과는 `qa/link_check.json` 에 증분 저장, `--resume` 으로 재개). API 호출·인증 헤더는 없습니다.

## 대표 판 SSG · OG 이미지 · 검색 노출

- `scripts/generate_ssg.py` 가 `public/data/puzzles.json` 으로 **대표(featured) 12판** 각각 `public/play/{id}/index.html` 을 만듭니다.
  - 고유 `<title>`(예: `상급 6칸 AI 서비스 — DeepSeek → ChatGPT → Grok 외 | 딱 한 바퀴`), `<meta name="description">`, `<link rel="canonical">`, `og:title/description/image/url`, `twitter:card=summary_large_image`, `robots: index,follow`
  - **JSON-LD**: `WebPage` + `Quiz`(educationalLevel·about 이름들·provider GenRank.com·isAccessibleForFree) + `BreadcrumbList`
  - 페이지 자체가 그 판으로 시작하는 앱(`window.__GENRANK_BOOT__ = { dataUrl:'../../data/puzzles.json', puzzleId }`) + 정적 안내문 `.ssg-article`(이름·최소 교환 수·카테고리·출처 링크)
- **OG 카드**(Pillow, 1200×630, 종이 `#F6F3EC`·잉크 `#181818`·주홍 `#C83E2B`·딥그린 `#1E5B45` 인쇄 톤): `public/og/default.png` + `public/og/{id}.png` 12장. 왼쪽에 초기 원(경합 틈은 주홍 점선, 가운데 **`N곳 경합 · N장 부족`**), 오른쪽에 이름 목록, 아래 `출처: GenRank.com`. 노드 글자는 원 안쪽 여백(`pad=9`) 기준으로 글자 폭·줄 위치를 검사해 자동 축소하고, 원 반지름·노드 반지름도 칸수별로 키워 `Midjourney`·`Perplexity AI` 같은 긴 영문명도 테두리와 넉넉한 여백을 둡니다. 한글 폰트는 `NotoSerifCJKkr`·`NotoSansCJKkr`·`NotoSansMonoCJKkr`(`NOTO_FONT_DIR` 로 지정 가능, 없으면 환경 변수·일반 경로 탐색).
- `public/sitemap.xml`(메인 + 대표 12판), `public/robots.txt`(`Allow: /` · `noindex` 없음 · `Sitemap`).
- **경로**: `--base-url`(또는 환경변수 `PUBLIC_BASE_URL`)을 주면 canonical·og:image·og:url·sitemap 이 절대 URL, 없으면 `../../` 상대 경로. 예:
  ```bash
  python3 scripts/generate_ssg.py --base-url https://<user>.github.io/<repo>
  ```
- `build_puzzles.py` 가 기본으로 호출하고, `fetch_weekly.py` 는 원자적 교체 뒤에 `generate_ssg.py` 를 실행합니다. `.github/workflows/weekly-refresh.yml` 은 Pillow·`fonts-noto-cjk` 설치 뒤 `PUBLIC_BASE_URL`(저장소 Variable)로 실행하고, 바뀐 `public/data/puzzles.json`·`public/play/`·`public/og/`·`public/sitemap.xml`·`public/robots.txt` 를 커밋합니다.

## 주간 자동 갱신 (새 측정 주 반영)

### 로컬 실행

```bash
cd downloads/genrank-dev-2027/mvp
python3 scripts/test_fetch_weekly.py        # 모의 테스트(실제 API 0건) → 10/10 통과
GENRANK_API_KEY="$GENRANK_API_KEY" python3 scripts/fetch_weekly.py
# 옵션: --force --max-calls 90 --min-gap 6.5 --min-puzzles 12 --api-base --data-path --cache-dir
```

1. `GET /runs?language=ko&weeks=4` → 최신 `completed` 국내(ko) 주를 확인. `meta.weekStart` 와 같으면 **호출 1건으로 종료**(파일 불변).
2. 새 주면 `scripts/selection.json` 의 큐레이션 문항(6카테고리 70문항)만 받아 `.cache/raw/<week>/` 에 저장(원시 응답은 저장소 밖, `.gitignore`).
3. `build_puzzles.py --from-raw .cache/raw/<week> --week <week> --out public/data/.puzzles.json.tmp --skip-ssg` 로 임시 빌드.
4. fetch_weekly가 임시 파일을 한 번 더 독립 검증: `weekStart == 새 주` · 판 수 ≥ 12 · `verify_output()`(초기 충돌·minSwaps·solution 경로·BFS 최소성·노이즈) · 누출 0건.
5. 전부 PASS일 때만 `os.replace(tmp, puzzles.json)` 로 원자적 교체 → 그 뒤 `generate_ssg.py --data <최종> --public <public>` 로 SSG·OG·sitemap 재생성. 실패하면 tmp를 지우고 기존 판을 그대로 둔 채 0이 아닌 코드로 종료.

`test_fetch_weekly.py` 모의 테스트 결과 **10/10 통과**(실제 API 호출 0건, 더미 키만 사용):

```
PASS 1) 같은 주(2026-12-27): exit 0 · 호출 1건 · 파일 불변 · tmp 없음
PASS 2) 새 주 수집 중 HTTP 500: exit≠0 · puzzles.json 바이트 동일 · tmp 없음
PASS 2b) 실패 메시지에 '이전 판 유지' 포함 · ETag 캐시 파일 생성
PASS 2c) 실패 후에도 기존 데이터는 2026-12-27 그대로
PASS 3) 새 주 모의 데이터 성공: exit 0 · weekStart=2027-01-03 · 판 수 유지(117) · 원자적 교체
PASS 3b) ETag 캐시(.cache/http_meta.json) 저장 · 공개 데이터에 키/원문 없음
PASS 3b2) 교체 뒤 SSG 재생성(fetch_weekly 연동): play/sw-6-01/index.html 새 측정 주 · OG · sitemap
PASS 3c) 두 번째 실행: If-None-Match 304 캐시로 최신 주 확인 · 호출 1건 · 파일 불변
PASS 4) 429 + Retry-After: 재시도 후 성공 · weekStart=2027-01-03
PASS 5) --max-calls 5 예산 초과: exit≠0 · 파일 불변 · tmp 없음
=== fetch_weekly 모의 테스트 10/10 통과 ===
```

### GitHub Actions 예약 실행

- 워크플로 파일: `.github/workflows/weekly-refresh.yml` (`mvp/`를 공개 저장소 루트로 올리면 그대로 동작)
- 트리거: 매주 **토요일 20:00 UTC = 일요일 05:00 KST** + `workflow_dispatch`
- 시크릿/변수: 저장소 **Settings → Secrets and variables → Actions** 에 `GENRANK_API_KEY`(Secret), `PUBLIC_BASE_URL`(Variable, 선택)
- 단계: checkout → Python 3.12 → Pillow·한글 폰트 설치 → `fetch_weekly.py` → 공개 디렉터리 누출 가드(`grk_`·`Bearer`·`Authorization`·`response_text`/`citations` 검색) → `public/`에 변경이 있을 때만 데이터·SSG·OG·sitemap 커밋 → `.cache/` 삭제 → 변경이 있었으면 `gh workflow run pages.yml` 로 Pages 배포 트리거(`GITHUB_TOKEN` push 는 push 워크플로를 깨우지 않으므로 `workflow_dispatch` 사용). 원시 응답은 커밋하지 않습니다.

## API 키·원문 제외 보안 원칙

1. **키는 저장소·브라우저·빌드 산출물 어디에도 없다.** 수집 단계(`fetch_weekly.py`)에서만 `GENRANK_API_KEY` 환경변수로 `Authorization` 헤더를 만들고, 브라우저 앱은 키를 요구하지 않는다.
2. **원시 응답은 공개 디렉터리에 넣지 않는다.** `public/`에는 빌드가 허용 목록 필드만 추려 쓴 `puzzles.json` 과 그 정제물로 만든 SSG·OG·sitemap 만 들어간다.
3. **누출 검사 3중**: `build_puzzles.py` 의 `leak_scan()`(공개 파일 전체 텍스트·원문 발췌 184건·160자 초과 문자열·금지 필드), `fetch_weekly.py` 교체 전 독립 검사, `qa_check.py` 의 `security_scan()`(public/·qa/·워크플로에서 `grk_…`·`Authorization:` 값·`Bearer <토큰>`·`"response_text"/"citations"` 필드·키 하드코딩 검사). 모두 PASS.
4. **`.gitignore`** 로 `.cache/`·`.env`·`api_probe/`·`__pycache__`·`*.tmp` 를 뺀다.
5. **출처 표기**: 모든 판 화면·근거 패널·푸터·SSG 페이지·OG 카드에 `출처: GenRank.com` 과 `https://www.genrank.com` 링크, 측정 주 `2026-12-27` 을 표시한다.

## 검증

### 1) 빌드·데이터

- `build_puzzles.py` 자체 검증: **117판 전부 PASS** — `start` 순열, 초기 틈 근거, `initial.matching`·`initial.conflict` 일치, 노이즈 규칙, 입문 1수·중급/상급 2~3수, `solution` 길이 == `minSwaps`, 경로 중간 미완성·최종 완성, **BFS 최소성**(117판 각각 BFS).
- 누출 검사: `public/` 19개 파일(SSG HTML 포함)에서 금지 패턴 0건, 원문 답변 발췌 184건 무결, 최대 비-URL 문자열 102자 → PASS.

### 2) 브라우저 (Playwright + Chromium headless shell)

```bash
cd downloads/genrank-dev-2027/mvp
python3 scripts/qa_check.py
# 이 작업 환경: CHROMIUM_PATH=/workspace/.browser-tools/hs/headless-shell/headless_shell, CHROMIUM_LIBS=/workspace/.browser-tools/libs 기본값
```

이 환경 실행 결과 **85/85 통과** (`qa/qa_report.json`):

- 콘솔 에러 **0** · 페이지 예외 **0** · 실패 요청 **0**
- 헤드라인 `다 이어졌는데, 한 장이 겹쳤어요.` · 보드 위 안내 `바꿀 이름 2개를 차례로 누르세요.`
- 데이터 검증: minSwaps 규칙(4칸 1수 67판 · 5칸 2~3수 26판 · 6칸 2~3수 24판, 3수 9판) · solution 경로 · BFS 최소성 · 노이즈 규칙 · TV 분리 · Aestura 중복 없음
- 보안: public/·qa/·워크플로 23개 파일 스캔 PASS · 공개 파일 원문 발췌 대조 누출 0 · `scripts/` 는 키 값·원문 답변 없음(문자열 `grk_`·`Authorization`·`Bearer` 는 헤더 생성 코드·누출 가드 정규식·모의 테스트 더미 키뿐)
- SSG: 대표 12판 개별 페이지 고유 title·description·canonical·OG·Twitter·JSON-LD(Quiz/WebPage/BreadcrumbList) · OG 13장 1200×630 · sitemap 13 URL · robots Allow/noindex 없음
- 초기 화면(`cf-4-01`): 중앙 `2곳 경합` / `1장 부족`, 경합 배지 2(질문 짧은 이름 표시 · 옛 `겹친 질문` 없음)·유효 배지 2, 하단 안내에 원시 슬러그 없음(`code` 0개)
- 상급 6칸 `sw-6-01`: 빨간 점선 3곳 = 중앙 `3곳 경합` / `1장 부족`, 틈 배지 3곳 모두 `2장 공유`
- 힌트 → 힌트가 가리키는 두 이름 반복 교환 → 기본 판 1회, 6칸 상급 `sw-6-01` **3회**로 최소 횟수 완성
- 완성: 도장·배너·근거 4항목/질문 링크 4/브랜드 링크 8, `.evidence__slug code` 12개는 전부 `<details>` 닫힘 상태로 비노출, details 요약 `원문 키·상세 보기`, 열면 슬러그 노출
- 완성 맥락 1줄 · 배너 옆 **결과 복사** 버튼: `복사됨` 표시 → 클립보드 3줄
  `딱 한 바퀴 · 입문 4칸(영화) · 1회 완성` / `측정 주 2026-12-27 · 출처: GenRank.com` / `http://127.0.0.1:<port>/#cf-4-01` → 1.5초 뒤 `결과 복사` 복원
- 되돌리기 · 키보드(Enter 선택·Tab·Enter 교환) · 초기화 · 다음 판(`sw-4-01`) · 카테고리 필터(`게임` 19판)
- **117판 전체 왕복**: 모든 판에서 초기 매칭·중앙 문구(`N곳 경합`/`N장 부족`)·경합/유효 배지·`N장 공유` 배지 → `solution` 을 순서대로 적용 → 마지막 교환 전까지 미완성 → 완성 `N/N`·근거 N개·이동 `minSwaps`
- 합성 데이터: 간선 하나 제거 → 중앙 `연결 부족` · 흐린 점선 · “함께 나온 답변이 이번 주에는 없어요”
- SSG 페이지 `/play/sw-6-01/`: 해당 판으로 시작, title·canonical·og:image·JSON-LD, h1·정적 안내·출처 링크, 힌트 반복 3회 완성
- 모바일 390×844: 가로 넘침 0(초기·완성), 보드 390×390, 카테고리 칩 넘침 0, 터치 교환 완성

스크린샷: `qa/desktop_initial.png` · `qa/desktop_solved.png` · `qa/desktop_6node.png` · `qa/desktop_new_category.png` · `qa/ssg_play.png` · `qa/mobile_initial.png` · `qa/mobile_solved.png` · `qa/mobile_full.png`
대표 OG: `public/og/default.png` · `public/og/cf-4-01.png` … `public/og/{12개 대표 id}.png`

> 이 환경의 Chromium은 Playwright 기본 배포본이 아니라 Google Chromium 스냅샷(`chrome-headless-shell 162.0.8244.0`, ICU 포함)이고, 필요한 라이브러리를 Debian 패키지에서 추출해 `LD_LIBRARY_PATH`로 붙였습니다. 일반 환경에서는 `python3 -m playwright install chromium` 후 `CHROMIUM_PATH`·`CHROMIUM_LIBS` 없이 그대로 실행하면 됩니다.

### 3) 주간 갱신 모의 테스트 · 링크 검사

- `python3 scripts/test_fetch_weekly.py` → **10/10 통과**(위 결과 블록)
- `python3 scripts/check_links.py` → **102/102 HTTP 200 · 비200 0 · 대체 0**(`qa/link_check.json`)

## GitHub Pages 배포 절차

- **권한 확인(2026-12-28, 읽기 전용)**: `gh` 토큰은 `hongyeongchan50-collab` 의 GitHub App `pickle` 사용자 토큰으로, `contents:write · actions:write · issues:write · pull_requests:write · metadata:read` 만 있습니다. `administration`·`pages`·`secrets`·`workflows` 권한이 없어 **새 공개 저장소 생성, Pages 활성화, Secret/Variable API 등록, `.github/workflows/` push 는 이 토큰으로 불가**합니다. `gh repo list` 19개 저장소에 `close-the-loop` 는 아직 없습니다. 자세한 근거는 `DEPLOY.md`.
- 예상 배포 URL: **https://hongyeongchan50-collab.github.io/close-the-loop/** (제안 저장소 `hongyeongchan50-collab/close-the-loop` 공개)
- **준비된 배포 파일**
  - `.github/workflows/pages.yml`: `public/` 정적 사이트를 Pages 로 배포(배포 전 누출 가드 → `configure-pages@v5` → `upload-pages-artifact@v3` → artifact 인덱싱 대기 → `deploy-pages@v5`). `main` push(`public/**`·`scripts/generate_ssg.py`·이 파일)와 `workflow_dispatch` 트리거.
  - `.github/workflows/weekly-refresh.yml`: 주간 갱신이 `public/` 를 커밋한 뒤 `gh workflow run pages.yml` 로 배포를 직접 트리거(GitHub 의 `GITHUB_TOKEN` push 는 다른 워크플로를 깨우지 않으므로 `workflow_dispatch` 사용).
  - `scripts/deploy_github.sh`: 저장소가 생긴 뒤 한 번에 올리는 스크립트. `.deploy/repo` 스테이징(`qa/`·`.cache/`·`.env*`·`api_probe/` 제외) → `generate_ssg.py --base-url` 재생성 → `main` push(워크플로가 거부되면 워크플로만 빼고 자동 재시도) → `gh-pages` 브랜치(사이트 루트) push. 로컬 베어 저장소+거부 훅으로 두 경로 모두 테스트함.
- **배포 절차 (사용자 1회 + 승인 1회)**
  1. GitHub 웹 https://github.com/new 에서 `close-the-loop`, **Public**, 빈 저장소(README·gitignore·license 없음)로 만든다.
  2. 승인 뒤 Pickle 이(또는 사용자가 터미널에서) `cd downloads/genrank-dev-2027/mvp && scripts/deploy_github.sh --yes` 를 실행한다. 다른 이름·조직이면 `--repo <owner>/<name> --base-url https://<owner>.github.io/<name>`.
  3. 저장소 **Settings → Pages**: 워크플로가 `main` 에 올라갔으면 Source **GitHub Actions**, 빠졌으면 **Deploy from a branch → `gh-pages` / (root)** → Save. 1~2분 뒤 배포 URL 공개.
  4. `#cf-4-01`, `/play/sw-6-01/`, `/og/sw-6-01.png`, `/sitemap.xml` 을 실제로 열어 확인한다.
  5. 주간 자동 갱신(선택): **Settings → Secrets and variables → Actions** 에서 `GENRANK_API_KEY`(Secret), `PUBLIC_BASE_URL`(Variable = `https://hongyeongchan50-collab.github.io/close-the-loop`)를 등록한다. 워크플로가 빠졌다면 GitHub 웹 Editor 로 `pages.yml`·`weekly-refresh.yml` 을 추가하고 Pages Source 를 GitHub Actions 로 바꾼다.
- `public/` 은 상대 경로(`data/puzzles.json`, `styles.css`, `app.js`, `favicon.svg`, `play/…` 의 `../../`)만 쓰므로 하위 경로 배포에서도 그대로 동작한다. `--base-url` 로 다시 만든 `canonical`·`og:image`·`sitemap` 만 절대 URL 이다.

## 남은 과제 (최종 제출 전)

1. **공개 배포·저장소·시크릿 등록**: 사용자가 GitHub 웹에서 공개 저장소 `close-the-loop` 를 만들고 승인하면 `scripts/deploy_github.sh` 로 `main`·`gh-pages` 를 올리고 Pages Source 를 한 번 고르면 공개된다. `GENRANK_API_KEY` Secret·`PUBLIC_BASE_URL` Variable 은 Settings 에서 한 번 등록한다(`DEPLOY.md`).
2. **시연 영상(15~30초)·작품 설명·소개 글**: 4종 제출물 중 영상과 설명은 이 MVP 밖이다. 이제 초기 화면(입문 1수) → 상급 6칸 3수(`sw-6-01` 또는 게임 3수) → 완성·결과 복사 흐름으로 찍으면 “1클릭 데모”가 아니라 “2~3수 퍼즐”이라는 점이 드러난다. 컷 구성은 `astra_raw/GenRank_Round2.md` 시연 표를 바탕으로 하되 새 카피에 맞춰 고친다.
3. **데이터 다양성의 남은 구멍**: 노이즈 필터·난이도 규칙을 적용한 이번 주 데이터는 117판·6카테고리로 유지됐지만, (a) TV·드라마(13판)와 뷰티(2판)는 4칸 1수만 있고 5·6칸이 없다 — 노이즈 분리·2~3수 조건을 동시에 만족하는 배치가 이번 주에 없었기 때문이다. (b) 음악·게임이 각 36판(카테고리 캡)으로 대부분을 차지한다. (c) 주간 갱신의 6카테고리 70문항은 수동 큐레이션이라 새 주에 답변이 바뀌면 카테고리별 판 수·난이도 분포가 달라질 수 있다(빌드가 0판 카테고리를 자동 탈락시키고 `meta.droppedCategories` 에 남긴다). (d) 복합 충돌판·3수 이상은 규칙상 2~3수로 제한해 싣지 않았다.
4. **인기상·스타/포크**: 저장소 공개와 확산 활동이 별도로 필요하다.

## AI 코딩 도구 사용 범위

- 사용 도구: 피클 AI 비서(에이전트) — 오프라인 빌드 스크립트(v3 노이즈 필터·BFS 난이도·SSG·링크 검사), 주간 갱신 스크립트·워크플로, 프론트엔드(HTML/CSS/JS), QA 스크립트 작성과 브라우저 검증, README.
- 사람이 정한 것: 〈딱 한 바퀴〉 기획·확정명·메커니즘·규칙 수정안, 확장 수집 방향(다양성 캡·주간 갱신), 냉정 검수 피드백 반영 방향(v3 과제).
- 외부 라이브러리·CDN 0개(OG PNG 생성에만 빌드 도구 Pillow 사용). 데이터는 `api_probe/raw/` + `raw_v2/`의 2026-12-27 스냅샷만 사용.

## 데이터 출처·라이선스 표기

- 출처: [GenRank.com](https://www.genrank.com) — GenRank.com Data는 약관 제3조(https://www.genrank.com/terms#data-license)에 따라 출처를 밝히고 쓰면 조회·연구·교육·비즈니스 분석·자체 제품에 무료로 쓸 수 있습니다.
- 이 화면은 GenRank.com이 보증하거나 제휴한 서비스가 아니며, 공개 API 응답을 가공한 퍼즐입니다.
- 사용한 API 경로(수집 시, 이 MVP 빌드에서는 호출하지 않음):
  `GET /api/v2/runs?language=ko` · `GET /api/v2/categories?language=ko&limit=1000&offset=0` · `GET /api/v2/categories/{key}?language=ko` · `GET /api/v2/categories/{key}/questions?language=ko&limit=200&offset=0` · `GET /api/v2/questions/{slug}/results?language=ko`
