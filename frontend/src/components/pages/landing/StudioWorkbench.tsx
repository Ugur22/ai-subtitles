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
  const [showOriginal, setShowOriginal] = useState(true);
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
    config: { tension: 380, friction: 39 }, // critically damped (damping ≈ 1.0)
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
    const nextIndex = segmentIndexForPercent(pct);
    setActiveIndex(nextIndex);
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
              `${i + 1}\n${seg.srtRange}\n${seg.speaker}: ${seg.translated}`
          )
          .join('\n\n')
      : `WEBVTT\n\n${DEMO_SEGMENTS.slice(0, 3)
          .map((seg) => `${seg.vttRange}\n<v ${seg.speaker}>${seg.translated}`)
          .join('\n\n')}`;

  return (
    <div className="lp-workbench" aria-label="Interactive AI Subs studio preview">
      {/* Top workspace chrome mirroring the real video view */}
      <div className="lp-wb-topbar">
        <div className="lp-wb-file">
          <span className="lp-wb-filename">studio_documentary_cut.mp4</span>
          <span className="lp-wb-filemeta lp-tabular">42:38 · FR</span>
        </div>

        <button
          type="button"
          className="lp-wb-export-trigger"
          onClick={() => setTab(tab === 'subtitles' ? 'transcript' : 'subtitles')}
          aria-pressed={tab === 'subtitles'}
        >
          <ArrowDownTrayIcon className="w-4 h-4" aria-hidden="true" />
          <span>Subtitles</span>
        </button>
      </div>

      {/* Main 2-column workspace: dark cinema player + transcript/chat inspector */}
      <div className="lp-wb-body">
        <div className="lp-cinema">
          <div className="lp-frame-wrap">
            <img
              src="/landing/documentary-frame.jpg"
              alt="Two industrial designers examining a brushed-aluminum prototype on a sunlit studio workbench"
              className="lp-frame-img"
              width={1280}
              height={720}
            />
          </div>

          {/* Real-app letterbox subtitle strip below the video */}
          <div
            key={activeSegment.id}
            className="lp-cinema-sub lp-swap"
            aria-live="polite"
          >
            {activeSegment.translated}
          </div>

          {/* Player controls + 1:1 pointer-tracked multi-speaker scrub bar */}
          <div className="lp-cinema-controls">
            <div className="lp-cinema-row">
              <div className="lp-cinema-left">
                <button
                  type="button"
                  className="lp-cinema-icon-btn"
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
                  className="w-4 h-4 lp-cinema-vol-icon"
                  aria-hidden="true"
                />
                <span className="lp-cinema-vol-track" aria-hidden="true">
                  <span className="lp-cinema-vol-fill" />
                </span>
              </div>

              <span className="lp-cinema-time lp-tabular">
                {activeSegment.startLabel} / 42:38
              </span>
            </div>

            <div
              ref={scrubRef}
              className={`lp-scrub-bar ${dragPct !== null ? 'is-scrubbing' : ''}`}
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
              <div className="lp-scrub-slices" aria-hidden="true">
                {TIMELINE_SLICES.map((color, i) => (
                  <span
                    key={i}
                    className="lp-scrub-slice"
                    style={{ backgroundColor: color }}
                  />
                ))}
              </div>
              <div
                className="lp-scrub-played"
                style={{ width: `${displayedPct}%` }}
                aria-hidden="true"
              />
              <span
                className="lp-scrub-thumb"
                style={{ left: `${displayedPct}%` }}
                aria-hidden="true"
              />
            </div>
          </div>
        </div>

        {/* Right: Transcript / Chat / Subtitles inspector */}
        <div className="lp-inspector">
          <div className="lp-inspector-tabs" role="tablist" aria-label="Workspace panels">
            {INSPECTOR_TABS.map((item) => (
              <button
                key={item.id}
                ref={(el) => {
                  tabRefs.current[item.id] = el;
                }}
                type="button"
                role="tab"
                aria-selected={tab === item.id}
                className="lp-underline-tab"
                onClick={() => setTab(item.id)}
              >
                {item.label}
              </button>
            ))}
            <animated.span
              className="lp-tab-indicator"
              aria-hidden="true"
              style={{
                width: tabIndicatorSpring.width,
                opacity: tabIndicatorSpring.opacity,
                transform: tabIndicatorSpring.x.to((x) => `translateX(${x}px)`),
              }}
            />
          </div>

          {tab === 'transcript' && (
            <div className="lp-filter-bar">
              <button
                type="button"
                className={`lp-filter-toggle ${showOriginal ? 'is-on' : ''}`}
                onClick={() => setShowOriginal((prev) => !prev)}
                aria-pressed={showOriginal}
              >
                Original
              </button>
              <span className="lp-filter-meta">Speakers (3)</span>
            </div>
          )}

          <div key={tab} className="lp-inspector-body lp-swap" role="tabpanel">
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
                    className={`lp-seg-card ${isCurrent ? 'is-active' : ''}`}
                  >
                    <span className="lp-seg-meta">
                      <span className="lp-seg-time lp-tabular">
                        {seg.startLabel}
                      </span>
                      <span className="lp-seg-speaker">
                        <span
                          className="lp-seg-dot"
                          style={{ backgroundColor: seg.speakerColorVar }}
                          aria-hidden="true"
                        />
                        {seg.speaker}
                      </span>
                      {seg.audioCue && (
                        <span className="lp-row-cue">{seg.audioCue}</span>
                      )}
                    </span>

                    <span className="lp-seg-translation">{seg.translated}</span>

                    {showOriginal && (
                      <span className="lp-seg-original">
                        Original: {seg.original}
                      </span>
                    )}
                  </button>
                );
              })}

            {tab === 'chat' && (
              <div>
                <div
                  className="lp-qa-list"
                  role="tablist"
                  aria-label="Sample video questions"
                >
                  {DEMO_QUESTIONS.map((q) => (
                    <button
                      key={q.id}
                      type="button"
                      role="tab"
                      aria-selected={activeQuestion.id === q.id}
                      className="lp-qa-prompt"
                      onClick={() => {
                        setActiveQuestionId(q.id);
                        jumpToSegment(q.citedSegmentId);
                      }}
                    >
                      {q.prompt}
                    </button>
                  ))}
                </div>

                <p className="lp-qa-answer">{activeQuestion.answer}</p>

                <button
                  type="button"
                  className="lp-qa-cite"
                  onClick={() => jumpToSegment(activeQuestion.citedSegmentId)}
                >
                  Jump to {activeQuestion.citedLabel}
                </button>
              </div>
            )}

            {tab === 'subtitles' && (
              <div>
                <div
                  className="lp-segmented"
                  role="tablist"
                  aria-label="Subtitle export format"
                >
                  <button
                    type="button"
                    role="tab"
                    aria-selected={exportFormat === 'srt'}
                    className="lp-segmented-tab"
                    onClick={() => setExportFormat('srt')}
                  >
                    SRT
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={exportFormat === 'vtt'}
                    className="lp-segmented-tab"
                    onClick={() => setExportFormat('vtt')}
                  >
                    WebVTT
                  </button>
                </div>

                <pre className="lp-export-block">{formattedExport}</pre>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
