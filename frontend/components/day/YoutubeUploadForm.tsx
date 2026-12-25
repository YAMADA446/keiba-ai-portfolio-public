"use client";

import Link from "next/link";
import { useState } from "react";

import { PRIVACIES, PRIVACY_NAMES } from "@/components/youtube/privacy";
import { api } from "@/lib/api";
import { dateTime } from "@/lib/format";
import type { Run } from "@/lib/hooks";
import type {
  YoutubeDraft,
  YoutubePrivacy,
  YoutubeStatus,
  YoutubeUploadInfo,
  YoutubeUploadRecord,
} from "@/lib/types";

import { DataTable } from "../DataTable";
import { ThumbnailPicker } from "./ThumbnailPicker";

/** 完成した動画を YouTube に上げる。上げるのは、確かめてから押したときだけ（ADR 0012）。
 * 入力欄は、最初に受け取った下書きから作る。読み直しで、入力中の値を消さない。
 * 動画を切り替えるときは、親が key を変えて作り直す */
export function YoutubeUploadForm({
  info,
  status,
  run,
  busy,
}: {
  info: YoutubeUploadInfo;
  status: YoutubeStatus;
  run: Run;
  busy: boolean;
}) {
  const { video, thumbnail, uploads } = info;
  const [draft, setDraft] = useState<YoutubeDraft>(info.draft);
  const [tags, setTags] = useState(info.draft.tags.join(", "));
  const [again, setAgain] = useState(false);
  const ready = status.connected && status.matches && video.file;
  // 上げた、または上がったかもしれない動画は、確かめる印がないと上げ直さない
  const uploaded = uploads.some((u) => u.status === "完了" || u.status === "要確認");
  const working = uploads.some((u) => u.can_cancel);
  const cancel = (u: YoutubeUploadRecord) => {
    const message =
      u.status === "待ち"
        ? "上げるのを中止します。まだ何も送っていません。よろしいですか"
        : "送っている途中で中止します。送り終える前に止まれば、YouTube には何も残りません。よろしいですか";
    if (!window.confirm(message)) return;
    void run(() => api(`/youtube/uploads/${u.id}/cancel`, "POST"));
  };
  const set = <K extends keyof YoutubeDraft>(key: K, value: YoutubeDraft[K]) =>
    setDraft((prev) => ({ ...prev, [key]: value }));
  const playlistName = (id: string) =>
    status.settings.playlists.find((p) => p.id === id)?.title ?? "入れない";

  const send = () => {
    const message = [
      `チャンネル「${status.channel?.title}」へ、次の内容で上げます。`,
      `題名：${draft.title}`,
      `公開範囲：${PRIVACY_NAMES[draft.privacy]}`,
      `再生リスト：${playlistName(draft.playlist_id)}`,
      `サムネイル：${thumbnail ? "選んだ画像" : "なし（YouTube が自動で選ぶ）"}`,
      draft.privacy === "private" ? "" : "※ 非公開ではありません。上げるとすぐに見られる状態になります。",
      "よろしいですか",
    ]
      .filter(Boolean)
      .join("\n");
    if (!window.confirm(message)) return;
    void run(() =>
      api(`/videos/${video.id}/youtube`, "POST", {
        title: draft.title,
        description: draft.description,
        tags: tags
          .split(/[,、\n]/)
          .map((t) => t.trim())
          .filter(Boolean),
        privacy: draft.privacy,
        category: draft.category,
        playlist_id: draft.playlist_id,
        confirm: true,
        again,
      }),
    );
  };

  return (
    <div>
      {!(status.connected && status.matches) && (
        <p className="err">
          {status.connected
            ? "つないだチャンネルが、設定の「上げるチャンネル」と違います。"
            : "YouTube とつながっていません。"}
          <Link href="/youtube">YouTube の画面</Link>で設定してください。
        </p>
      )}
      <div className="row">
        <label>
          題名（100文字まで。今 {draft.title.length} 文字）
          <input
            value={draft.title}
            onChange={(e) => set("title", e.target.value)}
            size={60}
            aria-label="題名"
          />
        </label>
      </div>
      <label>
        説明欄（クレジット「VOICEVOX:ずんだもん」「VOICEVOX:四国めたん」は消さないでください）
        <textarea value={draft.description} onChange={(e) => set("description", e.target.value)} rows={10} />
      </label>
      <label>
        タグ（カンマか改行で区切る）
        <textarea value={tags} onChange={(e) => setTags(e.target.value)} rows={2} aria-label="タグ" />
      </label>
      <ThumbnailPicker videoId={video.id} version={thumbnail} disabled={busy || working} run={run} />
      <div className="row">
        <label>
          公開範囲
          <select value={draft.privacy} onChange={(e) => set("privacy", e.target.value as YoutubePrivacy)}>
            {PRIVACIES.map((p) => (
              <option key={p} value={p}>
                {PRIVACY_NAMES[p]}
              </option>
            ))}
          </select>
        </label>
        <label>
          再生リスト
          <select value={draft.playlist_id} onChange={(e) => set("playlist_id", e.target.value)}>
            <option value="">入れない</option>
            {status.settings.playlists.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        </label>
        {uploaded && (
          <label className="ck">
            <input type="checkbox" checked={again} onChange={(e) => setAgain(e.target.checked)} />
            YouTube Studio で確かめた。もう一度上げる
          </label>
        )}
        <button disabled={busy || !ready || working || (uploaded && !again)} onClick={send}>
          {working ? "上げています" : "YouTube に上げる"}
        </button>
      </div>
      <p className="sub">
        Google の決まりで、確認を受けていないアプリから上げた動画は、非公開に限られることがあります。公開は
        YouTube Studio で確かめてから行ってください。
      </p>
      {uploads.length > 0 && (
        <DataTable headers={["上げた日時", "状態", "題名", "公開範囲", ""]}>
          {uploads.map((u) => (
            <tr key={u.id}>
              <td>{dateTime(u.created)}</td>
              <td>
                <b>{u.frozen ? `${u.status}（止まっているかもしれません）` : u.status}</b>
                {u.detail && (
                  <div
                    className={u.frozen || u.detail.startsWith("worker が受け取っていません") ? "err" : "sub"}
                  >
                    {u.detail}
                  </div>
                )}
                {u.note && <div className={u.status === "完了" ? "sub" : "err"}>{u.note}</div>}
                {u.can_cancel && (
                  <button
                    className="s"
                    disabled={busy || (u.status === "中止中" && !u.frozen)}
                    onClick={() => cancel(u)}
                  >
                    {u.status === "中止中" && !u.frozen ? "中止しています" : "中止する"}
                  </button>
                )}
              </td>
              <td>{u.title}</td>
              <td>{u.privacy}</td>
              <td>
                {u.youtube_id && (
                  <div className="row">
                    <a
                      href={`https://studio.youtube.com/video/${u.youtube_id}/edit`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Studio で開く
                    </a>
                    <a href={`https://youtu.be/${u.youtube_id}`} target="_blank" rel="noreferrer">
                      動画を開く
                    </a>
                  </div>
                )}
              </td>
            </tr>
          ))}
        </DataTable>
      )}
    </div>
  );
}
