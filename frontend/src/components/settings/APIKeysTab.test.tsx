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
  it("discloses optional upload frame captioning across xAI, OpenAI, and Anthropic keys", () => {
    render(<APIKeysTab />);

    expect(screen.getByText(/optional AI scene captions on video uploads \(xAI, OpenAI, or Anthropic\)/i)).toBeTruthy();
    expect(screen.getByText(/up to 120 grok-4\.3 calls/i)).toBeTruthy();
    expect(screen.getByText(/up to 120 gpt-4\.1-mini calls/i)).toBeTruthy();
    expect(screen.getByText(/up to 120 claude-haiku-4-5 calls/i)).toBeTruthy();
  });
});
