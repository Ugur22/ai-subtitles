// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AssistantMessageContent } from "./AssistantMessageContent";
import type { Source } from "./types";

const sources: Source[] = [{
  start_time: "00:12:30", end_time: "00:12:45", start: 750, end: 765, speaker: "A", type: "text",
  video_hash: "h2", job_id: "j2", filename: "quarterly-planning-review-2024.mp4", video_label: "V2",
}];

afterEach(cleanup);

function renderWorkspace(content: string, onCitation = vi.fn()) {
  render(<AssistantMessageContent content={content} role="assistant" workspace={{ sources, onCitation }} />);
  return onCitation;
}

describe("workspace citations in markdown", () => {
  it("renders a resolved citation as a chip with a truncated filename and opens the source", () => {
    const onCitation = renderWorkspace("Said here [V2 00:12:30 - 00:12:45].");
    const chip = screen.getByRole("button");
    expect(chip.textContent).toBe("quarterly-planning-revi… 00:12:30 - 00:12:45");
    fireEvent.click(chip);
    expect(onCitation).toHaveBeenCalledWith(sources[0], 750);
  });

  it("leaves an unresolvable label as plain text", () => {
    renderWorkspace("Said here [V9 00:12:30].");
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText(/\[V9 00:12:30\]/)).toBeTruthy();
  });

  it("does not make a bare timestamp clickable", () => {
    renderWorkspace("Said here [00:12:30].");
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText(/\[00:12:30\]/)).toBeTruthy();
  });

  it("renders links as plain text in workspace scope", () => {
    renderWorkspace("See [docs](https://example.com/x).");
    expect(document.querySelector("a")).toBeNull();
    expect(screen.getByText(/docs/)).toBeTruthy();
  });
});

describe("assistant markdown safety", () => {
  it.each([true, false])("never renders an img element (workspace: %s)", (isWorkspace) => {
    const content = "Look ![chart alt](https://evil.example/pixel.png) here";
    render(
      <AssistantMessageContent
        content={content}
        role="assistant"
        workspace={isWorkspace ? { sources, onCitation: vi.fn() } : undefined}
      />,
    );
    expect(document.querySelector("img")).toBeNull();
    expect(screen.getByText(/chart alt/)).toBeTruthy();
  });

  it("keeps http(s) links in video scope but not other schemes", () => {
    render(<AssistantMessageContent content="[ok](https://example.com) and [bad](javascript:alert(1))" role="assistant" />);
    const anchors = [...document.querySelectorAll("a")];
    expect(anchors.map((a) => a.getAttribute("href"))).toEqual(["https://example.com"]);
    expect(screen.getByText(/bad/)).toBeTruthy();
  });

  it("keeps plain timestamps clickable in video scope", () => {
    render(<AssistantMessageContent content="At [00:01:00]." role="assistant" onTimestampClick={() => {}} />);
    expect(screen.getByRole("button").textContent).toBe("00:01:00");
  });
});
