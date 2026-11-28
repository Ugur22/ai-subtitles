/**
 * useJobStorage - Custom hook for managing job IDs in localStorage
 * Provides persistent access to user's jobs across sessions
 */

import { useCallback } from 'react';
import { StoredJob } from '../types/job';

export const JOBS_CACHE_KEY = 'ai-subs-jobs-cache';

const STORAGE_KEY = 'ai-subs-jobs';

/**
 * Forget every job of the previous session: the cached list and the stored ids.
 * Called on login and logout, so a shared browser never shows another user's jobs.
 */
export const clearStoredJobs = () => {
  try {
    localStorage.removeItem(JOBS_CACHE_KEY);
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Ignore storage errors; auth must not fail because cleanup failed.
  }
};

const stripTokens = (key: string, keep: (job: Record<string, unknown>) => Record<string, unknown>) => {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(key) ?? 'null');
    if (parsed === null) return;
    if (!Array.isArray(parsed)) throw new Error('not a list');
    const jobs = parsed.filter(
      (j): j is Record<string, unknown> => typeof j === 'object' && j !== null && typeof j.job_id === 'string',
    );
    localStorage.setItem(key, JSON.stringify(jobs.map(keep)));
  } catch {
    try {
      localStorage.removeItem(key);
    } catch {
      // Storage unavailable: nothing is stored either.
    }
  }
};

/**
 * Drop share tokens that older versions stored with each job, both in the id
 * store and in the cached job list. The owner needs none (their session opens
 * and downloads their jobs), and a stored token would let the next person at
 * this browser read the job.
 */
export const purgeStoredShareTokens = () => {
  stripTokens(STORAGE_KEY, (j) => ({ job_id: j.job_id }));
  stripTokens(JOBS_CACHE_KEY, (j) => ({ ...j, access_token: '' }));
};

export const useJobStorage = () => {
  /**
   * Retrieve all stored job IDs and tokens from localStorage
   */
  const getStoredJobs = useCallback((): StoredJob[] => {
    try {
      const stored = localStorage.getItem(STORAGE_KEY);
      return stored ? JSON.parse(stored) : [];
    } catch (error) {
      console.error('Failed to read jobs from localStorage:', error);
      return [];
    }
  }, []);

  /**
   * Add a new job to localStorage
   * Prevents duplicates and adds to the beginning of the list
   */
  const addJob = useCallback((job: StoredJob) => {
    try {
      const jobs = getStoredJobs();

      // Prevent duplicates
      if (jobs.find(j => j.job_id === job.job_id)) {
        return;
      }

      // Add to beginning (most recent first)
      jobs.unshift(job);
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(jobs));
      } catch {
        // If quota exceeded, clear the jobs cache and retry
        localStorage.removeItem(JOBS_CACHE_KEY);
        localStorage.setItem(STORAGE_KEY, JSON.stringify(jobs));
      }
    } catch (error) {
      console.error('Failed to add job to localStorage:', error);
    }
  }, [getStoredJobs]);

  /**
   * Remove a specific job from localStorage
   * Used when user explicitly deletes a job
   */
  const removeJob = useCallback((jobId: string) => {
    try {
      const jobs = getStoredJobs().filter(j => j.job_id !== jobId);
      localStorage.setItem(STORAGE_KEY, JSON.stringify(jobs));
    } catch (error) {
      console.error('Failed to remove job from localStorage:', error);
    }
  }, [getStoredJobs]);

  /**
   * Silent cleanup of orphan job IDs that no longer exist in the database
   * Called automatically when jobs return 404
   */
  const removeInvalidJobs = useCallback((invalidIds: string[]) => {
    if (invalidIds.length === 0) return;

    try {
      const jobs = getStoredJobs().filter(j => !invalidIds.includes(j.job_id));
      localStorage.setItem(STORAGE_KEY, JSON.stringify(jobs));
    } catch (error) {
      console.error('Failed to clean up invalid jobs:', error);
    }
  }, [getStoredJobs]);

  /**
   * Clear all stored jobs
   * Useful for testing or explicit user action
   */
  const clearAllJobs = useCallback(() => {
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch (error) {
      console.error('Failed to clear jobs from localStorage:', error);
    }
  }, []);

  return {
    getStoredJobs,
    addJob,
    removeJob,
    removeInvalidJobs,
    clearAllJobs,
  };
};
