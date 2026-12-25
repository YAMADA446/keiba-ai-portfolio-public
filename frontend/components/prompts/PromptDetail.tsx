"use client";

import { useEffect, useState } from "react";

import { apiText, messageOf } from "@/lib/api";
import { dateTime } from "@/lib/format";
import type { Run } from "@/lib/hooks";
import { parentVersion, promptFile, stateOf, versionLabel } from "@/lib/prompts";
import type { PickPromptInfo, PromptInfo } from "@/lib/types";

import { DataTable } from "../DataTable";
import { ErrorMessage } from "../ErrorMessage";
import { PromptActions } from "./PromptActions";
import { PromptPreview } from "./PromptPreview";

interface Props {
  prompt: PromptInfo;
  /** 同じ種類の版の一覧。元の版の番号を出すために使う */
  siblings: PromptInfo[];
  current: PickPromptInfo | null;
  run: Run;
  busy: boolean;
}

/** プロンプト1版の中身。版の情報、AIが変えた点、本文の順に出す */
export function PromptDetail({ prompt, siblings, current, run, busy }: Props) {
  const file = promptFile(prompt);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState("");
  // 版の本文は後から変わらないので、読むのは1回だけ
  useEffect(() => {
    apiText(file)
      .then(setText)
      .catch((e) => setError(messageOf(e)));
  }, [file]);

  const rows: [string, string][] = [
    ["版", prompt.version === null ? "—（標準のファイル）" : versionLabel(prompt)],
    ["状態", stateOf(prompt, current) || "未使用"],
    ["元の版", parentVersion(siblings, prompt)],
    ["作った理由", prompt.reason || "—"],
    ["取り込み", prompt.created ? dateTime(prompt.created) : "—"],
    ["文字数", prompt.chars.toLocaleString("ja-JP")],
    ["識別", prompt.hash],
  ];
  return (
    <>
      <section>
        <h2>この版について</h2>
        <DataTable>
          {rows.map(([label, value]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              <td className="w">{value}</td>
            </tr>
          ))}
        </DataTable>
        <div className="row">
          <PromptActions prompt={prompt} current={current} run={run} busy={busy} />
          <a href={`/api${file}`} download>
            Markdownで保存
          </a>
        </div>
      </section>
      {prompt.note && (
        <section>
          <h2>AIが変えた点と、省いたもの</h2>
          <div className="pre">{prompt.note}</div>
        </section>
      )}
      <section>
        <h2>本文</h2>
        <ErrorMessage message={error} />
        {text === null ? (
          !error && <p className="sub">読み込んでいます…</p>
        ) : (
          <PromptPreview title={prompt.name} text={text} full />
        )}
      </section>
    </>
  );
}
