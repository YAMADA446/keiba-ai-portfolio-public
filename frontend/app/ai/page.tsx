"use client";

import { useCallback, useState } from "react";

import { AccountSection } from "@/components/ai/AccountSection";
import { AiNotice } from "@/components/ai/AiNotice";
import { ErrorMessage } from "@/components/ErrorMessage";
import { api, messageOf } from "@/lib/api";
import { useAction, usePolling } from "@/lib/hooks";
import type { AiStatus, Job } from "@/lib/types";

/** AIごとの状態とログイン */
export default function AiPage() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [loadError, setLoadError] = useState("");

  const load = useCallback(async () => {
    try {
      const [nextJobs, health] = await Promise.all([
        api<Job[]>("/jobs"), // ログインの進み具合に使う
        api<{ ai: AiStatus }>("/health"),
      ]);
      setJobs(nextJobs);
      setAi(health.ai);
      setLoadError("");
    } catch (e) {
      setLoadError(messageOf(e));
    }
  }, []);
  usePolling(load, 4000);
  const { run, error } = useAction(load);

  return (
    <>
      <h1>AIアカウント</h1>
      <ErrorMessage message={error || loadError} />
      {ai?.alive ? (
        <AccountSection ai={ai} loginJob={jobs.find((job) => job.kind === "login")} run={run} />
      ) : (
        <AiNotice ai={ai} />
      )}
    </>
  );
}
