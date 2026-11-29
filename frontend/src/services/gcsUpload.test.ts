// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { API_BASE_URL } from "../config";
import { shouldSendUploadCredentials, uploadMedia } from "./gcsUpload";

const GCS_URL = "https://storage.googleapis.com/ai-subs-uploads/uploads/user-a/intent/talk.mp4?X-Goog-Signature=abc";
const LOCAL_URL = `${API_BASE_URL}/api/upload/local/intent-1`;

describe("shouldSendUploadCredentials", () => {
  const api = "https://api.example.test";
  const page = "https://app.example.test";

  it("sends the session cookie only to the API's own local upload endpoint", () => {
    expect(shouldSendUploadCredentials(`${api}/api/upload/local/intent-1`, api, page)).toBe(true);
  });

  it("never sends it to a signed storage URL", () => {
    expect(shouldSendUploadCredentials(GCS_URL, api, page)).toBe(false);
  });

  it("never sends it to another API path or another origin with the same path", () => {
    expect(shouldSendUploadCredentials(`${api}/api/jobs`, api, page)).toBe(false);
    expect(shouldSendUploadCredentials("https://evil.example.test/api/upload/local/x", api, page)).toBe(false);
  });

  it("uses the page's origin when the API is served same-origin", () => {
    expect(shouldSendUploadCredentials("/api/upload/local/intent-1", "", page)).toBe(true);
    expect(shouldSendUploadCredentials(GCS_URL, "", page)).toBe(false);
  });

  it("refuses a URL it cannot parse", () => {
    expect(shouldSendUploadCredentials("http://[not-a-host", api, page)).toBe(false);
  });
});

class FakeXhr {
  static last: FakeXhr | null = null;
  withCredentials = false;
  status = 0;
  responseText = "";
  method = "";
  url = "";
  upload = { addEventListener: () => {} };
  private listeners: Record<string, () => void> = {};

  constructor() {
    FakeXhr.last = this;
  }
  addEventListener(type: string, listener: () => void) {
    this.listeners[type] = listener;
  }
  open(method: string, url: string) {
    this.method = method;
    this.url = url;
  }
  setRequestHeader() {}
  send() {
    this.status = 200;
    queueMicrotask(() => this.listeners.load?.());
  }
}

function intent(uploadUrl: string, method: "PUT" | "POST") {
  return new Response(JSON.stringify({ upload_url: uploadUrl, gcs_path: "uploads/user-a/intent/talk.mp4", method, expires_in: 900 }));
}

describe("uploadMedia", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    FakeXhr.last = null;
  });

  const file = new File(["data"], "talk.mp4", { type: "video/mp4" });

  it("uploads to a signed storage URL without the session cookie", async () => {
    vi.stubGlobal("XMLHttpRequest", FakeXhr);
    vi.stubGlobal("fetch", vi.fn(async () => intent(GCS_URL, "PUT")));

    await expect(uploadMedia(file)).resolves.toBe("uploads/user-a/intent/talk.mp4");

    expect(FakeXhr.last).toMatchObject({ method: "PUT", url: GCS_URL, withCredentials: false });
  });

  it("sends the session cookie to the local upload endpoint", async () => {
    vi.stubGlobal("XMLHttpRequest", FakeXhr);
    vi.stubGlobal("fetch", vi.fn(async () => intent(LOCAL_URL, "PUT")));

    await uploadMedia(file);

    expect(FakeXhr.last).toMatchObject({ url: LOCAL_URL, withCredentials: true });
  });

  it("starts and sends a resumable upload without credentials", async () => {
    const session = "https://storage.googleapis.com/upload/session-1";
    const fetchMock = vi.fn(async (url: string) =>
      url.endsWith("/api/upload/signed-url")
        ? intent(GCS_URL, "POST")
        : new Response(null, { status: 200, headers: { Location: session } }),
    );
    vi.stubGlobal("XMLHttpRequest", FakeXhr);
    vi.stubGlobal("fetch", fetchMock);

    await uploadMedia(file);

    const [, init] = fetchMock.mock.calls[1] as unknown as [string, RequestInit];
    expect(init.credentials).toBeUndefined();
    expect(FakeXhr.last).toMatchObject({ url: session, withCredentials: false });
  });
});
