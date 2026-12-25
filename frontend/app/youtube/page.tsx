"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useState } from "react";

import { ErrorMessage } from "@/components/ErrorMessage";
import { privacyNote } from "@/components/youtube/privacy";
import { YoutubeConnection } from "@/components/youtube/YoutubeConnection";
import { YoutubeSettingsForm } from "@/components/youtube/YoutubeSettingsForm";
import { api, messageOf } from "@/lib/api";
import { useAction, usePolling } from "@/lib/hooks";
import type { YoutubeStatus } from "@/lib/types";

export default function YoutubePage() {
  return (
    <Suspense>
      <YoutubeBody />
    </Suspense>
  );
}

function YoutubeBody() {
  // Google から戻ってきたときの結果（?connected=1 または ?error=…）
  const query = useSearchParams();
  const [status, setStatus] = useState<YoutubeStatus | null>(null);
  const [loadError, setLoadError] = useState("");

  const load = useCallback(async () => {
    try {
      setStatus(await api<YoutubeStatus>("/youtube"));
      setLoadError("");
    } catch (e) {
      setLoadError(messageOf(e));
    }
  }, []);
  usePolling(load, 10000);
  const { run, busy, error } = useAction(load);

  return (
    <>
      <h1>YouTube</h1>
      <p className="sub">
        作った解説動画を、あなたが押したときだけ YouTube に上げます。料金はかかりません（YouTube Data API
        の無料の枠を使います）。
      </p>
      {status && <p className="sub">{privacyNote(status.settings.privacy)}</p>}
      {query.get("connected") && <p role="status">YouTube とつなぎました。</p>}
      <ErrorMessage message={error || loadError || (query.get("error") ?? "")} />
      {status && (
        <>
          <YoutubeConnection status={status} run={run} busy={busy} />
          <YoutubeSettingsForm key={JSON.stringify(status.settings)} status={status} run={run} busy={busy} />
        </>
      )}
    </>
  );
}
