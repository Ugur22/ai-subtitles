// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { submitBackgroundJob } from "../services/api";
import { useBackgroundJobSubmit } from "./useBackgroundJobSubmit";

vi.mock("../services/api", () => ({ submitBackgroundJob: vi.fn() }));

afterEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
});

describe("useBackgroundJobSubmit", () => {
  it("passes the chosen model on and stores the new job's id, never its share token", async () => {
    vi.mocked(submitBackgroundJob).mockResolvedValue({ job_id: "job-1", access_token: "token-1" } as Awaited<
      ReturnType<typeof submitBackgroundJob>
    >);
    const onSubmitted = vi.fn();
    const { result } = renderHook(() => useBackgroundJobSubmit(onSubmitted));
    const file = new File(["data"], "talk.mp4");

    await act(async () => {
      await result.current.submit(file, {
        model: "turbo",
        language: "nl",
        captionFrames: true,
        captionProvider: "anthropic",
      });
    });

    expect(submitBackgroundJob).toHaveBeenCalledWith(
      expect.objectContaining({
        file,
        model: "turbo",
        language: "nl",
        captionFrames: true,
        captionProvider: "anthropic",
      }),
    );
    expect(JSON.parse(localStorage.getItem("ai-subs-jobs") ?? "[]")).toEqual([{ job_id: "job-1" }]);
    expect(localStorage.getItem("ai-subs-jobs")).not.toContain("token-1");
    expect(onSubmitted).toHaveBeenCalledTimes(1);
  });
});
