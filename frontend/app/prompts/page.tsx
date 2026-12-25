"use client";

import { useCallback, useEffect, useState } from "react";

import { ErrorMessage } from "@/components/ErrorMessage";
import { FilePromptImport } from "@/components/prompts/FilePromptImport";
import { PickPromptList } from "@/components/prompts/PickPromptList";
import { PromptEditSection } from "@/components/prompts/PromptEditSection";
import { PromptImport } from "@/components/prompts/PromptImport";
import { PromptList } from "@/components/prompts/PromptList";
import { VideoPromptList } from "@/components/prompts/VideoPromptList";
import { Tabs } from "@/components/Tabs";
import { api, messageOf } from "@/lib/api";
import { useAction, usePolling, useStoredValue } from "@/lib/hooks";
import { loadPromptLists, PROMPT_KIND_NAMES, type PromptLists } from "@/lib/prompts";
import { PROMPT_TAB_KEY, restorePromptTab } from "@/lib/saved";
import type { AiStatus, Job, ModelListing, PromptKind } from "@/lib/types";

/** プロンプトの画面。種類ごとのタブに、版の一覧を出す。中身は /prompts/{id} で見る */
export default function PromptsPage() {
  const [lists, setLists] = useState<PromptLists | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [models, setModels] = useState<ModelListing | null>(null);
  const [tab, setTab] = useStoredValue<PromptKind>(PROMPT_TAB_KEY, restorePromptTab, "予想");
  const [loadError, setLoadError] = useState("");

  const load = useCallback(async () => {
    try {
      const [nextLists, nextJobs, health] = await Promise.all([
        loadPromptLists(),
        api<Job[]>("/jobs"),
        api<{ ai: AiStatus }>("/health"),
      ]);
      setLists(nextLists);
      setJobs(nextJobs);
      setAi(health.ai);
      setLoadError("");
    } catch (e) {
      setLoadError(messageOf(e));
    }
  }, []);
  usePolling(load, 4000);
  useEffect(() => {
    api<ModelListing>("/ai/models")
      .then(setModels)
      .catch((e) => setLoadError(messageOf(e)));
  }, []);
  const { run, busy, error, setError } = useAction(load);

  // 指示を書いて直す欄。どのタブでも、今使っている版を直す
  const editor = (kind: PromptKind) => (
    <PromptEditSection
      kind={kind}
      baseId={null}
      baseLabel={kind === "レース選び" ? "今の版（本命）" : "今使っている版"}
      talk={lists?.talks[kind] ?? null}
      ai={ai}
      models={models}
      run={run}
      busy={busy}
    />
  );

  return (
    <>
      <h1>プロンプト</h1>
      <ErrorMessage message={error || loadError} />
      <Tabs
        label="プロンプトの種類"
        selected={tab}
        onSelect={setTab}
        items={[
          {
            key: "予想",
            text: PROMPT_KIND_NAMES.予想,
            body: lists && (
              <>
                <PromptList prompts={lists.scoring} run={run} busy={busy} />
                {editor("予想")}
                <PromptImport
                  ai={ai}
                  job={jobs.find((job) => job.kind === "merge") ?? null}
                  baseId={lists.scoring.find((prompt) => prompt.active)?.id ?? null}
                  run={run}
                  busy={busy}
                  onError={setError}
                />
              </>
            ),
          },
          {
            key: "レース選び",
            text: PROMPT_KIND_NAMES.レース選び,
            body: lists && (
              <>
                <PickPromptList prompts={lists.picking} current={lists.current} run={run} busy={busy} />
                {editor("レース選び")}
                <FilePromptImport
                  kind="レース選び"
                  baseId={lists.current?.id ?? null}
                  run={run}
                  busy={busy}
                  onError={setError}
                />
              </>
            ),
          },
          {
            key: "動画",
            text: PROMPT_KIND_NAMES.動画,
            body: lists && (
              <>
                <VideoPromptList prompts={lists.video} run={run} busy={busy} />
                {editor("動画")}
                <FilePromptImport
                  kind="動画"
                  baseId={lists.video.find((prompt) => prompt.active)?.id ?? null}
                  run={run}
                  busy={busy}
                  onError={setError}
                />
              </>
            ),
          },
        ]}
      />
    </>
  );
}
