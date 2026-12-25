"use client";

import Link from "next/link";
import { useState } from "react";

import { api } from "@/lib/api";
import { PROVIDER_NAMES, japaneseDate } from "@/lib/format";
import { type Run, useStoredValue } from "@/lib/hooks";
import { PROMPT_TAB_KEY, restorePromptTab } from "@/lib/saved";
import type { AiStatus, ModelListing, PromptKind, ProviderId, RevisionTarget, Revisions } from "@/lib/types";

import { chosenModel, ModelSelect } from "../ModelSelect";

const TARGETS: { id: RevisionTarget; name: string }[] = [
  { id: "レース選び", name: "荒れるレースの選び方" },
  { id: "予想", name: "予想のプロンプト" },
];

interface Props {
  /** 空なら全期間 */
  date: string;
  revisions: Revisions | null;
  ai: AiStatus | null;
  models: ModelListing | null;
  run: Run;
  busy: boolean;
}

/** 答え合わせをAIに読ませ、プロンプトの直した版を下書きとして作る（ADR 0016） */
export function ReviseSection({ date, revisions, ai, models, run, busy }: Props) {
  const [provider, setProvider] = useState<ProviderId>("claude");
  const [model, setModel] = useState("");
  // 下書きへのリンクを押したら、その種類のタブを開いておく
  const [, setPromptTab] = useStoredValue<PromptKind>(PROMPT_TAB_KEY, restorePromptTab, "予想");
  const problem = ai ? (ai.providers.find((x) => x.id === provider)?.problem ?? "") : "確認中";
  const scope = date ? japaneseDate(date) : "全期間";

  const revise = (target: RevisionTarget, name: string) => {
    const message = [
      `${scope}の答え合わせを${PROVIDER_NAMES[provider]}に渡し、${name}を直した版を作ります。`,
      "月額プランの枠を使います（追加料金にはしません）。できた版は下書きとして残り、使うかどうかは後で選べます。よろしいですか？",
    ].join("\n\n");
    if (!confirm(message)) return;
    run(() =>
      api("/revisions", "POST", {
        target,
        date: date || null,
        provider,
        model: chosenModel(models, provider, model),
      }),
    );
  };

  return (
    <section>
      <h2>答え合わせから、プロンプトをAIで直す</h2>
      <p className="sub">
        対象：<b>{scope}</b>
        （上の日付で変えられます）。1日分だけでは偶然に振り回されやすいので、全期間をすすめます。AIは直す箇所を最大5つ挙げ、根拠が足りなければ「直さない」と答えます。
      </p>
      <div className="row">
        <label>
          AI
          <select
            value={provider}
            onChange={(e) => {
              setProvider(e.target.value as ProviderId);
              setModel("");
            }}
          >
            {ai?.providers
              .filter((x) => !x.paused)
              .map((x) => (
                <option key={x.id} value={x.id}>
                  {PROVIDER_NAMES[x.id]}
                  {x.problem ? "（使えません）" : ""}
                </option>
              ))}
          </select>
        </label>
        <ModelSelect listing={models} provider={provider} value={model} onChange={setModel} />
      </div>
      {ai && problem && (
        <p className="err">
          {PROVIDER_NAMES[provider]}：{problem}
        </p>
      )}
      {TARGETS.map(({ id, name }) => {
        const last = revisions?.[id];
        const moving = last?.status === "待ち" || last?.status === "処理中";
        const stopped = last?.status === "失敗" || last?.status === "枠切れ";
        return (
          <div key={id}>
            <div className="row">
              <button disabled={busy || !revisions || moving || !!problem} onClick={() => revise(id, name)}>
                {name}を直す
              </button>
            </div>
            {last && (
              <div className={stopped ? "err" : "sub"} role="status">
                前回（{last.date ? japaneseDate(last.date) : "全期間"}）：{last.status}
                {last.error && `：${last.error}`}
                {last.status === "完了" &&
                  (last.draft_version === null ? (
                    "。直す所はありませんでした"
                  ) : (
                    <>
                      。v{last.draft_version} の下書きができました →{" "}
                      <Link href="/prompts" onClick={() => setPromptTab(id)}>
                        プロンプトの画面で中身を見て、使うか選ぶ
                      </Link>
                    </>
                  ))}
                {last.summary && <p>{last.summary}</p>}
                {last.held.length > 0 && (
                  <details>
                    <summary>根拠が足りず、見送ったこと（{last.held.length}）</summary>
                    <ul>
                      {last.held.map((text) => (
                        <li key={text}>{text}</li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            )}
          </div>
        );
      })}
      <p className="sub">
        レースの画面に書いた反省もAIに渡します（実際に買った金額は渡しません）。予想のプロンプトを直すときは、AIに人気・オッズ・配当を渡しません。買い目の組み立てや斤量・騎手の点はプログラムが計算するので、プロンプトでは直りません。
      </p>
    </section>
  );
}
