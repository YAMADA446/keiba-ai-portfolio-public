---
name: verify
description: 変更を終える前の確認。「確認して」「仕上げて」「テストして」と頼まれたとき、またはコミットの前に使う。
---

# 仕上げの確認

1. `scripts/check.sh` を実行し、全部通す
2. 画面を変えたら、デモを起動して目で見る
   `docker compose -f compose.demo.yaml up -d --build` → http://localhost:8090
   終わったら `docker compose -f compose.demo.yaml down`
3. 触れた所に応じて、`blind-guard`、`billing-guard`、`docs-reviewer` に確認させる
4. 次の形で報告する
   - 通った検査と件数
   - 失敗した検査と、その出力
   - 試していないこと
