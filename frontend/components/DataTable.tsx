import type { ReactNode } from "react";

/** 横に長い表。狭い画面では、表の中だけを横に動かす */
export function DataTable({ headers, children }: { headers?: string[]; children: ReactNode }) {
  return (
    <div className="scroll">
      <table>
        {headers && (
          <thead>
            <tr>
              {headers.map((header) => (
                <th key={header}>{header}</th>
              ))}
            </tr>
          </thead>
        )}
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
