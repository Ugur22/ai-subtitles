import { Fragment } from "react";
import { Popover, Transition } from "@headlessui/react";
import { ArrowLeftIcon } from "@heroicons/react/24/outline";
import type { TranscriptionResponse } from "../../../services/api";
import { formatProcessingTime } from "../../../utils/time";
import { SubtitleControls } from "./SubtitleControls";

interface TranscriptHeaderProps {
  transcription: TranscriptionResponse;
  onClose: () => void;
  displayDuration: string;
  languageLabel: string | undefined;
}

export const TranscriptHeader: React.FC<TranscriptHeaderProps> = ({
  transcription,
  onClose,
  displayDuration,
  languageLabel,
}) => {
  const processingTime = formatProcessingTime(transcription.transcription.processing_time);
  const inlineMeta = [displayDuration, languageLabel].filter(Boolean).join(" · ");
  const detailRows = [
    { label: "File", value: transcription.filename, mono: false, breakAll: true },
    { label: "Duration", value: displayDuration, mono: true, breakAll: false },
    { label: "Language", value: languageLabel, mono: true, breakAll: false },
    { label: "Processed in", value: processingTime, mono: false, breakAll: false },
  ].filter((row) => Boolean(row.value));

  return (
    <header
      className="flex h-12 w-full flex-shrink-0 items-center justify-between gap-3 px-4"
      style={{
        backgroundColor: "var(--bg-base)",
        borderBottom: "1px solid var(--border-subtle)",
      }}
    >
      <div className="flex min-w-0 flex-1 items-center gap-2">
        <button
          type="button"
          onClick={onClose}
          className="btn-ghost inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md px-2 text-[13px] font-medium"
          style={{ color: "var(--text-secondary)" }}
        >
          <ArrowLeftIcon className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          <span>All videos</span>
        </button>

        <span
          className="shrink-0 select-none text-xs"
          style={{ color: "var(--border-default)" }}
          aria-hidden="true"
        >
          /
        </span>

        <h1
          className="min-w-0 truncate text-[13.5px] font-medium"
          style={{ color: "var(--text-primary)" }}
          title={transcription.filename}
        >
          {transcription.filename}
        </h1>

        {inlineMeta && (
          <Popover className="relative shrink-0">
            <Popover.Button
              className="header-meta-pill font-mono tabular-nums"
              title="Video details"
            >
              {inlineMeta}
            </Popover.Button>

            <Transition
              as={Fragment}
              enter="transition ease-out duration-100"
              enterFrom="transform opacity-0 scale-95"
              enterTo="transform opacity-100 scale-100"
              leave="transition ease-in duration-75"
              leaveFrom="transform opacity-100 scale-100"
              leaveTo="transform opacity-0 scale-95"
            >
              <Popover.Panel
                className="absolute left-0 z-50 mt-1.5 w-72 rounded-lg p-3 focus:outline-none"
                style={{
                  backgroundColor: "var(--bg-overlay)",
                  border: "1px solid var(--border-subtle)",
                  boxShadow: "var(--shadow-lg)",
                }}
              >
                <dl className="space-y-2">
                  {detailRows.map(({ label, value, mono, breakAll }) => (
                    <div key={label} className="flex items-baseline justify-between gap-3">
                      <dt
                        className="shrink-0 text-[11.5px]"
                        style={{ color: "var(--text-tertiary)" }}
                      >
                        {label}
                      </dt>
                      <dd
                        className={`text-right text-xs${mono ? " font-mono tabular-nums" : ""}${breakAll ? " break-all" : ""}`}
                        style={{ color: "var(--text-primary)" }}
                      >
                        {value}
                      </dd>
                    </div>
                  ))}
                </dl>
              </Popover.Panel>
            </Transition>
          </Popover>
        )}
      </div>

      <div className="flex shrink-0 items-center">
        <SubtitleControls
          filename={transcription.filename}
          videoHash={transcription.video_hash}
          languageLabel={languageLabel}
        />
      </div>
    </header>
  );
};
