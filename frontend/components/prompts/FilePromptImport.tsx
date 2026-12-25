"use client";

import { useState } from "react";

import { api, messageOf } from "@/lib/api";
import type { Run } from "@/lib/hooks";
import type { PromptCheck } from "@/lib/types";

import { PromptPreview } from "./PromptPreview";

type Kind = "レース選び" | "動画";

interface Picked {
  name: string;
  text: string;
  problems: string[];
}

interface Props {
  kind: Kind;
  /** 今使っている版（レース選びは本命）。取り込む版の「元の版」になる。ファイルの版なら null */
  baseId: number | null;
  run: Run;
  busy: boolean;
  onError: (message: string) => void;
}

const TEXTS: Record<Kind, { title: string; file: string; ok: string; confirm: string; note: string }> = {
  レース選び: {
    title: "荒れるレースの選び方を取り込む",
    file: "取り込む選び方のファイル",
    ok: "✓ レース選びに使えます",
    confirm: "を新しい版として保存します。本命・挑戦は変わりません（上の一覧で選びます）。よろしいですか？",
    note: "取り込んだだけでは使いません。上の一覧で「挑戦にする」か「本命にする」を選ぶと、次に荒れるレースを選ぶときから使います。",
  },
  動画: {
    title: "動画の台本のプロンプトを取り込む",
    file: "取り込む動画の台本のファイル",
    ok: "✓ 動画の台本に使えます",
    confirm: "を、次に作る動画から使います。よろしいですか？",
    note: "「守ること」「出力」の見出しと、話し手2人の名前、<data>・<request> の説明は消せません。版を変えても、台本の検査（馬番・数字・着順・使えない言葉・セリフの長さ）はゆるみません。",
  },
};

/** レース選び・動画の台本のプロンプトを、ファイルから新しい版として取り込む。検査に通るものだけ */
export function FilePromptImport({ kind, baseId, run, busy, onError }: Props) {
  const [picked, setPicked] = useState<Picked | null>(null);
  const [reason, setReason] = useState("");
  const [inputKey, setInputKey] = useState(0);
  const texts = TEXTS[kind];

  const pick = async (file: File | undefined) => {
    setPicked(null);
    if (!file) return;
    try {
      const body = { kind, name: file.name, text: await file.text() };
      const { problems } = await api<PromptCheck>("/prompts/check", "POST", body);
      setPicked({ name: body.name, text: body.text, problems });
    } catch (e) {
      onError(messageOf(e));
    }
  };
  const save = ({ name, text }: Picked) => {
    if (!confirm(`「${name}」${texts.confirm}`)) return;
    run(async () => {
      await api("/prompts", "POST", { kind, name, text, reason, parent_id: baseId });
      setPicked(null);
      setReason("");
      setInputKey((key) => key + 1); // 選んだファイルの表示を消す
    });
  };

  return (
    <section>
      <h2>{texts.title}</h2>
      <p className="sub">
        今の版を開いて「Markdownで保存」し、直したファイルをここで選ぶと、新しい版になります。前の版は残り、いつでも戻せます。
      </p>
      <input
        key={inputKey}
        type="file"
        aria-label={texts.file}
        accept=".md,.txt"
        onChange={(e) => void pick(e.target.files?.[0])}
      />
      {picked && (
        <>
          {picked.problems.length === 0 ? (
            <p>{texts.ok}</p>
          ) : (
            <div className="err">
              このままでは使えません
              <ul>
                {picked.problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            </div>
          )}
          <details>
            <summary>中身を見る</summary>
            <PromptPreview title={picked.name} text={picked.text} />
          </details>
          <label>
            この版を作った理由（版と一緒に残ります）
            <input value={reason} maxLength={2000} onChange={(e) => setReason(e.target.value)} />
          </label>
        </>
      )}
      <div className="row">
        <button
          disabled={busy || !picked || picked.problems.length > 0}
          onClick={() => picked && save(picked)}
        >
          新しい版として取り込む
        </button>
      </div>
      <p className="sub">{texts.note}</p>
    </section>
  );
}
