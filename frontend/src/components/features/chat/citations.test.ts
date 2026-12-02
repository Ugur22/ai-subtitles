import { describe, expect, it } from "vitest";
import {
  WORKSPACE_CITATION_REGEX,
  coverageNote,
  decideCitationJump,
  mergeJumpParams,
  resolveCitationSource,
  rewriteCitationsForHistory,
  timestampToSeconds,
} from "./citations";
import { groupSourcesByVideo } from "./WorkspaceSources";
import { isChatSource, type Source } from "./types";

const source = (label: string, extra: Partial<Source> = {}): Source => ({
  start_time: "00:00:10",
  end_time: "00:00:20",
  start: 10,
  end: 20,
  speaker: "A",
  type: "text",
  video_hash: `hash-${label}`,
  job_id: `job-${label}`,
  filename: `${label}.mp4`,
  video_label: label,
  ...extra,
});

describe("workspace citations", () => {
  it("matches labelled single, range, dash variants and milliseconds", () => {
    const text = "[V2 00:12:30] [V1 00:01:00 - 00:01:05] [V3 0:00:05.250 – 0:00:09] [V4 00:00:01 — 00:00:02]";
    const matches = [...text.matchAll(new RegExp(WORKSPACE_CITATION_REGEX.source, "g"))];
    expect(matches.map((m) => m[1])).toEqual(["V2", "V1", "V3", "V4"]);
    expect(matches[1][3]).toBe("00:01:05");
  });

  it("does not match a bare timestamp", () => {
    expect("[00:12:30]".match(new RegExp(WORKSPACE_CITATION_REGEX.source, "g"))).toBeNull();
  });

  it("converts timestamps to seconds", () => {
    expect(timestampToSeconds("00:12:30")).toBe(750);
    expect(timestampToSeconds("1:00:05.5")).toBe(3605.5);
  });

  it("resolves a label only against the given sources", () => {
    const a = [source("V1"), source("V2", { filename: "a.mp4" })];
    const b = [source("V2", { filename: "b.mp4" })];
    expect(resolveCitationSource("V2", a)?.filename).toBe("a.mp4");
    expect(resolveCitationSource("V2", b)?.filename).toBe("b.mp4");
    expect(resolveCitationSource("V9", a)).toBeUndefined();
    expect(resolveCitationSource("V1", undefined)).toBeUndefined();
  });

  it("rewrites labels to filenames for history and leaves unresolved ones alone", () => {
    const sources = [source("V1", { filename: "intro.mp4" }), source("V2", { filename: "demo.mp4" })];
    const out = rewriteCitationsForHistory("See [V2 00:12:30] and [V1 00:00:05 - 00:00:09], not [V7 00:00:01] or [00:00:02].", sources);
    expect(out).toBe("See [demo.mp4 00:12:30] and [intro.mp4 00:00:05 - 00:00:09], not [V7 00:00:01] or [00:00:02].");
  });

  it("seeks locally for the open video and navigates for another one", () => {
    const s = source("V1");
    expect(decideCitationJump(s, 42, "hash-V1")).toEqual({ kind: "seek", seconds: 42 });
    expect(decideCitationJump(s, 42, "other")).toEqual({ kind: "navigate", jobId: "job-V1", seconds: 42 });
    expect(decideCitationJump({ ...s, job_id: undefined }, 42, "other")).toEqual({ kind: "none" });
  });

  it("merges job and t into the current params without dropping others", () => {
    const next = mergeJumpParams(new URLSearchParams("job=old&view=wide&t=1"), "job-9", 75.9);
    expect(next.get("job")).toBe("job-9");
    expect(next.get("t")).toBe("75");
    expect(next.get("view")).toBe("wide");
  });

  it("explains partial coverage only", () => {
    expect(coverageNote({ completed_videos: 5, indexed_videos: 3 })).toContain("Searched 3 of 5 videos.");
    expect(coverageNote({ completed_videos: 5, indexed_videos: 5 })).toBeNull();
    expect(coverageNote(undefined)).toBeNull();
  });

  it("groups sources by video in order of first appearance", () => {
    const groups = groupSourcesByVideo([source("V2"), source("V1"), source("V2")]);
    expect(groups.map((g) => [g.label, g.sources.length])).toEqual([["V2", 2], ["V1", 1]]);
  });
});

describe("isChatSource with workspace fields", () => {
  const base = { start_time: "00:00:01", end_time: "00:00:02", start: 1, end: 2, speaker: "A" };

  it("accepts the new optional string fields", () => {
    expect(isChatSource({ ...base, video_hash: "h", job_id: "j", filename: "f.mp4", video_label: "V1" })).toBe(true);
    expect(isChatSource(base)).toBe(true);
  });

  it("rejects wrong types for them", () => {
    for (const field of ["video_hash", "job_id", "filename", "video_label"]) {
      expect(isChatSource({ ...base, [field]: 5 })).toBe(false);
    }
  });
});
