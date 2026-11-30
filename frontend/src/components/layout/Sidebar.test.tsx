// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { Sidebar } from "./Sidebar";

beforeAll(() => {
  if (typeof globalThis.ResizeObserver === "undefined") {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
  }
});

const mocks = vi.hoisted(() => ({
  user: {
    display_name: "Ugur",
    email: "ugur@example.com",
    is_admin: true,
  },
  logout: vi.fn(),
  openSettings: vi.fn(),
  activeJobCount: 0,
  setShowJobPanel: vi.fn(),
  theme: "light" as "light" | "dark",
  toggleTheme: vi.fn(),
}));

vi.mock("../../hooks/useAuth", () => ({
  useAuth: () => ({ user: mocks.user, logout: mocks.logout }),
}));
vi.mock("../../hooks/useSettings", () => ({
  useSettings: () => ({ openSettings: mocks.openSettings }),
}));
vi.mock("../../hooks/useJobs", () => ({
  useJobs: () => ({
    activeJobCount: mocks.activeJobCount,
    setShowJobPanel: mocks.setShowJobPanel,
  }),
}));
vi.mock("../../hooks/useTheme", () => ({
  useTheme: () => ({ theme: mocks.theme, toggleTheme: mocks.toggleTheme }),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  mocks.activeJobCount = 0;
  mocks.user = { display_name: "Ugur", email: "ugur@example.com", is_admin: true };
  mocks.theme = "light";
});

describe("Sidebar", () => {
  it("renders the slim icon rail with active route state and job badge", () => {
    mocks.activeJobCount = 3;
    render(
      <MemoryRouter initialEntries={["/?job=123"]}>
        <Sidebar />
      </MemoryRouter>,
    );

    const videosLink = screen.getByRole("link", { name: "All videos" });
    expect(videosLink.getAttribute("aria-current")).toBe("page");

    const jobsBtn = screen.getByRole("button", { name: "Jobs (3 active)" });
    expect(jobsBtn.textContent).toBe("3");
    fireEvent.click(jobsBtn);
    expect(mocks.setShowJobPanel).toHaveBeenCalledWith(true);

    expect(screen.getByRole("link", { name: "Admin" })).toBeTruthy();
  });

  it("caps job badge at 9+ and omits admin for non-admin users", () => {
    mocks.activeJobCount = 12;
    mocks.user = { display_name: "Guest", email: "guest@example.com", is_admin: false };

    render(
      <MemoryRouter initialEntries={["/"]}>
        <Sidebar />
      </MemoryRouter>,
    );

    expect(screen.getByRole("button", { name: "Jobs (12 active)" }).textContent).toBe("9+");
    expect(screen.queryByRole("link", { name: "Admin" })).toBeNull();
  });

  it("wires settings, theme toggle, and account menu actions", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <Sidebar />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    expect(mocks.openSettings).toHaveBeenCalledWith();

    fireEvent.click(screen.getByRole("button", { name: "Switch to dark mode" }));
    expect(mocks.toggleTheme).toHaveBeenCalledTimes(1);

    const accountBtn = screen.getByRole("button", { name: "Account menu" });
    fireEvent.keyDown(accountBtn, { key: "Enter" });
    expect(await screen.findByText("ugur@example.com")).toBeTruthy();

    fireEvent.click(await screen.findByRole("menuitem", { name: "Profile" }));
    expect(mocks.openSettings).toHaveBeenCalledWith("profile");

    fireEvent.keyDown(accountBtn, { key: "Enter" });
    fireEvent.click(await screen.findByRole("menuitem", { name: "Sign out" }));
    expect(mocks.logout).toHaveBeenCalledTimes(1);
  });
});
