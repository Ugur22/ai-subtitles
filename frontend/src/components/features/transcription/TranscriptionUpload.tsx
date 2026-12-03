import { useState, useEffect, useMemo, useRef, useCallback } from "react";
import toast from "react-hot-toast";
import { match } from "ts-pattern";
import { useStableCallback } from "../../../hooks/useStableCallback";
import { useJobs } from "../../../hooks/useJobs";
import type { TranscriptionResponse } from "../../../services/api";
import { ChatPanel } from "../chat/ChatPanel";
import { decideCitationJump } from "../chat/citations";
import { useChatConversation, type ChatScope } from "../chat/hooks/useChatConversation";
import { useChatProviders } from "../chat/hooks/useChatProviders";
import { formatSecondsToTimestamp } from "../chat/timestamps";
import type { Source } from "../chat/types";
import React from "react";
import { secondsToTimeString } from "../../../utils/time";
import { formatSpeakerLabel } from "../../../utils/speaker";
import { DraggableImageModal } from "../../common/DraggableImageModal";
import { TranscriptSegmentList } from "./TranscriptSegmentList";
import { UploadZone } from "./UploadZone";
import { RecentTranscriptions } from "./RecentTranscriptions";
import { ActiveJobsSection } from "./ActiveJobsSection";
import { AutoIdentifyConfirmDialog } from "./AutoIdentifyConfirmDialog";
import { SpeakerEnrollModal } from "./SpeakerEnrollModal";
import { SubmissionProgressDialog } from "./SubmissionProgressDialog";
import { TranscriptHeader } from "./TranscriptHeader";
import { TranscriptToolbar } from "./TranscriptToolbar";
import { TranscriptionErrorBanner } from "./TranscriptionErrorBanner";
import { VideoPlayerPanel } from "./VideoPlayerPanel";
import { useOpenJob } from "./hooks/useOpenJob";
import { useSpeakerManagement } from "./hooks/useSpeakerManagement";
import { useTranscriptPlayback } from "./hooks/useTranscriptPlayback";
import { filterDisplayedSegments, listUniqueSpeakers } from "./segments";
import { DEFAULT_WHISPER_MODEL, isActiveJobStatus, type WhisperModelChoice } from "../../../types/job";
import { useFileUpload } from "../../../hooks/useFileUpload";
import { useVideoPlayer } from "../../../hooks/useVideoPlayer";
import { useSubtitles } from "../../../hooks/useSubtitles";
import { useBackgroundJobSubmit } from "../../../hooks/useBackgroundJobSubmit";
import { useJobTracker } from "../../../hooks/useJobTracker";
import { useAuth } from "../../../hooks/useAuth";
import { useAPIKeys } from "../../../hooks/useAPIKeys";
import { useSettings } from "../../../hooks/useSettings";
import { getMediaDurationSeconds } from "../../../utils/file";
import {
  CAPTION_PROVIDER_ORDER,
  findUnusableCaptionKeys,
  isVideoFileForCaptioning,
  type CaptionProvider,
  type CaptionProviderSelection,
} from "./captionEstimate";
import { JobPanel } from "../jobs";

// Per-file video length cap for non-admin (free) users. Backend (middleware/quota.py)
// is the source of truth; this just gives instant feedback before uploading.
const FREE_MAX_FILE_MINUTES = 30;

// Language options (ISO 639-1 codes)
const languageOptions = [
  { value: "", label: "Detect automatically" },
  { value: "en", label: "English" },
  { value: "es", label: "Spanish" },
  { value: "fr", label: "French" },
  { value: "de", label: "German" },
  { value: "it", label: "Italian" },
  { value: "ja", label: "Japanese" },
  { value: "ko", label: "Korean" },
  { value: "pt", label: "Portuguese" },
  { value: "ru", label: "Russian" },
  { value: "zh", label: "Chinese" },
  { value: "cs", label: "Czech" },
];

const modelOptions: { value: WhisperModelChoice; label: string }[] = [
  { value: "large-v3", label: "Best accuracy" },
  { value: "turbo", label: "Faster (~3× speed)" },
];

type TranscriptionUploadProps = {
  onTranscriptionChange?: (transcription: TranscriptionResponse | null) => void;
};

type TranscriptTab = "transcript" | "chat";

export const TranscriptionUpload: React.FC<TranscriptionUploadProps> = ({
  onTranscriptionChange,
}) => {
  // UI-specific state (keep these)
  const [showTranslation, setShowTranslation] = useState(true);
  const [activeTab, setActiveTab] = useState<TranscriptTab>("transcript");
  // Chat scope, provider settings and the workspace conversation live here because ChatPanel is
  // remounted for every opened video and the "All videos" conversation must survive that.
  const [chatScope, setChatScope] = useState<ChatScope>("video");
  const [customInstructions, setCustomInstructions] = useState("");
  const chatProviders = useChatProviders();
  const workspaceConversation = useChatConversation({
    videoHash: null,
    scope: "workspace",
    selectedProvider: chatProviders.selectedProvider,
    selectedModel: chatProviders.selectedModel,
    selectedEffort: chatProviders.selectedEffort,
    plannerMode: chatProviders.plannerMode,
    includeVisuals: false,
    customInstructions,
  });
  const [chatMountedFor, setChatMountedFor] = useState<string | null>(null);
  const [selectedLanguage, setSelectedLanguage] = useState<string>("");
  const [selectedModel, setSelectedModel] = useState<WhisperModelChoice>(DEFAULT_WHISPER_MODEL);
  const [captionOverride, setCaptionOverride] = useState<CaptionProviderSelection | null>(null);
  const [modalImageUrl, setModalImageUrl] = useState<string | null>(null);
  const [transcription, setTranscription] = useState<TranscriptionResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [jumpModalOpen, setJumpModalOpen] = useState(false);
  const [filteredSpeaker, setFilteredSpeaker] = useState<string | null>(null);
  const [showVisualMoments, setShowVisualMoments] = useState(true);
  const [videoDuration, setVideoDuration] = useState(0);
  const [selectedFileDuration, setSelectedFileDuration] = useState<number | null>(null);
  const displayDuration =
    transcription?.transcription.duration ||
    (videoDuration > 0 ? secondsToTimeString(videoDuration) : "");
  const languageLabel = transcription?.transcription.language?.toUpperCase();

  const currentVideoHash = transcription?.video_hash ?? null;
  if (activeTab === "chat" && currentVideoHash && chatMountedFor !== currentVideoHash) {
    setChatMountedFor(currentVideoHash);
  }

  // Jobs context — shares active count + panel state with Header
  const { setActiveJobCount, showJobPanel, setShowJobPanel } = useJobs();

  // Current user (for plan/admin-aware upload limits)
  const { user } = useAuth();
  const { keys: apiKeys, isLoading: isLoadingApiKeys } = useAPIKeys();
  const { openSettings } = useSettings();
  const availableCaptionProviders = useMemo<CaptionProvider[]>(
    () =>
      isLoadingApiKeys
        ? []
        : CAPTION_PROVIDER_ORDER.filter((provider) =>
            apiKeys.some((k) => k.provider === provider && k.is_valid === true),
          ),
    [apiKeys, isLoadingApiKeys],
  );
  const unusableCaptionKeys = useMemo(
    () => (isLoadingApiKeys ? [] : findUnusableCaptionKeys(apiKeys)),
    [apiKeys, isLoadingApiKeys],
  );
  const selectedCaptionOption: CaptionProviderSelection =
    isLoadingApiKeys || availableCaptionProviders.length === 0
      ? "off"
      : captionOverride === "off"
        ? "off"
        : captionOverride && availableCaptionProviders.includes(captionOverride)
          ? captionOverride
          : availableCaptionProviders[0];

  // Initialize job tracker for background processing
  const jobTracker = useJobTracker();
  const backgroundJobSubmit = useBackgroundJobSubmit(() => {
    // Refetch jobs when a new job is submitted
    jobTracker.refetch();
  });

  const durationProbeIdRef = useRef(0);

  const probeSelectedFileDuration = useCallback((selectedFile: File) => {
    const probeId = ++durationProbeIdRef.current;
    setSelectedFileDuration(null);
    void getMediaDurationSeconds(selectedFile).then((duration) => {
      if (durationProbeIdRef.current === probeId) {
        setSelectedFileDuration(duration);
      }
    });
  }, []);

  const fileUploadHook = useFileUpload({
    onFileSelected: (selectedFile) => {
      setError(null);
      setTranscription(null);
      probeSelectedFileDuration(selectedFile);
    },
  });
  const {
    file,
    dragActive,
    videoUrl,
    fileInputRef,
    handleFileChange: fileUploadHandleChange,
    handleDrag,
    handleDrop,
    handleButtonClick,
    setVideoUrl,
    resetFile,
  } = fileUploadHook;

  const handleResetSelectedFile = useCallback(() => {
    durationProbeIdRef.current += 1;
    setSelectedFileDuration(null);
    resetFile();
  }, [resetFile]);

  const videoPlayerHook = useVideoPlayer({
    onJumpToTimeRequest: () => setJumpModalOpen(true),
  });
  const { videoRef, seek, play } = videoPlayerHook;

  const subtitlesHook = useSubtitles({
    transcription,
    videoRef,
    showTranslation,
  });

  // Computed values
  const isTranscribing = backgroundJobSubmit.isSubmitting;
  const isAdmin = Boolean(user?.is_admin);
  const hasHistory = useMemo(
    () =>
      jobTracker.isLoading ||
      jobTracker.jobs.some((job) => job.status === "completed" || isActiveJobStatus(job.status)),
    [jobTracker.isLoading, jobTracker.jobs],
  );

  const durationLimitError =
    file &&
    selectedFileDuration !== null &&
    !isAdmin &&
    selectedFileDuration > FREE_MAX_FILE_MINUTES * 60
      ? `This file is ${Math.ceil(selectedFileDuration / 60)} minutes — your plan supports files up to ${FREE_MAX_FILE_MINUTES} minutes.`
      : null;

  // Filter segments by selected speaker, optionally including visual moments
  const displayedSegments = useMemo(
    () => (transcription ? filterDisplayedSegments(transcription.transcription.segments, filteredSpeaker, showVisualMoments) : []),
    [transcription, filteredSpeaker, showVisualMoments],
  );

  const uniqueSpeakers = useMemo(
    () => (transcription ? listUniqueSpeakers(transcription.transcription.segments) : []),
    [transcription],
  );

  const transcriptScrollRef = useRef<HTMLDivElement>(null);
  const { activeSegmentId, seekToTimestamp } = useTranscriptPlayback({
    videoRef,
    transcriptScrollRef,
    displayedSegments,
    seek,
    play,
  });

  const speakers = useSpeakerManagement({
    transcription,
    setTranscription,
    filteredSpeaker,
    setFilteredSpeaker,
  });
  const {
    editingSegmentId,
    setEditingSegmentId,
    editSpeakerName,
    setEditSpeakerName,
    isRenamingSpeaker,
    handleSpeakerRename,
    handleEnrollSpeaker,
  } = speakers;

  // Sync active job count to header via context
  useEffect(() => {
    const activeCount = jobTracker.jobs.filter((job) =>
      isActiveJobStatus(job.status)
    ).length;
    setActiveJobCount(activeCount);
  }, [jobTracker.jobs, setActiveJobCount]);

  // Handle Escape key to clear speaker filter
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && filteredSpeaker) {
        setFilteredSpeaker(null);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [filteredSpeaker]);

  // Note: startPollingForTranscription removed - was unused
  // Polling logic can be added back if needed for cloud transcription

  // Handle transcription start using the hook
  const handleStartTranscriptionClick = async () => {
    if (!file) {
      setError("No file selected to transcribe.");
      return;
    }

    const durationSeconds = selectedFileDuration ?? (await getMediaDurationSeconds(file));

    if (
      durationSeconds &&
      !isAdmin &&
      durationSeconds > FREE_MAX_FILE_MINUTES * 60
    ) {
      toast.error(
        `Videos are limited to ${FREE_MAX_FILE_MINUTES} minutes on your plan. ` +
          `This file is ${Math.ceil(durationSeconds / 60)} minutes.`
      );
      return;
    }

    try {
      setError(null);
      const effectiveCaptionProvider =
        isVideoFileForCaptioning(file) && selectedCaptionOption !== "off"
          ? selectedCaptionOption
          : undefined;
      const result = await backgroundJobSubmit.submit(file, {
        durationSeconds: durationSeconds ?? undefined,
        language: selectedLanguage || undefined,
        forceLanguage: true,
        model: selectedModel,
        captionFrames: Boolean(effectiveCaptionProvider),
        captionProvider: effectiveCaptionProvider,
      });

      if (result) {
        handleResetSelectedFile();
        setShowJobPanel(true);
      }
    } catch (error) {
      const message =
        error instanceof Error ? error.message : "Failed to submit job";
      setError(message);
      console.error("Background job submission failed:", error);
      toast.error(message);
    }
  };

  const resetJobSubmit = backgroundJobSubmit.reset;
  const closeTranscription = useCallback(() => {
    setTranscription(null);
    setError(null);
    resetJobSubmit();
    setVideoUrl(null);
    setShowTranslation(true);
    setSelectedLanguage("");
    setSelectedModel(DEFAULT_WHISPER_MODEL);
    setCaptionOverride(null);
    setFilteredSpeaker(null);
  }, [resetJobSubmit, setVideoUrl]);

  const { handleViewTranscript, handleVideoError, closeJob, navigateToJob, currentJobId, currentAccessToken, videoUnavailable } = useOpenJob({
    jobs: jobTracker.jobs,
    isFresh: jobTracker.isFresh,
    transcription,
    setTranscription,
    setShowTranslation,
    setVideoUrl,
    setShowJobPanel,
    closeTranscription,
    videoElement: videoRef,
    seek,
  });

  const openWorkspaceCitation = useStableCallback((source: Source, seconds: number) => {
    const jump = decideCitationJump(source, seconds, transcription?.video_hash ?? null);
    if (jump.kind === "seek") seekToTimestamp(formatSecondsToTimestamp(jump.seconds));
    else if (jump.kind === "navigate") navigateToJob(jump.jobId, jump.seconds);
  });

  // Function to open the modal
  const openImageModal = (imageUrl: string | undefined) => {
    if (imageUrl) setModalImageUrl(imageUrl);
  };

  // Notify parent when transcription changes
  useEffect(() => {
    if (onTranscriptionChange) {
      onTranscriptionChange(transcription);
    }
  }, [transcription, onTranscriptionChange]);

  return (
    <div className="relative min-h-full bg-transparent">
      <div className="h-full" style={{ color: 'var(--text-primary)' }}>
        {!transcription && (
          <div className="pb-16">
            <UploadZone
              file={file}
              dragActive={dragActive}
              isTranscribing={isTranscribing}
              fileInputRef={fileInputRef}
              handleDrag={handleDrag}
              handleDrop={handleDrop}
              handleButtonClick={handleButtonClick}
              fileUploadHandleChange={fileUploadHandleChange}
              selectedLanguage={selectedLanguage}
              onLanguageChange={setSelectedLanguage}
              handleStartTranscriptionClick={handleStartTranscriptionClick}
              languageOptions={languageOptions}
              selectedModel={selectedModel}
              onModelChange={setSelectedModel}
              modelOptions={modelOptions}
              hasHistory={hasHistory}
              isAdmin={isAdmin}
              maxFreeMinutes={FREE_MAX_FILE_MINUTES}
              selectedFileDuration={selectedFileDuration}
              durationLimitError={durationLimitError}
              captionSelection={selectedCaptionOption}
              onCaptionSelectionChange={setCaptionOverride}
              availableCaptionProviders={availableCaptionProviders}
              unusableCaptionKeys={unusableCaptionKeys}
              isLoadingCaptionKeys={isLoadingApiKeys}
              onOpenApiKeySettings={() => openSettings("api-keys")}
              onResetFile={handleResetSelectedFile}
            >
            <ActiveJobsSection jobs={jobTracker.jobs} onOpenJobPanel={() => setShowJobPanel(true)} />
            <RecentTranscriptions
              jobs={jobTracker.jobs}
              onViewJob={handleViewTranscript}
              onViewAll={() => setShowJobPanel(true)}
              isLoading={jobTracker.isLoading}
            />
            </UploadZone>
          </div>
        )}

        {transcription && (
          <div className="h-screen flex flex-col overflow-hidden" style={{ gap: '8px' }}>
            <TranscriptHeader
              transcription={transcription}
              onClose={closeJob}
              displayDuration={displayDuration}
              languageLabel={languageLabel}
            />

            {/* Three-Column Layout */}
            <div className="flex flex-col lg:flex-row flex-grow overflow-hidden w-full px-4" style={{ gap: '8px' }}>
              {/* Main Column: Video and Transcript/Chat */}
              <div
                className="watch-layout flex-grow flex flex-col overflow-hidden gap-4 w-full"
              >
                <VideoPlayerPanel
                  key={currentJobId ?? transcription.video_hash}
                  videoUnavailable={videoUnavailable}
                  transcription={transcription}
                  videoUrl={videoUrl}
                  videoPlayer={videoPlayerHook}
                  subtitles={subtitlesHook}
                  displayedSegments={displayedSegments}
                  videoDuration={videoDuration}
                  setVideoDuration={setVideoDuration}
                  showTranslation={showTranslation}
                  onVideoError={handleVideoError}
                  jumpModalOpen={jumpModalOpen}
                  setJumpModalOpen={setJumpModalOpen}
                />

                <div
                  className="rp overflow-hidden flex-grow flex flex-col w-full"
                >
                  <div className="rp-tabs">
                    {([
                      { key: 'transcript', label: 'Transcript' },
                      { key: 'chat',       label: 'Chat' },
                    ] satisfies Array<{ key: TranscriptTab; label: string }>).map(({ key, label }) => (
                      <button
                        key={key}
                        onClick={() => {
                          setActiveTab(key);
                        }}
                        className={`rp-tab ${activeTab === key ? 'on' : ''}`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>

                  <div ref={transcriptScrollRef} className="flex-grow overflow-auto relative">
                    {activeTab !== 'chat' && match(activeTab)
                      .with('transcript', () => (
                        <>
                          <TranscriptToolbar
                            transcription={transcription}
                            uniqueSpeakers={uniqueSpeakers}
                            showTranslation={showTranslation}
                            setShowTranslation={setShowTranslation}
                            filteredSpeaker={filteredSpeaker}
                            setFilteredSpeaker={setFilteredSpeaker}
                            showVisualMoments={showVisualMoments}
                            setShowVisualMoments={setShowVisualMoments}
                            speakers={speakers}
                          />
                          <TranscriptSegmentList
                            key={currentJobId ?? transcription.video_hash}
                            segments={displayedSegments}
                            activeSegmentId={activeSegmentId}
                            showTranslation={showTranslation}
                            seekToTimestamp={seekToTimestamp}
                            openImageModal={openImageModal}
                            editingSegmentId={editingSegmentId}
                            setEditingSegmentId={setEditingSegmentId}
                            editSpeakerName={editSpeakerName}
                            setEditSpeakerName={setEditSpeakerName}
                            handleSpeakerRename={handleSpeakerRename}
                            isRenamingSpeaker={isRenamingSpeaker}
                            formatSpeakerLabel={formatSpeakerLabel}
                            onEnrollSpeaker={handleEnrollSpeaker}
                          />
                        </>
                      ))
                      .exhaustive()}

                    {transcription?.video_hash && chatMountedFor === transcription.video_hash && (
                      <div key={transcription.video_hash} style={{ position: 'absolute', inset: 0 }} hidden={activeTab !== 'chat'}>
                        <ChatPanel
                          videoHash={transcription.video_hash}
                          transcriptSpeakers={uniqueSpeakers}
                          onTimestampClick={seekToTimestamp}
                          jobId={currentJobId}
                          accessToken={currentAccessToken}
                          scope={chatScope}
                          onScopeChange={setChatScope}
                          chatProviders={chatProviders}
                          customInstructions={customInstructions}
                          setCustomInstructions={setCustomInstructions}
                          workspaceConversation={workspaceConversation}
                          onWorkspaceCitation={openWorkspaceCitation}
                        />
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Error Display */}
        {error && <TranscriptionErrorBanner error={error} setError={setError} />}

        {/* Image Modal */}
        {modalImageUrl && (
          <DraggableImageModal
            imageUrl={modalImageUrl}
            onClose={() => setModalImageUrl(null)}
            videoHash={transcription?.video_hash}
            speakers={uniqueSpeakers}
          />
        )}

      </div>

      <SubmissionProgressDialog
        isOpen={backgroundJobSubmit.isSubmitting}
        progress={backgroundJobSubmit.progress}
        file={file}
      />

      {/* Background Jobs Panel */}
      <JobPanel
        isOpen={showJobPanel}
        onClose={() => setShowJobPanel(false)}
        onViewTranscript={handleViewTranscript}
        tracker={jobTracker}
      />

      {/* Enroll Speaker Modal */}
      <SpeakerEnrollModal speakers={speakers} />

      {/* Auto-identify Confirmation Modal */}
      <AutoIdentifyConfirmDialog speakers={speakers} />
    </div>
  );
};
