# 0012 解説動画を、押したときだけ YouTube に上げる（既定は非公開）

**状況**：ADR 0011 では、YouTube へのアップを利用者が YouTube Studio で行うことにした。利用者から、アプリから上げられるようにしたいと頼まれた。あわせて、上げる先のチャンネル、基本タイトル、タグ、再生リストも、アプリで管理したい。

**決定**：
- YouTube Data API v3 を使う。OAuth（ウェブ アプリケーション、PKCE と state つき）で、利用者のアカウントを1つつなぐ。スコープは `youtube`（アップと再生リストの読み書き）だけを求め、前に許可した別のスコープは混ぜない
- 上げるのは、利用者が画面で内容を確かめて押したときだけ。要求に `confirm: true` がないと受け付けない。自動では上げない。上げ済みの動画をもう一度上げるときは、別の印（`again`）が要る
- 既定の公開範囲は「非公開」。公開や限定公開を選んだときは、確認の文で知らせる。公開は YouTube Studio で確かめてから行うことを勧める
- 上げる先のチャンネルの ID を設定に持つ。つないだアカウントのチャンネルが違えば、受け付けない。worker が上げる直前にも、YouTube に聞き直して確かめる
- 秘密の値：クライアントの ID と secret は `.env`。更新用のトークンは、入れ物の中のボリューム（`/data/youtube/token.json`、持ち主だけが読める）に置く。DB・画面・ログ・Mac のフォルダには出さない。フックが `/data/youtube` に触れる操作を止める
- 設定（チャンネル ID、基本タイトル（既定は `{title}`。`{title}` `{date}` `{kind}` が使える）、タグ、既定の公開範囲、カテゴリ、再生リスト）は DB に置く。再生リストはチャンネルから読み込むか、アプリから作る。予想の動画と、予想と結果の動画で、入れる再生リストを分けられる
- 上げるのは worker の仕事（`youtube`）。途中で止まった仕事は、やり直さずに失敗にする（同じ動画が2本上がるのを防ぐ）。動画を送り始めた後で切れたときは「要確認」にし、YouTube Studio で確かめた印（`again`）がないと上げ直さない
- ffmpeg には PATH だけを渡し、秘密の値を含む環境変数を渡さない
- Google から戻ってきたときの断りの理由は、決まった文にして画面に出す（Google から届いた文はそのまま載せない）
- Google から戻ってくる所（`GET /api/youtube/callback`）だけは、ほかのサイトからの移動を受け付ける（`main.same_site_only`）。state と PKCE が合わないものは捨てる

**理由**：
- 上げる手間を減らしたいという利用者の判断。ADR 0011 で心配した「公開の操作がアプリに入る」ことは、押したときだけ・既定は非公開・チャンネルの確認、で抑える
- 料金はかからない。YouTube Data API は無料の枠（1日の上限あり）で、枠を超えると、その日は上げられないだけ
- Google のクライアント用ライブラリは使わず、httpx で書く。必要な呼び出しは少なく、テストで Google の代わりを置きやすい

**選ばなかった案**：
- スコープを `youtube.upload` だけにする：再生リストへ入れる操作（playlistItems.insert）には `youtube` か、同じくらい広い `youtube.force-ssl` が要る。利用者が再生リストの管理を頼んだので、`youtube` にした。トークンが漏れたときの被害は大きいので、置き場所を入れ物の中に限る
- 今までどおり YouTube Studio で手で上げる：利用者が上げる機能を頼んだ
- トークンを DB に置く：DB の控え（`.local/backup/`）に秘密が入ってしまう
- トークンを Mac のフォルダに置く：AI の道具から読める場所に秘密が出る
- 予約投稿や、上げた後の自動公開：公開の操作は利用者が行う

**困ること**：
- 利用者が Google Cloud でプロジェクトと OAuth クライアントを作り、YouTube Data API v3 を有効にする必要がある（手順は docs/youtube.md）
- 確認（監査）を受けていない API プロジェクトから上げた動画は、非公開に限られる、という説明が Google の文書にある（版によって書き方が違う。2026-12-10 に確認）。公開できないときは YouTube Studio で公開に切り替えるか、監査を申し込む
- OAuth の同意画面が「テスト」のままだと、更新用のトークンは7日で切れることがある。切れたら画面でつなぎ直す
- 1日に上げられる本数には、枠による上限がある
- つなぐ途中の手続き（state）は API のメモリに置く。つなぐ途中で API を再起動したら、もう一度押す。API を複数の処理で動かすようにしたら、置き場所を変える

**守らせる仕組み**：`test_upload_needs_confirmation`、`test_default_privacy_is_private`、`test_other_channel_in_settings_blocks_upload`、`test_channel_is_checked_again_just_before_upload`、`test_interrupted_upload_is_not_sent_twice`、`test_second_upload_while_waiting_is_refused`、`test_token_is_kept_private_and_never_shown`、`test_callback_rejects_unknown_state`、`test_only_the_callback_accepts_cross_site`、`test_login_uses_state_and_pkce`、`test_upload_flow`、`test_failure_after_sending_needs_check_before_again`、`test_login_does_not_mix_other_scopes`、`test_callback_error_text_is_not_passed_through`、`test_template_with_nested_format_is_rejected`、`test_ffmpeg_does_not_get_secrets`、`.claude/hooks/test_guard.py`（`/data/youtube` を止める）。
