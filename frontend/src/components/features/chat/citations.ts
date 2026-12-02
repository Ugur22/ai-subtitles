import type { Message, Source, WorkspaceCoverage } from "./types";

const TS = String.raw`\d{1,2}:\d{2}:\d{2}(?:\.\d{1,3})?`;

/**
 * Workspace citation: [V2 00:12:30] or [V2 00:12:30 - 00:12:45], with the same dash
 * and fractional-second tolerance as TIMESTAMP_REGEX. The label is per answer.
 */
export const WORKSPACE_CITATION_REGEX = new RegExp(
  `\\[(V\\d{1,3})\\s+(${TS})(?:\\s*[-–—]\\s*(${TS}))?\\]`,
  "g",
);

export function timestampToSeconds(ts: string): number {
  const [h, m, s] = ts.split(":");
  return Number(h) * 3600 + Number(m) * 60 + Number(s);
}

/** Resolves a citation label only against the sources of the message that cites it. */
export function resolveCitationSource(label: string, sources: Source[] | undefined): Source | undefined {
  return sources?.find((source) => source.video_label === label);
}

export function truncateFilename(name: string, maxLength = 24): string {
  return name.length > maxLength ? `${name.slice(0, maxLength - 1)}…` : name;
}

/**
 * Labels are reassigned on every answer, so earlier assistant turns are sent back with
 * the filename in place of the label: [V2 00:12:30] becomes [talk.mp4 00:12:30].
 */
export function rewriteCitationsForHistory(content: string, sources: Source[] | undefined): string {
  return content.replace(WORKSPACE_CITATION_REGEX, (whole, label: string, start: string, end?: string) => {
    const source = resolveCitationSource(label, sources);
    if (!source?.filename) return whole;
    return `[${source.filename} ${start}${end ? ` - ${end}` : ""}]`;
  });
}

export function withWorkspaceHistoryCitations(messages: Message[]): Message[] {
  return messages.map((message) =>
    message.role === "assistant"
      ? { ...message, content: rewriteCitationsForHistory(message.content, message.sources) }
      : message);
}

export type CitationJump =
  | { kind: "seek"; seconds: number }
  | { kind: "navigate"; jobId: string; seconds: number }
  | { kind: "none" };

/** Same video as the open one: seek in place. Otherwise open the cited job at that time. */
export function decideCitationJump(source: Source, seconds: number, openVideoHash: string | null): CitationJump {
  if (source.video_hash && source.video_hash === openVideoHash) return { kind: "seek", seconds };
  if (source.job_id) return { kind: "navigate", jobId: source.job_id, seconds };
  return { kind: "none" };
}

/** Merges the jump into the current params without dropping the others. */
export function mergeJumpParams(current: URLSearchParams, jobId: string, seconds: number): URLSearchParams {
  const next = new URLSearchParams(current);
  next.set("job", jobId);
  next.set("t", String(Math.max(0, Math.floor(seconds))));
  return next;
}

export function coverageNote(coverage: WorkspaceCoverage | undefined): string | null {
  if (!coverage || coverage.indexed_videos >= coverage.completed_videos) return null;
  return `Searched ${coverage.indexed_videos} of ${coverage.completed_videos} videos. `
    + "Videos you haven't chatted with yet aren't indexed — open a video's chat once to index it.";
}
