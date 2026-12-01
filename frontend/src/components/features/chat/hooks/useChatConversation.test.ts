// @vitest-environment jsdom
import { act, renderHook, waitFor } from "@testing-library/react";
import axios from "axios";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PersonComparisonData, TimelineFrame } from "../types";
import { useChatConversation } from "./useChatConversation";

type PendingSwap = {
  settleAndWait: (answer: string) => Promise<unknown>;
  signal?: AbortSignal;
};

function sseStream(...events: object[]) {
  const body = events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join("");
  return {
    headers: { "content-type": "text/event-stream" },
    data: new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new TextEncoder().encode(body));
        controller.close();
      },
    }),
  };
}

function mockApi(streams: Array<ReturnType<typeof sseStream>>) {
  const swaps: PendingSwap[] = [];
  const post = (url: string, _body?: unknown, config?: { signal?: AbortSignal }): Promise<unknown> => {
    if (url.endsWith("/api/chat/stream")) {
      const next = streams.shift();
      if (!next) throw new Error("unexpected stream call");
      return Promise.resolve(next);
    }
    let settle!: (value: { data: { answer: string } }) => void;
    const promise = new Promise<{ data: { answer: string } }>((r) => {
      settle = r;
    });
    swaps.push({
      settleAndWait: (answer) => {
        settle({ data: { answer } });
        return promise;
      },
      signal: config?.signal,
    });
    return promise;
  };
  vi.spyOn(axios, "post").mockImplementation(post as typeof axios.post);
  return swaps;
}

const meta: PersonComparisonData = {
  person: "Tokyo",
  frame_a: { url: "a.jpg", timestamp: "00:00:10", timestamp_seconds: 10 },
  frame_b: { url: "b.jpg", timestamp: "00:00:20", timestamp_seconds: 20 },
};
const frame = (seconds: number): TimelineFrame => ({ url: `${seconds}.jpg`, timestamp: "", timestamp_seconds: seconds });

function renderConversation() {
  return renderHook(() =>
    useChatConversation({
      videoHash: "video-1",
      selectedProvider: "groq",
      selectedModel: "",
      selectedEffort: undefined,
      includeVisuals: false,
      customInstructions: "",
    }),
  );
}

async function askFirstQuestion(result: ReturnType<typeof renderConversation>["result"]) {
  act(() => {
    result.current.sendMessage("Compare Tokyo");
  });
  await waitFor(() => expect(result.current.loading).toBe(false));
  const assistant = result.current.messages.find((m) => m.role === "assistant");
  if (!assistant) throw new Error("no assistant message");
  return assistant.id;
}

describe("useChatConversation swap races", () => {
  afterEach(() => vi.restoreAllMocks());

  it("ignores a superseded swap that resolves late", async () => {
    const swaps = mockApi([sseStream({ type: "token", content: "first answer" }, { type: "done" })]);
    const { result } = renderConversation();
    const messageId = await askFirstQuestion(result);

    act(() => {
      void result.current.swapComparisonFrame(messageId, "Compare Tokyo", meta, frame(30), "b");
    });
    act(() => {
      void result.current.swapComparisonFrame(messageId, "Compare Tokyo", meta, frame(40), "b");
    });
    expect(swaps).toHaveLength(2);
    expect(swaps[0].signal?.aborted).toBe(true);

    await act(() => swaps[1].settleAndWait("answer for 40s"));
    await act(() => swaps[0].settleAndWait("stale answer for 30s"));

    const message = result.current.messages.find((m) => m.id === messageId);
    expect(message?.content).toBe("answer for 40s");
    expect(message?.swap).toEqual({ kind: "idle" });
  });

  it("lands a swap on its own message after a retry appends a new one", async () => {
    const swaps = mockApi([
      sseStream({ type: "token", content: "first answer" }, { type: "done" }),
      sseStream({ type: "token", content: "retried answer" }, { type: "done" }),
    ]);
    const { result } = renderConversation();
    const messageId = await askFirstQuestion(result);

    act(() => {
      void result.current.swapComparisonFrame(messageId, "Compare Tokyo", meta, frame(30), "b");
    });
    act(() => {
      result.current.retryMessage("Compare Tokyo");
    });
    await waitFor(() => expect(result.current.loading).toBe(false));

    await act(() => swaps[0].settleAndWait("swapped answer"));

    const assistants = result.current.messages.filter((m) => m.role === "assistant");
    expect(assistants).toHaveLength(2);
    expect(assistants[0]).toMatchObject({ id: messageId, content: "swapped answer", swap: { kind: "idle" } });
    expect(assistants[1]).toMatchObject({ content: "retried answer", status: { kind: "done" } });
    expect(assistants[1].swap).toBeUndefined();
  });
});

describe("useChatConversation newChat", () => {
  afterEach(() => vi.restoreAllMocks());

  it("clears messages so the next question sends no history", async () => {
    mockApi([
      sseStream({ type: "token", content: "first answer" }, { type: "done" }),
      sseStream({ type: "token", content: "fresh answer" }, { type: "done" }),
    ]);
    const { result } = renderConversation();
    await askFirstQuestion(result);
    expect(result.current.messages).toHaveLength(2);

    act(() => result.current.newChat());
    expect(result.current.messages).toEqual([]);

    act(() => {
      result.current.sendMessage("Who is speaking?");
    });
    await waitFor(() => expect(result.current.loading).toBe(false));

    const lastBody = vi.mocked(axios.post).mock.calls.at(-1)?.[1] as { conversation_history?: unknown };
    expect(lastBody.conversation_history).toBeUndefined();
    expect(result.current.messages.map((m) => m.content)).toEqual(["Who is speaking?", "fresh answer"]);
  });

  it("aborts an in-flight answer without writing an error", async () => {
    let streamSignal: AbortSignal | undefined;
    vi.spyOn(axios, "post").mockImplementation(((_url: string, _body: unknown, config?: { signal?: AbortSignal }) => {
      streamSignal = config?.signal;
      return new Promise((_resolve, reject) => {
        config?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
      });
    }) as typeof axios.post);
    const { result } = renderConversation();

    act(() => {
      result.current.sendMessage("Compare Tokyo");
    });
    expect(result.current.loading).toBe(true);

    await act(async () => result.current.newChat());

    expect(streamSignal?.aborted).toBe(true);
    expect(result.current.messages).toEqual([]);
    expect(result.current.loading).toBe(false);
  });
});

describe("useChatConversation stopGeneration", () => {
  afterEach(() => vi.restoreAllMocks());

  it("aborts an in-flight answer and drops an empty placeholder", async () => {
    let streamSignal: AbortSignal | undefined;
    vi.spyOn(axios, "post").mockImplementation(((_url: string, _body: unknown, config?: { signal?: AbortSignal }) => {
      streamSignal = config?.signal;
      return new Promise((_resolve, reject) => {
        config?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
      });
    }) as typeof axios.post);
    const { result } = renderConversation();

    act(() => {
      result.current.sendMessage("Who is speaking?");
    });
    expect(result.current.loading).toBe(true);
    expect(result.current.messages).toHaveLength(2);

    await act(async () => result.current.stopGeneration());

    expect(streamSignal?.aborted).toBe(true);
    expect(result.current.loading).toBe(false);
    expect(result.current.messages).toHaveLength(1);
    expect(result.current.messages[0]).toMatchObject({ role: "user", content: "Who is speaking?" });
  });

  it("keeps partial streamed content when stopped mid-answer", async () => {
    let streamController: ReadableStreamDefaultController<Uint8Array> | undefined;
    vi.spyOn(axios, "post").mockImplementation((() =>
      Promise.resolve({
        headers: { "content-type": "text/event-stream" },
        data: new ReadableStream<Uint8Array>({
          start(controller) {
            streamController = controller;
            controller.enqueue(new TextEncoder().encode(`data: ${JSON.stringify({ type: "token", content: "Partial answer" })}\n\n`));
          },
        }),
      })
    ) as typeof axios.post);
    const { result } = renderConversation();

    act(() => {
      result.current.sendMessage("Summarize");
    });
    await waitFor(() =>
      expect(result.current.messages.some((m) => m.role === "assistant" && m.content === "Partial answer")).toBe(true),
    );

    await act(async () => result.current.stopGeneration());
    expect(streamController).toBeDefined();
    expect(result.current.loading).toBe(false);
    expect(result.current.messages[1]).toMatchObject({
      role: "assistant",
      content: "Partial answer",
      status: { kind: "done" },
    });
  });
});

describe("useChatConversation lookups", () => {
  afterEach(() => vi.restoreAllMocks());

  it("keeps the tool calls the sources event reports", async () => {
    mockApi([sseStream(
      { type: "phase", phase: "planning", label: "Reading transcript 00:01:00-00:02:00" },
      { type: "sources", sources: [], tool_calls: [{ name: "read_transcript", label: "Reading transcript 00:01:00-00:02:00" }] },
      { type: "token", content: "answer" },
      { type: "done" },
    )]);
    const { result } = renderConversation();
    const messageId = await askFirstQuestion(result);

    const message = result.current.messages.find((m) => m.id === messageId);
    expect(message?.tool_calls).toEqual([{ name: "read_transcript", label: "Reading transcript 00:01:00-00:02:00" }]);
    expect(message?.status).toEqual({ kind: "done" });
  });
});

describe("useChatConversation user image attachments", () => {
  afterEach(() => vi.restoreAllMocks());

  it("sends attached user_images in the stream payload and preserves them on retry", async () => {
    const postSpy = vi.spyOn(axios, "post").mockImplementation(
      (() => Promise.resolve(sseStream({ type: "token", content: "Looks like a chart" }, { type: "done" }))) as typeof axios.post,
    );
    const { result } = renderConversation();
    const attachment = {
      id: "att-1",
      dataUrl: "data:image/png;base64,iVBORw0KGgo=",
      mediaType: "image/png" as const,
      name: "chart.png",
    };

    act(() => {
      result.current.sendMessage("Compare this chart with the video", { attachments: [attachment] });
    });
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(postSpy).toHaveBeenCalledTimes(1);
    const firstBody = postSpy.mock.calls[0][1] as Record<string, unknown>;
    expect(firstBody.user_images).toEqual([
      { data: attachment.dataUrl, media_type: "image/png", name: "chart.png" },
    ]);
    expect(result.current.messages[0].attachments).toEqual([attachment]);
    expect(result.current.messages[1].original_attachments).toEqual([attachment]);

    act(() => {
      result.current.retryMessage("Compare this chart with the video", [attachment]);
    });
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(postSpy).toHaveBeenCalledTimes(2);
    const retryBody = postSpy.mock.calls[1][1] as Record<string, unknown>;
    expect(retryBody.user_images).toEqual([
      { data: attachment.dataUrl, media_type: "image/png", name: "chart.png" },
    ]);
  });
});
