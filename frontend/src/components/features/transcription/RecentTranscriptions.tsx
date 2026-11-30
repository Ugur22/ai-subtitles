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

const ArrowIcon: React.FC<{ className?: string }> = ({ className }) => (
  <svg
    className={className}
    fill="none"
    stroke="currentColor"
    viewBox="0 0 24 24"
    strokeWidth={2}
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="M5 12h14m-6-6 6 6-6 6" />
  </svg>
);

const ROW_LAYOUT = "recent-file-row flex min-h-[56px] items-center gap-3 px-4 py-2.5 sm:gap-4";
const LEAD_COLUMN = "w-[48px] shrink-0 sm:w-[56px]";

const SkeletonRow: React.FC = () => (
  <div className={ROW_LAYOUT} aria-hidden="true">
    <div className={`recent-skeleton h-5 rounded-sm ${LEAD_COLUMN}`} />
    <div className="min-w-0 flex-1">
      <div className="recent-skeleton mb-2 h-3 w-[55%] rounded-sm" />
      <div className="recent-skeleton h-2.5 w-1/3 rounded-sm" />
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
        <div className="flex items-center gap-2">
          <h2
            id="recent-heading"
            className="m-0 font-mono text-xs font-semibold uppercase tracking-[0.12em] text-black dark:text-white"
          >
            Recent
          </h2>
          {!isLoading && (
            <span className="rounded-sm border border-slate-200 bg-white px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-slate-500 dark:border-zinc-800 dark:bg-zinc-950 dark:text-zinc-400">
              {completedJobs.length}
            </span>
          )}
        </div>

        <div className="ml-auto flex items-center gap-2.5">
          {showSearch && (
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter recent…"
              aria-label="Filter recent transcripts"
              className="h-8 w-40 rounded-sm border border-slate-200 bg-white px-2.5 py-1 text-xs text-black placeholder:text-slate-400 transition-colors focus:border-black focus:outline-none focus:ring-1 focus:ring-black dark:border-zinc-800 dark:bg-zinc-950 dark:text-white dark:placeholder:text-zinc-500 dark:focus:border-tech-green dark:focus:ring-tech-green sm:w-48"
            />
          )}
          {!isLoading && (
            <button
              type="button"
              onClick={onViewAll}
              className="group inline-flex h-8 items-center gap-1.5 rounded-sm border border-transparent px-2.5 font-mono text-[11px] font-medium uppercase tracking-[0.06em] text-slate-600 transition-colors hover:border-slate-200 hover:bg-white hover:text-black active:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green dark:text-zinc-400 dark:hover:border-zinc-800 dark:hover:bg-zinc-950 dark:hover:text-tech-green"
            >
              View all
              <ArrowIcon className="h-3 w-3 transition-transform duration-150 group-hover:translate-x-0.5" />
            </button>
          )}
        </div>
      </div>

      <div className="divide-y divide-slate-200 overflow-hidden rounded-sm border border-slate-200 bg-white dark:divide-zinc-800 dark:border-zinc-800 dark:bg-zinc-950">
        {isLoading && completedJobs.length === 0 && (
          <>
            <SkeletonRow />
            <SkeletonRow />
            <SkeletonRow />
          </>
        )}
        {effectiveQuery && visibleJobs.length === 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-5 text-xs text-slate-600 dark:text-zinc-400">
            <span>No transcripts matching &ldquo;{query.trim()}&rdquo;</span>
            <button
              type="button"
              onClick={() => setQuery("")}
              className="cursor-pointer rounded-sm border border-black bg-black px-2.5 py-1 font-mono text-[11px] font-medium text-tech-green transition-colors hover:bg-zinc-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green"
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
              className={`group ${ROW_LAYOUT} w-full bg-transparent text-left transition-colors duration-150 enabled:hover:bg-slate-50 active:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-tech-green disabled:cursor-default disabled:opacity-50 dark:enabled:hover:bg-zinc-900 dark:active:bg-zinc-800`}
            >
              <span
                className={`recent-file-extension inline-flex h-6 items-center justify-center rounded-sm border border-slate-200 bg-slate-50 font-mono text-[10px] font-semibold tracking-wider text-slate-600 transition-colors group-enabled:group-hover:border-black group-enabled:group-hover:bg-black group-enabled:group-hover:text-tech-green dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400 ${LEAD_COLUMN}`}
              >
                {extension}
              </span>

              <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="truncate text-sm font-medium text-black transition-colors group-enabled:group-hover:text-emerald-700 dark:text-zinc-100 dark:group-enabled:group-hover:text-tech-green">
                  {title}
                </span>
                <span className="recent-file-metadata flex flex-wrap items-center gap-x-1.5 font-mono text-[11px] text-slate-500 dark:text-zinc-400">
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

              <span className="recent-file-date-desktop w-[88px] shrink-0 text-right font-mono text-[11px] text-slate-400 dark:text-zinc-500">
                {created}
              </span>

              {isOpening ? (
                <span
                  className="h-4 w-4 shrink-0 motion-safe:animate-spin rounded-full border-2 border-slate-200 border-t-black dark:border-zinc-700 dark:border-t-tech-green"
                  aria-hidden="true"
                />
              ) : (
                <span
                  className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-sm border border-transparent text-slate-300 transition-all duration-150 group-enabled:group-hover:translate-x-0.5 group-enabled:group-hover:border-black group-enabled:group-hover:bg-black group-enabled:group-hover:text-tech-green dark:text-zinc-700 dark:group-enabled:group-hover:border-tech-green"
                  aria-hidden="true"
                >
                  <ArrowIcon className="h-3.5 w-3.5" />
                </span>
              )}
            </button>
          );
        })}
      </div>
    </section>
  );
};
