# AGENTS.md

このファイルが、人とAIの共通ルールの**正本**です。Claude Code、Codex、Gemini、GitHub Copilot は、すべてここを読みます。
ツール別のファイル（`CLAUDE.md`、`GEMINI.md`、`.github/copilot-instructions.md`）に、ルールを書き写さないでください。

## これは何か

JRAの出馬表を集め、AIとプログラムで採点し、買い目を出し、結果と比べて改善する個人用アプリです。
Next.js + FastAPI + PostgreSQL。返答、画面、コメント、コミットは日本語で書きます。

## 絶対に守ること

| # | ルール | 守らせている仕組み |
|---|---|---|
| 1 | 採点の前に、人気・オッズをAIへ見せない | `Race` に欄がない／`test_race_model_has_no_popularity` |
| 2 | 保存した採点を変えない | `models.py` が変更を拒む／`test_frozen` |
| 3 | AIに検索などの道具を使わせない | `bridge/` が回答を捨てる／`test_codex` `test_agy` |
| 4 | 勝手に追加料金を発生させない | 毎回の確認・1回限り・上限つき／`test_paid_needs_confirmation_every_time` |
| 5 | 取れないデータを推測で埋めない。「未取得」と書く | 取り込み時の検査／`test_bad_markdown_is_rejected` |
| 6 | 秘密の値と個人の記録に触れない（`.env`、`記録/`、YouTube のトークン） | `.claude/hooks/guard.py`／`.gitignore` |
| 7 | 馬券を自動で買わない | その機能を作らない |
| 8 | YouTube へは、利用者が押したときだけ上げる。既定は非公開、違うチャンネルには上げない | `confirm` の必須・チャンネルの確認／`test_upload_needs_confirmation` `test_channel_is_checked_again_just_before_upload` |

ルールを変えるときは、右の仕組みも同じ変更に含めます。

## コマンド

```sh
docker compose -f compose.demo.yaml up --build   # 架空データのデモ → http://localhost:8090
./start.sh                                       # 本番（AIの橋渡しを含む） → http://localhost:8080
./stop.sh                                        # 停止（データは残る）
./restart.sh                                     # 止めてから起動し直す（データは残る）
scripts/setup.sh                                 # 開発環境を作る（Pythonの仮想環境 .venv と画面の依存）
scripts/check.sh                                 # CIと同じ検査をまとめて実行（.venv があればそれを使う）
```

1件だけ試すとき：

```sh
cd backend && ../.venv/bin/pytest -q tests/test_scoring.py::test_forms
# .venv がないとき：cd backend && docker build -q -t keiba-api:dev . && docker run --rm -v "$PWD":/srv keiba-api:dev pytest -q tests/test_scoring.py::test_forms
cd frontend && npx vitest run -t "SSE"
cd bridge && python3 -m unittest test_bridge.BridgeTest.test_plan_only
```

## 構成

- `backend/app/scoring/`：採点と買い目。**通信・DB・AIを使わない純粋な関数だけ**を置く
- `backend/app/collector/`：JRAのページの読み取り。`parse.py` は通信しない
- `backend/app/services/`：保存、AIの待ち行列、1日分の進行、答え合わせ、YouTube へのアップ（`youtube.py`）
- `backend/app/api/`：入出力の検査だけ。判断は `services/` に置く
- `backend/app/video/`：解説動画の場面・台本の検査・組み立て。数字はプログラムが出し、AIには台本だけを書かせる
- `bridge/`：Mac上で動き、ログイン済みの公式CLIでAIを呼ぶ。画面で頼まれたときは VOICEVOX の起動・停止（決まった2つのコマンドだけ）も行う。標準ライブラリだけを使う
- `frontend/`：`lib/types.ts` がAPIの型。`components/` は画面ごとに分ける

くわしくは [docs/architecture.md](docs/architecture.md)、決定の理由は [docs/adr/](docs/adr/) にあります。

## 仕事の進め方

1. 変更の前に、関係するテストと `.claude/rules/` を読む
2. 不具合は、先に失敗するテストを書く
3. 終える前に `scripts/check.sh` を通す。通らないものを「完了」と言わない
4. 試していないことは「試していない」と書く
5. コミット、プッシュ、公開、料金のかかる操作は、頼まれたときだけ行う
6. このリポジトリは公開が前提。公開範囲は利用者だけが変える。実在のページの写し、個人の記録、実際の購入と予想の成績を、コード・文書・コミット・PRに入れない
