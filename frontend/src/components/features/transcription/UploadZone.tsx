import React, { useCallback, useState } from "react";
import { match } from "ts-pattern";
import { OutputPreview } from "./OutputPreview";
import { HelperModal } from "./HelperModal";
import { formatFileSize } from "../../../utils/file";
import { secondsToTimeString } from "../../../utils/time";
import type { WhisperModelChoice } from "../../../types/job";
import {
  CAPTION_PROVIDER_INFO,
  estimateCaptionUsage,
  isVideoFileForCaptioning,
  type CaptionProvider,
  type CaptionProviderSelection,
  type UnusableCaptionKey,
} from "./captionEstimate";

interface SelectOption<T extends string = string> {
  value: T;
  label: string;
}

interface SelectFieldProps<T extends string> {
  id: string;
  label: string;
  value: T;
  onChange: (value: T) => void;
  options: SelectOption<T>[];
  disabled: boolean;
}

const SelectField = <T extends string>({
  id,
  label,
  value,
  onChange,
  options,
  disabled,
}: SelectFieldProps<T>) => (
  <div className="flex flex-col gap-1.5">
    <label
      htmlFor={id}
      className="text-xs font-medium text-[#6B6760] dark:text-[#98959E]"
    >
      {label}
    </label>
    <div className="relative">
      <select
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value as T)}
        disabled={disabled}
        className="h-10 w-full cursor-pointer appearance-none rounded-md border border-black/[0.1] bg-white/80 px-3.5 pr-9 text-sm font-normal text-[#141418] transition-colors duration-150 hover:border-[#B86B35]/45 focus:border-[#B86B35] focus:outline-none disabled:cursor-not-allowed disabled:opacity-50 dark:border-white/[0.1] dark:bg-[#1B1B22]/85 dark:text-[#F4EFE9] dark:hover:border-[#E29F6E]/45 dark:focus:border-[#E29F6E]/70"
      >
        {options.map((option) => (
          <option
            key={option.value}
            value={option.value}
            className="bg-[#F3F0EB] text-[#141418] dark:bg-[#17171D] dark:text-[#F4EFE9]"
          >
            {option.label}
          </option>
        ))}
      </select>
      <svg
        className="pointer-events-none absolute right-3.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#78746C] dark:text-[#8E8C94]"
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
    </div>
  </div>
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
  captionSelection?: CaptionProviderSelection;
  onCaptionSelectionChange?: (selection: CaptionProviderSelection) => void;
  availableCaptionProviders?: CaptionProvider[];
  unusableCaptionKeys?: UnusableCaptionKey[];
  isLoadingCaptionKeys?: boolean;
  onOpenApiKeySettings?: () => void;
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
  tag: string;
  subtitle: string;
  featured?: boolean;
  onClick: () => void;
}

const HelperCard: React.FC<HelperCardProps> = ({
  index,
  tag,
  subtitle,
  featured = false,
  onClick,
}) => (
  <button
    type="button"
    onClick={onClick}
    className={[
      "group flex w-full flex-col gap-1.5 rounded-lg border px-5 py-4 text-left backdrop-blur-xl transition-all duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E29F6E]/55",
      featured
        ? "border-[#B86B35]/50 bg-[radial-gradient(ellipse_at_top_right,rgba(184,107,53,0.16),rgba(255,255,255,0.88)_70%)] hover:border-[#B86B35]/80 dark:border-[#E29F6E]/55 dark:bg-[radial-gradient(ellipse_at_top_right,rgba(226,159,110,0.22),rgba(20,20,25,0.84)_72%)] dark:hover:border-[#E29F6E]/85"
        : "border-black/[0.09] bg-white/75 hover:border-[#B86B35]/45 hover:bg-white/90 dark:border-white/[0.09] dark:bg-[#141419]/75 dark:hover:border-[#E29F6E]/45 dark:hover:bg-[#191921]/85",
    ].join(" ")}
  >
    <span className="flex items-center justify-between gap-2 text-[17px] font-medium tracking-[-0.015em] text-[#141418] dark:text-[#F5E8DC]">
      <span>
        {index} · {tag}
      </span>
      <svg
        className="h-3.5 w-3.5 text-[#8A857C] opacity-0 transition-all duration-150 group-hover:translate-x-0.5 group-hover:text-[#B86B35] group-hover:opacity-100 dark:text-[#98959E] dark:group-hover:text-[#E29F6E]"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth={1.75}
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M5 12h14m-6-6 6 6-6 6" />
      </svg>
    </span>
    <span className="text-xs text-[#6B6760] dark:text-[#98959E]">
      {subtitle}
    </span>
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
    captionSelection = "off",
    onCaptionSelectionChange,
    availableCaptionProviders = [],
    unusableCaptionKeys = [],
    isLoadingCaptionKeys = false,
    onOpenApiKeySettings,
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

    const showCaptionOption = isVideoFileForCaptioning(file);
    const resolvedCaptionSelection: CaptionProviderSelection =
      availableCaptionProviders.length === 0 || captionSelection === "off"
        ? "off"
        : availableCaptionProviders.includes(captionSelection)
          ? captionSelection
          : availableCaptionProviders[0];
    const activeCaptionInfo =
      resolvedCaptionSelection === "off" ? null : CAPTION_PROVIDER_INFO[resolvedCaptionSelection];
    const captionEstimate =
      resolvedCaptionSelection === "off"
        ? null
        : estimateCaptionUsage(selectedFileDuration, resolvedCaptionSelection);
    const captionCallPhrase =
      captionEstimate && (captionEstimate.isUpperBound || captionEstimate.exceedsUploadPass)
        ? `up to ${captionEstimate.uploadCalls} vision calls`
        : captionEstimate
          ? `~${captionEstimate.uploadCalls} vision calls`
          : "";
    const captionBackfillSuffix = captionEstimate?.exceedsUploadPass
      ? " during upload, plus any background backfill if enabled"
      : " during upload";
    const captionOptions: SelectOption<CaptionProviderSelection>[] = [
      ...availableCaptionProviders.map((provider) => ({
        value: provider as CaptionProviderSelection,
        label: `${CAPTION_PROVIDER_INFO[provider].shortLabel} (${CAPTION_PROVIDER_INFO[provider].model})`,
      })),
      { value: "off", label: "Off — built-in visual search only (free)" },
    ];
    const captionHint =
      resolvedCaptionSelection === "off" || !activeCaptionInfo || !captionEstimate
        ? "Skipped — 0 AI calls. Built-in visual search still runs locally for free."
        : `Uses your ${activeCaptionInfo.shortLabel} key (${captionEstimate.model}): ${captionCallPhrase} (est. ${captionEstimate.costRangeLabel}${captionBackfillSuffix}).`;

    const captionKeyWarning =
      unusableCaptionKeys.length > 0 ? (
        <div
          role="status"
          className="flex flex-col gap-1 border-l-2 border-[#B86B35] pl-2.5 dark:border-[#E29F6E]"
        >
          {unusableCaptionKeys.map((key) => (
            <p key={key.provider} className="m-0 text-[11px] leading-4 text-[#141418] dark:text-[#F4EFE9]">
              <span className="font-medium">Your {key.shortLabel} key can&apos;t be used:</span> {key.reason}
            </p>
          ))}
          {onOpenApiKeySettings && (
            <div>
              <button
                type="button"
                onClick={onOpenApiKeySettings}
                className="cursor-pointer bg-transparent p-0 text-[11px] font-medium text-[#B86B35] underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E29F6E]/50 dark:text-[#E29F6E]"
              >
                Fix in Settings
              </button>
            </div>
          )}
        </div>
      ) : null;

    return (
      <section
        className="mx-auto w-full max-w-6xl px-4 py-5 sm:px-6 lg:px-10 lg:py-6"
        data-returning={hasHistory ? "true" : "false"}
      >
        <div className="mb-5">
          {hasHistory ? (
            <h1 className="m-0 text-[28px] font-medium leading-tight tracking-[-0.025em] text-[#141418] dark:text-[#F5E8DC]">
              New transcription
            </h1>
          ) : (
            <div className="flex flex-col gap-1.5">
              <h1 className="m-0 text-balance text-3xl font-medium leading-tight tracking-[-0.025em] text-[#141418] dark:text-[#F5E8DC] sm:text-4xl">
                Every word. Every speaker.
              </h1>
              <p className="m-0 max-w-xl text-sm leading-6 text-[#6B6760] dark:text-[#98959E]">
                Turn video or audio into a transcript with named speakers, translations, and subtitles synced to your file.
              </p>
            </div>
          )}
        </div>

        <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,66fr)_minmax(0,34fr)] lg:gap-7">
          <div className="flex min-w-0 flex-col gap-5 rounded-xl border border-black/[0.08] bg-white/75 p-5 backdrop-blur-xl dark:border-white/[0.09] dark:bg-[#141419]/75 dark:shadow-[inset_0_1px_0_rgba(255,255,255,0.05)]">
            <div className="flex flex-col gap-4">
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
                  "group relative flex min-h-[178px] flex-col items-center justify-center gap-3 rounded-lg border border-dashed px-6 py-8 text-center transition-all duration-200",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E29F6E]/60",
                  dragActive
                    ? "border-solid border-[#B86B35] bg-[#1D1816]/90 text-[#F5E8DC] dark:border-[#E29F6E] dark:bg-[#221B18]/85"
                    : "border-black/[0.15] bg-[#F7F5F0]/75 text-[#141418] hover:border-[#B86B35]/55 hover:bg-white dark:border-white/[0.14] dark:bg-[#1A1A21]/60 dark:text-[#F4EFE9] dark:hover:border-[#E29F6E]/50 dark:hover:bg-[#1E1E26]/80",
                  isTranscribing ? "cursor-not-allowed opacity-50" : "cursor-pointer",
                ].join(" ")}
              >
                <svg
                  className="h-9 w-9 text-[#B86B35] transition-transform duration-200 group-hover:-translate-y-0.5 dark:text-[#E29F6E]"
                  viewBox="0 0 36 36"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={1.5}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <path d="M8 20v-4" />
                  <path d="M12 24V12" />
                  <path d="M16 21v-6" />
                  <path d="M20 26V10" />
                  <path d="M24 22v-8" />
                  <path d="M28 24v-6" />
                  <path d="M25.5 20.5 28 18l2.5 2.5" />
                </svg>

                <div className="flex flex-col items-center gap-1">
                  <span className="text-[15px] font-medium tracking-[-0.01em]">
                    {dragActive ? "Release to upload" : "Drop a video or audio file"}
                  </span>
                  <span
                    className={[
                      "text-xs",
                      dragActive ? "text-white/75" : "text-[#78746C] dark:text-[#8E8C94]",
                    ].join(" ")}
                  >
                    or{" "}
                    <span className="underline underline-offset-4 transition-colors group-hover:text-[#B86B35] dark:group-hover:text-[#E29F6E]">
                      browse your computer
                    </span>
                  </span>
                </div>

                <span
                  className={[
                    "font-mono text-[11px]",
                    dragActive ? "text-white/55" : "text-[#8A857C] dark:text-[#6E6C75]",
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
                    "flex flex-col gap-2.5 rounded-lg border px-4 py-3",
                    durationLimitError
                      ? "border-[#B86B35]/40 bg-[#EFEAE2] dark:border-[#E29F6E]/40 dark:bg-[#231B16]"
                      : "border-black/[0.1] bg-white dark:border-white/[0.12] dark:bg-[#1B1B22]",
                  ].join(" ")}
                >
                  <div className="flex items-center gap-3">
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-[#B86B35]/15 text-[#B86B35] dark:bg-[#E29F6E]/15 dark:text-[#E29F6E]">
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
                      <span className="truncate text-sm font-medium text-[#141418] dark:text-[#F4EFE9]">
                        {file.name}
                      </span>
                      <span className="font-mono text-[11px] text-[#78746C] dark:text-[#8E8C94]">
                        {getFileTypeLabel(file.type)} · {formatFileSize(file.size)}
                        {formattedDuration ? (
                          <span className="tabular-nums"> · {formattedDuration}</span>
                        ) : null}
                      </span>
                    </div>

                    {!durationLimitError && (
                      <span className="rounded-full border border-[#B86B35]/30 px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.1em] text-[#B86B35] dark:border-[#E29F6E]/35 dark:text-[#E29F6E]">
                        Ready
                      </span>
                    )}

                    {onResetFile && !isTranscribing && (
                      <button
                        type="button"
                        onClick={onResetFile}
                        aria-label="Remove selected file"
                        className="inline-flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-md text-[#78746C] transition-colors hover:bg-black/[0.05] hover:text-[#141418] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E29F6E]/50 dark:text-[#8E8C94] dark:hover:bg-white/[0.07] dark:hover:text-[#F4EFE9]"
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
                      <p className="m-0 text-xs font-medium leading-5 text-[#141418] dark:text-[#F4EFE9]">
                        {durationLimitError}
                      </p>
                      <button
                        type="button"
                        onClick={handleButtonClick}
                        className="cursor-pointer rounded-md border border-black/[0.18] px-3 py-1 text-xs font-medium text-[#141418] transition-colors hover:bg-[#141418] hover:text-[#F4EFE9] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E29F6E]/50 dark:border-white/[0.18] dark:text-[#F4EFE9] dark:hover:bg-[#E29F6E] dark:hover:text-[#09090C]"
                      >
                        Choose another file
                      </button>
                    </div>
                  )}
                </div>
              )}

              <div className="flex flex-col gap-3">
                <SelectField
                  id="language-select"
                  label="Spoken language"
                  value={selectedLanguage}
                  onChange={onLanguageChange}
                  options={languageOptions}
                  disabled={isTranscribing}
                />
                <SelectField
                  id="model-select"
                  label="Model"
                  value={selectedModel}
                  onChange={onModelChange}
                  options={modelOptions}
                  disabled={isTranscribing}
                />
                {showCaptionOption && (
                  isLoadingCaptionKeys ? (
                    <div className="flex flex-col gap-0.5 rounded-md border border-black/[0.09] bg-[#F7F5F0]/70 px-3.5 py-2.5 dark:border-white/[0.1] dark:bg-[#1B1B22]/75">
                      <span className="text-xs font-medium text-[#141418] dark:text-[#F4EFE9]">
                        AI scene captions
                      </span>
                      <span className="text-[11px] leading-4 text-[#6B6760] dark:text-[#98959E]">
                        Checking your saved API keys...
                      </span>
                    </div>
                  ) : availableCaptionProviders.length === 0 ? (
                    <div className="flex flex-col gap-1.5 rounded-md border border-black/[0.09] bg-[#F7F5F0]/70 px-3.5 py-2.5 dark:border-white/[0.1] dark:bg-[#1B1B22]/75">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-medium text-[#141418] dark:text-[#F4EFE9]">
                          AI scene captions
                        </span>
                        <span className="rounded bg-black/[0.06] px-1.5 py-0.5 text-[10px] font-medium text-[#5A564F] dark:bg-white/[0.08] dark:text-[#A9A6B0]">
                          Off
                        </span>
                      </div>
                      <p className="m-0 text-[11px] leading-4 text-[#6B6760] dark:text-[#98959E]">
                        {captionKeyWarning
                          ? "Using built-in visual search (free, 0 AI calls) until a key works again."
                          : "Using built-in visual search (free, 0 AI calls). Add an xAI, OpenAI, or Anthropic key in Settings for AI scene captions."}
                      </p>
                      {captionKeyWarning}
                      {!captionKeyWarning && onOpenApiKeySettings && (
                        <div>
                          <button
                            type="button"
                            onClick={onOpenApiKeySettings}
                            className="cursor-pointer bg-transparent p-0 text-[11px] font-medium text-[#B86B35] underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E29F6E]/50 dark:text-[#E29F6E]"
                          >
                            Add API key in Settings
                          </button>
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="flex flex-col gap-1.5">
                      <SelectField
                        id="caption-provider-select"
                        label="AI scene captions"
                        value={resolvedCaptionSelection}
                        onChange={(value) => onCaptionSelectionChange?.(value)}
                        options={captionOptions}
                        disabled={isTranscribing}
                      />
                      <p className="m-0 text-[11px] leading-4 text-[#6B6760] dark:text-[#98959E]">
                        {captionHint}
                      </p>
                      {captionKeyWarning}
                    </div>
                  )
                )}
              </div>

              {file && !isTranscribing && !durationLimitError && (
                <button
                  type="button"
                  onClick={handleStartTranscriptionClick}
                  className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-md bg-[#141418] px-5 text-sm font-medium text-[#F5E8DC] transition-all duration-150 hover:bg-[#26262E] active:translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E29F6E]/60 dark:bg-[#E29F6E] dark:text-[#09090C] dark:hover:bg-[#EBB287]"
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
              )}

              <p className="m-0 text-xs leading-5 text-[#78746C] dark:text-[#76747E]">
                {modelHint}
              </p>
            </div>

            <div className="min-w-0 border-t border-black/[0.07] pt-4 dark:border-white/[0.08]">
              {children}
            </div>
          </div>

          <aside
            aria-label="Transcription guides"
            className="flex min-w-0 flex-col gap-3.5 lg:sticky lg:top-20"
          >
            <HelperCard
              index="01"
              tag="Pipeline"
              subtitle="How transcription works"
              featured
              onClick={() => setActiveModal("how-it-works")}
            />

            <HelperCard
              index="02"
              tag="Interactive"
              subtitle="See an example"
              onClick={() => setActiveModal("example")}
            />

            <dl className="m-0 mt-2 grid grid-cols-2 divide-x divide-black/[0.08] px-1 dark:divide-white/[0.1]">
              <div className="pr-4">
                <dd className="m-0 text-xl font-medium tracking-[-0.02em] tabular-nums text-[#141418] dark:text-[#F4EFE9]">
                  4.0 GB
                </dd>
                <dt className="mt-0.5 text-xs text-[#78746C] dark:text-[#8E8C94]">
                  Max file size
                </dt>
              </div>
              <div className="pl-5">
                <dd className="m-0 text-xl font-medium tracking-[-0.02em] tabular-nums text-[#141418] dark:text-[#F4EFE9]">
                  {isAdmin ? "Unlimited" : `${maxFreeMinutes} min`}
                </dd>
                <dt className="mt-0.5 text-xs text-[#78746C] dark:text-[#8E8C94]">
                  Duration
                </dt>
              </div>
            </dl>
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
            className="m-0 flex list-none flex-col divide-y divide-black/[0.07] rounded-md border border-black/[0.08] bg-white/80 p-0 dark:divide-white/[0.08] dark:border-white/[0.09] dark:bg-[#16161D]/85"
          >
            {HOW_IT_WORKS_STEPS.map(({ step, title, detail }) => (
              <li key={step} className="flex items-start gap-4 p-4">
                <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-[#141418] font-mono text-[11px] font-medium text-[#F4EFE9] dark:bg-[#E29F6E]/15 dark:text-[#E29F6E]">
                  {step}
                </span>
                <div className="min-w-0">
                  <h3 className="m-0 text-sm font-medium text-[#141418] dark:text-[#F4EFE9]">
                    {title}
                  </h3>
                  <p className="m-0 mt-1 text-xs leading-5 text-[#6B6760] dark:text-[#98959E]">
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
