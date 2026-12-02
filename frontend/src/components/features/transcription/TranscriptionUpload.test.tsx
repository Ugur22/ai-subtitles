// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { JobTracker } from "../../../hooks/useJobTracker";
import type { APIKey } from "../../../services/keys";
import type { WhisperModelChoice } from "../../../types/job";
import type { CaptionProvider, CaptionProviderSelection } from "./captionEstimate";
import { TranscriptionUpload } from "./TranscriptionUpload";

const h = vi.hoisted(() => ({
  submit: vi.fn(async () => null),
  openSettings: vi.fn(),
  apiKeys: [{ provider: "xai", is_valid: true }] as Array<Partial<APIKey>>,
  nothing: () => null,
  panelTrackers: [] as unknown[],
  sectionJobs: [] as unknown[],
  tracker: {
    jobs: [{ job_id: "job-1", status: "processing" }],
    deleteJob: () => Promise.resolve(),
    isLoading: false,
    isFresh: true,
    isOffline: false,
    page: 1,
    totalPages: 1,
    total: 1,
    setPage: () => {},
    refetch: () => {},
  },
}));

vi.mock("../../../hooks/useJobTracker", () => ({ useJobTracker: () => h.tracker }));
vi.mock("../../../hooks/useBackgroundJobSubmit", () => ({
  useBackgroundJobSubmit: () => ({ submit: h.submit, reset: () => {}, isSubmitting: false, progress: null }),
}));
vi.mock("../../../hooks/useJobs", () => ({
  useJobs: () => ({ setActiveJobCount: () => {}, showJobPanel: false, setShowJobPanel: () => {} }),
}));
vi.mock("../../../hooks/useAuth", () => ({ useAuth: () => ({ user: { is_admin: false } }) }));
vi.mock("../../../hooks/useAPIKeys", () => ({ useAPIKeys: () => ({ keys: h.apiKeys, isLoading: false }) }));
vi.mock("../../../hooks/useSettings", () => ({ useSettings: () => ({ openSettings: h.openSettings }) }));
vi.mock("../../../hooks/useFileUpload", () => ({
  useFileUpload: () => ({
    file: new File(["data"], "talk.mp4"),
    dragActive: false,
    videoUrl: null,
    fileInputRef: { current: null },
    handleFileChange: () => {},
    handleDrag: () => {},
    handleDrop: () => {},
    handleButtonClick: () => {},
    setVideoUrl: () => {},
    resetFile: () => {},
  }),
}));
vi.mock("../../../hooks/useVideoPlayer", () => ({
  useVideoPlayer: () => ({ videoRef: { current: null }, seek: () => {}, play: () => {} }),
}));
vi.mock("../../../hooks/useSubtitles", () => ({ useSubtitles: () => ({}) }));
vi.mock("../../../utils/file", () => ({ getMediaDurationSeconds: async () => 60 }));
vi.mock("./hooks/useOpenJob", () => ({
  useOpenJob: () => ({
    handleViewTranscript: () => {},
    handleVideoError: () => {},
    closeJob: () => {},
    currentJobId: null,
    currentAccessToken: null,
  }),
}));
vi.mock("./hooks/useSpeakerManagement", () => ({ useSpeakerManagement: () => ({}) }));
vi.mock("./hooks/useTranscriptPlayback", () => ({
  useTranscriptPlayback: () => ({ activeSegmentId: null, seekToTimestamp: () => {} }),
}));

type UploadZoneStubProps = {
  children: ReactNode;
  onModelChange: (model: WhisperModelChoice) => void;
  captionSelection?: CaptionProviderSelection;
  availableCaptionProviders?: CaptionProvider[];
  onCaptionSelectionChange?: (selection: CaptionProviderSelection) => void;
  onOpenApiKeySettings?: () => void;
  handleStartTranscriptionClick: () => void;
};
vi.mock("./UploadZone", () => ({
  UploadZone: ({
    children,
    onModelChange,
    captionSelection,
    availableCaptionProviders = [],
    onCaptionSelectionChange,
    onOpenApiKeySettings,
    handleStartTranscriptionClick,
  }: UploadZoneStubProps) => (
    <div data-caption-selection={captionSelection} data-caption-providers={availableCaptionProviders.join(",")}>
      <button onClick={() => onModelChange("turbo")}>pick turbo</button>
      <button onClick={() => onCaptionSelectionChange?.("openai")}>pick openai captions</button>
      <button onClick={() => onCaptionSelectionChange?.("off")}>disable captions</button>
      <button onClick={() => onOpenApiKeySettings?.()}>open key settings</button>
      <button onClick={handleStartTranscriptionClick}>start</button>
      {children}
    </div>
  ),
}));
vi.mock("./ActiveJobsSection", () => ({
  ActiveJobsSection: ({ jobs }: { jobs: unknown }) => {
    h.sectionJobs.push(jobs);
    return null;
  },
}));
vi.mock("../jobs", () => ({
  JobPanel: ({ tracker }: { tracker: JobTracker }) => {
    h.panelTrackers.push(tracker);
    return null;
  },
}));
vi.mock("./RecentTranscriptions", () => ({ RecentTranscriptions: h.nothing }));
vi.mock("./SubmissionProgressDialog", () => ({ SubmissionProgressDialog: h.nothing }));
vi.mock("./SpeakerEnrollModal", () => ({ SpeakerEnrollModal: h.nothing }));
vi.mock("./AutoIdentifyConfirmDialog", () => ({ AutoIdentifyConfirmDialog: h.nothing }));
vi.mock("../chat/hooks/useChatProviders", () => ({ useChatProviders: () => ({}) }));
vi.mock("../chat/hooks/useChatConversation", () => ({ useChatConversation: () => ({}) }));
vi.mock("../chat/ChatPanel", () => ({ ChatPanel: h.nothing }));
vi.mock("./VideoPlayerPanel", () => ({ VideoPlayerPanel: h.nothing }));
vi.mock("../../common/DraggableImageModal", () => ({ DraggableImageModal: h.nothing }));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  h.apiKeys = [{ provider: "xai", is_valid: true }];
  h.panelTrackers.length = 0;
  h.sectionJobs.length = 0;
});

describe("TranscriptionUpload", () => {
  it("submits the file with the Whisper model and default valid vision provider", async () => {
    render(<TranscriptionUpload />);

    fireEvent.click(screen.getByRole("button", { name: "pick turbo" }));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "start" }));
    });

    expect(h.submit).toHaveBeenCalledTimes(1);
    expect(h.submit).toHaveBeenCalledWith(
      expect.objectContaining({ name: "talk.mp4" }),
      expect.objectContaining({ model: "turbo", durationSeconds: 60, captionFrames: true, captionProvider: "xai" }),
    );
  });

  it("defaults to off when no valid vision keys exist and forwards chosen OpenAI or off selection", async () => {
    h.apiKeys = [];
    const { rerender } = render(<TranscriptionUpload />);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "start" }));
    });
    expect(h.submit).toHaveBeenCalledWith(
      expect.objectContaining({ name: "talk.mp4" }),
      expect.objectContaining({ captionFrames: false, captionProvider: undefined }),
    );

    fireEvent.click(screen.getByRole("button", { name: "open key settings" }));
    expect(h.openSettings).toHaveBeenCalledWith("api-keys");

    h.apiKeys = [{ provider: "openai", is_valid: true }, { provider: "anthropic", is_valid: true }];
    rerender(<TranscriptionUpload />);
    fireEvent.click(screen.getByRole("button", { name: "pick openai captions" }));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "start" }));
    });
    expect(h.submit).toHaveBeenLastCalledWith(
      expect.objectContaining({ name: "talk.mp4" }),
      expect.objectContaining({ captionFrames: true, captionProvider: "openai" }),
    );

    fireEvent.click(screen.getByRole("button", { name: "disable captions" }));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "start" }));
    });
    expect(h.submit).toHaveBeenLastCalledWith(
      expect.objectContaining({ name: "talk.mp4" }),
      expect.objectContaining({ captionFrames: false, captionProvider: undefined }),
    );
  });

  it("gives the job panel the page's own job list, so deletes and uploads show in both", () => {
    render(<TranscriptionUpload />);

    expect(h.panelTrackers.length).toBeGreaterThan(0);
    expect(h.panelTrackers.every((tracker) => tracker === h.tracker)).toBe(true);
    expect(h.sectionJobs.length).toBeGreaterThan(0);
    expect(h.sectionJobs.every((jobs) => jobs === h.tracker.jobs)).toBe(true);
  });
});
