// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Sidebar } from "./Sidebar";

const mocks = vi.hoisted(() => ({
  user: {
    display_name: "Ugur",
    email: "ugur@example.com",
    is_admin: true,
  },
  activeJobCount: 0,
  setShowJobPanel: vi.fn(),
}));

vi.mock("../../hooks/useAuth", () => ({
  useAuth: () => ({ user: mocks.user }),
}));
vi.mock("../../hooks/useJobs", () => ({
  useJobs: () => ({
    activeJobCount: mocks.activeJobCount,
    setShowJobPanel: mocks.setShowJobPanel,
  }),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  mocks.activeJobCount = 0;
  mocks.user = { display_name: "Ugur", email: "ugur@example.com", is_admin: true };
});

describe("Sidebar", () => {
  it("renders expanded navigation with active route state and job badge", () => {
    mocks.activeJobCount = 3;
    render(
      <MemoryRouter initialEntries={["/?job=123"]}>
        <Sidebar />
      </MemoryRouter>,
    );

    const videosLink = screen.getByRole("link", { name: "All videos" });
    expect(videosLink.getAttribute("aria-current")).toBe("page");
    expect(videosLink.textContent).toContain("All videos");

    const jobsBtn = screen.getByRole("button", { name: "Jobs (3 active)" });
    expect(jobsBtn.textContent).toContain("3");
    fireEvent.click(jobsBtn);
    expect(mocks.setShowJobPanel).toHaveBeenCalledWith(true);

    expect(screen.getByRole("link", { name: "Admin" })).toBeTruthy();
  });

  it("toggles between expanded (icon + text) and collapsed (icons only) states", () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <Sidebar />
      </MemoryRouter>,
    );

    const sidebar = screen.getByLabelText("Primary navigation");
    expect(sidebar.getAttribute("data-collapsed")).toBe("false");

    const collapseBtn = screen.getByRole("button", { name: "Collapse sidebar" });
    expect(collapseBtn.getAttribute("aria-expanded")).toBe("true");

    fireEvent.click(collapseBtn);

    expect(sidebar.getAttribute("data-collapsed")).toBe("true");
    const expandBtn = screen.getByRole("button", { name: "Expand sidebar" });
    expect(expandBtn.getAttribute("aria-expanded")).toBe("false");
    expect(screen.getByRole("link", { name: "All videos" }).textContent).toBe("");
  });

  it("caps job badge at 9+ and omits admin for non-admin users", () => {
    mocks.activeJobCount = 12;
    mocks.user = { display_name: "Guest", email: "guest@example.com", is_admin: false };

    render(
      <MemoryRouter initialEntries={["/"]}>
        <Sidebar />
      </MemoryRouter>,
    );

    expect(screen.getByRole("button", { name: "Jobs (12 active)" }).textContent).toContain("9+");
    expect(screen.queryByRole("link", { name: "Admin" })).toBeNull();
  });
});
