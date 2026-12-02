import { describe, expect, it } from "vitest";
import type { APIKey } from "../../../services/keys";
import { estimateCaptionUsage, findUnusableCaptionKeys, isVideoFileForCaptioning } from "./captionEstimate";

describe("isVideoFileForCaptioning", () => {
  it("matches the worker's supported video extensions case-insensitively", () => {
    expect(isVideoFileForCaptioning(null)).toBe(true);
    expect(isVideoFileForCaptioning({ name: "movie.mp4" })).toBe(true);
    expect(isVideoFileForCaptioning({ name: "clip.MKV" })).toBe(true);
    expect(isVideoFileForCaptioning({ name: "recording.webm" })).toBe(true);
    expect(isVideoFileForCaptioning({ name: "podcast.mp3" })).toBe(false);
    expect(isVideoFileForCaptioning({ name: "voice.wav" })).toBe(false);
    expect(isVideoFileForCaptioning({ name: "legacy.avi" })).toBe(false);
  });
});

describe("estimateCaptionUsage", () => {
  it("estimates call count and USD range across xAI, OpenAI, and Anthropic without duplicate endpoints", () => {
    expect(estimateCaptionUsage(40, "xai")).toEqual({
      provider: "xai",
      model: "grok-4.3",
      uploadCalls: 5,
      isUpperBound: false,
      exceedsUploadPass: false,
      costRangeLabel: "~$0.01",
    });

    expect(estimateCaptionUsage(60)).toEqual({
      provider: "xai",
      model: "grok-4.3",
      uploadCalls: 8,
      isUpperBound: false,
      exceedsUploadPass: false,
      costRangeLabel: "~$0.01–$0.02",
    });

    expect(estimateCaptionUsage(300, "openai")).toEqual({
      provider: "openai",
      model: "gpt-4.1-mini",
      uploadCalls: 38,
      isUpperBound: false,
      exceedsUploadPass: false,
      costRangeLabel: "~$0.02–$0.03",
    });

    expect(estimateCaptionUsage(3600, "anthropic")).toEqual({
      provider: "anthropic",
      model: "claude-haiku-4-5",
      uploadCalls: 120,
      isUpperBound: false,
      exceedsUploadPass: true,
      costRangeLabel: "~$0.13–$0.25",
    });
  });

  it("uses the 120-frame upload cap as an upper bound when duration is unknown", () => {
    expect(estimateCaptionUsage(null)).toEqual({
      provider: "xai",
      model: "grok-4.3",
      uploadCalls: 120,
      isUpperBound: true,
      exceedsUploadPass: true,
      costRangeLabel: "~$0.14–$0.25",
    });
  });
});

describe("findUnusableCaptionKeys", () => {
  it("lists refused caption keys in provider order with their reason, ignoring valid, pending and chat-only keys", () => {
    const keys: Pick<APIKey, "provider" | "is_valid" | "validation_error">[] = [
      { provider: "anthropic", is_valid: false, validation_error: null },
      { provider: "xai", is_valid: false, validation_error: "Out of credits or over the billing quota." },
      { provider: "openai", is_valid: true, validation_error: null },
      { provider: "groq", is_valid: false, validation_error: "Invalid API key" },
    ];

    expect(findUnusableCaptionKeys(keys)).toEqual([
      { provider: "xai", shortLabel: "xAI", reason: "Out of credits or over the billing quota." },
      { provider: "anthropic", shortLabel: "Anthropic", reason: "The provider refused this key." },
    ]);
    expect(findUnusableCaptionKeys([{ provider: "xai", is_valid: null, validation_error: null }])).toEqual([]);
  });
});
