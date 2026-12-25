"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useState } from "react";

import { VideoPostSection } from "@/components/day/VideoPostSection";
import { YoutubeUploadForm } from "@/components/day/YoutubeUploadForm";
import { ErrorMessage } from "@/components/ErrorMessage";
import { VideoInfo } from "@/components/video/VideoInfo";
import { api, messageOf } from "@/lib/api";
import { japaneseDate } from "@/lib/format";
import { useAction, usePolling } from "@/lib/hooks";
import type { VideoDetail, YoutubeStatus, YoutubeUploadInfo } from "@/lib/types";

/** 動画1本の詳細。中身を確かめ、作り直し・ダウンロード・YouTube へのアップ・Xへのポストをする。一覧の題名から開く */
export default function VideoDetailPage() {
  const { id } = useParams<{ id: string }>();
  const [video, setVideo] = useState<VideoDetail | null>(null);
  const [status, setStatus] = useState<YoutubeStatus | null>(null);
  const [info, setInfo] = useState<YoutubeUploadInfo | null>(null);
  const [loadError, setLoadError] = useState("");

  const load = useCallback(async () => {
    try {
      const [nextVideo, nextStatus, nextInfo] = await Promise.all([
        api<VideoDetail>(`/videos/${id}`),
        api<YoutubeStatus>("/youtube"),
        api<YoutubeUploadInfo>(`/videos/${id}/youtube`),
      ]);
      setVideo(nextVideo);
      setStatus(nextStatus);
      setInfo(nextInfo);
      setLoadError("");
    } catch (e) {
      setLoadError(messageOf(e));
    }
  }, [id]);
  usePolling(load, 5000);
  const { run, busy, error } = useAction(load);

  return (
    <>
      <p>
        <Link href={video ? `/video?plan=${video.plan_id}` : "/video"}>← 動画の一覧へ戻る</Link>
      </p>
      <h1>{video?.title || "動画の詳細"}</h1>
      {video && (
        <p className="sub">
          {japaneseDate(video.date)}の{video.kind}の動画
        </p>
      )}
      <ErrorMessage message={error || loadError} />
      {video && <VideoInfo video={video} run={run} busy={busy} />}
      {/* 一度も完成していない動画には、上げる欄を出さない */}
      {video?.file && status && info && (
        <>
          <section>
            <h2>YouTube に上げる</h2>
            {!info.video.file && <p className="err">動画のファイルがありません。作り直してください。</p>}
            {/* 作り直すと説明欄（目次の時刻）が変わるので、そのときは入力欄も作り直す */}
            <YoutubeUploadForm
              key={`${info.video.id}-${info.draft.description}`}
              info={info}
              status={status}
              run={run}
              busy={busy}
            />
          </section>
          <VideoPostSection key={`post-${info.video.id}`} info={info} />
        </>
      )}
    </>
  );
}
