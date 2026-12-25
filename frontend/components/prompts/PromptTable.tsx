import Link from "next/link";

import { dateTime } from "@/lib/format";
import type { Run } from "@/lib/hooks";
import { newestFirst, parentVersion, promptKey, promptPath, stateOf, versionLabel } from "@/lib/prompts";
import type { PickPromptInfo, PromptInfo } from "@/lib/types";

import { DataTable } from "../DataTable";
import { PromptActions } from "./PromptActions";

interface Props {
  prompts: PromptInfo[];
  current: PickPromptInfo | null;
  run: Run;
  busy: boolean;
}

/** プロンプトの版の表。新しい版を上に出す。理由・変えた点・本文は、名前から開く詳細の画面に出す */
export function PromptTable({ prompts, current, run, busy }: Props) {
  return (
    <DataTable headers={["版", "名前", "元の版", "文字数", "取り込み", "状態", "操作"]}>
      {newestFirst(prompts).map((prompt) => (
        <tr key={promptKey(prompt)}>
          <td>{versionLabel(prompt)}</td>
          <td className="name">
            <Link href={promptPath(prompt)}>{prompt.name}</Link>
            {prompt.id === null && "（標準）"}
          </td>
          <td>{parentVersion(prompts, prompt)}</td>
          <td>{prompt.chars.toLocaleString("ja-JP")}</td>
          <td>{prompt.created ? dateTime(prompt.created) : "—"}</td>
          <td>{stateOf(prompt, current)}</td>
          <td>
            <span className="actions">
              <PromptActions prompt={prompt} current={current} run={run} busy={busy} />
            </span>
          </td>
        </tr>
      ))}
    </DataTable>
  );
}
