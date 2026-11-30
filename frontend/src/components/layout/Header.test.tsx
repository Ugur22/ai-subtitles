// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { Header } from "./Header";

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
    display_name: "Ugur Ertas",
    email: "ugur@example.com",
    is_admin: true,
  },
  logout: vi.fn(),
  openSettings: vi.fn(),
  theme: "light" as "light" | "dark",
  toggleTheme: vi.fn(),
}));

vi.mock("../../hooks/useAuth", () => ({
  useAuth: () => ({ user: mocks.user, logout: mocks.logout }),
}));
vi.mock("../../hooks/useSettings", () => ({
  useSettings: () => ({ openSettings: mocks.openSettings }),
}));
vi.mock("../../hooks/useTheme", () => ({
  useTheme: () => ({ theme: mocks.theme, toggleTheme: mocks.toggleTheme }),
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  mocks.theme = "light";
});

describe("Header", () => {
  it("renders breadcrumbs and wires settings, theme toggle, and account menu actions", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <Header />
      </MemoryRouter>,
    );

    expect(screen.getByRole("navigation", { name: "Breadcrumb" }).textContent).toContain("New transcription");

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    expect(mocks.openSettings).toHaveBeenCalledWith();

    fireEvent.click(screen.getByRole("button", { name: "Switch to dark mode" }));
    expect(mocks.toggleTheme).toHaveBeenCalledTimes(1);

    const accountBtn = screen.getByRole("button", { name: "Account menu" });
    expect(accountBtn.textContent).toBe("UE");
    fireEvent.keyDown(accountBtn, { key: "Enter" });
    expect(await screen.findByText("ugur@example.com")).toBeTruthy();

    fireEvent.click(await screen.findByRole("menuitem", { name: "Profile" }));
    expect(mocks.openSettings).toHaveBeenCalledWith("profile");

    fireEvent.keyDown(accountBtn, { key: "Enter" });
    fireEvent.click(await screen.findByRole("menuitem", { name: "Sign out" }));
    expect(mocks.logout).toHaveBeenCalledTimes(1);
  });
});
