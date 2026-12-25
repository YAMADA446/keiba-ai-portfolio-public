import { postText } from "@/lib/post";
import type { Prediction, RaceDetail } from "@/lib/types";

import { PostEditor } from "../PostEditor";

/** 予想の文を作り、Xの投稿画面を開く */
export function PostSection({ race, prediction }: { race: RaceDetail["race"]; prediction: Prediction }) {
  return (
    <section>
      <h2>Xにポストする</h2>
      <PostEditor original={postText(race, prediction)} />
    </section>
  );
}
