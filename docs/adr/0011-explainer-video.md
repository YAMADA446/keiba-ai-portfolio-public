# 0011 確定した1日の予想を、ずんだもんの解説動画にする（アップは利用者が行う）

> 2人の掛け合いと BGM は [0013](0013-duet-and-bgm.md) で足した。

> アップの部分は [0012](0012-youtube-upload.md) で変えた（押したときだけ、アプリから上げる）。

**状況**：1日の予想と根拠を、YouTube に出せる動画にまとめたい。声とキャラクターは、ずんだもんか、ゆっくり。台本は手で書くと手間がかかる。一方で、動画に事実と違う数字が出たり、当たることを約束する言い回しが入ったりすると困る。

**決定**：
- 声は VOICEVOX のずんだもん（話者3）にする。VOICEVOX エンジンは手元の Docker で動かし、外へ公開しない。ふだんは止めておき、使うときだけ `docker compose --profile video up -d voicevox` で起動する。画面の「動画」から起動・停止もできる。押すと頼みごとを1つ残し、Mac 上の橋渡しが決まった2つのコマンド（起動・停止）のどちらかだけを動かす。入れ物には Docker を操る権限を渡さない（`test_voicevox_runs_only_fixed_commands`、`test_voicevox_start_goes_through_bridge`）
- 材料は、確定した買い目だけにする。採点は、確定した時点の予想を使う（確定の後に採点し直したものは使わない）。場面（はじめ → 買うレースごと → WIN5 → まとめ）と、画面に出す印・馬番・買い目・点数・金額は、プログラムが記録から作る
- 台本（セリフと題名）だけを AI に書かせる（仕事 `script`）。材料に人気・オッズは入れない。人気・オッズを見て書いた説明文も入れず、採点の理由だけを渡す。回答は検査する：場面の並び、セリフの長さ、場面にない馬番、材料にない数字、言わせない言い回し（「必ず当たる」「儲かる」「有料」、URL など）。人気・オッズ・倍は、馬名やレース名に含まれていても言わせない。払戻・配当は、結果の場面の材料にあるときだけ話せる。1つでも外れたら、何も残さない
- 結果が出た日は、「予想と結果の動画」も選べる。買ったレースの後に結果の場面（1〜3着、3連単の払戻、的中か、その買い目の投資・返還・払戻）を置き、最後に1日の収支（答え合わせと同じ計算）を置く。どちらにするかは作り始めたときに決めて残す。台本を書いた後で結果が増えて場面が変わったら、合わないまま動画にしない
- 動画は worker が作る（仕事 `video`）。セリフごとに読み上げ、Pillow で 1920×1080 の画面を描き、ffmpeg で MP4（H.264・AAC）につなぐ。台本はそのままで、動画だけ作り直せる
- 説明欄の文はプログラムが作る。クレジット「VOICEVOX:ずんだもん」（0013 で四国めたんも加えた）と注意書き（当たる約束ではない、自己責任、20歳未満は購入できない）を必ず入れる。画面の右上にもクレジットを出す。目次は、YouTube の条件（0:00 から3つ以上、各10秒以上）を満たすときだけ付ける
- 立ち絵は、利用者が配布元の規約を確かめて入手し、`素材/ずんだもん/` に置く。リポジトリには入れない。PSD の立ち絵は `scripts/psd_character.py` で、表情×目×口の差分と `character.json`（名前・作者の表記・声の設定）にする。動画では声の大きさで口を動かし、決まった間隔でまばたきさせる。表情は結果から決める（的中・黒字はうれしい、不的中・赤字は困った）。AIに表情は決めさせない。差分がなければ1枚絵（`zundamon.png`）を使う。作者の表記は `credit.txt`（あれば優先）か `character.json` から説明欄に載る
- 立ち絵の組み合わせと声の設定は、JSON で差し替えられる形にしておく（将来、画面から選べるようにするための叩き台）。VOICEVOX へ渡す話し方は、速さ・高さ・抑揚・音量だけに限る
- YouTube へのアップと公開は、利用者が YouTube Studio で行う。YouTube の API は使わない

**理由**：
- VOICEVOX のずんだもんは、クレジットを書けば商用・非商用ともに使える（音声の利用規約、2026-12-10 に確認）。無料で、手元で動き、外へ何も送らない
- 数字をプログラムが出せば、AI が数字を間違えても画面には出ない。AI は話し言葉だけを書くので、検査も絞れる
- アップをアプリから行うと、Google の認証情報を持つことになり、公開の操作がアプリの中に入る。X への投稿も投稿画面を開くだけにしている（公開は利用者が行う）のと同じ考え

**選ばなかった案**：
- ゆっくり（AquesTalk）：使い方によって有料のライセンスが要り、キャラクターは東方Projectの二次創作として別のガイドラインも守る必要がある。まずずんだもんで形を固める
- 1レースごとの動画：利用者が「1日の予想のまとめ」を選んだ
- 台本をプログラムの定型文で作る：速く安定するが、単調になる
- YouTube の API で非公開のままアップ：上の理由で使わない

**困ること**：
- 台本は月額プランの枠を使う。急がない仕事なので、枠切れでも追加請求にしない（`PAYABLE_KINDS` に入れない）
- API と worker の入れ物に ffmpeg と日本語のフォントが入り、大きくなる。VOICEVOX の入れ物も大きく、メモリを使う
- 規約は変わることがある。公開する前に、音声の規約・キャラクターの利用の手引き・立ち絵の配布元の条件を利用者が確かめる。情報商材の宣伝や、有料の予想の販売には使わない（音声の規約で禁止）

**守らせる仕組み**：`test_cards_are_made_from_records_only`、`test_bad_script_is_rejected`、`test_horse_number_written_in_full_width_is_checked`、`test_banned_words_cover_promises_and_paid_services`、`test_script_is_not_payable`、`test_description_has_credit_notice_and_chapters`、`test_chapters_follow_youtube_rules`、`test_video_needs_locked_plan`、`test_video_flow`（材料に人気・オッズがないことも確かめる）、`test_bad_script_fails_job_and_keeps_nothing`、`test_result_scenes_follow_each_race_and_summary_comes_last`、`test_payout_words_only_where_the_data_has_them`、`test_popularity_word_in_horse_name_does_not_open_a_gap`、`test_result_video_needs_results`、`test_result_video_flow`（台本の後で結果が増えたら作らない）、`test_prediction_only_video_ignores_later_results`、`test_build_makes_mp4_with_real_ffmpeg`・`test_build_animates_character_with_real_ffmpeg`（CI で本物の ffmpeg を使う）、`test_moods_come_from_results_not_ai`、`test_mouth_opens_only_while_speaking`、`test_blink_is_periodic_and_short`、`test_voice_style_is_applied_and_limited`。
