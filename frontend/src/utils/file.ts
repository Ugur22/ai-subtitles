/**
 * File utility functions
 * Provides file hashing and size formatting utilities
 */

import { createSHA256 } from 'hash-wasm';

/**
 * Generate a SHA-256 hash of a file using streaming hash algorithm.
 * Reads the file in chunks to handle large files efficiently without duplicating in memory.
 *
 * @param file - The File object to hash
 * @param onProgress - Optional progress callback (0-100)
 * @returns Promise<string> - Hex-encoded SHA-256 hash
 */
export async function generateFileHash(
  file: File,
  onProgress?: (progress: number) => void
): Promise<string> {
  const CHUNK_SIZE = 8 * 1024 * 1024; // 8MB chunks
  const hasher = await createSHA256();
  hasher.init();

  const totalChunks = Math.ceil(file.size / CHUNK_SIZE);

  for (let i = 0; i < totalChunks; i++) {
    const start = i * CHUNK_SIZE;
    const end = Math.min(start + CHUNK_SIZE, file.size);
    const chunk = file.slice(start, end);
    const buffer = await chunk.arrayBuffer();
    hasher.update(new Uint8Array(buffer));

    if (onProgress) {
      onProgress(Math.round(((i + 1) / totalChunks) * 100));
    }
  }

  return hasher.digest('hex');
}

/**
 * Read the duration (in seconds) of a video/audio file using an off-DOM media
 * element. Resolves to null if the duration can't be determined (e.g. unknown
 * codec) so callers can fall back to server-side probing.
 *
 * @param file - The media File object
 * @returns Promise<number | null> - duration in whole seconds, or null
 */
export function getMediaDurationSeconds(file: File): Promise<number | null> {
  return new Promise((resolve) => {
    let url: string | null = null;
    try {
      const isVideo = file.type.startsWith('video/');
      const el = document.createElement(isVideo ? 'video' : 'audio');
      el.preload = 'metadata';

      const cleanup = () => {
        if (url) URL.revokeObjectURL(url);
      };

      el.onloadedmetadata = () => {
        const d = el.duration;
        cleanup();
        resolve(Number.isFinite(d) && d > 0 ? Math.round(d) : null);
      };
      el.onerror = () => {
        cleanup();
        resolve(null);
      };

      url = URL.createObjectURL(file);
      el.src = url;
    } catch {
      if (url) URL.revokeObjectURL(url);
      resolve(null);
    }
  });
}

/**
 * Format file size for display
 */
export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

const RELEASE_TAG_RE =
  /\s+(?:(?:DUAL[- ]AUDIO|WEBRip|WEB-DL|BluRay|BRRip|HDTV|x264|x265|HEVC|10bit)\b.*|(?:480p|720p|1080p|2160p|4K)(?:\s+(?:10bit|WEBRip|WEB-DL|BluRay|BRRip|HDTV|x264|x265|HEVC|2CH|5\.1|HDR\d*|AAC)\b.*)?)$/i;

export function toReadableTitle(name: string): string {
  const original = name.trim();
  if (!original) return "";

  let cleaned = original.replace(/\s*\[[A-Za-z0-9_-]{11}\]\s*$/, "");
  if (!/\s/.test(cleaned)) {
    cleaned = cleaned.replace(/[._]+/g, " ");
  }

  const releaseMatch = RELEASE_TAG_RE.exec(cleaned);
  if (releaseMatch) {
    const prefix = cleaned.slice(0, releaseMatch.index).trim();
    if (prefix.length >= 3) {
      cleaned = prefix;
    }
  }

  cleaned = cleaned.replace(/\s+/g, " ").trim();
  return cleaned || original;
}

/**
 * Get file extension from filename
 */
export function getFileExtension(filename: string): string {
  const parts = filename.split('.');
  return parts.length > 1 ? parts.pop()?.toLowerCase() || '' : '';
}

/**
 * Check if a file is a video based on extension
 */
export function isVideoFile(filename: string): boolean {
  const videoExtensions = ['mp4', 'mpeg', 'mpga', 'm4a', 'wav', 'webm', 'mp3', 'mov', 'mkv', 'avi'];
  const ext = getFileExtension(filename);
  return videoExtensions.includes(ext);
}
