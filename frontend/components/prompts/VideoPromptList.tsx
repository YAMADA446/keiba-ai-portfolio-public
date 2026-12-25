import type { Run } from "@/lib/hooks";
import type { PromptInfo } from "@/lib/types";

import { PromptTable } from "./PromptTable";
import { UsingPrompt } from "./UsingPrompt";

interface Props {
  prompts: PromptInfo[];
  run: Run;
  busy: boolean;
}

/** 解説動画の台本のプロンプトの一覧。使うものを選ぶ（ADR 0018） */
export function VideoPromptList({ prompts, run, busy }: Props) {
  return (
    <section>
      <h2>動画の台本のプロンプトの一覧</h2>
      <UsingPrompt prompts={prompts} />
      <PromptTable prompts={prompts} current={null} run={run} busy={busy} />
      <p className="sub">
        名前を押すと、本文と、この版を作った理由を見られます。切り替えると、次に作る動画の台本から使います。作り終えた動画と、頼み終えた台本は変わりません。どの版で作ったかは、動画の一覧と詳細の画面に出ます。1本だけの希望は、版を作らずに「動画への指示」に書けます。
      </p>
    </section>
  );
}
