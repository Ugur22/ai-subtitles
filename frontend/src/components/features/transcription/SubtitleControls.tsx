import { Fragment, useState } from "react";
import toast from "react-hot-toast";
import { Menu, Transition } from "@headlessui/react";
import { ArrowDownTrayIcon, ChevronDownIcon } from "@heroicons/react/24/outline";
import { getSubtitles } from "../../../services/api";

interface SubtitleControlsProps {
  filename: string;
  videoHash?: string;
  languageLabel?: string;
}

const SpinnerIcon = () => (
  <svg
    className="h-3.5 w-3.5 animate-spin"
    xmlns="http://www.w3.org/2000/svg"
    fill="none"
    viewBox="0 0 24 24"
    aria-hidden="true"
  >
    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
    <path
      className="opacity-75"
      fill="currentColor"
      d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
    />
  </svg>
);

export const SubtitleControls = ({
  filename,
  videoHash,
  languageLabel,
}: SubtitleControlsProps) => {
  const [downloading, setDownloading] = useState<"original" | "english" | null>(null);

  const handleDownload = async (language: "original" | "english") => {
    if (downloading !== null) return;
    try {
      setDownloading(language);
      const blob = await getSubtitles(language, videoHash);

      const newBlob = new Blob([blob], { type: "text/srt;charset=utf-8" });
      const url = window.URL.createObjectURL(newBlob);
      const a = document.createElement("a");
      a.href = url;
      const baseName = filename.replace(/\.[^/.]+$/, "") || filename;
      a.download = `${baseName}_${language}.srt`;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      document.body.removeChild(a);
    } catch (error) {
      console.error("Failed to download subtitles:", error);
      toast.error("Failed to download subtitles. Please try again.");
    } finally {
      setDownloading(null);
    }
  };

  const options: Array<{
    key: "original" | "english";
    label: string;
    tag: string;
  }> = [
    {
      key: "original",
      label: "Original subtitles",
      tag: languageLabel || "ORIG",
    },
    {
      key: "english",
      label: "English subtitles",
      tag: "EN",
    },
  ];

  return (
    <Menu as="div" className="relative">
      {({ open }) => (
        <>
          <Menu.Button
            disabled={downloading !== null}
            className="header-download-btn"
            aria-label="Download subtitles"
          >
            {downloading !== null ? (
              <SpinnerIcon />
            ) : (
              <ArrowDownTrayIcon className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
            )}
            <span>{downloading !== null ? "Downloading..." : "Subtitles"}</span>
            <ChevronDownIcon
              className={`h-3 w-3 transition-transform duration-150 motion-reduce:transition-none${open ? " rotate-180" : ""}`}
              strokeWidth={2}
              aria-hidden="true"
            />
          </Menu.Button>

          <Transition
            as={Fragment}
            enter="transition ease-out duration-100"
            enterFrom="transform opacity-0 scale-95"
            enterTo="transform opacity-100 scale-100"
            leave="transition ease-in duration-75"
            leaveFrom="transform opacity-100 scale-100"
            leaveTo="transform opacity-0 scale-95"
          >
            <Menu.Items
              className="absolute right-0 z-50 mt-1.5 w-52 origin-top-right rounded-lg py-1 focus:outline-none"
              style={{
                backgroundColor: "var(--bg-overlay)",
                border: "1px solid var(--border-subtle)",
                boxShadow: "var(--shadow-lg)",
              }}
            >
              <div
                className="px-3 py-1.5 text-[10px] font-semibold uppercase tracking-wider"
                style={{ color: "var(--text-tertiary)" }}
              >
                Export .srt
              </div>

              {options.map(({ key, label, tag }) => (
                <Menu.Item key={key} disabled={downloading !== null}>
                  {({ active }) => (
                    <button
                      type="button"
                      onClick={() => handleDownload(key)}
                      className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-[13px] transition-colors duration-100"
                      style={{
                        color: "var(--text-primary)",
                        backgroundColor: active ? "var(--bg-surface)" : "transparent",
                      }}
                    >
                      <span className="flex items-center gap-2">
                        <ArrowDownTrayIcon
                          className="h-3.5 w-3.5 shrink-0"
                          strokeWidth={1.6}
                          style={{ color: "var(--text-tertiary)" }}
                          aria-hidden="true"
                        />
                        <span>{label}</span>
                      </span>
                      <span
                        className="rounded px-1.5 py-0.5 font-mono text-[10.5px] font-medium"
                        style={{
                          backgroundColor: "var(--bg-subtle)",
                          color: "var(--text-secondary)",
                        }}
                      >
                        {tag}
                      </span>
                    </button>
                  )}
                </Menu.Item>
              ))}
            </Menu.Items>
          </Transition>
        </>
      )}
    </Menu>
  );
};
