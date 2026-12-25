import type { Run } from "@/lib/hooks";
import type { PickPromptInfo, PromptInfo } from "@/lib/types";

import { PromptTable } from "./PromptTable";

interface Props {
  prompts: PromptInfo[];
  /** 今の版（本命）と試す版（挑戦）。ファイルの版のこともある */
  current: PickPromptInfo | null;
  run: Run;
  busy: boolean;
}

/** 荒れるレースの選び方の版。挑戦にして今の版と並べて試し、良ければ本命にする（ADR 0010・0016） */
export function PickPromptList({ prompts, current, run, busy }: Props) {
  return (
    <section>
      <h2>荒れるレースの選び方の一覧</h2>
      <p>
        本命（今の版）：<b>{current?.name ?? "なし"}</b>
        {current?.problem && <span className="err">（{current.problem}）</span>}
        <br />
        挑戦（並べて試す版）：<b>{current?.challenger?.name ?? "なし"}</b>
        {current?.challenger_problem && <span className="err">（{current.challenger_problem}）</span>}
      </p>
      {prompts.length === 0 ? (
        <p className="sub">
          画面で管理する版はまだありません。下の「荒れるレースの選び方を取り込む」でファイルを取り込むか、「答え合わせ」の画面で「荒れるレースの選び方を直す」を使うと、ここに入ります。
        </p>
      ) : (
        <PromptTable prompts={prompts} current={current} run={run} busy={busy} />
      )}
      <p className="sub">
        名前を押すと、本文と、AIが変えた点を見られます。挑戦にすると、「1日の予想」の「荒れるレースを選ぶ」で、本命と同じ日に並べて選びます（AIの枠を版の数だけ使います）。比べた結果は「答え合わせ」に出ます。ここで選んだ版は、プロンプト/レース選び/
        のファイルより先に使います。
      </p>
    </section>
  );
}
