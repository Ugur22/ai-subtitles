// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import toast from "react-hot-toast";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { JobTracker } from "../../../hooks/useJobTracker";
import type { Job } from "../../../types/job";
import { JobPanel } from "./JobPanel";

vi.mock("react-hot-toast", () => ({ default: { success: vi.fn(), error: vi.fn() } }));
vi.mock("../../../services/api", () => ({ cancelJob: vi.fn(), retryJob: vi.fn() }));
// The panel shows the page's list; a tracker of its own would drift from it.
vi.mock("../../../hooks/useJobTracker", () => ({
  useJobTracker: () => {
    throw new Error("JobPanel must use the tracker it is given");
  },
}));

const job = {
  job_id: "job-1",
  access_token: "token-1",
  filename: "talk.mp4",
  status: "completed",
  created_at: "2026-11-01T10:00:00Z",
} as Job;

function makeTracker(deleteJob: JobTracker["deleteJob"]): JobTracker {
  return {
    jobs: [job],
    deleteJob,
    isLoading: false,
    isFresh: true,
    isOffline: false,
    page: 1,
    totalPages: 1,
    total: 1,
    setPage: vi.fn(),
    refetch: vi.fn(),
  };
}

function renderPanel(tracker: JobTracker) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <JobPanel isOpen onClose={vi.fn()} tracker={tracker} />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.restoreAllMocks();
});

describe("JobPanel", () => {
  it("shows the jobs of the tracker it is given", () => {
    renderPanel(makeTracker(vi.fn()));

    expect(screen.getByText("talk.mp4")).toBeTruthy();
  });

  it("returns keyboard focus to the library trigger when the panel closes", () => {
    const tracker = makeTracker(vi.fn());
    const client = new QueryClient();
    const view = (isOpen: boolean) => (
      <QueryClientProvider client={client}>
        <button>Open library</button>
        <JobPanel isOpen={isOpen} onClose={vi.fn()} tracker={tracker} />
      </QueryClientProvider>
    );
    const { rerender } = render(view(false));
    const trigger = screen.getByRole("button", { name: "Open library" });
    trigger.focus();
    rerender(view(true));
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Close panel" }));
    rerender(view(false));
    expect(document.activeElement).toBe(trigger);
  });

  it("confirms a delete at once, without waiting for the server", () => {
    // The request can take a minute for a long video; it never settles here.
    const deleteJob = vi.fn(() => new Promise<void>(() => {}));
    renderPanel(makeTracker(deleteJob));

    fireEvent.click(screen.getByRole("button", { name: "Delete transcript" }));

    expect(deleteJob).toHaveBeenCalledWith(job);
    expect(toast.success).toHaveBeenCalledWith("Deleted talk.mp4");
    expect(toast.error).not.toHaveBeenCalled();
  });

  it("tells the user when the delete fails", async () => {
    let fail!: (error: Error) => void;
    const deleteJob = vi.fn(() => new Promise<void>((_resolve, reject) => { fail = reject; }));
    vi.spyOn(console, "error").mockImplementation(() => {});
    renderPanel(makeTracker(deleteJob));

    fireEvent.click(screen.getByRole("button", { name: "Delete transcript" }));
    await act(async () => fail(new Error("network")));

    expect(toast.error).toHaveBeenCalledWith("Couldn't delete talk.mp4. It's back in your library.");
  });
});
