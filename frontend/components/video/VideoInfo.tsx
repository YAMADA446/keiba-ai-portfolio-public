"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { api } from "@/lib/api";
import { dateTime, minutes, PROVIDER_NAMES } from "@/lib/format";
import type { Run } from "@/lib/hooks";
import type { ScriptLine, VideoDetail } from "@/lib/types";

import { DataTable } from "../DataTable";

/** 台本の1行を「話し手：セリフ」にする。昔の1人の台本は、ずんだもんのセリフ */
const said = (line: string | ScriptLine) =>
  typeof line === "string" ? `ずんだもん：${line}` : `${line.speaker}：${line.text}`;

/** 動画1本の説明と操作。状態の詳細、指示、説明欄、台本を出す */
export function VideoInfo({ video, run, busy }: { video: VideoDetail; run: Run; busy: boolean }) {
  const rows: [string, ReactNode][] = [
    [
      "状態",
      <>
        <b>{video.state}</b>
        {video.detail && <div className={video.state === "失敗" ? "err" : "sub"}>{video.detail}</div>}
      </>,
    ],
    ["種類", video.kind],
    ["作った日時", dateTime(video.created)],
    ["長さ", minutes(video.duration) || "—"],
    ["台本のAI", `${PROVIDER_NAMES[video.provider]} ${video.model || "（モデルの記録なし）"}`],
    [
      "台本のプロンプト",
      video.prompt ? (
        <Link href={`/prompts/${video.prompt.id}`}>
          {video.prompt.label} {video.prompt.name}
        </Link>
      ) : (
        "記録なし"
      ),
    ],
    ["レイアウト", video.layout || "記録なし"],
    ["指示", video.instruction || "なし"],
    ["台本の手直し", video.edited ? "画面で直した" : "なし"],
  ];
  return (
    <section>
      <h2>この動画について</h2>
      <DataTable>
        {rows.map(([label, value]) => (
          <tr key={label}>
            <th scope="row">{label}</th>
            <td className="w">{value}</td>
          </tr>
        ))}
      </DataTable>
      {video.pending && (
        <p className="err">
          この動画は、直す前の台本で作ったものです。「動画だけ作り直す」を押すと、直した台本になります。それまでは
          YouTube に上げられません。
        </p>
      )}
      <div className="row">
        {video.script && (
          <Link href={`/video/${video.id}/script`}>{video.file ? "台本を直す" : "台本を確かめる"}</Link>
        )}
        {video.file && (
          <a href={`/api/videos/${video.id}/file`} download>
            ダウンロード
          </a>
        )}
        {video.script && (
          <button
            className={video.file ? "s" : undefined}
            disabled={busy || video.busy}
            onClick={() => run(() => api(`/videos/${video.id}/render`, "POST"))}
          >
            {video.busy ? "動画を作っています" : video.file ? "動画だけ作り直す" : "動画を作る"}
          </button>
        )}
      </div>
      {video.script && (
        <p className="sub">
          動画を作るときの、<Link href="/video/settings">動画の設定</Link>
          （読み方・声とBGM・素材・レイアウト）を使います。台本は変わりません。
        </p>
      )}
      {video.description && (
        <details>
          <summary>説明欄に貼る文</summary>
          <textarea readOnly rows={14} value={video.description} aria-label="説明欄に貼る文" />
        </details>
      )}
      {video.script && (
        <details>
          <summary>台本</summary>
          {Object.entries(video.script.scenes).map(([id, lines]) => (
            <p key={id}>
              <b>{id}</b>
              <br />
              {lines.map(said).join(" ／ ")}
            </p>
          ))}
        </details>
      )}
    </section>
  );
}
