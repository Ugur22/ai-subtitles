// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AssistantMessageContent } from "./AssistantMessageContent";

describe("AssistantMessageContent streaming disclosures", () => {
  it("renders secondary sections collapsed from the start while streaming without snapping at completion", () => {
    const partial = "## Direct Answer\nShort direct answer.\n## Key Analysis\n- First point";
    const { rerender } = render(
      <AssistantMessageContent content={partial} role="assistant" isStreaming />,
    );

    // Direct answer is visible immediately.
    expect(screen.getByText("Short direct answer.")).toBeTruthy();

    // Key Analysis starts collapsed as a disclosure button even before 1500 chars,
    // with an active Writing indicator while streaming.
    const keyAnalysisBtn = screen.getByRole("button", { name: /Key Analysis/i });
    expect(keyAnalysisBtn.getAttribute("aria-expanded")).toBe("false");
    expect(screen.getByText("Writing…")).toBeTruthy();
    expect(screen.queryByText("First point")).toBeNull();

    // User opens Key Analysis while still streaming; it should stay open after streaming ends.
    fireEvent.click(keyAnalysisBtn);
    expect(keyAnalysisBtn.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByText("First point")).toBeTruthy();

    const completed = `${partial}\n- Second point\n## Visual Observations\n- Sees a chart`;
    rerender(
      <AssistantMessageContent content={completed} role="assistant" isStreaming={false} />,
    );

    expect(screen.queryByText("Writing…")).toBeNull();
    expect(screen.getByRole("button", { name: /Key Analysis/i }).getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByText("Second point")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Visual Observations/i }).getAttribute("aria-expanded")).toBe("false");
  });
});
