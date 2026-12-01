import React from 'react';
import { Link } from 'react-router-dom';
import { SITE_CONFIG } from '../landing/demoData';

interface LegalLayoutProps {
  title: string;
  updatedLabel: string;
  children: React.ReactNode;
}

export const LegalLayout: React.FC<LegalLayoutProps> = ({
  title,
  updatedLabel,
  children,
}) => {
  return (
    <div className="min-h-screen bg-base text-text-primary font-sans text-base leading-relaxed">
      <header className="sticky top-0 z-40 border-b border-border-subtle lp-header-scrolled">
        <div className="w-full max-w-page mx-auto px-5 sm:px-10 flex items-center justify-between gap-6 h-[68px]">
          <Link
            to="/"
            className="inline-flex items-center gap-2.5 text-text-primary text-[1.1875rem] font-bold tracking-[-0.025em] whitespace-nowrap"
          >
            <img
              src="/subtitle-icon.svg?v=5"
              alt=""
              aria-hidden="true"
              className="w-8 h-8 rounded-lg block"
              width={32}
              height={32}
            />
            <span>AI Subs</span>
          </Link>

          <div className="flex items-center gap-4">
            <Link
              to="/demo"
              className="text-sm font-medium text-text-secondary hover:text-text-primary transition-colors"
            >
              Apollo 11 demo
            </Link>
            <Link
              to="/register"
              className="inline-flex items-center justify-center h-9 px-4 rounded-md bg-text-primary text-base dark:bg-accent dark:text-accent-text text-sm font-semibold whitespace-nowrap transition hover:opacity-90"
            >
              Try it free
            </Link>
          </div>
        </div>
      </header>

      <main className="w-full max-w-page mx-auto px-5 sm:px-10 py-14 sm:py-20">
        <article className="max-w-3xl">
          <p className="text-sm mb-3 text-text-tertiary">{updatedLabel}</p>
          <h1 className="font-serif text-[clamp(1.875rem,3.2vw,2.5rem)] font-medium leading-[1.08] tracking-[-0.028em] text-text-primary mb-10">
            {title}
          </h1>
          <div className="space-y-8 text-base leading-relaxed text-text-secondary">
            {children}
          </div>
        </article>
      </main>

      <footer className="border-t border-border-subtle py-8">
        <div className="w-full max-w-page mx-auto px-5 sm:px-10 flex flex-wrap items-center justify-between gap-5">
          <Link
            to="/"
            className="inline-flex items-center gap-2 text-text-primary text-lg font-bold tracking-[-0.025em]"
          >
            <img
              src="/subtitle-icon.svg?v=5"
              alt=""
              aria-hidden="true"
              className="w-[26px] h-[26px] rounded-[7px] block"
              width={26}
              height={26}
            />
            <span>AI Subs</span>
          </Link>
          <div className="flex items-center gap-6 text-sm">
            <Link
              to="/privacy"
              className="text-text-secondary hover:text-text-primary transition-colors"
            >
              Privacy policy
            </Link>
            <Link
              to="/terms"
              className="text-text-secondary hover:text-text-primary transition-colors"
            >
              Terms
            </Link>
            <a
              href={`mailto:${SITE_CONFIG.contactEmail}`}
              className="text-text-secondary hover:text-text-primary transition-colors"
            >
              Contact
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
};
