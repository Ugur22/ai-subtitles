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

const ROW_LAYOUT = "recent-file-row flex min-h-[54px] items-center gap-3 px-2 py-3 sm:gap-4";
const LEAD_COLUMN = "w-[48px] shrink-0 sm:w-[56px]";

const SkeletonRow: React.FC = () => (
  <div className={ROW_LAYOUT} aria-hidden="true">
    <div className={`recent-skeleton h-4 rounded-sm ${LEAD_COLUMN}`} />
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
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h2
            id="recent-heading"
            className="m-0 text-[15px] font-medium text-[#171512] dark:text-[#F5F2EC]"
          >
            Recent
          </h2>
          {!isLoading && (
            <span className="font-mono text-[11px] tabular-nums text-[#8A837A] dark:text-[#756F67]">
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
              className="h-8 w-40 rounded-md border border-black/[0.1] bg-white/70 px-2.5 py-1 text-xs text-[#171512] placeholder:text-[#8A837A] backdrop-blur-md transition-colors focus:border-[#B86B35] focus:outline-none dark:border-white/[0.1] dark:bg-[#151311]/75 dark:text-[#F5F2EC] dark:placeholder:text-[#756F67] dark:focus:border-[#E8B27A]/60 sm:w-48"
            />
          )}
          {!isLoading && (
            <button
              type="button"
              onClick={onViewAll}
              className="group inline-flex h-8 items-center gap-1 rounded-md px-2 text-xs font-medium text-[#6E6961] transition-colors hover:text-[#171512] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E8B27A]/50 dark:text-[#969088] dark:hover:text-[#F5F2EC]"
            >
              View all
              <ArrowIcon className="h-3 w-3 transition-transform duration-150 group-hover:translate-x-0.5" />
            </button>
          )}
        </div>
      </div>

      <div className="divide-y divide-black/[0.08] border-t border-black/[0.08] dark:divide-white/[0.08] dark:border-white/[0.08]">
        {isLoading && completedJobs.length === 0 && (
          <>
            <SkeletonRow />
            <SkeletonRow />
            <SkeletonRow />
          </>
        )}
        {effectiveQuery && visibleJobs.length === 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 px-2 py-5 text-xs text-[#6E6961] dark:text-[#969088]">
            <span>No transcripts matching &ldquo;{query.trim()}&rdquo;</span>
            <button
              type="button"
              onClick={() => setQuery("")}
              className="cursor-pointer rounded-md border border-black/[0.14] px-2.5 py-1 text-xs font-medium text-[#171512] transition-colors hover:bg-[#171512] hover:text-[#F5F2EC] dark:border-white/[0.14] dark:text-[#F5F2EC] dark:hover:bg-[#F5F2EC] dark:hover:text-[#0C0B0A]"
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
              className={`group ${ROW_LAYOUT} w-full rounded-sm bg-transparent text-left transition-colors duration-150 enabled:hover:bg-black/[0.03] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E8B27A]/50 disabled:cursor-default disabled:opacity-50 dark:enabled:hover:bg-white/[0.035]`}
            >
              <span
                className={`recent-file-extension inline-flex h-6 items-center justify-center rounded-full border border-black/[0.1] bg-black/[0.03] font-mono text-[10px] font-medium tracking-wider text-[#6B6760] transition-colors group-enabled:group-hover:border-[#B86B35] group-enabled:group-hover:text-[#B86B35] dark:border-white/[0.14] dark:bg-white/[0.04] dark:text-[#D5D1C8] dark:group-enabled:group-hover:border-[#E29F6E] dark:group-enabled:group-hover:text-[#E29F6E] ${LEAD_COLUMN}`}
              >
                {extension}
              </span>

              <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="truncate text-sm font-medium text-[#171512] dark:text-[#F5F2EC]">
                  {title}
                </span>
                <span className="recent-file-metadata flex flex-wrap items-center gap-x-1.5 text-xs text-[#7A746C] dark:text-[#969088]">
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

              <span className="recent-file-date-desktop w-[84px] shrink-0 text-right text-xs text-[#8A837A] dark:text-[#756F67]">
                {created}
              </span>

              {isOpening ? (
                <span
                  className="h-3.5 w-3.5 shrink-0 motion-safe:animate-spin rounded-full border-2 border-black/15 border-t-[#171512] dark:border-white/15 dark:border-t-[#E8B27A]"
                  aria-hidden="true"
                />
              ) : (
                <ArrowIcon className="h-3.5 w-3.5 shrink-0 text-[#8A837A] transition-all duration-150 group-enabled:group-hover:translate-x-0.5 group-enabled:group-hover:text-[#B86B35] dark:text-[#5F5A52] dark:group-enabled:group-hover:text-[#E8B27A]" />
              )}
            </button>
          );
        })}
      </div>
    </section>
  );
};
