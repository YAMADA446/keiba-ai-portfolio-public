"use client";

import { useState } from "react";

import { parseYen } from "@/lib/format";

const STEP = 100;

interface Props {
  label: string;
  value: number;
  min: number;
  max?: number;
  onChange: (value: number) => void;
}

/** 金額の欄。キーボードで打つことも、ボタンや上下キーで100円ずつ変えることもできる。
 * 打っている間は文字のまま持つ（途中で空にしても0に戻さない）。読めない文字のまま離れたら、前の金額に戻す */
export function YenInput({ label, value, min, max = Infinity, onChange }: Props) {
  const [draft, setDraft] = useState<string | null>(null);
  const within = (amount: number) => Math.min(max, Math.max(min, amount));
  const step = (amount: number) => {
    setDraft(null);
    onChange(within(value + amount));
  };
  return (
    <div className="yen">
      <label>
        {label}
        <input
          type="text"
          inputMode="numeric"
          autoComplete="off"
          size={9}
          value={draft ?? String(value)}
          onFocus={(e) => e.target.select()}
          onChange={(e) => {
            setDraft(e.target.value);
            const amount = parseYen(e.target.value);
            if (amount !== null) onChange(amount);
          }}
          onBlur={() => {
            setDraft(null);
            if (within(value) !== value) onChange(within(value));
          }}
          onKeyDown={(e) => {
            if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
            if (e.nativeEvent.isComposing) return; // 変換の候補を選んでいる
            e.preventDefault();
            step(e.key === "ArrowUp" ? STEP : -STEP);
          }}
        />
      </label>
      <button
        type="button"
        className="s"
        aria-label={`${label}を${STEP}円減らす`}
        disabled={value <= min}
        onClick={() => step(-STEP)}
      >
        −
      </button>
      <button
        type="button"
        className="s"
        aria-label={`${label}を${STEP}円増やす`}
        disabled={value >= max}
        onClick={() => step(STEP)}
      >
        ＋
      </button>
    </div>
  );
}
