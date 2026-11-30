import type { Job } from "../types/job";
import { secondsToTimeString } from "./time";

export interface JobSummary {
  duration: string | null;
  language: string | null;
  speakerCount: number | null;
}

/**
 * Extracts display-ready summary metadata (duration, language, speaker count)
 * from a job's full result_json when available, falling back to cached summary
 * fields when result_json has been stripped.
 */
export function extractJobSummary(job: Job): JobSummary {
  const transcription = job.result_json?.transcription;
  const segments = transcription?.segments;

  let duration = transcription?.duration?.trim() || null;
  if (!duration && Array.isArray(segments) && segments.length > 0) {
    let maxEnd = 0;
    for (const seg of segments) {
      if (typeof seg.end === "number" && Number.isFinite(seg.end) && seg.end > maxEnd) {
        maxEnd = seg.end;
      }
    }
    if (maxEnd > 0) {
      duration = secondsToTimeString(maxEnd) || null;
    }
  }
  if (!duration) {
    duration = job.summary_duration?.trim() || null;
  }

  const language =
    transcription?.language?.trim() ||
    job.language?.trim() ||
    job.summary_language?.trim() ||
    null;

  let speakerCount: number | null = null;
  if (Array.isArray(segments)) {
    const speakers = new Set<string>();
    for (const seg of segments) {
      const speaker = seg.speaker?.trim();
      if (!speaker) continue;
      if (seg.is_silent === true && !seg.text?.trim()) continue;
      speakers.add(speaker);
    }
    if (speakers.size > 0) {
      speakerCount = speakers.size;
    }
  }
  if (speakerCount === null && typeof job.summary_speaker_count === "number" && job.summary_speaker_count > 0) {
    speakerCount = job.summary_speaker_count;
  }

  return { duration, language, speakerCount };
}
