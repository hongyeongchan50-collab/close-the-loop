#!/usr/bin/env bash
# 〈딱 한 바퀴 / Close the Loop〉 GitHub 공개 저장소 배포 도우미 (v4)
#
# 하는 일
#   1. mvp/ 에서 공개 저장소에 올릴 것만 .deploy/repo/ 로 스테이징한다
#      (README.md · .gitignore · public/ · scripts/ · docs/ · .github/ — qa/·.cache/·.env* 제외)
#   2. 원격 main 이 있으면 그 이력을 이어받아(clone) 새 커밋을 쌓는다. 없으면 새 main 을 만든다
#   3. 스테이징 사본에서 generate_ssg.py --base-url 로 insights.json·index.html·전체 판 SSG·OG·sitemap 재생성
#   4. 누출 가드(public/ 에 키·인증 헤더·원문 필드·원시 파일명 없음) 통과 뒤 main 에 커밋·push
#      (GitHub App 토큰에 workflows 권한이 없어 .github/workflows 가 거부되면 워크플로만 빼고 자동 재시도)
#   5. gh-pages 브랜치를 원격 이력 위에 새 커밋으로 갱신한다 (public/ 내용이 루트 · Pages 배포용)
#
# 사용
#   scripts/deploy_github.sh                       # 확인 프롬프트 후 배포
#   scripts/deploy_github.sh --yes                 # 프롬프트 없이
#   scripts/deploy_github.sh --no-workflows        # 워크플로 시도 없이
#   scripts/deploy_github.sh --remote /path/to/bare.git   # 로컬 테스트용
set -euo pipefail

REPO="hongyeongchan50-collab/close-the-loop"
BASE_URL=""
WITH_WORKFLOWS=1
GH_PAGES=1
ASSUME_YES=0
REMOTE=""
COMMIT_MSG="${COMMIT_MSG:-feat: 〈딱 한 바퀴 / Close the Loop〉 v4 — 데이터 인사이트 · 오늘의 판 · 완성 뒤 다음 행동 · 전체 117판 SSG}"

usage() {
  sed -n '2,24p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo) REPO="${2:?owner/name}"; shift 2 ;;
    --base-url) BASE_URL="${2:?url}"; shift 2 ;;
    --remote) REMOTE="${2:?url}"; shift 2 ;;
    --no-workflows) WITH_WORKFLOWS=0; shift ;;
    --no-gh-pages) GH_PAGES=0; shift ;;
    --yes|-y) ASSUME_YES=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "알 수 없는 옵션: $1" >&2; usage >&2; exit 1 ;;
  esac
done

OWNER="${REPO%%/*}"
NAME="${REPO##*/}"
if [[ -z "$BASE_URL" ]]; then
  BASE_URL="https://${OWNER}.github.io/${NAME}"
fi
BASE_URL="${BASE_URL%/}"
REMOTE="${REMOTE:-https://github.com/${REPO}.git}"

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "저장소   : $REPO ($REMOTE)"
echo "사이트   : $BASE_URL/"
echo "워크플로 : $([[ $WITH_WORKFLOWS -eq 1 ]] && echo '포함 시도(.github/workflows)' || echo '제외')"
echo "gh-pages : $([[ $GH_PAGES -eq 1 ]] && echo '갱신' || echo '건너뜀')"

if [[ $ASSUME_YES -ne 1 ]]; then
  read -r -p "이대로 배포할까요? [y/N] " ans
  [[ "$ans" == "y" || "$ans" == "Y" ]] || { echo "취소했습니다."; exit 1; }
fi

# 원격이 GitHub 이면 저장소 존재·공개 여부를 먼저 확인한다 (생성은 하지 않음)
if [[ "$REMOTE" == https://github.com/* ]]; then
  if ! command -v gh >/dev/null 2>&1; then
    echo "gh 명령이 없습니다." >&2; exit 2
  fi
  if ! INFO="$(gh repo view "$REPO" --json nameWithOwner,visibility,isEmpty,defaultBranchRef,url 2>&1)"; then
    echo "저장소 $REPO 를 찾을 수 없습니다." >&2
    echo "$INFO" >&2
    exit 2
  fi
  echo "$INFO"
  if [[ "$INFO" != *'"visibility":"PUBLIC"'* ]]; then
    echo "저장소가 공개(PUBLIC)이 아닙니다. 이 사이트는 공개 배포용입니다." >&2
    exit 2
  fi
fi

# git 사용자 정보 (GitHub 이면 gh api 로, 아니면 owner 기준)
if [[ "$REMOTE" == https://github.com/* ]]; then
  GIT_NAME="$(gh api user --jq .login 2>/dev/null || echo "$OWNER")"
  GIT_EMAIL="$(gh api user --jq '"\\(.id)+\\(.login)@users.noreply.github.com"' 2>/dev/null || echo "${OWNER}@users.noreply.github.com")"
else
  GIT_NAME="$OWNER"
  GIT_EMAIL="${OWNER}@users.noreply.github.com"
fi

rm -rf "$SRC/.deploy"
mkdir -p "$SRC/.deploy"
STAGE="$SRC/.deploy/repo"

remote_has_branch() {
  git ls-remote --exit-code --heads "$REMOTE" "$1" >/dev/null 2>&1
}

# 1) main 스테이징: 원격에 main 이 있으면 그 이력을 이어받는다
if remote_has_branch main; then
  echo "원격 main 이력 위에 새 커밋을 쌓습니다."
  git clone -q --branch main --single-branch "$REMOTE" "$STAGE"
else
  echo "원격에 main 이 없습니다 — 새 main 을 만듭니다."
  git init -q -b main "$STAGE"
fi
# 작업 트리만 비우고 .git(원격 이력)은 유지
find "$STAGE" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +

# 2) 배포에 담을 파일만 복사 (qa/·.cache/·.env*·api_probe/ 제외)
python3 - "$SRC" "$STAGE" "$WITH_WORKFLOWS" <<'PY'
import shutil, sys
from pathlib import Path

src, dst, with_wf = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] == "1"
TOP_FILES = ["README.md", ".gitignore"]
TOP_DIRS = ["public", "scripts", "docs"]
if with_wf:
    TOP_DIRS.append(".github")

def ignore(_dir, names):
    out = set()
    for n in names:
        if n in {"__pycache__", ".DS_Store", ".cache"} or n.startswith(".env"):
            out.add(n)
        elif n.endswith((".pyc", ".tmp")):
            out.add(n)
    return out

for name in TOP_FILES:
    p = src / name
    if p.is_file():
        shutil.copy2(p, dst / name)
for name in TOP_DIRS:
    p = src / name
    if p.is_dir():
        shutil.copytree(p, dst / name, ignore=ignore)
print("staged:", sorted(str(p.relative_to(dst)) for p in dst.iterdir() if p.name != ".git"))
PY

# 3) 배포 URL 기준으로 insights·index·전체 판 SSG·OG·sitemap 재생성
(
  cd "$STAGE"
  python3 scripts/generate_ssg.py --base-url "$BASE_URL"
)

# 4) 누출 가드: 공개 디렉터리·README 에 키·인증 헤더·원문 필드·원시 파일명이 없는지
if grep -rEn 'grk_[A-Za-z0-9]|[[:space:]]Bearer[[:space:]]|[[:space:]]Authorization[[:space:]]|"(response_text|citations)"|qresults_|raw_v2|api_probe/' \
     "$STAGE/public" 2>/dev/null; then
  echo "!! 누출 가드 실패: public/ 에 키/인증/원문 패턴이 있습니다" >&2
  exit 1
fi
if grep -nE 'grk_[A-Za-z0-9]|[[:space:]]Bearer[[:space:]]|[[:space:]]Authorization[[:space:]]|"(response_text|citations)"|qresults_|raw_v2|api_probe/' \
     "$STAGE/README.md" 2>/dev/null; then
  echo "!! 누출 가드 실패: README.md 에 키/인증/원문 패턴이 있습니다" >&2
  exit 1
fi
echo "누출 가드 OK"

cd "$STAGE"
git config user.name "$GIT_NAME"
git config user.email "$GIT_EMAIL"
git add -A
if git diff --cached --quiet; then
  echo "main: 바뀐 내용이 없습니다."
else
  git commit -q -m "$COMMIT_MSG"
fi
git remote set-url origin "$REMOTE" 2>/dev/null || git remote add origin "$REMOTE"

ERR="$(mktemp)"
trap 'rm -f "$ERR"' EXIT

# 5) main push. workflows 권한이 없어 거부되면 워크플로만 빼고 다시 시도한다.
WF_ON_MAIN=0
[[ $WITH_WORKFLOWS -eq 1 ]] && WF_ON_MAIN=1
if ! git push -u origin main 2>"$ERR"; then
  if [[ $WITH_WORKFLOWS -eq 1 ]] && grep -qE 'workflows?`? permission|without .workflows|refusing to allow.*workflow' "$ERR"; then
    echo "워크플로 파일 push 권한이 없어 .github/workflows 를 제외하고 다시 올립니다." >&2
    git rm -r -q --cached .github/workflows 2>/dev/null || true
    rm -rf .github/workflows
    git commit -q --amend --no-edit
    git push -u origin main
    WF_ON_MAIN=0
  else
    cat "$ERR" >&2
    exit 1
  fi
fi
MAIN_SHA="$(git rev-parse HEAD)"
echo "main  → $REMOTE @ $MAIN_SHA"

# 6) gh-pages 브랜치: public/ 내용을 저장소 루트로 올린 정적 사이트 (원격 이력 위에 새 커밋)
if [[ $GH_PAGES -eq 1 ]]; then
  GP="$SRC/.deploy/ghpages"
  if remote_has_branch gh-pages; then
    git clone -q --branch gh-pages --single-branch "$REMOTE" "$GP"
  else
    git init -q -b gh-pages "$GP"
  fi
  find "$GP" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
  cp -a "$STAGE/public/." "$GP/"
  (
    cd "$GP"
    git config user.name "$GIT_NAME"
    git config user.email "$GIT_EMAIL"
    git add -A
    if git diff --cached --quiet; then
      echo "gh-pages: 바뀐 내용이 없습니다."
    else
      git commit -q -m "chore(pages): publish public/ v4 ($(date +%F))"
      git push origin gh-pages
    fi
    echo "gh-pages @ $(git rev-parse HEAD)"
  )
  echo "gh-pages → $REMOTE (public/ 내용이 루트)"
fi

cat <<EOF

완료.
- main 커밋: $MAIN_SHA
- 저장소: https://github.com/$REPO/commit/$MAIN_SHA
- 공개 주소: $BASE_URL/
EOF
if [[ $WF_ON_MAIN -ne 1 && $WITH_WORKFLOWS -eq 1 ]]; then
  echo "  (워크플로 파일은 이 토큰 권한(workflows 없음) 때문에 빠졌습니다 — 주간 자동 갱신을 켜려면 GitHub 웹 Editor 로 추가)"
fi
