// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { ChipPanel, SEARCH_ICON } from "./ChipPanel";

describe("ChipPanel", () => {
  afterEach(cleanup);

  it("lists each chip as text under its heading", () => {
    render(<ChipPanel iconPath={SEARCH_ICON} heading="Looked at:" chips={[
      "Reading transcript 00:01:00-00:02:00",
      'Searching transcript: "<b>why</b>"',
    ]} />);
    const list = screen.getByRole("list", { name: "Looked at:" });
    expect(list.querySelectorAll("li")).toHaveLength(2);
    expect(screen.getByText('Searching transcript: "<b>why</b>"')).toBeTruthy();
    expect(document.querySelector("b")).toBeNull();
  });

  it("shows the fallback when there are no chips", () => {
    render(<ChipPanel iconPath={SEARCH_ICON} heading="Searched scenes:" chips={[]} fallback={<span>"a red car"</span>} />);
    expect(screen.queryByRole("list")).toBeNull();
    expect(screen.getByText('"a red car"')).toBeTruthy();
  });
});
