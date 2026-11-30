import React, { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { MoonIcon, SunIcon } from '@heroicons/react/24/outline';
import { useAuth } from '../../../hooks/useAuth';
import { useTheme } from '../../../hooks/useTheme';
import {
  LLM_PROVIDERS,
  MULTIMODAL_CAPABILITIES,
  PIPELINE_STAGES,
} from './demoData';
import { StudioWorkbench } from './StudioWorkbench';

const NAV_SECTIONS = [
  { id: 'workflow', label: 'Workflow' },
  { id: 'capabilities', label: 'Capabilities' },
  { id: 'models', label: 'Models' },
] as const;

export const LandingPage: React.FC = () => {
  const { isAuthenticated } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const [scrolled, setScrolled] = useState(false);
  const [activeStageId, setActiveStageId] = useState(PIPELINE_STAGES[0].id);
  const [activeSection, setActiveSection] = useState<string | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onScroll = () => {
      setScrolled(window.scrollY > 12);
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  useEffect(() => {
    const container = rootRef.current;
    if (!container) return;

    const revealEls = Array.from(container.querySelectorAll<HTMLElement>('.lp-reveal'));
    if (typeof IntersectionObserver === 'undefined') {
      revealEls.forEach((el) => el.classList.add('is-visible'));
      return;
    }

    const revealObserver = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-visible');
            revealObserver.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.12, rootMargin: '0px 0px -40px 0px' }
    );

    revealEls.forEach((el) => revealObserver.observe(el));

    const sectionEls = NAV_SECTIONS.map((s) => document.getElementById(s.id)).filter(
      (el): el is HTMLElement => el !== null
    );

    const navObserver = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((e) => e.isIntersecting)
          .sort((a, b) => b.intersectionRatio - a.intersectionRatio);
        if (visible.length > 0) {
          setActiveSection(visible[0].target.id);
        }
      },
      { threshold: [0.2, 0.5], rootMargin: '-80px 0px -45% 0px' }
    );

    sectionEls.forEach((el) => navObserver.observe(el));

    return () => {
      revealObserver.disconnect();
      navObserver.disconnect();
    };
  }, []);

  const handleSectionLinkClick = (
    event: React.MouseEvent<HTMLAnchorElement>,
    sectionId: string
  ) => {
    const target = document.getElementById(sectionId);
    if (!target) return;
    event.preventDefault();
    const prefersReducedMotion =
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    target.scrollIntoView({
      behavior: prefersReducedMotion ? 'auto' : 'smooth',
      block: 'start',
    });
    setActiveSection(sectionId);
    window.history.replaceState(null, '', `#${sectionId}`);
  };

  const activeStage =
    PIPELINE_STAGES.find((stage) => stage.id === activeStageId) ??
    PIPELINE_STAGES[0];

  const primaryCtaTo = isAuthenticated ? '/' : '/register';
  const primaryCtaLabel = isAuthenticated ? 'Open studio' : 'Start transcribing';

  return (
    <div ref={rootRef} className="lp-root">
      <div className="lp-hero-wash">
        {/* Single-line borderless header with clean scroll separation */}
        <header className={`lp-header ${scrolled ? 'is-scrolled' : ''}`}>
          <div className="lp-container lp-header-inner">
            <Link to="/" className="lp-brand">
              <img
                src="/subtitle-icon.svg?v=3"
                alt=""
                aria-hidden="true"
                className="lp-brand-icon"
                width={28}
                height={28}
              />
              <span>AI Subs</span>
            </Link>

            <nav className="lp-nav" aria-label="Primary navigation">
              {NAV_SECTIONS.map((section) => (
                <a
                  key={section.id}
                  href={`#${section.id}`}
                  onClick={(e) => handleSectionLinkClick(e, section.id)}
                  className={`lp-nav-link ${activeSection === section.id ? 'is-active' : ''}`}
                >
                  {section.label}
                </a>
              ))}
            </nav>

            <div className="lp-header-actions">
              <button
                type="button"
                onClick={toggleTheme}
                className="lp-theme-btn"
                aria-label={
                  theme === 'dark'
                    ? 'Switch to light theme'
                    : 'Switch to dark theme'
                }
              >
                {theme === 'dark' ? (
                  <SunIcon className="w-[18px] h-[18px]" aria-hidden="true" />
                ) : (
                  <MoonIcon className="w-[18px] h-[18px]" aria-hidden="true" />
                )}
              </button>

              {!isAuthenticated && (
                <Link to="/login" className="lp-nav-link">
                  Sign in
                </Link>
              )}

              <Link to={primaryCtaTo} className="lp-cta lp-cta--compact">
                {isAuthenticated ? 'Open studio' : 'Get started'}
              </Link>
            </div>
          </div>
        </header>

        {/* Monumental centered hero + wide interactive studio workbench */}
        <main>
          <section className="lp-hero">
            <div className="lp-container">
              <div className="lp-hero-copy">
                <h1 className="lp-h1 lp-hero-enter">
                  Every word, voice, and frame, searchable.
                </h1>
                <p className="lp-hero-lead lp-hero-enter lp-hero-enter--delay-1">
                  Transcribe long-form video on dedicated GPUs, identify every
                  speaker, and ask grounded questions with instant timestamp
                  citations.
                </p>
                <Link
                  to={primaryCtaTo}
                  className="lp-cta lp-hero-enter lp-hero-enter--delay-2"
                >
                  {primaryCtaLabel}
                </Link>
              </div>

              <div className="lp-hero-stage lp-hero-enter lp-hero-enter--delay-3">
                <StudioWorkbench />
              </div>
            </div>
          </section>

          {/* Interactive 4-step workflow stage */}
          <section id="workflow" className="lp-section">
            <div className="lp-container lp-reveal">
              <h2 className="lp-h2">
                From raw footage to a searchable archive.
              </h2>
              <p className="lp-section-lead">
                Heavy inference runs on isolated Cloud Run L4 GPUs while your
                library stays fast, resumable, and synced in real time.
              </p>

              <div className="lp-pipeline-grid">
                <div
                  className="lp-step-list"
                  role="tablist"
                  aria-label="Processing pipeline steps"
                >
                  {PIPELINE_STAGES.map((stage) => {
                    const selected = stage.id === activeStage.id;
                    return (
                      <button
                        key={stage.id}
                        type="button"
                        role="tab"
                        aria-selected={selected}
                        className="lp-step-tab"
                        onClick={() => setActiveStageId(stage.id)}
                      >
                        <span className="lp-step-num">{stage.stepNumber}</span>
                        <span className="lp-step-title">{stage.title}</span>
                        {selected && (
                          <span className="lp-step-summary lp-swap">
                            {stage.summary}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>

                <div className="lp-pipeline-stage">
                  {PIPELINE_STAGES.map((stage) => {
                    const isActive = stage.id === activeStage.id;
                    return (
                      <div
                        key={stage.id}
                        className={`lp-pipeline-panel ${isActive ? 'is-active' : ''}`}
                        role="tabpanel"
                        aria-hidden={!isActive}
                      >
                        <h3 className="lp-panel-heading">{stage.heading}</h3>
                        <p className="lp-panel-body">{stage.description}</p>
                        <ul className="lp-detail-list">
                          {stage.details.map((detail) => (
                            <li key={detail.label} className="lp-detail-item">
                              <span className="lp-detail-label">{detail.label}</span>
                              <span className="lp-detail-value">{detail.value}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          </section>

          {/* Multimodal intelligence spread */}
          <section id="capabilities" className="lp-section">
            <div className="lp-container lp-reveal">
              <h2 className="lp-h2">See beyond the spoken track.</h2>
              <p className="lp-section-lead">
                Dialogue is only half the recording. AI Subs indexes faces,
                visual frames, and non-speech audio cues so your questions stay
                grounded in the full video.
              </p>

              <div className="lp-multimodal-grid">
                <figure className="lp-editorial-figure">
                  <img
                    src="/landing/film-desk.jpg"
                    alt="Sunlit film editor desk with a cinema lens, 35mm film strips, and an open notebook"
                    width={1280}
                    height={720}
                    loading="lazy"
                  />
                  <figcaption className="lp-editorial-caption">
                    Built for editors, journalists, and podcast producers
                    working across long interviews and multi-speaker shoots.
                  </figcaption>
                </figure>

                <div className="lp-capability-list">
                  {MULTIMODAL_CAPABILITIES.map((cap) => (
                    <div key={cap.title} className="lp-capability-item">
                      <h3 className="lp-capability-title">{cap.title}</h3>
                      <p className="lp-capability-desc">{cap.description}</p>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </section>

          {/* Bring your own model band */}
          <section id="models" className="lp-section">
            <div className="lp-container lp-reveal">
              <h2 className="lp-h2">Run chat on the model you trust.</h2>
              <p className="lp-section-lead">
                Connect your own encrypted API key for cloud providers or point
                to a local Ollama instance. Switch models per workflow without
                re-processing your transcripts.
              </p>

              <div className="lp-providers-grid">
                {LLM_PROVIDERS.map((provider) => (
                  <div key={provider.name} className="lp-provider-cell">
                    <span className="lp-provider-name">{provider.name}</span>
                    <span className="lp-provider-role">{provider.role}</span>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Closing CTA */}
          <section className="lp-closing">
            <div className="lp-container lp-reveal">
              <h2 className="lp-h2">
                Turn hours of footage into answers in minutes.
              </h2>
              <p className="lp-closing-lead">
                Create an account to upload your first file, explore speaker
                diarization, and export clean subtitles.
              </p>
              <Link to={primaryCtaTo} className="lp-cta">
                {isAuthenticated ? 'Open studio' : 'Create an account'}
              </Link>
            </div>
          </section>
        </main>
      </div>

      {/* Minimal footer */}
      <footer className="lp-footer">
        <div className="lp-container lp-footer-inner">
          <Link to="/" className="lp-brand">
            <img
              src="/subtitle-icon.svg?v=3"
              alt=""
              aria-hidden="true"
              className="lp-brand-icon"
              width={24}
              height={24}
            />
            <span>AI Subs</span>
          </Link>

          <span className="lp-footer-note">
            AI Subtitle Studio
          </span>
        </div>
      </footer>
    </div>
  );
};
