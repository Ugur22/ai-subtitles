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
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#8A867D] dark:text-[#7E7B73]">
        <span className="font-mono uppercase tracking-[0.16em]">Inside the transcript</span>
        <span className="font-mono">ES → EN · 3 speakers · Sample</span>
      </div>

      <div className="flex flex-col gap-2.5 rounded-lg border border-black/[0.08] bg-[#ECEAE3] p-2.5 dark:border-white/[0.08] dark:bg-[#191916]">
        <div className="sample-player relative aspect-video max-h-[180px] min-h-[148px] overflow-hidden rounded-md border border-white/[0.08] bg-[radial-gradient(ellipse_at_top,#242420,#11110F)]">
          <span className="font-mono pointer-events-none absolute right-3 top-2.5 text-[10px] uppercase tracking-[0.16em] text-[#8E8B82]">
            Sample
          </span>

          <div className="sample-caption absolute inset-x-0 bottom-14 px-4 text-center text-sm font-medium sm:text-base">
            {activeLine && (
              <p className="m-0 inline-block rounded-md bg-black/75 px-3 py-1 text-[#F2F0EC]">
                <span className="font-mono text-xs text-[#A8A49B]">{activeLine.speaker}</span>
                <span className="mx-1.5 text-white/25">/</span>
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
              className="sample-play flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-full bg-[#F2F0EC] text-[#11110F] transition-opacity duration-150 hover:opacity-85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#F2F0EC]/50"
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
            <div className="h-1 rounded-full bg-white/15 [grid-area:seek]" aria-hidden="true">
              <div
                className="h-full rounded-full bg-[#F2F0EC] transition-[width] duration-200"
                style={{ width: `${progress * 100}%` }}
              />
            </div>
            <span className="sample-timestamp font-mono whitespace-nowrap text-[11px] tabular-nums text-[#C8C5BC]">
              {activeLine.time} / {SAMPLE_DURATION}
            </span>
          </div>
        </div>

        <ol className="m-0 flex list-none flex-col divide-y divide-black/[0.06] overflow-hidden rounded-md border border-black/[0.08] bg-[#FAF9F6] p-0 dark:divide-white/[0.06] dark:border-white/[0.08] dark:bg-[#141412]">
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
                    "sample-transcript-row relative grid min-h-11 w-full cursor-pointer items-baseline gap-2 border-0 px-3 py-2.5 text-left transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#141412]/35 dark:focus-visible:ring-[#F2F0EC]/35",
                    active
                      ? "bg-[#141412] text-[#F2F0EC] dark:bg-[#22221E] dark:text-[#F2F0EC]"
                      : "bg-transparent text-[#141412] hover:bg-white dark:text-[#D4D1C8] dark:hover:bg-[#1A1A17]",
                  ].join(" ")}
                >
                  <span
                    className={[
                      "font-mono text-xs tabular-nums",
                      active ? "font-medium text-[#F2F0EC]" : "text-[#8A867D] dark:text-[#6E6B64]",
                    ].join(" ")}
                  >
                    {line.time}
                  </span>
                  <span
                    className={[
                      "text-xs font-medium",
                      active ? "text-[#F2F0EC]" : "text-[#141412] dark:text-[#E2DFD7]",
                    ].join(" ")}
                  >
                    {line.speaker}
                  </span>
                  <span className="sample-transcript-text flex min-w-0 flex-col gap-0.5">
                    <span className={active ? "text-sm text-[#F2F0EC]" : "text-sm text-[#141412] dark:text-[#F2F0EC]"}>
                      {line.original}
                    </span>
                    <span
                      className={
                        active
                          ? "text-xs text-[#A8A49B]"
                          : "text-xs text-[#6E6B64] dark:text-[#7E7B73]"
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

      <figcaption className="text-xs leading-5 text-[#8A867D] dark:text-[#6E6B64]">
        Interactive preview · Click any line or press play to see synced subtitles.
      </figcaption>
    </figure>
  );
});
OutputPreview.displayName = "OutputPreview";
