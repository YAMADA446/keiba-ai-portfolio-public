"use client";

interface ChoiceProps {
  label: string;
  items: { key: string; text: string }[];
  selected: string;
  onSelect: (key: string) => void;
}

/** 選ぶボタンの並び。選んでいるものは「✓」と aria-pressed でも示す */
export function Choice({ label, items, selected, onSelect }: ChoiceProps) {
  return (
    <div className="row" role="group" aria-label={label}>
      <span className="sub">{label}</span>
      {items.map((item) => {
        const on = item.key === selected;
        return (
          <button
            key={item.key}
            type="button"
            className="s"
            aria-pressed={on}
            onClick={() => onSelect(item.key)}
          >
            {on && "✓ "}
            {item.text}
          </button>
        );
      })}
    </div>
  );
}
