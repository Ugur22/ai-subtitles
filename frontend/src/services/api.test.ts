import { afterEach, describe, expect, it, vi } from "vitest";
import { api, submitBackgroundJob } from "./api";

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
    });
  });
});
