#!/usr/bin/env bash
# 〈딱 한 바퀴 / Close the Loop〉 GitHub 공개 저장소 배포 도우미
#
# 하는 일
#   1. mvp/ 에서 공개 저장소에 올릴 것만 .deploy/repo/ 로 복사한다 (qa/·.cache/·.env·api_probe 제외)
#   2. 그 사본에서 generate_ssg.py --base-url 로 canonical·og:image·sitemap 을 절대 URL 로 다시 만든다
#   3. gh-pages 브랜치용으로 public/ 만 따로 커밋한다 (워크플로 없이 Pages 를 켜는 대비책)
#   4. main 에 커밋해 push 한다. GitHub App 토큰에 workflows 권한이 없어 .github/workflows 가 거부되면
#      워크플로 파일만 빼고 자동으로 다시 push 한다
#
# 하지 않는 일
#   - 저장소 생성 (현재 Pickle GitHub App 토큰에는 administration 권한이 없어 불가 — GitHub 웹에서 만든다)
#   - Pages 활성화·Secrets/Variables 등록 (pages/secrets 권한 없음 — GitHub 웹 Settings 에서 한 번)
#
# 사용
#   scripts/deploy_github.sh                       # 확인 프롬프트 후 배포
#   scripts/deploy_github.sh --yes                 # 프롬프트 없이
#   scripts/deploy_github.sh --repo owner/name --base-url https://owner.github.io/name
#   scripts/deploy_github.sh --remote /path/to/bare.git   # 로컬 테스트용
set -euo pipefail

REPO="hongyeongchan50-collab/close-the-loop"
BASE_URL=""
WITH_WORKFLOWS=1
GH_PAGES=1
ASSUME_YES=0
REMOTE=""

usage() {
  sed -n '2,22p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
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
echo "gh-pages : $([[ $GH_PAGES -eq 1 ]] && echo '생성' || echo '생성 안 함')"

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
    echo "GitHub 웹(https://github.com/new)에서 이름 '$NAME', 공개(Public), 빈 저장소로 먼저 만든 뒤 다시 실행하세요." >&2
    echo "$INFO" >&2
    exit 2
  fi
  echo "$INFO"
  if [[ "$INFO" != *'"visibility":"PUBLIC"'* ]]; then
    echo "저장소가 공개(PUBLIC)가 아닙니다. 이 사이트는 공개 배포용입니다." >&2
    exit 2
  fi
  if [[ "$INFO" != *'"isEmpty":true'* && "$INFO" != *'"defaultBranchRef":null'* ]]; then
    echo "알림: 저장소에 이미 커밋이 있습니다. 충돌하면 git push 오류를 확인하세요."
  fi
fi

STAGE="$SRC/.deploy/repo"
rm -rf "$SRC/.deploy"
mkdir -p "$STAGE"

# 1) 배포에 담을 파일만 복사
python3 - "$SRC" "$STAGE" "$WITH_WORKFLOWS" <<'PY'
import shutil, sys
from pathlib import Path

src, dst, with_wf = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] == "1"
TOP_FILES = ["README.md", ".gitignore"]
TOP_DIRS = ["public", "scripts"]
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
print("staged:", sorted(str(p.relative_to(dst)) for p in dst.iterdir()))
PY

# 2) 배포 URL 기준으로 SSG·OG·sitemap 재생성
(
  cd "$STAGE"
  python3 scripts/generate_ssg.py --base-url "$BASE_URL"
)

cd "$STAGE"
git init -q -b main
if [[ "$REMOTE" == https://github.com/* ]]; then
  GIT_NAME="$(gh api user --jq .login 2>/dev/null || echo "$OWNER")"
  GIT_EMAIL="$(gh api user --jq '"\(.id)+\(.login)@users.noreply.github.com"' 2>/dev/null || echo "${OWNER}@users.noreply.github.com")"
else
  GIT_NAME="$OWNER"
  GIT_EMAIL="${OWNER}@users.noreply.github.com"
fi
git config user.name "$GIT_NAME"
git config user.email "$GIT_EMAIL"
git add -A
git commit -q -m "feat: 〈딱 한 바퀴 / Close the Loop〉 v3 MVP 공개 배포"
git remote add origin "$REMOTE"

ERR="$(mktemp)"
trap 'rm -f "$ERR"' EXIT

# 3) main push. workflows 권한이 없어 거부되면 워크플로만 빼고 다시 시도한다.
WF_ON_MAIN=0
[[ $WITH_WORKFLOWS -eq 1 ]] && WF_ON_MAIN=1
if ! git push -u origin main 2>"$ERR"; then
  if [[ $WITH_WORKFLOWS -eq 1 ]] && grep -qE 'workflows?`? permission|without .workflows' "$ERR"; then
    echo "워크플로 파일 push 권한이 없어 .github/workflows 를 제외하고 다시 올립니다." >&2
    git rm -r -q --cached .github/workflows
    git commit -q --amend --no-edit
    git push -u origin main
    WF_ON_MAIN=0
  else
    cat "$ERR" >&2
    exit 1
  fi
fi
echo "main  → $REMOTE"

# 4) gh-pages 브랜치: public/ 의 내용을 저장소 루트로 올린 정적 사이트
#    (워크플로 권한 없이 Settings → Pages → Deploy from a branch 로 켜는 대비책)
if [[ $GH_PAGES -eq 1 ]]; then
  GP="$SRC/.deploy/ghpages"
  rm -rf "$GP"
  mkdir -p "$GP"
  cp -a "$STAGE/public/." "$GP/"
  (
    cd "$GP"
    git init -q -b gh-pages
    git config user.name "$GIT_NAME"
    git config user.email "$GIT_EMAIL"
    git add -A
    git commit -q -m "chore(pages): publish public/ ($(date +%F))"
    git push -f "$REMOTE" gh-pages
  )
  echo "gh-pages → $REMOTE (public/ 내용이 루트)"
fi

cat <<EOF

완료. GitHub 웹에서 아래를 한 번만 해 주세요.

1) 사이트 공개 — https://github.com/$REPO/settings/pages
EOF
if [[ $WF_ON_MAIN -eq 1 ]]; then
  cat <<EOF
   Build and deployment → Source: GitHub Actions 선택
   (워크플로가 main 에 올라갔습니다 — push 하면 pages.yml 이 바로 돕니다)
EOF
else
  cat <<EOF
   Build and deployment → Source: Deploy from a branch → Branch: gh-pages / (root) → Save
   (워크플로 파일이 빠져 Actions 배포는 아직 쓸 수 없습니다. 주간 자동 갱신까지 하려면 아래 2) 안내대로
    .github/workflows/pages.yml·weekly-refresh.yml 을 웹 Editor 로 추가하고 Source 를 GitHub Actions 로 바꾸세요)
EOF
fi
cat <<EOF
   예상 주소: $BASE_URL/

2) 매주 자동 갱신을 켜려면 (선택)
   - https://github.com/$REPO/settings/secrets/actions → New repository secret
     이름 GENRANK_API_KEY, 값은 발급받은 GenRank API 키
   - Settings → Secrets and variables → Actions → Variables → New repository variable
     이름 PUBLIC_BASE_URL, 값 $BASE_URL
EOF
if [[ $WF_ON_MAIN -ne 1 ]]; then
  echo "   - .github/workflows/pages.yml 과 weekly-refresh.yml 을 GitHub 웹 Editor 로 추가 → Pages Source: GitHub Actions"
fi
