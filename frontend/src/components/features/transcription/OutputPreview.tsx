import React, { useEffect, useState } from "react";

import { timeToSeconds } from "../../../utils/time";

const SAMPLE_DURATION = "00:45:00";
const SAMPLE = [
  { time: "00:11:58", speaker: "Lucía", original: "Ya están todos dentro.", translation: "Everyone is inside now." },
  { time: "00:12:04", speaker: "Marta", original: "¿Dónde estabas anoche?", translation: "Where were you last night?" },
  { time: "00:12:07", speaker: "Daniel", original: "En la estación. Esperándote.", translation: "At the station. Waiting for you." },
];

export const OutputPreview: React.FC = React.memo(() => {
  const [activeIndex, setActiveIndex] = useState(1);
  const [isPlaying, setIsPlaying] = useState(false);

  useEffect(() => {
    if (!isPlaying) return;
    const timeoutId = window.setTimeout(() => {
      setActiveIndex((prev) => (prev + 1) % SAMPLE.length);
    }, 2600);
    return () => window.clearTimeout(timeoutId);
  }, [isPlaying, activeIndex]);

  const activeLine = SAMPLE[activeIndex] ?? SAMPLE[1];
  const progress = timeToSeconds(activeLine.time) / timeToSeconds(SAMPLE_DURATION);

  return (
    <figure className="transcript-sample m-0 flex min-w-0 flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500 dark:text-zinc-400">
        <span className="font-mono font-medium uppercase tracking-[0.12em]">Inside the transcript</span>
        <span className="font-mono">ES → EN · 3 speakers · Sample</span>
      </div>

      <div className="flex flex-col gap-2 rounded-sm border border-slate-200 bg-slate-50 p-2 dark:border-zinc-800 dark:bg-zinc-900">
        <div className="sample-player relative aspect-video max-h-[180px] min-h-[148px] overflow-hidden rounded-sm border border-black bg-zinc-950">
          <span className="font-mono pointer-events-none absolute right-3 top-2.5 flex items-center gap-1.5 text-[10px] uppercase tracking-[0.12em] text-zinc-400">
            <span className="h-1.5 w-1.5 bg-tech-green" aria-hidden="true" />
            Sample
          </span>

          <div className="sample-caption absolute inset-x-0 bottom-14 px-4 text-center text-sm font-medium sm:text-base">
            {activeLine && (
              <p className="m-0 inline-block rounded-sm bg-black/85 px-2.5 py-1 text-white">
                <span className="font-mono text-xs text-tech-green">{activeLine.speaker}</span>
                <span className="mx-1.5 text-zinc-600">/</span>
                {activeLine.translation}
              </p>
            )}
          </div>

          <div className="sample-controls absolute inset-x-3 bottom-2">
            <button
              type="button"
              onClick={() => setIsPlaying((playing) => !playing)}
              aria-label={isPlaying ? "Pause sample preview" : "Play sample preview"}
              aria-pressed={isPlaying}
              className="sample-play flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-sm border border-zinc-700 bg-black text-tech-green transition-colors duration-150 hover:border-tech-green active:translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green"
            >
              {isPlaying ? (
                <svg className="h-3.5 w-3.5" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                  <path d="M7 5h3.5v14H7zm6.5 0H17v14h-3.5z" />
                </svg>
              ) : (
                <svg className="h-3.5 w-3.5" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                  <path d="M7 4.5v15l12-7.5z" />
                </svg>
              )}
            </button>
            <div className="h-1 bg-zinc-800 [grid-area:seek]" aria-hidden="true">
              <div
                className="h-full bg-tech-green transition-[width] duration-200"
                style={{ width: `${progress * 100}%` }}
              />
            </div>
            <span className="sample-timestamp font-mono whitespace-nowrap text-[11px] tabular-nums text-zinc-300">
              {activeLine.time} / {SAMPLE_DURATION}
            </span>
          </div>
        </div>

        <ol className="m-0 flex list-none flex-col divide-y divide-slate-200 border border-slate-200 bg-white p-0 dark:divide-zinc-800 dark:border-zinc-800 dark:bg-zinc-950">
          {SAMPLE.map((line, index) => {
            const active = index === activeIndex;
            return (
              <li key={line.time}>
                <button
                  type="button"
                  aria-pressed={active}
                  onClick={() => {
                    setIsPlaying(false);
                    setActiveIndex(index);
                  }}
                  className={[
                    "sample-transcript-row relative grid min-h-11 w-full cursor-pointer items-baseline gap-2 border-0 px-3 py-2.5 text-left transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-tech-green",
                    active
                      ? "bg-zinc-950 text-white"
                      : "bg-transparent text-black hover:bg-slate-50 dark:text-zinc-100 dark:hover:bg-zinc-900",
                  ].join(" ")}
                >
                  {active && (
                    <span
                      className="absolute left-0 top-0 bottom-0 w-[2px] bg-tech-green"
                      aria-hidden="true"
                    />
                  )}
                  <span
                    className={[
                      "font-mono text-xs tabular-nums",
                      active ? "font-semibold text-tech-green" : "text-slate-500 dark:text-zinc-500",
                    ].join(" ")}
                  >
                    {line.time}
                  </span>
                  <span
                    className={[
                      "flex items-center gap-1.5 text-xs font-semibold",
                      active ? "text-white" : "text-black dark:text-zinc-200",
                    ].join(" ")}
                  >
                    <span
                      className={[
                        "h-1.5 w-1.5 shrink-0",
                        active ? "bg-tech-green" : "bg-slate-300 dark:bg-zinc-600",
                      ].join(" ")}
                      aria-hidden="true"
                    />
                    {line.speaker}
                  </span>
                  <span className="sample-transcript-text flex min-w-0 flex-col gap-0.5">
                    <span className={active ? "text-sm text-white" : "text-sm text-black dark:text-zinc-100"}>
                      {line.original}
                    </span>
                    <span
                      className={
                        active
                          ? "text-xs text-zinc-400"
                          : "text-xs text-slate-500 dark:text-zinc-400"
                      }
                    >
                      {line.translation}
                    </span>
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      </div>

      <figcaption className="font-mono text-[11px] leading-5 text-slate-500 dark:text-zinc-400">
        Interactive preview · Click any line or press play to see synced subtitles.
      </figcaption>
    </figure>
  );
});
OutputPreview.displayName = "OutputPreview";
