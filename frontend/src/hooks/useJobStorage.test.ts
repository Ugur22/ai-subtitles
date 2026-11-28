import { beforeEach, describe, expect, it } from "vitest";
import { JOBS_CACHE_KEY, purgeStoredShareTokens } from "./useJobStorage";

const IDS_KEY = "ai-subs-jobs";
const read = (key: string) => JSON.parse(localStorage.getItem(key) ?? "null");

// Vitest's default environment has no localStorage; a Map-backed stand-in is enough here.
const store = new Map<string, string>();
Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, String(v)),
    removeItem: (k: string) => void store.delete(k),
    clear: () => store.clear(),
  },
});

beforeEach(() => {
  store.clear();
});

describe("purgeStoredShareTokens", () => {
  it("keeps only the job ids that older versions stored with a share token", () => {
    localStorage.setItem(IDS_KEY, JSON.stringify([
      { job_id: "job-1", access_token: "tok-1" },
      { job_id: "job-2" },
      "garbage",
      { access_token: "tok-orphan" },
    ]));

    purgeStoredShareTokens();

    expect(read(IDS_KEY)).toEqual([{ job_id: "job-1" }, { job_id: "job-2" }]);
  });

  it("drops share tokens from the cached job list, keeping the list", () => {
    localStorage.setItem(JOBS_CACHE_KEY, JSON.stringify([
      { job_id: "job-1", filename: "a.mp4", status: "completed", access_token: "tok-1" },
    ]));

    purgeStoredShareTokens();

    expect(read(JOBS_CACHE_KEY)).toEqual([
      { job_id: "job-1", filename: "a.mp4", status: "completed", access_token: "" },
    ]);
  });

  it.each([IDS_KEY, JOBS_CACHE_KEY])("removes an unreadable %s instead of leaving it", (key) => {
    localStorage.setItem(key, "{not json");

    purgeStoredShareTokens();

    expect(localStorage.getItem(key)).toBeNull();
  });

  it("leaves empty storage empty", () => {
    purgeStoredShareTokens();

    expect([localStorage.getItem(IDS_KEY), localStorage.getItem(JOBS_CACHE_KEY)]).toEqual([null, null]);
  });
});
