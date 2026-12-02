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
  it("adapts heading between new and returning users and opens helper modals", () => {
    const { rerender } = render(
      <UploadZone {...baseProps()} hasHistory={false}>
        <div>Recent slot</div>
      </UploadZone>,
    );

    expect(screen.getByRole("heading", { level: 1, name: "Every word. Every speaker." })).toBeTruthy();

    rerender(
      <UploadZone {...baseProps()} hasHistory={true}>
        <div>Recent slot</div>
      </UploadZone>,
    );

    expect(screen.getByRole("heading", { level: 1, name: "New transcription" })).toBeTruthy();

    const howCard = screen.getByRole("button", { name: /How transcription works/i });
    fireEvent.click(howCard);

    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(screen.getByText("Bring your footage")).toBeTruthy();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("opens the interactive OutputPreview inside the See an example modal", () => {
    vi.useFakeTimers();
    render(
      <UploadZone {...baseProps()} hasHistory={false}>
        <div />
      </UploadZone>,
    );

    fireEvent.click(screen.getByRole("button", { name: /See an example/i }));
    expect(screen.getByRole("dialog")).toBeTruthy();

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

    fireEvent.click(screen.getByRole("button", { name: "Close modal" }));
    expect(screen.queryByRole("dialog")).toBeNull();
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

  it("discloses xAI caption calls and cost, allows toggling off, and hides for audio files", () => {
    const props = baseProps();
    const onCaptionFramesChange = vi.fn();
    const videoFile = new File(["video"], "clip.mp4", { type: "video/mp4" });
    const audioFile = new File(["audio"], "podcast.mp3", { type: "audio/mpeg" });

    const { rerender } = render(
      <UploadZone
        {...props}
        file={videoFile}
        selectedFileDuration={300}
        captionFrames={true}
        onCaptionFramesChange={onCaptionFramesChange}
        xaiKeyStatus="valid"
      >
        <div />
      </UploadZone>,
    );

    const toggle = screen.getByRole("checkbox", { name: /AI scene captions \(xAI\)/i }) as HTMLInputElement;
    expect(toggle.checked).toBe(true);
    expect(screen.getByText(/Uses your xAI key \(grok-4\.3\): ~38 vision calls \(est\. ~\$0\.05–\$0\.08 during upload\)/)).toBeTruthy();

    fireEvent.click(toggle);
    expect(onCaptionFramesChange).toHaveBeenCalledWith(false);

    rerender(
      <UploadZone
        {...props}
        file={videoFile}
        selectedFileDuration={300}
        captionFrames={false}
        onCaptionFramesChange={onCaptionFramesChange}
        xaiKeyStatus="valid"
      >
        <div />
      </UploadZone>,
    );
    expect(screen.getByText(/Skipped — 0 xAI calls\. Visual search still runs locally using CLIP\./)).toBeTruthy();

    rerender(
      <UploadZone
        {...props}
        file={videoFile}
        selectedFileDuration={3600}
        captionFrames={true}
        onCaptionFramesChange={onCaptionFramesChange}
        xaiKeyStatus="missing"
      >
        <div />
      </UploadZone>,
    );
    expect(screen.getByText(/Requires a valid xAI key in Settings\. Uses grok-4\.3 \(up to 120 calls, ~\$0\.14–\$0\.25 on upload, plus any background backfill\)/)).toBeTruthy();

    rerender(
      <UploadZone
        {...props}
        file={audioFile}
        selectedFileDuration={300}
        captionFrames={true}
        onCaptionFramesChange={onCaptionFramesChange}
        xaiKeyStatus="valid"
      >
        <div />
      </UploadZone>,
    );
    expect(screen.queryByRole("checkbox", { name: /AI scene captions \(xAI\)/i })).toBeNull();
  });
});
