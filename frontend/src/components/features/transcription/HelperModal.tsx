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
        className="fixed inset-0 bg-black/55 backdrop-blur-md animate-fade-in"
        onClick={onClose}
        aria-hidden="true"
      />

      <div className="relative z-10 flex max-h-[calc(100vh-2rem)] w-full max-w-xl flex-col overflow-hidden rounded-xl border border-black/[0.12] bg-[#F4F2ED] shadow-2xl animate-slide-in-right dark:border-white/[0.1] dark:bg-[#141412] sm:max-h-[calc(100vh-3rem)]">
        <header className="flex items-start justify-between gap-4 border-b border-black/[0.07] px-6 py-5 dark:border-white/[0.07]">
          <div className="min-w-0">
            {eyebrow && (
              <p className="m-0 mb-1 font-mono text-[10px] uppercase tracking-[0.18em] text-[#8A867D] dark:text-[#6E6B64]">
                {eyebrow}
              </p>
            )}
            <h2
              id={titleId}
              className="m-0 text-lg font-medium tracking-[-0.02em] text-[#141412] dark:text-[#F2F0EC]"
            >
              {title}
            </h2>
            {subtitle && (
              <p className="m-0 mt-1 text-xs leading-5 text-[#6E6B64] dark:text-[#8E8B82]">
                {subtitle}
              </p>
            )}
          </div>

          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-black/[0.09] text-[#6E6B64] transition-colors duration-150 hover:bg-black/[0.05] hover:text-[#141412] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 dark:border-white/[0.1] dark:text-[#8E8B82] dark:hover:bg-white/[0.07] dark:hover:text-[#F2F0EC]"
          >
            <XMarkIcon className="h-4 w-4" aria-hidden="true" />
          </button>
        </header>

        <div className="flex-1 overflow-y-auto px-6 py-5">{children}</div>

        <footer className="flex items-center justify-between border-t border-black/[0.07] px-6 py-3.5 dark:border-white/[0.07]">
          <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-[#8A867D] dark:text-[#6B6860]">
            Esc to close
          </span>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-8 items-center justify-center rounded-full bg-[#141412] px-4 text-xs font-medium text-[#F2F0EC] transition-opacity hover:opacity-85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 dark:bg-[#F2F0EC] dark:text-[#11110F]"
          >
            Done
          </button>
        </footer>
      </div>
    </div>
  );
};
