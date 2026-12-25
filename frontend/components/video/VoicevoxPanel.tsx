"use client";

import { api } from "@/lib/api";
import type { Run } from "@/lib/hooks";
import type { VoicevoxStatus } from "@/lib/types";

/** VOICEVOX（ずんだもん・四国めたんの声）の起動と停止。動かすのは Mac 上の橋渡し */
export function VoicevoxPanel({ status, run, busy }: { status: VoicevoxStatus; run: Run; busy: boolean }) {
  const ask = (action: "start" | "stop") => run(() => api("/voicevox", "POST", { action }));
  const failed = status.last.ok === false;
  return (
    <div>
      <p>
        VOICEVOX：
        <b>
          {status.busy
            ? `${status.busy}しています…`
            : status.running
              ? `動いています（${status.version}）`
              : status.last.action === "start" && status.last.ok
                ? "起動しました。準備ができるまで待っています…"
                : "止まっています"}
        </b>
      </p>
      {!status.bridge && (
        <p className="err">
          AIの橋渡しが動いていないため、ここから起動できません。ターミナルで ./start.sh を実行してください。
        </p>
      )}
      {failed && (
        <p className="err">
          {status.last.action === "start" ? "起動" : "停止"}できませんでした：{status.last.message}
        </p>
      )}
      <div className="row">
        <button
          disabled={busy || !status.bridge || !!status.busy || status.running}
          onClick={() => ask("start")}
        >
          VOICEVOX を起動する
        </button>
        <button
          className="s"
          disabled={busy || !status.bridge || !!status.busy || !status.running}
          onClick={() => ask("stop")}
        >
          止める
        </button>
      </div>
      <p className="sub">起動には1分ほどかかります。メモリを使うので、動画を作り終えたら止めてください。</p>
    </div>
  );
}
