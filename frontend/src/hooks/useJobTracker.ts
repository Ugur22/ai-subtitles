/**
 * useJobTracker - Main hook for managing job state and real-time updates
 * Coordinates job fetching, pagination, real-time subscriptions, and notifications
 */

import { useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { Job, isActiveJobStatus } from '../types/job';
import { JOBS_CACHE_KEY, useJobStorage } from './useJobStorage';
import { useJobNotifications } from './useJobNotifications';
import { supabase } from '../lib/supabase';
import { deleteJobPermanent, getJobs } from '../services/api';
import { extractJobSummary } from '../utils/jobSummary';

const JOBS_PER_PAGE = 10;

// Poll every 30 s while a job is active. After a failed request, wait twice as
// long each time, up to 5 minutes, so an outage isn't hammered by every open tab.
const POLL_MS = 30_000;
const MAX_POLL_MS = 5 * 60_000;
export const pollDelay = (failures: number) => Math.min(POLL_MS * 2 ** failures, MAX_POLL_MS);

const pagesFor = (count: number) => Math.max(1, Math.ceil(count / JOBS_PER_PAGE));

// result_json: null marks a row whose transcript must be fetched before opening.
// The share token is never cached: the owner's session opens and downloads the job.
const toCachedJob = (job: Job): Job => {
  const summary = extractJobSummary(job);
  return {
    ...job,
    summary_duration: summary.duration,
    summary_language: summary.language,
    summary_speaker_count: summary.speakerCount,
    result_json: null,
    access_token: '',
  };
};

const readCachedFirstPage = (): Job[] => {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(JOBS_CACHE_KEY) ?? '[]');
    return Array.isArray(parsed) ? (parsed as Job[]).map(toCachedJob) : [];
  } catch {
    return [];
  }
};

// Drop a job from the cached first page, so a reload during its DELETE request
// doesn't draw it again until the fresh list arrives. Returns a function that
// puts it back at the same position, for when the delete fails.
const dropFromCache = (jobId: string): (() => void) => {
  const noop = () => {};
  try {
    const cached: unknown = JSON.parse(localStorage.getItem(JOBS_CACHE_KEY) ?? '[]');
    if (!Array.isArray(cached)) return noop;
    const index = (cached as Job[]).findIndex(j => j.job_id === jobId);
    if (index === -1) return noop;
    const [entry] = cached.splice(index, 1);
    localStorage.setItem(JOBS_CACHE_KEY, JSON.stringify(cached));
    return () => {
      try {
        const now: unknown = JSON.parse(localStorage.getItem(JOBS_CACHE_KEY) ?? '[]');
        if (!Array.isArray(now) || (now as Job[]).some(j => j.job_id === jobId)) return;
        now.splice(Math.min(index, now.length), 0, entry);
        localStorage.setItem(JOBS_CACHE_KEY, JSON.stringify(now));
      } catch {
        // Unreadable or unavailable storage: the next successful fetch rewrites the cache.
      }
    };
  } catch {
    // Unreadable or unavailable storage: the next successful fetch rewrites the cache.
    return noop;
  }
};

export const useJobTracker = () => {
  const [jobs, setJobs] = useState<Job[]>(readCachedFirstPage);
  const [isLoading, setIsLoading] = useState(jobs.length === 0);
  const [isFresh, setIsFresh] = useState(false);
  const [isOffline, setIsOffline] = useState(false);
  // Consecutive failed fetches; drives the polling backoff.
  const [failures, setFailures] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(pagesFor(jobs.length));
  const [total, setTotal] = useState(jobs.length);
  const pageOnScreenRef = useRef<number | null>(jobs.length > 0 ? 1 : null);
  // Jobs hidden from every view while their DELETE request runs.
  const [hiddenIds, setHiddenIds] = useState<Set<string>>(new Set());

  const { getStoredJobs, removeInvalidJobs, removeJob } = useJobStorage();
  const { notifyJobComplete, notifyJobFailed } = useJobNotifications();

  // Track previously completed jobs to avoid duplicate notifications
  const previouslyCompletedRef = useRef<Set<string>>(new Set());

  /**
   * Fetch jobs from the API using stored access tokens
   */
  const fetchJobs = useCallback(async () => {
    const storedJobs = getStoredJobs();

    try {
      const needsSkeleton = pageOnScreenRef.current !== page;
      if (needsSkeleton) setIsLoading(true);
      setIsOffline(false);

      // Authenticated job lists are scoped by server-side user_id. Stored
      // access tokens are only used for direct shared-job actions.
      const response = await getJobs([], page, JOBS_PER_PAGE);

      // The owner's session opens, downloads and changes their jobs, so no share
      // token is kept in memory either (the backend doesn't return them).
      const jobsWithTokens = response.jobs.map(job => ({ ...job, access_token: '' }));

      setJobs(jobsWithTokens);
      setFailures(0);
      pageOnScreenRef.current = page;
      setTotal(response.total);
      setTotalPages(pagesFor(response.total));

      try {
        localStorage.setItem(JOBS_CACHE_KEY, JSON.stringify(jobsWithTokens.map(toCachedJob)));
      } catch (e) {
        console.warn('Failed to cache jobs:', e);
      }

      // Silent cleanup of jobs that no longer exist (404s)
      // Only clean up when we can see ALL jobs to avoid removing tokens for jobs on other pages
      if (response.total <= JOBS_PER_PAGE) {
        const validIds = new Set(jobsWithTokens.map((j: Job) => j.job_id));
        const invalidIds = storedJobs
          .filter(s => !validIds.has(s.job_id))
          .map(s => s.job_id);

        if (invalidIds.length > 0) {
          console.debug(`Cleaning up ${invalidIds.length} expired job(s)`);
          removeInvalidJobs(invalidIds);
        }
      }

    } catch (error) {
      console.error('Failed to fetch jobs:', error);

      setIsOffline(true);
      setFailures(n => n + 1);
      const cachedJobs = readCachedFirstPage();
      if (cachedJobs.length > 0) {
        setJobs(cachedJobs);
        setTotal(cachedJobs.length);
        setTotalPages(pagesFor(cachedJobs.length));
      }
    } finally {
      setIsLoading(false);
      setIsFresh(true);
    }
  }, [page, getStoredJobs, removeInvalidJobs]);

  /**
   * Subscribe to real-time updates for active jobs
   */
  useEffect(() => {
    // Keep the subscription through final persistence so completion is observed.
    const activeJobIds = jobs
      .filter(j => isActiveJobStatus(j.status))
      .map(j => j.job_id);

    if (activeJobIds.length === 0) {
      return;
    }

    console.debug(`Subscribing to real-time updates for ${activeJobIds.length} active job(s)`);

    // Create a real-time subscription for active jobs
    // Note: Database column is 'id', but frontend uses 'job_id' for the same value
    const subscription = supabase
      .channel('active-jobs-tracker')
      .on(
        'postgres_changes',
        {
          event: 'UPDATE',
          schema: 'public',
          table: 'jobs',
          filter: `id=in.(${activeJobIds.join(',')})`,
        },
        (payload: { new: Record<string, unknown> }) => {
          const updatedJob = payload.new as unknown as Job;

          // Update job in state; like every job in memory it carries no share token
          setJobs(prev =>
            prev.map(j => j.job_id === updatedJob.job_id
              ? { ...updatedJob, access_token: '' }
              : j)
          );

          // Send notification on completion (if not previously notified)
          if (
            updatedJob.status === 'completed' &&
            !previouslyCompletedRef.current.has(updatedJob.job_id)
          ) {
            previouslyCompletedRef.current.add(updatedJob.job_id);
            notifyJobComplete(updatedJob.filename);
          }

          // Send notification on failure
          if (
            updatedJob.status === 'failed' &&
            !previouslyCompletedRef.current.has(updatedJob.job_id)
          ) {
            previouslyCompletedRef.current.add(updatedJob.job_id);
            notifyJobFailed(updatedJob.filename);
          }
        }
      )
      .subscribe();

    // Cleanup subscription on unmount or when active jobs change
    return () => {
      subscription.unsubscribe();
    };
  }, [jobs, notifyJobComplete, notifyJobFailed]);

  /**
   * Track which jobs are already completed on initial load
   * to avoid notifying for jobs that completed in a previous session
   */
  useEffect(() => {
    jobs.forEach(job => {
      if (job.status === 'completed' || job.status === 'failed') {
        previouslyCompletedRef.current.add(job.job_id);
      }
    });
  }, [jobs]);

  /**
   * Fetch jobs when page changes or component mounts
   */
  useEffect(() => {
    fetchJobs();
  }, [fetchJobs]);

  /**
   * Poll jobs while work or final persistence is active, as a fallback for
   * when the Supabase real-time subscription fails.
   *
   * Polling interval rationale:
   * - Backend progress updates happen at major milestones (5%, 10%, 15%, etc.)
   * - Backend heartbeat interval is 30 seconds
   * - Real-time subscription is the primary update mechanism (instant)
   * - Each fetch updates `jobs` or `failures`, which re-arms this timer; after
   *   a failure the delay doubles (see pollDelay), and a success resets it.
   */
  useEffect(() => {
    const hasActiveJobs = jobs.some(j => isActiveJobStatus(j.status));

    if (!hasActiveJobs) return;

    const timeoutId = setTimeout(() => {
      fetchJobs();
    }, pollDelay(failures));

    return () => clearTimeout(timeoutId);
  }, [jobs, failures, fetchJobs]);

  /**
   * Refetch jobs manually (useful after submission)
   */
  const refetch = useCallback(() => {
    fetchJobs();
  }, [fetchJobs]);

  /**
   * Permanently delete a job. It disappears from every view at once; the
   * request keeps running (up to a minute for a long video), and the job
   * comes back if it fails. Rejects with the request's error.
   */
  const deleteJob = useCallback(async (job: Job) => {
    setHiddenIds(prev => new Set(prev).add(job.job_id));
    // The request can run for a minute; a reload meanwhile starts from the cache.
    const restoreCache = dropFromCache(job.job_id);
    try {
      await deleteJobPermanent(job.job_id, job.access_token);
    } catch (error) {
      // Put the job back in the cache too, so a reload before the refetch
      // lands still shows it; the refetch then settles what the server has.
      restoreCache();
      setHiddenIds(prev => {
        const next = new Set(prev);
        next.delete(job.job_id);
        return next;
      });
      fetchJobs();
      throw error;
    }
    // The id stays hidden on success: the refetch is async, and un-hiding
    // before it lands would flash the job back. Ids are unique, so the set
    // only grows by one entry per deleted job.
    removeJob(job.job_id);
    fetchJobs();
  }, [removeJob, fetchJobs]);

  const visibleJobs = useMemo(
    () => jobs.filter(j => !hiddenIds.has(j.job_id)),
    [jobs, hiddenIds],
  );

  return {
    jobs: visibleJobs,
    deleteJob,
    isLoading,
    isFresh,
    isOffline,
    page,
    totalPages,
    total,
    setPage,
    refetch,
  };
};

export type JobTracker = ReturnType<typeof useJobTracker>;
