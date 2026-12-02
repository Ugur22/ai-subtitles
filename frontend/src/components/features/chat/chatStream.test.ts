import { describe, expect, it } from "vitest";
import { advancePhases, parseStreamSources, parseToolCalls, parseVisualRanges, takeSseDataLines } from "./chatStream";
import type { PhaseEntry } from "./types";

describe("takeSseDataLines", () => {
  it("returns data payloads and keeps an incomplete trailing line buffered", () => {
    const { payloads, rest } = takeSseDataLines('data: {"type":"token"}\n\ndata: {"type":"do');

    expect(payloads).toEqual(['{"type":"token"}']);
    expect(rest).toBe('data: {"type":"do');
  });

  it("ignores non-data lines and strips CRLF endings", () => {
    const { payloads, rest } = takeSseDataLines(': keep-alive\r\nevent: x\r\ndata:{"a":1}\r\n');

    expect(payloads).toEqual(['{"a":1}']);
    expect(rest).toBe("");
  });

  it("reassembles a payload split across two reads", () => {
    const first = takeSseDataLines('data: {"type":"to');
    const second = takeSseDataLines(first.rest + 'ken"}\n');

    expect(first.payloads).toEqual([]);
    expect(second.payloads).toEqual(['{"type":"token"}']);
  });
});

describe("parseStreamSources", () => {
  const source = { start_time: "00:00:01", end_time: "00:00:02", start: 1, end: 2, speaker: "A" };

  it("drops null fields the backend sends for absent values", () => {
    const [parsed] = parseStreamSources([{ ...source, screenshot_url: null, confidence: null }]);

    expect(parsed).toEqual(source);
    expect("screenshot_url" in parsed).toBe(false);
  });

  it("rejects a source missing required fields", () => {
    expect(() => parseStreamSources([{ start_time: "00:00:01" }])).toThrow("Invalid chat source.");
  });
});

describe("advancePhases", () => {
  const searching: PhaseEntry = { id: "searching", label: "Searching", status: "active", startedAt: 1 };

  it("marks earlier phases done and appends the new active phase", () => {
    expect(advancePhases([searching], "generating", "Writing", 5)).toEqual([
      { ...searching, status: "done" },
      { id: "generating", label: "Writing", status: "active", startedAt: 5 },
    ]);
  });

  it("ignores a repeated heartbeat for the current phase", () => {
    const phases = [searching];

    expect(advancePhases(phases, "searching", "Searching", 9)).toBe(phases);
  });
});

describe("advancePhases label updates", () => {
  const planning: PhaseEntry = { id: "planning", label: "Planning lookups", status: "active", startedAt: 1 };

  it("updates the label of the current phase without restarting it", () => {
    expect(advancePhases([planning], "planning", "Reading transcript 00:01:00-00:02:00", 9)).toEqual([
      { ...planning, label: "Reading transcript 00:01:00-00:02:00" },
    ]);
  });
});

describe("parseToolCalls", () => {
  it("keeps well-formed calls only, at most eight", () => {
    const raw = [
      { name: "read_transcript", label: "Reading transcript", extra: 1 },
      { name: 3, label: "bad" },
      null,
      "x",
      ...Array.from({ length: 10 }, (_, i) => ({ name: "list_scenes", label: `Scenes ${i}` })),
    ];
    const calls = parseToolCalls(raw);
    expect(calls[0]).toEqual({ name: "read_transcript", label: "Reading transcript" });
    expect(calls).toHaveLength(8);
  });

  it("ignores anything that is not a list", () => {
    expect(parseToolCalls(undefined)).toEqual([]);
    expect(parseToolCalls({ name: "x", label: "y" })).toEqual([]);
  });
});

describe("parseVisualRanges", () => {
  it("keeps well-formed [start, end] pairs within the backend's limits", () => {
    const raw = [[150, 168.5], [10, 5], [-1, 3], [0, 601], ["1", 2], [1, 2, 3], null, [0, Number.NaN], [600, 1200]];

    expect(parseVisualRanges(raw)).toEqual([[150, 168.5], [600, 1200]]);
  });

  it("keeps the newest four and tolerates a missing field", () => {
    const raw = [[0, 1], [2, 3], [4, 5], [6, 7], [8, 9]];

    expect(parseVisualRanges(raw)).toEqual([[2, 3], [4, 5], [6, 7], [8, 9]]);
    expect(parseVisualRanges(undefined)).toEqual([]);
    expect(parseVisualRanges({ start: 1, end: 2 })).toEqual([]);
  });
});
