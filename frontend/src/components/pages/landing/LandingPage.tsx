import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { animated, useSpring } from 'react-spring';
import { ArrowRightIcon, MoonIcon, SunIcon } from '@heroicons/react/24/outline';
import { useAuth } from '../../../hooks/useAuth';
import { useTheme } from '../../../hooks/useTheme';
import {
  LLM_PROVIDERS,
  MULTIMODAL_CAPABILITIES,
  PIPELINE_STAGES,
} from './demoData';
import { StudioWorkbench } from './StudioWorkbench';
import { AgenticRagShowcase } from './AgenticRagShowcase';
import { ProviderLogo } from './ProviderLogo';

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
  const primaryCtaLabel = isAuthenticated ? 'Open studio' : 'Start transcribing';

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
                  Video that remembers everything.
                </h1>
                <p className="lp-hero-lead lp-hero-enter lp-hero-enter--delay-1">
                  Who spoke, what appeared on screen, and when the room laughed.
                  Upload once, then search or ask anything with clickable
                  timestamps.
                </p>
                <Link
                  to={primaryCtaTo}
                  className="lp-cta lp-hero-enter lp-hero-enter--delay-2"
                >
                  <span>{primaryCtaLabel}</span>
                  <ArrowRightIcon className="lp-cta-arrow" aria-hidden="true" />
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
                How a job runs.
              </h2>
              <p className="lp-section-lead">
                Cloud Run L4 GPUs handle transcription, diarization, and
                indexing. Supabase pushes progress updates to your browser as
                each chunk finishes.
              </p>

              <div className="lp-pipeline-grid">
                <div
                  className="lp-step-list"
                  role="tablist"
                  aria-label="Processing pipeline steps"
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
              <h2 className="lp-h2">
                Index what appears on screen and in the audio.
              </h2>
              <p className="lp-section-lead">
                AI Subs runs face detection, frame captioning, and acoustic
                tagging alongside speech recognition so chat answers cover
                visuals and sound.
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

          {/* Bring your own model band */}
          <section id="models" className="lp-section">
            <div className="lp-container lp-reveal">
              <h2 className="lp-h2">Bring your own LLM provider.</h2>
              <p className="lp-section-lead">
                Add your own API key, stored encrypted per user, or connect a
                local Ollama server. You can change chat models without
                re-transcribing the video.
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

          {/* Closing CTA */}
          <section className="lp-closing">
            <div className="lp-container lp-reveal">
              <h2 className="lp-h2">
                Upload your first video.
              </h2>
              <p className="lp-closing-lead">
                Create an account to transcribe a file, tag speakers, and
                download SRT or WebVTT subtitles.
              </p>
              <Link to={primaryCtaTo} className="lp-cta">
                <span>
                  {isAuthenticated ? 'Open studio' : 'Create an account'}
                </span>
                <ArrowRightIcon className="lp-cta-arrow" aria-hidden="true" />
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
              src="/subtitle-icon.svg?v=5"
              alt=""
              aria-hidden="true"
              className="lp-brand-icon lp-brand-icon--footer"
              width={26}
              height={26}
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
