import { japaneseDate } from "@/lib/format";
import type { ResultsStatus } from "@/lib/types";

/** 集めているところか */
const isCollecting = (status: ResultsStatus) =>
  status.job?.status === "待ち" || status.job?.status === "処理中";

function Progress({ status }: { status: ResultsStatus }) {
  const { job, races, results } = status;
  if (races === 0) return <p className="sub">この日のレースは、まだ集めていません。日付を選んでください。</p>;
  return (
    <>
      <p aria-live="polite">
        <b>
          {races}レース中、{results}レースの結果があります
        </b>
        {isCollecting(status) && `：結果を集めています（${job?.progress || "順番を待っています"}）`}
      </p>
      {job?.status === "失敗" && <p className="err">前回は集められませんでした：{job.error}</p>}
    </>
  );
}

interface Props {
  status: ResultsStatus;
  disabled: boolean;
  onCollect: () => void;
}

/** その日の結果をJRAから集めて、答え合わせをする */
export function ResultsSection({ status, disabled, onCollect }: Props) {
  const date = japaneseDate(status.date);
  const day = status.today ? `今日（${date}）` : date;
  return (
    <section>
      <h2>{day}の結果</h2>
      <Progress status={status} />
      <div className="row">
        <button disabled={disabled || status.races === 0 || isCollecting(status)} onClick={onCollect}>
          結果を集めて答え合わせをする
        </button>
      </div>
      <p className="sub">
        確定したレースだけを集めます。まだのレースがあれば、後でもう一度押してください。AIの枠は使いません。
      </p>
    </section>
  );
}
