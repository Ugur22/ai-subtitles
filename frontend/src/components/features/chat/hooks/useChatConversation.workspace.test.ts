// @vitest-environment jsdom
import { act, renderHook, waitFor } from "@testing-library/react";
import axios from "axios";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useChatConversation } from "./useChatConversation";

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

const src = {
  type: "text", start_time: "00:00:05", end_time: "00:00:09", start: 5, end: 9, speaker: "A",
  similarity: 0.9, video_hash: "h1", job_id: "j1", filename: "intro.mp4", video_label: "V1",
};

describe("useChatConversation workspace scope", () => {
  afterEach(() => vi.restoreAllMocks());

  it("sends the workspace contract, keeps coverage, and rewrites old citations in history", async () => {
    const bodies: Array<Record<string, unknown>> = [];
    const streams = [
      sseStream(
        { type: "sources", sources: [src], coverage: { completed_videos: 4, indexed_videos: 2 }, visual_query_used: null, visual_query_variants: [], tool_calls: [] },
        { type: "token", content: "Intro says hi [V1 00:00:05]." },
        { type: "done", provider_used: "groq", video_hash: null, scope: "workspace" },
      ),
      sseStream({ type: "token", content: "ok" }, { type: "done" }),
    ];
    vi.spyOn(axios, "post").mockImplementation(((_url: string, body: Record<string, unknown>) => {
      bodies.push(body);
      return Promise.resolve(streams.shift());
    }) as unknown as typeof axios.post);

    const { result } = renderHook(() =>
      useChatConversation({
        videoHash: null, scope: "workspace", selectedProvider: "groq", selectedModel: "m",
        selectedEffort: undefined, includeVisuals: true, customInstructions: "",
      }));

    act(() => {
      result.current.sendMessage("what is in the intro?", {
        attachments: [{ id: "i", dataUrl: "data:image/png;base64,AA", mediaType: "image/png", name: "x.png" }],
      });
    });
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(bodies[0]).toMatchObject({ scope: "workspace", include_visuals: false, question: "what is in the intro?" });
    expect(bodies[0]).not.toHaveProperty("video_hash");
    expect(bodies[0].user_images).toBeUndefined();
    expect(bodies[0].n_images).toBeUndefined();

    const assistant = result.current.messages.find((m) => m.role === "assistant");
    expect(assistant?.coverage).toEqual({ completed_videos: 4, indexed_videos: 2 });
    expect(assistant?.sources?.[0].video_label).toBe("V1");

    act(() => {
      result.current.sendMessage("and then?");
    });
    await waitFor(() => expect(result.current.loading).toBe(false));
    const history = bodies[1].conversation_history as Array<{ role: string; content: string }>;
    expect(history.at(-1)?.content).toBe("Intro says hi [intro.mp4 00:00:05].");
  });
});
