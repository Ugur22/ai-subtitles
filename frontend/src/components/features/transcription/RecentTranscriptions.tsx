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
    strokeWidth={1.75}
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
  >
    <path d="M5 12h14m-6-6 6 6-6 6" />
  </svg>
);

const ROW_LAYOUT = "recent-file-row flex min-h-[58px] items-center gap-3 px-4 py-3 sm:gap-4";
const LEAD_COLUMN = "w-[48px] shrink-0 sm:w-[54px]";

const SkeletonRow: React.FC = () => (
  <div className={ROW_LAYOUT} aria-hidden="true">
    <div className={`recent-skeleton h-5 rounded-md ${LEAD_COLUMN}`} />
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
        <div className="flex items-center gap-2.5">
          <h2
            id="recent-heading"
            className="m-0 font-mono text-[10px] font-medium uppercase tracking-[0.2em] text-[#8A867D] dark:text-[#6E6B64]"
          >
            Recent
          </h2>
          {!isLoading && (
            <span className="font-mono text-[11px] tabular-nums text-[#8A867D] dark:text-[#5F5C55]">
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
              className="h-8 w-40 rounded-full border border-black/[0.09] bg-[#FAF9F6] px-3 py-1 text-xs text-[#141412] placeholder:text-[#8A867D] transition-colors focus:border-black/[0.28] focus:outline-none dark:border-white/[0.09] dark:bg-[#171714] dark:text-[#F2F0EC] dark:placeholder:text-[#6B6860] dark:focus:border-white/[0.26] sm:w-48"
            />
          )}
          {!isLoading && (
            <button
              type="button"
              onClick={onViewAll}
              className="group inline-flex h-8 items-center gap-1.5 rounded-full px-2.5 font-mono text-[10px] uppercase tracking-[0.14em] text-[#6E6B64] transition-colors hover:bg-black/[0.04] hover:text-[#141412] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 dark:text-[#8E8B82] dark:hover:bg-white/[0.05] dark:hover:text-[#F2F0EC]"
            >
              View all
              <ArrowIcon className="h-3 w-3 transition-transform duration-150 group-hover:translate-x-0.5" />
            </button>
          )}
        </div>
      </div>

      <div className="divide-y divide-black/[0.06] overflow-hidden rounded-lg border border-black/[0.08] bg-[#FAF9F6] dark:divide-white/[0.06] dark:border-white/[0.08] dark:bg-[#171714]">
        {isLoading && completedJobs.length === 0 && (
          <>
            <SkeletonRow />
            <SkeletonRow />
            <SkeletonRow />
          </>
        )}
        {effectiveQuery && visibleJobs.length === 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-5 text-xs text-[#6E6B64] dark:text-[#8E8B82]">
            <span>No transcripts matching &ldquo;{query.trim()}&rdquo;</span>
            <button
              type="button"
              onClick={() => setQuery("")}
              className="cursor-pointer rounded-full bg-[#141412] px-3 py-1 font-mono text-[11px] font-medium text-[#F2F0EC] transition-opacity hover:opacity-85 dark:bg-[#F2F0EC] dark:text-[#11110F]"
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
              className={`group ${ROW_LAYOUT} w-full bg-transparent text-left transition-colors duration-150 enabled:hover:bg-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#141412]/35 disabled:cursor-default disabled:opacity-50 dark:enabled:hover:bg-[#1D1D1A] dark:focus-visible:ring-[#F2F0EC]/35`}
            >
              <span
                className={`recent-file-extension inline-flex h-6 items-center justify-center rounded-md border border-black/[0.08] bg-black/[0.03] font-mono text-[10px] font-medium tracking-wider text-[#6E6B64] transition-colors group-enabled:group-hover:border-[#141412] group-enabled:group-hover:bg-[#141412] group-enabled:group-hover:text-[#F2F0EC] dark:border-white/[0.08] dark:bg-white/[0.03] dark:text-[#8E8B82] dark:group-enabled:group-hover:border-[#F2F0EC] dark:group-enabled:group-hover:bg-[#F2F0EC] dark:group-enabled:group-hover:text-[#11110F] ${LEAD_COLUMN}`}
              >
                {extension}
              </span>

              <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="truncate text-sm font-medium text-[#141412] transition-colors dark:text-[#F2F0EC]">
                  {title}
                </span>
                <span className="recent-file-metadata flex flex-wrap items-center gap-x-1.5 font-mono text-[11px] text-[#8A867D] dark:text-[#7E7B73]">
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

              <span className="recent-file-date-desktop w-[84px] shrink-0 text-right font-mono text-[11px] text-[#8A867D] dark:text-[#6B6860]">
                {created}
              </span>

              {isOpening ? (
                <span
                  className="h-4 w-4 shrink-0 motion-safe:animate-spin rounded-full border-2 border-black/15 border-t-[#141412] dark:border-white/15 dark:border-t-[#F2F0EC]"
                  aria-hidden="true"
                />
              ) : (
                <span
                  className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[#8A867D] transition-all duration-150 group-enabled:group-hover:translate-x-0.5 group-enabled:group-hover:text-[#141412] dark:text-[#5F5C55] dark:group-enabled:group-hover:text-[#F2F0EC]"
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
