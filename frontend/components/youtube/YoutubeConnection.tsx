"use client";

import { api } from "@/lib/api";
import type { Run } from "@/lib/hooks";
import type { YoutubeStatus } from "@/lib/types";

/** YouTube とつなぐ・切る。秘密の値（トークン）は画面に出さない */
export function YoutubeConnection({ status, run, busy }: { status: YoutubeStatus; run: Run; busy: boolean }) {
  const disconnect = () => {
    if (
      !window.confirm(
        "YouTube とのつながりを切ります。もう一度上げるには、つなぎ直しが要ります。よろしいですか",
      )
    )
      return;
    void run(() => api("/youtube/disconnect", "POST"));
  };
  return (
    <section>
      <h2>つなぐチャンネル</h2>
      {!status.configured ? (
        <>
          <p className="err">Google Cloud のクライアントの ID と secret が、まだ設定されていません。</p>
          <p className="sub">
            手順は docs/youtube.md にあります。リダイレクト URI には <code>{status.redirect_uri}</code>{" "}
            を登録してください。
          </p>
        </>
      ) : status.connected && status.channel ? (
        <>
          <p>
            つないでいるチャンネル：<b>{status.channel.title}</b>（{status.channel.id}）
          </p>
          <p className={status.matches ? "sub" : "err"}>
            {status.matches
              ? "設定の「上げるチャンネル」と同じです。上げられます。"
              : "設定の「上げるチャンネル」と違うため、上げません。ID を確かめるか、正しいアカウントでつなぎ直してください。"}
          </p>
          <div className="row">
            <a href="/api/youtube/login">つなぎ直す</a>
            <button className="s" disabled={busy} onClick={disconnect}>
              つながりを切る
            </button>
          </div>
        </>
      ) : (
        <>
          <p>
            まだつないでいません。Google のページで、上げるチャンネルのアカウントを選んで許可してください。
          </p>
          <a href="/api/youtube/login">YouTube とつなぐ</a>
        </>
      )}
    </section>
  );
}
