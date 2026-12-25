"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ErrorMessage } from "@/components/ErrorMessage";
import { PromptEditSection } from "@/components/prompts/PromptEditSection";
import { PromptDetail } from "@/components/prompts/PromptDetail";
import { api, messageOf } from "@/lib/api";
import { useAction, usePolling, useStoredValue } from "@/lib/hooks";
import { loadPromptLists, PROMPT_KIND_NAMES, promptKey, type PromptLists, versionLabel } from "@/lib/prompts";
import { PROMPT_TAB_KEY, restorePromptTab } from "@/lib/saved";
import type { AiStatus, ModelListing, PromptKind } from "@/lib/types";

/** プロンプトの版を1つ見る画面。一覧の名前から開く */
export default function PromptPage() {
  const { id } = useParams<{ id: string }>();
  const [lists, setLists] = useState<PromptLists | null>(null);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [models, setModels] = useState<ModelListing | null>(null);
  const [loadError, setLoadError] = useState("");
  const [, setTab] = useStoredValue<PromptKind>(PROMPT_TAB_KEY, restorePromptTab, "予想");

  const load = useCallback(async () => {
    try {
      const [next, health] = await Promise.all([loadPromptLists(), api<{ ai: AiStatus }>("/health")]);
      setLists(next);
      setAi(health.ai);
      setLoadError("");
    } catch (e) {
      setLoadError(messageOf(e));
    }
  }, []);
  usePolling(load, 5000);
  useEffect(() => {
    api<ModelListing>("/ai/models")
      .then(setModels)
      .catch((e) => setLoadError(messageOf(e)));
  }, []);
  const { run, busy, error } = useAction(load);

  const siblings = [lists?.scoring, lists?.picking, lists?.video].find((list) =>
    list?.some((prompt) => promptKey(prompt) === id),
  );
  const prompt = siblings?.find((item) => promptKey(item) === id);
  const kind = restorePromptTab(prompt?.kind ?? null);
  const talk = lists?.talks[kind] ?? null;
  return (
    <>
      <p>
        {/* URLから直接開いたときも、この版の種類のタブへ戻す */}
        <Link href="/prompts" onClick={() => prompt && setTab(kind)}>
          ← プロンプトの一覧へ戻る
        </Link>
      </p>
      <h1>{prompt?.name ?? "プロンプト"}</h1>
      {prompt && <p className="sub">{PROMPT_KIND_NAMES[kind]}</p>}
      <ErrorMessage message={error || loadError} />
      {lists && !prompt && <p className="err">そのプロンプトはありません。</p>}
      {prompt && siblings && (
        <PromptDetail
          key={promptKey(prompt)}
          prompt={prompt}
          siblings={siblings}
          current={lists?.current ?? null}
          run={run}
          busy={busy}
        />
      )}
      {prompt && prompt.id !== null && (
        <PromptEditSection
          key={`edit-${prompt.id}`}
          kind={kind}
          baseId={prompt.id}
          baseLabel={versionLabel(prompt)}
          // ほかの版への指示は、ここには出さない
          talk={talk?.base?.id === prompt.id ? talk : null}
          ai={ai}
          models={models}
          run={run}
          busy={busy}
        />
      )}
    </>
  );
}
