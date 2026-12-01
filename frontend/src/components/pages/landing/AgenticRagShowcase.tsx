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
  14, 22, 38, 28, 18, 46, 62, 34, 24, 52, 74, 48, 30, 18, 42, 68, 82, 54,
  36, 26, 48, 72, 58, 32, 20, 44, 64, 46, 28, 16, 34, 50, 38, 22, 16, 12,
];
const CENTER_WAVE_BARS = [
  16, 24, 38, 52, 68, 44, 30, 62, 86, 58, 40, 72, 54, 34, 48, 64, 78, 52,
  36, 46, 60, 42, 28, 56, 70, 48, 32, 22, 44, 58, 38, 26, 18, 28, 20, 14,
];
const RIGHT_WAVE_BARS = [
  14, 26, 44, 32, 54, 76, 48, 34, 64, 84, 58, 38, 26, 52, 70, 50, 30, 22,
  46, 62, 74, 44, 28, 36, 56, 68, 42, 26, 18, 40, 52, 36, 24, 18, 14, 10,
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

  const noteTime = activeFrame ? activeFrame.time : '01:02–07:24';
  const noteText = activeFrame
    ? scenario.waveformMode === 'silent-gap' && activeFrame.id === 'frame-0230'
      ? activeFrame.caption
      : activeFrame.dialogue
    : 'Episode and scene summaries cover all three archival chapters without scanning raw footage.';

  return (
    <div className="mt-10">
      <div
        className="border border-border-default rounded-xl bg-surface shadow-sm overflow-hidden"
        aria-label="Illustrative walkthrough of multimodal video retrieval"
      >
        {/* Top prompt bar + question selector */}
        <div className="p-5 sm:p-7 border-b border-border-subtle flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm font-semibold uppercase tracking-wider text-accent">
              Ask your video
            </span>
            <span className="text-sm text-text-tertiary tabular-nums">
              Illustrative walkthrough · Tears of Steel (Blender Foundation, CC-BY)
            </span>
          </div>

          <div
            className="flex flex-wrap gap-2"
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
                  className={`px-3.5 py-2 rounded-md border text-sm font-medium cursor-pointer transition-colors ${
                    selected
                      ? 'bg-accent-dim border-accent-border text-text-primary'
                      : 'bg-base border-border-subtle text-text-secondary hover:border-border-default hover:text-text-primary'
                  }`}
                  onClick={() => handleSelectScenario(item.id)}
                >
                  <span>{item.question}</span>
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-baseline justify-between gap-3 pt-1">
            <p className="text-lg font-semibold text-text-primary m-0">
              {scenario.question}
            </p>
            <span className="px-2.5 py-1 rounded-xs bg-accent-dim border border-accent-border text-accent text-sm font-medium">
              {scenario.strategyLabel}
            </span>
          </div>
        </div>

        {/* 3-frame documentary filmstrip */}
        <div
          className="grid grid-cols-1 sm:grid-cols-3 gap-4 p-5 sm:p-7 pb-3"
          role="group"
          aria-label="Retrieved video frames"
        >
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
                className={`group flex flex-col gap-2 text-left bg-transparent p-0 cursor-pointer transition-opacity duration-200 ${
                  isDimmed ? 'opacity-40 hover:opacity-80' : 'opacity-100'
                }`}
                onClick={() => handleSelectFrame(frame.id)}
                aria-pressed={isFocused}
                aria-label={`Inspect frame at ${frame.time}: ${frame.label}`}
              >
                <span
                  className={`relative block aspect-video rounded-md overflow-hidden border transition-colors ${
                    isFocused || isInspected
                      ? 'border-accent ring-1 ring-accent'
                      : 'border-border-subtle group-hover:border-border-default'
                  }`}
                >
                  <img
                    src={frame.imageSrc}
                    alt={frame.imageAlt}
                    className="w-full h-full object-cover block transition-transform duration-300 group-hover:scale-[1.02]"
                    width={640}
                    height={360}
                    loading="lazy"
                  />
                  {isInspected && scenario.waveformMode === 'silent-gap' && (
                    <span className="absolute top-2 left-2 px-2 py-0.5 rounded-xs bg-black/80 text-white text-xs font-medium backdrop-blur-sm">
                      Visual match
                    </span>
                  )}
                </span>
                <span className="flex items-center gap-2 text-sm">
                  <span className="font-semibold text-accent tabular-nums">
                    {frame.time}
                  </span>
                  <span className="text-text-secondary truncate">
                    {frame.label}
                  </span>
                </span>
              </button>
            );
          })}
        </div>

        {/* Audio waveform & timeline metaphor */}
        <div
          className="grid grid-cols-1 sm:grid-cols-3 gap-4 px-5 sm:px-7 py-3"
          aria-hidden="true"
        >
          <div
            className={`relative h-[76px] rounded-md border px-3.5 py-2.5 flex flex-col justify-center overflow-hidden transition-colors ${
              isLeftFocused
                ? 'bg-accent-dim border-accent-border'
                : 'bg-base border-border-subtle'
            }`}
          >
            <div className="relative flex items-center justify-between h-10 w-full">
              <span className="absolute inset-x-0 top-1/2 -translate-y-1/2 h-px bg-border-subtle/70" />
              {LEFT_WAVE_BARS.map((height, i) => (
                <span
                  key={`l-${i}`}
                  className={`relative w-[2px] rounded-[1px] transition-colors ${
                    isLeftFocused
                      ? 'bg-accent'
                      : scenario.waveformMode === 'full-arc' ||
                          scenario.waveformMode === 'silent-gap'
                        ? 'bg-text-tertiary/65'
                        : 'bg-border-default'
                  }`}
                  style={{ height: `${height}%` }}
                />
              ))}
            </div>
            {isLeftFocused && (
              <span className="text-xs text-accent font-medium tabular-nums mt-1">
                Dialogue · 01:02–01:12
              </span>
            )}
          </div>

          {scenario.waveformMode === 'silent-gap' ? (
            <div
              className={`relative h-[76px] rounded-md border border-dashed px-3.5 py-2.5 flex flex-col items-center justify-center gap-1.5 transition-colors ${
                isCenterFocused
                  ? 'bg-accent-dim border-accent'
                  : 'bg-base border-border-default'
              }`}
            >
              <span className="w-full h-px bg-border-default relative block" />
              <span
                className={`text-xs font-medium tabular-nums ${
                  isCenterFocused ? 'text-accent' : 'text-text-tertiary'
                }`}
              >
                Silent range · 03:12–03:28
              </span>
            </div>
          ) : (
            <div
              className={`relative h-[76px] rounded-md border px-3.5 py-2.5 flex flex-col justify-center overflow-hidden transition-colors ${
                isCenterFocused
                  ? 'bg-accent-dim border-accent-border'
                  : 'bg-base border-border-subtle'
              }`}
            >
              <div className="relative flex items-center justify-between h-10 w-full">
                <span className="absolute inset-x-0 top-1/2 -translate-y-1/2 h-px bg-border-subtle/70" />
                {CENTER_WAVE_BARS.map((height, i) => (
                  <span
                    key={`c-${i}`}
                    className={`relative w-[2px] rounded-[1px] transition-colors ${
                      isCenterFocused || scenario.waveformMode === 'full-arc'
                        ? 'bg-accent'
                        : 'bg-text-tertiary/65'
                    }`}
                    style={{ height: `${height}%` }}
                  />
                ))}
              </div>
              {isCenterFocused && (
                <span className="text-xs text-accent font-medium tabular-nums mt-1">
                  Window · 03:12–03:28
                </span>
              )}
            </div>
          )}

          <div
            className={`relative h-[76px] rounded-md border px-3.5 py-2.5 flex flex-col justify-center overflow-hidden transition-colors ${
              isRightFocused
                ? 'bg-accent-dim border-accent-border'
                : 'bg-base border-border-subtle'
            }`}
          >
            <div className="relative flex items-center justify-between h-10 w-full">
              <span className="absolute inset-x-0 top-1/2 -translate-y-1/2 h-px bg-border-subtle/70" />
              {RIGHT_WAVE_BARS.map((height, i) => (
                <span
                  key={`r-${i}`}
                  className={`relative w-[2px] rounded-[1px] transition-colors ${
                    isRightFocused
                      ? 'bg-accent'
                      : scenario.waveformMode === 'full-arc' ||
                          scenario.waveformMode === 'silent-gap'
                        ? 'bg-text-tertiary/65'
                        : 'bg-border-default'
                  }`}
                  style={{ height: `${height}%` }}
                />
              ))}
            </div>
            {isRightFocused && (
              <span className="text-xs text-accent font-medium tabular-nums mt-1">
                Dialogue · 07:24–07:36
              </span>
            )}
          </div>
        </div>

        {/* Contextual evidence note */}
        <div className="mx-5 sm:mx-7 my-2 px-4 py-2.5 rounded-md bg-base border border-border-subtle flex items-baseline gap-3 text-sm">
          <span className="font-semibold text-accent tabular-nums shrink-0">
            {noteTime}
          </span>
          <span
            key={`${scenario.id}-${noteTime}`}
            className="text-text-secondary lp-swap"
          >
            {noteText}
          </span>
        </div>

        {/* Compact 3-line evidence trace */}
        <ul
          key={scenario.id}
          className="list-none m-0 px-5 sm:px-7 py-4 border-t border-border-subtle flex flex-col gap-2.5"
          aria-label="Retrieval evidence steps"
        >
          {scenario.traceSteps.map((step, idx) => {
            const reached = stageIndex >= idx;
            const isCurrent = stageIndex === idx;
            return (
              <li
                key={step.stage}
                className={`flex flex-wrap sm:flex-nowrap items-center gap-2.5 text-sm lp-rag-stagger lp-rag-stagger--${idx} ${
                  reached ? 'opacity-100' : 'opacity-35'
                } ${isCurrent ? 'text-text-primary font-medium' : 'text-text-secondary'}`}
              >
                <span
                  className={`shrink-0 ${
                    step.isAgentic || reached ? 'text-accent' : 'text-text-tertiary'
                  }`}
                  aria-hidden="true"
                >
                  {step.isAgentic ? (
                    <ViewfinderCircleIcon className="w-[18px] h-[18px]" />
                  ) : (
                    <CheckCircleIcon className="w-[18px] h-[18px]" />
                  )}
                </span>
                <span className="flex-1">{step.text}</span>
                <span className="text-text-tertiary tabular-nums sm:ml-auto ml-7">
                  {step.detail}
                </span>
              </li>
            );
          })}
        </ul>

        {/* Grounded answer & clickable timestamp citations */}
        <div
          key={`answer-${scenario.id}`}
          className={`px-5 sm:px-7 py-5 border-t border-border-subtle bg-base/60 lp-rag-stagger lp-rag-stagger--3 transition-opacity ${
            isConnected ? 'opacity-100' : 'opacity-40'
          }`}
          aria-live="polite"
        >
          <span className="block text-sm font-semibold uppercase tracking-wider text-accent mb-2">
            Grounded answer
          </span>
          <p className="text-base leading-relaxed text-text-primary m-0 max-w-[68ch]">
            {scenario.answer}
          </p>
          <div
            className="flex flex-wrap gap-2 mt-4"
            role="group"
            aria-label="Cited timestamps"
          >
            {scenario.citations.map((cite) => {
              const selected = focusedFrameId === cite.frameId;
              return (
                <button
                  key={cite.frameId}
                  type="button"
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xs border text-sm font-semibold tabular-nums cursor-pointer transition-colors ${
                    selected
                      ? 'bg-accent text-accent-text border-accent'
                      : 'bg-accent-dim text-accent border-accent-border hover:border-accent hover:bg-accent-dim2'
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
      <div
        className="grid grid-cols-1 sm:grid-cols-3 gap-5 sm:gap-10 mt-8"
        role="group"
        aria-label="Retrieval stages"
      >
        {RAG_STAGES.map((stage, idx) => {
          const isActive = stageIndex === idx;
          const isCompleted = stageIndex > idx;
          return (
            <button
              key={stage.id}
              type="button"
              onClick={() => handleSelectStage(idx)}
              aria-pressed={isActive}
              className={`flex flex-col items-start gap-1.5 pt-4 border-t bg-transparent text-left cursor-pointer transition-colors active:scale-[0.985] ${
                isActive
                  ? 'border-accent'
                  : 'border-border-subtle hover:border-border-default'
              }`}
            >
              <span
                className={`text-sm font-semibold tabular-nums transition-colors ${
                  isActive || isCompleted ? 'text-accent' : 'text-text-tertiary'
                }`}
              >
                {stage.num}
              </span>
              <span className="text-base font-semibold text-text-primary">
                {stage.title}
              </span>
              <span className="text-sm text-text-secondary leading-snug">
                {stage.description}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
};
