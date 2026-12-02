/**
 * APIKeysTab - Manage API keys for LLM providers
 */

import React from 'react';
import { useAPIKeys } from '../../hooks/useAPIKeys';
import { ProviderCard } from './ProviderCard';
import type { LLMProvider } from '../../services/keys';
import {
  estimateCaptionUsage,
  MAX_WORKER_CAPTION_FRAMES,
  type CaptionProvider,
} from '../features/transcription/captionEstimate';

function buildCaptionDescription(provider: CaptionProvider, chatLabel: string): string {
  const estimate = estimateCaptionUsage(null, provider);
  return `Used for ${chatLabel} and optional video frame captioning on upload (up to ${MAX_WORKER_CAPTION_FRAMES} ${estimate.model} calls, ${estimate.costRangeLabel} on upload, plus any background backfill; toggleable per upload).`;
}

const PROVIDERS = [
  { id: 'groq' as LLMProvider, name: 'Groq', placeholder: 'gsk_...' },
  {
    id: 'xai' as LLMProvider,
    name: 'xAI (Grok)',
    placeholder: 'xai-...',
    description: buildCaptionDescription('xai', 'Grok chat'),
  },
  {
    id: 'openai' as LLMProvider,
    name: 'OpenAI',
    placeholder: 'sk-...',
    description: buildCaptionDescription('openai', 'OpenAI chat'),
  },
  {
    id: 'anthropic' as LLMProvider,
    name: 'Anthropic',
    placeholder: 'sk-ant-...',
    description: buildCaptionDescription('anthropic', 'Claude chat'),
  },
  { id: 'deepseek' as LLMProvider, name: 'DeepSeek', placeholder: 'sk-...' },
];

export const APIKeysTab: React.FC = () => {
  const { keys, addKey, deleteKey, testKey, isLoading } = useAPIKeys();

  return (
    <div className="space-y-4 p-4">
      <div
        className="rounded-md p-3"
        style={{ backgroundColor: 'var(--bg-surface)', border: '1px solid var(--border-subtle)' }}
      >
        <div className="flex gap-2.5">
          <div className="flex-shrink-0">
            <svg
              className="h-4 w-4 mt-0.5"
              fill="currentColor"
              viewBox="0 0 20 20"
              style={{ color: 'var(--accent)' }}
            >
              <path
                fillRule="evenodd"
                d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7-4a1 1 0 11-2 0 1 1 0 012 0zM9 9a1 1 0 000 2v3a1 1 0 001 1h1a1 1 0 100-2v-3a1 1 0 00-1-1H9z"
                clipRule="evenodd"
              />
            </svg>
          </div>
          <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>
            Add your API keys to enable chat features and optional AI scene captions on video uploads (xAI, OpenAI, or Anthropic).
            Keys are encrypted and stored securely. Validation happens in the background.
          </p>
        </div>
      </div>

      <div className="space-y-3">
        {PROVIDERS.map((provider) => {
          const savedKey = keys.find((k) => k.provider === provider.id);
          return (
            <ProviderCard
              key={provider.id}
              provider={provider}
              savedKey={savedKey}
              onSave={(key) => addKey(provider.id, key)}
              onDelete={() => deleteKey(provider.id)}
              onRetest={async () => {
                await testKey(provider.id);
              }}
              isLoading={isLoading}
            />
          );
        })}
      </div>
    </div>
  );
};
