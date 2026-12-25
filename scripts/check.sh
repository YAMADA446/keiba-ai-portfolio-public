#!/bin/sh
# CIと同じ検査を、手元でまとめて実行する
set -e
cd "$(dirname "$0")/.."
PATH="$HOME/.rd/bin:$PATH"
echo "== AIルール"
python3 scripts/check_ai_rules.py
(cd .claude/hooks && python3 -m unittest -q test_guard)
echo "== 橋渡し"
(cd bridge && python3 -W ignore -m unittest -q test_bridge)
echo "== バックエンド"
RUFF_ARGS="backend bridge .claude scripts --config backend/pyproject.toml"
if [ -x .venv/bin/python ]; then
  # 仮想環境（scripts/setup.sh で作る）があれば、それで動かす
  .venv/bin/ruff check $RUFF_ARGS
  .venv/bin/ruff format --check $RUFF_ARGS
  (cd backend && ../.venv/bin/pytest -q)
else
  # なければ、本番と同じイメージで動かす
  docker build -q -t keiba-api:dev backend >/dev/null
  docker run --rm -v "$PWD":/w:ro -w /w -e RUFF_NO_CACHE=true keiba-api:dev sh -c \
    "ruff check $RUFF_ARGS && ruff format --check $RUFF_ARGS"
  docker run --rm -v "$PWD/backend":/srv keiba-api:dev pytest -q
fi
echo "== 画面"
cd frontend
[ -d node_modules ] || npm ci
npm run lint
npm run format:check
npm test
npm run build
echo "すべて通りました"
