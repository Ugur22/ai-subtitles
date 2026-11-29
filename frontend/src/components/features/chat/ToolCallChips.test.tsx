// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ToolCallChips } from "./ToolCallChips";

describe("ToolCallChips", () => {
  it("shows each lookup's label as text", () => {
    render(<ToolCallChips calls={[
      { name: "read_transcript", label: "Reading transcript 00:01:00-00:02:00" },
      { name: "search_transcript", label: 'Searching transcript: "<b>why</b>"' },
    ]} />);
    expect(screen.getByText("Looked at:")).toBeTruthy();
    expect(screen.getByText("Reading transcript 00:01:00-00:02:00")).toBeTruthy();
    expect(screen.getByText('Searching transcript: "<b>why</b>"')).toBeTruthy();
    expect(document.querySelector("b")).toBeNull();
    expect(screen.getByRole("list", { name: "Looked at:" }).querySelectorAll("li")).toHaveLength(2);
  });
});
