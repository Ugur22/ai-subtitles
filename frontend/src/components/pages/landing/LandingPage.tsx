import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { animated, useSpring } from 'react-spring';
import {
  ArrowRightIcon,
  ChevronDownIcon,
  MoonIcon,
  SunIcon,
} from '@heroicons/react/24/outline';
import { useAuth } from '../../../hooks/useAuth';
import { useTheme } from '../../../hooks/useTheme';
import {
  AUDIENCE_USE_CASES,
  FAQ_ITEMS,
  LLM_PROVIDERS,
  MULTIMODAL_CAPABILITIES,
  PIPELINE_STAGES,
  SITE_CONFIG,
} from './demoData';
import { StudioWorkbench } from './StudioWorkbench';
import { AgenticRagShowcase } from './AgenticRagShowcase';
import { ProviderLogo } from './ProviderLogo';

const NAV_SECTIONS = [
  { id: 'workflow', label: 'How it works' },
  { id: 'capabilities', label: 'Features' },
  { id: 'faq', label: 'FAQ' },
] as const;

const GitHubMark: React.FC<{ className?: string }> = ({ className }) => (
  <svg
    viewBox="0 0 24 24"
    fill="currentColor"
    className={className}
    aria-hidden="true"
  >
    <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0 1 12 6.844a9.59 9.59 0 0 1 2.504.337c1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.02 10.02 0 0 0 22 12.017C22 6.484 17.522 2 12 2Z" />
  </svg>
);

export const LandingPage: React.FC = () => {
  const { isAuthenticated } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const [scrolled, setScrolled] = useState(false);
  const [activeStageId, setActiveStageId] = useState(PIPELINE_STAGES[0].id);
  const [activeSection, setActiveSection] = useState<string | null>(null);
  const [openFaqId, setOpenFaqId] = useState<string | null>(FAQ_ITEMS[0].id);
  const [githubStars, setGithubStars] = useState<number | null>(null);
  const [isThemeTransitioning, setIsThemeTransitioning] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const themeTimerRef = useRef<number | null>(null);
  const stepRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [stepRail, setStepRail] = useState({ y: 0, height: 0, ready: false });

  const prefersReducedMotion =
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const measureStepRail = useCallback(() => {
    const el = stepRefs.current[activeStageId];
    if (!el) return;
    setStepRail({
      y: el.offsetTop + 12,
      height: Math.max(0, el.offsetHeight - 24),
      ready: el.offsetHeight > 0,
    });
  }, [activeStageId]);

  useLayoutEffect(() => {
    measureStepRail();
    window.addEventListener('resize', measureStepRail);
    const activeEl = stepRefs.current[activeStageId];
    const observer =
      activeEl && typeof ResizeObserver !== 'undefined'
        ? new ResizeObserver(measureStepRail)
        : null;
    if (observer && activeEl) {
      observer.observe(activeEl);
    }
    return () => {
      window.removeEventListener('resize', measureStepRail);
      observer?.disconnect();
    };
  }, [activeStageId, measureStepRail]);

  const stepRailSpring = useSpring({
    y: stepRail.y,
    height: stepRail.height,
    opacity: stepRail.ready ? 1 : 0,
    immediate: prefersReducedMotion || !stepRail.ready,
    config: { tension: 360, friction: 38 }, // critically damped (damping ≈ 1.0)
  });

  useEffect(() => {
    const onScroll = () => {
      setScrolled(window.scrollY > 12);
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  useEffect(() => {
    if (typeof fetch !== 'function' || import.meta.env.MODE === 'test') return;
    let cancelled = false;
    fetch(`https://api.github.com/repos/${SITE_CONFIG.githubRepoSlug}`)
      .then((res) => (res.ok ? res.json() : null))
      .then((data: { stargazers_count?: unknown } | null) => {
        if (!cancelled && data && typeof data.stargazers_count === 'number') {
          setGithubStars(data.stargazers_count);
        }
      })
      .catch(() => {
        // Silently fall back to icon-only GitHub link when offline or rate-limited
      });
    return () => {
      cancelled = true;
    };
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
    const reduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    target.scrollIntoView({
      behavior: reduced ? 'auto' : 'smooth',
      block: 'start',
    });
    setActiveSection(sectionId);
    window.history.replaceState(null, '', `#${sectionId}`);
  };

  const activeStage =
    PIPELINE_STAGES.find((stage) => stage.id === activeStageId) ??
    PIPELINE_STAGES[0];

  useEffect(() => {
    return () => {
      if (themeTimerRef.current !== null) {
        window.clearTimeout(themeTimerRef.current);
      }
    };
  }, []);

  const handleToggleTheme = () => {
    if (prefersReducedMotion) {
      toggleTheme();
      return;
    }
    setIsThemeTransitioning(true);
    if (themeTimerRef.current !== null) {
      window.clearTimeout(themeTimerRef.current);
    }
    window.requestAnimationFrame(() => {
      toggleTheme();
    });
    themeTimerRef.current = window.setTimeout(() => {
      setIsThemeTransitioning(false);
      themeTimerRef.current = null;
    }, 640);
  };

  const primaryCtaTo = isAuthenticated ? '/' : '/register';
  const primaryCtaLabel = isAuthenticated ? 'Open studio' : 'Try it free';

  return (
    <div
      ref={rootRef}
      className={`lp-root ${isThemeTransitioning ? 'is-theme-transitioning' : ''}`}
    >
      <div className="lp-hero-wash">
        {/* Single-line borderless header with clean scroll separation */}
        <header className={`lp-header ${scrolled ? 'is-scrolled' : ''}`}>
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
                onClick={handleToggleTheme}
                className={`lp-theme-btn ${theme === 'dark' ? 'is-dark' : 'is-light'}`}
                aria-label={
                  theme === 'dark'
                    ? 'Switch to light theme'
                    : 'Switch to dark theme'
                }
              >
                <span className="lp-theme-icon lp-theme-icon--sun" aria-hidden="true">
                  <SunIcon className="w-[18px] h-[18px]" />
                </span>
                <span className="lp-theme-icon lp-theme-icon--moon" aria-hidden="true">
                  <MoonIcon className="w-[18px] h-[18px]" />
                </span>
              </button>

              <a
                href={SITE_CONFIG.githubRepoUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="lp-github-pill"
                aria-label={
                  githubStars !== null
                    ? `AI Subs on GitHub (${githubStars} stars)`
                    : 'AI Subs on GitHub'
                }
              >
                <GitHubMark className="w-4 h-4" />
                {githubStars !== null && (
                  <span className="lp-tabular">{githubStars.toLocaleString()}</span>
                )}
              </a>

              {!isAuthenticated && (
                <Link to="/login" className="lp-nav-link">
                  Sign in
                </Link>
              )}

              <Link to={primaryCtaTo} className="lp-cta lp-cta--compact">
                {primaryCtaLabel}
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
                  Video that remembers everything.
                </h1>
                <p className="lp-hero-lead lp-hero-enter lp-hero-enter--delay-1">
                  Who spoke, what appeared on screen, and when the room laughed.
                  Upload once, then search or ask anything with clickable
                  timestamps.
                </p>
                <div className="lp-hero-cta-row lp-hero-enter lp-hero-enter--delay-2">
                  <Link to={primaryCtaTo} className="lp-cta">
                    <span>{primaryCtaLabel}</span>
                    <ArrowRightIcon className="lp-cta-arrow" aria-hidden="true" />
                  </Link>
                  <Link to="/demo" className="lp-secondary-link">
                    Explore the Apollo 11 demo →
                  </Link>
                </div>
                <p className="lp-hero-reassurance lp-hero-enter lp-hero-enter--delay-2">
                  Free to try · No credit card · Handles files up to{' '}
                  {SITE_CONFIG.betaMaxFileHours} hours
                </p>
              </div>

              <div className="lp-hero-stage lp-hero-enter lp-hero-enter--delay-3">
                <StudioWorkbench />
              </div>

              {/* Who it's for strip */}
              <div className="lp-audience-strip" aria-label="Who AI Subs is for">
                {AUDIENCE_USE_CASES.map((item) => (
                  <div key={item.audience} className="lp-audience-item">
                    <h2 className="lp-audience-title">{item.audience}</h2>
                    <p className="lp-audience-desc">{item.useCase}</p>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Interactive 4-step workflow stage */}
          <section id="workflow" className="lp-section">
            <div className="lp-container lp-reveal">
              <h2 className="lp-h2">Upload once. Walk away.</h2>
              <p className="lp-section-lead">
                Drop in a multi-hour recording and close the tab. Progress is
                saved as it goes, so long files never restart from zero.
              </p>

              <div className="lp-pipeline-grid">
                <div
                  className="lp-step-list"
                  role="tablist"
                  aria-label="How AI Subs works"
                >
                  <animated.span
                    className="lp-step-indicator"
                    aria-hidden="true"
                    style={{
                      height: stepRailSpring.height,
                      opacity: stepRailSpring.opacity,
                      transform: stepRailSpring.y.to((y) => `translateY(${y}px)`),
                    }}
                  />
                  {PIPELINE_STAGES.map((stage) => {
                    const selected = stage.id === activeStage.id;
                    return (
                      <button
                        key={stage.id}
                        ref={(el) => {
                          stepRefs.current[stage.id] = el;
                        }}
                        type="button"
                        role="tab"
                        aria-selected={selected}
                        className="lp-step-tab"
                        onClick={() => setActiveStageId(stage.id)}
                      >
                        <span className="lp-step-num">{stage.stepNumber}</span>
                        <span className="lp-step-title">{stage.title}</span>
                        <span
                          className={`lp-step-summary-wrap ${selected ? 'is-open' : ''}`}
                          aria-hidden={!selected}
                        >
                          <span className="lp-step-summary">{stage.summary}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>

                <div>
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
                  <p className="lp-under-hood">
                    Under the hood: Cloud Run L4 GPUs, Supabase Realtime,{' '}
                    <a
                      href={SITE_CONFIG.githubRepoUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="lp-inline-link"
                    >
                      open source on GitHub
                    </a>
                    .
                  </p>
                </div>
              </div>
            </div>
          </section>

          {/* Multimodal intelligence spread */}
          <section id="capabilities" className="lp-section">
            <div className="lp-container lp-reveal">
              <h2 className="lp-h2">
                Find any moment by what was said, shown or heard.
              </h2>
              <p className="lp-section-lead">
                Face detection, scene indexing, and sound cues run alongside
                speech recognition so you can search every layer of a recording.
              </p>

              <div className="lp-capability-list">
                {MULTIMODAL_CAPABILITIES.map((cap) => (
                  <div key={cap.title} className="lp-capability-item">
                    <h3 className="lp-capability-title">{cap.title}</h3>
                    <p className="lp-capability-desc">{cap.description}</p>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Agentic multimodal retrieval storytelling */}
          <section id="retrieval" className="lp-section">
            <div className="lp-container lp-reveal">
              <h2 className="lp-h2">It knows where to look.</h2>
              <p className="lp-section-lead">
                Some answers are spoken. Others are hidden in a frame, a silent
                moment, or the wider story. The AI knows when to look further.
              </p>

              <AgenticRagShowcase />
            </div>
          </section>

          {/* AI model provider band */}
          <section id="models" className="lp-section">
            <div className="lp-container lp-reveal">
              <h2 className="lp-h2">Choose the AI that answers your questions.</h2>
              <p className="lp-section-lead">
                Works right away with Grok, no setup needed. Prefer another
                model? Add your own key for Anthropic, OpenAI, Groq, or
                DeepSeek, or run it locally with Ollama.
              </p>

              <div className="lp-providers-grid">
                {LLM_PROVIDERS.map((provider) => (
                  <div key={provider.id} className="lp-provider-cell">
                    <span className="lp-provider-logo-wrap">
                      <ProviderLogo id={provider.id} className="lp-provider-logo" />
                    </span>
                    <span className="lp-provider-name">{provider.name}</span>
                    <span className="lp-provider-role">{provider.role}</span>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* FAQ accordion */}
          <section id="faq" className="lp-section">
            <div className="lp-container lp-reveal">
              <h2 className="lp-h2">Frequently asked questions.</h2>
              <p className="lp-section-lead">
                Cost, privacy, file limits, and self-hosting details.
              </p>

              <div className="lp-faq-list">
                {FAQ_ITEMS.map((item) => {
                  const isOpen = openFaqId === item.id;
                  const panelId = `faq-panel-${item.id}`;
                  return (
                    <div key={item.id} className="lp-faq-item">
                      <button
                        type="button"
                        className="lp-faq-trigger"
                        aria-expanded={isOpen}
                        aria-controls={panelId}
                        onClick={() =>
                          setOpenFaqId((prev) => (prev === item.id ? null : item.id))
                        }
                      >
                        <span className="lp-faq-question">{item.question}</span>
                        <ChevronDownIcon
                          className={`lp-faq-chevron ${isOpen ? 'is-open' : ''}`}
                          aria-hidden="true"
                        />
                      </button>
                      <div
                        id={panelId}
                        className={`lp-faq-answer-wrap ${isOpen ? 'is-open' : ''}`}
                        aria-hidden={!isOpen}
                      >
                        <p className="lp-faq-answer">{item.answer}</p>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </section>

          {/* Closing CTA */}
          <section className="lp-closing">
            <div className="lp-container lp-reveal">
              <h2 className="lp-h2">Upload your first video.</h2>
              <p className="lp-closing-lead">
                Transcribe a recording, separate speakers, and export SRT or
                WebVTT subtitles — or explore the Apollo 11 demo first.
              </p>
              <div className="lp-hero-cta-row">
                <Link to={primaryCtaTo} className="lp-cta">
                  <span>{primaryCtaLabel}</span>
                  <ArrowRightIcon className="lp-cta-arrow" aria-hidden="true" />
                </Link>
                <Link to="/demo" className="lp-secondary-link">
                  Explore the Apollo 11 demo →
                </Link>
              </div>
            </div>
          </section>
        </main>
      </div>

      {/* 4-column footer + sign-off */}
      <footer className="lp-footer">
        <div className="lp-container">
          <div className="lp-footer-grid">
            <div className="lp-footer-col">
              <h3 className="lp-footer-heading">Product</h3>
              <ul className="lp-footer-list">
                <li>
                  <a
                    href="#workflow"
                    onClick={(e) => handleSectionLinkClick(e, 'workflow')}
                    className="lp-footer-link"
                  >
                    How it works
                  </a>
                </li>
                <li>
                  <a
                    href="#capabilities"
                    onClick={(e) => handleSectionLinkClick(e, 'capabilities')}
                    className="lp-footer-link"
                  >
                    Features
                  </a>
                </li>
                <li>
                  <a
                    href="#faq"
                    onClick={(e) => handleSectionLinkClick(e, 'faq')}
                    className="lp-footer-link"
                  >
                    FAQ
                  </a>
                </li>
                <li>
                  <Link to="/demo" className="lp-footer-link">
                    Apollo 11 demo
                  </Link>
                </li>
              </ul>
            </div>

            <div className="lp-footer-col">
              <h3 className="lp-footer-heading">Open source</h3>
              <ul className="lp-footer-list">
                <li>
                  <a
                    href={SITE_CONFIG.githubRepoUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="lp-footer-link"
                  >
                    GitHub repo
                  </a>
                </li>
                <li>
                  <a
                    href={SITE_CONFIG.selfHostingGuideUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="lp-footer-link"
                  >
                    Self-hosting guide
                  </a>
                </li>
                <li>
                  <a
                    href={SITE_CONFIG.reportIssueUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="lp-footer-link"
                  >
                    Report an issue
                  </a>
                </li>
              </ul>
            </div>

            <div className="lp-footer-col">
              <h3 className="lp-footer-heading">Built by</h3>
              <ul className="lp-footer-list">
                <li>
                  <a
                    href={SITE_CONFIG.authorSiteUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="lp-footer-link"
                  >
                    ugurertas.nl
                  </a>
                </li>
                <li>
                  <a
                    href={SITE_CONFIG.linkedinUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="lp-footer-link"
                  >
                    LinkedIn
                  </a>
                </li>
                <li>
                  <a
                    href={`mailto:${SITE_CONFIG.contactEmail}`}
                    className="lp-footer-link"
                  >
                    Contact
                  </a>
                </li>
              </ul>
            </div>

            <div className="lp-footer-col">
              <h3 className="lp-footer-heading">Legal</h3>
              <ul className="lp-footer-list">
                <li>
                  <Link to="/privacy" className="lp-footer-link">
                    Privacy policy
                  </Link>
                </li>
                <li>
                  <Link to="/terms" className="lp-footer-link">
                    Terms
                  </Link>
                </li>
              </ul>
            </div>
          </div>

          <div className="lp-footer-signoff">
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
            <p className="lp-footer-note">
              Built in Rotterdam by Ugur Ertas ·{' '}
              <a
                href={SITE_CONFIG.githubRepoUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="lp-inline-link"
              >
                Open source on GitHub
              </a>{' '}
              · Apollo 11 footage courtesy of NASA (public domain).
            </p>
          </div>
        </div>
      </footer>
    </div>
  );
};
