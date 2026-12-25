# 0021 動画の読み方・素材・レイアウトを、画面で決める

**状況**：声が地名やレース名を読み間違えても直せなかった。立ち絵と BGM は、決まった名前でフォルダに置く必要があった。立ち位置・文字の大きさ・色は、プログラムを直さないと変えられなかった。利用者から、3つとも設定できるようにと頼まれた。

**決定**：画面「動画の設定」（`/video/settings`）を作り、次の3つを置く。どれも、動画を組み立てるときの設定を使う。できあがった動画は変わらず、「動画だけ作り直す」で今の設定になる。
- **読み方**：言葉とカタカナの組をDB（`video_readings`）に置き、読み上げる直前に置き換える。字幕と台本は変えない。数字や英字の途中には当てず、数字だけの言葉は登録できない
- **素材**：立ち絵（1枚絵か、差分の ZIP）・BGM・背景の画像を取り込む。置き場所は `素材/取り込み/` だけで、利用者が `素材/` の下に置いたものは読むだけにする。取り込んだものを先に使い、外すと元に戻る。動画の仕事がある間は変えられない
- **レイアウト**：DB（`video_layouts`）に名前を付けて残し、1つを「使用中」にする。前からの見た目は「標準」として残し、変えられない。使ったレイアウトの写しを動画（`videos.layout`）に残す。見本は、動画と同じプログラムが描く

**理由**：
- VOICEVOX の辞書だけに置くと、入れ物を作り直したときに消える。DBなら控えにも入る（今は、DBから辞書へ写している。[ADR 0027](0027-voicevox-dictionary.md)）
- 利用者の素材に書き込めないようにしておけば、取り込みを誤っても元の絵や曲がなくならない
- 数字で選べる範囲を絞れば、どの組み合わせでも、表・立ち絵・字幕が重ならず、文字が読める。ADR 0020 で見送った「選べる配置」を、この形で入れる

**選ばなかった案**：
- 自由に動かせる配置（ドラッグなど）：重なりや、クレジットの隠れを防ぎきれない
- ZIP の中の声の設定を使う：話し手と「VOICEVOX:ずんだもん」のクレジットが食い違うおそれがある。声はフォルダに置いた `character.json` の設定のまま
- 動画ごとにレイアウトを選ぶ：使用中を切り替えれば足りる。必要になったら足す

**困ること**：
- アクセント（音の高低）は直せない。直せるのは読みだけ → [ADR 0027](0027-voicevox-dictionary.md) で直せるようにした
- 読み方で別の言葉を言わせることもできる。登録は利用者だけが行い、上げる前に音を聞いて確かめる
- 取り込んだファイルの権利は、アプリでは確かめられない。表記（クレジット）も利用者が書く
- nginx が受け取る大きさの上限を、素材のURLだけ 40MB に上げた

**守らせる仕組み**：`test_reading_changes_only_registered_words`、`test_bad_readings_are_refused`、`test_standard_layout_is_the_look_before_layouts`、`test_nothing_overlaps_in_any_layout`、`test_unreadable_or_unknown_settings_are_refused`（クレジットを消す設定がないことも確かめる）、`test_imported_character_wins_and_the_folder_is_untouched`、`test_zip_of_poses_moves_the_mouth`、`test_bad_character_keeps_the_one_before`、`test_bgm_is_checked_and_chosen_by_kind`、`test_assets_are_not_changed_while_making_a_video`、`test_unknown_names_do_not_reach_the_disk`、`test_video_is_made_with_the_settings_of_that_time`。
