/**
 * ProviderCard - Individual provider API key card
 */

import React, { useState } from 'react';
import type { LLMProvider, APIKey } from '../../services/keys';
import { KeyStatusIndicator } from './KeyStatusIndicator';

interface ProviderCardProps {
  provider: {
    id: LLMProvider;
    name: string;
    placeholder: string;
    description?: string;
  };
  savedKey?: APIKey;
  onSave: (key: string) => Promise<void>;
  onDelete: () => Promise<void>;
  onRetest?: () => Promise<unknown>;
  isLoading?: boolean;
}

export const ProviderCard: React.FC<ProviderCardProps> = ({
  provider,
  savedKey,
  onSave,
  onDelete,
  onRetest,
  isLoading,
}) => {
  const [inputValue, setInputValue] = useState('');
  const [isSaving, setIsSaving] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [isRetesting, setIsRetesting] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const handleSave = async () => {
    if (!inputValue.trim()) return;

    setIsSaving(true);
    setSaveError(null);
    try {
      await onSave(inputValue);
      setInputValue('');
    } catch (error) {
      setSaveError(error instanceof Error ? error.message : 'Failed to save API key');
    } finally {
      setIsSaving(false);
    }
  };

  const handleRetest = async () => {
    if (!onRetest) return;
    setIsRetesting(true);
    try {
      await onRetest();
    } catch {
      // Error handled by parent
    } finally {
      setIsRetesting(false);
    }
  };

  const handleDelete = async () => {
    if (!confirm(`Remove ${provider.name} API key?`)) return;

    setIsDeleting(true);
    try {
      await onDelete();
    } catch {
      // Error handled by parent
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <div
      className="rounded-md p-3"
      style={{ border: '1px solid var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
    >
      <div className="flex items-center justify-between mb-2.5">
        <h3 className="text-sm font-medium" style={{ color: 'var(--text-primary)' }}>{provider.name}</h3>
        {savedKey && <KeyStatusIndicator status={savedKey.is_valid} />}
      </div>

      {provider.description && (
        <p className="text-xs mb-2.5" style={{ color: 'var(--text-secondary)' }}>
          {provider.description}
        </p>
      )}

      {savedKey ? (
        <div>
          <div className="flex items-center justify-between mb-2">
            <code
              className="text-xs px-2.5 py-1 rounded font-mono"
              style={{
                backgroundColor: 'var(--bg-overlay)',
                color: 'var(--text-secondary)',
                border: '1px solid var(--border-subtle)',
              }}
            >
              ••••••••{savedKey.key_suffix}
            </code>
            <button
              onClick={handleDelete}
              disabled={isDeleting || isLoading}
              className="text-xs font-medium transition-colors duration-150 disabled:opacity-40"
              style={{ color: 'var(--c-error)' }}
            >
              {isDeleting ? 'Removing...' : 'Remove'}
            </button>
          </div>

          {savedKey.validation_error && (
            <p className="text-xs mt-2" style={{ color: 'var(--c-error)' }}>{savedKey.validation_error}</p>
          )}

          {savedKey.is_valid === false && onRetest && (
            <button
              type="button"
              onClick={handleRetest}
              disabled={isRetesting || isDeleting || isLoading}
              className="text-xs font-medium mt-2 transition-colors duration-150 hover:underline disabled:opacity-40"
              style={{ color: 'var(--text-primary)' }}
            >
              {isRetesting ? 'Re-testing...' : 'Re-test key'}
            </button>
          )}

          {savedKey.validated_at && (
            <p className="text-xs mt-1" style={{ color: 'var(--text-tertiary)' }}>
              Last validated: {new Date(savedKey.validated_at).toLocaleString()}
            </p>
          )}
        </div>
      ) : (
        <div>
          <div className="flex gap-2">
            <input
              type="password"
              value={inputValue}
              onChange={(e) => {
                setInputValue(e.target.value);
                setSaveError(null);
              }}
              placeholder={provider.placeholder}
              className="input-base flex-1"
              disabled={isSaving || isLoading}
            />
            <button
              onClick={handleSave}
              disabled={!inputValue.trim() || isSaving || isLoading}
              className="btn-primary"
            >
              {isSaving ? 'Verifying...' : 'Save'}
            </button>
          </div>
          {saveError && (
            <p className="text-xs mt-2" style={{ color: 'var(--c-error)' }}>{saveError}</p>
          )}
        </div>
      )}
    </div>
  );
};
