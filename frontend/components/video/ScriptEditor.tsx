"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { useAction, useSpeech } from "@/lib/hooks";
import { type SpokenLine, spokenLines } from "@/lib/script";
import type { VideoScript, VideoScriptView } from "@/lib/types";

import { ScenePreview } from "./ScenePreview";
import { SceneLines } from "./SceneLines";

const nothing = async () => {}; // 保存の返事で書き替えるので、読み直さない

/** 台本の全部の場面を直し、保存する。検査に通らなければ、何も変わらない */
export function ScriptEditor({
  view,
  onSaved,
}: {
  view: VideoScriptView;
  onSaved: (view: VideoScriptView) => void;
}) {
  const [draft, setDraft] = useState<VideoScript>(view.script);
  const [done, setDone] = useState("");
  const [preview, setPreview] = useState<{ lines: SpokenLine[]; start: number } | null>(null);
  const { run, busy, error } = useAction(nothing);
  const speak = useSpeech(run);
  const changed = JSON.stringify(draft) !== JSON.stringify(view.script);

  useEffect(() => {
    if (!changed) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [changed]);

  const change = (next: VideoScript) => {
    setDraft(next);
    setDone("");
  };
  // 開いたときの台本を見せる。scene を渡せば、その場面から
  const open = (scene?: string) => {
    const lines = spokenLines(view.scenes, draft);
    const start = scene ? lines.findIndex((line) => line.scene === scene) : 0;
    if (lines.length > 0 && start >= 0) setPreview({ lines, start });
  };
  const save = (render: boolean) =>
    run(async () => {
      setDone("");
      const next = await api<VideoScriptView>(`/videos/${view.id}/script`, "PUT", {
        title: draft.title,
        scenes: view.scenes.map(({ id }) => ({ id, lines: draft.scenes[id] })),
        version: view.version,
        render,
      });
      onSaved(next);
      setDraft(next.script);
      setDone(render ? "保存しました。動画を作っています（数分）。" : "保存しました。");
    });

  return (
    <>
      <section>
        <label>
          題名（{draft.title.length}／{view.limits.title}文字）
          <input
            value={draft.title}
            maxLength={view.limits.title}
            onChange={(e) => change({ ...draft, title: e.target.value })}
          />
        </label>
        <p className="sub">
          決まりはAIの台本と同じです。1つのセリフは{view.limits.chars}文字、1つの場面は{view.limits.lines}
          個まで。材料にない数字と馬番、人気・オッズの話、当たる約束は入れられません。「聞く」には VOICEVOX
          の起動が要ります。
        </p>
        <div className="row">
          <button className="s" onClick={() => open()}>
            はじめから試し見する
          </button>
          <span className="sub">
            動画と同じ絵と声を、1つのセリフずつ確かめます。保存していない直しも見られます。
          </span>
        </div>
        {view.original && (
          <button
            className="s"
            disabled={busy || view.busy}
            onClick={() => {
              if (!view.original || !confirm("直した所を、AIが書いた台本に戻します。よろしいですか？"))
                return;
              change(view.original);
            }}
          >
            AIが書いた台本に戻す
          </button>
        )}
      </section>
      {view.scenes.map((scene) => (
        <section key={scene.id}>
          <h2>{scene.heading}</h2>
          <button
            className="s small"
            aria-label={`「${scene.heading}」から試し見する`}
            onClick={() => open(scene.id)}
          >
            この場面から試し見する
          </button>
          <details>
            <summary>画面に出る表</summary>
            <ul>
              {scene.table.map((row, i) => (
                <li key={i}>{row}</li>
              ))}
            </ul>
          </details>
          <SceneLines
            heading={scene.heading}
            lines={draft.scenes[scene.id]}
            limits={view.limits}
            disabled={busy || view.busy}
            onChange={(lines) => change({ ...draft, scenes: { ...draft.scenes, [scene.id]: lines } })}
            onSpeak={(line) => void speak(line.text, line.speaker === "ずんだもん" ? "zundamon" : "metan")}
          />
        </section>
      ))}
      {preview && (
        <ScenePreview
          videoId={view.id}
          lines={preview.lines}
          start={preview.start}
          gap={view.gap_ms}
          onClose={() => setPreview(null)}
        />
      )}
      <div className="savebar">
        {error && (
          <p className="err pre" role="alert">
            {error}
          </p>
        )}
        {done && <p role="status">{done}</p>}
        {view.busy ? (
          <p>
            動画を作っています。終わるまで直せません。
            <Link href={`/video/${view.id}`}>動画の詳細で進み具合を見る</Link>
          </p>
        ) : (
          <div className="row">
            <button
              disabled={busy || !(changed || view.pending || !view.made)}
              onClick={() => void save(true)}
            >
              {view.made ? "保存して動画を作り直す" : changed ? "保存して動画を作る" : "この台本で動画を作る"}
            </button>
            <button className="s" disabled={busy || !changed} onClick={() => void save(false)}>
              保存だけする
            </button>
            <span className="sub">
              {changed
                ? "まだ保存していません。"
                : !view.made
                  ? "動画はまだ作っていません。"
                  : view.pending
                    ? "直した台本は、まだ動画に入っていません。"
                    : "変えた所はありません。"}
            </span>
          </div>
        )}
      </div>
    </>
  );
}
