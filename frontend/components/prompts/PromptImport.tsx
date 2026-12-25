"use client";

import { useState } from "react";

import { api, messageOf } from "@/lib/api";
import { PROVIDER_NAMES } from "@/lib/format";
import type { Run } from "@/lib/hooks";
import type { AiStatus, Job, PromptCheck, ProviderId } from "@/lib/types";

import { PromptPreview } from "./PromptPreview";

interface Picked {
  name: string;
  text: string;
  check: PromptCheck;
}

const MAX_CHARS = 60_000; // 資料の合計（サーバーと同じ）

interface Props {
  ai: AiStatus | null;
  job: Job | null;
  /** 今使っている版。そのまま取り込むときの「元の版」になる */
  baseId: number | null;
  run: Run;
  busy: boolean;
  onError: (message: string) => void;
}

/** 資料を選ぶ。検査に通る1件はそのまま取り込める。ほかは、AIで今のプロンプトにまとめる */
export function PromptImport({ ai, job, baseId, run, busy, onError }: Props) {
  const [picked, setPicked] = useState<Picked[]>([]);
  const [reason, setReason] = useState("");
  const [inputKey, setInputKey] = useState(0);
  const [provider, setProvider] = useState<ProviderId>("claude");

  const pick = async (files: FileList | null) => {
    setPicked([]);
    try {
      const next = await Promise.all(
        Array.from(files ?? []).map(async (file) => {
          const text = await file.text();
          const check = await api<PromptCheck>("/prompts/check", "POST", { name: file.name, text });
          return { name: file.name, text, check };
        }),
      );
      setPicked(next);
    } catch (e) {
      onError(messageOf(e));
    }
  };
  const clear = () => {
    setPicked([]);
    setInputKey((key) => key + 1); // 選んだファイルの表示を消す
  };
  const importAsIs = () => {
    const [only] = picked;
    if (!confirm(`次の予想から「${only.name}」をそのまま使います。よろしいですか？`)) return;
    run(async () => {
      await api("/prompts", "POST", { name: only.name, text: only.text, reason, parent_id: baseId });
      setReason("");
      clear();
    });
  };
  const merge = () => {
    const message = [
      `選んだ${picked.length}件の資料と今のプロンプトを${PROVIDER_NAMES[provider]}に渡し、新しいプロンプトを作ります。`,
      "月額プランの枠を使います。できたものは下書きとして一覧に入り、使うかどうかは後で選べます。よろしいですか？",
    ].join("\n\n");
    if (!confirm(message)) return;
    run(async () => {
      const materials = picked.map(({ name, text }) => ({ name, text }));
      await api("/prompts/merge", "POST", { provider, materials });
      clear();
    });
  };

  const total = picked.reduce((sum, item) => sum + item.text.length, 0);
  const asIs = picked.length === 1 && picked[0].check.problems.length === 0;
  const status = ai?.providers.find((x) => x.id === provider);
  const moving = job?.status === "待ち" || job?.status === "処理中";
  const canMerge = picked.length > 0 && total <= MAX_CHARS && !!status && !status.problem && !moving;

  return (
    <section>
      <h2>予想のプロンプトを取り込む</h2>
      <p className="sub">
        ほかのAIの予想プロンプトや、結果と反省のメモも選べます（いくつでも）。AIが予想に役立つ決まりだけを取り出し、今のプロンプトにまとめます。
      </p>
      <input
        key={inputKey}
        type="file"
        multiple
        aria-label="取り込むファイル"
        accept=".md,.txt"
        onChange={(e) => void pick(e.target.files)}
      />
      {picked.length > 0 && (
        <ul>
          {picked.map(({ name, text, check }) => (
            <li key={name}>
              {name}（{text.length.toLocaleString("ja-JP")}文字）：
              {check.problems.length === 0 ? (
                "✓ そのまま予想に使えます"
              ) : (
                <details>
                  <summary>このままでは使えません（AIでまとめると使えます）</summary>
                  <ul>
                    {check.problems.map((problem) => (
                      <li key={problem}>{problem}</li>
                    ))}
                  </ul>
                </details>
              )}
              <details>
                <summary>中身を見る</summary>
                <PromptPreview title={name} text={text} />
              </details>
            </li>
          ))}
        </ul>
      )}
      {total > MAX_CHARS && (
        <p className="err">資料が長すぎます（合計{MAX_CHARS.toLocaleString("ja-JP")}文字まで）</p>
      )}
      <div className="row">
        <label>
          AI
          <select value={provider} onChange={(e) => setProvider(e.target.value as ProviderId)}>
            {ai?.providers
              .filter((x) => !x.paused)
              .map((x) => (
                <option key={x.id} value={x.id}>
                  {PROVIDER_NAMES[x.id]}
                  {x.problem ? "（使えません）" : ""}
                </option>
              ))}
          </select>
        </label>
        <button disabled={busy || !canMerge} onClick={merge}>
          AIで今のプロンプトにまとめる
        </button>
        <button className="s" disabled={busy || !asIs} onClick={importAsIs}>
          そのまま取り込む
        </button>
      </div>
      {asIs && (
        <label>
          この版を作った理由（そのまま取り込むとき。版と一緒に残ります）
          <input value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} />
        </label>
      )}
      {status?.problem && (
        <p className="err">
          {PROVIDER_NAMES[provider]}：{status.problem}
        </p>
      )}
      {job && (
        <p className={job.status === "失敗" || job.status === "枠切れ" ? "err" : "sub"} role="status">
          前回のまとめ：{job.status}
          {moving && job.progress ? `（${job.progress}）` : ""}
          {job.error ? `：${job.error}` : ""}
          {job.status === "完了" ? "。上の一覧に下書きとして入りました" : ""}
        </p>
      )}
      <p className="sub">
        AIへの決まり：見出しの形、A-1の4項目、プログラムが計算する部分（A-2・A-3・B-1・B-2・C）は変えない。オッズの値、払戻、個別のレースの記録は入れない。少ない結果だけを根拠に決まりを変えない。できたものは、今と同じ検査に通ったときだけ下書きになります。
      </p>
    </section>
  );
}
