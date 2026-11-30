import { describe, expect, it } from "vitest";
import type { Job } from "../types/job";
import { toReadableTitle } from "./file";
import { extractJobSummary } from "./jobSummary";

const baseJob = (overrides: Partial<Job> = {}): Job =>
  ({
    job_id: "job-1",
    access_token: "",
    status: "completed",
    filename: "sample.mp4",
    file_size_bytes: 1024,
    video_hash: "hash-1",
    gcs_path: null,
    progress: 100,
    progress_stage: null,
    progress_message: null,
    error_message: null,
    error_code: null,
    result_json: null,
    result_srt: null,
    result_vtt: null,
    created_at: "2026-11-30T10:00:00Z",
    started_at: null,
    completed_at: null,
    last_seen: null,
    retry_count: 0,
    num_speakers: null,
    min_speakers: null,
    max_speakers: null,
    language: null,
    force_language: false,
    ...overrides,
  }) as Job;

describe("extractJobSummary", () => {
  it("extracts explicit duration, language, and unique speakers from result_json", () => {
    const job = baseJob({
      result_json: {
        filename: "sample.mp4",
        video_hash: "hash-1",
        transcription: {
          text: "Hello",
          language: "es",
          duration: "45:12",
          segments: [
            { id: "1", start: 0, end: 5, start_time: "00:00:00", end_time: "00:00:05", text: "Hola", speaker: "Lucía" },
            { id: "2", start: 5, end: 12, start_time: "00:00:05", end_time: "00:00:12", text: "Qué tal", speaker: "Marta" },
            { id: "3", start: 12, end: 18, start_time: "00:00:12", end_time: "00:00:18", text: "Bien", speaker: "Lucía" },
            { id: "4", start: 18, end: 22, start_time: "00:00:18", end_time: "00:00:22", text: "", speaker: "Silent", is_silent: true },
          ],
        },
      },
    });

    expect(extractJobSummary(job)).toEqual({
      duration: "45:12",
      language: "es",
      speakerCount: 2,
    });
  });

  it("derives duration from max segment end time when duration string is missing", () => {
    const job = baseJob({
      language: "en",
      result_json: {
        filename: "sample.mp4",
        video_hash: "hash-1",
        transcription: {
          text: "Hello",
          language: "",
          segments: [
            { id: "1", start: 0, end: 65, start_time: "00:00:00", end_time: "00:01:05", text: "Hi", speaker: "Alex" },
            { id: "2", start: 65, end: 125, start_time: "00:01:05", end_time: "00:02:05", text: "Bye", speaker: "Alex" },
          ],
        },
      },
    });

    expect(extractJobSummary(job)).toEqual({
      duration: "02:05",
      language: "en",
      speakerCount: 1,
    });
  });

  it("falls back to cached summary fields when result_json is null", () => {
    const job = baseJob({
      language: null,
      summary_duration: "18:40",
      summary_language: "fr",
      summary_speaker_count: 3,
      result_json: null,
    });

    expect(extractJobSummary(job)).toEqual({
      duration: "18:40",
      language: "fr",
      speakerCount: 3,
    });
  });
});

describe("toReadableTitle", () => {
  it("strips YouTube video IDs", () => {
    expect(toReadableTitle("1. Course Introduction and Newtonian Mechanics [KOKnWaLiL8w]")).toBe(
      "1. Course Introduction and Newtonian Mechanics",
    );
  });

  it("cleans dotted release filenames and strips trailing release tags", () => {
    expect(toReadableTitle("La.casa.de.papel.S01E09.DUAL-AUDIO.SPA-ENG.720p.10bit.WEBRip.2CH.x265.HEVC-PSA")).toBe(
      "La casa de papel S01E09",
    );
    expect(toReadableTitle("La casa de papel A K A Money Heist S01E09 DUAL-AUDIO SPA-ENG 720p 10bit WEBRip 2CH x265 HEVC-PSA")).toBe(
      "La casa de papel A K A Money Heist S01E09",
    );
  });

  it("preserves clean titles and descriptive resolution tokens without mangling", () => {
    expect(toReadableTitle("US Occupation of Hawaii")).toBe("US Occupation of Hawaii");
    expect(toReadableTitle("4K")).toBe("4K");
    expect(toReadableTitle("Dolomites 4K Drone Footage")).toBe("Dolomites 4K Drone Footage");
    expect(toReadableTitle("Comparing 1080p vs 4K Bitrates")).toBe("Comparing 1080p vs 4K Bitrates");
    expect(toReadableTitle("Movie.Name.1080p")).toBe("Movie Name");
  });
});
