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
    <div className="lp-root">
      <header className="lp-header is-scrolled">
        <div className="lp-container lp-header-inner">
          <Link to="/" className="lp-brand">
            <img
              src="/subtitle-icon.svg?v=5"
              alt=""
              aria-hidden="true"
              className="lp-brand-icon"
              width={32}
              height={32}
            />
            <span>AI Subs</span>
          </Link>

          <div className="lp-header-actions">
            <Link to="/demo" className="lp-nav-link">
              Apollo 11 demo
            </Link>
            <Link to="/register" className="lp-cta lp-cta--compact">
              Try it free
            </Link>
          </div>
        </div>
      </header>

      <main className="lp-container py-14 sm:py-20">
        <article className="max-w-3xl">
          <p
            className="text-sm mb-3"
            style={{ color: 'var(--text-tertiary)' }}
          >
            {updatedLabel}
          </p>
          <h1 className="lp-h2 mb-10">{title}</h1>
          <div
            className="space-y-8 text-base leading-relaxed"
            style={{ color: 'var(--text-secondary)' }}
          >
            {children}
          </div>
        </article>
      </main>

      <footer className="lp-footer">
        <div className="lp-container lp-footer-signoff" style={{ paddingTop: 0 }}>
          <Link to="/" className="lp-brand">
            <img
              src="/subtitle-icon.svg?v=5"
              alt=""
              aria-hidden="true"
              className="lp-brand-icon lp-brand-icon--footer"
              width={26}
              height={26}
            />
            <span>AI Subs</span>
          </Link>
          <div className="flex items-center gap-6 text-sm">
            <Link to="/privacy" className="lp-footer-link">
              Privacy policy
            </Link>
            <Link to="/terms" className="lp-footer-link">
              Terms
            </Link>
            <a
              href={`mailto:${SITE_CONFIG.contactEmail}`}
              className="lp-footer-link"
            >
              Contact
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
};
