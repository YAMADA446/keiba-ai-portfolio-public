"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ErrorMessage } from "@/components/ErrorMessage";
import { ScriptEditor } from "@/components/video/ScriptEditor";
import { api, messageOf } from "@/lib/api";
import type { VideoScriptView } from "@/lib/types";

/** 動画の台本を、試し見で確かめて直す（ADR 0022・0024）。書いている途中の文を消さないよう、開いたときだけ読む */
export default function ScriptPage() {
  const { id } = useParams<{ id: string }>();
  const [view, setView] = useState<VideoScriptView | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(
    () =>
      api<VideoScriptView>(`/videos/${id}/script`)
        .then((next) => {
          setView(next);
          setError("");
        })
        .catch((e) => setError(messageOf(e))),
    [id],
  );
  useEffect(() => {
    void load();
  }, [load]);
  const making = view?.busy ?? false;
  useEffect(() => {
    if (!making) return; // 動画を作っている間だけ、終わったかを確かめる（この間は直せない）
    const timer = setInterval(() => void load(), 5000);
    return () => clearInterval(timer);
  }, [making, load]);

  return (
    <>
      <p>
        <Link href={`/video/${id}`}>← 動画の詳細へ戻る</Link>
      </p>
      <h1>台本を確かめて直す</h1>
      <p className="sub">
        セリフと題名を直せます。見出しと表（印・買い目・金額・結果）は、記録からプログラムが出すので変えられません。AIは使いません。
      </p>
      <ErrorMessage message={error} />
      {view && <ScriptEditor view={view} onSaved={setView} />}
    </>
  );
}
