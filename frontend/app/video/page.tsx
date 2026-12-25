"use client";

import Link from "next/link";
import { Suspense, useCallback, useEffect, useState } from "react";

import { VideoSection } from "@/components/day/VideoSection";
import { ErrorMessage } from "@/components/ErrorMessage";
import { VoicevoxPanel } from "@/components/video/VoicevoxPanel";
import { api, messageOf } from "@/lib/api";
import { japaneseDate } from "@/lib/format";
import { useAction, usePolling, useQuery } from "@/lib/hooks";
import type {
  AiStatus,
  DayPlan,
  DayPlanSummary,
  ModelListing,
  VideoRecord,
  VoicevoxStatus,
  YoutubeStatus,
} from "@/lib/types";
import { planIdOf } from "@/lib/url";

/** 動画を作って YouTube に上げるまでを、1つの画面で順に行う */
export default function VideoPage() {
  return (
    <Suspense>
      <VideoSteps />
    </Suspense>
  );
}

function VideoSteps() {
  const { query, change } = useQuery();
  const chosen = planIdOf(query.get("plan")); // 選んだ予想はURLに残す
  const [plans, setPlans] = useState<DayPlanSummary[]>([]);
  const [plan, setPlan] = useState<DayPlan | null>(null);
  const [videos, setVideos] = useState<VideoRecord[]>([]);
  const [voice, setVoice] = useState<VoicevoxStatus | null>(null);
  const [youtube, setYoutube] = useState<YoutubeStatus | null>(null);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [models, setModels] = useState<ModelListing | null>(null);
  const [loadError, setLoadError] = useState("");

  const locked = plans.filter((p) => p.locked);
  const planId = chosen ?? locked[0]?.id ?? null;

  const load = useCallback(async () => {
    try {
      const [nextPlans, nextVoice, nextYoutube, health] = await Promise.all([
        api<DayPlanSummary[]>("/plans"),
        api<VoicevoxStatus>("/voicevox"),
        api<YoutubeStatus>("/youtube"),
        api<{ ai: AiStatus }>("/health"),
      ]);
      setPlans(nextPlans);
      setAi(health.ai);
      setVoice(nextVoice);
      setYoutube(nextYoutube);
      const id = chosen ?? nextPlans.find((p) => p.locked)?.id ?? null;
      if (id !== null) {
        const [nextPlan, nextVideos] = await Promise.all([
          api<DayPlan>(`/plans/${id}`),
          api<VideoRecord[]>(`/plans/${id}/videos`),
        ]);
        setPlan(nextPlan);
        setVideos(nextVideos);
      }
      setLoadError("");
    } catch (e) {
      setLoadError(messageOf(e));
    }
  }, [chosen]);
  usePolling(load, 4000);
  useEffect(() => {
    api<ModelListing>("/ai/models")
      .then(setModels)
      .catch((e) => setLoadError(messageOf(e)));
  }, []);
  const { run, busy, error } = useAction(load);

  const youtubeReady = youtube?.connected && youtube.matches;
  return (
    <>
      <h1>解説動画を作って YouTube に上げる</h1>
      <p className="sub">上から順に進めます。どの手順も、押したときだけ動きます。</p>
      <p>
        <Link href="/video/settings">動画の設定（読み方・声とBGM・素材・レイアウト）</Link>
      </p>
      <ErrorMessage message={error || loadError} />

      <section>
        <h2>1. 声を準備する</h2>
        {voice && <VoicevoxPanel status={voice} run={run} busy={busy} />}
      </section>

      <section>
        <h2>2. YouTube とのつながりを確かめる</h2>
        {youtube && (
          <p className={youtubeReady ? "" : "err"}>
            {youtubeReady
              ? `つながっています：${youtube.channel?.title}`
              : youtube.connected
                ? "つないだチャンネルが、設定のチャンネルと違います。"
                : "まだつないでいません。"}{" "}
            <Link href="/youtube">{youtubeReady ? "決まりを変える" : "YouTube の画面でつなぐ"}</Link>
          </p>
        )}
        <p className="sub">動画を作るだけなら、つながっていなくてもかまいません。</p>
      </section>

      <section>
        <h2>3. 予想を選ぶ</h2>
        {locked.length === 0 ? (
          <p>
            買い目を確定した予想がありません。<Link href="/day">1日の予想</Link>
            で予想し、買い目を確定してください。
          </p>
        ) : (
          <label>
            確定した予想
            <select
              value={planId ?? ""}
              onChange={(e) => change("push", { plan: e.target.value })}
              aria-label="予想"
            >
              {locked.map((p) => (
                <option key={p.id} value={p.id}>
                  {japaneseDate(p.date)}（{p.config.style}・{p.config.types.join("・")}）
                </option>
              ))}
            </select>
          </label>
        )}
      </section>

      {plan && plan.id === planId && (
        <>
          <h2>4. 動画を作り、YouTube に上げる</h2>
          <p className="sub">
            「動画を作る」を押すと、AIが台本を書き、ずんだもんと四国めたんが掛け合いで読み上げます（数分）。完成したら、一覧の題名を押して詳細の画面を開き、公開範囲などを確かめてから「YouTube
            に上げる」を押します。
          </p>
          <VideoSection
            key={plan.id}
            plan={plan}
            videos={videos}
            ai={ai}
            models={models}
            disabled={busy}
            run={run}
          />
        </>
      )}

      <section>
        <h2>5. 終わったら</h2>
        <ul>
          <li>非公開で上げたときは、YouTube Studio で中身を確かめてから、公開に切り替えます。</li>
          <li>VOICEVOX を止めます（1. の「止める」）。</li>
        </ul>
      </section>
    </>
  );
}
