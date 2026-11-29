import { useId } from "react";
import type { ToolCallChip } from "./types";

export function ToolCallChips({ calls }: { calls: ToolCallChip[] }) {
  const labelId = useId();
  return (
    <div
      className="px-3 py-2 rounded-lg text-xs flex items-start gap-2 border"
      style={{ background: "var(--bg-overlay)", borderColor: "var(--border-subtle)", color: "var(--text-secondary)" }}
    >
      <svg className="w-4 h-4 flex-shrink-0 mt-px" style={{ color: "var(--accent)" }} fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-4.35-4.35M11 18a7 7 0 100-14 7 7 0 000 14z" />
      </svg>
      <div className="min-w-0">
        <span id={labelId} className="font-medium" style={{ color: "var(--text-primary)" }}>
          Looked at:
        </span>
        <ul aria-labelledby={labelId} className="mt-1 flex flex-wrap gap-1">
          {calls.map((call, index) => (
            <li
              key={`${call.name}-${index}`}
              className="rounded-full px-2 py-0.5"
              style={{ background: "var(--accent-dim)", color: "var(--accent)" }}
            >
              {call.label}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
