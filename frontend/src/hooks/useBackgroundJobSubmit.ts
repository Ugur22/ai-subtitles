/**
 * useBackgroundJobSubmit - Hook for submitting files as background jobs
 *
 * Handles the complete submission flow:
 * 1. File hashing (for deduplication)
 * 2. GCS upload
 * 3. Job submission
 * 4. Storage in localStorage
 * 5. Triggering refetch of job list
 */

import { useState, useCallback } from 'react';
import { useJobStorage } from './useJobStorage';
import { submitBackgroundJob, type SubmissionProgress } from '../services/api';
import type { CaptionProvider, JobSubmitResponse, WhisperModelChoice } from '../types/job';

export interface SubmissionState {
  isSubmitting: boolean;
  progress: SubmissionProgress | null;
  error: string | null;
  lastSubmittedJob: JobSubmitResponse | null;
}

export interface SubmitOptions {
  durationSeconds?: number;
  language?: string;
  forceLanguage?: boolean;
  model?: WhisperModelChoice;
  captionFrames?: boolean;
  captionProvider?: CaptionProvider;
  numSpeakers?: number;
  minSpeakers?: number;
  maxSpeakers?: number;
}

export const useBackgroundJobSubmit = (onJobSubmitted?: () => void) => {
  const [state, setState] = useState<SubmissionState>({
    isSubmitting: false,
    progress: null,
    error: null,
    lastSubmittedJob: null,
  });

  const { addJob } = useJobStorage();

  /**
   * Submit a file for background processing
   */
  const submit = useCallback(async (
    file: File,
    options: SubmitOptions = {}
  ): Promise<JobSubmitResponse | null> => {
    setState({
      isSubmitting: true,
      progress: { stage: 'hashing', progress: 0, message: 'Starting...' },
      error: null,
      lastSubmittedJob: null,
    });

    try {
      const result = await submitBackgroundJob({
        file,
        durationSeconds: options.durationSeconds,
        language: options.language,
        forceLanguage: options.forceLanguage,
        model: options.model,
        captionFrames: options.captionFrames,
        captionProvider: options.captionProvider,
        numSpeakers: options.numSpeakers,
        minSpeakers: options.minSpeakers,
        maxSpeakers: options.maxSpeakers,
        onProgress: (progress) => {
          setState(prev => ({
            ...prev,
            progress,
          }));
        },
      });

      // Only the id: the owner's session opens the job, so its share token isn't kept.
      addJob({ job_id: result.job_id });

      setState({
        isSubmitting: false,
        progress: { stage: 'complete', progress: 100, message: 'Job submitted!' },
        error: null,
        lastSubmittedJob: result,
      });

      // Trigger refetch of job list
      if (onJobSubmitted) {
        onJobSubmitted();
      }

      return result;
    } catch (error) {
      const errorMessage = error instanceof Error ? error.message : 'Failed to submit job';
      console.error('Job submission failed:', error);

      setState({
        isSubmitting: false,
        progress: null,
        error: errorMessage,
        lastSubmittedJob: null,
      });

      // Rethrow so callers can surface the reason (e.g. quota 402) to the user.
      throw error instanceof Error ? error : new Error(errorMessage);
    }
  }, [addJob, onJobSubmitted]);

  /**
   * Reset submission state
   */
  const reset = useCallback(() => {
    setState({
      isSubmitting: false,
      progress: null,
      error: null,
      lastSubmittedJob: null,
    });
  }, []);

  return {
    ...state,
    submit,
    reset,
  };
};
