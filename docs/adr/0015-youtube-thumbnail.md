# 0015 YouTube のサムネイルは、利用者が選んだ画像を動画と一緒に送る

**状況**：アプリから YouTube に上げる（ADR 0012）とき、サムネイルを決められず、YouTube が動画の中から自動で選んでいた。変えるには YouTube Studio を開く必要があった。利用者から、アプリで設定したいと頼まれた。

**決定**：動画ごとに画像を1枚選べるようにする。API が 1280×720 の JPEG に直し、動画と同じフォルダ（`VIDEO_DIR/{動画の番号}.thumbnail.jpg`）に置く。YouTube へは、利用者が「上げる」を押した後、動画を送り終えてから `thumbnails.set` で送る。

**理由**：
- 選んだだけでは外へ送らないので、「押したときだけ上げる」（ADR 0012）を変えずに済む
- `thumbnails.set` は、今の許可（スコープ `youtube`）で使え、追加の料金もかからない
- 作り直した画像だけを送るので、写真に付いた位置情報などが YouTube に出ない。大きさの上限（2MB）も守れる
- ファイルの名前が動画の番号で決まるので、DB に列を足さなくてよい

**選ばなかった案**：
- 動画の場面や題名から自動で作る：頼まれたのは画像の設定。必要になったら足す
- 比の違う画像を切り取る：文字や馬番が切れても気づきにくい。黒い余白を足す
- サムネイルに失敗したら、アップを「失敗」にする：動画はもう上がっているので、もう一度押すと2本上がる

**困ること**：
- 電話番号の確認が済んでいないチャンネルでは、YouTube がサムネイルを断る。動画は「完了」のまま、YouTube Studio で設定するよう知らせる
- 上げた後でサムネイルだけを替えるときは、YouTube Studio で行う
- 画像の権利はアプリでは確かめられない。利用者が確かめる

**守らせる仕組み**：`test_thumbnail_is_set_after_upload`（選んだだけでは送らない）、`test_thumbnail_failure_keeps_upload`、`test_thumbnail_is_not_changed_while_uploading`、`test_thumbnail_is_resized_without_cropping_and_loses_metadata`、`test_bad_thumbnails_are_refused`。
