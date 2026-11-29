import { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { advanceVideoSummary, type VideoSummaryStatus } from "../../../../services/api";

const STEP_DELAYS_MS = [2000, 4000, 8000];
export const MAX_STEPS = 40;

interface Target {
  videoHash: string;
  provider: string;
}

interface Settled extends Target {
  steps: number;
  status: VideoSummaryStatus["status"];
}

const sameTarget = (a: Target | null, b: Target) => a?.videoHash === b.videoHash && a.provider === b.provider;

export function useVideoSummary(videoHash: string | null, provider: string | null): void {
  const [settled, setSettled] = useState<Settled | null>(null);
  const { mutate } = useMutation({
    mutationFn: ({ videoHash, provider }: Target) => advanceVideoSummary(videoHash, provider),
  });

  useEffect(() => {
    if (!videoHash || !provider) return;
    const target = { videoHash, provider };
    const current = sameTarget(settled, target) ? settled : null;
    if (current && (current.status !== "generating" || current.steps >= MAX_STEPS)) return;

    const step = () => mutate(target, {
      onSuccess: ({ status }) => setSettled((previous) => ({
        ...target,
        status,
        steps: previous && sameTarget(previous, target) ? previous.steps + 1 : 1,
      })),
    });
    if (!current) {
      step();
      return;
    }
    const timer = window.setTimeout(step, STEP_DELAYS_MS[Math.min(current.steps - 1, STEP_DELAYS_MS.length - 1)]);
    return () => window.clearTimeout(timer);
  }, [videoHash, provider, settled, mutate]);
}
