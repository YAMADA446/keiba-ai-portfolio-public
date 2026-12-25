"use client";

import { Suspense, useCallback, useState } from "react";

import { ErrorMessage } from "@/components/ErrorMessage";
import { AccuracySection } from "@/components/review/AccuracySection";
import { LockedSection } from "@/components/review/LockedSection";
import { MethodTable } from "@/components/review/MethodTable";
import { MoneySection } from "@/components/review/MoneySection";
import { PickCompareTable } from "@/components/review/PickCompareTable";
import { PickStatsTable } from "@/components/review/PickStatsTable";
import { RaceRows } from "@/components/review/RaceRows";
import { ResultsSection } from "@/components/review/ResultsSection";
import { ShapeTable } from "@/components/review/ShapeTable";
import { ReviseSection } from "@/components/review/ReviseSection";
import { TrendSection } from "@/components/review/TrendSection";
import { YearlySection } from "@/components/review/YearlySection";
import { Tabs } from "@/components/Tabs";
import { api, messageOf } from "@/lib/api";
import { useAction, useFetched, usePolling, useQuery, useRaceDay } from "@/lib/hooks";
import type {
  AiStatus,
  ModelListing,
  PickCompare,
  PickStats,
  ResultsStatus,
  ReviewData,
  Revisions,
  Trend,
  Yearly,
} from "@/lib/types";
import { ALL_DAYS, reviewDate, reviewTab } from "@/lib/url";

export default function ReviewPage() {
  return (
    <Suspense>
      <ReviewBody />
    </Suspense>
  );
}

function ReviewBody() {
  const { query, change } = useQuery();
  const [latest] = useRaceDay();
  // 選んだ日はURLに残す。空なら全期間。選ぶまでは直前の開催日
  const date = reviewDate(query.get("date"), latest);
  const setDate = (next: string) => change("replace", { date: next || ALL_DAYS });
  const [loadError, setLoadError] = useState("");
  const [revisions, setRevisions] = useState<Revisions | null>(null);
  const [results, setResults] = useState<ResultsStatus | null>(null);
  const [ai, setAi] = useState<AiStatus | null>(null);

  // 結果を集める仕事と、プロンプトを直す仕事の状態を、定期的に読み直す
  const load = useCallback(async () => {
    if (date === null) return;
    try {
      const [next, health, nextResults] = await Promise.all([
        api<Revisions>("/revisions"),
        api<{ ai: AiStatus }>("/health"),
        api<ResultsStatus>(date ? `/days/results?date=${date}` : "/days/results"),
      ]);
      setResults(nextResults);
      setRevisions(next);
      setAi(health.ai);
      setLoadError("");
    } catch (e) {
      setLoadError(messageOf(e));
    }
  }, [date]);
  usePolling(load, 4000);
  const { run, busy, error: actionError } = useAction(load);

  const collect = (day: string) =>
    run(async () => {
      await api("/days/results", "POST", { date: day });
      setDate(day); // 集めた日の答え合わせを開く
    });

  // 結果が増えたら、答え合わせを読み直す
  const collected = `${results?.results}/${results?.job?.status}`;
  const reviewPath = date ? `/review?date=${date}` : "/review";
  const review = useFetched<ReviewData>(date === null ? null : reviewPath, collected);
  const trend = useFetched<Trend>("/review/trend", collected);
  const yearly = useFetched<Yearly>("/review/yearly", collected);
  const stats = useFetched<PickStats>("/picks/stats", collected);
  const compare = useFetched<PickCompare>("/picks/compare", collected);
  const listing = useFetched<ModelListing>("/ai/models");
  const { data } = review;
  const error = [
    actionError,
    loadError,
    review.error,
    trend.error,
    yearly.error,
    stats.error,
    compare.error,
    listing.error,
  ].find(Boolean);

  return (
    <>
      <h1>答え合わせ</h1>
      <ErrorMessage message={error ?? ""} />
      <div className="row">
        <label>
          日付（空なら全期間）
          <input type="date" value={date ?? ""} onChange={(e) => setDate(e.target.value)} />
        </label>
        {date && (
          <button className="s" onClick={() => setDate("")}>
            全期間を見る
          </button>
        )}
        {date && <a href={`/api/review.md?date=${date}`}>Markdownで保存</a>}
      </div>
      {results && (
        <ResultsSection
          status={results}
          disabled={busy || (!!date && date !== results.date)}
          onCollect={() => collect(results.date)}
        />
      )}
      <Tabs
        label="答え合わせの中身"
        selected={reviewTab(query.get("tab"))}
        onSelect={(tab) => change("replace", { tab })}
        items={[
          {
            key: "money",
            text: "成績",
            body: (
              <>
                {data && <LockedSection data={data.locked} />}
                {yearly.data && <YearlySection data={yearly.data} />}
                {trend.data && <TrendSection trend={trend.data} />}
                {data && (
                  <>
                    <MoneySection title="実際に買った分" totals={data.actual} />
                    <MoneySection
                      title="全レースの3連単を、提案どおり買った場合（参考）"
                      totals={data.proposed}
                      note="予算で見送ったレースも、買ったことにして計算します。WIN5は入りません。確定した買い目の成績ではありません。"
                    />
                    <RaceRows rows={data.rows} />
                  </>
                )}
              </>
            ),
          },
          {
            key: "score",
            text: "採点の当たり具合",
            body: data && (
              <>
                <AccuracySection data={data.accuracy} />
                <MethodTable title="どれがよく当たるか（予想した全レース）" rows={data.compare} />
                <MethodTable
                  title={`同じレースだけで比べる（${data.common_races}レース）`}
                  rows={data.compare_common}
                />
              </>
            ),
          },
          {
            key: "bets",
            text: "買い方・レース選び",
            body: (
              <>
                {data && <ShapeTable data={data.shapes} />}
                {compare.data && <PickCompareTable data={compare.data} />}
                {stats.data && <PickStatsTable stats={stats.data} />}
              </>
            ),
          },
          {
            key: "revise",
            text: "プロンプトを直す",
            body: data && (
              <ReviseSection
                date={date ?? ""}
                revisions={revisions}
                ai={ai}
                models={listing.data}
                run={run}
                busy={busy}
              />
            ),
          },
        ]}
      />
    </>
  );
}
