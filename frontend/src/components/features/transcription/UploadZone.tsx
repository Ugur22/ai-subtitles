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
    className="group relative flex cursor-pointer flex-col gap-1.5 rounded-lg border border-black/[0.08] bg-[#FAF9F6] px-4 py-3 transition-colors duration-150 hover:border-black/[0.18] focus-within:border-black/[0.3] dark:border-white/[0.08] dark:bg-[#171714] dark:hover:border-white/[0.16] dark:focus-within:border-white/[0.28]"
  >
    <span className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.16em] text-[#8A867D] transition-colors group-hover:text-[#5F5C55] dark:text-[#6E6B64] dark:group-hover:text-[#9A978F]">
      <svg
        className="h-3.5 w-3.5 shrink-0"
        fill="none"
        stroke="currentColor"
        viewBox="0 0 24 24"
        strokeWidth={1.6}
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        {icon}
      </svg>
      {label}
    </span>
    <select
      id={id}
      value={value}
      onChange={(e) => onChange(e.target.value as T)}
      disabled={disabled}
      className="w-full cursor-pointer appearance-none border-0 bg-transparent pr-6 text-sm font-medium text-[#141412] outline-none disabled:cursor-not-allowed disabled:opacity-50 dark:text-[#F2F0EC]"
    >
      {options.map((option) => (
        <option
          key={option.value}
          value={option.value}
          className="bg-[#FAF9F6] text-[#141412] dark:bg-[#171714] dark:text-[#F2F0EC]"
        >
          {option.label}
        </option>
      ))}
    </select>
    <svg
      className="pointer-events-none absolute right-4 bottom-3.5 h-3.5 w-3.5 text-[#8A867D] dark:text-[#6E6B64]"
      fill="none"
      stroke="currentColor"
      viewBox="0 0 24 24"
      strokeWidth={1.75}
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
    className="group flex w-full flex-col gap-3 rounded-lg border border-black/[0.08] bg-[#FAF9F6] p-5 text-left transition-all duration-150 hover:border-black/[0.2] hover:bg-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 dark:border-white/[0.08] dark:bg-[#171714] dark:hover:border-white/[0.18] dark:hover:bg-[#1C1C19] dark:focus-visible:ring-[#F2F0EC]/40"
  >
    <div className="flex w-full items-center justify-between gap-2">
      <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-[#8A867D] dark:text-[#6E6B64]">
        {index} · {tag}
      </span>
      <span
        className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-black/[0.08] text-[#6E6B64] transition-all duration-150 group-hover:border-[#141412] group-hover:bg-[#141412] group-hover:text-[#F2F0EC] dark:border-white/[0.1] dark:text-[#8E8B82] dark:group-hover:border-[#F2F0EC] dark:group-hover:bg-[#F2F0EC] dark:group-hover:text-[#11110F]"
        aria-hidden="true"
      >
        <svg
          className="h-3.5 w-3.5 transition-transform duration-150 group-hover:translate-x-0.5"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth={1.75}
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M5 12h14m-6-6 6 6-6 6" />
        </svg>
      </span>
    </div>

    <div>
      <h2 className="m-0 text-[15px] font-medium tracking-[-0.015em] text-[#141412] dark:text-[#F2F0EC]">
        {title}
      </h2>
      <p className="m-0 mt-1.5 text-xs leading-5 text-[#6E6B64] dark:text-[#8E8B82]">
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
        className="mx-auto w-full max-w-6xl px-4 py-8 sm:px-6 lg:px-10 lg:py-10"
        data-returning={hasHistory ? "true" : "false"}
      >
        <div className="mb-6 grid grid-cols-1 items-end gap-4 lg:grid-cols-[minmax(0,65fr)_minmax(0,35fr)] lg:gap-10">
          <div className="flex flex-col gap-2">
            <span className="font-mono text-[10px] uppercase tracking-[0.22em] text-[#8A867D] dark:text-[#6E6B64]">
              Studio · Whisper v3
            </span>
            {hasHistory ? (
              <h1 className="m-0 text-3xl font-medium leading-none tracking-[-0.03em] text-[#141412] dark:text-[#F2F0EC]">
                New transcription
              </h1>
            ) : (
              <>
                <h1 className="m-0 text-balance text-3xl font-medium leading-[1.12] tracking-[-0.03em] text-[#141412] dark:text-[#F2F0EC] sm:text-4xl">
                  Every word. Every speaker.
                </h1>
                <p className="m-0 max-w-xl text-sm leading-6 text-[#6E6B64] dark:text-[#9A978F]">
                  Turn video or audio into a transcript with named speakers, translations, and subtitles synced to your file.
                </p>
              </>
            )}
          </div>

          <div className="hidden items-center justify-between pb-1 lg:flex">
            <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-[#8A867D] dark:text-[#6E6B64]">
              Quick reference
            </span>
          </div>
        </div>

        <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-[minmax(0,65fr)_minmax(0,35fr)] lg:gap-10">
          <div className="flex min-w-0 flex-col gap-8">
            <div className="flex flex-col gap-3.5">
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
                  "group relative flex min-h-[196px] flex-col items-center justify-center gap-4 overflow-hidden rounded-lg border border-dashed px-6 py-10 text-center transition-all duration-200",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 dark:focus-visible:ring-[#F2F0EC]/40",
                  dragActive
                    ? "border-solid border-[#141412] bg-[#141412] text-[#F2F0EC] dark:border-[#F2F0EC] dark:bg-[#22221E]"
                    : "border-black/[0.16] bg-[#FAF9F6] text-[#141412] hover:border-black/[0.3] hover:bg-white dark:border-white/[0.14] dark:bg-[radial-gradient(ellipse_at_top,rgba(242,240,236,0.05),transparent_70%),#171714] dark:text-[#F2F0EC] dark:hover:border-white/[0.26] dark:hover:bg-[radial-gradient(ellipse_at_top,rgba(242,240,236,0.08),transparent_70%),#1B1B17]",
                  isTranscribing ? "cursor-not-allowed opacity-50" : "cursor-pointer",
                ].join(" ")}
              >
                <span
                  className={[
                    "flex h-11 w-11 items-center justify-center rounded-full border transition-transform duration-200 group-hover:-translate-y-0.5",
                    dragActive
                      ? "border-white/25 bg-[#F2F0EC] text-[#11110F]"
                      : "border-black/[0.1] bg-[#141412] text-[#F2F0EC] dark:border-white/[0.14] dark:bg-[#F2F0EC] dark:text-[#11110F]",
                  ].join(" ")}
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
                    <path d="M12 16V4m0 0-4 4m4-4 4 4" />
                    <path d="M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2" />
                  </svg>
                </span>

                <div className="flex flex-col items-center gap-1">
                  <span className="text-[15px] font-medium tracking-[-0.015em]">
                    {dragActive ? "Release to upload" : "Drop a video or audio file"}
                  </span>
                  <span
                    className={[
                      "text-xs",
                      dragActive ? "text-white/70" : "text-[#6E6B64] dark:text-[#8E8B82]",
                    ].join(" ")}
                  >
                    or{" "}
                    <span
                      className={[
                        "font-medium underline underline-offset-4 transition-colors",
                        dragActive
                          ? "text-[#F2F0EC]"
                          : "text-[#141412] dark:text-[#F2F0EC]",
                      ].join(" ")}
                    >
                      browse your computer
                    </span>
                  </span>
                </div>

                <span
                  className={[
                    "font-mono text-[11px]",
                    dragActive ? "text-white/50" : "text-[#8A867D] dark:text-[#6B6860]",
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
                    "flex flex-col gap-2.5 rounded-lg border px-4 py-3.5",
                    durationLimitError
                      ? "border-black/25 bg-[#ECEAE3] dark:border-white/20 dark:bg-[#1E1E1A]"
                      : "border-black/[0.12] bg-white dark:border-white/[0.12] dark:bg-[#1A1A17]",
                  ].join(" ")}
                >
                  <div className="flex items-center gap-3">
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#141412] text-[#F2F0EC] dark:bg-[#F2F0EC] dark:text-[#11110F]">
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
                      <span className="truncate text-sm font-medium text-[#141412] dark:text-[#F2F0EC]">
                        {file.name}
                      </span>
                      <span className="font-mono text-[11px] text-[#8A867D] dark:text-[#7E7B73]">
                        {getFileTypeLabel(file.type)} · {formatFileSize(file.size)}
                        {formattedDuration ? (
                          <span className="tabular-nums"> · {formattedDuration}</span>
                        ) : null}
                      </span>
                    </div>

                    {!durationLimitError && (
                      <span className="rounded-full bg-black/[0.06] px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.12em] text-[#141412] dark:bg-white/[0.08] dark:text-[#F2F0EC]">
                        Ready
                      </span>
                    )}

                    {onResetFile && !isTranscribing && (
                      <button
                        type="button"
                        onClick={onResetFile}
                        aria-label="Remove selected file"
                        className="inline-flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-full text-[#8A867D] transition-colors hover:bg-black/[0.05] hover:text-[#141412] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 dark:text-[#7E7B73] dark:hover:bg-white/[0.06] dark:hover:text-[#F2F0EC]"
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
                      className="flex flex-wrap items-center justify-between gap-2 border-t border-black/[0.08] pt-2.5 dark:border-white/[0.08]"
                    >
                      <p className="m-0 text-xs font-medium leading-5 text-[#141412] dark:text-[#F2F0EC]">
                        {durationLimitError}
                      </p>
                      <button
                        type="button"
                        onClick={handleButtonClick}
                        className="cursor-pointer rounded-full border border-black/[0.16] px-3 py-1 text-xs font-medium text-[#141412] transition-colors hover:bg-[#141412] hover:text-[#F2F0EC] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 dark:border-white/[0.16] dark:text-[#F2F0EC] dark:hover:bg-[#F2F0EC] dark:hover:text-[#11110F]"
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
                <div className="pt-1">
                  <button
                    type="button"
                    onClick={handleStartTranscriptionClick}
                    className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-full bg-[#141412] px-6 text-sm font-medium tracking-[-0.01em] text-[#F2F0EC] transition-all duration-150 hover:bg-[#262521] active:scale-[0.99] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 focus-visible:ring-offset-2 dark:bg-[#F2F0EC] dark:text-[#11110F] dark:hover:bg-white dark:focus-visible:ring-[#F2F0EC]/40 dark:focus-visible:ring-offset-[#11110F]"
                  >
                    Start transcribing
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
                      <path d="M14 5l7 7m0 0l-7 7m7-7H3" />
                    </svg>
                  </button>
                </div>
              )}

              <p className="m-0 text-xs leading-5 text-[#8A867D] dark:text-[#6E6B64]">
                {modelHint}
              </p>
            </div>

            <div className="min-w-0">{children}</div>
          </div>

          <aside
            aria-label="Transcription guides"
            className="flex min-w-0 flex-col gap-3.5 lg:sticky lg:top-20"
          >
            <div className="flex items-center justify-between lg:hidden">
              <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-[#8A867D] dark:text-[#6E6B64]">
                Quick reference
              </span>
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

            <div className="mt-2 border-t border-black/[0.08] pt-5 dark:border-white/[0.08]">
              <dl className="m-0 grid grid-cols-2 gap-x-6 gap-y-5">
                <div>
                  <dd className="m-0 text-lg font-medium tracking-[-0.02em] tabular-nums text-[#141412] dark:text-[#F2F0EC]">
                    4.0 GB
                  </dd>
                  <dt className="mt-0.5 text-xs text-[#8A867D] dark:text-[#6E6B64]">
                    Max file size
                  </dt>
                </div>
                <div>
                  <dd className="m-0 text-lg font-medium tracking-[-0.02em] tabular-nums text-[#141412] dark:text-[#F2F0EC]">
                    {isAdmin ? "Unlimited" : `${maxFreeMinutes} min`}
                  </dd>
                  <dt className="mt-0.5 text-xs text-[#8A867D] dark:text-[#6E6B64]">
                    Duration cap
                  </dt>
                </div>
                <div className="col-span-2">
                  <dd className="m-0 font-mono text-xs font-medium tracking-[0.04em] text-[#141412] dark:text-[#D4D1C8]">
                    MP4 · MKV · MOV · MP3 · WAV · WebM
                  </dd>
                  <dt className="mt-0.5 text-xs text-[#8A867D] dark:text-[#6E6B64]">
                    Supported media formats
                  </dt>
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
            className="m-0 flex list-none flex-col divide-y divide-black/[0.07] rounded-lg border border-black/[0.08] bg-[#FAF9F6] p-0 dark:divide-white/[0.07] dark:border-white/[0.08] dark:bg-[#171714]"
          >
            {HOW_IT_WORKS_STEPS.map(({ step, title, detail }) => (
              <li key={step} className="flex items-start gap-4 p-4">
                <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#141412] font-mono text-[11px] font-medium text-[#F2F0EC] dark:bg-[#F2F0EC] dark:text-[#11110F]">
                  {step}
                </span>
                <div className="min-w-0">
                  <h3 className="m-0 text-sm font-medium text-[#141412] dark:text-[#F2F0EC]">
                    {title}
                  </h3>
                  <p className="m-0 mt-1 text-xs leading-5 text-[#6E6B64] dark:text-[#8E8B82]">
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
