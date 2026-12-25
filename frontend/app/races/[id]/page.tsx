"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Choice } from "@/components/Choice";
import { ErrorMessage } from "@/components/ErrorMessage";
import { BetSection, FormulaSection } from "@/components/race/BetSection";
import { ExplainSection } from "@/components/race/ExplainSection";
import { PopularitySection } from "@/components/race/PopularitySection";
import { PostSection } from "@/components/race/PostSection";
import { PredictSection } from "@/components/race/PredictSection";
import { RaceLinks } from "@/components/race/RaceLinks";
import { ResultSection } from "@/components/race/ResultSection";
import { ScoreTable } from "@/components/race/ScoreTable";
import { Section } from "@/components/Section";
import { api, messageOf } from "@/lib/api";
import { japaneseDate, PROVIDER_NAMES } from "@/lib/format";
import { useAction, usePolling } from "@/lib/hooks";
import type { AiStatus, Job, ModelListing, ProviderId, RaceDetail } from "@/lib/types";

function latestJob(jobs: Job[], detail: RaceDetail) {
  const predictionIds = Object.values(detail.predictions).map((prediction) => prediction.id);
  return (
    jobs.find(
      ({ kind, payload }) =>
        (kind === "predict" && payload.race_id === detail.id) ||
        (payload.prediction_id != null && predictionIds.includes(payload.prediction_id)),
    ) ?? null
  );
}

export default function RacePage() {
  const { id } = useParams<{ id: string }>();
  const [detail, setDetail] = useState<RaceDetail | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [ai, setAi] = useState<AiStatus | null>(null);
  const [chosen, setChosen] = useState<ProviderId | null>(null);
  const [models, setModels] = useState<ModelListing | null>(null);
  const [model, setModel] = useState<string | null>(null);
  const [loadError, setLoadError] = useState("");

  const load = useCallback(async () => {
    try {
      const [nextDetail, jobs, health] = await Promise.all([
        api<RaceDetail>(`/races/${id}`),
        api<Job[]>("/jobs"),
        api<{ ai: AiStatus }>("/health"),
      ]);
      setDetail(nextDetail);
      setJob(latestJob(jobs, nextDetail));
      setAi(health.ai);
      setLoadError("");
    } catch (e) {
      setLoadError(messageOf(e));
    }
  }, [id]);
  usePolling(load, 4000);
  useEffect(() => {
    api<ModelListing>("/ai/models")
      .then(setModels)
      .catch((e) => setLoadError(messageOf(e)));
  }, []);
  const { run, error, setError } = useAction(load);

  if (!detail) return loadError ? <ErrorMessage message={loadError} /> : <p>読み込み中…</p>;

  const { race } = detail;
  const provider = chosen ?? detail.prediction?.provider ?? "claude";
  const prediction = detail.predictions[provider];
  const summary = [
    `${race.surface}${race.distance}m ${race.direction}`,
    race.class_name,
    race.weight_rule,
    `${race.start_time}発走`,
    `${race.runners.length}頭`,
  ];
  const predicted = Object.keys(detail.predictions) as ProviderId[];
  const predict = (
    <PredictSection
      detail={detail}
      ai={ai}
      job={job}
      provider={provider}
      onProvider={setChosen}
      models={models}
      model={model}
      onModel={setModel}
      run={run}
      reload={() => void load()}
      onError={setError}
    />
  );
  return (
    <>
      <RaceLinks detail={detail} />
      <h1>
        {japaneseDate(race.date)} {race.venue}
        {race.number}R {race.name}
      </h1>
      <p className="sub">{summary.join("／")}</p>
      <ErrorMessage message={error || loadError} />
      {predicted.length > 1 && (
        <Choice
          label="表示する予想"
          items={predicted.map((key) => ({ key, text: PROVIDER_NAMES[key] }))}
          selected={provider}
          onSelect={(key) => setChosen(key as ProviderId)}
        />
      )}
      {/* 見るものを上に、入力するものを下に置く。予想がまだなら、予想する欄を先に出す */}
      {prediction ? (
        <>
          <BetSection prediction={prediction} result={detail.result} />
          <ScoreTable key={`score-${prediction.id}`} prediction={prediction} runners={race.runners} />
          <ExplainSection key={prediction.id} prediction={prediction} reload={load} onError={setError} />
          {predict}
          <PopularitySection key={`popularity-${prediction.id}`} prediction={prediction} run={run} />
        </>
      ) : (
        predict
      )}
      <ResultSection raceId={detail.id} result={detail.result} run={run} />
      {prediction && (
        <>
          <PostSection key={`post-${prediction.id}`} race={race} prediction={prediction} />
          <FormulaSection plan={prediction.formula_plan} />
        </>
      )}
      <Section title="出馬表" summary="集めたデータの全文" folded>
        <p>
          <a href={`/api/races/${detail.id}.md`} download>
            出馬表をMarkdownで保存
          </a>
        </p>
        <div className="pre">{detail.markdown}</div>
      </Section>
    </>
  );
}
