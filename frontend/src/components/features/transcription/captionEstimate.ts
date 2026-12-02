export const CAPTION_MODEL_NAME = "grok-4.3";
export const MAX_WORKER_CAPTION_FRAMES = 120;

const CAPTION_VIDEO_EXTENSIONS = new Set([".mp4", ".mpeg", ".webm", ".mov", ".mkv"]);
const CAPTION_INTERVAL_SECONDS = 8;
const LOW_USD_PER_FRAME = 0.0012;
const HIGH_USD_PER_FRAME = 0.0021;

export interface CaptionUsageEstimate {
  model: string;
  uploadCalls: number;
  isUpperBound: boolean;
  exceedsUploadPass: boolean;
  costRangeLabel: string;
}

export function isVideoFileForCaptioning(file: Pick<File, "name"> | null): boolean {
  if (!file) return true;
  const dot = file.name.lastIndexOf(".");
  if (dot < 0) return false;
  return CAPTION_VIDEO_EXTENSIONS.has(file.name.slice(dot).toLowerCase());
}

export function estimateCaptionUsage(durationSeconds: number | null): CaptionUsageEstimate {
  const rawEstimatedFrames =
    durationSeconds !== null && Number.isFinite(durationSeconds) && durationSeconds > 0
      ? Math.max(1, Math.ceil(durationSeconds / CAPTION_INTERVAL_SECONDS))
      : null;

  const uploadCalls =
    rawEstimatedFrames !== null
      ? Math.min(rawEstimatedFrames, MAX_WORKER_CAPTION_FRAMES)
      : MAX_WORKER_CAPTION_FRAMES;

  const exceedsUploadPass =
    rawEstimatedFrames === null || rawEstimatedFrames > MAX_WORKER_CAPTION_FRAMES;

  const low = uploadCalls * LOW_USD_PER_FRAME;
  const high = uploadCalls * HIGH_USD_PER_FRAME;
  const costRangeLabel =
    high < 0.01
      ? "<$0.01"
      : `~$${Math.max(0.01, low).toFixed(2)}–$${high.toFixed(2)}`;

  return {
    model: CAPTION_MODEL_NAME,
    uploadCalls,
    isUpperBound: rawEstimatedFrames === null,
    exceedsUploadPass,
    costRangeLabel,
  };
}
