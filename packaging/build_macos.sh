#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT_DIR}"

python3 -m pip install --upgrade pip
python3 -m pip install pyinstaller pywebview selenium beautifulsoup4 google-api-python-client google-auth

python3 -m PyInstaller \
  -y \
  --distpath artifacts/dist \
  --workpath artifacts/build \
  packaging/抽選ツール.spec

printf "\nBuild complete. Output: artifacts/dist/抽選ツール.app\n"
printf "Onedir contents: artifacts/dist/抽選ツール\n"
