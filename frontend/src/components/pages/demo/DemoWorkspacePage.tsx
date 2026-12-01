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
    <div className="lp-root">
      {/* Compact demo workspace header */}
      <header className="lp-header is-scrolled">
        <div className="lp-container lp-header-inner">
          <div className="flex items-center gap-3 min-w-0">
            <Link to="/" className="lp-brand">
              <img
                src="/subtitle-icon.svg?v=5"
                alt=""
                aria-hidden="true"
                className="lp-brand-icon"
                width={32}
                height={32}
              />
              <span>AI Subs</span>
            </Link>
            <span
              className="hidden sm:inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium"
              style={{
                background: 'var(--accent-dim)',
                color: 'var(--accent)',
                border: '1px solid var(--accent-border)',
              }}
            >
              Interactive demo · No account required
            </span>
          </div>

          <div className="lp-header-actions">
            <button
              type="button"
              onClick={() => openSignupModal('upload')}
              className="lp-github-pill"
            >
              <ArrowUpTrayIcon className="w-4 h-4" aria-hidden="true" />
              <span className="hidden sm:inline">Upload your own</span>
            </button>
            <Link
              to="/register"
              className="lp-cta lp-cta--compact"
              onClick={() =>
                trackDemoEvent('demo_try_free_click', { source: 'demo_header' })
              }
            >
              Try it free
            </Link>
          </div>
        </div>
      </header>

      <main className="lp-container py-8 sm:py-10">
        {/* Title + file info bar */}
        <div className="flex flex-wrap items-baseline justify-between gap-3 mb-6">
          <div>
            <h1
              className="text-xl sm:text-2xl font-semibold tracking-tight m-0"
              style={{ color: 'var(--text-primary)' }}
            >
              {payload.title}
            </h1>
            <p className="text-sm mt-1 m-0" style={{ color: 'var(--text-tertiary)' }}>
              {payload.filename} · {payload.durationLabel} · {payload.sourceNote}
            </p>
          </div>

          <Link to="/" className="lp-secondary-link">
            ← Back to overview
          </Link>
        </div>

        {/* Main 2-column demo studio */}
        <div className="lp-workbench">
          <div className="lp-wb-body">
            {/* Left: cinema player + timeline + keyframes */}
            <div className="lp-cinema">
              <div className="lp-frame-wrap">
                <img
                  key={activeSegment.imageSrc}
                  src={activeSegment.imageSrc}
                  alt={activeSegment.imageAlt}
                  className="lp-frame-img lp-frame-fade"
                  width={1280}
                  height={720}
                />
              </div>

              <div
                key={activeSegment.id}
                className="lp-cinema-sub lp-swap"
                aria-live="polite"
              >
                {activeSegment.text}
              </div>

              <div className="lp-cinema-controls">
                <div className="lp-cinema-row">
                  <div className="lp-cinema-left">
                    <button
                      type="button"
                      className="lp-cinema-icon-btn"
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
                    <span className="text-xs font-medium" style={{ color: '#d4d8e1' }}>
                      {activeSegment.speaker}
                    </span>
                    {activeSegment.audioCue && (
                      <span className="lp-row-cue">{activeSegment.audioCue}</span>
                    )}
                  </div>

                  <span className="lp-cinema-time lp-tabular">
                    {activeSegment.startLabel} / {payload.durationLabel}
                  </span>
                </div>

                <div className="lp-scrub-bar" aria-hidden="true">
                  <div className="lp-scrub-slices">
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
                    style={{ width: `${activeSegment.progressPct}%` }}
                  />
                  <span
                    className="lp-scrub-thumb"
                    style={{ left: `${activeSegment.progressPct}%` }}
                  />
                </div>
              </div>

              {/* Indexed keyframes strip */}
              <div
                className="p-4 border-t"
                style={{
                  borderColor: 'rgba(255, 255, 255, 0.08)',
                  background: 'rgba(0, 0, 0, 0.25)',
                }}
              >
                <p
                  className="text-xs font-medium uppercase tracking-wider mb-2.5 m-0"
                  style={{ color: '#9ca3af' }}
                >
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
                        className="text-left rounded-md overflow-hidden border transition-colors"
                        style={{
                          borderColor: isSelected
                            ? 'var(--accent)'
                            : 'rgba(255, 255, 255, 0.12)',
                          background: 'rgba(255, 255, 255, 0.04)',
                        }}
                      >
                        <img
                          src={seg.imageSrc}
                          alt={seg.imageAlt}
                          className="w-full h-14 object-cover block"
                          loading="lazy"
                        />
                        <div className="px-2 py-1">
                          <span
                            className="text-xs font-medium lp-tabular block"
                            style={{ color: '#e5e7eb' }}
                          >
                            {seg.startLabel}
                          </span>
                        </div>
                      </button>
                    );
                  })}
                </div>
                {activeSegment.frameCaption && (
                  <p className="text-xs mt-2.5 m-0" style={{ color: '#cbd5e1' }}>
                    {activeSegment.frameCaption}
                  </p>
                )}
              </div>
            </div>

            {/* Right: Transcript / Ask / Export inspector */}
            <div className="lp-inspector">
              <div
                className="lp-inspector-tabs"
                role="tablist"
                aria-label="Demo workspace panels"
              >
                {(
                  [
                    { id: 'transcript', label: 'Transcript' },
                    { id: 'chat', label: 'Ask video' },
                    { id: 'export', label: 'Export' },
                  ] as const
                ).map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    role="tab"
                    aria-selected={tab === item.id}
                    className="lp-underline-tab"
                    onClick={() => setTab(item.id)}
                  >
                    {item.label}
                  </button>
                ))}
              </div>

              {tab === 'transcript' && (
                <div
                  className="px-4 py-3 border-b space-y-2.5"
                  style={{ borderColor: 'var(--border-subtle)' }}
                >
                  <div className="relative">
                    <MagnifyingGlassIcon
                      className="w-4 h-4 absolute left-2.5 top-1/2 -translate-y-1/2"
                      style={{ color: 'var(--text-tertiary)' }}
                      aria-hidden="true"
                    />
                    <input
                      type="search"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Search transcript or sound cues…"
                      aria-label="Search demo transcript"
                      className="w-full pl-8 pr-3 py-1.5 text-sm rounded-md border bg-transparent"
                      style={{
                        borderColor: 'var(--border-default)',
                        color: 'var(--text-primary)',
                      }}
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setSpeakerFilter(null)}
                      className={`lp-filter-toggle ${speakerFilter === null ? 'is-on' : ''}`}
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
                        className={`lp-filter-toggle ${speakerFilter === sp.name ? 'is-on' : ''}`}
                      >
                        {sp.name}
                      </button>
                    ))}
                    <button
                      type="button"
                      onClick={() => openSignupModal('enroll')}
                      className="inline-flex items-center gap-1 text-xs font-medium ml-auto px-2 py-1 rounded"
                      style={{ color: 'var(--accent)' }}
                    >
                      <MicrophoneIcon className="w-3.5 h-3.5" aria-hidden="true" />
                      Enroll voice
                    </button>
                  </div>
                </div>
              )}

              <div className="lp-inspector-body" role="tabpanel">
                {tab === 'transcript' && (
                  <>
                    {filteredSegments.length === 0 ? (
                      <p
                        className="text-sm py-6 text-center"
                        style={{ color: 'var(--text-tertiary)' }}
                      >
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
                            <span className="lp-seg-translation">{seg.text}</span>
                          </button>
                        );
                      })
                    )}
                  </>
                )}

                {tab === 'chat' && (
                  <div className="space-y-4">
                    <p className="lp-qa-note">
                      Illustrative walkthrough · Cached answers for instant preview
                    </p>
                    <div
                      className="lp-qa-list"
                      role="tablist"
                      aria-label="Suggested demo questions"
                    >
                      {payload.questions.map((q) => (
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

                    <div>
                      <p className="lp-qa-answer">{activeQuestion.answer}</p>
                      <button
                        type="button"
                        className="lp-qa-cite"
                        onClick={() => jumpToSegment(activeQuestion.citedSegmentId)}
                      >
                        Jump to {activeQuestion.citedLabel}
                      </button>
                    </div>

                    <form
                      onSubmit={handleCustomQuestionSubmit}
                      className="pt-4 border-t"
                      style={{ borderColor: 'var(--border-subtle)' }}
                    >
                      <label
                        htmlFor="demo-custom-question"
                        className="block text-xs font-medium mb-1.5"
                        style={{ color: 'var(--text-tertiary)' }}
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
                          className="flex-1 px-3 py-1.5 text-sm rounded-md border bg-transparent"
                          style={{
                            borderColor: 'var(--border-default)',
                            color: 'var(--text-primary)',
                          }}
                        />
                        <button
                          type="submit"
                          className="lp-cta lp-cta--compact"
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

                      <button
                        type="button"
                        onClick={handleDownloadDemoSubtitles}
                        className="lp-github-pill"
                      >
                        <ArrowDownTrayIcon className="w-4 h-4" aria-hidden="true" />
                        <span>Download sample</span>
                      </button>
                    </div>

                    <pre className="lp-export-block">{formattedExport}</pre>

                    <button
                      type="button"
                      onClick={() => openSignupModal('export')}
                      className="lp-cta w-full"
                    >
                      <span>Export subtitles for your own video</span>
                      <ArrowRightIcon className="lp-cta-arrow" aria-hidden="true" />
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Bottom conversion banner */}
        <section
          className="mt-8 rounded-xl p-6 flex flex-wrap items-center justify-between gap-4 border"
          style={{
            background: 'var(--bg-surface)',
            borderColor: 'var(--border-subtle)',
          }}
        >
          <div>
            <h2
              className="text-base font-semibold m-0"
              style={{ color: 'var(--text-primary)' }}
            >
              Ready to try it on your own recordings?
            </h2>
            <p className="text-sm mt-1 m-0" style={{ color: 'var(--text-secondary)' }}>
              Free while in beta · No credit card · Handles files up to{' '}
              {SITE_CONFIG.betaMaxFileHours} hours.
            </p>
          </div>
          <Link
            to="/register"
            className="lp-cta"
            onClick={() =>
              trackDemoEvent('demo_try_free_click', { source: 'demo_banner' })
            }
          >
            <span>Try it free</span>
            <ArrowRightIcon className="lp-cta-arrow" aria-hidden="true" />
          </Link>
        </section>
      </main>

      {/* Sign-up modal for account-gated actions */}
      {signupTrigger && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          style={{ background: 'rgba(0, 0, 0, 0.6)', backdropFilter: 'blur(4px)' }}
          role="dialog"
          aria-modal="true"
          aria-labelledby="demo-signup-modal-title"
          onClick={() => setSignupTrigger(null)}
        >
          <div
            className="w-full max-w-md rounded-xl p-6 border shadow-xl"
            style={{
              background: 'var(--bg-surface)',
              borderColor: 'var(--border-default)',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4 mb-3">
              <h2
                id="demo-signup-modal-title"
                className="text-lg font-semibold m-0"
                style={{ color: 'var(--text-primary)' }}
              >
                {MODAL_COPY[signupTrigger].heading}
              </h2>
              <button
                type="button"
                onClick={() => setSignupTrigger(null)}
                aria-label="Close modal"
                className="p-1 rounded hover:opacity-80"
                style={{ color: 'var(--text-tertiary)' }}
              >
                <XMarkIcon className="w-5 h-5" />
              </button>
            </div>

            <p
              className="text-sm leading-relaxed mb-4"
              style={{ color: 'var(--text-secondary)' }}
            >
              {MODAL_COPY[signupTrigger].description}
            </p>

            <ul
              className="text-sm space-y-1.5 mb-6 pl-4 list-disc"
              style={{ color: 'var(--text-secondary)' }}
            >
              <li>Upload video or audio up to {SITE_CONFIG.betaMaxFileHours} hours (4 GB max)</li>
              <li>Automatic speaker separation, voice memory, and face search</li>
              <li>Free-form chat with clickable timestamps and SRT/WebVTT export</li>
            </ul>

            <div className="flex flex-col gap-2.5">
              <Link
                to="/register"
                className="lp-cta w-full"
                onClick={() =>
                  trackDemoEvent('demo_try_free_click', {
                    source: 'demo_modal',
                    trigger: signupTrigger,
                  })
                }
              >
                <span>Try it free</span>
                <ArrowRightIcon className="lp-cta-arrow" aria-hidden="true" />
              </Link>
              <div className="flex items-center justify-between text-sm pt-1">
                <Link to="/login" className="lp-secondary-link">
                  Already have an account? Sign in
                </Link>
                <button
                  type="button"
                  onClick={() => setSignupTrigger(null)}
                  className="lp-secondary-link"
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
