import { describe, expect, it } from "vitest";
import { estimateCaptionUsage, isVideoFileForCaptioning } from "./captionEstimate";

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
  it("estimates call count and USD range for short and long videos", () => {
    expect(estimateCaptionUsage(60)).toEqual({
      model: "grok-4.3",
      uploadCalls: 8,
      isUpperBound: false,
      exceedsUploadPass: false,
      costRangeLabel: "~$0.01–$0.02",
    });

    expect(estimateCaptionUsage(300)).toEqual({
      model: "grok-4.3",
      uploadCalls: 38,
      isUpperBound: false,
      exceedsUploadPass: false,
      costRangeLabel: "~$0.05–$0.08",
    });

    expect(estimateCaptionUsage(3600)).toEqual({
      model: "grok-4.3",
      uploadCalls: 120,
      isUpperBound: false,
      exceedsUploadPass: true,
      costRangeLabel: "~$0.14–$0.25",
    });
  });

  it("uses the 120-frame upload cap as an upper bound when duration is unknown", () => {
    expect(estimateCaptionUsage(null)).toEqual({
      model: "grok-4.3",
      uploadCalls: 120,
      isUpperBound: true,
      exceedsUploadPass: true,
      costRangeLabel: "~$0.14–$0.25",
    });
  });
});
