// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { APIKeysTab } from "./APIKeysTab";
import type { APIKey } from "../../services/keys";

const hook = vi.hoisted(() => ({
  keys: [] as APIKey[],
  testKey: vi.fn(),
}));

vi.mock("../../hooks/useAPIKeys", () => ({
  useAPIKeys: () => ({
    keys: hook.keys,
    addKey: vi.fn(),
    deleteKey: vi.fn(),
    testKey: hook.testKey,
    isLoading: false,
  }),
}));

afterEach(() => {
  cleanup();
  hook.keys = [];
  hook.testKey.mockReset();
});

const savedKey = (overrides: Partial<APIKey>): APIKey => ({
  id: "k1",
  provider: "xai",
  key_suffix: "1234",
  is_valid: true,
  validation_error: null,
  validated_at: null,
  created_at: "2026-12-01T00:00:00Z",
  ...overrides,
});

describe("APIKeysTab", () => {
  it("discloses optional upload frame captioning across xAI, OpenAI, and Anthropic keys", () => {
    render(<APIKeysTab />);

    expect(screen.getByText(/optional AI scene captions on video uploads \(xAI, OpenAI, or Anthropic\)/i)).toBeTruthy();
    expect(screen.getByText(/up to 120 grok-4\.3 calls/i)).toBeTruthy();
    expect(screen.getByText(/up to 120 gpt-4\.1-mini calls/i)).toBeTruthy();
    expect(screen.getByText(/up to 120 claude-haiku-4-5 calls/i)).toBeTruthy();
  });

  it("offers a re-test only for a refused key, after the user tops up", () => {
    hook.keys = [
      savedKey({ provider: "xai", is_valid: false, validation_error: "Out of credits or over the billing quota." }),
      savedKey({ id: "k2", provider: "openai", is_valid: true }),
    ];
    render(<APIKeysTab />);

    const retest = screen.getAllByRole("button", { name: "Re-test key" });
    expect(retest).toHaveLength(1);
    fireEvent.click(retest[0]);
    expect(hook.testKey).toHaveBeenCalledWith("xai");
  });
});
