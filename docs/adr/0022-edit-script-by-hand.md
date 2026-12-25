# 0022 動画の台本を、利用者が画面で直す

**状況**：台本の1か所だけを直したいときも、AIに全部を書き直させるしかなかった。枠を使ううえに、良かった所まで変わってしまう。

**決定**：画面（`/video/{番号}/script`）で、セリフ・話し手・順番・題名を直せるようにする。保存するときは、AIの台本と同じ検査（`script.problems`）に通す。通らなければ何も残さず、直す所を伝える。

**しくみ**：
- 直した台本は `videos.script` に上書きし、AIが書いた台本は、初めて直したときに同じ所へ `original` として残す。画面から呼び戻せる。DBの表は変えない
- セリフを直すと `pending` の印を付け、動画を作り直すと消す。印がある間は、YouTube に上げられない
- 動画を作っている間と、YouTube に上げている間（待ちも含む）は、台本を直すことも作り直すこともできない。ほかの画面で先に直されていたら、上書きせずに断る

**理由**：
- 人が直しても、事実と違う数字や、当たる約束が動画に入ってはいけないのは同じ。検査を分けると、片方がゆるむ
- 直す前の動画をうっかり公開すると、YouTube では差し替えられない

**選ばなかった案**：
- 検査に落ちても、確かめれば保存できる：馬番の言い間違いを見つける仕組みがなくなる
- 直すたびに版を残す：戻したいのはほとんど「AIの初めの台本」なので、1つで足りる
- AIに直させる（ADR 0013 の「将来」）：1か所の直しには手で書くほうが速く、枠も使わない

**困ること**：
- 検査は言葉と数字だけを見る。意味の間違いは、人が読んで確かめる
- 直している途中の文は、保存するまで残らない（画面を閉じるときに知らせる）
- 前に手で残した台本には、戻せない

**守らせる仕組み**：`test_edit_passes_the_same_check_as_the_ai`、`test_scenes_and_speakers_cannot_be_dropped`、`test_edit_is_kept_and_goes_into_the_video`、`test_save_can_start_the_video_and_waits_while_making`、`test_edit_from_an_old_page_is_refused`、`test_video_of_the_script_before_the_edit_is_not_uploaded`、`test_script_and_video_do_not_change_while_uploading`。
