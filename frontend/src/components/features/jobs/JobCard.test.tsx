// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cancelJob, retryJob } from "../../../services/api";
import type { Job, JobStatus } from "../../../types/job";
import { getApiUrl } from "../../../config";
import { JobCard } from "./JobCard";

vi.mock("../../../services/api", () => ({
  cancelJob: vi.fn(),
  retryJob: vi.fn(),
}));

function makeJob(status: JobStatus, extra: Partial<Job> = {}): Job {
  return {
    job_id: "job-1",
    access_token: "token-1",
    filename: "talk.mp4",
    status,
    progress: 40,
    created_at: "2026-11-01T10:00:00Z",
    ...extra,
  } as Job;
}

function renderCard(job: Job, props: Partial<Parameters<typeof JobCard>[0]> = {}) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <JobCard job={job} {...props} />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

describe("JobCard retry", () => {
  it("retries through the shared API client with the job's token, never a bare fetch", async () => {
    // The auth cookie belongs to the API host; a same-origin fetch to /api lacks it.
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    vi.mocked(retryJob).mockResolvedValue(makeJob("pending"));
    renderCard(makeJob("failed"));

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => expect(retryJob).toHaveBeenCalledWith("job-1", "token-1"));
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});

describe("JobCard failure messages", () => {
  it.each([
    ["worker_timeout", "Processing ran out of time"],
    ["connection_lost", "Lost the connection while saving your results"],
    ["max_continuations_reached", "needed more processing runs than allowed"],
  ])("explains %s instead of showing the raw backend message", (code, text) => {
    renderCard(makeJob("failed", { error_code: code, error_message: "RAW BACKEND ERROR" }));

    expect(screen.getByText(new RegExp(text))).toBeTruthy();
    expect(screen.queryByText("RAW BACKEND ERROR")).toBeNull();
  });

  it("shows the backend message for a failure without a known code", () => {
    renderCard(makeJob("failed", { error_code: "something_else", error_message: "RAW BACKEND ERROR" }));

    expect(screen.getByText("RAW BACKEND ERROR")).toBeTruthy();
  });
});

describe("JobCard cancel", () => {
  it("asks before stopping a running job, and only cancels after Stop", async () => {
    vi.mocked(cancelJob).mockResolvedValue(makeJob("cancelled"));
    const onCancel = vi.fn();
    renderCard(makeJob("processing"), { onCancel });

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByText("Stop this job?")).toBeTruthy();
    expect(cancelJob).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Keep running" }));
    expect(screen.queryByText("Stop this job?")).toBeNull();
    expect(cancelJob).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));

    await waitFor(() => expect(cancelJob).toHaveBeenCalledWith("job-1", "token-1"));
    await waitFor(() => expect(onCancel).toHaveBeenCalledWith("job-1"));
  });

  it("cancels a queued job without asking", async () => {
    vi.mocked(cancelJob).mockResolvedValue(makeJob("cancelled"));
    renderCard(makeJob("pending"));

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(screen.queryByText("Stop this job?")).toBeNull();
    await waitFor(() => expect(cancelJob).toHaveBeenCalledWith("job-1", "token-1"));
  });

  it.each<JobStatus>(["finalizing", "completed", "failed", "cancelled"])(
    "offers no cancel for a %s job",
    (status) => {
      renderCard(makeJob(status));

      expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull();
    },
  );
});

describe("JobCard delete", () => {
  it.each<JobStatus>(["completed", "failed"])("hands a %s job to onDelete on click", (status) => {
    const job = makeJob(status);
    const onDelete = vi.fn();
    renderCard(job, { onDelete });

    const name = status === "completed" ? "Delete transcript" : "Delete";
    fireEvent.click(screen.getByRole("button", { name }));

    expect(onDelete).toHaveBeenCalledWith(job);
  });
});

describe("JobCard downloads", () => {
  beforeEach(() => {
    // The Headless UI menu measures its anchor; jsdom has no ResizeObserver.
    vi.stubGlobal("ResizeObserver", class {
      observe() {}
      unobserve() {}
      disconnect() {}
    });
  });

  it.each(["", "token-1"])(
    "links the owner's result files on the API host, never with the share token (stored token: %j)",
    async (token) => {
      renderCard(makeJob("completed", { access_token: token }));

      const button = screen.getByRole("button", { name: "Download transcript" });
      button.focus();
      fireEvent.keyDown(button, { key: "Enter" });

      const links = await screen.findAllByRole("menuitem");
      expect(links.map((link) => link.getAttribute("href"))).toEqual(
        ["srt", "vtt", "json"].map((fmt) => getApiUrl(`/api/jobs/job-1/result/${fmt}`)),
      );
      expect(links.every((link) => !link.getAttribute("href")?.includes("token"))).toBe(true);
    },
  );
});
