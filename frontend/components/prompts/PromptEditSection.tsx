"use client";

import Link from "next/link";
import { useState } from "react";

import { api } from "@/lib/api";
import { PROVIDER_NAMES } from "@/lib/format";
import type { Run } from "@/lib/hooks";
import { talkStep } from "@/lib/prompts";
import type { AiStatus, ModelListing, PromptKind, PromptTalk, ProviderId } from "@/lib/types";

import { chosenModel, ModelSelect } from "../ModelSelect";
import { PromptTalkView } from "./PromptTalkView";

/** 1回に書ける長さ（API と同じ） */
const MAX_TEXT = 2000;

interface Props {
  kind: PromptKind;
  /** 直す版。null なら今使っている版 */
  baseId: number | null;
  /** 画面に出す、直す版の名前 */
  baseLabel: string;
  talk: PromptTalk | null;
  ai: AiStatus | null;
  models: ModelListing | null;
  run: Run;
  busy: boolean;
}

/** 指示を書いてプロンプトを直す。AIに疑問があれば質問が出るので、答えて続ける（ADR 0019） */
export function PromptEditSection({ kind, baseId, baseLabel, talk, ai, models, run, busy }: Props) {
  const [text, setText] = useState("");
  const [provider, setProvider] = useState<ProviderId>("claude");
  const [model, setModel] = useState("");
  // 質問に答えずに、新しい指示を書くと決めたやり取り
  const [dropped, setDropped] = useState<number | null>(null);

  const step = talkStep(talk);
  const answering = step === "asking" && talk !== null && talk.id !== dropped;
  // 答えるときは、質問したAIで続ける
  const using = answering ? talk.provider : provider;
  const problem = ai ? (ai.providers.find((x) => x.id === using)?.problem ?? "") : "確認中";

  const send = () =>
    run(async () => {
      if (answering) await api(`/prompt-edits/${talk.id}/reply`, "POST", { text });
      else
        await api("/prompt-edits", "POST", {
          target: kind,
          prompt_id: baseId,
          text,
          provider,
          model: chosenModel(models, provider, model),
        });
      setText("");
    });

  return (
    <section>
      <h2>指示を書いて直す</h2>
      <p className="sub">
        直したいことを書くと、AIが {baseLabel} に反映し、マイナーバージョン（v1.1
        など）を下書きで作ります。指示に迷う所があれば、先に質問します。使うかどうかは、できた版を見て選べます。月額プランの枠を使います（追加料金にはしません）。
      </p>
      {talk && <PromptTalkView talk={talk} run={run} busy={busy} />}
      {step !== "moving" && (
        <>
          <label>
            {answering ? "質問への答え" : "修正の指示"}（{MAX_TEXT.toLocaleString("ja-JP")}文字まで）
            <textarea
              rows={4}
              maxLength={MAX_TEXT}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={
                answering
                  ? "例：1は2文まで。2はおまかせ"
                  : "例：理由の文をもっと短く、やさしい言葉で書くようにして"
              }
            />
          </label>
          {!answering && (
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
          )}
          {ai && problem && (
            <p className="err">
              {PROVIDER_NAMES[using]}：{problem}
            </p>
          )}
          <div className="row">
            <button disabled={busy || !text.trim() || !!problem} onClick={send}>
              {answering ? "答えて続ける" : "この指示で直す"}
            </button>
            {answering && (
              <button className="s" disabled={busy} onClick={() => setDropped(talk.id)}>
                答えずに、新しい指示を書く
              </button>
            )}
          </div>
        </>
      )}
      {kind === "予想" && (
        <p className="sub">
          採点の前に人気・オッズは渡さないので、それを使う指示は反映しません。斤量・騎手などの点と買い目はプログラムが計算するので、ここでは直りません。
        </p>
      )}
      {talk?.draft && (
        <p className="sub">
          さらに直すときは、<Link href={`/prompts/${talk.draft.id}`}>{talk.draft.label}</Link>{" "}
          の画面で指示を書くと、今回直した所も残ります。
        </p>
      )}
    </section>
  );
}
