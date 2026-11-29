import { useCallback, useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { advanceVideoSummary, type VideoSummaryStatus } from "../../../../services/api";

export const STEP_DELAYS_MS = [2000, 4000, 8000];
export const MAX_STEPS = 40;

interface Target {
  videoHash: string;
  provider: string;
}

interface Settled {
  key: string;
  steps: number;
  result: VideoSummaryStatus;
}

export function useVideoSummary(videoHash: string | null, provider: string, enabled: boolean): VideoSummaryStatus | null {
  const key = enabled && videoHash && provider ? `${videoHash}\n${provider}` : null;
  const [settled, setSettled] = useState<Settled | null>(null);
  const { mutate } = useMutation({
    mutationFn: ({ videoHash, provider }: Target) => advanceVideoSummary(videoHash, provider),
  });

  const takeStep = useCallback((stepKey: string, target: Target) => {
    mutate(target, {
      onSuccess: (result) => setSettled((previous) => ({
        key: stepKey,
        steps: previous?.key === stepKey ? previous.steps + 1 : 1,
        result,
      })),
    });
  }, [mutate]);

  useEffect(() => {
    if (!key || !videoHash) return;
    takeStep(key, { videoHash, provider });
  }, [key, videoHash, provider, takeStep]);

  const current = settled?.key === key ? settled : null;

  useEffect(() => {
    if (!key || !videoHash || !current) return;
    if (current.result.status !== "generating" || current.steps >= MAX_STEPS) return;
    const delay = STEP_DELAYS_MS[Math.min(current.steps - 1, STEP_DELAYS_MS.length - 1)];
    const timer = window.setTimeout(() => takeStep(key, { videoHash, provider }), delay);
    return () => window.clearTimeout(timer);
  }, [key, videoHash, provider, current, takeStep]);

  return current?.result ?? null;
}
