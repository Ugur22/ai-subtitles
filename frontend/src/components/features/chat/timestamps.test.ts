import { describe, expect, it } from "vitest";
import { TIMESTAMP_REGEX } from "./timestamps";

const matchAll = (text: string) =>
  [...text.matchAll(new RegExp(TIMESTAMP_REGEX.source, "g"))].map((m) => [m[1], m[2]]);

describe("TIMESTAMP_REGEX", () => {
  it("matches a single timestamp", () => {
    expect(matchAll("at [00:05:30].")).toEqual([["00:05:30", undefined]]);
  });

  it.each([
    ["hyphen", "[00:19:29 - 00:19:36]"],
    ["en dash", "[00:19:29–00:19:36]"],
    ["em dash", "[00:19:29 — 00:19:36]"],
  ])("matches a range written with a %s", (_, text) => {
    expect(matchAll(text)).toEqual([["00:19:29", "00:19:36"]]);
  });

  it("matches fractional seconds", () => {
    expect(matchAll("[00:04:56.120–00:05:08.900]")).toEqual([["00:04:56.120", "00:05:08.900"]]);
  });
});
