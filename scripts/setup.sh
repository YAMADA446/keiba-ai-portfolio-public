#!/bin/sh
# 開発環境を作る：Python の仮想環境（.venv）にバックエンドの依存を入れ、画面の依存を入れる。
# 何度実行してもよい（足りないものだけ入る）。本番とデモは Docker で動くので、この環境は使わない。
#   scripts/setup.sh
set -e
cd "$(dirname "$0")/.."

# バックエンドと同じ Python 3.12（backend/Dockerfile、CI と合わせる）
PY=$(command -v python3.12 || true)
if [ -z "$PY" ]; then
  echo "Python 3.12 が見つかりません。brew install python@3.12 などで入れてから、もう一度実行してください" >&2
  exit 1
fi

if [ ! -x .venv/bin/python ]; then
  echo "== 仮想環境を作る（.venv）"
  "$PY" -m venv .venv
fi
echo "== バックエンドの依存を入れる"
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/pip install -q -r backend/requirements.txt

echo "== 画面の依存を入れる"
(cd frontend && npm ci --no-audit --no-fund)

echo "できました。VS Code は .venv/bin/python を使います（ワークスペースの設定）。"
echo "画面の通しテスト（Playwright）を手元で動かすときは、一度だけ: (cd frontend && npx playwright install chromium)"
