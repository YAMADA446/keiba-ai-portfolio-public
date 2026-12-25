import type { Run } from "@/lib/hooks";
import type { PromptInfo } from "@/lib/types";

import { PromptTable } from "./PromptTable";
import { UsingPrompt } from "./UsingPrompt";

interface Props {
  prompts: PromptInfo[];
  run: Run;
  busy: boolean;
}

/** 予想のプロンプトの一覧。使うものを選ぶ */
export function PromptList({ prompts, run, busy }: Props) {
  return (
    <section>
      <h2>予想のプロンプトの一覧</h2>
      <UsingPrompt prompts={prompts} />
      {prompts.length === 0 ? (
        <p className="err">
          まだ予想のプロンプトがありません。下の「予想のプロンプトを取り込む」から取り込むまで、予想はできません。
        </p>
      ) : (
        <PromptTable prompts={prompts} current={null} run={run} busy={busy} />
      )}
      <p className="sub">
        名前を押すと、本文と、この版を作った理由を見られます。版はDBだけに残ります（Gitには入れません）。控えは{" "}
        <code>scripts/backup_prompts.py</code>{" "}
        で取ります。プロンプトを変えても、保存済みの採点はそのままです。新しいプロンプトで採点するには、レースの画面の「もう一度予想する」か、1日の予想の「採点し直す」を使います。
      </p>
    </section>
  );
}
