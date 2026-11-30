// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { UploadZone } from "./UploadZone";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const baseProps = () => ({
  file: null as File | null,
  dragActive: false,
  isTranscribing: false,
  fileInputRef: createRef<HTMLInputElement>(),
  handleDrag: vi.fn(),
  handleDrop: vi.fn(),
  handleButtonClick: vi.fn(),
  fileUploadHandleChange: vi.fn(),
  selectedLanguage: "",
  onLanguageChange: vi.fn(),
  handleStartTranscriptionClick: vi.fn(),
  languageOptions: [{ value: "", label: "Detect automatically" }],
  selectedModel: "large-v3" as const,
  onModelChange: vi.fn(),
  modelOptions: [
    { value: "large-v3" as const, label: "Best accuracy" },
    { value: "turbo" as const, label: "Faster (~3× speed)" },
  ],
  hasHistory: false,
  isAdmin: false,
  maxFreeMinutes: 30,
  selectedFileDuration: null as number | null,
  durationLimitError: null as string | null,
  onResetFile: vi.fn(),
});

describe("UploadZone", () => {
  it("adapts heading and preview visibility between new and returning users", () => {
    const { rerender } = render(
      <UploadZone {...baseProps()} hasHistory={false}>
        <div>Recent slot</div>
      </UploadZone>,
    );

    expect(screen.getByRole("heading", { level: 1, name: "Every word. Every speaker." })).toBeTruthy();
    expect(screen.queryByText(/your next transcript starts here/i)).toBeNull();
    expect(screen.queryByText("VIDEO / AUDIO → TRANSCRIPT")).toBeNull();

    rerender(
      <UploadZone {...baseProps()} hasHistory={true}>
        <div>Recent slot</div>
      </UploadZone>,
    );

    expect(screen.getByRole("heading", { level: 1, name: "New transcription" })).toBeTruthy();
    const toggle = screen.getByRole("button", { name: "See an example" });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");

    const helpToggle = screen.getByRole("button", { name: "How transcription works" });
    expect(helpToggle.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(helpToggle);
    expect(helpToggle.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByText("Bring your footage")).toBeTruthy();
  });

  it("makes OutputPreview rows and play button interactive", () => {
    vi.useFakeTimers();
    render(
      <UploadZone {...baseProps()} hasHistory={false}>
        <div />
      </UploadZone>,
    );

    const luciaRow = screen.getByRole("button", { name: /00:11:58.*Lucía/i });
    const martaRow = screen.getByRole("button", { name: /00:12:04.*Marta/i });
    expect(martaRow.getAttribute("aria-pressed")).toBe("true");
    expect(luciaRow.getAttribute("aria-pressed")).toBe("false");

    fireEvent.click(luciaRow);
    expect(luciaRow.getAttribute("aria-pressed")).toBe("true");
    expect(martaRow.getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByText("00:11:58 / 00:45:00")).toBeTruthy();

    const playButton = screen.getByRole("button", { name: "Play sample preview" });
    fireEvent.click(playButton);
    expect(screen.getByRole("button", { name: "Pause sample preview" })).toBeTruthy();

    act(() => {
      vi.advanceTimersByTime(2600);
    });
    expect(screen.getByRole("button", { name: /00:12:04.*Marta/i }).getAttribute("aria-pressed")).toBe("true");
  });

  it("lets users remove a selected file and blocks over-limit files inline", () => {
    const props = baseProps();
    const videoFile = new File(["video"], "long-podcast.mp4", { type: "video/mp4" });

    const { rerender } = render(
      <UploadZone {...props} file={videoFile} selectedFileDuration={900}>
        <div />
      </UploadZone>,
    );

    expect(screen.getByText(/15:00/)).toBeTruthy();
    expect(screen.getByRole("button", { name: /Start transcribing/i })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Remove selected file" }));
    expect(props.onResetFile).toHaveBeenCalledTimes(1);

    rerender(
      <UploadZone
        {...props}
        file={videoFile}
        selectedFileDuration={2700}
        durationLimitError="This file is 45 minutes — your plan supports files up to 30 minutes."
      >
        <div />
      </UploadZone>,
    );

    expect(screen.getByRole("alert").textContent).toContain("45 minutes");
    expect(screen.queryByRole("button", { name: /Start transcribing/i })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Choose another file" }));
    expect(props.handleButtonClick).toHaveBeenCalledTimes(1);
  });

  it("updates model guidance copy and surfaces plan duration cap upfront for non-admins", () => {
    const { rerender } = render(
      <UploadZone {...baseProps()} selectedModel="large-v3" isAdmin={false} maxFreeMinutes={30}>
        <div />
      </UploadZone>,
    );

    expect(screen.getByText(/up to 30 min · 4 GB max/)).toBeTruthy();
    expect(screen.getByText(/Runs in the background — you can close this tab\. Best accuracy/i)).toBeTruthy();

    rerender(
      <UploadZone {...baseProps()} selectedModel="turbo" isAdmin={true}>
        <div />
      </UploadZone>,
    );

    expect(screen.getByText("MP4 · MP3 · WAV · WebM · MOV · MKV · up to 4 GB")).toBeTruthy();
    expect(screen.getByText(/Faster mode typically finishes in a few minutes/i)).toBeTruthy();
  });
});
