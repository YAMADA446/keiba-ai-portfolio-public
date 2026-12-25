"use client";

import { api } from "@/lib/api";
import { PROVIDER_NAMES } from "@/lib/format";
import type { Run } from "@/lib/hooks";
import type { AiStatus, Job, Provider } from "@/lib/types";

import { DataTable } from "../DataTable";

interface Props {
  ai: AiStatus;
  loginJob: Job | undefined;
  run: Run;
}

export function AccountSection({ ai, loginJob, run }: Props) {
  const login = (provider: Provider, device: boolean) =>
    run(() => api("/ai/login", "POST", { provider: provider.id, device }));
  const setConnected = (provider: Provider, connected: boolean) => {
    const message =
      `${provider.name}の接続を解除します。待っている${provider.name}の仕事と、採点中の1日の予想は止まります` +
      `（処理中の1件は最後まで続きます）。Mac のログインは残ります。よろしいですか？`;
    if (!connected && !confirm(message)) return;
    void run(() => api(`/ai/providers/${provider.id}/connection`, "PUT", { connected }));
  };
  return (
    <section>
      <h2>使えるAI</h2>
      <DataTable>
        {ai.providers.map((provider) => (
          <tr key={provider.id}>
            <td>{provider.name}</td>
            <td>{stateOf(provider)}</td>
            <td>
              {!provider.paused && !provider.connected && (
                <button className="s" onClick={() => setConnected(provider, true)}>
                  接続する
                </button>
              )}
              {!provider.problem && (
                <button className="s" onClick={() => setConnected(provider, false)}>
                  接続を解除
                </button>
              )}
              {provider.problem && !provider.paused && provider.connected && (
                <>
                  <button className="s" onClick={() => login(provider, false)}>
                    ブラウザでログイン
                  </button>{" "}
                  {provider.id === "chatgpt" && (
                    <button className="s" onClick={() => login(provider, true)}>
                      コードでログイン
                    </button>
                  )}
                </>
              )}
            </td>
          </tr>
        ))}
      </DataTable>
      {loginJob && <LoginProgress job={loginJob} run={run} />}
      <p className="sub">ログインは公式の画面で行います。アプリはパスワードを受け取りません。</p>
      <p className="sub">
        「接続を解除」は、このアプリでそのAIを使わなくするだけです。Mac のログインは残るので、Claude Code
        などはそのまま使えます。
      </p>
    </section>
  );
}

function stateOf(provider: Provider): string {
  if (!provider.paused && !provider.connected) return "解除中";
  return provider.problem || "使えます";
}

interface LoginInfo {
  url: string;
  code: string;
}

function parseLoginInfo(text: string): LoginInfo | null {
  try {
    return JSON.parse(text) as LoginInfo;
  } catch {
    return null; // まだリンクが届いていない
  }
}

function LoginProgress({ job, run }: { job: Job; run: Run }) {
  const name = PROVIDER_NAMES[job.payload.provider ?? "claude"];
  if (job.status === "失敗") {
    return (
      <p className="err">
        {name}のログイン：{job.error}
      </p>
    );
  }
  if (job.status !== "待ち" && job.status !== "処理中") return null;

  const info = parseLoginInfo(job.progress);
  const url = info && (
    <a href={info.url} target="_blank" rel="noreferrer">
      {info.code ? info.url : "ログイン画面を開く"}
    </a>
  );
  return (
    <div>
      <p>
        <b>{name}のログイン中</b>
      </p>
      {!info && <p className="sub">準備しています…</p>}
      {info?.code && (
        <ol>
          <li>{url} を開く（スマホでもよい）</li>
          <li>
            このコードを入れる：<b className="code">{info.code}</b>（15分以内。ほかの人に教えない）
          </li>
        </ol>
      )}
      {info && !info.code && <p>画面が開かないときは、{url}。</p>}
      <button className="s" onClick={() => run(() => api(`/ai/${job.id}/cancel_login`, "POST"))}>
        取り消す
      </button>
    </div>
  );
}
