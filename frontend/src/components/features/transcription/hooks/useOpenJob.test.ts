// @vitest-environment jsdom
import { act, renderHook, waitFor } from "@testing-library/react";
import { createElement, type ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { getJob, getJobVideoUrl, type TranscriptionResponse } from "../../../../services/api";
import type { Job } from "../../../../types/job";
import { parseSeekParam, useOpenJob } from "./useOpenJob";

vi.mock("../../../../services/api", () => ({
  getJob: vi.fn(),
  getJobVideoUrl: vi.fn(),
}));
vi.mock("react-hot-toast", () => ({ default: { error: vi.fn() } }));

const result = { video_hash: "hash-1" } as unknown as TranscriptionResponse;
const job = {
  job_id: "job-1",
  access_token: "token-1",
  result_json: result,
  video_url: "https://storage.example/video.mp4",
} as unknown as Job;

function renderOpenJob(initialEntry: string, jobs: Job[], extra: Record<string, unknown> = {}) {
  const options = {
    jobs,
    isFresh: false,
    transcription: null as TranscriptionResponse | null,
    setTranscription: vi.fn(),
    setShowTranslation: vi.fn(),
    setVideoUrl: vi.fn(),
    setShowJobPanel: vi.fn(),
    closeTranscription: vi.fn(),
    ...extra,
  };
  const wrapper = ({ children }: { children: ReactNode }) =>
    createElement(MemoryRouter, { initialEntries: [initialEntry] }, children);
  const hook = renderHook((props: typeof options) => ({ ...useOpenJob(props), location: useLocation() }), {
    initialProps: options,
    wrapper,
  });
  return { ...hook, options };
}

afterEach(() => {
  vi.clearAllMocks();
});

describe("useOpenJob", () => {
  it("opens a deep-linked job once, even when the job list refreshes", async () => {
    const { options, rerender, result: hook } = renderOpenJob("/?job=job-1", [job]);

    await waitFor(() => expect(options.setTranscription).toHaveBeenCalledWith(result));
    expect(options.setVideoUrl).toHaveBeenCalledWith(job.video_url);
    expect(hook.current.currentJobId).toBe("job-1");
    expect(hook.current.currentAccessToken).toBe("token-1");

    // A job-list refetch hands over a new array while transcription is still null.
    rerender({ ...options, jobs: [{ ...job }] });
    rerender({ ...options, jobs: [{ ...job }], isFresh: true });

    expect(options.setTranscription).toHaveBeenCalledTimes(1);
    expect(options.closeTranscription).not.toHaveBeenCalled();
  });

  it("refreshes an expired video URL only once per opened video", async () => {
    vi.mocked(getJobVideoUrl).mockResolvedValue({ download_url: "https://storage.example/fresh.mp4" } as Awaited<
      ReturnType<typeof getJobVideoUrl>
    >);
    const { options, result: hook } = renderOpenJob("/", []);

    await act(() => hook.current.handleViewTranscript(job));
    expect(getJobVideoUrl).not.toHaveBeenCalled();

    await act(() => hook.current.handleVideoError());
    expect(options.setVideoUrl).toHaveBeenLastCalledWith("https://storage.example/fresh.mp4");
    await act(() => hook.current.handleVideoError());

    expect(getJobVideoUrl).toHaveBeenCalledTimes(1);
    expect(getJobVideoUrl).toHaveBeenCalledWith("job-1", "token-1");
    expect(options.setVideoUrl).toHaveBeenLastCalledWith(null);
    expect(hook.current.videoUnavailable).toBe(true);
    expect(getJob).not.toHaveBeenCalled();
  });

  it("does nothing on a video error before any job is opened", async () => {
    const { result: hook } = renderOpenJob("/", []);
    await act(() => hook.current.handleVideoError());
    expect(getJobVideoUrl).not.toHaveBeenCalled();
  });

  it("closes the transcription when the job param is removed", async () => {
    const { options, result: hook } = renderOpenJob("/?job=job-1", [job]);
    await waitFor(() => expect(options.setTranscription).toHaveBeenCalled());

    act(() => hook.current.closeJob());

    await waitFor(() => expect(options.closeTranscription).toHaveBeenCalledTimes(1));
  });

  describe("switching jobs from the URL", () => {
    const jobY = {
      job_id: "job-2",
      access_token: "token-2",
      result_json: { video_hash: "hash-2" },
      video_url: "https://storage.example/video2.mp4",
    } as unknown as Job;

    it("opens job Y when ?job= changes while job X is open", async () => {
      const { options, rerender, result: hook } = renderOpenJob("/?job=job-1", [job, jobY]);
      await waitFor(() => expect(hook.current.currentJobId).toBe("job-1"));

      act(() => hook.current.navigateToJob("job-2", 61.7));
      rerender({ ...options, transcription: result });

      await waitFor(() => expect(hook.current.currentJobId).toBe("job-2"));
      expect(options.setTranscription).toHaveBeenLastCalledWith(jobY.result_json);
      expect(options.setVideoUrl).toHaveBeenLastCalledWith(jobY.video_url);
      expect(hook.current.location.search).toBe("?job=job-2");
    });

    it.each(["resolve", "reject"])("ignores an earlier video's late URL %s", async (outcome) => {
      let finish!: () => void;
      vi.mocked(getJobVideoUrl).mockImplementationOnce(() => new Promise((resolve, reject) => {
        finish = () => outcome === "resolve"
          ? resolve({ download_url: "stale.mp4", expires_in: 3600 })
          : reject(new Error("disconnected"));
      }));
      const { options, result: hook } = renderOpenJob("/?job=job-1", [job]);
      await waitFor(() => expect(hook.current.currentJobId).toBe(job.job_id));

      act(() => { void hook.current.handleViewTranscript({ ...jobY, video_url: null }); });
      expect(options.setVideoUrl).toHaveBeenLastCalledWith(null);
      await act(() => hook.current.handleViewTranscript(job));
      await act(async () => finish());

      expect(options.setVideoUrl).toHaveBeenLastCalledWith(job.video_url);
      expect(hook.current.videoUnavailable).toBe(false);
    });

    it.each([true, false])("uses the last citation while a job loads (listed=%s)", async (listed) => {
      let finish!: (value: Job) => void;
      vi.mocked(getJob).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
      const seek = vi.fn();
      const video = document.body.appendChild(document.createElement("video"));
      const jobs = listed ? [job, { ...jobY, result_json: null }] : [job];
      const { result: hook } = renderOpenJob("/?job=job-1", jobs, { isFresh: true, videoElement: video, seek });
      act(() => hook.current.navigateToJob(jobY.job_id, 10));
      await waitFor(() => expect(getJob).toHaveBeenCalledTimes(1));
      act(() => hook.current.navigateToJob(jobY.job_id, 42));
      await act(async () => finish(jobY));
      act(() => { video.dispatchEvent(new Event("loadedmetadata")); });
      expect(hook.current.currentJobId).toBe(jobY.job_id);
      expect(hook.current.location.search).toBe("?job=job-2");
      expect(seek).toHaveBeenCalledWith(42);
      expect(getJob).toHaveBeenCalledTimes(1);
      video.remove();
    });

    it("fetches a job that is not in the loaded list without a token", async () => {
      vi.mocked(getJob).mockResolvedValue({ ...jobY, access_token: undefined } as unknown as Job);
      const { options, result: hook } = renderOpenJob("/?job=job-2&t=30", [], { isFresh: true });

      await waitFor(() => expect(hook.current.currentJobId).toBe("job-2"));
      expect(getJob).toHaveBeenCalledWith("job-2", undefined);
      expect(options.setTranscription).toHaveBeenCalledWith(jobY.result_json);
    });

    it("toasts, drops job and t and does not retry when the fetch fails (404)", async () => {
      vi.mocked(getJob).mockRejectedValue(new Error("404"));
      const toast = (await import("react-hot-toast")).default;
      const { options, rerender, result: hook } = renderOpenJob("/?job=nope&t=30&keep=1", [], { isFresh: true });

      await waitFor(() => expect(hook.current.location.search).toBe("?keep=1"));
      expect(toast.error).toHaveBeenCalledTimes(1);

      rerender({ ...options, jobs: [], isFresh: true });
      expect(getJob).toHaveBeenCalledTimes(1);
      expect(options.setTranscription).not.toHaveBeenCalled();
    });

    it("keeps the open job in the URL when the cross-job fetch fails", async () => {
      vi.mocked(getJob).mockRejectedValue(new Error("404"));
      const { options, rerender, result: hook } = renderOpenJob("/?job=job-1", [job], { isFresh: true });
      await waitFor(() => expect(hook.current.currentJobId).toBe("job-1"));
      rerender({ ...options, transcription: result });

      act(() => hook.current.navigateToJob("job-404", 5));
      await waitFor(() => expect(hook.current.location.search).toBe("?job=job-1"));
      expect(getJob).toHaveBeenCalledTimes(1);
    });

    it("does not reopen a closed video when a later deep link fails", async () => {
      vi.mocked(getJob).mockRejectedValue(new Error("404"));
      const { options, rerender, result: hook } = renderOpenJob("/?job=job-1", [job], { isFresh: true });
      await waitFor(() => expect(hook.current.currentJobId).toBe("job-1"));
      rerender({ ...options, transcription: result });

      act(() => hook.current.closeJob());
      rerender({ ...options, transcription: null });
      await waitFor(() => expect(options.closeTranscription).toHaveBeenCalledTimes(1));

      act(() => hook.current.navigateToJob("job-404", 5));
      await waitFor(() => expect(getJob).toHaveBeenCalledTimes(1));
      await waitFor(() => expect(hook.current.location.search).toBe(""));
      expect(options.setTranscription).toHaveBeenCalledTimes(1);
    });

    it("seeks to t once the video's metadata is loaded and removes t from the URL", async () => {
      const video = document.body.appendChild(document.createElement("video"));
      const seek = vi.fn();
      const { hook } = (() => {
        const r = renderOpenJob("/?job=job-1&t=90", [job], { videoElement: video, seek });
        return { hook: r.result };
      })();

      await waitFor(() => expect(hook.current.currentJobId).toBe("job-1"));
      expect(seek).not.toHaveBeenCalled();
      act(() => {
        video.dispatchEvent(new Event("loadedmetadata"));
      });
      expect(seek).toHaveBeenCalledWith(90);
      expect(hook.current.location.search).toBe("?job=job-1");
    });

    it.each(["abc", "-5", "", "Infinity"])("ignores an invalid t (%j)", async (raw) => {
      expect(parseSeekParam(raw)).toBeNull();
      const video = document.body.appendChild(document.createElement("video"));
      const seek = vi.fn();
      const { result: hook } = renderOpenJob(`/?job=job-1&t=${raw}`, [job], { videoElement: video, seek });
      await waitFor(() => expect(hook.current.currentJobId).toBe("job-1"));
      act(() => {
        video.dispatchEvent(new Event("loadedmetadata"));
      });
      expect(seek).not.toHaveBeenCalled();
    });

    it("parses valid t values", () => {
      expect(parseSeekParam("0")).toBe(0);
      expect(parseSeekParam("12.5")).toBe(12.5);
      expect(parseSeekParam(null)).toBeNull();
    });
  });
});
