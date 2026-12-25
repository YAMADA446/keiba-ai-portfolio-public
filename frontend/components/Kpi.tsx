import type { ReactNode } from "react";

export function Kpi({ items }: { items: [label: string, value: ReactNode][] }) {
  return (
    <div className="kpi">
      {items.map(([label, value]) => (
        <div key={label}>
          {label}
          <b>{value}</b>
        </div>
      ))}
    </div>
  );
}
