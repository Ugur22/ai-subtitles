/**
 * TypeScript types for background job processing
 * Defines job status, data structures, and API responses
 */

import { TranscriptionResponse } from '../services/api';

/**
 * Job status lifecycle:
 * pending -> processing -> finalizing -> completed
 *                                    -> failed (can be retried)
 * cancelled (terminal, only from pending)
 */
export type ActiveJobStatus = 'pending' | 'processing' | 'finalizing';
export type JobStatus = ActiveJobStatus | 'completed' | 'failed' | 'cancelled';

export const isActiveJobStatus = (status: JobStatus): status is ActiveJobStatus =>
  status === 'pending' || status === 'processing' || status === 'finalizing';

export const isCancellableJobStatus = (status: JobStatus): boolean =>
  status === 'pending' || status === 'processing';

/**
 * Main job interface matching backend database schema
 */
export interface Job {
  job_id: string;
  access_token: string;
  status: JobStatus;
  filename: string;
  display_title?: string | null;
  file_size_bytes: number;
  video_hash: string | null;
  gcs_path: string | null;
  progress: number;
  progress_stage: string | null;
  progress_message: string | null;
  error_message: string | null;
  error_code: string | null;
  result_json: TranscriptionResponse | null;
  result_srt: string | null;
  result_vtt: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  last_seen: string | null;
  retry_count: number;

  // Processing parameters
  num_speakers: number | null;
  min_speakers: number | null;
  max_speakers: number | null;
  language: string | null;
  force_language: boolean;

  // Deduplication metadata
  cached?: boolean;
  cached_at?: string;

  summary_duration?: string | null;
  summary_language?: string | null;
  summary_speaker_count?: number | null;

  // Pre-signed video playback URL (populated by backend for completed jobs).
  // When present the frontend can mount the video player without a separate
  // GET /api/jobs/{id}/video_url call.
  video_url?: string | null;
}

/**
 * Response from job submission endpoint
 */
export interface JobSubmitResponse {
  job_id: string;
  access_token: string;
  cached: boolean;
  cached_at?: string;
  estimated_duration_seconds?: number;
}

/**
 * Minimal job info stored in localStorage for recovery
 */
export interface StoredJob {
  job_id: string;
  /** Only in data from older versions; purged on app start (purgeStoredShareTokens). */
  access_token?: string;
}

/**
 * Paginated job list response
 */
export interface JobListResponse {
  jobs: Job[];
  total: number;
  page: number;
  per_page: number;
}

export type WhisperModelChoice = "large-v3" | "turbo";
export const DEFAULT_WHISPER_MODEL: WhisperModelChoice = "large-v3";
export type CaptionProvider = "xai" | "openai" | "anthropic";

/**
 * Job submission parameters
 */
export interface JobSubmitParams {
  filename: string;
  gcs_path: string;
  file_size_bytes: number;
  video_hash: string;
  duration_seconds?: number;
  language?: string;
  force_language?: boolean;
  model?: WhisperModelChoice;
  caption_frames?: boolean;
  caption_provider?: CaptionProvider;
  num_speakers?: number;
  min_speakers?: number;
  max_speakers?: number;
}

/**
 * Share URL response
 */
export interface JobShareResponse {
  share_url: string;
}
