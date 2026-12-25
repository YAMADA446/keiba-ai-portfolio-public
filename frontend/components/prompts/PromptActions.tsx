"use client";

import { api } from "@/lib/api";
import type { Run } from "@/lib/hooks";
import { pickRoleOf, versionLabel } from "@/lib/prompts";
import type { PickPromptInfo, PickRole, PromptInfo } from "@/lib/types";

interface Props {
  prompt: PromptInfo;
  current: PickPromptInfo | null;
  run: Run;
  busy: boolean;
}

/** 版を使う・外すボタン。予想と動画は「これを使う」、レース選びは本命と挑戦を選ぶ。マイナーバージョンは昇格もできる */
export function PromptActions({ prompt, current, run, busy }: Props) {
  const button = (label: string, path: string, body: object) => (
    <button className="s" disabled={busy} onClick={() => run(() => api(path, "PUT", body))}>
      {label}
    </button>
  );
  const promote = () => {
    const label = versionLabel(prompt);
    const use = prompt.kind === "レース選び" ? "本命" : "使う版";
    if (
      !confirm(
        `${label} と同じ中身で、次のメインバージョンを作り、${use}にします。${label} も残ります。よろしいですか？`,
      )
    )
      return;
    run(() => api(`/prompts/${prompt.id}/promote`, "POST"));
  };
  const promoteButton = prompt.promotable && (
    <button className="s" disabled={busy} onClick={promote}>
      メインバージョンに昇格
    </button>
  );
  if (prompt.kind !== "レース選び")
    return (
      <>
        {!prompt.active && button("これを使う", "/prompts/active", { kind: prompt.kind, id: prompt.id })}
        {promoteButton}
      </>
    );

  const choose = (label: string, role: PickRole, id: number | null) =>
    button(label, "/picks/prompt", { role, id });
  const role = pickRoleOf(prompt, current);
  return (
    <>
      {prompt.challenger
        ? choose("挑戦から外す", "挑戦", null)
        : role === null && choose("挑戦にする", "挑戦", prompt.id)}
      {prompt.active
        ? choose("本命から外す（ファイルの版に戻す）", "本命", null)
        : role !== "本命" && choose("本命にする", "本命", prompt.id)}
      {promoteButton}
    </>
  );
}
