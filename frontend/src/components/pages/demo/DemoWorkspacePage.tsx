import React, { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowDownTrayIcon,
  ArrowRightIcon,
  ArrowUpTrayIcon,
  MagnifyingGlassIcon,
  MicrophoneIcon,
  PaperAirplaneIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { PauseIcon, PlayIcon } from '@heroicons/react/24/solid';
import {
  DEMO_QUESTIONS,
  DEMO_SEGMENTS,
  SITE_CONFIG,
  TIMELINE_SLICES,
  type DemoQuestion,
  type DemoSegment,
} from '../landing/demoData';
import { trackDemoEvent } from '../../../utils/analytics';

interface DemoSpeakerMeta {
  name: string;
  colorVar: string;
  role: string;
}

interface DemoSegmentPayload extends DemoSegment {
  frameCaption?: string;
}

interface DemoWorkspacePayload {
  id: string;
  filename: string;
  title: string;
  durationLabel: string;
  sourceNote: string;
  language: string;
  speakers: DemoSpeakerMeta[];
  segments: DemoSegmentPayload[];
  questions: DemoQuestion[];
}

type WorkspaceTab = 'transcript' | 'chat' | 'export';
type ExportFormat = 'srt' | 'vtt';
type SignupTrigger = 'upload' | 'enroll' | 'ask' | 'export';

const CTA_BASE =
  'group inline-flex items-center justify-center gap-2 rounded-md border border-transparent bg-text-primary text-base dark:bg-accent dark:text-accent-text text-sm font-semibold tracking-[-0.01em] whitespace-nowrap transition duration-150 hover:opacity-90 active:scale-[0.97]';

const FALLBACK_PAYLOAD: DemoWorkspacePayload = {
  id: 'apollo-11-demo',
  filename: 'apollo_11_launch_1969.mp4',
  title: 'Apollo 11 Launch & Mission Control (1969)',
  durationLabel: '05:00',
  sourceNote: 'NASA Archive (Public Domain) · Illustrative demo data',
  language: 'English',
  speakers: [
    { name: 'Launch Control', colorVar: 'var(--sp-1)', role: 'Kennedy Space Center' },
    { name: 'Public Affairs', colorVar: 'var(--sp-2)', role: 'Launch commentary' },
    { name: 'Houston', colorVar: 'var(--sp-3)', role: 'Mission Control' },
  ],
  segments: DEMO_SEGMENTS.map((seg) => ({
    ...seg,
    frameCaption: seg.imageAlt,
  })),
  questions: DEMO_QUESTIONS,
};

const MODAL_COPY: Record<
  SignupTrigger,
  { heading: string; description: string }
> = {
  upload: {
    heading: 'Upload your own recordings',
    description:
      'Create a free beta account to transcribe multi-hour video and audio files with resumable uploads and speaker diarization.',
  },
  enroll: {
    heading: 'Remember speakers across uploads',
    description:
      'Create a free beta account to enroll voiceprints once so returning speakers are recognised by name in every future upload.',
  },
  ask: {
    heading: 'Ask free-form questions about any video',
    description:
      'The three suggested questions above are cached for instant preview. Create a free beta account to ask your own questions across speech, visuals, and sound.',
  },
  export: {
    heading: 'Export subtitles for your own recordings',
    description:
      'Create a free beta account to generate and download SRT or WebVTT subtitles for your own videos in original or translated English.',
  },
};

export const DemoWorkspacePage: React.FC = () => {
  const [payload, setPayload] = useState<DemoWorkspacePayload>(FALLBACK_PAYLOAD);
  const [activeIndex, setActiveIndex] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [tab, setTab] = useState<WorkspaceTab>('transcript');
  const [speakerFilter, setSpeakerFilter] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [activeQuestionId, setActiveQuestionId] = useState(
    FALLBACK_PAYLOAD.questions[0].id
  );
  const [customQuestion, setCustomQuestion] = useState('');
  const [exportFormat, setExportFormat] = useState<ExportFormat>('srt');
  const [signupTrigger, setSignupTrigger] = useState<SignupTrigger | null>(null);

  useEffect(() => {
    trackDemoEvent('demo_viewed', { source: 'demo_workspace' });
  }, []);

  useEffect(() => {
    if (typeof fetch !== 'function' || import.meta.env.MODE === 'test') return;
    let cancelled = false;
    fetch('/demo/apollo11.json')
      .then((res) => (res.ok ? res.json() : null))
      .then((data: DemoWorkspacePayload | null) => {
        if (!cancelled && data && Array.isArray(data.segments) && data.segments.length > 0) {
          setPayload(data);
        }
      })
      .catch(() => {
        // Fallback payload is already active
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!isPlaying) return;
    const id = window.setTimeout(() => {
      setActiveIndex((prev) => (prev + 1) % payload.segments.length);
    }, 3400);
    return () => window.clearTimeout(id);
  }, [isPlaying, activeIndex, payload.segments.length]);

  const activeSegment = payload.segments[activeIndex] ?? payload.segments[0];
  const activeQuestion =
    payload.questions.find((q) => q.id === activeQuestionId) ??
    payload.questions[0];

  const filteredSegments = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return payload.segments.filter((seg) => {
      if (speakerFilter && seg.speaker !== speakerFilter) return false;
      if (!q) return true;
      return (
        seg.text.toLowerCase().includes(q) ||
        seg.speaker.toLowerCase().includes(q) ||
        (seg.audioCue && seg.audioCue.toLowerCase().includes(q))
      );
    });
  }, [payload.segments, speakerFilter, searchQuery]);

  const formattedExport = useMemo(() => {
    if (exportFormat === 'srt') {
      return payload.segments
        .map((seg, i) => `${i + 1}\n${seg.srtRange}\n${seg.speaker}: ${seg.text}`)
        .join('\n\n');
    }
    return `WEBVTT\n\n${payload.segments
      .map((seg) => `${seg.vttRange}\n<v ${seg.speaker}>${seg.text}`)
      .join('\n\n')}`;
  }, [exportFormat, payload.segments]);

  const openSignupModal = (trigger: SignupTrigger) => {
    setSignupTrigger(trigger);
    trackDemoEvent('demo_signup_modal_open', { source: 'demo_workspace', trigger });
  };

  const jumpToSegment = (segmentId: string) => {
    const idx = payload.segments.findIndex((s) => s.id === segmentId);
    if (idx !== -1) {
      setActiveIndex(idx);
      setIsPlaying(false);
    }
  };

  const handleDownloadDemoSubtitles = () => {
    const blob = new Blob([formattedExport], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `apollo_11_demo.${exportFormat}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleCustomQuestionSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!customQuestion.trim()) return;
    openSignupModal('ask');
  };

  return (
    <div className="min-h-screen bg-base text-text-primary font-sans text-base leading-relaxed">
      {/* Compact demo workspace header */}
      <header className="sticky top-0 z-40 border-b border-border-subtle lp-header-scrolled">
        <div className="w-full max-w-page mx-auto px-5 sm:px-10 flex items-center justify-between gap-4 h-[68px]">
          <div className="flex items-center gap-3 min-w-0">
            <Link
              to="/"
              className="inline-flex items-center gap-2.5 text-text-primary text-[1.1875rem] font-bold tracking-[-0.025em] whitespace-nowrap shrink-0"
            >
              <img
                src="/subtitle-icon.svg?v=5"
                alt=""
                aria-hidden="true"
                className="w-8 h-8 rounded-lg block"
                width={32}
                height={32}
              />
              <span>AI Subs</span>
            </Link>
            <span className="hidden sm:inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-accent-dim text-accent border border-accent-border">
              Interactive demo · No account required
            </span>
          </div>

          <div className="flex items-center gap-3 shrink-0">
            <button
              type="button"
              onClick={() => openSignupModal('upload')}
              className="inline-flex items-center gap-1.5 h-9 px-3 rounded-sm border border-border-subtle text-text-secondary text-sm font-medium transition-colors hover:text-text-primary hover:bg-subtle hover:border-border-default"
            >
              <ArrowUpTrayIcon className="w-4 h-4" aria-hidden="true" />
              <span className="hidden sm:inline">Upload your own</span>
            </button>
            <Link
              to="/register"
              className={`${CTA_BASE} h-9 px-4`}
              onClick={() =>
                trackDemoEvent('demo_try_free_click', { source: 'demo_header' })
              }
            >
              Try it free
            </Link>
          </div>
        </div>
      </header>

      <main className="w-full max-w-page mx-auto px-5 sm:px-10 py-8 sm:py-10">
        {/* Title + file info bar */}
        <div className="flex flex-wrap items-baseline justify-between gap-3 mb-6">
          <div>
            <h1 className="text-xl sm:text-2xl font-semibold tracking-tight text-text-primary m-0">
              {payload.title}
            </h1>
            <p className="text-sm mt-1 m-0 text-text-tertiary">
              {payload.filename} · {payload.durationLabel} · {payload.sourceNote}
            </p>
          </div>

          <Link
            to="/"
            className="text-sm font-medium text-text-secondary hover:text-accent transition-colors"
          >
            ← Back to overview
          </Link>
        </div>

        {/* Main 2-column demo studio */}
        <div className="border border-border-default rounded-xl bg-surface shadow-lg overflow-hidden">
          <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
            {/* Left: cinema player + timeline + keyframes */}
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

              <div
                key={activeSegment.id}
                className="min-h-[4.25rem] px-5 py-3.5 flex items-center justify-center text-center text-sm sm:text-[0.9375rem] leading-snug text-white/95 bg-[#05070a] border-t border-white/10 lp-swap"
                aria-live="polite"
              >
                {activeSegment.text}
              </div>

              <div className="px-4 py-3.5 flex flex-col gap-2.5 bg-[#0c0f14] border-t border-white/10">
                <div className="flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <button
                      type="button"
                      className="inline-flex items-center justify-center w-8 h-8 rounded-full bg-white/10 text-white hover:bg-white/20 active:scale-95 transition"
                      onClick={() => setIsPlaying((prev) => !prev)}
                      aria-label={isPlaying ? 'Pause walkthrough' : 'Play walkthrough'}
                      aria-pressed={isPlaying}
                    >
                      {isPlaying ? (
                        <PauseIcon className="w-4 h-4" aria-hidden="true" />
                      ) : (
                        <PlayIcon className="w-4 h-4" aria-hidden="true" />
                      )}
                    </button>
                    <span className="text-xs font-medium text-white/85">
                      {activeSegment.speaker}
                    </span>
                    {activeSegment.audioCue && (
                      <span className="px-2 py-0.5 rounded-xs text-xs font-medium bg-white/10 text-white/80">
                        {activeSegment.audioCue}
                      </span>
                    )}
                  </div>

                  <span className="text-sm text-white/70 tabular-nums">
                    {activeSegment.startLabel} / {payload.durationLabel}
                  </span>
                </div>

                <div className="relative h-5 flex items-center" aria-hidden="true">
                  <div className="w-full h-1.5 rounded-full overflow-hidden flex gap-px opacity-85">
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
                    style={{ width: `${activeSegment.progressPct}%` }}
                  />
                  <span
                    className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3.5 h-3.5 rounded-full bg-white shadow pointer-events-none"
                    style={{ left: `${activeSegment.progressPct}%` }}
                  />
                </div>
              </div>

              {/* Indexed keyframes strip */}
              <div className="p-4 border-t border-white/10 bg-black/30">
                <p className="text-xs font-medium uppercase tracking-wider mb-2.5 m-0 text-white/60">
                  Indexed keyframes
                </p>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  {payload.segments.map((seg, idx) => {
                    const isSelected = idx === activeIndex;
                    return (
                      <button
                        key={seg.id}
                        type="button"
                        onClick={() => {
                          setActiveIndex(idx);
                          setIsPlaying(false);
                        }}
                        className={`text-left rounded-md overflow-hidden border transition-colors bg-white/5 ${
                          isSelected
                            ? 'border-accent'
                            : 'border-white/15 hover:border-white/30'
                        }`}
                      >
                        <img
                          src={seg.imageSrc}
                          alt={seg.imageAlt}
                          className="w-full h-14 object-cover block"
                          loading="lazy"
                        />
                        <div className="px-2 py-1">
                          <span className="text-xs font-medium tabular-nums block text-white/90">
                            {seg.startLabel}
                          </span>
                        </div>
                      </button>
                    );
                  })}
                </div>
                {activeSegment.frameCaption && (
                  <p className="text-xs mt-2.5 m-0 text-white/75">
                    {activeSegment.frameCaption}
                  </p>
                )}
              </div>
            </div>

            {/* Right: Transcript / Ask / Export inspector */}
            <div className="flex flex-col bg-surface min-h-[420px]">
              <div
                className="flex items-center gap-1 px-4 border-b border-border-subtle"
                role="tablist"
                aria-label="Demo workspace panels"
              >
                {(
                  [
                    { id: 'transcript', label: 'Transcript' },
                    { id: 'chat', label: 'Ask video' },
                    { id: 'export', label: 'Export' },
                  ] as const
                ).map((item) => {
                  const selected = tab === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      role="tab"
                      aria-selected={selected}
                      className={`px-3 py-3 text-sm font-medium border-b-2 transition-colors cursor-pointer ${
                        selected
                          ? 'text-text-primary border-accent'
                          : 'text-text-secondary border-transparent hover:text-text-primary'
                      }`}
                      onClick={() => setTab(item.id)}
                    >
                      {item.label}
                    </button>
                  );
                })}
              </div>

              {tab === 'transcript' && (
                <div className="px-4 py-3 border-b border-border-subtle space-y-2.5">
                  <div className="relative">
                    <MagnifyingGlassIcon
                      className="w-4 h-4 absolute left-2.5 top-1/2 -translate-y-1/2 text-text-tertiary"
                      aria-hidden="true"
                    />
                    <input
                      type="search"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Search transcript or sound cues…"
                      aria-label="Search demo transcript"
                      className="w-full pl-8 pr-3 py-1.5 text-sm rounded-md border border-border-default bg-transparent text-text-primary placeholder:text-text-tertiary focus:outline-none focus:border-accent"
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setSpeakerFilter(null)}
                      className={`px-2.5 py-1 rounded-xs text-xs font-medium border transition-colors ${
                        speakerFilter === null
                          ? 'bg-accent-dim border-accent-border text-accent'
                          : 'bg-transparent border-border-subtle text-text-secondary hover:text-text-primary'
                      }`}
                    >
                      All ({payload.speakers.length})
                    </button>
                    {payload.speakers.map((sp) => (
                      <button
                        key={sp.name}
                        type="button"
                        onClick={() =>
                          setSpeakerFilter((prev) =>
                            prev === sp.name ? null : sp.name
                          )
                        }
                        className={`px-2.5 py-1 rounded-xs text-xs font-medium border transition-colors ${
                          speakerFilter === sp.name
                            ? 'bg-accent-dim border-accent-border text-accent'
                            : 'bg-transparent border-border-subtle text-text-secondary hover:text-text-primary'
                        }`}
                      >
                        {sp.name}
                      </button>
                    ))}
                    <button
                      type="button"
                      onClick={() => openSignupModal('enroll')}
                      className="inline-flex items-center gap-1 text-xs font-medium ml-auto px-2 py-1 rounded text-accent hover:bg-accent-dim transition-colors"
                    >
                      <MicrophoneIcon className="w-3.5 h-3.5" aria-hidden="true" />
                      Enroll voice
                    </button>
                  </div>
                </div>
              )}

              <div className="flex-1 p-4 flex flex-col gap-2 overflow-y-auto" role="tabpanel">
                {tab === 'transcript' && (
                  <>
                    {filteredSegments.length === 0 ? (
                      <p className="text-sm py-6 text-center text-text-tertiary">
                        No matching lines in this clip.
                      </p>
                    ) : (
                      filteredSegments.map((seg) => {
                        const isCurrent = seg.id === activeSegment.id;
                        return (
                          <button
                            key={seg.id}
                            type="button"
                            onClick={() => jumpToSegment(seg.id)}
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
                      })
                    )}
                  </>
                )}

                {tab === 'chat' && (
                  <div className="space-y-4">
                    <p className="text-sm text-text-tertiary m-0">
                      Illustrative walkthrough · Cached answers for instant preview
                    </p>
                    <div
                      className="flex flex-col border-b border-border-subtle pb-2.5"
                      role="tablist"
                      aria-label="Suggested demo questions"
                    >
                      {payload.questions.map((q) => {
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

                    <div>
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

                    <form
                      onSubmit={handleCustomQuestionSubmit}
                      className="pt-4 border-t border-border-subtle"
                    >
                      <label
                        htmlFor="demo-custom-question"
                        className="block text-xs font-medium mb-1.5 text-text-tertiary"
                      >
                        Ask your own question
                      </label>
                      <div className="flex gap-2">
                        <input
                          id="demo-custom-question"
                          type="text"
                          value={customQuestion}
                          onChange={(e) => setCustomQuestion(e.target.value)}
                          placeholder="e.g. Who speaks after tower clear?"
                          className="flex-1 px-3 py-1.5 text-sm rounded-md border border-border-default bg-transparent text-text-primary placeholder:text-text-tertiary focus:outline-none focus:border-accent"
                        />
                        <button
                          type="submit"
                          className={`${CTA_BASE} h-9 px-3`}
                          aria-label="Ask question"
                        >
                          <PaperAirplaneIcon className="w-4 h-4" aria-hidden="true" />
                        </button>
                      </div>
                    </form>
                  </div>
                )}

                {tab === 'export' && (
                  <div className="space-y-4">
                    <div className="flex items-center justify-between gap-2">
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

                      <button
                        type="button"
                        onClick={handleDownloadDemoSubtitles}
                        className="inline-flex items-center gap-1.5 h-9 px-3 rounded-sm border border-border-subtle text-text-secondary text-sm font-medium transition-colors hover:text-text-primary hover:bg-subtle hover:border-border-default"
                      >
                        <ArrowDownTrayIcon className="w-4 h-4" aria-hidden="true" />
                        <span>Download sample</span>
                      </button>
                    </div>

                    <pre className="m-0 p-3.5 rounded-md bg-base border border-border-subtle font-sans text-sm leading-relaxed text-text-secondary tabular-nums whitespace-pre-wrap overflow-x-auto">
                      {formattedExport}
                    </pre>

                    <button
                      type="button"
                      onClick={() => openSignupModal('export')}
                      className={`${CTA_BASE} h-11 px-5 w-full`}
                    >
                      <span>Export subtitles for your own video</span>
                      <ArrowRightIcon
                        className="w-[15px] h-[15px] shrink-0 transition-transform duration-150 group-hover:translate-x-0.5"
                        aria-hidden="true"
                      />
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Bottom conversion banner */}
        <section className="mt-8 rounded-xl p-6 flex flex-wrap items-center justify-between gap-4 border border-border-subtle bg-surface">
          <div>
            <h2 className="text-base font-semibold text-text-primary m-0">
              Ready to try it on your own recordings?
            </h2>
            <p className="text-sm mt-1 m-0 text-text-secondary">
              Free while in beta · No credit card · Handles files up to{' '}
              {SITE_CONFIG.betaMaxFileHours} hours.
            </p>
          </div>
          <Link
            to="/register"
            className={`${CTA_BASE} h-11 px-5`}
            onClick={() =>
              trackDemoEvent('demo_try_free_click', { source: 'demo_banner' })
            }
          >
            <span>Try it free</span>
            <ArrowRightIcon
              className="w-[15px] h-[15px] shrink-0 transition-transform duration-150 group-hover:translate-x-0.5"
              aria-hidden="true"
            />
          </Link>
        </section>
      </main>

      {/* Sign-up modal for account-gated actions */}
      {signupTrigger && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="demo-signup-modal-title"
          onClick={() => setSignupTrigger(null)}
        >
          <div
            className="w-full max-w-md rounded-xl p-6 border border-border-default bg-surface shadow-lg"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4 mb-3">
              <h2
                id="demo-signup-modal-title"
                className="text-lg font-semibold text-text-primary m-0"
              >
                {MODAL_COPY[signupTrigger].heading}
              </h2>
              <button
                type="button"
                onClick={() => setSignupTrigger(null)}
                aria-label="Close modal"
                className="p-1 rounded text-text-tertiary hover:text-text-primary transition-colors"
              >
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            <p className="text-sm leading-relaxed mb-4 text-text-secondary">
              {MODAL_COPY[signupTrigger].description}
            </p>

            <ul className="text-sm space-y-1.5 mb-6 pl-4 list-disc text-text-secondary">
              <li>
                Upload video or audio up to {SITE_CONFIG.betaMaxFileHours} hours (4 GB max)
              </li>
              <li>Automatic speaker separation, voice memory, and face search</li>
              <li>Free-form chat with clickable timestamps and SRT/WebVTT export</li>
            </ul>

            <div className="flex flex-col gap-2.5">
              <Link
                to="/register"
                className={`${CTA_BASE} h-11 px-5 w-full`}
                onClick={() =>
                  trackDemoEvent('demo_try_free_click', {
                    source: 'demo_modal',
                    trigger: signupTrigger,
                  })
                }
              >
                <span>Try it free</span>
                <ArrowRightIcon
                  className="w-[15px] h-[15px] shrink-0 transition-transform duration-150 group-hover:translate-x-0.5"
                  aria-hidden="true"
                />
              </Link>
              <div className="flex items-center justify-between text-sm pt-1">
                <Link
                  to="/login"
                  className="text-text-secondary hover:text-accent transition-colors"
                >
                  Already have an account? Sign in
                </Link>
                <button
                  type="button"
                  onClick={() => setSignupTrigger(null)}
                  className="text-text-secondary hover:text-accent transition-colors"
                >
                  Keep exploring
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
