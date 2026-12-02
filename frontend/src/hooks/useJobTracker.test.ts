// @vitest-environment jsdom
import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { supabase } from "../lib/supabase";
import { deleteJobPermanent, getJobs } from "../services/api";
import type { Job } from "../types/job";
import { pollDelay, useJobTracker } from "./useJobTracker";

vi.mock("../services/api", () => ({ deleteJobPermanent: vi.fn(), getJobs: vi.fn() }));
vi.mock("../lib/supabase", () => ({ supabase: { channel: vi.fn() } }));

const channel = {
  on: vi.fn(() => channel),
  subscribe: vi.fn(() => channel),
  unsubscribe: vi.fn(),
};

const kept = { job_id: "job-kept", filename: "kept.mp4", status: "completed" } as Job;
const doomed = { job_id: "job-doomed", filename: "doomed.mp4", status: "completed" } as Job;

function deferred() {
  let resolve!: () => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<void>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

async function renderTracker() {
  const hook = renderHook(() => useJobTracker());
  await waitFor(() => expect(hook.result.current.isFresh).toBe(true));
  expect(hook.result.current.jobs.map((j) => j.job_id)).toEqual(["job-kept", "job-doomed"]);
  return hook;
}

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("ai-subs-jobs", JSON.stringify([{ job_id: "job-doomed" }]));
  vi.mocked(getJobs).mockResolvedValue({ jobs: [kept, doomed], total: 2 } as Awaited<ReturnType<typeof getJobs>>);
});

afterEach(() => {
  vi.clearAllMocks();
  vi.restoreAllMocks();
});

describe("useJobTracker.deleteJob", () => {
  it("hides the job before the server answers", async () => {
    const request = deferred();
    vi.mocked(deleteJobPermanent).mockReturnValue(request.promise);
    const { result } = await renderTracker();

    let deletion!: Promise<void>;
    act(() => {
      deletion = result.current.deleteJob(result.current.jobs[1]);
    });

    expect(result.current.jobs.map((j) => j.job_id)).toEqual(["job-kept"]);
    expect(deleteJobPermanent).toHaveBeenCalledWith("job-doomed", "");

    vi.mocked(getJobs).mockResolvedValue({ jobs: [kept], total: 1 } as Awaited<ReturnType<typeof getJobs>>);
    await act(async () => {
      request.resolve();
      await deletion;
    });

    expect(result.current.jobs.map((j) => j.job_id)).toEqual(["job-kept"]);
    expect(JSON.parse(localStorage.getItem("ai-subs-jobs") ?? "[]")).toEqual([]);
  });

  it("drops the job from the cached list at once, so a reload mid-delete doesn't show it", async () => {
    vi.mocked(deleteJobPermanent).mockReturnValue(deferred().promise);
    const { result, unmount } = await renderTracker();
    const cachedIds = () =>
      (JSON.parse(localStorage.getItem("ai-subs-jobs-cache") ?? "[]") as Job[]).map((j) => j.job_id);
    expect(cachedIds()).toEqual(["job-kept", "job-doomed"]);

    act(() => {
      void result.current.deleteJob(result.current.jobs[1]);
    });
    expect(cachedIds()).toEqual(["job-kept"]);

    // A reload while the DELETE is still running draws the cached list first.
    unmount();
    vi.mocked(getJobs).mockReturnValue(new Promise(() => {}));
    const reloaded = renderHook(() => useJobTracker());
    expect(reloaded.result.current.jobs.map((j) => j.job_id)).toEqual(["job-kept"]);
  });

  it("brings the job back and rejects when the delete fails", async () => {
    const request = deferred();
    vi.mocked(deleteJobPermanent).mockReturnValue(request.promise);
    const { result } = await renderTracker();

    let deletion!: Promise<void>;
    act(() => {
      deletion = result.current.deleteJob(result.current.jobs[1]);
    });
    expect(result.current.jobs.map((j) => j.job_id)).toEqual(["job-kept"]);

    const failure = new Error("network");
    await act(async () => {
      request.reject(failure);
      await expect(deletion).rejects.toBe(failure);
    });

    expect(result.current.jobs.map((j) => j.job_id)).toEqual(["job-kept", "job-doomed"]);
    expect(JSON.parse(localStorage.getItem("ai-subs-jobs") ?? "[]")).toEqual([{ job_id: "job-doomed" }]);
  });

  it("puts the job back in the cached list when the delete fails, so a reload still shows it", async () => {
    const request = deferred();
    vi.mocked(deleteJobPermanent).mockReturnValue(request.promise);
    const { result, unmount } = await renderTracker();

    let deletion!: Promise<void>;
    act(() => {
      deletion = result.current.deleteJob(result.current.jobs[1]);
    });
    // The refetch after the failure hasn't landed when the page reloads.
    vi.mocked(getJobs).mockReturnValue(new Promise(() => {}));
    await act(async () => {
      request.reject(new Error("network"));
      await deletion.catch(() => {});
    });
    expect(getJobs).toHaveBeenCalledTimes(2);

    unmount();
    const reloaded = renderHook(() => useJobTracker());
    expect(reloaded.result.current.jobs.map((j) => j.job_id)).toEqual(["job-kept", "job-doomed"]);
  });
});

describe("useJobTracker cache", () => {
  it("never keeps a share token, in memory or in the cached job list", async () => {
    // A token an older version stored, merged into the fetched job.
    localStorage.setItem("ai-subs-jobs", JSON.stringify([{ job_id: "job-kept", access_token: "tok-legacy" }]));
    vi.mocked(getJobs).mockResolvedValue({ jobs: [kept], total: 1 } as Awaited<ReturnType<typeof getJobs>>);
    const { result } = renderHook(() => useJobTracker());
    await waitFor(() => expect(result.current.isFresh).toBe(true));

    const cached = localStorage.getItem("ai-subs-jobs-cache") ?? "";
    expect(cached).toContain("job-kept");
    expect(cached).not.toContain("tok-");
    expect(result.current.jobs[0].access_token).toBe("");
  });

  it("preserves lightweight summary metadata in localStorage cache while stripping result_json", async () => {
    const detailed = {
      ...kept,
      result_json: {
        filename: "kept.mp4",
        video_hash: "h1",
        transcription: {
          text: "Hi",
          language: "es",
          duration: "14:22",
          segments: [
            { id: "s1", start: 0, end: 4, start_time: "00:00:00", end_time: "00:00:04", text: "Hola", speaker: "Lucía" },
            { id: "s2", start: 4, end: 8, start_time: "00:00:04", end_time: "00:00:08", text: "Hola", speaker: "Marta" },
          ],
        },
      },
    } as Job;
    vi.mocked(getJobs).mockResolvedValue({ jobs: [detailed], total: 1 } as Awaited<ReturnType<typeof getJobs>>);
    const { result } = renderHook(() => useJobTracker());
    await waitFor(() => expect(result.current.isFresh).toBe(true));

    const cachedRows = JSON.parse(localStorage.getItem("ai-subs-jobs-cache") ?? "[]") as Job[];
    expect(cachedRows[0].result_json).toBeNull();
    expect(cachedRows[0].summary_duration).toBe("14:22");
    expect(cachedRows[0].summary_language).toBe("es");
    expect(cachedRows[0].summary_speaker_count).toBe(2);
  });
});

describe("useJobTracker polling", () => {
  const running = { job_id: "job-run", filename: "run.mp4", status: "processing" } as Job;
  const done = { ...running, status: "completed" } as Job;
  const page = (jobs: Job[]) => ({ jobs, total: jobs.length }) as Awaited<ReturnType<typeof getJobs>>;

  async function flush(ms = 0) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  }

  beforeEach(() => {
    vi.useFakeTimers();
    vi.mocked(supabase.channel).mockReturnValue(channel as unknown as ReturnType<typeof supabase.channel>);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("polls every 30 s while a job is active and stops once it finishes", async () => {
    vi.mocked(getJobs).mockResolvedValue(page([running]));
    renderHook(() => useJobTracker());
    await flush();
    expect(getJobs).toHaveBeenCalledTimes(1);

    await flush(29_999);
    expect(getJobs).toHaveBeenCalledTimes(1);
    await flush(1);
    expect(getJobs).toHaveBeenCalledTimes(2);

    vi.mocked(getJobs).mockResolvedValue(page([done]));
    await flush(30_000);
    expect(getJobs).toHaveBeenCalledTimes(3);

    await flush(10 * 60_000);
    expect(getJobs).toHaveBeenCalledTimes(3);
  });

  it("never polls when no job is active", async () => {
    vi.mocked(getJobs).mockResolvedValue(page([done]));
    renderHook(() => useJobTracker());
    await flush();

    await flush(10 * 60_000);
    expect(getJobs).toHaveBeenCalledTimes(1);
    expect(supabase.channel).not.toHaveBeenCalled();
  });

  it("stops polling and unsubscribes on unmount", async () => {
    vi.mocked(getJobs).mockResolvedValue(page([running]));
    const { unmount } = renderHook(() => useJobTracker());
    await flush();
    expect(supabase.channel).toHaveBeenCalled();

    unmount();
    await flush(10 * 60_000);

    expect(getJobs).toHaveBeenCalledTimes(1);
    expect(channel.unsubscribe).toHaveBeenCalled();
  });
});

describe("useJobTracker polling backoff", () => {
  const running = { job_id: "job-run", filename: "run.mp4", status: "processing" } as Job;
  const page = (jobs: Job[]) => ({ jobs, total: jobs.length }) as Awaited<ReturnType<typeof getJobs>>;

  async function flush(ms = 0) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  }

  beforeEach(() => {
    vi.useFakeTimers();
    vi.mocked(supabase.channel).mockReturnValue(channel as unknown as ReturnType<typeof supabase.channel>);
    vi.spyOn(console, "error").mockImplementation(() => {});
    vi.spyOn(console, "debug").mockImplementation(() => {});
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("doubles the delay after each failed poll, up to 5 minutes", () => {
    expect([0, 1, 2, 3, 4, 5, 10].map(pollDelay)).toEqual([
      30_000, 60_000, 120_000, 240_000, 300_000, 300_000, 300_000,
    ]);
  });

  it("backs off while the server is unreachable and returns to 30 s once it answers", async () => {
    // The cached list keeps a running job on screen while offline.
    localStorage.setItem("ai-subs-jobs-cache", JSON.stringify([running]));
    vi.mocked(getJobs).mockRejectedValue(new Error("offline"));
    const { result } = renderHook(() => useJobTracker());
    await flush();
    expect(getJobs).toHaveBeenCalledTimes(1);
    expect(result.current.isOffline).toBe(true);

    // After 1 failure: 60 s, after 2: 120 s.
    await flush(59_999);
    expect(getJobs).toHaveBeenCalledTimes(1);
    await flush(1);
    expect(getJobs).toHaveBeenCalledTimes(2);
    await flush(119_999);
    expect(getJobs).toHaveBeenCalledTimes(2);
    await flush(1);
    expect(getJobs).toHaveBeenCalledTimes(3);

    // After 3 failures the next try is 240 s away; it succeeds.
    vi.mocked(getJobs).mockResolvedValue(page([running]));
    await flush(240_000);
    expect(getJobs).toHaveBeenCalledTimes(4);
    expect(result.current.isOffline).toBe(false);

    await flush(29_999);
    expect(getJobs).toHaveBeenCalledTimes(4);
    await flush(1);
    expect(getJobs).toHaveBeenCalledTimes(5);
  });

  it("keeps retrying with backoff when a failure leaves the job list unchanged", async () => {
    vi.mocked(getJobs).mockResolvedValue(page([running]));
    renderHook(() => useJobTracker());
    await flush();
    // No cached list to fall back to: a failure changes nothing but the failure count.
    localStorage.removeItem("ai-subs-jobs-cache");
    vi.mocked(getJobs).mockRejectedValue(new Error("offline"));

    await flush(30_000);
    expect(getJobs).toHaveBeenCalledTimes(2);
    await flush(59_999);
    expect(getJobs).toHaveBeenCalledTimes(2);
    await flush(1);
    expect(getJobs).toHaveBeenCalledTimes(3);
  });

  it("never polls more than once per 5 minutes during a long outage", async () => {
    localStorage.setItem("ai-subs-jobs-cache", JSON.stringify([running]));
    vi.mocked(getJobs).mockRejectedValue(new Error("offline"));
    renderHook(() => useJobTracker());
    await flush();

    // In steps, so React re-arms the timer between polls as it would in a browser.
    for (let elapsed = 0; elapsed < 60 * 60_000; elapsed += 10_000) await flush(10_000);

    // 30 s·2^n: 60 + 120 + 240 s, then every 300 s for the rest of the hour.
    expect(getJobs).toHaveBeenCalledTimes(1 + 3 + Math.floor((3_600_000 - 420_000) / 300_000));
  });
});

describe("useJobTracker stored-id cleanup", () => {
  const stored = () => JSON.parse(localStorage.getItem("ai-subs-jobs") ?? "[]");

  beforeEach(() => {
    localStorage.setItem("ai-subs-jobs", JSON.stringify([{ job_id: "job-kept" }, { job_id: "job-gone" }]));
  });

  it("drops ids of jobs the server no longer lists when the whole list fits on one page", async () => {
    vi.mocked(getJobs).mockResolvedValue({ jobs: [kept], total: 1 } as Awaited<ReturnType<typeof getJobs>>);
    const { result } = renderHook(() => useJobTracker());
    await waitFor(() => expect(result.current.isFresh).toBe(true));

    expect(stored()).toEqual([{ job_id: "job-kept" }]);
  });

  it("keeps every id while other pages may hold the missing jobs", async () => {
    vi.mocked(getJobs).mockResolvedValue({ jobs: [kept], total: 11 } as Awaited<ReturnType<typeof getJobs>>);
    const { result } = renderHook(() => useJobTracker());
    await waitFor(() => expect(result.current.isFresh).toBe(true));

    expect(stored()).toHaveLength(2);
  });

  it("keeps every id when the job list can't be fetched", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    vi.mocked(getJobs).mockRejectedValue(new Error("offline"));
    const { result } = renderHook(() => useJobTracker());
    await waitFor(() => expect(result.current.isOffline).toBe(true));

    expect(stored()).toHaveLength(2);
  });
});
