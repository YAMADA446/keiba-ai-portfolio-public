"use client";

import { type KeyboardEvent, type ReactNode, useId, useRef } from "react";

interface TabsProps<T extends string> {
  label: string;
  items: { key: T; text: string; body: ReactNode }[];
  selected: T;
  onSelect: (key: T) => void;
}

/** タブで中身を切り替える。左右の矢印キーでも動く。
 * 隠れたタブの中身も残すので、開いたプレビューなどは切り替えても消えない */
export function Tabs<T extends string>({ label, items, selected, onSelect }: TabsProps<T>) {
  const id = useId();
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const move = (event: KeyboardEvent, index: number) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = (index + step + items.length) % items.length;
    onSelect(items[next].key);
    buttons.current[next]?.focus();
  };
  return (
    <>
      <div className="tabs" role="tablist" aria-label={label}>
        {items.map((item, index) => {
          const on = item.key === selected;
          return (
            <button
              key={item.key}
              ref={(element) => {
                buttons.current[index] = element;
              }}
              type="button"
              role="tab"
              id={`${id}-tab-${index}`}
              className="s"
              aria-selected={on}
              aria-controls={`${id}-panel-${index}`}
              tabIndex={on ? 0 : -1}
              onClick={() => onSelect(item.key)}
              onKeyDown={(event) => move(event, index)}
            >
              {on && "✓ "}
              {item.text}
            </button>
          );
        })}
      </div>
      {items.map((item, index) => (
        <div
          key={item.key}
          role="tabpanel"
          id={`${id}-panel-${index}`}
          aria-labelledby={`${id}-tab-${index}`}
          hidden={item.key !== selected}
        >
          {item.body}
        </div>
      ))}
    </>
  );
}
