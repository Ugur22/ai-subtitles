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

  it("warns before upload when a saved caption key was refused, with a link to fix it in Settings", () => {
    const onOpenApiKeySettings = vi.fn();
    const videoFile = new File(["video"], "clip.mp4", { type: "video/mp4" });
    const xaiOutOfCredits = [
      { provider: "xai" as const, shortLabel: "xAI", reason: "Out of credits or over the billing quota." },
    ];

    const { rerender } = render(
      <UploadZone
        {...baseProps()}
        file={videoFile}
        selectedFileDuration={60}
        availableCaptionProviders={[]}
        unusableCaptionKeys={xaiOutOfCredits}
        onOpenApiKeySettings={onOpenApiKeySettings}
      >
        <div />
      </UploadZone>,
    );

    expect(screen.getByText(/Your xAI key can't be used:/)).toBeTruthy();
    expect(screen.getByText(/Out of credits or over the billing quota\./)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add API key in Settings" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Fix in Settings" }));
    expect(onOpenApiKeySettings).toHaveBeenCalledTimes(1);

    rerender(
      <UploadZone
        {...baseProps()}
        file={videoFile}
        selectedFileDuration={60}
        captionSelection="openai"
        availableCaptionProviders={["openai"]}
        unusableCaptionKeys={xaiOutOfCredits}
        onOpenApiKeySettings={onOpenApiKeySettings}
      >
        <div />
      </UploadZone>,
    );

    expect((screen.getByLabelText("AI scene captions") as HTMLSelectElement).value).toBe("openai");
    expect(screen.getByText(/Your xAI key can't be used:/)).toBeTruthy();
  });

  it("lets users pick among saved vision providers, defaults to Off with Settings link when keyless, and hides for audio", () => {
    const props = baseProps();
    const onCaptionSelectionChange = vi.fn();
    const onOpenApiKeySettings = vi.fn();
    const videoFile = new File(["video"], "clip.mp4", { type: "video/mp4" });
    const audioFile = new File(["audio"], "podcast.mp3", { type: "audio/mpeg" });

    const { rerender } = render(
      <UploadZone
        {...props}
        file={videoFile}
        selectedFileDuration={300}
        captionSelection="openai"
        onCaptionSelectionChange={onCaptionSelectionChange}
        availableCaptionProviders={["xai", "openai", "anthropic"]}
        onOpenApiKeySettings={onOpenApiKeySettings}
      >
        <div />
      </UploadZone>,
    );

    const select = screen.getByLabelText("AI scene captions") as HTMLSelectElement;
    expect(select.value).toBe("openai");
    expect(screen.getByText(/Uses your OpenAI key \(gpt-4\.1-mini\): ~38 vision calls \(est\. ~\$0\.02–\$0\.03 during upload\)/)).toBeTruthy();

    fireEvent.change(select, { target: { value: "off" } });
    expect(onCaptionSelectionChange).toHaveBeenCalledWith("off");

    rerender(
      <UploadZone
        {...props}
        file={videoFile}
        selectedFileDuration={300}
        captionSelection="off"
        onCaptionSelectionChange={onCaptionSelectionChange}
        availableCaptionProviders={["xai", "openai"]}
        onOpenApiKeySettings={onOpenApiKeySettings}
      >
        <div />
      </UploadZone>,
    );
    expect(screen.getByText(/Skipped — 0 AI calls\. Built-in visual search still runs locally for free\./)).toBeTruthy();

    rerender(
      <UploadZone
        {...props}
        file={videoFile}
        selectedFileDuration={60}
        captionSelection="off"
        availableCaptionProviders={[]}
        onOpenApiKeySettings={onOpenApiKeySettings}
      >
        <div />
      </UploadZone>,
    );
    expect(screen.queryByLabelText("AI scene captions")).toBeNull();
    expect(screen.getByText(/Using built-in visual search \(free, 0 AI calls\)/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add API key in Settings" }));
    expect(onOpenApiKeySettings).toHaveBeenCalledTimes(1);

    rerender(
      <UploadZone
        {...props}
        file={videoFile}
        selectedFileDuration={60}
        isLoadingCaptionKeys={true}
      >
        <div />
      </UploadZone>,
    );
    expect(screen.getByText(/Checking your saved API keys/)).toBeTruthy();

    rerender(
      <UploadZone
        {...props}
        file={audioFile}
        selectedFileDuration={300}
        captionSelection="openai"
        availableCaptionProviders={["openai"]}
      >
        <div />
      </UploadZone>,
    );
    expect(screen.queryByLabelText("AI scene captions")).toBeNull();
    expect(screen.queryByText(/Using built-in visual search/)).toBeNull();
  });
});
