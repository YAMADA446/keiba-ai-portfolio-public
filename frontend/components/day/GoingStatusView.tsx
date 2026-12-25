import { goingText } from "@/lib/format";
import type { GoingStatus } from "@/lib/types";

/** 発走前のレースの馬場と、取り直しの案内。発走前のレースがなければ何も出さない */
export function GoingStatusView({ going: { tracks, stale, job } }: { going: GoingStatus }) {
  if (tracks.length === 0) return null;
  const assumed = tracks.filter((track) => track.assumed).reduce((sum, track) => sum + track.races, 0);
  return (
    <div>
      <p className="sub">馬場：{tracks.map(goingText).join("、")}</p>
      {assumed > 0 && (
        <p>
          <b>{assumed}レースの馬場は、仮に「良」としています。</b>
          馬場の発表の後に（前日の夜に出ることもあります）、「馬場とオッズを取り直す」を押してください。
        </p>
      )}
      {stale > 0 && (
        <p>
          <b>{stale}レースは、今と違う馬場で採点しています。</b>
          「馬場とオッズを取り直す」を押すと採点し直します。
        </p>
      )}
      {job?.status === "失敗" && <p className="err">馬場の取り直し：{job.error}</p>}
    </div>
  );
}
