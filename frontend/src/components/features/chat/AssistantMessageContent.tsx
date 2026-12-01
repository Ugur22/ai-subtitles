import { useMemo } from "react";
import ReactMarkdown from "react-markdown";
import { Disclosure, DisclosureButton, DisclosurePanel } from "@headlessui/react";
import { PersonComparisonSection } from "./PersonComparisonSection";
import { splitIntoSections } from "./answerSections";
import { buildMarkdownComponents, getSectionIcon } from "./markdown";
import type { PersonComparisonData, Source, SwapState, TimelineFrame } from "./types";

const StreamingCursor: React.FC = () => (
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
);

export const AssistantMessageContent: React.FC<{
  content: string;
  role: "user" | "assistant";
  isStreaming?: boolean;
  onTimestampClick?: (ts: string) => void;
  onOpenScreenshots?: (sources: Source[], index: number) => void;
  swap?: SwapState;
  onSwapFrame?: (meta: PersonComparisonData, frame: TimelineFrame, target: "a" | "b") => void;
  onDismissSwapError?: () => void;
}> = ({
  content,
  role,
  isStreaming = false,
  onTimestampClick,
  onOpenScreenshots,
  swap,
  onSwapFrame,
  onDismissSwapError,
}) => {
  const components = useMemo(
    () => buildMarkdownComponents(onTimestampClick),
    [onTimestampClick],
  );

  const sections = useMemo(() => {
    const raw = splitIntoSections(content, { isStreaming });
    const hasDirectAnswer = raw.some((s) =>
      s.heading.toLowerCase().includes("direct answer"),
    );
    if (hasDirectAnswer) return raw;
    const firstProseIdx = raw.findIndex(
      (s) => !s.heading && s.body.trim().length > 0,
    );
    if (firstProseIdx === -1) return raw;
    return raw.map((s, i) =>
      i === firstProseIdx ? { ...s, heading: "Direct answer" } : s,
    );
  }, [content, isStreaming]);

  if (role === "user") {
    return (
      <div className="whitespace-pre-wrap break-words leading-relaxed">
        {content}
      </div>
    );
  }

  const hasMultipleSections = sections.filter((s) => s.heading).length >= 2;
  const directAnswerIdx = sections.findIndex((s) =>
    s.heading.toLowerCase().includes("direct answer"),
  );
  // Collapse secondary sections consistently as soon as they appear (instead of
  // flipping on a character-length threshold mid-stream, which caused sections
  // to snap shut while typing or right as generation finished).
  const shouldCollapseSecondary = hasMultipleSections && directAnswerIdx !== -1;

  return (
    <div className="space-y-1">
      {sections.map((section, idx) => {
        const isLastSection = idx === sections.length - 1;
        const isSectionStreaming = isStreaming && isLastSection;
        const isDirectAnswer = idx === directAnswerIdx;
        const isPreHeading = !section.heading;
        const shouldStartCollapsed =
          shouldCollapseSecondary && !isDirectAnswer && !isPreHeading;
        const isPersonComparison = section.heading
          .toLowerCase()
          .includes("person comparison");

        if (isPersonComparison) {
          return (
            <PersonComparisonSection
              key={idx}
              body={section.body}
              components={components}
              onTimestampClick={onTimestampClick}
              onOpenScreenshots={onOpenScreenshots}
              swap={swap}
              onSwapFrame={onSwapFrame}
              onDismissSwapError={onDismissSwapError}
            />
          );
        }

        if (isDirectAnswer) {
          return (
            <div key={idx} className={hasMultipleSections ? "my-1.5" : undefined}>
              {hasMultipleSections && (
                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider" style={{ color: "var(--accent)" }}>
                  Direct answer
                </div>
              )}
              <div className="prose prose-sm max-w-none">
                <ReactMarkdown components={components}>
                  {section.body}
                </ReactMarkdown>
                {isSectionStreaming && <StreamingCursor />}
              </div>
            </div>
          );
        }

        if (isPreHeading) {
          if (!section.body) return null;
          return (
            <div key={idx} className="prose prose-sm max-w-none">
              <ReactMarkdown components={components}>
                {section.body}
              </ReactMarkdown>
              {isSectionStreaming && <StreamingCursor />}
            </div>
          );
        }

        if (shouldStartCollapsed) {
          return (
            <Disclosure key={idx} defaultOpen={false}>
              {({ open }) => (
                <div className="border-b last:border-b-0" style={{ borderColor: "var(--border-subtle)" }}>
                  <DisclosureButton className="flex items-center gap-2 w-full text-left py-2 group">
                    <svg
                      className={`w-4 h-4 shrink-0 transition-transform duration-150 ${open ? "rotate-90" : ""}`}
                      style={{ color: "var(--text-tertiary)" }}
                      fill="none"
                      stroke="currentColor"
                      viewBox="0 0 24 24"
                    >
                      <path
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        strokeWidth={2}
                        d="M9 5l7 7-7 7"
                      />
                    </svg>
                    {getSectionIcon(section.heading)}
                    <span
                      className="text-sm font-medium transition-colors"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      {section.heading}
                    </span>
                    {isSectionStreaming && (
                      <span
                        className="ml-auto inline-flex items-center gap-1.5 text-[11px]"
                        style={{ color: "var(--text-tertiary)" }}
                        aria-live="polite"
                      >
                        <span
                          aria-hidden="true"
                          className="w-1.5 h-1.5 rounded-full animate-pulse"
                          style={{ background: "var(--accent)" }}
                        />
                        Writing…
                      </span>
                    )}
                  </DisclosureButton>
                  <DisclosurePanel className="pb-2 pl-6">
                    <div className="prose prose-sm max-w-none">
                      <ReactMarkdown components={components}>
                        {section.body}
                      </ReactMarkdown>
                      {isSectionStreaming && <StreamingCursor />}
                    </div>
                  </DisclosurePanel>
                </div>
              )}
            </Disclosure>
          );
        }

        return (
          <div key={idx} className="prose prose-sm max-w-none">
            <ReactMarkdown components={components}>
              {`## ${section.heading}\n\n${section.body}`}
            </ReactMarkdown>
            {isSectionStreaming && <StreamingCursor />}
          </div>
        );
      })}
    </div>
  );
};
