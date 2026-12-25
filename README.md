# 競馬予想アプリ

[![CI](https://github.com/YAMADA446/keiba-ai-portfolio-public/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/YAMADA446/keiba-ai-portfolio-public/actions/workflows/ci.yml)

出馬表を集め、**AIが判断し、プログラムが計算し、結果と比べて改善する**個人用のWebアプリです。
競馬を題材に、「AIを業務で使うときの困りごと」を仕組みで解くことを目指しました。

| AIを使うときの困りごと | このアプリの解き方 |
|---|---|
| 計算を間違える、毎回答えが違う | 採点でAIがするのは4項目の判断だけ。計算と検算はプログラム |
| 見せてはいけない情報に引きずられる | 採点するAIには人気を渡さない。最初の採点が終わるまでは、**取得すらしない** |
| 後から都合よく書き換わる | 保存した採点は、変更を拒む |
| 気付かないうちに料金がかかる | 月額の枠が基本。追加料金は1回ごとの確認と上限つき |
| 人によってAIの使い方が違う | [共通のルール](docs/ai-team-development.md)を、フックとCIで守らせる |

## 動かしてみる

Docker だけで動きます。AIの契約も、競馬サイトへの通信も要りません（データはすべて架空です）。

```sh
docker compose -f compose.demo.yaml up --build
```

http://localhost:8090 を開いてください。止めるときは `docker compose -f compose.demo.yaml down` です。

### 評価表：AIの採点と、昔からの計算式を並べる

![評価表](docs/images/score.png)

### 答え合わせ：どの方法がよく当たるかを、同じレースで比べる

![答え合わせ](docs/images/review.png)

<details>
<summary>1日の予想：予算・方針・券種を選ぶ画面</summary>

![1日の予想](docs/images/day.png)

</details>

画像の数字はデモ用の架空のもので、実際の成績ではありません。

## 見てほしいところ

| 見どころ | コード |
|---|---|
| 人気を見せないことを、型と保存の仕組みで守る | [domain.py](backend/app/domain.py)／[models.py](backend/app/models.py)／[ADR 0002](docs/adr/0002-blind-scoring.md) |
| 通信もDBも使わない、テストしやすい計算 | [scoring/](backend/app/scoring/)／[テスト](backend/tests/test_scoring.py) |
| ログイン情報をコンテナに入れない、AIの呼び出し | [ai_bridge.py](bridge/ai_bridge.py)／[ADR 0003](docs/adr/0003-host-bridge.md) |
| 何度押しても二重に料金がかからない流れ | [api/ai.py](backend/app/api/ai.py)／[ADR 0004](docs/adr/0004-paid-run-needs-confirmation.md) |
| AIの指示文を版で管理し、2つの版を同じ日・同じレースで比べる | [picks.py](backend/app/services/picks.py)／[ADR 0010](docs/adr/0010-compare-pick-versions-on-same-day.md) |
| 過去の結果で確かめてから決めた買い方と、良くならないことの記録 | [highpay.py](backend/app/scoring/highpay.py)／[ADR 0029](docs/adr/0029-high-payout-bets.md) |
| 止まっても続きから再開できる、1日分の処理 | [day_plans.py](backend/app/services/day_plans.py) |
| AIの説明を、届いた分から表示する | [predictions.py](backend/app/api/predictions.py)／[sse.ts](frontend/lib/sse.ts) |
| チームで共有するAIルールと、その検査 | [AGENTS.md](AGENTS.md)／[.claude/](.claude/)／[check_ai_rules.py](scripts/check_ai_rules.py) |

## 技術

| 部分 | 使ったもの |
|---|---|
| 画面 | TypeScript、Next.js、React |
| API | Python、FastAPI、SQLAlchemy、Pydantic、Alembic |
| DB | PostgreSQL |
| AI | Claude、Gemini、ChatGPT（公式CLI経由。ChatGPTは休止中で、実際の予想は未確認） |
| 品質 | pytest、Vitest、Playwright、Ruff、ESLint、Prettier、GitHub Actions |
| 動画 | VOICEVOX（ずんだもん）、Pillow、ffmpeg、YouTube Data API（動画のアップは確認済み。サムネイルの送信は未確認） |
| 実行環境 | Docker Compose |

## テストとCI

| 対象 | テスト | 件数 |
|---|---|---|
| API・採点・収集 | pytest | 716 |
| 画面の計算と文字の整形 | Vitest | 87 |
| 画面の通し（架空データのデモ） | Playwright | 32 |
| AIの橋渡し | unittest | 21 |
| AIの操作を止めるフック | unittest | 3 |

件数は 2026-12-25 の実測です。

プルリクエストと main への反映のたびに、[GitHub Actions](.github/workflows/ci.yml) で次を調べます。

- **AIルール**：ルールに書いたテストが実在するか、説明書のリンクが切れていないか、フックが危険な操作を止めるか
- **書き方**：Ruff（Python）、ESLint と Prettier（画面）
- **型とビルド**：TypeScript の型検査と、Next.js のビルド
- **テスト**：上の表のすべて。動画の組み立ては本物の ffmpeg で、画面の通しは Docker で起動したデモで確かめる

## 開発

```sh
scripts/setup.sh   # 開発環境を作る（Python 3.12 の仮想環境 .venv と、画面の依存）
scripts/check.sh   # CIと同じ検査をまとめて実行（画面の通しテストを除く。.venv があればそれを使う）
```

- [設計](docs/architecture.md)
- [決定の記録（ADR）](docs/adr/README.md)
- [チームでAIを使うためのルール](docs/ai-team-development.md)
- [解説動画の作り方](docs/video.md)
- [YouTube へのアップ](docs/youtube.md)

このアプリは、AI（主に Claude Code）と一緒に作りました。
人が、目的、守ること、料金と公開の判断を決め、AIが実装とテストを書きました。
[起きた失敗と対策](docs/ai-team-development.md#実際に起きたことと対策)も載せています。

## 利用について

コードと設計を見ていただくために公開しています。オープンソースではなく、許可のない複製・改変・再配布はできません。
デモを手元で動かすことはできます。くわしくは [LICENSE](LICENSE) をご覧ください。

## 限界と注意

- 予想が当たることは保証しません。馬券は自動で買いません
- 本人だけが自分のMacで使う前提です。公開サーバーには置かないでください
- JRAのデータやページの写しは含みません。収集機能は私的な利用のためのもので、使うときは各サイトの決まりを確かめてください
- 解説動画は、押したときだけ YouTube に上げます（既定は非公開。自動では上げません）。声は VOICEVOX:ずんだもん です。公開する前に各規約を確かめてください（[video.md](docs/video.md)、[youtube.md](docs/youtube.md)）
- JRAとは関係のない、個人の作品です
