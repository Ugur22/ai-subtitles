// @vitest-environment jsdom
import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { deleteJobPermanent, getJobs } from "../services/api";
import type { Job } from "../types/job";
import { useJobTracker } from "./useJobTracker";

vi.mock("../services/api", () => ({ deleteJobPermanent: vi.fn(), getJobs: vi.fn() }));
vi.mock("../lib/supabase", () => ({ supabase: { channel: vi.fn() } }));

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
  localStorage.setItem("ai-subs-jobs", JSON.stringify([{ job_id: "job-doomed", access_token: "token-doomed" }]));
  vi.mocked(getJobs).mockResolvedValue({ jobs: [kept, doomed], total: 2 } as Awaited<ReturnType<typeof getJobs>>);
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("useJobTracker.deleteJob", () => {
  it("hides the job before the server answers, using the stored token", async () => {
    const request = deferred();
    vi.mocked(deleteJobPermanent).mockReturnValue(request.promise);
    const { result } = await renderTracker();

    let deletion!: Promise<void>;
    act(() => {
      deletion = result.current.deleteJob(result.current.jobs[1]);
    });

    expect(result.current.jobs.map((j) => j.job_id)).toEqual(["job-kept"]);
    expect(deleteJobPermanent).toHaveBeenCalledWith("job-doomed", "token-doomed");

    vi.mocked(getJobs).mockResolvedValue({ jobs: [kept], total: 1 } as Awaited<ReturnType<typeof getJobs>>);
    await act(async () => {
      request.resolve();
      await deletion;
    });

    expect(result.current.jobs.map((j) => j.job_id)).toEqual(["job-kept"]);
    expect(JSON.parse(localStorage.getItem("ai-subs-jobs") ?? "[]")).toEqual([]);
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
    expect(JSON.parse(localStorage.getItem("ai-subs-jobs") ?? "[]")).toEqual([
      { job_id: "job-doomed", access_token: "token-doomed" },
    ]);
  });
});
