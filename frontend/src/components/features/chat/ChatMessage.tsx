import { memo, useEffect, useMemo, useRef, useState } from "react";
import toast from "react-hot-toast";
import { match } from "ts-pattern";
import type { Dispatch, SetStateAction } from "react";
import { AssistantMessageContent } from "./AssistantMessageContent";
import { ErrorMessageDisplay } from "./ErrorMessageDisplay";
import { MessageSources } from "./MessageSources";
import { coverageNote } from "./citations";
import { PhaseIndicator } from "./PhaseIndicator";
import { ChipPanel, SEARCH_ICON, SHIELD_CHECK_ICON } from "./ChipPanel";
import type { ChatImageAttachment, Message, PersonComparisonData, ScreenshotModalState, Source, TimelineFrame } from "./types";

interface ChatMessageProps {
  message: Message;
  loading?: boolean;
  onRetry: (question: string, attachments?: ChatImageAttachment[]) => void;
  onSwapFrame: (
    messageId: string,
    originalQuestion: string | undefined,
    meta: PersonComparisonData,
    frame: TimelineFrame,
    target: "a" | "b",
  ) => void;
  onDismissSwapError: (messageId: string) => void;
  setScreenshotModal: Dispatch<SetStateAction<ScreenshotModalState | null>>;
  onTimestampClick?: (timeString: string) => void;
  jobId?: string | null;
  accessToken?: string;
  /** Set only for workspace-scope messages; must be a stable callback (the message is memoized). */
  onWorkspaceCitation?: (source: Source, seconds: number) => void;
}

export const ChatMessage = memo(function ChatMessage({
  message,
  loading = false,
  onRetry,
  onSwapFrame,
  onDismissSwapError,
  setScreenshotModal,
  onTimestampClick,
  jobId,
  accessToken,
  onWorkspaceCitation,
}: ChatMessageProps) {
  const [copied, setCopied] = useState(false);
  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => () => {
    if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
  }, []);

  const handleCopy = async () => {
    if (!message.content) return;
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1500);
    } catch {
      toast.error("Couldn't copy to clipboard.");
    }
  };
  const isStreaming = message.status.kind === "streaming";
  const workspace = useMemo(
    () => (onWorkspaceCitation ? { sources: message.sources, onCitation: onWorkspaceCitation } : undefined),
    [onWorkspaceCitation, message.sources],
  );
  const note = message.role === "assistant" ? coverageNote(message.coverage) : null;
  const content = message.content && (
    <AssistantMessageContent
      content={message.content}
      role={message.role}
      isStreaming={isStreaming}
      onTimestampClick={workspace ? undefined : onTimestampClick}
      workspace={workspace}
      onOpenScreenshots={(sources, currentIndex) => {
        setScreenshotModal({ currentIndex, sources });
      }}
      swap={message.swap}
      onSwapFrame={
        message.role === "assistant"
          ? (meta, frame, target) => onSwapFrame(message.id, message.original_question, meta, frame, target)
          : undefined
      }
      onDismissSwapError={() => onDismissSwapError(message.id)}
    />
  );

  return (
    <div className="msg-col">
    {message.role === "assistant" &&
      ((message.visual_query_variants &&
        message.visual_query_variants.length > 0) ||
        (message.visual_query_used &&
          message.original_question &&
          message.visual_query_used !== message.original_question)) && (
        <ChipPanel
          iconPath={SHIELD_CHECK_ICON}
          heading="Searched scenes:"
          chips={message.visual_query_variants?.slice(0, 5) ?? []}
          fallback={<span> "{message.visual_query_used}"</span>}
        />
      )}
      {message.role === "assistant" && !!message.tool_calls?.length && (
        <ChipPanel iconPath={SEARCH_ICON} heading="Looked at:" chips={message.tool_calls.map((call) => call.label)} />
      )}

    <div
      className={
        message.status.kind === "error" && !message.sources?.length
          ? "msg-bubble is-error"
          : "msg-bubble"
      }
    >
      {message.role === "user" && message.attachments && message.attachments.length > 0 && (
        <div className="msg-attachments">
          {message.attachments.map((att, index) => (
            <button
              key={att.id}
              type="button"
              className="msg-attachment-thumb"
              title={att.name}
              aria-label={`View attached image ${att.name}`}
              onClick={() => {
                const modalSources: Source[] = (message.attachments ?? []).map((item) => ({
                  start_time: item.name,
                  end_time: item.name,
                  start: 0,
                  end: 0,
                  speaker: "Uploaded image",
                  screenshot_url: item.dataUrl,
                  type: "visual",
                }));
                setScreenshotModal({ currentIndex: index, sources: modalSources });
              }}
            >
              <img src={att.dataUrl} alt={att.name} />
            </button>
          ))}
        </div>
      )}
      {match(message.status)
        .with({ kind: "error" }, ({ retryQuestion }) => (
          <ErrorMessageDisplay
            content={message.content}
            retryQuestion={retryQuestion}
            onRetry={(question) => onRetry(question, message.original_attachments)}
          />
        ))
        .with({ kind: "streaming" }, ({ phases, screenshotCount }) => (
          <>
            <PhaseIndicator phases={phases} screenshotCount={screenshotCount} />
            {content}
          </>
        ))
        .with({ kind: "done" }, () => content)
        .exhaustive()}

              <MessageSources
                message={message}
                setScreenshotModal={setScreenshotModal}
                onTimestampClick={onTimestampClick}
                jobId={jobId}
                accessToken={accessToken}
                onWorkspaceCitation={onWorkspaceCitation}
              />

      {note && (
        <p className="mt-2 text-[11px] leading-snug" style={{ color: "var(--text-tertiary)" }}>{note}</p>
      )}

      {message.role === "assistant" && message.status.kind === "done" && Boolean(message.content) && (
        <div className="msg-actions">
          <button
            type="button"
            onClick={handleCopy}
            className="msg-action"
            aria-label={copied ? "Copied answer" : "Copy answer"}
            title={copied ? "Copied" : "Copy answer"}
          >
            {copied ? (
              <svg className="w-3.5 h-3.5" style={{ color: "var(--accent)" }} fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={2} aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
              </svg>
            ) : (
              <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={1.8} aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
              </svg>
            )}
            <span>{copied ? "Copied" : "Copy"}</span>
          </button>

          {message.original_question && (
            <button
              type="button"
              onClick={() => onRetry(message.original_question!, message.original_attachments)}
              disabled={loading}
              className="msg-action"
              aria-label="Regenerate answer"
              title="Regenerate answer"
            >
              <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={1.8} aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
              </svg>
              <span>Retry</span>
            </button>
          )}
        </div>
      )}
    </div>
    </div>
  );
});
