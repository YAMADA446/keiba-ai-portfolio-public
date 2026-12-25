#!/bin/sh
# アプリを起動し、AIの橋渡しを動かす。止めるときは ./stop.sh
cd "$(dirname "$0")" || exit 1
old=$(cat .bridge.pid 2>/dev/null)
if [ -n "$old" ] && ps -p "$old" -o command= 2>/dev/null | grep -q 'bridge/ai_bridge\.py'; then
  echo "すでに動いています。やり直すときは、先に ./stop.sh を実行してください"
  exit 1
fi
PATH="$HOME/.rd/bin:$PATH" docker compose up -d --build || exit 1
(cd bridge && npm ci --silent --no-audit --no-fund) || echo 'ChatGPT用の部品を入れられませんでした'
# exec では番号が変わらないので、この番号が橋渡しの番号になる
echo $$ > .bridge.pid
exec python3 bridge/ai_bridge.py
