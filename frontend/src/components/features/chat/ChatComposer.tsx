import { useEffect, useRef, useState } from "react";
import type { RefObject } from "react";
import { isEditableTarget } from "../../../utils/dom";
import { PROVIDER_LABELS, VISION_SUPPORTED_PROVIDERS } from "./chatSettings";
import { ChatSettingsPanel } from "./ChatSettingsPanel";
import type { ChatProvidersState } from "./hooks/useChatProviders";
import { useSpeakerMentions } from "./hooks/useSpeakerMentions";
import { CHAT_IMAGE_ACCEPT_ATTR, MAX_CHAT_IMAGES } from "./imageAttachments";
import { getMentionContext } from "./mentions";
import type { ChatImageAttachment } from "./types";

type ActivePopover = "settings" | "instructions" | null;

interface ChatComposerProps {
  input: string;
  setInput: (value: string) => void;
  attachments: ChatImageAttachment[];
  onAddAttachments: (files: FileList | File[]) => void;
  onRemoveAttachment: (id: string) => void;
  loading: boolean;
  customInstructions: string;
  setCustomInstructions: (value: string) => void;
  onSend: () => void;
  onStop: () => void;
  hasMessages: boolean;
  onNewChat: () => void;
  chatProviders: ChatProvidersState;
  includeVisuals: boolean;
  setIncludeVisuals: (value: boolean) => void;
  handleReindex: () => void;
  reindexing: boolean;
  messagesContainerRef: RefObject<HTMLDivElement | null>;
  videoHash: string | null;
  transcriptSpeakers: string[];
  /** Workspace chat is text-only: no images, scene search or speaker mentions. */
  workspace?: boolean;
}

export const ChatComposer: React.FC<ChatComposerProps> = ({
  input,
  setInput,
  attachments,
  onAddAttachments,
  onRemoveAttachment,
  loading,
  customInstructions,
  setCustomInstructions,
  onSend,
  onStop,
  hasMessages,
  onNewChat,
  chatProviders,
  includeVisuals,
  setIncludeVisuals,
  handleReindex,
  reindexing,
  messagesContainerRef,
  videoHash,
  transcriptSpeakers,
  workspace = false,
}) => {
  const [activePopover, setActivePopover] = useState<ActivePopover>(null);
  const [isDragOver, setIsDragOver] = useState(false);
  const composerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const {
    showMentions,
    setShowMentions,
    setMentionFilter,
    mentionIndex,
    setMentionIndex,
    filteredSpeakers,
  } = useSpeakerMentions(workspace ? null : videoHash, workspace ? [] : transcriptSpeakers);

  useEffect(() => {
    if (!activePopover) return;
    const handlePointerDown = (event: MouseEvent) => {
      if (composerRef.current && !composerRef.current.contains(event.target as Node)) {
        setActivePopover(null);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setActivePopover(null);
      }
    };
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [activePopover]);

  useEffect(() => {
    if (!input && inputRef.current) {
      inputRef.current.style.height = "auto";
    }
  }, [input]);

  const togglePopover = (panel: Exclude<ActivePopover, null>) => {
    setShowMentions(false);
    setActivePopover((current) => (current === panel ? null : panel));
  };

  const handleSend = () => {
    if (loading || !input.trim()) return;
    setActivePopover(null);
    onSend();
  };

  const handleInputChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    const messagesContainer = messagesContainerRef.current;
    const previousScrollTop = messagesContainer?.scrollTop ?? 0;
    const wasPinnedToBottom = messagesContainer
      ? messagesContainer.scrollHeight -
          messagesContainer.scrollTop -
          messagesContainer.clientHeight <=
        8
      : false;

    const value = e.target.value;
    setInput(value);
    const cursorPos = e.target.selectionStart || value.length;
    const ctx = workspace ? null : getMentionContext(value, cursorPos);
    if (ctx) {
      setActivePopover(null);
      setShowMentions(true);
      setMentionFilter(ctx.filter);
      setMentionIndex(0);
    } else {
      setShowMentions(false);
    }
    const el = e.target;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 120) + "px";

    if (messagesContainer) {
      requestAnimationFrame(() => {
        if (wasPinnedToBottom) {
          messagesContainer.scrollTop = messagesContainer.scrollHeight;
        } else {
          messagesContainer.scrollTop = previousScrollTop;
        }
      });
    }
  };

  const selectMention = (speaker: string) => {
    const el = inputRef.current;
    const cursorPos = el?.selectionStart || input.length;
    const ctx = getMentionContext(input, cursorPos);
    if (ctx) {
      const before = input.slice(0, ctx.start);
      const after = input.slice(cursorPos);
      const newValue = before + speaker + " " + after;
      setInput(newValue);
      setShowMentions(false);
      setTimeout(() => {
        el?.focus();
        const pos = before.length + speaker.length + 1;
        el?.setSelectionRange(pos, pos);
      }, 0);
    }
  };

  const handleKeyPress = (e: React.KeyboardEvent) => {
    e.stopPropagation();

    if (showMentions && filteredSpeakers.length > 0) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setMentionIndex((i) => Math.min(i + 1, filteredSpeakers.length - 1));
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        setMentionIndex((i) => Math.max(i - 1, 0));
        return;
      }
      if (e.key === "Enter" || e.key === "Tab") {
        e.preventDefault();
        selectMention(filteredSpeakers[mentionIndex]);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setShowMentions(false);
        return;
      }
    }
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handlePaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const items = e.clipboardData?.items;
    if (!items || workspace) return;
    const imageFiles: File[] = [];
    for (const item of Array.from(items)) {
      if (item.kind === "file" && item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (file) imageFiles.push(file);
      }
    }
    if (imageFiles.length > 0) {
      e.preventDefault();
      onAddAttachments(imageFiles);
    }
  };

  const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
    if (!workspace && Array.from(e.dataTransfer.types).includes("Files")) {
      e.preventDefault();
      setIsDragOver(true);
    }
  };

  const handleDragLeave = (e: React.DragEvent<HTMLDivElement>) => {
    if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
      setIsDragOver(false);
    }
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragOver(false);
    if (workspace) return;
    const files = Array.from(e.dataTransfer.files).filter((f) => f.type.startsWith("image/"));
    if (files.length > 0) {
      onAddAttachments(files);
    }
  };

  const modelLabel =
    chatProviders.selectedModel
    || PROVIDER_LABELS[chatProviders.selectedProvider]
    || "Model";
  const hasInstructions = customInstructions.trim().length > 0;
  const supportsVision = VISION_SUPPORTED_PROVIDERS.includes(chatProviders.selectedProvider);
  const atImageLimit = attachments.length >= MAX_CHAT_IMAGES;

  return (
    <div ref={composerRef} className="composer">
      {activePopover === "settings" && (
        <ChatSettingsPanel
          chatProviders={chatProviders}
          includeVisuals={includeVisuals}
          setIncludeVisuals={setIncludeVisuals}
          handleReindex={handleReindex}
          reindexing={reindexing}
          workspace={workspace}
          onClose={() => setActivePopover(null)}
        />
      )}

      {activePopover === "instructions" && (
        <div className="composer-popover" role="dialog" aria-label="Custom instructions">
          <div className="composer-popover-head">
            <span>Custom instructions</span>
            <div className="flex items-center gap-1.5">
              {hasInstructions && (
                <button
                  type="button"
                  onClick={() => setCustomInstructions("")}
                  disabled={loading}
                  className="text-xs px-1.5 py-0.5 rounded transition-colors"
                  style={{ color: "var(--text-tertiary)" }}
                >
                  Clear
                </button>
              )}
              <button
                type="button"
                onClick={() => setActivePopover(null)}
                className="composer-popover-close"
                aria-label="Close custom instructions"
              >
                <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>
          </div>

          <textarea
            value={customInstructions}
            onChange={(e) => setCustomInstructions(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.stopPropagation();
                setActivePopover(null);
                return;
              }
              if (isEditableTarget(e.target)) e.stopPropagation();
            }}
            onKeyUp={(e) => e.stopPropagation()}
            onKeyPress={(e) => e.stopPropagation()}
            placeholder="e.g. respond in Spanish, keep it brief, focus on technical details"
            className="input-base w-full px-2.5 py-2 resize-none text-xs"
            rows={3}
            disabled={loading}
            autoFocus
          />
          <p className="mt-1.5 text-[11px]" style={{ color: "var(--text-tertiary)" }}>
            Applied to all questions in this chat.
          </p>
        </div>
      )}

      <div className="relative">
        {showMentions && filteredSpeakers.length > 0 && (
          <div className="absolute bottom-full mb-1.5 left-0 w-64 rounded-lg shadow-lg max-h-48 overflow-y-auto z-50 border" style={{ background: "var(--bg-overlay)", borderColor: "var(--border-default)" }}>
            {filteredSpeakers.map((speaker, i) => (
              <button
                key={speaker}
                type="button"
                className="w-full text-left px-3 py-2 text-sm transition-colors"
                style={
                  i === mentionIndex
                    ? { background: "var(--accent-dim)", color: "var(--accent)" }
                    : { color: "var(--text-primary)" }
                }
                onMouseDown={(e) => {
                  e.preventDefault();
                  selectMention(speaker);
                }}
              >
                <span className="mr-1" style={{ color: "var(--text-tertiary)" }}>@</span>
                {speaker}
              </button>
            ))}
          </div>
        )}

        <div
          className={`composer-box ${isDragOver ? "is-drag-over" : ""}`}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept={CHAT_IMAGE_ACCEPT_ATTR}
            multiple
            className="hidden"
            aria-label="Upload reference images"
            onChange={(e) => {
              if (e.target.files && e.target.files.length > 0) {
                onAddAttachments(e.target.files);
              }
              e.target.value = "";
            }}
          />
          {!workspace && attachments.length > 0 && (
            <div className="composer-attachments" aria-label="Attached images">
              {attachments.map((att) => (
                <div key={att.id} className="composer-attachment-thumb" title={att.name}>
                  <img src={att.dataUrl} alt={att.name} />
                  <button
                    type="button"
                    onClick={() => onRemoveAttachment(att.id)}
                    className="composer-attachment-remove"
                    aria-label={`Remove ${att.name}`}
                    title={`Remove ${att.name}`}
                  >
                    <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={2.5} aria-hidden="true">
                      <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                    </svg>
                  </button>
                </div>
              ))}
            </div>
          )}
          <textarea
            ref={inputRef}
            rows={1}
            value={input}
            onChange={handleInputChange}
            onKeyDown={handleKeyPress}
            onPaste={handlePaste}
            onKeyUp={(e) => e.stopPropagation()}
            onKeyPress={(e) => e.stopPropagation()}
            placeholder={
              loading
                ? "Draft your next question…"
                : workspace
                ? "Ask across all your videos…"
                : attachments.length > 0
                  ? "Ask about these images and the video…"
                  : "Ask about this video… (@ speaker)"
            }
          />
          <div className="composer-row">
            <div className="composer-tools">
              {!workspace && (
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                disabled={loading || atImageLimit}
                className={`composer-tool ${attachments.length > 0 ? "is-active" : ""}`}
                aria-label={atImageLimit ? `Maximum ${MAX_CHAT_IMAGES} images attached` : "Attach image"}
                title={
                  atImageLimit
                    ? `Up to ${MAX_CHAT_IMAGES} images per message`
                    : `Attach image as extra context (${attachments.length}/${MAX_CHAT_IMAGES})`
                }
              >
                <svg className="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={1.8} aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z" />
                </svg>
                <span className="composer-tool-label">
                  {attachments.length > 0 ? `Images (${attachments.length})` : "Image"}
                </span>
              </button>
              )}

              <button
                type="button"
                onClick={() => togglePopover("settings")}
                className={`composer-tool composer-tool-model ${activePopover === "settings" ? "is-open" : ""}`}
                aria-expanded={activePopover === "settings"}
                aria-label="Model & search settings"
                title={`Model & search settings (${modelLabel})`}
              >
                <svg className="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={1.8} aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M12 6V4m0 2a2 2 0 100 4m0-4a2 2 0 110 4m-6 8a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4m6 6v10m6-2a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4" />
                </svg>
                <span className="truncate">{modelLabel}</span>
              </button>

              {!workspace && supportsVision && (
                <button
                  type="button"
                  onClick={() => setIncludeVisuals(!includeVisuals)}
                  className={`composer-tool ${includeVisuals ? "is-active" : ""}`}
                  aria-pressed={includeVisuals}
                  aria-label={includeVisuals ? "Disable scene search" : "Enable scene search"}
                  title={includeVisuals ? "Scene search: On (click to turn off)" : "Scene search: Off (click to turn on)"}
                >
                  <svg className="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={1.8} aria-hidden="true">
                    {includeVisuals ? (
                      <path
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        d="M15 12a3 3 0 11-6 0 3 3 0 016 0z M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"
                      />
                    ) : (
                      <path
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.88 9.88l-3.29-3.29m7.532 7.532l3.29 3.29M3 3l3.59 3.59m0 0A9.953 9.953 0 0112 5c4.478 0 8.268 2.943 9.543 7a10.025 10.025 0 01-4.132 5.411m0 0L21 21"
                      />
                    )}
                  </svg>
                  <span className="composer-tool-label">Scenes</span>
                </button>
              )}

              <button
                type="button"
                onClick={() => togglePopover("instructions")}
                className={`composer-tool ${activePopover === "instructions" ? "is-open" : ""} ${hasInstructions ? "is-active" : ""}`}
                aria-expanded={activePopover === "instructions"}
                aria-label="Toggle custom instructions"
                title={hasInstructions ? "Custom instructions (active)" : "Custom instructions"}
              >
                <svg className="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={1.8} aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                </svg>
                <span className="composer-tool-label">Instructions</span>
                {hasInstructions && <span className="composer-tool-dot" aria-hidden="true" />}
              </button>

              {hasMessages && (
                <button
                  type="button"
                  onClick={() => {
                    setActivePopover(null);
                    onNewChat();
                  }}
                  className="composer-tool"
                  aria-label="Start a new chat"
                  title="Start a new chat"
                >
                  <svg className="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={2} aria-hidden="true">
                    <path strokeLinecap="round" strokeLinejoin="round" d="M12 5v14M5 12h14" />
                  </svg>
                  <span>New</span>
                </button>
              )}
            </div>

            {loading ? (
              <button
                type="button"
                onClick={onStop}
                className="send-btn is-stop"
                aria-label="Stop generating"
                title="Stop generating"
              >
                <svg fill="currentColor" viewBox="0 0 16 16" aria-hidden="true">
                  <rect x="4" y="4" width="8" height="8" rx="1.5" />
                </svg>
              </button>
            ) : (
              <button
                type="button"
                onClick={handleSend}
                disabled={!input.trim()}
                className="send-btn"
                aria-label="Send"
                title="Send message (Enter)"
              >
                <svg fill="none" stroke="currentColor" viewBox="0 0 24 24" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M12 19V5m0 0l-7 7m7-7l7 7" />
                </svg>
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
