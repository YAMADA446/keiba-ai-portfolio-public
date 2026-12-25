"use client";

import { tokenUsage } from "@/lib/format";
import type { ModelListing, ProviderId } from "@/lib/types";

/** 空・null のときは、おすすめのモデル。ChatGPT は選べないので null */
export function chosenModel(listing: ModelListing | null, provider: ProviderId, model?: string | null) {
  const models = listing?.[provider];
  if (!models) return null;
  return models.models.some((m) => m.id === model) ? (model as string) : models.recommended;
}

interface Props {
  listing: ModelListing | null;
  provider: ProviderId;
  value?: string | null;
  onChange: (model: string) => void;
}

/** 予想に使うモデルを選ぶ */
export function ModelSelect({ listing, provider, value, onChange }: Props) {
  const models = listing?.[provider];
  if (!models) return null;
  return (
    <label>
      モデル
      <select value={chosenModel(listing, provider, value) ?? ""} onChange={(e) => onChange(e.target.value)}>
        {models.models.map((m) => (
          <option key={m.id} value={m.id}>
            {m.name}
            {m.recommended ? "（おすすめ）" : ""}
          </option>
        ))}
      </select>
    </label>
  );
}

/** 選んだモデルの説明と、トークンの実績 */
export function ModelNote({ listing, provider, value }: Omit<Props, "onChange">) {
  const current = chosenModel(listing, provider, value);
  const info = listing?.[provider]?.models.find((m) => m.id === current);
  if (!info) return null;
  return (
    <p className="sub">
      {info.name}：{info.recommended ? "おすすめ。" : ""}
      {info.note}
      <br />
      {tokenUsage(info.usage)}
    </p>
  );
}
