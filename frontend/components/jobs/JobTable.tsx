"use client";

import { api } from "@/lib/api";
import { PROVIDER_NAMES, dateTime, japaneseDate } from "@/lib/format";
import type { Run } from "@/lib/hooks";
import type { AiStatus, Job, JobPage, JobStatus } from "@/lib/types";

import { Choice } from "../Choice";
import { DataTable } from "../DataTable";
import { Pager } from "../Pager";
import { PayButton } from "../PayButton";

const KIND_NAMES: Record<string, string> = {
  day: "1日分の一覧",
  going: "馬場",
  odds: "オッズ",
  ticket_odds: "買い目のオッズ",
  results: "結果",
  collect: "収集",
  predict: "予想",
  volatility: "波乱度",
  explain: "説明文",
  merge: "プロンプトのまとめ",
  pick: "荒れるレースの選び",
  revise: "答え合わせからプロンプトを直す",
  edit: "指示でプロンプトを直す",
  past: "過去の結果",
  script: "動画の台本",
  video: "動画",
  youtube: "YouTubeへのアップ",
  login: "ログイン",
};
const HIDE_PROGRESS = ["explain", "login"];
// 追加請求にしない仕事。枠が戻ってから「やり直す」
const NOT_PAYABLE = ["merge", "pick", "revise", "edit"];
const STATUSES: JobStatus[] = ["待ち", "処理中", "完了", "失敗", "枠切れ"];

function titleOf({ kind, payload }: Job) {
  const target = payload.label ?? payload.target ?? payload.date ?? payload.month;
  const provider = payload.provider ? `（${PROVIDER_NAMES[payload.provider]}）` : "";
  return `${KIND_NAMES[kind] ?? kind}${target ? ` ${japaneseDate(target)}` : ""}${provider}`;
}

interface Props {
  data: JobPage | null;
  /** 空なら、すべての状態 */
  status: JobStatus | "";
  onStatus: (status: JobStatus | "") => void;
  onPage: (page: number) => void;
  ai: AiStatus | null;
  run: Run;
  reload: () => void;
  onError: (message: string) => void;
}

export function JobTable({ data, status, onStatus, onPage, ai, run, reload, onError }: Props) {
  if (!data) return null;
  const all = STATUSES.reduce((sum, key) => sum + data.counts[key], 0);
  if (all === 0)
    return (
      <section>
        <p className="sub">まだ処理はありません。収集や予想を始めると、ここに出ます。</p>
      </section>
    );
  const filters = [
    { key: "", text: `すべて（${all}）` },
    ...STATUSES.map((key) => ({ key, text: `${key}（${data.counts[key]}）` })),
  ];
  return (
    <section>
      <h2>処理の状況</h2>
      <Choice
        label="状態で絞る"
        items={filters}
        selected={status}
        onSelect={(key) => onStatus(key as JobStatus | "")}
      />
      {data.items.length === 0 && <p className="sub">この状態の処理はありません。</p>}
      <DataTable headers={["処理", "状態", "登録", "更新", "進み具合", "操作"]}>
        {data.items.map((job: Job) => {
          const stopped = job.status === "失敗" || job.status === "枠切れ";
          const paid = job.payload.paid_usd;
          return (
            <tr key={job.id}>
              <td>{titleOf(job)}</td>
              <td>
                {job.status}
                {paid != null && `（追加請求 $${paid.toFixed(2)}）`}
              </td>
              <td>
                <time dateTime={job.created}>{dateTime(job.created)}</time>
              </td>
              <td>
                <time dateTime={job.updated}>{dateTime(job.updated)}</time>
              </td>
              <td className="w">
                {stopped ? (
                  <span className="err">{job.error}</span>
                ) : (
                  !HIDE_PROGRESS.includes(job.kind) && job.progress
                )}
              </td>
              <td>
                {job.status === "枠切れ" && !NOT_PAYABLE.includes(job.kind) && (
                  <PayButton job={job} ai={ai} onDone={reload} onError={onError} />
                )}
                {stopped && (
                  <button className="s" onClick={() => run(() => api(`/jobs/${job.id}/retry`, "POST"))}>
                    やり直す
                  </button>
                )}
              </td>
            </tr>
          );
        })}
      </DataTable>
      <Pager page={data.page} size={data.size} total={data.total} onPage={onPage} />
    </section>
  );
}
