/** キャラクター「ハロン」。絵は public/mascot/ に表情ごとに置く（設定と足し方は docs/mascot.md） */
export const MOODS = ["normal", "think", "happy"] as const;
export type Mood = (typeof MOODS)[number];

export function Mascot({ size = 40, mood = "normal" }: { size?: number; mood?: Mood }) {
  return (
    // eslint-disable-next-line @next/next/no-img-element -- 小さな飾りなので、画像の最適化はいらない
    <img
      className="avatar"
      src={`/mascot/${mood}.svg`}
      alt=""
      width={size}
      height={size}
      style={{ width: size, height: size }}
    />
  );
}
