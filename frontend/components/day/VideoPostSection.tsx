import { videoPostText } from "@/lib/post";
import type { YoutubeUploadInfo } from "@/lib/types";

import { PostEditor } from "../PostEditor";

/** 動画と一緒に、予想をXへポストする。文はプログラムが作り、上げ終わった動画のURLを付ける */
export function VideoPostSection({ info }: { info: YoutubeUploadInfo }) {
  // 新しい順に並んでいる。最後に上げた動画のURLを使う
  const done = info.uploads.find((u) => u.status === "完了" && u.youtube_id);
  return (
    <section>
      <h2>Xにポストする</h2>
      {done?.privacy === "非公開" && (
        <p className="err">
          この動画は「非公開」で上げました。公開に切り替えるまで、URLを開いても、ほかの人は見られません。
        </p>
      )}
      {info.post ? (
        <PostEditor
          original={videoPostText(info.post)}
          rows={12}
          url={done ? `https://youtu.be/${done.youtube_id}` : null}
        />
      ) : (
        <p className="err">確定した予想の記録が足りないため、文を作れません。</p>
      )}
    </section>
  );
}
