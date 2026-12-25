"use client";

import { Suspense, useCallback, useState } from "react";

import { AiNotice } from "@/components/ai/AiNotice";
import { ErrorMessage } from "@/components/ErrorMessage";
import { CollectSection } from "@/components/home/CollectSection";
import { ImportSection } from "@/components/home/ImportSection";
import { ProgressSection } from "@/components/home/ProgressSection";
import { RaceTable } from "@/components/home/RaceTable";
import { api, messageOf } from "@/lib/api";
import { useAction, usePolling } from "@/lib/hooks";
import type { AiStatus, DayProgress, RaceSummary } from "@/lib/types";

export default function HomePage() {
  const [races, setRaces] = useState<RaceSummary[]>([]);
  const [day, setDay] = useState<DayProgress | null>(null);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [loadError, setLoadError] = useState("");

  const load = useCallback(async () => {
    try {
      const [nextRaces, nextDay, health] = await Promise.all([
        api<RaceSummary[]>("/races"),
        api<DayProgress | null>("/days/progress"),
        api<{ ai: AiStatus }>("/health"),
      ]);
      setRaces(nextRaces);
      setDay(nextDay);
      setAi(health.ai);
      setLoadError("");
    } catch (e) {
      setLoadError(messageOf(e));
    }
  }, []);
  usePolling(load, 4000);
  const { run, busy, error } = useAction(load);

  return (
    <>
      <h1>レース一覧</h1>
      <AiNotice ai={ai} />
      <ErrorMessage message={error || loadError} />
      {day && <ProgressSection day={day} run={run} busy={busy} />}
      <Suspense>
        <RaceTable races={races} />
      </Suspense>
      <CollectSection run={run} busy={busy} />
      <ImportSection run={run} busy={busy} />
    </>
  );
}
