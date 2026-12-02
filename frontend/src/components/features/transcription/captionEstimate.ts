import type { CaptionProvider } from "../../../types/job";

export type { CaptionProvider };
export type CaptionProviderSelection = "off" | CaptionProvider;

export const CAPTION_PROVIDER_ORDER: readonly CaptionProvider[] = ["xai", "openai", "anthropic"];

export interface CaptionProviderInfo {
  label: string;
  shortLabel: string;
  model: string;
  lowUsdPerFrame: number;
  highUsdPerFrame: number;
}

export const CAPTION_PROVIDER_INFO: Record<CaptionProvider, CaptionProviderInfo> = {
  xai: {
    label: "xAI (Grok)",
    shortLabel: "xAI",
    model: "grok-4.3",
    lowUsdPerFrame: 0.0012,
    highUsdPerFrame: 0.0021,
  },
  openai: {
    label: "OpenAI",
    shortLabel: "OpenAI",
    model: "gpt-4.1-mini",
    lowUsdPerFrame: 0.0004,
    highUsdPerFrame: 0.0009,
  },
  anthropic: {
    label: "Anthropic (Claude)",
    shortLabel: "Anthropic",
    model: "claude-haiku-4-5",
    lowUsdPerFrame: 0.0011,
    highUsdPerFrame: 0.0021,
  },
};

export const CAPTION_MODEL_NAME = CAPTION_PROVIDER_INFO.xai.model;

export interface UnusableCaptionKey {
  provider: CaptionProvider;
  shortLabel: string;
  reason: string;
}

interface SavedKeyStatus {
  provider: string;
  is_valid: boolean | null;
  validation_error: string | null;
}

/** Saved caption-capable keys the provider refused (no credits, revoked), so the
 * upload card can say why captions are off instead of hiding the key. */
export function findUnusableCaptionKeys(keys: readonly SavedKeyStatus[]): UnusableCaptionKey[] {
  return CAPTION_PROVIDER_ORDER.flatMap((provider) => {
    const key = keys.find((k) => k.provider === provider);
    if (!key || key.is_valid !== false) return [];
    return [{
      provider,
      shortLabel: CAPTION_PROVIDER_INFO[provider].shortLabel,
      reason: key.validation_error || "The provider refused this key.",
    }];
  });
}
export const MAX_WORKER_CAPTION_FRAMES = 120;

const CAPTION_VIDEO_EXTENSIONS = new Set([".mp4", ".mpeg", ".webm", ".mov", ".mkv"]);
const CAPTION_INTERVAL_SECONDS = 8;

export interface CaptionUsageEstimate {
  provider: CaptionProvider;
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

export function estimateCaptionUsage(
  durationSeconds: number | null,
  provider: CaptionProvider = "xai",
): CaptionUsageEstimate {
  const info = CAPTION_PROVIDER_INFO[provider];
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

  const low = uploadCalls * info.lowUsdPerFrame;
  const high = uploadCalls * info.highUsdPerFrame;
  const lowLabel = Math.max(0.01, low).toFixed(2);
  const highLabel = high.toFixed(2);
  const costRangeLabel =
    high < 0.01
      ? "<$0.01"
      : lowLabel === highLabel
        ? `~$${highLabel}`
        : `~$${lowLabel}–$${highLabel}`;

  return {
    provider,
    model: info.model,
    uploadCalls,
    isUpperBound: rawEstimatedFrames === null,
    exceedsUploadPass,
    costRangeLabel,
  };
}
