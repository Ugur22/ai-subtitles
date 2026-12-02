import { memo, useCallback, useEffect, useState, useLayoutEffect, useRef } from "react";
import toast from "react-hot-toast";
import { useTransition, animated } from "react-spring";
import { ChatComposer } from "./ChatComposer";
import { ChatMessage } from "./ChatMessage";
import { ChatStatusBanners } from "./ChatStatusBanners";
import { ChatSuggestions } from "./ChatSuggestions";
import { ScopeToggle } from "./ScopeToggle";
import { ScreenshotModal } from "./ScreenshotModal";
import { VideoSummaryStepper } from "./VideoSummaryStepper";
import { useChatConversation, type ChatConversation, type ChatScope } from "./hooks/useChatConversation";
import { useChatIndexing } from "./hooks/useChatIndexing";
import type { ChatProvidersState } from "./hooks/useChatProviders";
import { MAX_CHAT_IMAGES, prepareChatImageAttachment } from "./imageAttachments";
import type { ChatImageAttachment, ScreenshotModalState, Source } from "./types";

interface ChatPanelProps {
  videoHash: string | null;
  transcriptSpeakers: string[];
  onTimestampClick?: (timeString: string) => void;
  jobId?: string | null;
  accessToken?: string;
  /** Scope, provider settings and the workspace conversation live above the per-video remount. */
  scope: ChatScope;
  onScopeChange: (scope: ChatScope) => void;
  chatProviders: ChatProvidersState;
  customInstructions: string;
  setCustomInstructions: (value: string) => void;
  workspaceConversation: ChatConversation;
  onWorkspaceCitation: (source: Source, seconds: number) => void;
}

const ChatPanelInner: React.FC<ChatPanelProps> = ({
  videoHash,
  transcriptSpeakers,
  onTimestampClick,
  jobId,
  accessToken,
  scope,
  onScopeChange,
  chatProviders,
  customInstructions,
  setCustomInstructions,
  workspaceConversation,
  onWorkspaceCitation,
}) => {
  const workspace = scope === "workspace";
  const [input, setInput] = useState("");
  const [attachments, setAttachments] = useState<ChatImageAttachment[]>([]);
  const attachmentsRef = useRef<ChatImageAttachment[]>(attachments);
  attachmentsRef.current = attachments;
  const [includeVisuals, setIncludeVisuals] = useState(true);
  const [screenshotModal, setScreenshotModal] = useState<ScreenshotModalState | null>(null);
  const { indexingStatus, reindexStatus, handleReindex } = useChatIndexing(videoHash);
  const videoConversation = useChatConversation({
    videoHash,
    selectedProvider: chatProviders.selectedProvider,
    selectedModel: chatProviders.selectedModel,
    selectedEffort: chatProviders.selectedEffort,
    plannerMode: chatProviders.plannerMode,
    includeVisuals,
    customInstructions,
  });
  const conversation = workspace ? workspaceConversation : videoConversation;
  const { messages, loading, retryMessage, stopGeneration, swapComparisonFrame, dismissSwapError } = conversation;
  const [showScrollToBottom, setShowScrollToBottom] = useState(false);
  const messagesContainerRef = useRef<HTMLDivElement>(null);
  const latestQuestionRef = useRef<HTMLDivElement>(null);
  const latestQuestion = [...messages].reverse().find((message) => message.role === "user");

  const updateScrollButton = useCallback(() => {
    const container = messagesContainerRef.current;
    if (!container) return;
    const distanceFromBottom = container.scrollHeight - container.scrollTop - container.clientHeight;
    setShowScrollToBottom(distanceFromBottom > 120);
  }, []);

  useEffect(() => {
    if (messages.length === 0) {
      setShowScrollToBottom(false);
      return;
    }
    updateScrollButton();
  }, [messages.length, updateScrollButton]);

  const scrollToBottom = () => {
    const container = messagesContainerRef.current;
    if (!container) return;
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    container.scrollTo({
      top: container.scrollHeight,
      behavior: reduceMotion ? "instant" : "smooth",
    });
  };

  const handleAddAttachments = useCallback((files: FileList | File[]) => {
    const fileArray = Array.from(files);
    if (fileArray.length === 0) return;

    void (async () => {
      const prepared: ChatImageAttachment[] = [];
      for (const file of fileArray) {
        try {
          prepared.push(await prepareChatImageAttachment(file));
        } catch (err: unknown) {
          toast.error(err instanceof Error ? err.message : "Could not attach image.");
        }
      }
      if (prepared.length === 0) return;

      const remaining = MAX_CHAT_IMAGES - attachmentsRef.current.length;
      if (remaining <= 0) {
        toast.error(`You can attach up to ${MAX_CHAT_IMAGES} images per message.`);
        return;
      }
      if (prepared.length > remaining) {
        toast.error(`Only the first ${remaining} image(s) were added (max ${MAX_CHAT_IMAGES}).`);
      }
      setAttachments((prev) => [...prev, ...prepared].slice(0, MAX_CHAT_IMAGES));
    })();
  }, []);

  const handleRemoveAttachment = useCallback((id: string) => {
    setAttachments((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const sendMessage = (text: string, customAttachments?: ChatImageAttachment[]) => {
    const toSend = workspace ? [] : customAttachments ?? attachments;
    if (conversation.sendMessage(text, { attachments: toSend })) {
      setInput("");
      if (!customAttachments && !workspace) setAttachments([]);
    }
  };

  const startNewChat = () => {
    conversation.newChat();
    setInput("");
    setAttachments([]);
    setScreenshotModal(null);
  };

  // Message transitions
  const messageTransitions = useTransition(messages, {
    from: { opacity: 0, transform: "translate3d(0, 10px, 0)" },
    enter: { opacity: 1, transform: "translate3d(0, 0px, 0)" },
    keys: (item) => item.id,
    config: { tension: 220, friction: 20 },
  });

  useLayoutEffect(() => {
    const container = messagesContainerRef.current;
    const question = latestQuestionRef.current;
    if (!container || !question) return;

    const reserveAnswerSpace = () => {
      const padding = 26;
      const gap = 16;
      container.style.setProperty(
        "--current-answer-min-height",
        `${Math.max(0, container.clientHeight - question.offsetHeight - padding - gap)}px`,
      );
    };
    reserveAnswerSpace();
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    container.scrollTo({
      top: question.offsetTop - 14,
      behavior: reduceMotion ? "instant" : "smooth",
    });

    const observer = new ResizeObserver(reserveAnswerSpace);
    observer.observe(container);
    observer.observe(question);
    return () => observer.disconnect();
  }, [latestQuestion]);

  if (!videoHash) {
    return (
      <div className="flex items-center justify-center h-full p-8">
        <div className="text-center" style={{ color: "var(--text-secondary)" }}>
          <svg
            className="w-16 h-16 mx-auto mb-4"
            style={{ color: "var(--text-tertiary)" }}
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z"
            />
          </svg>
          <p className="text-lg font-medium">No video loaded</p>
          <p className="text-sm mt-2">
            Upload and transcribe a video to start chatting
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full" style={{ background: "var(--bg-surface)" }}>
      <ScopeToggle scope={scope} onChange={onScopeChange} />
      {!workspace && <ChatStatusBanners reindexStatus={reindexStatus} indexingStatus={indexingStatus} />}
      {!workspace && <VideoSummaryStepper videoHash={videoHash} provider={chatProviders.activeProvider} />}

      <div className="relative flex-1 min-h-0 flex flex-col">
        <div
          ref={messagesContainerRef}
          onScroll={updateScrollButton}
          className="flex-1 overflow-y-auto"
          style={{ padding: "14px 16px 12px", display: "flex", flexDirection: "column", gap: "16px", position: "relative", overflowAnchor: "none" }}
        >
          {messages.length === 0 && <ChatSuggestions sendMessage={sendMessage} workspace={workspace} />}

          {messageTransitions((style, message) => (
            <animated.div
              ref={message === latestQuestion ? latestQuestionRef : undefined}
              style={{
                ...style,
                flexShrink: 0,
                minHeight: message.role === "assistant" && message === messages[messages.length - 1]
                  ? "var(--current-answer-min-height, 0px)"
                  : undefined,
              }}
              className={`msg ${message.role === "user" ? "user" : "ai"}`}
            >
              <ChatMessage
                message={message}
                loading={loading}
                onRetry={retryMessage}
                onSwapFrame={swapComparisonFrame}
                onDismissSwapError={dismissSwapError}
                setScreenshotModal={setScreenshotModal}
                onTimestampClick={workspace ? undefined : onTimestampClick}
                jobId={jobId}
                accessToken={accessToken}
                onWorkspaceCitation={workspace ? onWorkspaceCitation : undefined}
              />
            </animated.div>
          ))}
        </div>

        {showScrollToBottom && messages.length > 0 && (
          <button
            type="button"
            onClick={scrollToBottom}
            className="chat-scroll-bottom"
            aria-label="Scroll to latest message"
            title="Scroll to latest message"
          >
            <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={2.2} aria-hidden="true">
              <path strokeLinecap="round" strokeLinejoin="round" d="M19 14l-7 7m0 0l-7-7m7 7V3" />
            </svg>
          </button>
        )}
      </div>

      <ChatComposer
        input={input}
        setInput={setInput}
        attachments={attachments}
        onAddAttachments={handleAddAttachments}
        onRemoveAttachment={handleRemoveAttachment}
        loading={loading}
        customInstructions={customInstructions}
        setCustomInstructions={setCustomInstructions}
        onSend={() => sendMessage(input)}
        onStop={stopGeneration}
        hasMessages={messages.length > 0}
        onNewChat={startNewChat}
        chatProviders={chatProviders}
        includeVisuals={includeVisuals}
        setIncludeVisuals={setIncludeVisuals}
        handleReindex={handleReindex}
        reindexing={reindexStatus === "running"}
        messagesContainerRef={messagesContainerRef}
        videoHash={videoHash}
        transcriptSpeakers={transcriptSpeakers}
        workspace={workspace}
      />

      {/* Screenshot Modal with Slideshow */}
      {screenshotModal && (
        <ScreenshotModal
          screenshotModal={screenshotModal}
          setScreenshotModal={setScreenshotModal}
          onTimestampClick={onTimestampClick}
        />
      )}
    </div>
  );
};

export const ChatPanel = memo(ChatPanelInner);
