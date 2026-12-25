"use client";

import Link from "next/link";
import { Suspense, useCallback, useState } from "react";

import { ErrorMessage } from "@/components/ErrorMessage";
import { Tabs } from "@/components/Tabs";
import { AssetSection } from "@/components/video/AssetSection";
import { LayoutSection } from "@/components/video/LayoutSection";
import { ReadingSection } from "@/components/video/ReadingSection";
import { SoundSection } from "@/components/video/SoundSection";
import { api, messageOf } from "@/lib/api";
import { useAction, usePolling, useQuery } from "@/lib/hooks";
import type { VideoAssets, VideoLayout, VideoReading, VideoSound, VoicevoxStatus } from "@/lib/types";
import { videoTab } from "@/lib/url";

/** 動画の設定。読み方・声とBGM・素材・レイアウトを決める（ADR 0021・0023） */
export default function VideoSettingsPage() {
  return (
    <Suspense>
      <Settings />
    </Suspense>
  );
}

function Settings() {
  const { query, change } = useQuery();
  const [readings, setReadings] = useState<VideoReading[] | null>(null);
  const [assets, setAssets] = useState<VideoAssets | null>(null);
  const [layouts, setLayouts] = useState<VideoLayout[] | null>(null);
  const [sound, setSound] = useState<VideoSound | null>(null);
  const [voice, setVoice] = useState<VoicevoxStatus | null>(null);
  const [loadError, setLoadError] = useState("");

  const load = useCallback(async () => {
    try {
      const [nextReadings, nextAssets, nextLayouts, nextSound, nextVoice] = await Promise.all([
        api<VideoReading[]>("/video-readings"),
        api<VideoAssets>("/video-assets"),
        api<VideoLayout[]>("/video-layouts"),
        api<VideoSound>("/video-sound"),
        api<VoicevoxStatus>("/voicevox"),
      ]);
      setReadings(nextReadings);
      setAssets(nextAssets);
      setLayouts(nextLayouts);
      setSound(nextSound);
      setVoice(nextVoice);
      setLoadError("");
    } catch (e) {
      setLoadError(messageOf(e));
    }
  }, []);
  usePolling(load, 10000);
  const { run, busy, error } = useAction(load);

  return (
    <>
      <p>
        <Link href="/video">← 動画の画面へ戻る</Link>
      </p>
      <h1>動画の設定</h1>
      <p className="sub">
        これから作る動画に使います。できあがった動画は変わりません。変えた設定を前の動画にも使うときは、動画の詳細の画面で「動画だけ作り直す」を押します。
      </p>
      <ErrorMessage message={error || loadError} />
      <Tabs
        label="動画の設定の種類"
        selected={videoTab(query.get("tab"))}
        onSelect={(tab) => change("replace", { tab })}
        items={[
          {
            key: "readings",
            text: "読み方",
            body: readings && <ReadingSection readings={readings} voice={voice} run={run} busy={busy} />,
          },
          {
            key: "sound",
            text: "声とBGM",
            body: sound && assets && (
              <SoundSection
                key={JSON.stringify(sound.settings)}
                sound={sound}
                songs={assets.bgm}
                run={run}
                busy={busy}
              />
            ),
          },
          {
            key: "assets",
            text: "素材",
            body: assets && <AssetSection assets={assets} run={run} busy={busy} />,
          },
          {
            key: "layouts",
            text: "レイアウト",
            body: layouts && assets && (
              <LayoutSection layouts={layouts} assets={assets} run={run} busy={busy} />
            ),
          },
        ]}
      />
    </>
  );
}
