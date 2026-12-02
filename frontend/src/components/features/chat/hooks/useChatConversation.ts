import { useRef, useState } from "react";
import axios from "axios";
import { API_BASE_URL } from "../../../../config";
import { getFriendlyErrorMessage } from "../chatErrors";
import { advancePhases, parseCoverage, parseStreamSources, parseToolCalls, parseVisualRanges, takeSseDataLines } from "../chatStream";
import { buildConversationHistory, latestVisualRanges, newMessageId, settleStreamingMessages, updateMessageById, updateStreamingProgress } from "../messages";
import { withWorkspaceHistoryCitations } from "../citations";
import { PHASE_LABELS, isPhaseId } from "../phases";
import { useStableCallback } from "../../../../hooks/useStableCallback";
import type { ChatImageAttachment, Message, PersonComparisonData, PlannerMode, ReasoningEffort, SwapState, TimelineFrame, VisualRange } from "../types";

export type ChatScope = "video" | "workspace";

interface ChatConversationOptions {
  videoHash: string | null;
  scope?: ChatScope;
  selectedProvider: string;
  selectedModel: string;
  selectedEffort: ReasoningEffort | undefined;
  plannerMode?: PlannerMode;
  includeVisuals: boolean;
  customInstructions: string;
}

export function useChatConversation({
  videoHash,
  scope = "video",
  selectedProvider,
  selectedModel,
  selectedEffort,
  plannerMode = "auto",
  includeVisuals,
  customInstructions,
}: ChatConversationOptions) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(false);

  const updateMessage = (messageId: string, update: (message: Message) => Message) => {
    setMessages((previous) => updateMessageById(previous, messageId, update));
  };

  const sendViaStream = async (
    textToSend: string,
    history: Array<{ role: string; content: string }>,
    assistantId: string,
    signal: AbortSignal,
    attachments?: ChatImageAttachment[],
    priorVisualRanges?: VisualRange[],
  ) => {
    const updateAssistant = (update: (message: Message) => Message) => updateMessage(assistantId, update);
    try {
      const userImagesPayload = attachments && attachments.length > 0
        ? attachments.map(({ dataUrl, mediaType, name }) => ({
            data: dataUrl,
            media_type: mediaType,
            name,
          }))
        : undefined;
      // Workspace chat is text-only: no video_hash, no images (the backend rejects user_images there).
      const body = scope === "workspace"
        ? {
            question: textToSend,
            scope: "workspace",
            provider: selectedProvider,
            model: selectedModel || undefined,
            reasoning_effort: selectedEffort,
            planner_mode: plannerMode,
            include_visuals: false,
            custom_instructions: customInstructions || undefined,
            conversation_history: history.length > 0 ? history : undefined,
          }
        : {
            question: textToSend,
            video_hash: videoHash,
            provider: selectedProvider,
            model: selectedModel || undefined,
            reasoning_effort: selectedEffort,
            planner_mode: plannerMode,
            n_results: 8,
            include_visuals: includeVisuals,
            n_images: includeVisuals ? 6 : undefined,
            custom_instructions: customInstructions || undefined,
            conversation_history: history.length > 0 ? history : undefined,
            user_images: userImagesPayload,
            prior_visual_ranges: priorVisualRanges,
          };
      const response = await axios.post<ReadableStream<Uint8Array>>(
        `${API_BASE_URL}/api/chat/stream`,
        body,
        {
          signal,
          adapter: "fetch",
          responseType: "stream",
          headers: { Accept: "text/event-stream" },
          timeout: 300000,
          withCredentials: true,
        }
      );
      if (!response.headers["content-type"]?.includes("text/event-stream")) {
        throw new Error("The server did not return a chat stream.");
      }
      const reader = response.data.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let completed = false;
      try {
        while (!completed) {
          const { value, done } = await reader.read();
          buffer += decoder.decode(value, { stream: !done });
          const { payloads, rest } = takeSseDataLines(buffer);
          buffer = rest;
          for (const payload of payloads) {
            const event: unknown = JSON.parse(payload);
            if (!event || typeof event !== "object" || !("type" in event)) {
              throw new Error("Invalid chat stream event.");
            }
            switch (event.type) {
              case "token": {
                if (!("content" in event) || typeof event.content !== "string") {
                  throw new Error("Invalid chat token.");
                }
                const content = event.content;
                updateAssistant((message) => ({ ...message, content: message.content + content }));
                break;
              }
              case "reset":
                updateAssistant((message) => ({ ...message, content: "" }));
                break;
              case "sources": {
                if (!("sources" in event) || !Array.isArray(event.sources)) {
                  throw new Error("Invalid chat sources.");
                }
                const sources = parseStreamSources(event.sources);
                const visualQuery = "visual_query_used" in event && typeof event.visual_query_used === "string" ? event.visual_query_used : undefined;
                const variants = "visual_query_variants" in event && Array.isArray(event.visual_query_variants)
                  ? event.visual_query_variants.filter((value): value is string => typeof value === "string") : [];
                const screenshotCount = sources.filter((source) => source.screenshot_url).length;
                const toolCalls = parseToolCalls("tool_calls" in event ? event.tool_calls : undefined);
                const coverage = scope === "workspace" && "coverage" in event ? parseCoverage(event.coverage) : undefined;
                const visualRanges = parseVisualRanges("visual_ranges" in event ? event.visual_ranges : undefined);
                updateAssistant((message) => updateStreamingProgress(
                  {
                    ...message, sources, visual_query_used: visualQuery, visual_query_variants: variants,
                    tool_calls: toolCalls, coverage, visual_ranges: visualRanges,
                  },
                  () => ({ screenshotCount }),
                ));
                break;
              }
              case "phase": {
                if (!("phase" in event) || !isPhaseId(event.phase)) break;
                const id = event.phase;
                const label = "label" in event && typeof event.label === "string" ? event.label : PHASE_LABELS[id];
                const now = Date.now();
                updateAssistant((message) => updateStreamingProgress(message, ({ phases }) => ({
                  phases: advancePhases(phases, id, label, now),
                })));
                break;
              }
              case "error":
                throw new Error("message" in event && typeof event.message === "string" ? event.message : "Chat generation failed.");
              case "done":
                completed = true;
                break;
            }
            if (completed) break;
          }
          if (done) break;
        }
        if (!completed) throw new Error("The connection closed before the answer finished. Please retry.");
        updateAssistant((message) => ({ ...message, status: { kind: "done" } }));
      } finally {
        await reader.cancel().catch(() => undefined);
        reader.releaseLock();
      }
    } catch (error: unknown) {
      if (signal.aborted) return;
      if (axios.isAxiosError<unknown>(error) && error.response?.data instanceof ReadableStream) {
        try {
          const body: unknown = await new Response(error.response.data).json();
          error.response.data = body;
        } catch {
          // Proxies can return HTML or an incomplete body; retain the HTTP status fallback.
        }
      }
      const friendly = getFriendlyErrorMessage(error);
      const message = error instanceof Error && !axios.isAxiosError(error) ? error.message : friendly.message;
      updateAssistant((previous) => ({
        ...previous,
        content: previous.content ? `${previous.content}\n\n${message}` : message,
        status: { kind: "error", errorType: friendly.errorType, retryQuestion: textToSend },
      }));
    }
  };

  const setSwap = (messageId: string, swap: SwapState, content?: string) =>
    updateMessage(messageId, (m) => ({ ...m, swap, ...(content !== undefined && { content }) }));

  const swapControllers = useRef(new Map<string, AbortController>());
  const streamController = useRef<AbortController | null>(null);

  const swapComparisonFrame = async (
    messageId: string,
    originalQuestion: string | undefined,
    meta: PersonComparisonData,
    frame: TimelineFrame,
    target: "a" | "b",
  ) => {
    if (!videoHash || !originalQuestion) return;
    if (!meta.person || !meta.frame_a || !meta.frame_b) return;
    if (typeof meta.frame_a.timestamp_seconds !== "number") return;

    swapControllers.current.get(messageId)?.abort();
    const controller = new AbortController();
    swapControllers.current.set(messageId, controller);

    setSwap(messageId, { kind: "pending", bSeconds: frame.timestamp_seconds, target });

    try {
      const response = await axios.post(
        `${API_BASE_URL}/api/chat/comparison/swap`,
        {
          video_hash: videoHash,
          person: meta.person,
          secondary_person: meta.secondary_person,
          frame_a_seconds:
            target === "a" ? frame.timestamp_seconds : meta.frame_a.timestamp_seconds,
          frame_b_seconds:
            target === "b" ? frame.timestamp_seconds : meta.frame_b.timestamp_seconds,
          question: originalQuestion,
          custom_instructions: customInstructions || undefined,
          provider: selectedProvider,
          model: selectedModel || undefined,
          reasoning_effort: selectedEffort,
        },
        {
          signal: controller.signal,
          timeout: 180000,
          withCredentials: true,
        },
      );

      if (controller.signal.aborted) return;

      setSwap(messageId, { kind: "idle" }, response.data.answer);
    } catch (error: unknown) {
      if (axios.isCancel(error) || (error instanceof Error && (error.name === "CanceledError" || error.name === "AbortError"))) {
        return;
      }
      const { message } = getFriendlyErrorMessage(error);
      setSwap(messageId, { kind: "failed", error: message });
    } finally {
      if (swapControllers.current.get(messageId) === controller) swapControllers.current.delete(messageId);
    }
  };

  const dismissSwapError = (messageId: string) => setSwap(messageId, { kind: "idle" });

  const sendMessage = (
    textToSend: string,
    options?: { retry?: boolean; attachments?: ChatImageAttachment[] }
  ): boolean => {
    if (!textToSend.trim() || (scope === "video" && !videoHash) || loading) return false;
    const isRetry = Boolean(options?.retry);
    const attachments = scope === "video" && options?.attachments && options.attachments.length > 0
      ? options.attachments
      : undefined;

    const userMessage: Message = {
      id: newMessageId(),
      role: "user",
      content: textToSend,
      attachments,
      status: { kind: "done" },
    };

    const placeholderAssistant: Message = {
      id: newMessageId(),
      role: "assistant",
      content: "",
      original_question: textToSend,
      original_attachments: attachments,
      status: {
        kind: "streaming",
        phases: [{
          id: "generating",
          label: scope === "workspace"
            ? "Searching your videos"
            : includeVisuals || attachments ? "Analyzing video" : PHASE_LABELS.generating,
          status: "active",
          startedAt: Date.now(),
        }],
        screenshotCount: 0,
      },
    };

    const retryQuestion = isRetry ? textToSend : undefined;
    setMessages((prev) => {
      const settled = settleStreamingMessages(prev, retryQuestion);
      return isRetry ? [...settled, placeholderAssistant] : [...settled, userMessage, placeholderAssistant];
    });
    setLoading(true);

    const history = buildConversationHistory(
      scope === "workspace" ? withWorkspaceHistoryCitations(messages) : messages,
      retryQuestion,
    );
    const priorVisualRanges = scope === "video" ? latestVisualRanges(messages, retryQuestion) : undefined;
    const controller = new AbortController();
    streamController.current = controller;

    void (async () => {
      try {
        await sendViaStream(textToSend, history, placeholderAssistant.id, controller.signal, attachments, priorVisualRanges);
      } finally {
        const isLatestSend = streamController.current === controller;
        if (isLatestSend) {
          streamController.current = null;
          setLoading(false);
        }
      }
    })();
    return true;
  };

  const stopGeneration = () => {
    const controller = streamController.current;
    if (!controller) return;
    streamController.current = null;
    controller.abort();
    setMessages((prev) =>
      prev.flatMap((message) => {
        if (message.status.kind !== "streaming") return [message];
        if (!message.content.trim() && !message.sources?.length) return [];
        return [{ ...message, status: { kind: "done" as const } }];
      }),
    );
    setLoading(false);
  };

  const newChat = () => {
    streamController.current?.abort();
    streamController.current = null;
    for (const controller of swapControllers.current.values()) controller.abort();
    swapControllers.current.clear();
    setMessages([]);
    setLoading(false);
  };

  return {
    messages,
    loading,
    sendMessage: useStableCallback(sendMessage),
    retryMessage: useStableCallback((question: string, attachments?: ChatImageAttachment[]) =>
      sendMessage(question, { retry: true, attachments })),
    stopGeneration: useStableCallback(stopGeneration),
    swapComparisonFrame: useStableCallback(swapComparisonFrame),
    dismissSwapError: useStableCallback(dismissSwapError),
    newChat: useStableCallback(newChat),
  };
}

export type ChatConversation = ReturnType<typeof useChatConversation>;
