import React, { useEffect, useId, useRef } from 'react';
import { XMarkIcon } from '@heroicons/react/24/outline';

export interface HelperModalProps {
  isOpen: boolean;
  onClose: () => void;
  eyebrow?: string;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}

export const HelperModal: React.FC<HelperModalProps> = ({
  isOpen,
  onClose,
  eyebrow,
  title,
  subtitle,
  children,
}) => {
  const titleId = useId();
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!isOpen) return;

    const previouslyFocused = document.activeElement as HTMLElement | null;
    closeButtonRef.current?.focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation();
        onClose();
      }
    };

    document.addEventListener('keydown', handleKeyDown);
    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    return () => {
      document.removeEventListener('keydown', handleKeyDown);
      document.body.style.overflow = originalOverflow;
      previouslyFocused?.focus();
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-end p-4 sm:p-6"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
    >
      <div
        className="fixed inset-0 bg-black/45 backdrop-blur-sm animate-fade-in"
        onClick={onClose}
        aria-hidden="true"
      />

      <div className="relative z-10 flex max-h-[calc(100vh-2rem)] w-full max-w-xl flex-col overflow-hidden rounded-sm border border-black bg-white shadow-hard animate-slide-in-right dark:border-zinc-700 dark:bg-zinc-950 sm:max-h-[calc(100vh-3rem)]">
        <header className="flex items-start justify-between gap-4 border-b border-slate-200 bg-slate-50 px-5 py-4 dark:border-zinc-800 dark:bg-zinc-900">
          <div className="min-w-0">
            {eyebrow && (
              <p className="m-0 mb-1 flex items-center gap-2 font-mono text-[11px] font-medium uppercase tracking-[0.12em] text-slate-500 dark:text-zinc-400">
                <span className="h-1.5 w-1.5 bg-tech-green" aria-hidden="true" />
                {eyebrow}
              </p>
            )}
            <h2
              id={titleId}
              className="m-0 text-base font-semibold tracking-tight text-black dark:text-white"
            >
              {title}
            </h2>
            {subtitle && (
              <p className="m-0 mt-1 text-xs leading-5 text-slate-600 dark:text-zinc-400">
                {subtitle}
              </p>
            )}
          </div>

          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-sm border border-slate-200 bg-white text-slate-600 transition-colors duration-150 hover:border-black hover:bg-black hover:text-tech-green active:translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-300 dark:hover:border-tech-green"
          >
            <XMarkIcon className="h-4 w-4" aria-hidden="true" />
          </button>
        </header>

        <div className="flex-1 overflow-y-auto px-5 py-5">{children}</div>

        <footer className="flex items-center justify-between border-t border-slate-200 bg-slate-50 px-5 py-3 dark:border-zinc-800 dark:bg-zinc-900">
          <span className="font-mono text-[11px] text-slate-500 dark:text-zinc-500">
            ESC TO CLOSE
          </span>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-8 items-center justify-center rounded-sm border border-black bg-black px-3.5 font-mono text-xs font-medium text-tech-green transition-colors hover:bg-zinc-900 active:translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green focus-visible:ring-offset-1"
          >
            Done
          </button>
        </footer>
      </div>
    </div>
  );
};
