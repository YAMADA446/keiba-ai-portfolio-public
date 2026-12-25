"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import type { Run } from "@/lib/hooks";
import type { YoutubePrivacy, YoutubeSettings, YoutubeStatus } from "@/lib/types";

import { PRIVACIES, PRIVACY_NAMES, sampleTitle } from "./privacy";

/** 上げるチャンネル・基本タイトル・タグ・公開範囲・再生リストを決める。
 * 保存した値が変わったときは、親が key を変えて入力欄を作り直す（読み直しだけでは、入力中の値を消さない） */
export function YoutubeSettingsForm({
  status,
  run,
  busy,
}: {
  status: YoutubeStatus;
  run: Run;
  busy: boolean;
}) {
  const [form, setForm] = useState<YoutubeSettings>(status.settings);
  const [tags, setTags] = useState(status.settings.tags.join(", "));
  const [newList, setNewList] = useState("");
  const [newPrivacy, setNewPrivacy] = useState<YoutubePrivacy>("public");

  const set = <K extends keyof YoutubeSettings>(key: K, value: YoutubeSettings[K]) =>
    setForm((prev) => ({ ...prev, [key]: value }));
  const save = () =>
    run(() =>
      api("/youtube/settings", "PUT", {
        ...form,
        tags: tags
          .split(/[,、\n]/)
          .map((t) => t.trim())
          .filter(Boolean),
      }),
    );
  const canUseApi = status.connected && status.matches;
  const playlistSelect = (key: "playlist_prediction" | "playlist_results", label: string) => (
    <label>
      {label}
      <select value={form[key]} onChange={(e) => set(key, e.target.value)}>
        <option value="">入れない</option>
        {form.playlists.map((p) => (
          <option key={p.id} value={p.id}>
            {p.title}
          </option>
        ))}
      </select>
    </label>
  );

  return (
    <section>
      <h2>上げるときの決まり</h2>
      <div className="row">
        <label>
          上げるチャンネルの ID（UC で始まる24文字。YouTube Studio の URL の channel/ の後ろ）
          <input
            value={form.channel_id}
            onChange={(e) => set("channel_id", e.target.value)}
            size={30}
            aria-label="チャンネル ID"
          />
        </label>
      </div>
      <div className="row">
        <label>
          基本タイトル（{"{title}"} = 動画の題名、{"{date}"} = 日付、{"{kind}"} =
          予想／予想と結果／答え合わせと反省）
          <input
            value={form.title_template}
            onChange={(e) => set("title_template", e.target.value)}
            size={50}
            aria-label="基本タイトル"
          />
        </label>
      </div>
      <p className="sub">見本：{sampleTitle(form.title_template)}</p>
      <label>
        タグ（カンマか改行で区切る。合わせて500文字まで）
        <textarea value={tags} onChange={(e) => setTags(e.target.value)} rows={3} aria-label="タグ" />
      </label>
      <div className="row">
        <label>
          既定の公開範囲
          <select value={form.privacy} onChange={(e) => set("privacy", e.target.value as YoutubePrivacy)}>
            {PRIVACIES.map((p) => (
              <option key={p} value={p}>
                {PRIVACY_NAMES[p]}
              </option>
            ))}
          </select>
        </label>
        <label>
          カテゴリの番号（スポーツは 17）
          <input value={form.category} onChange={(e) => set("category", e.target.value)} size={4} />
        </label>
        {playlistSelect("playlist_prediction", "予想の動画を入れる再生リスト")}
        {playlistSelect("playlist_results", "予想と結果・答え合わせと反省の動画を入れる再生リスト")}
      </div>
      <button disabled={busy} onClick={save}>
        決まりを保存する
      </button>

      <h3>再生リスト</h3>
      <p className="sub">
        チャンネルの再生リストを読み込むと、上の欄で選べます。読み込みと作成には、つないだチャンネルが設定と同じである必要があります。
      </p>
      <div className="row">
        <button
          className="s"
          disabled={busy || !canUseApi}
          onClick={() => run(() => api("/youtube/playlists/load", "POST"))}
        >
          チャンネルから読み込む
        </button>
        <label>
          新しい再生リストの名前
          <input
            value={newList}
            onChange={(e) => setNewList(e.target.value)}
            aria-label="新しい再生リストの名前"
          />
        </label>
        <label>
          公開範囲
          <select value={newPrivacy} onChange={(e) => setNewPrivacy(e.target.value as YoutubePrivacy)}>
            {PRIVACIES.map((p) => (
              <option key={p} value={p}>
                {PRIVACY_NAMES[p]}
              </option>
            ))}
          </select>
        </label>
        <button
          className="s"
          disabled={busy || !canUseApi || !newList.trim()}
          onClick={() => {
            if (
              !window.confirm(
                `再生リスト「${newList.trim()}」を、${PRIVACY_NAMES[newPrivacy]}でチャンネルに作ります。よろしいですか`,
              )
            )
              return;
            void run(async () => {
              await api("/youtube/playlists", "POST", { title: newList.trim(), privacy: newPrivacy });
              setNewList("");
            });
          }}
        >
          チャンネルに作る
        </button>
      </div>
      {form.playlists.length > 0 && (
        <ul>
          {form.playlists.map((p) => (
            <li key={p.id}>
              {p.title}（{PRIVACY_NAMES[p.privacy as YoutubePrivacy] ?? p.privacy}）
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
