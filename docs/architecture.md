# 設計

## 全体

```mermaid
flowchart LR
  user([利用者]) --> web[画面<br/>Next.js]
  subgraph docker[Docker Compose]
    web --> api[API<br/>FastAPI]
    api <--> db[(PostgreSQL)]
    worker[worker<br/>収集と進行] <--> db
    worker -.->|動画を作るときだけ| voicevox[VOICEVOX<br/>ずんだもんの声]
  end
  worker -.->|押したときだけ| youtube[YouTube Data API]
  worker -->|3秒以上あける| jra[JRAのページ]
  bridge[橋渡し<br/>Mac上で動く] <-->|仕事を受け取り<br/>回答を返す| api
  bridge --> cli[公式のAI CLI<br/>Claude / Gemini / ChatGPT]
  bridge -.->|画面で頼まれたときだけ<br/>起動・停止| voicevox
```

AIはコンテナの中から呼びません。ログイン情報やAPIキーをコンテナに入れないためです（[ADR 0003](adr/0003-host-bridge.md)）。
画面「AIアカウント」で接続を解除したAIには、仕事を渡しません。Mac のログインは変えません（`services/connections.py`、[ADR 0025](adr/0025-disconnect-ai.md)）。

## 1レースが予想になるまで

```mermaid
sequenceDiagram
  participant W as worker
  participant D as DB
  participant A as AI
  participant P as 計算（scoring）
  W->>D: 出馬表を保存（人気の欄はない）
  A->>P: 4項目の採点（人気は見ていない）
  P->>D: 合計・順位・印を保存。以後は変更できない
  W->>D: ここで初めて人気を取得
  P->>D: 配当を見積もり、買うレースと買い目を作る
  W->>D: 結果と払戻を保存
  P->>D: AIごと、計算式ごとの成績を比べる
```

## 役割の分け方

| 場所 | 役割 | してはいけないこと |
|---|---|---|
| `scoring/` | 採点、買い目、払戻の計算 | 通信、DB、AI、現在時刻 |
| `collector/` | ページの読み取り | 推測で埋める |
| `services/` | 保存、待ち行列、1日分の進行 | 画面の都合を持ち込む |
| `api/` | 入出力の検査 | 複雑な判断を書く |
| `video/` | 動画の場面、台本の検査、組み立て | 記録にない数字を画面に出す |
| `bridge/` | 公式CLIの実行 | DBに触る、APIキーを配る |

AIに任せるのは、文章や成績から判断する部分だけです。決まった計算は、すべてプログラムが行います（[ADR 0001](adr/0001-ai-judges-code-calculates.md)）。

## 1日分の予想

`services/day_plans.py` が、収集 → 採点 → オッズ → 買い目 の順に1段階ずつ進めます。
状態はDBにあるので、途中で止めても続きから再開できます。AIの枠を使い切ったら、残りのレースを試さずに止まります。

当日は、採点の前に発表中の馬場を読み直します。「馬場とオッズを取り直す」を押すと、馬場が変わったレースだけを採点し直します（仕事 `going`、`jra_tasks.refresh_going`、[ADR 0030](adr/0030-refresh-going.md)）。

3連単は、単勝オッズから組ごとの配当を見積もり、予想配当15万円以上の組だけを、10万円以上になる見込みの高いレースから予算の分だけ買います（`scoring/highpay.py`、[ADR 0029](adr/0029-high-payout-bets.md)）。オッズの発表前は買いません。

確定した買い目は、画面で押したときだけ、買った3連単の組のオッズを取ります（仕事 `ticket_odds`、`services/ticket_odds.py`、[ADR 0028](adr/0028-ticket-odds.md)）。画面に出すだけで、採点・買い目・AIへの依頼には使いません。

トップの画面には、開催日の進み具合（出馬表から動画まで）と、次にすることを1つ出します（`services/progress.py`）。読むだけで、仕事は始めません。

## 出馬表とレース結果の検索

画面「出馬表」と「レース結果」で、年・月・開催日・会場から探せます。「レース結果」では、レース番号と3連単の配当（入れた金額以上）でも絞り込めます。絞り込みは `services/race_search.py` で共通です。
結果は、出馬表と一緒に集めたもの（3着まで）と、過去の結果（全頭。馬名は、走りの中身を集めたレースだけ）を合わせて探します（[ADR 0007](adr/0007-collect-past-results.md)）。

## 解説動画

確定した買い目から、`services/videos.py` が場面を作り、AIに台本だけを書かせます（仕事 `script`）。
worker が VOICEVOX で読み上げ、ffmpeg で MP4 にします（仕事 `video`）。数字はプログラムが画面に出し、AIには書かせません。
レースは発走の順に並べます。買い目は省かず、多いときはセリフに合わせて画面を切り替えて、全部出します（`cards.Card.page`）。
2027年からは、その年の1月1日からの収支も場面にし、答え合わせの画面にも年ごとに出します（`services/yearly.py`、[ADR 0026](adr/0026-yearly-balance.md)）。
台本のプロンプトはDBの版を使います（種類「動画」、[ADR 0018](adr/0018-video-prompt-versions.md)）。
台本は画面で直せます。AIの台本と同じ検査に通ったものだけを残します（`services/script_edits.py`、[ADR 0022](adr/0022-edit-script-by-hand.md)）。作る前に、動画と同じ絵と声を試し見できます（`services/video_preview.py`、[ADR 0024](adr/0024-preview-before-render.md)）。
読み方とレイアウトはDB、画面から取り込んだ素材は `素材/取り込み/` に置き、組み立てるときに読みます（[ADR 0021](adr/0021-video-settings.md)）。読み方のアクセントは、読み上げる直前にDBから VOICEVOX の辞書へ写します（`video/dictionary.py`、[ADR 0027](adr/0027-voicevox-dictionary.md)）。話し方・セリフの間・BGM の大きさもDBに1つだけ置きます（`video/sound.py`、[ADR 0023](adr/0023-video-sound.md)）。
使い方は [video.md](video.md)、理由は [ADR 0011](adr/0011-explainer-video.md) にあります。

YouTube へは、利用者が画面で押したときだけ、worker が上げます（仕事 `youtube`、`services/youtube.py`）。既定は非公開で、つないだチャンネルが設定と違えば上げません。更新用のトークンは入れ物の中のボリュームだけに置きます。選んだサムネイルは動画と同じフォルダに置き、動画を送った後に設定します（`services/thumbnails.py`、[ADR 0015](adr/0015-youtube-thumbnail.md)）。使い方は [youtube.md](youtube.md)、理由は [ADR 0012](adr/0012-youtube-upload.md) にあります。

## 失敗したとき

| 起こること | 動き |
|---|---|
| AIの回答の形がおかしい、馬が抜けている | 保存せず、失敗にする |
| AIが検索などの道具を使った | 回答を捨てる |
| Gemini の回答の途中でエラーが出た | 回答を使わず、失敗にする。枠切れなら、戻るまでの時間を出す |
| 依頼した後で人気や取消が変わった | 古い回答を捨てる |
| 橋渡しが途中で止まった | 失敗にする。勝手にやり直さない |
| 月額の枠を使い切った | 止まる。追加料金は、確認した1回だけ |
| ページの値が読めない | 「未取得」にする |
| 台本に場面にない馬番や、言わせない言い回しがある | 保存せず、失敗にする（「この日の結果」と「まとめ」だけは、前の場面の馬番と数字を振り返ってよい） |
| VOICEVOX が止まっている | 動画の仕事を失敗にし、起動の仕方を出す。台本は残る |

## 分かっている限界

- 本人だけが自分のMacで使う前提です。利用者のログイン機能はなく、`127.0.0.1` だけで待ち受けます
- ほかのサイトから操作されないよう、APIは `localhost`・`127.0.0.1` の名前で開かれた要求だけを受け付け、ほかのサイトのOriginや `Sec-Fetch-Site: cross-site` を拒みます（`main.same_site_only`）。名前を限るのは、DNSリバインディング（攻撃者の名前を `127.0.0.1` に向け直す手口）を止めるためです。別の機器から開くには、ポートの公開に加えて `ALLOWED_HOSTS` に名前を足します
- JRAのページの形が変わると、読み取りを直す必要があります
- 短期免許の騎手、地方・海外の一部、新馬の調教は取れません
- 予想が当たることは保証できません。成績の比較には、多くのレースが必要です
