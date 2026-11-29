import { useVideoSummary } from "./hooks/useVideoSummary";

export function VideoSummaryStepper({ videoHash, provider }: { videoHash: string | null; provider: string | null }) {
  useVideoSummary(videoHash, provider);
  return null;
}
