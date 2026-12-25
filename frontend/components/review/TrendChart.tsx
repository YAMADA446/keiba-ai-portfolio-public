"use client";

import { type KeyboardEvent, type PointerEvent, useEffect, useRef, useState } from "react";

import { labelIndexes, yenTicks } from "@/lib/chart";
import { japaneseDate, signedYen, yen } from "@/lib/format";
import type { TrendDay } from "@/lib/types";

const HEIGHT = 240;
const TOP = 16;
const BOTTOM = 28; // 日付を書く所
const LEFT = 88; // 金額を書く所
const RIGHT = 24;
const DATE_WIDTH = 56;

const monthDay = (date: string) => `${Number(date.slice(5, 7))}/${Number(date.slice(8))}`;

/** 累計の折れ線。なぞるか、左右の矢印キーで日を選ぶと、上にその日の数字を出す。同じ数字は下の表にもある */
export function TrendChart({ days, name }: { days: TrendDay[]; name: string }) {
  const frame = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [picked, setPicked] = useState<number | null>(null);
  useEffect(() => {
    if (!frame.current) return;
    // 文字の大きさを変えないよう、画面の幅に合わせて描き直す。閉じたタブの中では幅が0
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(frame.current);
    return () => observer.disconnect();
  }, []);

  const last = days.length - 1;
  const index = Math.min(picked ?? last, last);
  const day = days[index];
  const ticks = yenTicks(days.map((x) => x.cumulative));
  const [low, high] = [ticks[0], ticks[ticks.length - 1]];
  const plot = Math.max(width - LEFT - RIGHT, 1);
  const x = (n: number) => LEFT + (last === 0 ? plot / 2 : (plot * n) / last);
  const y = (amount: number) => TOP + ((high - amount) / (high - low)) * (HEIGHT - TOP - BOTTOM);

  const point = (event: PointerEvent<SVGSVGElement>) => {
    const at = event.clientX - event.currentTarget.getBoundingClientRect().left - LEFT;
    setPicked(Math.min(last, Math.max(0, Math.round((at / plot) * last))));
  };
  const move = (event: KeyboardEvent) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    setPicked(Math.min(last, Math.max(0, index + step)));
  };

  return (
    <div className="trend" ref={frame}>
      <p className="readout" aria-live="polite">
        {japaneseDate(day.date)}まで <b>{signedYen(day.cumulative)}</b>
        <span className="sub">
          この日 {signedYen(day.profit)}
          {day.waiting > 0 && `（結果待ち ${day.waiting}件）`}
        </span>
      </p>
      {width > 0 && (
        <svg
          width={width}
          height={HEIGHT}
          role="img"
          aria-label={`${name}の累計の収支。${days.length}日分で${signedYen(days[last].cumulative)}。左右の矢印キーで日を選べます`}
          tabIndex={0}
          onPointerMove={point}
          onPointerDown={point}
          onPointerLeave={() => setPicked(null)}
          onKeyDown={move}
          onBlur={() => setPicked(null)}
        >
          {ticks.map((tick) => (
            <g key={tick}>
              <line
                className={tick === 0 ? "zero" : "grid"}
                x1={LEFT}
                x2={width - RIGHT}
                y1={y(tick)}
                y2={y(tick)}
              />
              <text x={LEFT - 8} y={y(tick)} textAnchor="end" dominantBaseline="middle">
                {yen(tick)}
              </text>
            </g>
          ))}
          {labelIndexes(days.length, Math.floor(plot / DATE_WIDTH)).map((n) => (
            <text key={days[n].date} x={x(n)} y={HEIGHT - 8} textAnchor="middle">
              {monthDay(days[n].date)}
            </text>
          ))}
          <line className="cross" x1={x(index)} x2={x(index)} y1={TOP} y2={HEIGHT - BOTTOM} />
          <polyline points={days.map((d, n) => `${x(n)},${y(d.cumulative)}`).join(" ")} />
          <circle cx={x(index)} cy={y(day.cumulative)} r={5} />
        </svg>
      )}
    </div>
  );
}
