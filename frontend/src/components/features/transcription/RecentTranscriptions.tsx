import React, { useMemo, useState } from "react";
import { Job } from "../../../types/job";
import { formatRelativeTime } from "../../../utils/time";
import { getFileExtension, toReadableTitle } from "../../../utils/file";
import { extractJobSummary } from "../../../utils/jobSummary";

interface RecentTranscriptionsProps {
  jobs: Job[];
  onViewJob: (job: Job) => void | Promise<void>;
  onViewAll: () => void;
  isLoading?: boolean;
}

const languageNames = (() => {
  try {
    return new Intl.DisplayNames(["en"], { type: "language" });
  } catch {
    return null;
  }
})();

const languageLabel = (code: string | null): string | null => {
  if (!code) return null;
  try {
    return languageNames?.of(code) ?? code.toUpperCase();
  } catch {
    return code.toUpperCase();
  }
};

const getJobDisplayTitle = (job: Job): string =>
  job.display_title?.trim() || toReadableTitle(job.filename.replace(/\.[^./]+$/, ""));

const ChevronIcon: React.FC<{ className?: string }> = ({ className }) => (
  <svg
    className={className}
    fill="none"
    stroke="currentColor"
    viewBox="0 0 24 24"
    strokeWidth={2}
    aria-hidden="true"
  >
    <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
  </svg>
);

const ROW_LAYOUT = "recent-file-row flex min-h-[52px] items-center gap-3 px-3 py-2 sm:gap-4 sm:px-5";
const LEAD_COLUMN = "w-[40px] shrink-0 sm:w-[72px]";

const SkeletonRow: React.FC = () => (
  <div className={ROW_LAYOUT} aria-hidden="true">
    <div className={`recent-skeleton h-3 rounded-xs ${LEAD_COLUMN}`} />
    <div className="min-w-0 flex-1">
      <div className="recent-skeleton mb-2 h-3 w-[55%] rounded-xs" />
      <div className="recent-skeleton h-2.5 w-1/4 rounded-xs" />
    </div>
  </div>
);

export const RecentTranscriptions: React.FC<RecentTranscriptionsProps> = ({
  jobs,
  onViewJob,
  onViewAll,
  isLoading = false,
}) => {
  // Cached rows have no result_json, so opening one fetches the job first; without
  // feedback a slow (cold-start) fetch reads as a dead click.
  const [openingId, setOpeningId] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  const completedJobs = useMemo(
    () =>
      jobs
        .filter((j) => j.status === "completed")
        .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()),
    [jobs],
  );

  const showSearch = completedJobs.length >= 4;
  const effectiveQuery = showSearch ? query.trim().toLowerCase() : "";
  const visibleJobs = useMemo(() => {
    if (!effectiveQuery) return completedJobs.slice(0, 5);
    return completedJobs.filter((job) => {
      const title = getJobDisplayTitle(job).toLowerCase();
      return title.includes(effectiveQuery) || job.filename.toLowerCase().includes(effectiveQuery);
    });
  }, [completedJobs, effectiveQuery]);

  if (!isLoading && completedJobs.length === 0) return null;

  const open = async (job: Job) => {
    if (openingId) return;
    setOpeningId(job.job_id);
    try {
      await onViewJob(job);
    } finally {
      setOpeningId(null);
    }
  };

  return (
    <section className="recent-files" aria-labelledby="recent-heading">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="recent-heading" className="m-0 text-[15px] font-medium text-text-primary">
          Recent
        </h2>
        <div className="ml-auto flex items-center gap-3">
          {showSearch && (
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter recent…"
              aria-label="Filter recent transcripts"
              className="input-base h-8 w-40 px-2.5 py-1 text-xs sm:w-48"
            />
          )}
          {!isLoading && (
            <button
              type="button"
              onClick={onViewAll}
              className="btn-ghost -mr-2 inline-flex min-h-11 items-center gap-1 px-2 py-1 text-[13px] font-medium text-text-secondary"
            >
              View all
              <ChevronIcon className="h-3 w-3" />
            </button>
          )}
        </div>
      </div>

      <div className="divide-y divide-border-subtle overflow-hidden rounded-lg border border-border-subtle bg-surface">
        {isLoading && completedJobs.length === 0 && (
          <>
            <SkeletonRow />
            <SkeletonRow />
            <SkeletonRow />
          </>
        )}
        {effectiveQuery && visibleJobs.length === 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-5 text-sm text-text-secondary">
            <span>No transcripts matching &ldquo;{query.trim()}&rdquo;</span>
            <button
              type="button"
              onClick={() => setQuery("")}
              className="cursor-pointer rounded-md border-0 bg-transparent px-2 py-1 text-xs font-medium text-accent hover:bg-subtle focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
            >
              Clear filter
            </button>
          </div>
        )}
        {visibleJobs.map((job) => {
          const title = getJobDisplayTitle(job);
          const summary = extractJobSummary(job);
          const extension = getFileExtension(job.filename).toUpperCase();
          const language = languageLabel(summary.language);
          const speakerText =
            summary.speakerCount !== null
              ? `${summary.speakerCount} ${summary.speakerCount === 1 ? "speaker" : "speakers"}`
              : null;
          const metaParts: Array<{ key: string; text: string; tabular?: boolean }> = [];
          if (summary.duration) metaParts.push({ key: "duration", text: summary.duration, tabular: true });
          if (language) metaParts.push({ key: "language", text: language });
          if (speakerText) metaParts.push({ key: "speakers", text: speakerText });

          const isOpening = openingId === job.job_id;
          const created = formatRelativeTime(job.created_at);

          return (
            <button
              key={job.job_id}
              type="button"
              onClick={() => open(job)}
              title={job.filename}
              aria-label={`Open ${job.filename}`}
              aria-busy={isOpening}
              disabled={openingId !== null && !isOpening}
              className={`group ${ROW_LAYOUT} w-full bg-transparent text-left transition-colors duration-100 enabled:hover:bg-subtle focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent disabled:cursor-default disabled:opacity-55`}
            >
              <span className={`recent-file-extension mono truncate text-xs text-text-tertiary ${LEAD_COLUMN}`}>
                {extension}
              </span>
              <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="truncate text-sm font-medium text-text-primary">{title}</span>
                <span className="recent-file-metadata flex flex-wrap items-center gap-x-1.5 text-xs text-text-tertiary">
                  {metaParts.map((part, index) => (
                    <React.Fragment key={part.key}>
                      {index > 0 && <span aria-hidden="true">·</span>}
                      <span className={part.tabular ? "tabular-nums" : undefined}>{part.text}</span>
                    </React.Fragment>
                  ))}
                  <span className="recent-file-date-mobile">
                    {metaParts.length > 0 ? `· ${created}` : created}
                  </span>
                </span>
              </span>
              <span className="recent-file-date-desktop w-[96px] shrink-0 text-right text-xs text-text-tertiary">
                {created}
              </span>
              {isOpening ? (
                <span
                  className="h-3.5 w-3.5 shrink-0 motion-safe:animate-spin rounded-full border-2 border-border-subtle border-t-accent"
                  aria-hidden="true"
                />
              ) : (
                <ChevronIcon className="h-3.5 w-3.5 shrink-0 text-text-quaternary transition-transform duration-100 group-enabled:group-hover:translate-x-0.5 group-enabled:group-hover:text-text-secondary motion-reduce:transform-none" />
              )}
            </button>
          );
        })}
      </div>
    </section>
  );
};
