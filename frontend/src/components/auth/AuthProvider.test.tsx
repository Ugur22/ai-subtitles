// @vitest-environment jsdom
import { act, cleanup, render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAuth, type AuthContextType } from "../../hooks/useAuth";
import { JOBS_CACHE_KEY } from "../../hooks/useJobStorage";
import * as authService from "../../services/auth";
import type { User } from "../../services/auth";
import { AuthProvider } from "./AuthProvider";

vi.mock("react-hot-toast", () => ({ default: { success: vi.fn(), error: vi.fn() } }));
vi.mock("../../services/auth", () => ({
  getCurrentUser: vi.fn(),
  login: vi.fn(),
  logout: vi.fn(),
  register: vi.fn(),
  verifyEmail: vi.fn(),
}));

const userA = { id: "user-a", email: "a@example.test" } as User;
const unauthorized = Object.assign(new Error("unauthorized"), { status: 401 });

async function renderAuth() {
  const auth: { current: AuthContextType | null } = { current: null };
  const Probe = () => {
    auth.current = useAuth();
    return null;
  };
  render(
    <AuthProvider>
      <Probe />
    </AuthProvider>,
  );
  await waitFor(() => expect(auth.current?.isLoading).toBe(false));
  return auth as { current: AuthContextType };
}

const TOKENS_KEY = "ai-subs-jobs";

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem(JOBS_CACHE_KEY, JSON.stringify([{ job_id: "previous-users-job" }]));
  localStorage.setItem(TOKENS_KEY, JSON.stringify([{ job_id: "previous-users-job", access_token: "tok-previous" }]));
});

const nothingOfThePreviousUser = () => {
  expect(localStorage.getItem(JOBS_CACHE_KEY)).toBeNull();
  expect(localStorage.getItem(TOKENS_KEY) ?? "").not.toContain("previous-users-job");
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("AuthProvider job cache", () => {
  // The cache paints the job list before the server answers; a stale one
  // would show the previous user's jobs on a shared browser.
  it("clears the cached job list before logging in", async () => {
    vi.mocked(authService.getCurrentUser).mockRejectedValueOnce(unauthorized).mockResolvedValue(userA);
    let cacheDuringLogin: string | null = "not called";
    vi.mocked(authService.login).mockImplementation(async () => {
      cacheDuringLogin = localStorage.getItem(JOBS_CACHE_KEY);
      return {} as Awaited<ReturnType<typeof authService.login>>;
    });
    const auth = await renderAuth();

    await act(() => auth.current.login("a@example.test", "pw"));

    expect(cacheDuringLogin).toBeNull();
    expect(auth.current.user).toEqual(userA);
    nothingOfThePreviousUser();
  });

  it("clears the cached job list even when the login fails", async () => {
    vi.mocked(authService.getCurrentUser).mockRejectedValue(unauthorized);
    vi.mocked(authService.login).mockRejectedValue(new Error("Invalid credentials"));
    const auth = await renderAuth();

    await act(async () => {
      await expect(auth.current.login("a@example.test", "wrong")).rejects.toThrow("Invalid credentials");
    });

    nothingOfThePreviousUser();
  });

  it("clears the cached job list and the user on logout", async () => {
    vi.mocked(authService.getCurrentUser).mockResolvedValue(userA);
    vi.mocked(authService.logout).mockResolvedValue(undefined);
    const auth = await renderAuth();
    expect(auth.current.user).toEqual(userA);

    await act(() => auth.current.logout());

    nothingOfThePreviousUser();
    expect(auth.current.user).toBeNull();
    expect(auth.current.isAuthenticated).toBe(false);
  });
});

describe("AuthProvider stored jobs", () => {
  it("clears this browser's jobs even when the logout request fails", async () => {
    vi.mocked(authService.getCurrentUser).mockResolvedValue(userA);
    vi.mocked(authService.logout).mockRejectedValue(new Error("network"));
    const auth = await renderAuth();

    await act(() => auth.current.logout());

    nothingOfThePreviousUser();
  });
});

describe("AuthProvider session check", () => {
  it("treats a 401 as signed out without retrying", async () => {
    vi.mocked(authService.getCurrentUser).mockRejectedValue(unauthorized);
    const auth = await renderAuth();

    expect(auth.current.user).toBeNull();
    expect(authService.getCurrentUser).toHaveBeenCalledTimes(1);
  });

  it("skips /api/auth/me on mount for fresh visitors with no session hint", async () => {
    localStorage.clear();
    const auth = await renderAuth();

    expect(auth.current.user).toBeNull();
    expect(auth.current.isAuthenticated).toBe(false);
    expect(authService.getCurrentUser).not.toHaveBeenCalled();
  });
});
