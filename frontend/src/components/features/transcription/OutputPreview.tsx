import React, { useEffect, useState } from "react";

import { timeToSeconds } from "../../../utils/time";

const SAMPLE_DURATION = "00:45:00";
const SAMPLE = [
  { time: "00:11:58", speaker: "Lucía", dot: "bg-sp-3", name: "text-sp-3", original: "Ya están todos dentro.", translation: "Everyone is inside now." },
  { time: "00:12:04", speaker: "Marta", dot: "bg-sp-1", name: "text-sp-1", original: "¿Dónde estabas anoche?", translation: "Where were you last night?" },
  { time: "00:12:07", speaker: "Daniel", dot: "bg-sp-2", name: "text-sp-2", original: "En la estación. Esperándote.", translation: "At the station. Waiting for you." },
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
      <div className="flex flex-wrap items-center justify-between gap-2 px-2 text-[11px] text-text-tertiary">
        <span className="font-medium uppercase tracking-[0.12em]">Inside the transcript</span>
        <span className="mono">ES → EN · 3 speakers · Sample</span>
      </div>
      <div className="flex flex-col gap-2 rounded-xl border border-border-subtle bg-surface p-2">
        <div className="sample-player dark relative aspect-video max-h-[172px] min-h-[144px] overflow-hidden rounded-md bg-[linear-gradient(180deg,oklch(24%_0.014_250),oklch(19%_0.012_250))]">
          <span className="mono pointer-events-none absolute right-3 top-2.5 text-[10px] uppercase tracking-[0.1em] text-on-scrim opacity-70">
            Sample
          </span>
          <div className="sample-caption absolute inset-x-0 bottom-14 px-4 text-center text-sm font-medium sm:text-base">
            {activeLine && (
              <p className="m-0 text-on-scrim">
                <span className={activeLine.name}>{activeLine.speaker}</span>&ensp;{activeLine.translation}
              </p>
            )}
          </div>
          <div className="sample-controls absolute inset-x-3 bottom-2">
            <button
              type="button"
              onClick={() => setIsPlaying((playing) => !playing)}
              aria-label={isPlaying ? "Pause sample preview" : "Play sample preview"}
              aria-pressed={isPlaying}
              className="sample-play flex h-11 w-11 shrink-0 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent text-player-icon transition-colors duration-100 hover:bg-white/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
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
            <div className="h-1 rounded-full bg-[var(--player-track)] [grid-area:seek]" aria-hidden="true">
              <div className="h-full rounded-full bg-player-icon transition-[width] duration-200" style={{ width: `${progress * 100}%` }} />
            </div>
            <span className="sample-timestamp mono whitespace-nowrap text-xs tabular-nums text-player-icon">
              {activeLine.time} / {SAMPLE_DURATION}
            </span>
          </div>
        </div>
        <ol className="m-0 flex list-none flex-col gap-0.5 p-0">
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
                  className={`sample-transcript-row grid min-h-11 w-full cursor-pointer items-baseline gap-2 rounded-sm border-0 bg-transparent px-3 py-2 text-left transition-colors duration-100 focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent ${
                    active ? "bg-accent-dim ring-1 ring-inset ring-accent-border" : "hover:bg-subtle"
                  }`}
                >
                  <span className={`mono text-xs ${active ? "font-medium text-accent" : "text-text-tertiary"}`}>{line.time}</span>
                  <span className="flex items-center gap-2 text-[13px] font-medium text-text-primary">
                    <span className={`h-2 w-2 shrink-0 rounded-full ${line.dot}`} aria-hidden="true" />
                    {line.speaker}
                  </span>
                  <span className="sample-transcript-text flex min-w-0 flex-col gap-0.5">
                    <span className="text-sm text-text-primary">{line.original}</span>
                    <span className="text-[13px] text-text-tertiary">{line.translation}</span>
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      </div>
      <figcaption className="pl-2 text-xs leading-5 text-text-tertiary">
        Interactive preview · Click any line or press play to see synced subtitles.
      </figcaption>
    </figure>
  );
});
OutputPreview.displayName = "OutputPreview";
