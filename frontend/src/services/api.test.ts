import { AxiosError, type AxiosAdapter, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, submitBackgroundJob } from "./api";

vi.mock("../utils/file", () => ({ generateFileHash: vi.fn(async () => "hash-1") }));
vi.mock("./gcsUpload", () => ({ uploadMedia: vi.fn(async () => "uploads/user-a/talk.mp4") }));

afterEach(() => {
  vi.restoreAllMocks();
});

describe("submitBackgroundJob", () => {
  it("sends the chosen Whisper model and the uploaded path to the job submit route", async () => {
    vi.spyOn(console, "log").mockImplementation(() => {});
    const post = vi.spyOn(api, "post").mockResolvedValue({ data: { job_id: "job-1", access_token: "t", cached: false } });
    const file = new File(["data"], "talk.mp4");

    await submitBackgroundJob({ file, model: "turbo", language: "nl" });

    expect(post).toHaveBeenCalledTimes(1);
    const [url, body] = post.mock.calls[0];
    expect(url).toBe("/api/jobs/submit");
    expect(body).toMatchObject({
      filename: "talk.mp4",
      gcs_path: "uploads/user-a/talk.mp4",
      video_hash: "hash-1",
      language: "nl",
      model: "turbo",
      caption_frames: true,
    });
  });

  it("forwards caption_frames and caption_provider when frame captioning is configured", async () => {
    vi.spyOn(console, "log").mockImplementation(() => {});
    const post = vi.spyOn(api, "post").mockResolvedValue({ data: { job_id: "job-2", access_token: "t", cached: false } });
    const file = new File(["data"], "talk.mp4");

    await submitBackgroundJob({ file, captionFrames: true, captionProvider: "openai" });
    await submitBackgroundJob({ file, captionFrames: false, captionProvider: "anthropic" });

    expect(post.mock.calls[0][1]).toMatchObject({ caption_frames: true, caption_provider: "openai" });
    expect(post.mock.calls[1][1]).toMatchObject({ caption_frames: false });
    expect((post.mock.calls[1][1] as { caption_provider?: string }).caption_provider).toBeUndefined();
  });
});

function failingWith(status: number, data: unknown): AxiosAdapter {
  return async (config: InternalAxiosRequestConfig) => {
    const response = { status, data, statusText: "", headers: {}, config } as AxiosResponse;
    throw new AxiosError("Request failed", "ERR_BAD_RESPONSE", config, {}, response);
  };
}

describe("api error responses", () => {
  // AuthProvider treats status 401/403 as signed out; it reads the status from this error.
  it.each([
    [401, { detail: "Not authenticated" }, "Not authenticated"],
    [402, { detail: { error: "quota", message: "Upgrade to continue", upgrade_url: "/billing" } }, "Upgrade to continue"],
    [404, "Job not found", "Job not found"],
    [500, { error: "boom" }, "boom"],
  ])("turns a %i into an ApiError with that status and the server's message", async (status, data, message) => {
    vi.spyOn(console, "log").mockImplementation(() => {});

    const error = await api.get("/api/anything", { adapter: failingWith(status, data) }).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status, message });
  });

  it("reports a request without any response as a connection problem", async () => {
    vi.spyOn(console, "log").mockImplementation(() => {});
    const adapter: AxiosAdapter = async (config) => {
      throw new AxiosError("Network Error", "ERR_NETWORK", config, {});
    };

    await expect(api.get("/api/anything", { adapter })).rejects.toThrow("No response from server");
  });
});
