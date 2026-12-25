"use client";

import { useState } from "react";

import { parseYen } from "@/lib/format";

/** APIが受け取る上限（これより小さい金額） */
const LIMIT = 1_000_000_000;

interface Props {
  /** 今の条件。空なら絞り込まない */
  value: string;
  onChange: (value: string) => void;
}

/** 3連単の配当の下限。打っている途中では探さず、Enter・「探す」・欄を離れたときに探す。空にすると条件を外す */
export function PayoutInput({ value, onChange }: Props) {
  // 打っている途中の文字。null なら今の条件を出すので、「戻る」などで条件が変われば欄も変わる
  const [draft, setDraft] = useState<string | null>(null);
  const text = draft ?? value;
  const amount = parseYen(text);
  const bad = text.trim() !== "" && (amount === null || amount >= LIMIT);
  const search = () => {
    if (bad) return;
    const next = amount ? String(amount) : ""; // 0円以上は、絞り込まないのと同じ
    setDraft(null);
    if (next !== value) onChange(next);
  };
  return (
    <form
      className="row payout"
      onSubmit={(e) => {
        e.preventDefault();
        search();
      }}
    >
      <label>
        3連単の配当（円以上）
        <input
          type="text"
          inputMode="numeric"
          autoComplete="off"
          size={12}
          placeholder="例：100000"
          value={text}
          aria-invalid={bad}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={search}
        />
      </label>
      <button className="s">探す</button>
      {bad && (
        <span className="err" role="alert">
          10億円未満の金額を、数字で入れてください
        </span>
      )}
    </form>
  );
}
