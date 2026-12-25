"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import type { Run } from "@/lib/hooks";

/** 受け取れる上限（backend の thumbnails.MAX_BYTES と同じ） */
const MAX_BYTES = 4 * 1024 * 1024;

/** 動画のサムネイルを選ぶ（ADR 0015）。YouTube へ送るのは、動画を上げるとき */
export function ThumbnailPicker({
  videoId,
  version,
  disabled,
  run,
}: {
  videoId: number;
  /** 今の画像の印。空なら、まだ選んでいない */
  version: string;
  disabled: boolean;
  run: Run;
}) {
  const [error, setError] = useState("");
  const path = `/videos/${videoId}/thumbnail`;

  const choose = (file: File | undefined) => {
    setError("");
    if (!file) return;
    if (file.size > MAX_BYTES) {
      setError("画像が大きすぎます（4MB まで）");
      return;
    }
    void run(() => api(path, "PUT", file));
  };

  return (
    <div>
      <label>
        サムネイル（JPEG・PNG・WebP、4MB まで。1280×720 をすすめます）
        <input
          type="file"
          accept="image/jpeg,image/png,image/webp"
          disabled={disabled}
          onChange={(e) => {
            choose(e.target.files?.[0]);
            e.target.value = ""; // 同じ画像を選び直せるようにする
          }}
        />
      </label>
      {error && <p className="err">{error}</p>}
      {version ? (
        <div className="row">
          {/* eslint-disable-next-line @next/next/no-img-element -- 利用者が選んだ画像を、そのまま確かめるため */}
          <img
            src={`/api${path}?v=${version}`}
            alt="選んだサムネイル"
            width={320}
            height={180}
            style={{ maxWidth: "100%", height: "auto" }}
          />
          <button className="s" disabled={disabled} onClick={() => void run(() => api(path, "DELETE"))}>
            サムネイルを外す
          </button>
        </div>
      ) : (
        <p className="sub">選んでいません。YouTube が動画の中から自動で選びます。</p>
      )}
      <p className="sub">
        縦横の比が違う画像は、切り取らずに黒い余白を足します。YouTube へは、動画を上げるときに一緒に送ります。
      </p>
    </div>
  );
}
