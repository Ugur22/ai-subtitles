// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { APIKeysTab } from "./APIKeysTab";

vi.mock("../../hooks/useAPIKeys", () => ({
  useAPIKeys: () => ({
    keys: [],
    addKey: vi.fn(),
    deleteKey: vi.fn(),
    isLoading: false,
  }),
}));

afterEach(() => {
  cleanup();
});

describe("APIKeysTab", () => {
  it("discloses that xAI keys are used for optional upload frame captioning", () => {
    render(<APIKeysTab />);

    expect(screen.getByText(/optional video frame captioning with xAI/i)).toBeTruthy();
    expect(screen.getByText(/grok-4\.3/i)).toBeTruthy();
    expect(screen.getByText(/up to 120 grok-4\.3 calls/i)).toBeTruthy();
  });
});
