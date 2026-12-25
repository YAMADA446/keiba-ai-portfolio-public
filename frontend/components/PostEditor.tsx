"use client";

import { useState } from "react";

import { postIntentUrl, withUrl, X_MAX, xLength } from "@/lib/post";

/** 数えるときだけ使う、仮のURL（Xは、どのURLも同じ長さに数える） */
const ANY_URL = "https://youtu.be/";

/** Xにポストする文を直し、Xの投稿画面を開く。投稿は利用者がXの画面で行う */
export function PostEditor({
  original,
  rows = 9,
  url,
}: {
  /** はじめの文 */
  original: string;
  rows?: number;
  /** 後ろに付けるURL。null は、まだ決まっていない（投稿画面を開けない）。付けないなら渡さない */
  url?: string | null;
}) {
  const [text, setText] = useState(original);
  const length = xLength(url === undefined ? text : withUrl(text, url ?? ANY_URL));
  const over = length > X_MAX;
  return (
    <>
      <textarea
        aria-label="ポストする文"
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={rows}
      />
      {url !== undefined && (
        <p className="sub">
          {url
            ? `この後ろに、動画のURLが付きます：${url}`
            : "YouTube に上げ終わると、この後ろに動画のURLが付きます。"}
        </p>
      )}
      <div className="row">
        <span className={over ? "err" : "sub"}>
          {length}/{X_MAX}（日本語は1文字を2{url === undefined ? "" : "、URLは23"}と数えます）
          {over ? "：長すぎます" : ""}
        </span>
        {over || url === null ? (
          <button disabled>Xの投稿画面を開く</button>
        ) : (
          <a
            className="button"
            href={postIntentUrl(url ? withUrl(text, url) : text)}
            target="_blank"
            rel="noopener noreferrer"
          >
            Xの投稿画面を開く
          </a>
        )}
        <button className="s" onClick={() => setText(original)}>
          元の文に戻す
        </button>
      </div>
      <p className="sub">
        新しいタブでXが開きます。内容を確かめてから、Xの画面で「ポスト」を押してください。このアプリは自動では投稿しません。
      </p>
    </>
  );
}
