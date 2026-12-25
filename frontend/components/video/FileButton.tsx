"use client";

import { useState } from "react";

/** 受け取れる上限（backend の video_assets.MAX_BYTES と同じ） */
const MAX_BYTES = 40 * 1024 * 1024;

interface Props {
  label: string;
  accept: string;
  disabled: boolean;
  onChoose: (file: File) => void;
}

/** 素材のファイルを選ぶ欄。選ぶとすぐに取り込む */
export function FileButton({ label, accept, disabled, onChoose }: Props) {
  const [error, setError] = useState("");
  return (
    <>
      <label>
        {label}
        <input
          type="file"
          accept={accept}
          disabled={disabled}
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = ""; // 同じファイルを選び直せるようにする
            if (!file) return;
            const large = file.size > MAX_BYTES;
            setError(large ? "ファイルが大きすぎます（40MB まで）" : "");
            if (!large) onChoose(file);
          }}
        />
      </label>
      {error && <p className="err">{error}</p>}
    </>
  );
}
