import { memo } from "react";
import { match } from "ts-pattern";
import type { Dispatch, SetStateAction } from "react";
import { AssistantMessageContent } from "./AssistantMessageContent";
import { ErrorMessageDisplay } from "./ErrorMessageDisplay";
import { MessageSources } from "./MessageSources";
import { PhaseIndicator } from "./PhaseIndicator";
import { ChipPanel, SEARCH_ICON, SHIELD_CHECK_ICON } from "./ChipPanel";
import type { Message, PersonComparisonData, ScreenshotModalState, TimelineFrame } from "./types";

interface ChatMessageProps {
  message: Message;
  onRetry: (question: string) => void;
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
}

export const ChatMessage = memo(function ChatMessage({
  message,
  onRetry,
  onSwapFrame,
  onDismissSwapError,
  setScreenshotModal,
  onTimestampClick,
  jobId,
  accessToken,
}: ChatMessageProps) {
  const content = message.content && (
    <AssistantMessageContent
      content={message.content}
      role={message.role}
      onTimestampClick={onTimestampClick}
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
      {match(message.status)
        .with({ kind: "error" }, ({ retryQuestion }) => (
          <ErrorMessageDisplay content={message.content} retryQuestion={retryQuestion} onRetry={onRetry} />
        ))
        .with({ kind: "streaming" }, ({ phases, screenshotCount }) => (
          <>
            <PhaseIndicator phases={phases} screenshotCount={screenshotCount} />
            {content}
            {message.content && (
              <span
                aria-hidden="true"
                className="inline-block align-middle ml-0.5 animate-pulse"
                style={{
                  width: "0.55rem",
                  height: "1em",
                  background: "var(--accent)",
                  borderRadius: "1px",
                  marginBottom: "-0.1em",
                }}
              />
            )}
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
              />
    </div>
    </div>
  );
});
