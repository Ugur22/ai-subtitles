// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { VideoSummaryStatus } from "../../../../services/api";

const advance = vi.fn<(videoHash: string, provider: string) => Promise<VideoSummaryStatus>>();
vi.mock("../../../../services/api", () => ({
  advanceVideoSummary: (videoHash: string, provider: string) => advance(videoHash, provider),
}));

const { useVideoSummary, MAX_STEPS } = await import("./useVideoSummary");

const status = (s: VideoSummaryStatus["status"], done = 0): VideoSummaryStatus => ({
  status: s, scenes_done: done, scenes_total: 10,
});

function render(videoHash: string | null = "vh", provider = "openai", enabled = true) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return renderHook(
    (props: { videoHash: string | null; provider: string; enabled: boolean }) =>
      useVideoSummary(props.videoHash, props.provider, props.enabled),
    { wrapper, initialProps: { videoHash, provider, enabled } },
  );
}

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

async function advanceBy(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

beforeEach(() => {
  vi.useFakeTimers();
  advance.mockReset();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("useVideoSummary", () => {
  it("does nothing until providers are loaded", async () => {
    render("vh", "openai", false);
    await advanceBy(60000);
    expect(advance).not.toHaveBeenCalled();
  });

  it("steps with backoff while generating and stops when ready", async () => {
    advance
      .mockResolvedValueOnce(status("generating", 6))
      .mockResolvedValueOnce(status("generating", 10))
      .mockResolvedValueOnce(status("generating", 10))
      .mockResolvedValueOnce(status("ready", 10));
    const { result } = render();
    await flush();
    expect(advance).toHaveBeenCalledTimes(1);
    expect(advance).toHaveBeenLastCalledWith("vh", "openai");

    for (const [index, delay] of [2000, 4000, 8000].entries()) {
      await advanceBy(delay - 200);
      expect(advance).toHaveBeenCalledTimes(index + 1);
      await advanceBy(250);
      expect(advance).toHaveBeenCalledTimes(index + 2);
    }

    for (let i = 0; i < 6; i += 1) await advanceBy(10000);
    expect(advance).toHaveBeenCalledTimes(4);
    expect(result.current?.status).toBe("ready");
  });

  it.each(["skipped", "failed", "ready"] as const)("makes one call when the first answer is %s", async (first) => {
    advance.mockResolvedValue(status(first));
    render();
    for (let i = 0; i < 6; i += 1) await advanceBy(10000);
    expect(advance).toHaveBeenCalledTimes(1);
  });

  it("stops on an error, such as the 404 of a disabled feature", async () => {
    advance.mockResolvedValueOnce(status("generating")).mockRejectedValueOnce(new Error("404"));
    render();
    await flush();
    await advanceBy(2010);
    expect(advance).toHaveBeenCalledTimes(2);
    for (let i = 0; i < 6; i += 1) await advanceBy(10000);
    expect(advance).toHaveBeenCalledTimes(2);
  });

  it("stops when the chat panel closes", async () => {
    advance.mockResolvedValue(status("generating"));
    const { unmount } = render();
    await flush();
    unmount();
    for (let i = 0; i < 6; i += 1) await advanceBy(10000);
    expect(advance).toHaveBeenCalledTimes(1);
  });

  it("never takes more than MAX_STEPS steps", async () => {
    advance.mockResolvedValue(status("generating"));
    render();
    for (let i = 0; i < MAX_STEPS + 10; i += 1) await advanceBy(10000);
    expect(advance).toHaveBeenCalledTimes(MAX_STEPS);
  });

  it("starts over for another video", async () => {
    advance.mockResolvedValue(status("ready"));
    const { rerender } = render();
    await flush();
    rerender({ videoHash: "other", provider: "openai", enabled: true });
    await flush();
    expect(advance.mock.calls).toEqual([["vh", "openai"], ["other", "openai"]]);
  });

  it("drops a late result for the previous video", async () => {
    let settleFirst!: (value: VideoSummaryStatus) => void;
    advance
      .mockImplementationOnce(() => new Promise((resolve) => { settleFirst = resolve; }))
      .mockResolvedValueOnce(status("ready"));
    const { rerender, result } = render();
    await flush();
    rerender({ videoHash: "other", provider: "openai", enabled: true });
    await flush();
    await act(async () => settleFirst(status("generating")));
    for (let i = 0; i < 6; i += 1) await advanceBy(10000);
    expect(advance.mock.calls).toEqual([["vh", "openai"], ["other", "openai"]]);
    expect(result.current?.status).toBe("ready");
  });
});
