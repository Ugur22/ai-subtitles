import { afterEach, describe, expect, it, vi } from 'vitest';
import { getCurrentUser } from './auth';

describe('getCurrentUser', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('attaches HTTP status to the thrown error on 401 so AuthProvider does not retry', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
      })
    );

    await expect(getCurrentUser()).rejects.toMatchObject({
      message: 'Not authenticated',
      status: 401,
    });
  });
});
