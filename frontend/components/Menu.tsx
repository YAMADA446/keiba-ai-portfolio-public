"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import { usePolling } from "@/lib/hooks";
import type { JobSummary } from "@/lib/types";
import { isCurrent } from "@/lib/url";

import { Mascot } from "./Mascot";

type Item = [href: string, text: string];

const MAIN: Item[] = [
  ["/", "レース一覧"],
  ["/cards", "出馬表"],
  ["/results", "レース結果"],
  ["/day", "1日の予想"],
  ["/review", "答え合わせ"],
  ["/video", "動画"],
];
const SETTINGS: Item[] = [
  ["/prompts", "プロンプト"],
  ["/youtube", "YouTube"],
  ["/ai", "AIアカウント"],
];

/** 画面の上のメニュー。今いる画面は、下線と aria-current で示す。狭い画面では2段にし、項目を横に流す */
export function Menu() {
  const path = usePathname();
  const strip = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // 狭い画面で、今いる画面の項目が隠れないようにする
    const box = strip.current;
    const item = box?.querySelector<HTMLElement>('[aria-current="page"]');
    if (box && item) box.scrollLeft = item.offsetLeft - (box.clientWidth - item.offsetWidth) / 2;
  }, [path]);
  const link = ([href, text]: Item) => (
    <Link key={href} href={href} aria-current={isCurrent(path, href) ? "page" : undefined}>
      {text}
    </Link>
  );
  return (
    <nav aria-label="メニュー">
      <b className="logo">
        <Mascot />
        競馬予想
      </b>
      <div className="strip" ref={strip}>
        {MAIN.map(link)}
        <span className="group">設定</span>
        {SETTINGS.map(link)}
      </div>
      <JobsLink current={isCurrent(path, "/jobs")} />
    </nav>
  );
}

/** 処理の状況。動いている仕事と、最近止まった仕事の件数を添える */
function JobsLink({ current }: { current: boolean }) {
  const [jobs, setJobs] = useState<JobSummary | null>(null);
  const load = useCallback(async () => {
    try {
      setJobs(await api<JobSummary>("/jobs/summary"));
    } catch {
      setJobs(null); // 件数が分からないときは出さない。理由は各画面に出る
    }
  }, []);
  usePolling(load, 10000);
  const counts = [
    jobs?.active ? `動作中${jobs.active}` : "",
    jobs?.stopped ? `停止${jobs.stopped}` : "",
  ].filter(Boolean);
  return (
    <Link
      href="/jobs"
      className="jobs"
      aria-current={current ? "page" : undefined}
      aria-label={`処理の状況${counts.length > 0 ? `（${counts.join("、")}）` : ""}`}
      title="停止は、24時間以内に失敗か枠切れで止まった処理の数です"
    >
      処理の状況
      {counts.map((text) => (
        <span key={text} className={text.startsWith("停止") ? "badge stopped" : "badge"}>
          {text}
        </span>
      ))}
    </Link>
  );
}
