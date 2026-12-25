"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import { numbersIn, parsePopularity } from "@/lib/format";
import type { Run } from "@/lib/hooks";
import type { Prediction } from "@/lib/types";

export function PopularitySection({ prediction, run }: { prediction: Prediction; run: Run }) {
  const [popularity, setPopularity] = useState("");
  // 打つまでは、登録済みの取消（自動で集めたものを含む）を出す
  const [typed, setTyped] = useState<string | null>(null);
  const cancelled = typed ?? prediction.cancelled.join(",");
  const next = numbersIn(cancelled);
  const removed = prediction.cancelled.filter((number) => !next.includes(number));
  const changed = removed.length > 0 || next.some((number) => !prediction.cancelled.includes(number));
  const base = `/predictions/${prediction.id}`;
  const saveCancelled = () => {
    const names = removed.map((number) => `${number}番`).join("、");
    if (removed.length > 0 && !confirm(`${names}の取消を外し、買い目を作り直します。よろしいですか？`))
      return;
    void run(async () => {
      await api(`${base}/cancelled`, "PUT", { cancelled: next });
      setTyped(null);
    });
  };
  return (
    <section>
      <h2>人気と取消を入れる</h2>
      <p className="sub">
        人気順に馬番を並べるか（例：3,1,5）、1行ずつ「馬番 人気」と書きます。点数と印は変わりません。
      </p>
      <textarea aria-label="人気" value={popularity} onChange={(e) => setPopularity(e.target.value)} />
      <div className="row">
        <button
          disabled={!popularity}
          onClick={() =>
            run(() => api(`${base}/popularity`, "PUT", { popularity: parsePopularity(popularity) }))
          }
        >
          人気を反映
        </button>
        <label>
          取消・除外の馬番（発走30分前に確認）
          <input value={cancelled} onChange={(e) => setTyped(e.target.value)} placeholder="例：12" />
        </label>
        <button className="s" disabled={!changed} onClick={saveCancelled}>
          取消を反映
        </button>
      </div>
    </section>
  );
}
