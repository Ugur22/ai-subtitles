import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { animated, useSpring } from 'react-spring';
import {
  ArrowDownTrayIcon,
  PauseIcon,
  PlayIcon,
  SpeakerWaveIcon,
} from '@heroicons/react/24/solid';
import { DEMO_QUESTIONS, DEMO_SEGMENTS, TIMELINE_SLICES } from './demoData';

type InspectorTab = 'transcript' | 'chat' | 'subtitles';
type ExportFormat = 'srt' | 'vtt';

const INSPECTOR_TABS: { id: InspectorTab; label: string }[] = [
  { id: 'transcript', label: 'Transcript' },
  { id: 'chat', label: 'Ask video' },
  { id: 'subtitles', label: 'Export' },
];

const segmentIndexForPercent = (pct: number): number => {
  if (pct < 32) return 0;
  if (pct < 56) return 1;
  if (pct < 78) return 2;
  return 3;
};

export const StudioWorkbench: React.FC = () => {
  const [activeIndex, setActiveIndex] = useState(2);
  const [isPlaying, setIsPlaying] = useState(false);
  const [tab, setTab] = useState<InspectorTab>('transcript');
  const [exportFormat, setExportFormat] = useState<ExportFormat>('srt');
  const [activeQuestionId, setActiveQuestionId] = useState(DEMO_QUESTIONS[0].id);

  // Direct 1:1 pointer scrubbing state
  const [dragPct, setDragPct] = useState<number | null>(null);
  const scrubRef = useRef<HTMLDivElement>(null);

  // Interruptible critically-damped sliding tab indicator
  const tabRefs = useRef<Record<InspectorTab, HTMLButtonElement | null>>({
    transcript: null,
    chat: null,
    subtitles: null,
  });
  const [indicator, setIndicator] = useState({ x: 0, width: 0, ready: false });

  const prefersReducedMotion =
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const measureTab = useCallback(() => {
    const el = tabRefs.current[tab];
    if (!el) return;
    setIndicator({
      x: el.offsetLeft,
      width: el.offsetWidth,
      ready: el.offsetWidth > 0,
    });
  }, [tab]);

  useLayoutEffect(() => {
    measureTab();
    window.addEventListener('resize', measureTab);
    return () => window.removeEventListener('resize', measureTab);
  }, [measureTab]);

  const tabIndicatorSpring = useSpring({
    x: indicator.x,
    width: indicator.width,
    opacity: indicator.ready ? 1 : 0,
    immediate: prefersReducedMotion || !indicator.ready,
    config: { tension: 380, friction: 39 },
  });

  useEffect(() => {
    if (!isPlaying) return;
    const id = window.setTimeout(() => {
      setActiveIndex((prev) => (prev + 1) % DEMO_SEGMENTS.length);
    }, 3400);
    return () => window.clearTimeout(id);
  }, [isPlaying, activeIndex]);

  const activeSegment = DEMO_SEGMENTS[activeIndex];
  const activeQuestion =
    DEMO_QUESTIONS.find((q) => q.id === activeQuestionId) ?? DEMO_QUESTIONS[0];

  const jumpToSegment = (segmentId: string) => {
    const idx = DEMO_SEGMENTS.findIndex((s) => s.id === segmentId);
    if (idx !== -1) {
      setActiveIndex(idx);
      setIsPlaying(false);
    }
  };

  const updateScrubFromPointer = (clientX: number) => {
    const bar = scrubRef.current;
    if (!bar) return;
    const rect = bar.getBoundingClientRect();
    if (rect.width <= 0) return;
    const pct = Math.max(0, Math.min(100, ((clientX - rect.left) / rect.width) * 100));
    setDragPct(pct);
    setActiveIndex(segmentIndexForPercent(pct));
  };

  const handleScrubPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    setIsPlaying(false);
    updateScrubFromPointer(e.clientX);
  };

  const handleScrubPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (dragPct === null) return;
    updateScrubFromPointer(e.clientX);
  };

  const handleScrubPointerEnd = (e: React.PointerEvent<HTMLDivElement>) => {
    if (dragPct === null) return;
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId);
    }
    setDragPct(null);
  };

  const handleScrubKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowUp') {
      e.preventDefault();
      setIsPlaying(false);
      setActiveIndex((prev) => Math.min(DEMO_SEGMENTS.length - 1, prev + 1));
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') {
      e.preventDefault();
      setIsPlaying(false);
      setActiveIndex((prev) => Math.max(0, prev - 1));
    }
  };

  const displayedPct = dragPct !== null ? dragPct : activeSegment.progressPct;

  const formattedExport =
    exportFormat === 'srt'
      ? DEMO_SEGMENTS.slice(0, 3)
          .map(
            (seg, i) =>
              `${i + 1}\n${seg.srtRange}\n${seg.speaker}: ${seg.text}`
          )
          .join('\n\n')
      : `WEBVTT\n\n${DEMO_SEGMENTS.slice(0, 3)
          .map((seg) => `${seg.vttRange}\n<v ${seg.speaker}>${seg.text}`)
          .join('\n\n')}`;

  return (
    <div
      className="border border-border-default rounded-xl bg-surface shadow-lg overflow-hidden"
      aria-label="Interactive AI Subs studio preview"
    >
      {/* Top workspace chrome mirroring the real video view */}
      <div className="flex items-center justify-between gap-4 px-4 py-3 border-b border-border-subtle bg-base">
        <div className="flex items-center gap-3 min-w-0">
          <span className="text-sm font-semibold text-text-primary truncate">
            tears_of_steel_4k.mp4
          </span>
          <span className="text-sm text-text-tertiary tabular-nums whitespace-nowrap">
            12:14 · Blender Foundation (CC-BY)
          </span>
        </div>

        <button
          type="button"
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm border text-sm font-medium whitespace-nowrap transition-colors ${
            tab === 'subtitles'
              ? 'bg-accent-dim border-accent-border text-accent'
              : 'bg-surface border-border-default text-text-primary hover:bg-subtle'
          }`}
          onClick={() => setTab(tab === 'subtitles' ? 'transcript' : 'subtitles')}
          aria-pressed={tab === 'subtitles'}
        >
          <ArrowDownTrayIcon className="w-4 h-4" aria-hidden="true" />
          <span>Subtitles</span>
        </button>
      </div>

      {/* Main 2-column workspace: dark cinema player + transcript/chat inspector */}
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
        <div className="bg-[#080a0e] flex flex-col border-b lg:border-b-0 lg:border-r border-border-subtle">
          <div className="relative aspect-video bg-black overflow-hidden">
            <img
              key={activeSegment.imageSrc}
              src={activeSegment.imageSrc}
              alt={activeSegment.imageAlt}
              className="w-full h-full object-cover block lp-frame-fade"
              width={1280}
              height={720}
            />
          </div>

          {/* Letterbox subtitle strip below the video */}
          <div
            key={activeSegment.id}
            className="min-h-[4.25rem] px-5 py-3.5 flex items-center justify-center text-center text-sm sm:text-[0.9375rem] leading-snug text-white/95 bg-[#05070a] border-t border-white/10 lp-swap"
            aria-live="polite"
          >
            {activeSegment.text}
          </div>

          {/* Player controls + 1:1 pointer-tracked multi-speaker scrub bar */}
          <div className="px-4 py-3.5 flex flex-col gap-2.5 bg-[#0c0f14] border-t border-white/10">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  className="inline-flex items-center justify-center w-8 h-8 rounded-full bg-white/10 text-white hover:bg-white/20 active:scale-95 transition"
                  onClick={() => setIsPlaying((prev) => !prev)}
                  aria-label={isPlaying ? 'Pause preview' : 'Play preview'}
                  aria-pressed={isPlaying}
                >
                  {isPlaying ? (
                    <PauseIcon className="w-4 h-4" aria-hidden="true" />
                  ) : (
                    <PlayIcon className="w-4 h-4" aria-hidden="true" />
                  )}
                </button>
                <SpeakerWaveIcon
                  className="w-4 h-4 text-white/60"
                  aria-hidden="true"
                />
                <span
                  className="w-14 h-1 rounded-full bg-white/20 overflow-hidden block"
                  aria-hidden="true"
                >
                  <span className="block w-3/4 h-full bg-white/75 rounded-full" />
                </span>
              </div>

              <span className="text-sm text-white/70 tabular-nums">
                {activeSegment.startLabel} / 12:14
              </span>
            </div>

            <div
              ref={scrubRef}
              className="group relative h-5 flex items-center cursor-pointer select-none touch-none"
              role="slider"
              tabIndex={0}
              aria-label="Speaker timeline scrubber"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(displayedPct)}
              aria-valuetext={`${activeSegment.startLabel}, ${activeSegment.speaker}`}
              onPointerDown={handleScrubPointerDown}
              onPointerMove={handleScrubPointerMove}
              onPointerUp={handleScrubPointerEnd}
              onPointerCancel={handleScrubPointerEnd}
              onKeyDown={handleScrubKeyDown}
            >
              <div
                className="w-full h-1.5 rounded-full overflow-hidden flex gap-px opacity-85"
                aria-hidden="true"
              >
                {TIMELINE_SLICES.map((color, i) => (
                  <span
                    key={i}
                    className="flex-1 h-full"
                    style={{ backgroundColor: color }}
                  />
                ))}
              </div>
              <div
                className="absolute left-0 top-1/2 -translate-y-1/2 h-1.5 rounded-l-full bg-white/35 pointer-events-none"
                style={{ width: `${displayedPct}%` }}
                aria-hidden="true"
              />
              <span
                className={`absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3.5 h-3.5 rounded-full bg-white shadow pointer-events-none transition-transform ${
                  dragPct !== null ? 'scale-125' : 'group-hover:scale-110'
                }`}
                style={{ left: `${displayedPct}%` }}
                aria-hidden="true"
              />
            </div>
          </div>
        </div>

        {/* Right: Transcript / Chat / Subtitles inspector */}
        <div className="flex flex-col bg-surface min-h-[380px]">
          <div
            className="relative flex items-center gap-1 px-4 border-b border-border-subtle"
            role="tablist"
            aria-label="Workspace panels"
          >
            {INSPECTOR_TABS.map((item) => (
              <button
                key={item.id}
                ref={(el) => {
                  tabRefs.current[item.id] = el;
                }}
                type="button"
                role="tab"
                aria-selected={tab === item.id}
                className={`px-3 py-3 text-sm font-medium bg-transparent cursor-pointer transition-colors ${
                  tab === item.id
                    ? 'text-text-primary'
                    : 'text-text-secondary hover:text-text-primary'
                }`}
                onClick={() => setTab(item.id)}
              >
                {item.label}
              </button>
            ))}
            <animated.span
              data-no-theme-fade
              className="absolute bottom-0 left-0 h-0.5 bg-accent rounded-full pointer-events-none"
              aria-hidden="true"
              style={{
                width: tabIndicatorSpring.width,
                opacity: tabIndicatorSpring.opacity,
                transform: tabIndicatorSpring.x.to((x) => `translateX(${x}px)`),
              }}
            />
          </div>

          {tab === 'transcript' && (
            <div className="flex items-center justify-between px-4 py-2.5 border-b border-border-subtle bg-base/50">
              <span className="text-sm text-text-tertiary">
                English · Speakers (3)
              </span>
            </div>
          )}

          <div
            key={tab}
            className="flex-1 p-3 sm:p-4 flex flex-col gap-2 overflow-y-auto lp-swap"
            role="tabpanel"
          >
            {tab === 'transcript' &&
              DEMO_SEGMENTS.map((seg, idx) => {
                const isCurrent = idx === activeIndex;
                return (
                  <button
                    key={seg.id}
                    type="button"
                    onClick={() => {
                      setActiveIndex(idx);
                      setIsPlaying(false);
                    }}
                    className={`w-full text-left p-3 rounded-md border transition-colors flex flex-col gap-1.5 cursor-pointer ${
                      isCurrent
                        ? 'bg-accent-dim border-accent-border'
                        : 'bg-transparent border-transparent hover:bg-subtle'
                    }`}
                  >
                    <span className="flex items-center gap-2.5 flex-wrap text-sm">
                      <span className="text-text-tertiary font-medium tabular-nums">
                        {seg.startLabel}
                      </span>
                      <span className="inline-flex items-center gap-1.5 font-medium text-text-primary">
                        <span
                          className="w-2 h-2 rounded-full shrink-0"
                          style={{ backgroundColor: seg.speakerColorVar }}
                          aria-hidden="true"
                        />
                        {seg.speaker}
                      </span>
                      {seg.audioCue && (
                        <span className="px-2 py-0.5 rounded-xs text-xs font-medium bg-subtle text-text-secondary border border-border-subtle">
                          {seg.audioCue}
                        </span>
                      )}
                    </span>

                    <span className="text-sm leading-relaxed text-text-secondary">
                      {seg.text}
                    </span>
                  </button>
                );
              })}

            {tab === 'chat' && (
              <div>
                <p className="text-sm text-text-tertiary m-0 mb-2">
                  Illustrative walkthrough
                </p>
                <div
                  className="flex flex-col border-b border-border-subtle pb-2.5 mb-3"
                  role="tablist"
                  aria-label="Sample video questions"
                >
                  {DEMO_QUESTIONS.map((q) => {
                    const selected = activeQuestion.id === q.id;
                    return (
                      <button
                        key={q.id}
                        type="button"
                        role="tab"
                        aria-selected={selected}
                        className={`block w-full px-2.5 py-2 rounded-sm text-sm font-medium text-left cursor-pointer transition-colors ${
                          selected
                            ? 'bg-accent-dim text-text-primary'
                            : 'bg-transparent text-text-secondary hover:bg-subtle hover:text-text-primary'
                        }`}
                        onClick={() => {
                          setActiveQuestionId(q.id);
                          jumpToSegment(q.citedSegmentId);
                        }}
                      >
                        {q.prompt}
                      </button>
                    );
                  })}
                </div>

                <p className="text-sm leading-relaxed text-text-primary m-0">
                  {activeQuestion.answer}
                </p>

                <button
                  type="button"
                  className="inline-flex items-center mt-3 px-2 py-1 rounded-xs border border-accent-border bg-accent-dim text-accent text-sm font-semibold tabular-nums cursor-pointer transition-colors hover:border-accent hover:bg-accent-dim2"
                  onClick={() => jumpToSegment(activeQuestion.citedSegmentId)}
                >
                  Jump to {activeQuestion.citedLabel}
                </button>
              </div>
            )}

            {tab === 'subtitles' && (
              <div>
                <div
                  className="inline-flex p-0.5 rounded-md bg-base border border-border-subtle"
                  role="tablist"
                  aria-label="Subtitle export format"
                >
                  {(['srt', 'vtt'] as const).map((fmt) => (
                    <button
                      key={fmt}
                      type="button"
                      role="tab"
                      aria-selected={exportFormat === fmt}
                      className={`px-3 py-1 rounded-sm text-sm font-medium transition-colors cursor-pointer ${
                        exportFormat === fmt
                          ? 'bg-surface text-text-primary shadow-xs'
                          : 'text-text-secondary hover:text-text-primary'
                      }`}
                      onClick={() => setExportFormat(fmt)}
                    >
                      {fmt === 'srt' ? 'SRT' : 'WebVTT'}
                    </button>
                  ))}
                </div>

                <pre className="mt-2.5 m-0 p-3.5 rounded-md bg-base border border-border-subtle font-sans text-sm leading-relaxed text-text-secondary tabular-nums whitespace-pre-wrap overflow-x-auto">
                  {formattedExport}
                </pre>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
