import { useCallback, useEffect, useRef, useState } from "react";
import toast from "react-hot-toast";
import { useSearchParams } from "react-router-dom";
import { mergeJumpParams } from "../../chat/citations";
import { getJob, getJobVideoUrl, type TranscriptionResponse } from "../../../../services/api";
import type { Job } from "../../../../types/job";

type UseOpenJobOptions = {
  jobs: Job[];
  /** True once the job list reflects the server, so a missing deep-linked job is really gone. */
  isFresh: boolean;
  transcription: TranscriptionResponse | null;
  setTranscription: (transcription: TranscriptionResponse | null) => void;
  setShowTranslation: (show: boolean) => void;
  setVideoUrl: (url: string | null) => void;
  setShowJobPanel: (show: boolean) => void;
  /** Resets the viewer; called when the `?job=` param is removed. */
  closeTranscription: () => void;
  /** The player element; a `?t=` seek waits for its loadedmetadata. */
  videoElement?: HTMLVideoElement | null;
  seek?: (seconds: number) => void;
};

/** `?t=` as seconds: a finite number >= 0, otherwise ignored. */
export function parseSeekParam(raw: string | null): number | null {
  if (raw === null || raw.trim() === "") return null;
  const seconds = Number(raw);
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : null;
}

/**
 * Opens a job's transcript and video, keeps it in sync with the `?job=` URL param,
 * and refreshes an expired video URL once per opened video.
 */
export function useOpenJob({
  jobs,
  isFresh,
  transcription,
  setTranscription,
  setShowTranslation,
  setVideoUrl,
  setShowJobPanel,
  closeTranscription,
  videoElement = null,
  seek,
}: UseOpenJobOptions) {
  const [searchParams, setSearchParams] = useSearchParams();
  const openJobId = searchParams.get("job");

  const citation = useRef<{ jobId: string; seconds: number } | null>(null);
  const selection = useRef(0);
  const [videoUnavailable, setVideoUnavailable] = useState(false);

  // Refs for video URL retry on expiry
  const currentJobRef = useRef<{ jobId: string; accessToken?: string } | null>(null);
  const refresh = useRef<"ready" | "pending" | "applied">("ready");

  // State mirror of currentJobRef so child components receive reactive props
  const [currentJobId, setCurrentJobId] = useState<string | null>(null);
  const [currentAccessToken, setCurrentAccessToken] = useState<string | undefined>(undefined);

  // A seek requested by `?t=`, applied once the newly opened video has metadata.
  const [pendingSeek, setPendingSeek] = useState<number | null>(null);
  // The job id last opened or attempted from the URL, so a failed deep link is not retried in a loop.
  const deepLinkOpenedRef = useRef<string | null>(null);

  const openJob = useCallback(async (listedJob: Job, seekSeconds: number | null = null): Promise<void> => {
    const request = ++selection.current;
    let job = listedJob;
    if (!job.result_json) {
      try {
        job = { ...(await getJob(job.job_id, job.access_token)), access_token: job.access_token };
      } catch (err) {
        if (request !== selection.current) return;
        console.error("Failed to load job", job.job_id, err);
        toast.error("Could not open this transcript.");
        return;
      }
      if (request !== selection.current || !job.result_json) return;
    }
    const targetTime = citation.current?.jobId === job.job_id ? citation.current.seconds : seekSeconds;
    citation.current = null;
    setVideoUnavailable(false);
    setTranscription(job.result_json);
    setShowTranslation(true);
    // Merge so other params survive; `t` is consumed here (held in pendingSeek) and leaves the URL.
    setSearchParams((previous) => {
      const next = new URLSearchParams(previous);
      next.set("job", job.job_id);
      next.delete("t");
      return next;
    }, { replace: openJobId === job.job_id });
    setShowJobPanel(false);
    const openedJob = { jobId: job.job_id, accessToken: job.access_token };
    currentJobRef.current = openedJob;
    setCurrentJobId(job.job_id);
    setCurrentAccessToken(job.access_token);
    if (job.video_url) {
      refresh.current = "ready";
      setPendingSeek(targetTime);
      setVideoUrl(job.video_url);
      return;
    }
    setPendingSeek(null);
    setVideoUrl(null);
    try {
      const { download_url } = await getJobVideoUrl(job.job_id, job.access_token);
      if (currentJobRef.current !== openedJob) return;
      refresh.current = "ready";
      setPendingSeek(targetTime);
      setVideoUrl(download_url);
    } catch (err) {
      if (currentJobRef.current !== openedJob) return;
      setVideoUnavailable(true);
      console.error("Failed to load video URL for job", job.job_id, err);
      toast.error("Could not load this video.");
      setPendingSeek(null);
      setVideoUrl(null);
    }
  }, [setTranscription, setShowTranslation, setVideoUrl, setShowJobPanel, setSearchParams, openJobId]);

  const handleViewTranscript = useCallback(async (listedJob: Job) => {
    citation.current = null;
    await openJob(listedJob);
  }, [openJob]);

  // Seek once the new video's metadata is loaded. readyState is reset synchronously when the
  // src changes, so a stale (previous) video is never mistaken for the new one.
  useEffect(() => {
    if (pendingSeek === null || !videoElement?.isConnected || !seek) return;
    const apply = () => {
      seek(pendingSeek);
      setPendingSeek(null);
    };
    if (videoElement.readyState >= 1) {
      apply();
      return;
    }
    videoElement.addEventListener("loadedmetadata", apply, { once: true });
    return () => videoElement.removeEventListener("loadedmetadata", apply);
  }, [pendingSeek, videoElement, seek]);

  /** Opens another job at a time by merging `job` and `t` into the current URL params. */
  const navigateToJob = useCallback((jobId: string, seconds: number) => {
    if ((citation.current?.jobId ?? deepLinkOpenedRef.current) !== jobId) selection.current++;
    citation.current = { jobId, seconds: Math.max(0, Math.floor(seconds)) };
    setSearchParams((previous) => mergeJumpParams(previous, jobId, seconds));
  }, [setSearchParams]);

  const handleVideoError = useCallback(async () => {
    if (!currentJobRef.current || refresh.current === "pending") return;
    if (refresh.current === "applied") {
      setVideoUnavailable(true);
      setVideoUrl(null);
      return;
    }
    const openedJob = currentJobRef.current;
    refresh.current = "pending";
    try {
      const { download_url } = await getJobVideoUrl(
        openedJob.jobId,
        openedJob.accessToken
      );
      if (currentJobRef.current !== openedJob) return;
      refresh.current = "applied";
      setVideoUrl(download_url);
    } catch (e) {
      if (currentJobRef.current !== openedJob) return;
      setVideoUnavailable(true);
      setVideoUrl(null);
      console.error("Failed to refresh video URL", e);
    }
  }, [setVideoUrl]);

  const closeJob = useCallback(() => {
    selection.current++;
    citation.current = null;
    setSearchParams({});
  }, [setSearchParams]);

  const previousJobIdRef = useRef(openJobId);
  useEffect(() => {
    if (previousJobIdRef.current && !openJobId) {
      // A closed video must not come back when a later deep link fails.
      selection.current++;
      setCurrentJobId(null);
      setCurrentAccessToken(undefined);
      setPendingSeek(null);
      currentJobRef.current = null;
      closeTranscription();
    }
    previousJobIdRef.current = openJobId;
  }, [openJobId, closeTranscription]);

  useEffect(() => {
    if (!openJobId) {
      deepLinkOpenedRef.current = null;
      return;
    }
    if (deepLinkOpenedRef.current === openJobId) return;
    if (currentJobRef.current?.jobId === openJobId) {
      selection.current++;
      deepLinkOpenedRef.current = openJobId;
      return;
    }
    const seekSeconds = parseSeekParam(searchParams.get("t"));
    const listed = jobs.find((j) => j.job_id === openJobId);
    if (listed) {
      deepLinkOpenedRef.current = openJobId;
      void openJob(listed, seekSeconds);
      return;
    }
    if (!isFresh) return;

    // Not on the loaded page of jobs: fetch it. The backend lets the owner read it without a token.
    deepLinkOpenedRef.current = openJobId;
    const request = ++selection.current;
    const fail = () => {
      if (request !== selection.current) return;
      toast.error("Could not open this transcript.");
      setSearchParams((previous) => {
        const next = new URLSearchParams(previous);
        // Keep the video that is already open; otherwise leave the job URL.
        if (transcription && currentJobRef.current) next.set("job", currentJobRef.current.jobId);
        else next.delete("job");
        next.delete("t");
        return next;
      }, { replace: true });
    };
    void getJob(openJobId, undefined).then(
      async (fetched) => {
        if (request !== selection.current) return;
        if (!fetched.result_json) return fail();
        await openJob(fetched, seekSeconds);
      },
      (err: unknown) => {
        console.error("Failed to load job", openJobId, err);
        fail();
      },
    );
  }, [openJobId, searchParams, transcription, currentJobId, isFresh, jobs, openJob, setSearchParams]);

  return { handleViewTranscript, handleVideoError, closeJob, navigateToJob, currentJobId, currentAccessToken, videoUnavailable };
}
