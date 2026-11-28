import { afterEach, describe, expect, it, vi } from "vitest";

const order: string[] = [];

vi.mock("./index.css", () => ({}));
vi.mock("./App.tsx", () => ({ default: () => null }));
vi.mock("./hooks/useJobStorage", () => ({
  purgeStoredShareTokens: () => order.push("purge"),
}));
vi.mock("react-dom/client", () => ({
  createRoot: () => ({ render: () => order.push("render") }),
}));

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("main", () => {
  // Hooks read localStorage while rendering, so a purge in an effect would come too late.
  it("purges stored share tokens before the first render", async () => {
    vi.stubGlobal("document", { getElementById: () => ({}) });

    await import("./main");

    expect(order).toEqual(["purge", "render"]);
  });
});
