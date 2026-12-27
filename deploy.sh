#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "사용법: ./deploy.sh https://github.com/<아이디>/<저장소명>.git"
  exit 1
fi

REPO_URL="$1"
git init
git branch -M main
git add .
git commit -m "feat: initial Finance Classics 20 Workbench with live data & Pages workflow"
git remote remove origin 2>/dev/null || true
git remote add origin "$REPO_URL"
git push -u origin main
echo "푸시 완료! GitHub 저장소 Settings -> Pages -> Source를 'GitHub Actions'로 선택하세요."
