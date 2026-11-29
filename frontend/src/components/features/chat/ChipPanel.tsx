import { useId, type ReactNode } from "react";

export const SEARCH_ICON = "M21 21l-4.35-4.35M11 18a7 7 0 100-14 7 7 0 000 14z";
export const SHIELD_CHECK_ICON =
  "M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z";

interface ChipPanelProps {
  iconPath: string;
  heading: string;
  chips: string[];
  fallback?: ReactNode;
}

export function ChipPanel({ iconPath, heading, chips, fallback }: ChipPanelProps) {
  const headingId = useId();
  return (
    <div
      className="px-3 py-2 rounded-lg text-xs flex items-start gap-2 border"
      style={{ background: "var(--bg-overlay)", borderColor: "var(--border-subtle)", color: "var(--text-secondary)" }}
    >
      <svg className="w-4 h-4 flex-shrink-0 mt-px" style={{ color: "var(--accent)" }} fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d={iconPath} />
      </svg>
      <div className="min-w-0">
        <span id={headingId} className="font-medium" style={{ color: "var(--text-primary)" }}>
          {heading}
        </span>
        {chips.length > 0 ? (
          <ul aria-labelledby={headingId} className="mt-1 flex flex-wrap gap-1">
            {chips.map((chip, index) => (
              <li
                key={`${index}-${chip}`}
                className="rounded-full px-2 py-0.5"
                style={{ background: "var(--accent-dim)", color: "var(--accent)" }}
              >
                {chip}
              </li>
            ))}
          </ul>
        ) : (
          fallback
        )}
      </div>
    </div>
  );
}
