import { Components } from "react-markdown";
import { WORKSPACE_CITATION_REGEX, resolveCitationSource, truncateFilename, timestampToSeconds } from "./citations";
import { TIMESTAMP_REGEX, displayTimestamp } from "./timestamps";
import type { Source } from "./types";

/** Workspace answers: citations carry a per-answer video label resolved against that answer's sources. */
export interface WorkspaceCitationContext {
  sources: Source[] | undefined;
  onCitation: (source: Source, seconds: number) => void;
}

function isHttpUrl(href: string | undefined): href is string {
  if (!href) return false;
  try {
    const { protocol } = new URL(href);
    return protocol === "http:" || protocol === "https:";
  } catch {
    return false;
  }
}

export const SECTION_ICONS: Record<string, string> = {
  "person comparison": "user",
  "key analysis": "magnifying-glass",
  analysis: "magnifying-glass",
  "visual observations": "eye",
  visual: "eye",
  summary: "document-text",
  context: "information-circle",
  speaker: "user",
  timeline: "clock",
  audio: "speaker-wave",
};

export function getSectionIcon(heading: string): React.ReactNode {
  const lower = heading.toLowerCase();
  for (const [key, icon] of Object.entries(SECTION_ICONS)) {
    if (lower.includes(key)) {
      const iconMap: Record<string, React.ReactNode> = {
        "magnifying-glass": (
          <svg
            className="w-4 h-4"
            style={{ color: "var(--text-tertiary)" }}
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={1.5}
              d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"
            />
          </svg>
        ),
        eye: (
          <svg
            className="w-4 h-4"
            style={{ color: "var(--text-tertiary)" }}
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={1.5}
              d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"
            />
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={1.5}
              d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"
            />
          </svg>
        ),
        "document-text": (
          <svg
            className="w-4 h-4"
            style={{ color: "var(--text-tertiary)" }}
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={1.5}
              d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
            />
          </svg>
        ),
        "information-circle": (
          <svg
            className="w-4 h-4"
            style={{ color: "var(--text-tertiary)" }}
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={1.5}
              d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
            />
          </svg>
        ),
        user: (
          <svg
            className="w-4 h-4"
            style={{ color: "var(--text-tertiary)" }}
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={1.5}
              d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z"
            />
          </svg>
        ),
        clock: (
          <svg
            className="w-4 h-4"
            style={{ color: "var(--text-tertiary)" }}
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={1.5}
              d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"
            />
          </svg>
        ),
        "speaker-wave": (
          <svg
            className="w-4 h-4"
            style={{ color: "var(--text-tertiary)" }}
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={1.5}
              d="M15.536 8.464a5 5 0 010 7.072m2.828-9.9a9 9 0 010 12.728M5.586 15H4a1 1 0 01-1-1v-4a1 1 0 011-1h1.586l4.707-4.707C10.923 3.663 12 4.109 12 5v14c0 .891-1.077 1.337-1.707.707L5.586 15z"
            />
          </svg>
        ),
      };
      return iconMap[icon] || null;
    }
  }
  return null;
}

export function renderWithTimestamps(
  text: string,
  onTimestampClick?: (ts: string) => void,
): React.ReactNode[] {
  const parts: React.ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  const regex = new RegExp(TIMESTAMP_REGEX.source, "g");

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index));
    }
    const startTs = match[1];
    const endTs = match[2];
    const label = endTs
      ? `${displayTimestamp(startTs)} - ${displayTimestamp(endTs)}`
      : displayTimestamp(startTs);
    parts.push(
      <button
        key={`ts-${match.index}`}
        type="button"
        onClick={() => onTimestampClick?.(startTs)}
        className="tc mx-0.5"
        title={`Jump to ${displayTimestamp(startTs)}`}
      >
        {label}
      </button>,
    );
    lastIndex = regex.lastIndex;
  }
  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }
  return parts;
}

/**
 * Workspace text: only labelled citations ([V2 00:12:30]) that resolve are clickable. A bare
 * [00:12:30] is ambiguous across videos and an unknown label has no video, so both stay text.
 */
export function renderWithWorkspaceCitations(text: string, workspace: WorkspaceCitationContext): React.ReactNode[] {
  const parts: React.ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  const regex = new RegExp(WORKSPACE_CITATION_REGEX.source, "g");

  while ((match = regex.exec(text)) !== null) {
    const [whole, label, startTs, endTs] = match;
    const source = resolveCitationSource(label, workspace.sources);
    if (!source) continue;
    if (match.index > lastIndex) parts.push(text.slice(lastIndex, match.index));
    const time = endTs ? `${displayTimestamp(startTs)} - ${displayTimestamp(endTs)}` : displayTimestamp(startTs);
    const name = truncateFilename(source.filename ?? label);
    parts.push(
      <button
        key={`cite-${match.index}`}
        type="button"
        onClick={() => workspace.onCitation(source, timestampToSeconds(startTs))}
        className="tc mx-0.5"
        title={`Open ${source.filename ?? label} at ${displayTimestamp(startTs)}`}
      >
        {`${name} ${time}`}
      </button>,
    );
    lastIndex = match.index + whole.length;
  }
  if (lastIndex < text.length) parts.push(text.slice(lastIndex));
  return parts;
}

export function processChildren(
  children: React.ReactNode,
  onTimestampClick?: (ts: string) => void,
  workspace?: WorkspaceCitationContext,
): React.ReactNode {
  const render = (text: string) =>
    workspace ? renderWithWorkspaceCitations(text, workspace) : renderWithTimestamps(text, onTimestampClick);
  if (typeof children === "string") {
    return render(children);
  }
  if (Array.isArray(children)) {
    return children.map((child, i) =>
      typeof child === "string" ? (
        <span key={i}>{render(child)}</span>
      ) : (
        child
      ),
    );
  }
  return children;
}

export function buildMarkdownComponents(
  onTimestampClick?: (ts: string) => void,
  workspace?: WorkspaceCitationContext,
): Components {
  return {
    // Never load remote images from model output: show the alt text only.
    img({ alt }) {
      return <>{alt ?? ""}</>;
    },
    h2({ children }) {
      const text = typeof children === "string" ? children : String(children);
      const icon = getSectionIcon(text);
      return (
        <h2
          className="flex items-center gap-1.5 text-[13.5px] font-semibold mt-3.5 mb-1.5 pb-1 border-b"
          style={{ color: "var(--text-primary)", borderColor: "var(--border-subtle)" }}
        >
          {icon}
          <span>{children}</span>
        </h2>
      );
    },
    h3({ children }) {
      return (
        <h3 className="text-[13px] font-semibold mt-2.5 mb-1" style={{ color: "var(--text-primary)" }}>
          {children}
        </h3>
      );
    },
    p({ children }) {
      return (
        <p className="text-[13.5px] my-1.5 leading-relaxed first:mt-0 last:mb-0" style={{ color: "var(--text-primary)" }}>
          {processChildren(children, onTimestampClick, workspace)}
        </p>
      );
    },
    ul({ children }) {
      return (
        <ul className="my-1.5 pl-4 space-y-1 list-disc" style={{ color: "var(--text-primary)" }}>
          {children}
        </ul>
      );
    },
    ol({ children }) {
      return (
        <ol className="my-1.5 pl-4 space-y-1 list-decimal" style={{ color: "var(--text-primary)" }}>
          {children}
        </ol>
      );
    },
    li({ children }) {
      return (
        <li className="text-[13.5px] leading-relaxed" style={{ color: "var(--text-primary)" }}>
          {processChildren(children, onTimestampClick, workspace)}
        </li>
      );
    },
    blockquote({ children }) {
      return (
        <blockquote
          className="border-l-2 px-3 py-1.5 my-2.5 not-italic rounded-r"
          style={{ borderLeftColor: "var(--accent)", background: "var(--bg-subtle)", color: "var(--text-secondary)" }}
        >
          {children}
        </blockquote>
      );
    },
    code({ children, className }) {
      const isBlock = Boolean(className);
      if (isBlock) {
        return <code className={`${className} mono text-xs`}>{children}</code>;
      }
      return (
        <code
          className="mono text-[12px] px-1 py-0.5 rounded"
          style={{ background: "var(--bg-subtle)", color: "var(--text-primary)" }}
        >
          {children}
        </code>
      );
    },
    pre({ children }) {
      return (
        <pre
          className="my-2 p-2.5 rounded-md overflow-x-auto text-xs border"
          style={{ background: "var(--bg-subtle)", borderColor: "var(--border-subtle)", color: "var(--text-primary)" }}
        >
          {children}
        </pre>
      );
    },
    a({ children, href }) {
      if (workspace || !isHttpUrl(href)) return <>{children}</>;
      return (
        <a
          href={href}
          target="_blank"
          rel="noreferrer"
          className="underline underline-offset-2 transition-colors"
          style={{ color: "var(--accent)" }}
        >
          {children}
        </a>
      );
    },
    strong({ children }) {
      return (
        <strong className="font-semibold" style={{ color: "var(--text-primary)" }}>{children}</strong>
      );
    },
  };
}
