"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import type { Run } from "@/lib/hooks";
import type { VideoAssets, VideoLayout } from "@/lib/types";

import { DataTable } from "../DataTable";
import { LayoutForm } from "./LayoutForm";

/** レイアウトの一覧と、選んだ1つを直す欄 */
export function LayoutSection({
  layouts,
  assets,
  run,
  busy,
}: {
  layouts: VideoLayout[];
  assets: VideoAssets;
  run: Run;
  busy: boolean;
}) {
  const [chosen, setChosen] = useState<number | null | undefined>(undefined); // まだ選んでいなければ undefined
  const opened = layouts.find((x) => x.id === chosen) ?? layouts.find((x) => x.active) ?? layouts[0];

  const remove = (item: VideoLayout) => {
    const after = item.active ? "使用中なので、次の動画から「標準」に戻ります。" : "";
    if (!confirm(`レイアウト「${item.name}」を消します。${after}よろしいですか？`)) return;
    void run(async () => {
      await api(`/video-layouts/${item.id}`, "DELETE");
      setChosen(undefined);
    });
  };

  return (
    <>
      <section>
        <h2>レイアウトの一覧</h2>
        <DataTable headers={["名前", "状態", "操作"]}>
          {layouts.map((item) => (
            <tr key={item.id ?? "standard"}>
              <td className="w">{item.name}</td>
              <td>{item.active ? <b>使用中</b> : "—"}</td>
              <td>
                <span className="actions">
                  <button
                    className="s small"
                    aria-pressed={item === opened}
                    aria-label={`「${item.name}」を開く`}
                    onClick={() => setChosen(item.id)}
                  >
                    {item === opened ? "✓ 開いています" : "開く"}
                  </button>
                  {!item.active && (
                    <button
                      className="s small"
                      disabled={busy}
                      aria-label={`「${item.name}」を使う`}
                      onClick={() => void run(() => api("/video-layouts/use", "POST", { id: item.id }))}
                    >
                      使う
                    </button>
                  )}
                  {item.id !== null && (
                    <button
                      className="s small"
                      disabled={busy}
                      aria-label={`「${item.name}」を消す`}
                      onClick={() => remove(item)}
                    >
                      消す
                    </button>
                  )}
                </span>
              </td>
            </tr>
          ))}
        </DataTable>
      </section>
      <LayoutForm
        key={`${opened.id}-${JSON.stringify(opened.settings)}-${opened.name}`}
        layout={opened}
        names={layouts.map((x) => x.name)}
        look={[...assets.characters, assets.background].map((x) => x.version).join()}
        run={run}
        busy={busy}
        onSaved={setChosen}
      />
    </>
  );
}
