"use client";

import { useState } from "react";

import { messageOf } from "@/lib/api";
import { streamPost } from "@/lib/sse";
import type { Prediction } from "@/lib/types";

import { Mascot } from "../Mascot";

interface Props {
  prediction: Prediction;
  reload: () => Promise<void>;
  onError: (message: string) => void;
}

export function ExplainSection({ prediction, reload, onError }: Props) {
  const [text, setText] = useState("");
  const [streaming, setStreaming] = useState(false);

  const explain = async () => {
    setText("");
    onError("");
    setStreaming(true);
    try {
      await streamPost(`/api/predictions/${prediction.id}/explain`, (event) => {
        if (event.text) setText((current) => current + event.text);
        if (event.error) onError(event.error);
      });
      await reload();
    } catch (e) {
      onError(messageOf(e));
    } finally {
      setStreaming(false);
    }
  };
  // 人気が入っていて波乱度がまだなら、サーバーが先に波乱度を判定する（説明文はその後に届く）
  const judgesFirst = Object.keys(prediction.popularity ?? {}).length > 0 && !prediction.volatility;
  const waiting = judgesFirst ? "波乱度を判定してから、説明を書きます…" : "説明を書いています…";
  return (
    <section>
      <h2>AIの説明</h2>
      <button disabled={streaming} onClick={explain}>
        {streaming ? "作成中…" : "説明を作る"}
      </button>
      <div className="say">
        <Mascot size={56} mood={streaming ? "think" : "normal"} />
        <p className="pre bubble" aria-live="polite">
          {text ||
            (streaming ? waiting : prediction.explanation) ||
            "「説明を作る」を押すと、ここにAIの説明が出ます。"}
        </p>
      </div>
    </section>
  );
}
