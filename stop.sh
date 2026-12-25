#!/bin/sh
# AIの橋渡しと、このアプリのコンテナをすべて止める。DBや出馬表のデータは残る
cd "$(dirname "$0")" || exit 1
PATH="$HOME/.rd/bin:$PATH"
pid=$(cat .bridge.pid 2>/dev/null)
bridge() { [ -n "$pid" ] && ps -p "$pid" -o command= 2>/dev/null | grep -q 'bridge/ai_bridge\.py'; }
if bridge; then
  kill "$pid"
  for _ in 1 2 3 4 5; do bridge || break; sleep 1; done
  if bridge; then kill -9 "$pid"; sleep 1; fi
  if bridge; then echo "AIの橋渡しを止められません（番号 $pid）" >&2; exit 1; fi
  echo "AIの橋渡しを止めました"
fi
rm -f .bridge.pid
if ! docker info >/dev/null 2>&1; then
  echo "Dockerが動いていないので、コンテナは止まっています"
  exit 0
fi
# 使うときだけ起動する入れ物（VOICEVOX など、profile つき）も止める
docker compose --profile '*' stop || exit 1
if [ -n "$(docker compose ps -q --status running)" ]; then
  echo "止まっていないコンテナがあります" >&2
  docker compose ps
  exit 1
fi
echo "アプリを止めました"
