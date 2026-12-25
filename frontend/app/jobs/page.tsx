"use client";

import { useCallback, useState } from "react";

import { ErrorMessage } from "@/components/ErrorMessage";
import { JobTable } from "@/components/jobs/JobTable";
import { api, messageOf } from "@/lib/api";
import { pageCount } from "@/lib/format";
import { useAction, usePolling, useStoredValue } from "@/lib/hooks";
import { JOB_STATUS_KEY, restoreJobStatus } from "@/lib/saved";
import type { AiStatus, JobPage, JobStatus } from "@/lib/types";

const PAGE_SIZE = 15;

export default function JobsPage() {
  const [data, setData] = useState<JobPage | null>(null);
  // 前回選んだ絞り込みで開く（ほかの画面から戻ってきたときも）
  const [status, setStatus] = useStoredValue<JobStatus | "">(JOB_STATUS_KEY, restoreJobStatus, "");
  const [page, setPage] = useState(1);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [loadError, setLoadError] = useState("");

  const load = useCallback(async () => {
    try {
      const query = new URLSearchParams({ page: String(page), size: String(PAGE_SIZE) });
      if (status) query.set("status", status);
      const [next, health] = await Promise.all([
        api<JobPage>(`/jobs/page?${query}`),
        api<{ ai: AiStatus }>("/health"),
      ]);
      setData(next);
      setAi(health.ai);
      // 処理が進んで件数が減り、いまのページが無くなったら、最後のページへ戻す
      const last = pageCount(next.total, PAGE_SIZE);
      if (page > last) setPage(last);
      setLoadError("");
    } catch (e) {
      setLoadError(messageOf(e));
    }
  }, [page, status]);
  usePolling(load, 4000);
  const { run, error, setError } = useAction(load);

  return (
    <>
      <h1>処理の状況</h1>
      <ErrorMessage message={error || loadError} />
      {!data && !loadError && <p>読み込み中…</p>}
      <JobTable
        data={data}
        status={status}
        onStatus={(next) => {
          setStatus(next);
          setPage(1);
        }}
        onPage={setPage}
        ai={ai}
        run={run}
        reload={() => void load()}
        onError={setError}
      />
    </>
  );
}
