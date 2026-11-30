// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Job } from "../../../types/job";
import { RecentTranscriptions } from "./RecentTranscriptions";

afterEach(() => {
  cleanup();
});

const makeJob = (overrides: Partial<Job>): Job =>
  ({
    job_id: "job-1",
    access_token: "",
    status: "completed",
    filename: "video.mp4",
    file_size_bytes: 1024,
    video_hash: "hash",
    gcs_path: null,
    progress: 100,
    progress_stage: null,
    progress_message: null,
    error_message: null,
    error_code: null,
    result_json: null,
    result_srt: null,
    result_vtt: null,
    created_at: new Date().toISOString(),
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

describe("RecentTranscriptions", () => {
  it("renders cleaned titles and summary metadata from both fresh and cached jobs", () => {
    const jobs: Job[] = [
      makeJob({
        job_id: "job-fresh",
        filename: "1. Course Introduction [KOKnWaLiL8w].webm",
        result_json: {
          filename: "1. Course Introduction [KOKnWaLiL8w].webm",
          video_hash: "h1",
          transcription: {
            text: "Hi",
            language: "en",
            duration: "52:10",
            segments: [
              { id: "s1", start: 0, end: 5, start_time: "00:00:00", end_time: "00:00:05", text: "Hi", speaker: "Prof" },
            ],
          },
        },
      }),
      makeJob({
        job_id: "job-cached",
        filename: "La.casa.de.papel.S01E09.720p.WEBRip.x265.mkv",
        summary_duration: "44:15",
        summary_language: "es",
        summary_speaker_count: 3,
      }),
    ];

    render(<RecentTranscriptions jobs={jobs} onViewJob={vi.fn()} onViewAll={vi.fn()} />);

    const freshBtn = screen.getByRole("button", { name: "Open 1. Course Introduction [KOKnWaLiL8w].webm" });
    expect(freshBtn.getAttribute("title")).toBe("1. Course Introduction [KOKnWaLiL8w].webm");
    expect(freshBtn.textContent).toContain("1. Course Introduction");
    expect(freshBtn.textContent).not.toContain("KOKnWaLiL8w");
    expect(freshBtn.textContent).toContain("52:10");
    expect(freshBtn.textContent).toContain("English");
    expect(freshBtn.textContent).toContain("1 speaker");

    const cachedBtn = screen.getByRole("button", { name: "Open La.casa.de.papel.S01E09.720p.WEBRip.x265.mkv" });
    expect(cachedBtn.textContent).toContain("La casa de papel S01E09");
    expect(cachedBtn.textContent).toContain("44:15");
    expect(cachedBtn.textContent).toContain("Spanish");
    expect(cachedBtn.textContent).toContain("3 speakers");
  });

  it("shows an inline search filter when 4+ completed jobs exist and supports clearing empty results", () => {
    const jobs: Job[] = [
      makeJob({ job_id: "1", filename: "alpha_interview.mp4", created_at: "2026-11-30T12:00:00Z" }),
      makeJob({ job_id: "2", filename: "beta_lecture.mp4", created_at: "2026-11-30T11:00:00Z" }),
      makeJob({ job_id: "3", filename: "gamma_podcast.mp3", created_at: "2026-11-30T10:00:00Z" }),
      makeJob({ job_id: "4", filename: "delta_meeting.wav", created_at: "2026-11-30T09:00:00Z" }),
    ];

    render(<RecentTranscriptions jobs={jobs} onViewJob={vi.fn()} onViewAll={vi.fn()} />);

    const search = screen.getByRole("searchbox", { name: "Filter recent transcripts" });
    fireEvent.change(search, { target: { value: "gamma" } });
    expect(screen.getByText("gamma podcast")).toBeTruthy();
    expect(screen.queryByText("alpha interview")).toBeNull();

    fireEvent.change(search, { target: { value: "nonexistent" } });
    expect(screen.getByText(/No transcripts matching/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Clear filter" }));
    expect(screen.getByText("alpha interview")).toBeTruthy();
  });

  it("ignores stale search queries when completed job count drops below the search threshold", () => {
    const jobs: Job[] = [
      makeJob({ job_id: "1", filename: "alpha_interview.mp4", created_at: "2026-11-30T12:00:00Z" }),
      makeJob({ job_id: "2", filename: "beta_lecture.mp4", created_at: "2026-11-30T11:00:00Z" }),
      makeJob({ job_id: "3", filename: "gamma_podcast.mp3", created_at: "2026-11-30T10:00:00Z" }),
      makeJob({ job_id: "4", filename: "delta_meeting.wav", created_at: "2026-11-30T09:00:00Z" }),
    ];

    const { rerender } = render(
      <RecentTranscriptions jobs={jobs} onViewJob={vi.fn()} onViewAll={vi.fn()} />,
    );

    const search = screen.getByRole("searchbox", { name: "Filter recent transcripts" });
    fireEvent.change(search, { target: { value: "gamma" } });
    expect(screen.queryByText("alpha interview")).toBeNull();

    rerender(
      <RecentTranscriptions jobs={jobs.slice(0, 3)} onViewJob={vi.fn()} onViewAll={vi.fn()} />,
    );

    expect(screen.queryByRole("searchbox", { name: "Filter recent transcripts" })).toBeNull();
    expect(screen.getByText("alpha interview")).toBeTruthy();
    expect(screen.getByText("beta lecture")).toBeTruthy();
    expect(screen.getByText("gamma podcast")).toBeTruthy();
  });
});
