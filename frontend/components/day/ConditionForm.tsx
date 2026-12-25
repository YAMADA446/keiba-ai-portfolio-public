"use client";

import { PROVIDER_NAMES } from "@/lib/format";
import type { AiStatus, DayForm, ModelListing, Options, ProviderId } from "@/lib/types";

import { ModelNote, ModelSelect } from "../ModelSelect";
import { YenInput } from "../YenInput";

/** いちばん小さい予算。1点が100円なので、これより少ないと何も買えない */
export const MIN_BUDGET = 100;

function describe([low, high]: [number, number]) {
  return high >= 18 ? `${low}番人気以下から穴馬を選ぶ` : `${low}〜${high}番人気から穴馬を選ぶ`;
}

interface Props {
  form: DayForm;
  options: Options | null;
  ai: AiStatus | null;
  models: ModelListing | null;
  onChange: (form: DayForm) => void;
}

export function ConditionForm({ form, options, ai, models, onChange }: Props) {
  const set = <K extends keyof DayForm>(key: K, value: DayForm[K]) => onChange({ ...form, [key]: value });
  const toggleType = (type: string) =>
    set("types", form.types.includes(type) ? form.types.filter((x) => x !== type) : [...form.types, type]);
  return (
    <>
      <div className="row">
        <label>
          日付
          <input type="date" value={form.date} onChange={(e) => set("date", e.target.value)} />
        </label>
        <YenInput
          label="予算（円）"
          min={MIN_BUDGET}
          max={1_000_000}
          value={form.budget}
          onChange={(v) => set("budget", v)}
        />
        <YenInput label="購入済み（円）" min={0} value={form.spent} onChange={(v) => set("spent", v)} />
        <label>
          AI
          <select
            value={form.provider}
            // AIを変えたら、モデルはそのAIのおすすめに戻す
            onChange={(e) => onChange({ ...form, provider: e.target.value as ProviderId, model: "" })}
          >
            {ai?.providers
              .filter((provider) => !provider.paused)
              .map((provider) => (
                <option key={provider.id} value={provider.id}>
                  {PROVIDER_NAMES[provider.id]}
                  {provider.problem ? "（使えません）" : ""}
                </option>
              ))}
          </select>
        </label>
        <ModelSelect
          listing={models}
          provider={form.provider}
          value={form.model}
          onChange={(m) => set("model", m)}
        />
      </div>
      <ModelNote listing={models} provider={form.provider} value={form.model} />
      <fieldset>
        {/* 1日の予想は大穴狙いだけ。手堅く・小穴狙い・中穴狙いは、選択肢から外した */}
        <legend>方針</legend>
        <div className="row">
          {options?.styles.map((style) => (
            <label key={style.name} className="ck">
              <input
                type="radio"
                name="style"
                checked={form.style === style.name}
                onChange={() => set("style", style.name)}
              />
              <span>
                <b>{style.name}</b>
                <br />
                3連単：予想配当が15万円以上の組だけを、1レース16点まで買う
                <br />
                WIN5：{describe(style.band)}
              </span>
            </label>
          ))}
        </div>
        <p className="sub">
          3連単は、10万円以上になる見込みの高いレースから、予算の分だけ買います。見込みと予想配当は、単勝オッズからの計算です。オッズの発表前は買い目を作りません。高い配当を狙うので、当たることはまれです。
        </p>
      </fieldset>
      <fieldset>
        {/* 券種は3連単とWIN5だけ。ほかの券種は、選択肢から外した */}
        <legend>券種（いくつでも）</legend>
        <div className="row">
          {options?.types.map((type) => (
            <label key={type} className="ck">
              <input type="checkbox" checked={form.types.includes(type)} onChange={() => toggleType(type)} />
              {type}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="row">
        <label className="ck">
          <input type="checkbox" checked={form.rescore} onChange={(e) => set("rescore", e.target.checked)} />
          今のプロンプトで採点していないレースを、採点し直す（前の採点は残す。AIの枠を使う）
        </label>
      </div>
    </>
  );
}
