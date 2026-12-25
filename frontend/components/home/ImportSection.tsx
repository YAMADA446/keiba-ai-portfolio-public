"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import type { Run } from "@/lib/hooks";

import { Section } from "../Section";

export function ImportSection({ run, busy }: { run: Run; busy: boolean }) {
  const [text, setText] = useState("");
  const submit = () =>
    run(async () => {
      await api("/races/import", "POST", { text });
      setText("");
    });
  return (
    <Section title="Markdownを取り込む" summary="出馬表を手で入れるとき" folded>
      <textarea
        aria-label="出馬表のMarkdown"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="## 1. レース基本情報 …"
      />
      <div className="row">
        <input
          type="file"
          aria-label="ファイル"
          accept=".md"
          onChange={async (e) => setText((await e.target.files?.[0]?.text()) ?? "")}
        />
        <button disabled={busy || !text} onClick={submit}>
          取り込む
        </button>
      </div>
    </Section>
  );
}
