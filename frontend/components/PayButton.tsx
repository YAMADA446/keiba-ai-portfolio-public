"use client";

import { api, messageOf } from "@/lib/api";
import type { AiStatus, Job } from "@/lib/types";

interface Props {
  job: Job;
  ai: AiStatus | null;
  onDone: () => void;
  onError: (message: string) => void;
}

interface Offer {
  estimate_usd: number;
  max_usd: number;
}

/** 追加請求の確認。「キャンセル」なら何も実行しない */
export function PayButton({ job, ai, onDone, onError }: Props) {
  if ((job.payload.provider ?? "claude") !== "claude") return null;
  if (!ai?.paid_key) return <span className="sub">追加請求は使えません（APIキーなし）</span>;

  const pay = async () => {
    try {
      const offer = await api<Offer>(`/ai/${job.id}/offer`);
      const message = [
        "月額プランの枠を使い切りました。",
        "APIキーで追加請求して、この1回だけ続けますか？",
        `目安：約$${offer.estimate_usd.toFixed(2)}\n上限：$${offer.max_usd.toFixed(2)}`,
      ].join("\n\n");
      if (!confirm(message)) return;
      await api(`/ai/${job.id}/pay`, "POST", { confirm: true, max_usd: offer.max_usd });
      onDone();
    } catch (e) {
      onError(messageOf(e));
    }
  };
  return <button onClick={pay}>追加請求で続ける…</button>;
}
