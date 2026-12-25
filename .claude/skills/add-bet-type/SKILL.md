---
name: add-bet-type
description: 新しい券種を追加する、または券種の買い方を変えるときの手順。「券種を追加」「買い方を変える」と頼まれたときに使う。
---

# 券種を追加する

1. 予想のプロンプトの新しい版を作り、「券種」の表に買い方を書く（正本はDB。プロンプトの画面から理由を書いて取り込む。ADR 0009）
2. `backend/app/scoring/daybets.py`
   - `TYPES` に足す。着順を当てる券種なら `ORDERED` にも足す
   - `race_lines` に買い目を足す。発売に必要な頭数を条件に入れる
   - `settle_lines` の返還の決まりを確かめる
3. `backend/app/collector/parse.py` の `PAY` に、払戻の読み取りを足す
4. `frontend/lib/format.ts` の `ORDERED_BETS` を、2と合わせる
5. テストを足す
   - 点数、重複がないこと、取消の馬が入らないこと
   - 当たり、外れ、返還、同着
   - 頭数が足りないときに買わないこと
6. `/verify` を実行する
