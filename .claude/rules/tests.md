---
paths:
  - "backend/tests/**"
  - "bridge/test_*.py"
  - "frontend/**/*.test.ts"
  - "frontend/e2e/**"
---

# テスト

- 本物のJRA、本物のAI、料金のかかる操作を呼ばない
- 馬名、騎手名、成績は架空にする
- テストを通すために、期待する値を変えない。変えるときは、仕様が変わった理由を書く
- 「守るルール」（AGENTS.md）のテストを消したり、弱めたりしない
