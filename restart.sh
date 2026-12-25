#!/bin/sh
# アプリとAIの橋渡しを止めてから、起動し直す。DBや出馬表のデータは残る
cd "$(dirname "$0")" || exit 1
./stop.sh || exit 1
# exec で start.sh に置き換えるので、橋渡しの番号の記録（.bridge.pid）は start.sh と同じに働く
exec ./start.sh
