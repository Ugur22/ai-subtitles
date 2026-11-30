import React from "react";
import { match } from "ts-pattern";
import { OutputPreview } from "./OutputPreview";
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

const SelectField = <T extends string>({ id, label, icon, value, onChange, options, disabled }: SelectFieldProps<T>) => (
  <label
    htmlFor={id}
    className="upload-language relative flex min-h-11 cursor-pointer items-center gap-2 rounded-md border border-border-subtle bg-surface px-4 transition-colors duration-150 focus-within:border-accent focus-within:ring-1 focus-within:ring-accent-border"
  >
    <svg className="h-4 w-4 shrink-0 text-text-tertiary" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {icon}
    </svg>
    <span className="text-sm text-text-secondary">{label}</span>
    <select
      id={id}
      value={value}
      onChange={(e) => onChange(e.target.value as T)}
      disabled={disabled}
      className="ml-auto min-w-0 max-w-full cursor-pointer appearance-none border-0 bg-transparent pr-5 text-sm font-medium text-text-primary outline-none"
    >
      {options.map((option) => (
        <option key={option.value} value={option.value} className="bg-overlay text-text-primary">
          {option.label}
        </option>
      ))}
    </select>
    <svg className="pointer-events-none absolute right-4 h-3 w-3 text-text-tertiary" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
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

const HowItWorksSteps: React.FC<{ id: string }> = ({ id }) => (
  <ol id={id} aria-label="How transcription works" className="m-0 grid list-none gap-6 p-0 pb-3 pt-3 sm:grid-cols-3">
    {[
      { step: '01', title: 'Bring your footage', detail: 'Upload a video, recording, interview, or podcast.' },
      { step: '02', title: 'Let it process', detail: 'We transcribe, separate speakers, and translate. You can come back later.' },
      { step: '03', title: 'Work with every word', detail: 'Follow the transcript alongside your video, with speakers and timestamps.' },
    ].map(({ step, title, detail }) => (
      <li key={step} className="flex gap-3">
        <span className="mono pt-0.5 text-[11px] text-accent">{step}</span>
        <div>
          <h2 className="m-0 text-[13px] font-medium text-text-primary">{title}</h2>
          <p className="mb-0 mt-1 max-w-[32ch] text-xs leading-5 text-text-tertiary">{detail}</p>
        </div>
      </li>
    ))}
  </ol>
);

const DisclosureChevron: React.FC<{ open: boolean }> = ({ open }) => (
  <svg
    className={`h-3.5 w-3.5 shrink-0 text-text-tertiary transition-transform duration-150 ${open ? "rotate-90" : ""}`}
    fill="none"
    stroke="currentColor"
    viewBox="0 0 24 24"
    strokeWidth={2}
    aria-hidden="true"
  >
    <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
  </svg>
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
    const [showExample, setShowExample] = React.useState(false);
    const [showHelp, setShowHelp] = React.useState(false);
    const exampleId = React.useId();
    const helpId = React.useId();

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

    const dropzoneState = dragActive
      ? "border-solid border-accent bg-accent-dim ring-1 ring-accent-border"
      : "border-border-default bg-surface shadow-sm";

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
      <section className="upload-workspace relative overflow-hidden" data-returning={hasHistory ? "true" : "false"}>
        <header className="upload-workspace-header relative z-[1]">
          <div className="upload-workspace-header-inner mx-auto flex max-w-page items-center justify-between gap-4 px-5 py-3.5 sm:px-8">
            <span className="text-sm font-semibold text-text-primary">
              AI Subs <span className="ml-3 border-l border-border-default pl-3 font-normal text-text-tertiary">Workspace</span>
            </span>
          </div>
        </header>
        <div className="upload-workspace-grid relative mx-auto grid max-w-page gap-6 px-5 py-6 sm:gap-8 sm:px-8">
          <div className="upload-workspace-form flex min-w-0 flex-col gap-5">
            {hasHistory ? (
              <div className="flex flex-col gap-1">
                <h1 className="m-0 text-2xl font-medium leading-tight tracking-[-0.025em] text-text-primary">
                  New transcription
                </h1>
              </div>
            ) : (
              <div className="flex flex-col gap-3">
                <h1 className="m-0 text-balance text-[32px] font-medium leading-[1.12] tracking-[-0.035em] text-text-primary sm:text-[38px]">
                  Every word. Every speaker.
                </h1>
                <p className="m-0 text-base leading-6 text-text-secondary">
                  Turn video or audio into a transcript with named speakers, translations, and subtitles synced to your file.
                </p>
              </div>
            )}

            <div className="flex flex-col gap-3">
              <div
                onDragEnter={handleDrag}
                onDragLeave={handleDrag}
                onDragOver={handleDrag}
                onDrop={handleDrop}
                onClick={isTranscribing ? undefined : handleButtonClick}
                onKeyDown={handleDropzoneKeyDown}
                className={`upload-dropzone flex min-h-[128px] items-center gap-4 rounded-lg border border-dashed p-4 sm:p-5 motion-safe:transition-colors motion-safe:duration-150 focus-visible:border-accent focus-visible:bg-accent-dim focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${dropzoneState} ${
                  isTranscribing ? "cursor-not-allowed opacity-50" : "cursor-pointer"
                }`}
                data-drag-active={dragActive}
                role="button"
                tabIndex={isTranscribing ? -1 : 0}
                aria-disabled={isTranscribing}
                aria-label="Drop a file here or click to browse"
              >
                <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-md bg-accent-dim text-accent">
                  <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M12 16V4m0 0-4 4m4-4 4 4" />
                    <path d="M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2" />
                  </svg>
                </span>
                <span className="flex min-w-0 flex-col gap-1">
                  <span className="text-base font-medium text-text-primary">
                    {dragActive ? "Release to upload" : "Drop a video or audio file"}
                  </span>
                  <span className="text-sm text-text-tertiary">
                    or <span className="text-accent underline underline-offset-[3px]">browse your computer</span>
                  </span>
                  <span className="mono mt-1 text-[11px] text-text-tertiary">
                    {formatHint}
                  </span>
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
                  className={`flex flex-col gap-2 rounded-md border px-4 py-3 ${
                    durationLimitError ? "upload-file-error" : "border-border-subtle bg-surface"
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <span
                      className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-sm ${
                        durationLimitError ? "bg-subtle text-c-error" : "bg-accent-dim text-accent"
                      }`}
                    >
                      <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                        <path d="M14.752 11.168l-3.197-2.132A1 1 0 0010 9.87v4.263a1 1 0 001.555.832l3.197-2.132a1 1 0 000-1.664z" />
                        <path d="M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                      </svg>
                    </span>
                    <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                      <span className="truncate text-[13px] font-medium text-text-primary">{file.name}</span>
                      <span className="text-xs text-text-tertiary">
                        {getFileTypeLabel(file.type)} · {formatFileSize(file.size)}
                        {formattedDuration ? <span className="tabular-nums"> · {formattedDuration}</span> : null}
                      </span>
                    </span>
                    {!durationLimitError && <span className="text-xs font-medium text-accent">Ready</span>}
                    {onResetFile && !isTranscribing && (
                      <button
                        type="button"
                        onClick={onResetFile}
                        aria-label="Remove selected file"
                        className="inline-flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent text-text-tertiary transition-colors duration-100 hover:bg-subtle hover:text-text-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
                      >
                        <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <path d="M18 6 6 18M6 6l12 12" />
                        </svg>
                      </button>
                    )}
                  </div>
                  {durationLimitError && (
                    <div role="alert" className="flex flex-wrap items-center justify-between gap-2 border-t border-border-subtle pt-2">
                      <p className="m-0 text-xs leading-5 text-c-error">{durationLimitError}</p>
                      <button
                        type="button"
                        onClick={handleButtonClick}
                        className="cursor-pointer border-0 bg-transparent p-0 text-xs font-medium text-text-primary underline underline-offset-2 hover:text-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
                      >
                        Choose another file
                      </button>
                    </div>
                  )}
                </div>
              )}

              <div className={`grid gap-3 ${hasHistory ? "md:grid-cols-2" : ""}`}>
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
                  className="btn-primary h-11 w-full gap-2"
                >
                  Start transcribing
                  <svg className="h-4 w-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M14 5l7 7m0 0l-7 7m7-7H3" />
                  </svg>
                </button>
              )}
              <p className="m-0 text-xs leading-5 text-text-tertiary">{modelHint}</p>
            </div>
          </div>
          <div className="upload-workspace-jobs min-w-0">{children}</div>
          {!hasHistory && (
            <div className="upload-workspace-example min-w-0" data-expanded={showExample}>
              <button
                type="button"
                aria-expanded={showExample}
                aria-controls={exampleId}
                onClick={() => setShowExample(!showExample)}
                className="-ml-2 inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-md border-0 bg-transparent px-2 py-2 text-left text-sm font-medium text-text-secondary transition-colors duration-100 hover:text-text-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
              >
                <DisclosureChevron open={showExample} />
                {showExample ? "Hide example" : "See an example"}
              </button>
              <div id={exampleId} className="upload-workspace-preview pt-2">
                <OutputPreview />
              </div>
            </div>
          )}
          <div className="upload-workspace-help border-t border-border-subtle pt-3">
            <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
              <button
                type="button"
                aria-expanded={showHelp}
                aria-controls={helpId}
                onClick={() => setShowHelp((open) => !open)}
                className="-ml-2 inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-md border-0 bg-transparent px-2 py-2 text-left text-sm font-medium text-text-secondary transition-colors duration-100 hover:text-text-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
              >
                <DisclosureChevron open={showHelp} />
                How transcription works
              </button>
              {hasHistory && (
                <button
                  type="button"
                  aria-expanded={showExample}
                  aria-controls={exampleId}
                  onClick={() => setShowExample((open) => !open)}
                  className="inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-md border-0 bg-transparent px-2 py-2 text-left text-sm font-medium text-text-secondary transition-colors duration-100 hover:text-text-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
                >
                  <DisclosureChevron open={showExample} />
                  {showExample ? "Hide example" : "See an example"}
                </button>
              )}
            </div>
            {showHelp && <HowItWorksSteps id={helpId} />}
            {hasHistory && showExample && (
              <div id={exampleId} className="pt-4">
                <OutputPreview />
              </div>
            )}
          </div>
        </div>
      </section>
    );
  }
);
UploadZone.displayName = "UploadZone";
