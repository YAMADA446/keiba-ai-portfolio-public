"use client";

import { api } from "@/lib/api";
import { PROVIDER_NAMES } from "@/lib/format";
import type { Run } from "@/lib/hooks";
import type { AiStatus, Job, ModelListing, ProviderId, RaceDetail } from "@/lib/types";

import { chosenModel, ModelNote, ModelSelect } from "../ModelSelect";
import { PayButton } from "../PayButton";

const GOINGS = ["良", "稍重", "重", "不良"];

interface Props {
  detail: RaceDetail;
  ai: AiStatus | null;
  job: Job | null;
  provider: ProviderId;
  onProvider: (provider: ProviderId) => void;
  models: ModelListing | null;
  model: string | null;
  onModel: (model: string) => void;
  run: Run;
  reload: () => void;
  onError: (message: string) => void;
}

export function PredictSection(props: Props) {
  const { detail, ai, job, provider, onProvider, models, model, onModel, run, reload, onError } = props;
  const { id, race, predictions } = detail;
  const statusOf = (key: ProviderId) => ai?.providers.find((x) => x.id === key);
  const problem = statusOf(provider)?.problem ?? "確認中";
  const active = job?.status === "待ち" || job?.status === "処理中";
  const stopped = job?.status === "失敗" || job?.status === "枠切れ";
  const using = chosenModel(models, provider, model);
  const query = `provider=${provider}${using ? `&model=${encodeURIComponent(using)}` : ""}`;
  const choices = (Object.keys(PROVIDER_NAMES) as ProviderId[]).filter(
    (key) => predictions[key] || !statusOf(key)?.paused,
  );
  return (
    <section>
      <h2>{predictions[provider] ? "もう一度予想する" : "予想する"}</h2>
      <div className="row">
        <label>
          馬場（{race.going_assumed ? "想定" : "発表"}）
          <select
            value={race.going}
            onChange={(e) => run(() => api(`/races/${id}/going`, "PUT", { going: e.target.value }))}
          >
            {GOINGS.map((going) => (
              <option key={going}>{going}</option>
            ))}
          </select>
        </label>
        <label>
          AI
          <select value={provider} onChange={(e) => onProvider(e.target.value as ProviderId)}>
            {choices.map((key) => (
              <option key={key} value={key}>
                {PROVIDER_NAMES[key]}
                {predictions[key] ? "（予想済み）" : ""}
              </option>
            ))}
          </select>
        </label>
        <ModelSelect listing={models} provider={provider} value={model} onChange={onModel} />
        <button
          disabled={active || !!problem}
          onClick={() => run(() => api(`/races/${id}/predict?${query}`, "POST"))}
        >
          {predictions[provider] ? "もう一度予想する" : "予想する"}
        </button>
      </div>
      <ModelNote listing={models} provider={provider} value={model} />
      {predictions[provider] && (
        <p className="sub">表示中の予想のモデル：{predictions[provider].model || "不明"}</p>
      )}
      {problem && (
        <p className="err">
          {PROVIDER_NAMES[provider]}：{problem}
        </p>
      )}
      {job && active && (
        <p className="sub">
          {job.status}：{job.kind === "explain" ? "説明文を作成中" : job.progress}
        </p>
      )}
      {job && stopped && (
        <div className="row">
          <span className="err">
            {job.status}：{job.error}
          </span>
          {job.status === "枠切れ" && <PayButton job={job} ai={ai} onDone={reload} onError={onError} />}
        </div>
      )}
      <p className="sub">この段階では、人気とオッズをAIに渡しません。</p>
    </section>
  );
}
