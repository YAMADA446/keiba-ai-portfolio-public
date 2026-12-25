import Link from "next/link";

import type { AiStatus } from "@/lib/types";

/** AIが使えないときだけ出す知らせ。休止中のAIと、利用者が接続を解除したAIは、知らせない */
export function AiNotice({ ai }: { ai: AiStatus | null }) {
  if (!ai) return null;
  if (!ai.alive)
    return (
      <p className="err">
        AIの橋渡しが動いていません。収集と答え合わせは使えます。予想するときは、ターミナルで ./start.sh
        を実行してください。
      </p>
    );
  const stopped = ai.providers.filter(
    (provider) => provider.problem && !provider.paused && provider.connected,
  );
  if (stopped.length === 0) return null;
  return (
    <p className="err">
      {stopped.map((provider) => `${provider.name}：${provider.problem}`).join("／")}{" "}
      <Link href="/ai">AIアカウントを確かめる</Link>
    </p>
  );
}
