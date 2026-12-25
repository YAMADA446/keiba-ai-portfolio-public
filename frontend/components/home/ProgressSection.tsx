"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { api } from "@/lib/api";
import { japaneseDate } from "@/lib/format";
import type { Run } from "@/lib/hooks";
import type { DayProgress, StepState } from "@/lib/types";

const STATE_CLASS: Partial<Record<StepState, string>> = {
  完了: "done",
  進行中: "moving",
  次にすること: "next",
  停止: "stopped",
};

interface Guide {
  text: string;
  /** 次に押すもの。待つだけのときは出さない */
  button?: ReactNode;
}

/** 次にすることの文と、押すもの。ここで動き出すのは、AIも料金も使わない「結果を集める」だけ。ほかは画面を開く */
function guideOf(day: DayProgress, collect: () => void, busy: boolean): Guide {
  const link = (href: string, text: string) => (
    <Link className="button" href={href}>
      {text}
    </Link>
  );
  const plan = `/day?plan=${day.plan_id}`;
  const videos = `/video?plan=${day.plan_id}`;
  switch (day.next) {
    case "predict":
      return {
        text: "条件を選んで、予想を始めます。",
        button: link(`/day?date=${day.date}`, "1日の予想を開く"),
      };
    case "working":
      return { text: day.message || "処理が動いています。終わるまで待ってください。" };
    case "resume":
      return { text: day.message || "予想が止まっています。", button: link(plan, "止まった予想を開く") };
    case "lock":
      return {
        text: "予想が終わりました。買い目を確かめて確定します。",
        button: link(plan, "買い目を確かめる"),
      };
    case "preview":
      return {
        text: "買い目を確定しました。予想の動画を作れます（作らなくてもかまいません）。",
        button: link(videos, "動画の画面を開く"),
      };
    case "wait":
      return {
        text: `レースが終わるのを待ちます${day.last_start ? `（最後の発走は${day.last_start}）` : ""}。`,
      };
    case "results":
      return {
        text: "レースが終わりました。結果をJRAから集めます（AIの枠は使いません）。",
        button: (
          <button disabled={busy} onClick={collect}>
            結果を集める
          </button>
        ),
      };
    case "video":
      return {
        text: "結果がそろいました。結果の入った動画を作れます。",
        button: link(videos, "動画の画面を開く"),
      };
    case "review":
      return {
        text: "この日の作業は終わりました。",
        button: link(`/review?date=${day.date}`, "答え合わせを見る"),
      };
  }
}

/** 開催日の進み具合と、次に押すボタン1つ */
export function ProgressSection({ day, run, busy }: { day: DayProgress; run: Run; busy: boolean }) {
  const guide = guideOf(day, () => void run(() => api("/days/results", "POST", { date: day.date })), busy);
  return (
    <section>
      <h2>
        {day.when}（{japaneseDate(day.date)}）の進み具合
      </h2>
      <ol className="steps">
        {day.steps.map((step) => (
          <li key={step.label} className={STATE_CLASS[step.state]}>
            <b>{step.label}</b>
            <span className="state">
              {step.state === "完了" && "✓ "}
              {step.state}
            </span>
            {step.detail && <span className="sub">{step.detail}</span>}
          </li>
        ))}
      </ol>
      <div className="guide">
        <p aria-live="polite">{guide.text}</p>
        {guide.button}
      </div>
    </section>
  );
}
