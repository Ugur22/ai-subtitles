import React, { useState } from 'react';
import {
  CheckCircleIcon,
  PlayCircleIcon,
  ViewfinderCircleIcon,
} from '@heroicons/react/24/outline';
import {
  RAG_FRAMES,
  RAG_SCENARIOS,
  RAG_STAGES,
  type RagFrame,
} from './demoData';

const LEFT_WAVE_BARS = [
  18, 42, 28, 62, 36, 22, 48, 72, 44, 30, 56, 82, 66, 38, 52, 74, 46, 26,
];
const CENTER_WAVE_BARS = [
  24, 38, 68, 86, 54, 72, 48, 62, 78, 42, 58, 34,
];
const RIGHT_WAVE_BARS = [
  32, 54, 76, 48, 64, 84, 58, 36, 70, 50, 28, 60, 74, 42, 30, 52, 38, 20,
];

export const AgenticRagShowcase: React.FC = () => {
  const [scenarioId, setScenarioId] = useState(RAG_SCENARIOS[0].id);
  const [stageIndex, setStageIndex] = useState<number>(2);
  const [focusedFrameId, setFocusedFrameId] = useState<string | null>(null);

  const scenario =
    RAG_SCENARIOS.find((item) => item.id === scenarioId) ?? RAG_SCENARIOS[0];

  const handleSelectScenario = (nextId: string) => {
    setScenarioId(nextId);
    setFocusedFrameId(null);
    setStageIndex(2);
  };

  const handleSelectStage = (idx: number) => {
    setStageIndex(idx);
  };

  const handleSelectFrame = (frameId: string) => {
    setFocusedFrameId((prev) => (prev === frameId ? null : frameId));
  };

  const activeFrame: RagFrame | null =
    RAG_FRAMES.find((f) => f.id === focusedFrameId) ??
    (scenario.investigatedFrameId
      ? RAG_FRAMES.find((f) => f.id === scenario.investigatedFrameId) ?? null
      : null);

  const isInvestigating = stageIndex >= 1;
  const isConnected = stageIndex >= 2;

  const isLeftFocused = focusedFrameId === 'frame-0115';
  const isCenterFocused =
    focusedFrameId === 'frame-0230' ||
    (focusedFrameId === null &&
      isInvestigating &&
      scenario.investigatedFrameId === 'frame-0230');
  const isRightFocused = focusedFrameId === 'frame-0350';

  const noteTime = activeFrame ? activeFrame.time : '01:15–03:50';
  const noteText = activeFrame
    ? scenario.waveformMode === 'silent-gap' && activeFrame.id === 'frame-0230'
      ? activeFrame.caption
      : activeFrame.dialogue
    : 'Episode and scene summaries cover all three archival chapters without scanning raw footage.';

  return (
    <div className="lp-rag-wrap">
      <div
        className="lp-rag-card"
        aria-label="Illustrative walkthrough of multimodal video retrieval"
      >
        {/* Top prompt bar + question selector */}
        <div className="lp-rag-header">
          <div className="lp-rag-eyebrow-row">
            <span className="lp-rag-eyebrow">Ask your video</span>
            <span className="lp-rag-meta lp-tabular">
              Illustrative walkthrough · NASA Apollo 11 Archive (Public Domain)
            </span>
          </div>

          <div
            className="lp-rag-questions"
            role="tablist"
            aria-label="Example retrieval questions"
          >
            {RAG_SCENARIOS.map((item) => {
              const selected = item.id === scenario.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  className="lp-rag-q-btn"
                  onClick={() => handleSelectScenario(item.id)}
                >
                  <span>{item.question}</span>
                </button>
              );
            })}
          </div>

          <div className="lp-rag-active-prompt">
            <p className="lp-rag-prompt-text">{scenario.question}</p>
            <span className="lp-rag-strategy">{scenario.strategyLabel}</span>
          </div>
        </div>

        {/* 3-frame documentary filmstrip reusing the hero workshop cut */}
        <div className="lp-rag-filmstrip" role="group" aria-label="Retrieved video frames">
          {RAG_FRAMES.map((frame) => {
            const isRetrieved = scenario.highlightedFrameIds.includes(frame.id);
            const isInspected =
              focusedFrameId === null &&
              isInvestigating &&
              scenario.investigatedFrameId === frame.id;
            const isFocused = focusedFrameId === frame.id;
            const isDimmed = !isRetrieved && !isFocused;

            return (
              <button
                key={frame.id}
                type="button"
                className={[
                  'lp-rag-frame-btn',
                  isInspected ? 'is-inspected' : '',
                  isFocused ? 'is-focused' : '',
                  isDimmed ? 'is-dimmed' : '',
                ]
                  .filter(Boolean)
                  .join(' ')}
                onClick={() => handleSelectFrame(frame.id)}
                aria-pressed={isFocused}
                aria-label={`Inspect frame at ${frame.time}: ${frame.label}`}
              >
                <span className="lp-rag-thumb-wrap">
                  <img
                    src={frame.imageSrc}
                    alt={frame.imageAlt}
                    className="lp-rag-thumb"
                    width={640}
                    height={360}
                    loading="lazy"
                  />
                  {isInspected && scenario.waveformMode === 'silent-gap' && (
                    <span className="lp-rag-frame-badge">Visual match</span>
                  )}
                </span>
                <span className="lp-rag-frame-meta">
                  <span className="lp-rag-frame-time lp-tabular">{frame.time}</span>
                  <span className="lp-rag-frame-label">{frame.label}</span>
                </span>
              </button>
            );
          })}
        </div>

        {/* Audio waveform & timeline metaphor */}
        <div
          className={`lp-rag-timeline is-mode-${scenario.waveformMode} ${
            isInvestigating ? 'is-investigating' : ''
          }`}
          aria-hidden="true"
        >
          <div
            className={`lp-rag-wave-segment ${
              isLeftFocused ? 'is-focused-window' : ''
            }`}
          >
            <div className="lp-rag-wave-bars">
              {LEFT_WAVE_BARS.map((height, i) => (
                <span
                  key={`l-${i}`}
                  className={`lp-rag-bar ${
                    isLeftFocused
                      ? 'is-accent'
                      : scenario.waveformMode === 'full-arc' ||
                          scenario.waveformMode === 'silent-gap'
                        ? 'is-active'
                        : ''
                  }`}
                  style={{ height: `${height}%` }}
                />
              ))}
            </div>
            {isLeftFocused && (
              <span className="lp-rag-gap-caption lp-tabular">
                Dialogue · 01:15–01:28
              </span>
            )}
          </div>

          {scenario.waveformMode === 'silent-gap' ? (
            <div
              className={`lp-rag-gap-window ${
                isCenterFocused ? 'is-highlighted' : ''
              }`}
            >
              <span className="lp-rag-gap-line">
                <span className="lp-rag-gap-dots" />
              </span>
              <span className="lp-rag-gap-caption lp-tabular">
                Silent range · 02:30–02:48
              </span>
            </div>
          ) : (
            <div
              className={`lp-rag-wave-segment ${
                isCenterFocused ? 'is-focused-window' : ''
              }`}
            >
              <div className="lp-rag-wave-bars">
                {CENTER_WAVE_BARS.map((height, i) => (
                  <span
                    key={`c-${i}`}
                    className={`lp-rag-bar ${
                      isCenterFocused || scenario.waveformMode === 'full-arc'
                        ? 'is-accent'
                        : 'is-active'
                    }`}
                    style={{ height: `${height}%` }}
                  />
                ))}
              </div>
              {isCenterFocused && (
                <span className="lp-rag-gap-caption lp-tabular">
                  Window · 02:30–02:48
                </span>
              )}
            </div>
          )}

          <div
            className={`lp-rag-wave-segment ${
              isRightFocused ? 'is-focused-window' : ''
            }`}
          >
            <div className="lp-rag-wave-bars">
              {RIGHT_WAVE_BARS.map((height, i) => (
                <span
                  key={`r-${i}`}
                  className={`lp-rag-bar ${
                    isRightFocused
                      ? 'is-accent'
                      : scenario.waveformMode === 'full-arc' ||
                          scenario.waveformMode === 'silent-gap'
                        ? 'is-active'
                        : ''
                  }`}
                  style={{ height: `${height}%` }}
                />
              ))}
            </div>
            {isRightFocused && (
              <span className="lp-rag-gap-caption lp-tabular">
                Dialogue · 03:50–04:04
              </span>
            )}
          </div>
        </div>

        {/* Contextual evidence note — always mounted to prevent layout shift */}
        <div className="lp-rag-frame-note">
          <span className="lp-rag-note-time lp-tabular">{noteTime}</span>
          <span key={`${scenario.id}-${noteTime}`} className="lp-rag-note-text lp-swap">
            {noteText}
          </span>
        </div>

        {/* Compact 3-line evidence trace with smooth CSS stagger on scenario switch */}
        <ul
          key={scenario.id}
          className="lp-rag-trace"
          aria-label="Retrieval evidence steps"
        >
          {scenario.traceSteps.map((step, idx) => {
            const reached = stageIndex >= idx;
            const isCurrent = stageIndex === idx;
            return (
              <li
                key={step.stage}
                className={[
                  'lp-rag-trace-item',
                  'lp-rag-stagger',
                  `lp-rag-stagger--${idx}`,
                  reached ? 'is-reached' : '',
                  isCurrent ? 'is-current' : '',
                ]
                  .filter(Boolean)
                  .join(' ')}
              >
                <span className="lp-rag-trace-icon" aria-hidden="true">
                  {step.isAgentic ? (
                    <ViewfinderCircleIcon className="w-[18px] h-[18px]" />
                  ) : (
                    <CheckCircleIcon className="w-[18px] h-[18px]" />
                  )}
                </span>
                <span className="lp-rag-trace-text">{step.text}</span>
                <span className="lp-rag-trace-detail lp-tabular">
                  {step.detail}
                </span>
              </li>
            );
          })}
        </ul>

        {/* Grounded answer & clickable timestamp citations */}
        <div
          key={`answer-${scenario.id}`}
          className={`lp-rag-answer-block lp-rag-stagger lp-rag-stagger--3 ${
            isConnected ? 'is-visible' : ''
          }`}
          aria-live="polite"
        >
          <span className="lp-rag-eyebrow">Grounded answer</span>
          <p className="lp-rag-answer-text">{scenario.answer}</p>
          <div className="lp-rag-citations" role="group" aria-label="Cited timestamps">
            {scenario.citations.map((cite) => {
              const selected = focusedFrameId === cite.frameId;
              return (
                <button
                  key={cite.frameId}
                  type="button"
                  className={`lp-rag-cite-pill lp-tabular ${
                    selected ? 'is-selected' : ''
                  }`}
                  onClick={() => handleSelectFrame(cite.frameId)}
                  aria-pressed={selected}
                >
                  <PlayCircleIcon className="w-4 h-4" aria-hidden="true" />
                  <span>{cite.time}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* 3-stage editorial strip below the card */}
      <div className="lp-rag-stages" role="group" aria-label="Retrieval stages">
        {RAG_STAGES.map((stage, idx) => {
          const isActive = stageIndex === idx;
          const isCompleted = stageIndex > idx;
          return (
            <button
              key={stage.id}
              type="button"
              className={[
                'lp-rag-stage-btn',
                isActive ? 'is-active' : '',
                isCompleted ? 'is-completed' : '',
              ]
                .filter(Boolean)
                .join(' ')}
              onClick={() => handleSelectStage(idx)}
              aria-pressed={isActive}
            >
              <span className="lp-rag-stage-num lp-tabular">{stage.num}</span>
              <span className="lp-rag-stage-title">{stage.title}</span>
              <span className="lp-rag-stage-desc">{stage.description}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
};
