# 決定の記録（ADR）

| 番号 | 決定 |
|---|---|
| [0001](0001-ai-judges-code-calculates.md) | AIは判断、計算はプログラム |
| [0002](0002-blind-scoring.md) | 採点が終わるまで人気を見せない |
| [0003](0003-host-bridge.md) | AIはMac上の橋渡しから呼ぶ |
| [0004](0004-paid-run-needs-confirmation.md) | 追加料金は1回ごとに確認する |
| [0005](0005-one-source-for-ai-rules.md) | AIのルールは1か所に書く |
| [0006](0006-import-prompts.md) | 予想のプロンプトを画面から取り込む |
| [0007](0007-collect-past-results.md) | 過去のレース結果を集めて、大穴レースの傾向を調べる |
| [0008](0008-race-picking-prompt.md) | 荒れるレースの選び方を、予想と分けて版で入れ替える |
| [0009](0009-prompts-live-in-db.md) | 予想のプロンプトの正本をDBにする |
| [0010](0010-compare-pick-versions-on-same-day.md) | 荒れるレースの選び方は、2つの版を同じ日に並べて比べる |
| [0011](0011-explainer-video.md) | 確定した1日の予想を、ずんだもんの解説動画にする |
| [0012](0012-youtube-upload.md) | 解説動画を、押したときだけ YouTube に上げる（既定は非公開） |
| [0013](0013-duet-and-bgm.md) | 解説動画を2人の掛け合いにし、結果で切り替わる BGM を付ける。AIとモデルを選べるようにする |
| [0014](0014-buy-debut-and-jump-races.md) | 新馬戦と障害も、予想して買う |
| [0015](0015-youtube-thumbnail.md) | YouTube のサムネイルは、利用者が選んだ画像を動画と一緒に送る |
| [0016](0016-revise-prompts-from-results.md) | 答え合わせから、AIに予想とレース選びのプロンプトを直させる |
| [0017](0017-review-video.md) | 答え合わせとプロンプトの反省も、解説動画にする |
| [0018](0018-video-prompt-versions.md) | 動画の台本のプロンプトも、DBで版として管理する |
| [0019](0019-edit-prompts-by-talk.md) | 指示を書いてプロンプトを直し、マイナーバージョンとして残す |
| [0020](0020-table-between-characters.md) | 動画の2人を左右に分け、表をその間に置く |
| [0021](0021-video-settings.md) | 動画の読み方・素材・レイアウトを、画面で決める |
| [0022](0022-edit-script-by-hand.md) | 動画の台本を、利用者が画面で直す |
| [0023](0023-video-sound.md) | 動画の話し方・間・BGM の大きさを、画面で決める |
| [0024](0024-preview-before-render.md) | 動画を作る前に、絵と声を試し見できるようにする |
| [0025](0025-disconnect-ai.md) | AIの接続の解除は、このアプリの中だけで行う |
| [0026](0026-yearly-balance.md) | 2027年から、1年の収支を数え、解説動画に出す |
| [0027](0027-voicevox-dictionary.md) | 登録した読み方とアクセントを、VOICEVOX の辞書に写す |
| [0028](0028-ticket-odds.md) | 確定した買い目のオッズは、押したときだけ取り、別の表に残す |
| [0029](0029-high-payout-bets.md) | 3連単は、予想配当15万円以上の組だけを、荒れる見込みの高いレースから買う |
| [0030](0030-refresh-going.md) | 当日の馬場を取り直し、馬場が変わったレースだけを採点し直す |
