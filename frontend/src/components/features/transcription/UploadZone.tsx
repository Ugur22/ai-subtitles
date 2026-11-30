import React, { useCallback, useState } from "react";
import { match } from "ts-pattern";
import { OutputPreview } from "./OutputPreview";
import { HelperModal } from "./HelperModal";
import { formatFileSize } from "../../../utils/file";
import { secondsToTimeString } from "../../../utils/time";
import type { WhisperModelChoice } from "../../../types/job";

interface SelectOption<T extends string = string> {
  value: T;
  label: string;
}

interface SelectFieldProps<T extends string> {
  id: string;
  label: string;
  icon: React.ReactNode;
  value: T;
  onChange: (value: T) => void;
  options: SelectOption<T>[];
  disabled: boolean;
}

const SelectField = <T extends string>({
  id,
  label,
  icon,
  value,
  onChange,
  options,
  disabled,
}: SelectFieldProps<T>) => (
  <label
    htmlFor={id}
    className="group relative flex min-h-11 cursor-pointer items-center gap-2.5 rounded-sm border border-slate-200 bg-white px-3.5 py-2 transition-colors duration-150 hover:border-black focus-within:border-black focus-within:ring-1 focus-within:ring-black dark:border-zinc-800 dark:bg-zinc-950 dark:hover:border-zinc-500 dark:focus-within:border-tech-green dark:focus-within:ring-tech-green"
  >
    <svg
      className="h-4 w-4 shrink-0 text-slate-400 transition-colors group-hover:text-black dark:text-zinc-500 dark:group-hover:text-tech-green"
      fill="none"
      stroke="currentColor"
      viewBox="0 0 24 24"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {icon}
    </svg>
    <span className="shrink-0 font-mono text-[11px] uppercase tracking-[0.06em] text-slate-500 dark:text-zinc-400">
      {label}
    </span>
    <select
      id={id}
      value={value}
      onChange={(e) => onChange(e.target.value as T)}
      disabled={disabled}
      className="ml-auto min-w-0 max-w-full cursor-pointer appearance-none border-0 bg-transparent pr-5 text-right text-sm font-medium text-black outline-none disabled:cursor-not-allowed disabled:opacity-50 dark:text-white"
    >
      {options.map((option) => (
        <option
          key={option.value}
          value={option.value}
          className="bg-white text-black dark:bg-zinc-950 dark:text-white"
        >
          {option.label}
        </option>
      ))}
    </select>
    <svg
      className="pointer-events-none absolute right-3.5 h-3.5 w-3.5 text-slate-400 dark:text-zinc-500"
      fill="none"
      stroke="currentColor"
      viewBox="0 0 24 24"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="m6 9 6 6 6-6" />
    </svg>
  </label>
);

interface UploadZoneProps {
  file: File | null;
  dragActive: boolean;
  isTranscribing: boolean;
  fileInputRef: React.RefObject<HTMLInputElement | null>;
  handleDrag: (e: React.DragEvent) => void;
  handleDrop: (e: React.DragEvent) => void;
  handleButtonClick: () => void;
  fileUploadHandleChange: (e: React.ChangeEvent<HTMLInputElement>) => void;
  selectedLanguage: string;
  onLanguageChange: (language: string) => void;
  handleStartTranscriptionClick: () => void;
  languageOptions: SelectOption[];
  selectedModel: WhisperModelChoice;
  onModelChange: (model: WhisperModelChoice) => void;
  modelOptions: SelectOption<WhisperModelChoice>[];
  hasHistory?: boolean;
  isAdmin?: boolean;
  maxFreeMinutes?: number;
  selectedFileDuration?: number | null;
  durationLimitError?: string | null;
  onResetFile?: () => void;
  children: React.ReactNode;
}

type ActiveModal = "how-it-works" | "example" | null;

const HOW_IT_WORKS_STEPS = [
  {
    step: "01",
    title: "Bring your footage",
    detail:
      "Upload any video or audio file — interview, podcast, lecture, or raw screen recording up to 4 GB.",
  },
  {
    step: "02",
    title: "Let it process",
    detail:
      "We transcribe, diarize speakers, and generate translations in the background. You can close the tab and return anytime.",
  },
  {
    step: "03",
    title: "Work with every word",
    detail:
      "Review the transcript synced to your video with named speakers, timestamps, SRT/VTT export, and interactive AI chat.",
  },
];

interface HelperCardProps {
  index: string;
  title: string;
  description: string;
  tag: string;
  onClick: () => void;
}

const HelperCard: React.FC<HelperCardProps> = ({
  index,
  title,
  description,
  tag,
  onClick,
}) => (
  <button
    type="button"
    onClick={onClick}
    className="group flex w-full flex-col gap-3 rounded-sm border border-slate-200 bg-white p-5 text-left transition-all duration-150 hover:border-black hover:shadow-hard-sm active:translate-x-px active:translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green dark:border-zinc-800 dark:bg-zinc-950 dark:hover:border-tech-green"
  >
    <div className="flex w-full items-center justify-between gap-2">
      <span className="font-mono text-[11px] font-medium uppercase tracking-[0.12em] text-slate-400 dark:text-zinc-500">
        {index} · {tag}
      </span>
      <span
        className="inline-flex h-6 w-6 items-center justify-center rounded-sm border border-slate-200 bg-slate-50 text-slate-500 transition-all duration-150 group-hover:border-black group-hover:bg-black group-hover:text-tech-green dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400 dark:group-hover:border-tech-green"
        aria-hidden="true"
      >
        <svg
          className="h-3.5 w-3.5 transition-transform duration-150 group-hover:translate-x-0.5"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M5 12h14m-6-6 6 6-6 6" />
        </svg>
      </span>
    </div>

    <div>
      <h2 className="m-0 text-sm font-semibold tracking-tight text-black dark:text-white">
        {title}
      </h2>
      <p className="m-0 mt-1 text-xs leading-5 text-slate-600 dark:text-zinc-400">
        {description}
      </p>
    </div>
  </button>
);

export const UploadZone: React.FC<UploadZoneProps> = React.memo(
  ({
    file,
    dragActive,
    isTranscribing,
    fileInputRef,
    handleDrag,
    handleDrop,
    handleButtonClick,
    fileUploadHandleChange,
    selectedLanguage,
    onLanguageChange,
    handleStartTranscriptionClick,
    languageOptions,
    selectedModel,
    onModelChange,
    modelOptions,
    hasHistory = false,
    isAdmin = false,
    maxFreeMinutes = 30,
    selectedFileDuration = null,
    durationLimitError = null,
    onResetFile,
    children,
  }) => {
    const [activeModal, setActiveModal] = useState<ActiveModal>(null);
    const closeModal = useCallback(() => setActiveModal(null), []);

    const getFileTypeLabel = (fileType: string) =>
      match(fileType)
        .when((t) => t.startsWith("video/"), () => "Video")
        .otherwise(() => "Audio");

    const handleDropzoneKeyDown = (e: React.KeyboardEvent) => {
      if (isTranscribing) return;
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        handleButtonClick();
      }
    };

    const formattedDuration =
      selectedFileDuration !== null && selectedFileDuration > 0
        ? secondsToTimeString(selectedFileDuration)
        : "";

    const formatHint = isAdmin
      ? "MP4 · MP3 · WAV · WebM · MOV · MKV · up to 4 GB"
      : `MP4 · MP3 · WAV · WebM · MOV · MKV · up to ${maxFreeMinutes} min · 4 GB max`;

    const modelHint =
      selectedModel === "turbo"
        ? "Runs in the background — you can close this tab. Faster mode typically finishes in a few minutes."
        : "Runs in the background — you can close this tab. Best accuracy takes ~5–30 min depending on file length.";

    return (
      <section
        className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:px-8 lg:py-8"
        data-returning={hasHistory ? "true" : "false"}
      >
        <div className="mb-5 grid grid-cols-1 items-end gap-4 lg:grid-cols-[minmax(0,65fr)_minmax(0,35fr)] lg:gap-8">
          <div className="flex flex-col gap-1.5">
            {hasHistory ? (
              <h1 className="m-0 text-2xl font-semibold leading-none tracking-[-0.025em] text-black dark:text-white">
                New transcription
              </h1>
            ) : (
              <>
                <h1 className="m-0 text-balance text-3xl font-semibold leading-tight tracking-[-0.03em] text-black dark:text-white sm:text-4xl">
                  Every word. Every speaker.
                </h1>
                <p className="m-0 max-w-xl text-sm leading-6 text-slate-600 dark:text-zinc-400">
                  Turn video or audio into a transcript with named speakers, translations, and subtitles synced to your file.
                </p>
              </>
            )}
          </div>

          <div className="hidden items-center justify-between px-0.5 pb-0.5 lg:flex">
            <span className="font-mono text-[11px] font-medium uppercase tracking-[0.12em] text-slate-500 dark:text-zinc-400">
              Quick reference
            </span>
            <span className="h-1.5 w-1.5 bg-tech-green" aria-hidden="true" />
          </div>
        </div>

        <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,65fr)_minmax(0,35fr)] lg:gap-8">
          <div className="flex min-w-0 flex-col gap-6">
            <div className="flex flex-col gap-3">
              <div
                onDragEnter={handleDrag}
                onDragLeave={handleDrag}
                onDragOver={handleDrag}
                onDrop={handleDrop}
                onClick={isTranscribing ? undefined : handleButtonClick}
                onKeyDown={handleDropzoneKeyDown}
                data-drag-active={dragActive}
                role="button"
                tabIndex={isTranscribing ? -1 : 0}
                aria-disabled={isTranscribing}
                aria-label="Drop a file here or click to browse"
                className={[
                  "group relative flex min-h-[168px] flex-col items-center justify-center gap-3 rounded-sm border border-dashed px-6 py-8 text-center transition-all duration-150",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green focus-visible:ring-offset-2",
                  dragActive
                    ? "border-solid border-black bg-zinc-950 text-white shadow-hard-green"
                    : "border-slate-300 bg-white text-black hover:border-black hover:bg-slate-50/70 active:bg-slate-100 dark:border-zinc-700 dark:bg-zinc-950 dark:text-white dark:hover:border-tech-green",
                  isTranscribing ? "cursor-not-allowed opacity-50" : "cursor-pointer",
                ].join(" ")}
              >
                <span
                  className={[
                    "flex h-11 w-11 items-center justify-center rounded-sm border transition-colors duration-150",
                    dragActive
                      ? "border-tech-green bg-black text-tech-green"
                      : "border-slate-200 bg-slate-50 text-black group-hover:border-black group-hover:bg-black group-hover:text-tech-green dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-200 dark:group-hover:border-tech-green",
                  ].join(" ")}
                >
                  <svg
                    className="h-5 w-5"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth={1.75}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M12 16V4m0 0-4 4m4-4 4 4" />
                    <path d="M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2" />
                  </svg>
                </span>

                <div className="flex flex-col items-center gap-1">
                  <span className="text-sm font-semibold tracking-tight">
                    {dragActive ? "Release to upload" : "Drop a video or audio file"}
                  </span>
                  <span
                    className={[
                      "text-xs",
                      dragActive ? "text-zinc-300" : "text-slate-500 dark:text-zinc-400",
                    ].join(" ")}
                  >
                    or{" "}
                    <span
                      className={[
                        "font-medium underline underline-offset-4 transition-colors",
                        dragActive
                          ? "text-tech-green"
                          : "text-black group-hover:text-emerald-700 dark:text-tech-green",
                      ].join(" ")}
                    >
                      browse your computer
                    </span>
                  </span>
                </div>

                <span
                  className={[
                    "font-mono text-[11px]",
                    dragActive ? "text-zinc-400" : "text-slate-400 dark:text-zinc-500",
                  ].join(" ")}
                >
                  {formatHint}
                </span>

                <input
                  ref={fileInputRef}
                  type="file"
                  className="hidden"
                  accept="video/*,audio/*,.mp4,.mpeg,.mpga,.m4a,.wav,.webm,.mp3,.mov,.mkv"
                  onChange={fileUploadHandleChange}
                  disabled={isTranscribing}
                />
              </div>

              {file && (
                <div
                  className={[
                    "flex flex-col gap-2.5 rounded-sm border px-4 py-3",
                    durationLimitError
                      ? "border-black bg-slate-100 dark:border-zinc-600 dark:bg-zinc-900"
                      : "border-black bg-white dark:border-zinc-700 dark:bg-zinc-950",
                  ].join(" ")}
                >
                  <div className="flex items-center gap-3">
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-sm border border-black bg-black text-tech-green">
                      <svg
                        className="h-4 w-4"
                        fill="none"
                        stroke="currentColor"
                        viewBox="0 0 24 24"
                        strokeWidth={1.75}
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        aria-hidden="true"
                      >
                        <path d="M14.752 11.168l-3.197-2.132A1 1 0 0010 9.87v4.263a1 1 0 001.555.832l3.197-2.132a1 1 0 000-1.664z" />
                        <path d="M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                      </svg>
                    </span>

                    <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                      <span className="truncate text-sm font-medium text-black dark:text-white">
                        {file.name}
                      </span>
                      <span className="font-mono text-[11px] text-slate-500 dark:text-zinc-400">
                        {getFileTypeLabel(file.type)} · {formatFileSize(file.size)}
                        {formattedDuration ? (
                          <span className="tabular-nums"> · {formattedDuration}</span>
                        ) : null}
                      </span>
                    </div>

                    {!durationLimitError && (
                      <span className="rounded-sm bg-black px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.08em] text-tech-green">
                        Ready
                      </span>
                    )}

                    {onResetFile && !isTranscribing && (
                      <button
                        type="button"
                        onClick={onResetFile}
                        aria-label="Remove selected file"
                        className="inline-flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-sm border border-transparent text-slate-500 transition-colors hover:border-slate-300 hover:bg-slate-100 hover:text-black active:bg-slate-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green dark:text-zinc-400 dark:hover:border-zinc-700 dark:hover:bg-zinc-900 dark:hover:text-white"
                      >
                        <svg
                          className="h-4 w-4"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth={1.75}
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          aria-hidden="true"
                        >
                          <path d="M18 6 6 18M6 6l12 12" />
                        </svg>
                      </button>
                    )}
                  </div>

                  {durationLimitError && (
                    <div
                      role="alert"
                      className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-2.5 dark:border-zinc-800"
                    >
                      <p className="m-0 text-xs font-medium leading-5 text-black dark:text-zinc-200">
                        {durationLimitError}
                      </p>
                      <button
                        type="button"
                        onClick={handleButtonClick}
                        className="cursor-pointer rounded-sm border border-black bg-white px-2.5 py-1 text-xs font-medium text-black transition-colors hover:bg-black hover:text-tech-green focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green dark:border-zinc-600 dark:bg-zinc-950 dark:text-white"
                      >
                        Choose another file
                      </button>
                    </div>
                  )}
                </div>
              )}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <SelectField
                  id="language-select"
                  label="Spoken language"
                  icon={
                    <>
                      <circle cx="12" cy="12" r="9" />
                      <path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18" />
                    </>
                  }
                  value={selectedLanguage}
                  onChange={onLanguageChange}
                  options={languageOptions}
                  disabled={isTranscribing}
                />
                <SelectField
                  id="model-select"
                  label="Model"
                  icon={<path d="M13 3 5 14h6l-1 7 8-11h-6l1-7Z" />}
                  value={selectedModel}
                  onChange={onModelChange}
                  options={modelOptions}
                  disabled={isTranscribing}
                />
              </div>

              {file && !isTranscribing && !durationLimitError && (
                <button
                  type="button"
                  onClick={handleStartTranscriptionClick}
                  className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-sm border border-black bg-black px-5 text-sm font-semibold tracking-tight text-tech-green shadow-hard-green transition-all duration-150 hover:bg-zinc-900 active:translate-x-px active:translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green focus-visible:ring-offset-2"
                >
                  Start transcribing
                  <svg
                    className="h-4 w-4"
                    fill="none"
                    stroke="currentColor"
                    viewBox="0 0 24 24"
                    strokeWidth={2}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M14 5l7 7m0 0l-7 7m7-7H3" />
                  </svg>
                </button>
              )}

              <p className="m-0 font-mono text-[11px] leading-5 text-slate-500 dark:text-zinc-500">
                {modelHint}
              </p>
            </div>

            <div className="min-w-0">{children}</div>
          </div>

          <aside
            aria-label="Transcription guides"
            className="flex min-w-0 flex-col gap-3 lg:sticky lg:top-20"
          >
            <div className="flex items-center justify-between px-0.5 lg:hidden">
              <span className="font-mono text-[11px] font-medium uppercase tracking-[0.12em] text-slate-500 dark:text-zinc-400">
                Quick reference
              </span>
              <span className="h-1.5 w-1.5 bg-tech-green" aria-hidden="true" />
            </div>

            <HelperCard
              index="01"
              tag="Pipeline"
              title="How transcription works"
              description="Step-by-step overview of upload, speaker diarization, translation, and subtitle export."
              onClick={() => setActiveModal("how-it-works")}
            />

            <HelperCard
              index="02"
              tag="Interactive"
              title="See an example"
              description="Inspect a synced multi-speaker transcript with live caption playback and translations."
              onClick={() => setActiveModal("example")}
            />

            <div className="rounded-sm border border-slate-200 bg-white p-5 dark:border-zinc-800 dark:bg-zinc-950">
              <div className="mb-3 flex items-center justify-between">
                <span className="font-mono text-[11px] font-medium uppercase tracking-[0.12em] text-slate-400 dark:text-zinc-500">
                  03 · Specs
                </span>
                <span className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.1em] text-slate-500 dark:text-zinc-400">
                  <span className="h-1.5 w-1.5 bg-tech-green" aria-hidden="true" />
                  Async Queue
                </span>
              </div>
              <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-3 border-t border-slate-100 pt-3 dark:border-zinc-800/80">
                <div>
                  <dt className="font-mono text-[10px] uppercase tracking-[0.08em] text-slate-400 dark:text-zinc-500">
                    Containers
                  </dt>
                  <dd className="m-0 mt-0.5 font-mono text-xs font-medium text-black dark:text-zinc-200">
                    MP4 · MKV · MOV
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-[10px] uppercase tracking-[0.08em] text-slate-400 dark:text-zinc-500">
                    Audio
                  </dt>
                  <dd className="m-0 mt-0.5 font-mono text-xs font-medium text-black dark:text-zinc-200">
                    MP3 · WAV · WebM
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-[10px] uppercase tracking-[0.08em] text-slate-400 dark:text-zinc-500">
                    Max size
                  </dt>
                  <dd className="m-0 mt-0.5 font-mono text-xs font-medium tabular-nums text-black dark:text-zinc-200">
                    4.0 GB
                  </dd>
                </div>
                <div>
                  <dt className="font-mono text-[10px] uppercase tracking-[0.08em] text-slate-400 dark:text-zinc-500">
                    Duration cap
                  </dt>
                  <dd className="m-0 mt-0.5 font-mono text-xs font-medium tabular-nums text-black dark:text-zinc-200">
                    {isAdmin ? "Unlimited" : `${maxFreeMinutes} min`}
                  </dd>
                </div>
              </dl>
            </div>
          </aside>
        </div>

        <HelperModal
          isOpen={activeModal === "how-it-works"}
          onClose={closeModal}
          eyebrow="01 · Pipeline"
          title="How transcription works"
          subtitle="End-to-end processing from raw media to speaker-labeled subtitles."
        >
          <ol
            aria-label="How transcription works"
            className="m-0 flex list-none flex-col divide-y divide-slate-200 border border-slate-200 bg-white p-0 dark:divide-zinc-800 dark:border-zinc-800 dark:bg-zinc-950"
          >
            {HOW_IT_WORKS_STEPS.map(({ step, title, detail }) => (
              <li key={step} className="flex items-start gap-4 p-4">
                <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-sm bg-black font-mono text-xs font-semibold text-tech-green">
                  {step}
                </span>
                <div className="min-w-0">
                  <h3 className="m-0 text-sm font-semibold text-black dark:text-white">
                    {title}
                  </h3>
                  <p className="m-0 mt-1 text-xs leading-5 text-slate-600 dark:text-zinc-400">
                    {detail}
                  </p>
                </div>
              </li>
            ))}
          </ol>
        </HelperModal>

        <HelperModal
          isOpen={activeModal === "example"}
          onClose={closeModal}
          eyebrow="02 · Interactive preview"
          title="See an example"
          subtitle="Click any line or press play to preview synced multi-speaker subtitles."
        >
          <OutputPreview />
        </HelperModal>
      </section>
    );
  }
);
UploadZone.displayName = "UploadZone";
