// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import type { TranscriptionResponse } from "../../../services/api";
import { TranscriptHeader } from "./TranscriptHeader";

beforeAll(() => {
  if (typeof globalThis.ResizeObserver === "undefined") {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
  }
});

const mocks = vi.hoisted(() => ({
  getSubtitles: vi.fn(),
  toastError: vi.fn(),
}));

vi.mock("../../../services/api", () => ({
  getSubtitles: (...args: unknown[]) => mocks.getSubtitles(...args),
}));

vi.mock("react-hot-toast", () => ({
  default: { error: (...args: unknown[]) => mocks.toastError(...args) },
}));

const sampleTranscription = {
  video_hash: "hash-1",
  filename: "La.casa.de.papel.S01E09.mkv",
  transcription: {
    duration: "42:38",
    language: "es",
    processing_time: "125 seconds",
    segments: [],
  },
} as unknown as TranscriptionResponse;

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("TranscriptHeader", () => {
  it("renders navigation, full title, and details popover on the metadata pill", async () => {
    const onClose = vi.fn();
    render(
      <TranscriptHeader
        transcription={sampleTranscription}
        onClose={onClose}
        displayDuration="42:38"
        languageLabel="ES"
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "All videos" }));
    expect(onClose).toHaveBeenCalledTimes(1);

    expect(screen.getByRole("heading", { name: sampleTranscription.filename })).toBeTruthy();

    fireEvent.keyDown(screen.getByRole("button", { name: "42:38 · ES" }), { key: "Enter" });
    expect(await screen.findByText("Processed in")).toBeTruthy();
    expect(screen.getByText("2 minutes 5 seconds")).toBeTruthy();
  });

  it("downloads original or english subtitles from the compact dropdown", async () => {
    mocks.getSubtitles.mockResolvedValue("1\n00:00:00,000 --> 00:00:02,000\nHola\n");
    const createObjectURL = vi.fn(() => "blob:sub");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { ...URL, createObjectURL, revokeObjectURL });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    render(
      <TranscriptHeader
        transcription={sampleTranscription}
        onClose={() => {}}
        displayDuration="42:38"
        languageLabel="ES"
      />,
    );

    fireEvent.keyDown(screen.getByRole("button", { name: "Download subtitles" }), { key: "Enter" });
    fireEvent.click(await screen.findByRole("menuitem", { name: /English subtitles/i }));

    await waitFor(() => {
      expect(mocks.getSubtitles).toHaveBeenCalledWith("english", "hash-1");
    });
    expect(clickSpy).toHaveBeenCalledTimes(1);
    clickSpy.mockRestore();
    vi.unstubAllGlobals();
  });

  it("surfaces an error toast when subtitle download fails", async () => {
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    mocks.getSubtitles.mockRejectedValue(new Error("network"));

    render(
      <TranscriptHeader
        transcription={sampleTranscription}
        onClose={() => {}}
        displayDuration="42:38"
        languageLabel="ES"
      />,
    );

    fireEvent.keyDown(screen.getByRole("button", { name: "Download subtitles" }), { key: "Enter" });
    fireEvent.click(await screen.findByRole("menuitem", { name: /Original subtitles/i }));

    await waitFor(() => {
      expect(mocks.toastError).toHaveBeenCalledWith("Failed to download subtitles. Please try again.");
    });
    errorSpy.mockRestore();
  });
});
