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

const CTA_BASE =
  'group inline-flex items-center justify-center gap-2 rounded-md border border-transparent bg-text-primary text-base dark:bg-accent dark:text-accent-text text-sm font-semibold tracking-[-0.01em] whitespace-nowrap transition duration-150 hover:opacity-90 hover:-translate-y-px active:scale-[0.97]';

const INLINE_LINK =
  'text-text-secondary underline underline-offset-[3px] decoration-border-default transition-colors hover:text-text-primary hover:decoration-accent';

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
    config: { tension: 360, friction: 38 },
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
      className={`min-h-screen bg-base text-text-primary font-sans text-base leading-relaxed overflow-x-clip relative transition-colors duration-300 ${
        isThemeTransitioning ? 'lp-theme-transitioning' : ''
      }`}
    >
      <div className="lp-hero-wash">
        {/* Single-line borderless header with clean scroll separation */}
        <header
          className={`sticky top-0 z-40 border-b transition-colors duration-200 ${
            scrolled
              ? 'lp-header-scrolled border-border-subtle'
              : 'border-transparent bg-transparent'
          }`}
        >
          <div className="w-full max-w-page mx-auto px-5 sm:px-10 flex items-center justify-between gap-6 h-[68px]">
            <Link
              to="/"
              className="inline-flex items-center gap-2.5 text-text-primary text-[1.1875rem] font-bold tracking-[-0.025em] whitespace-nowrap shrink-0"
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

            <nav className="hidden sm:flex items-center gap-7" aria-label="Primary navigation">
              {NAV_SECTIONS.map((section) => {
                const isActive = activeSection === section.id;
                return (
                  <a
                    key={section.id}
                    href={`#${section.id}`}
                    onClick={(e) => handleSectionLinkClick(e, section.id)}
                    className={`relative py-1 text-sm font-medium whitespace-nowrap transition-colors after:content-[''] after:absolute after:inset-x-0 after:-bottom-0.5 after:h-[1.5px] after:rounded-full after:bg-accent after:origin-left after:transition-transform after:duration-200 ${
                      isActive
                        ? 'text-text-primary after:scale-x-100'
                        : 'text-text-secondary hover:text-text-primary after:scale-x-0'
                    }`}
                  >
                    {section.label}
                  </a>
                );
              })}
            </nav>

            <div className="flex items-center gap-3.5 shrink-0">
              <button
                type="button"
                onClick={handleToggleTheme}
                className="group relative inline-flex items-center justify-center w-9 h-9 rounded-sm border border-transparent text-text-secondary hover:text-text-primary hover:bg-subtle hover:border-border-subtle active:scale-95 overflow-hidden transition-colors"
                aria-label={
                  theme === 'dark'
                    ? 'Switch to light theme'
                    : 'Switch to dark theme'
                }
              >
                <span
                  data-no-theme-fade
                  aria-hidden="true"
                  className={`absolute inset-0 inline-flex items-center justify-center transition-all duration-500 ${
                    theme === 'dark'
                      ? 'opacity-100 rotate-0 scale-100 group-hover:rotate-[22deg] group-hover:scale-105'
                      : 'opacity-0 -rotate-75 scale-50'
                  }`}
                >
                  <SunIcon className="w-[18px] h-[18px]" />
                </span>
                <span
                  data-no-theme-fade
                  aria-hidden="true"
                  className={`absolute inset-0 inline-flex items-center justify-center transition-all duration-500 ${
                    theme === 'dark'
                      ? 'opacity-0 rotate-75 scale-50'
                      : 'opacity-100 rotate-0 scale-100 group-hover:-rotate-12 group-hover:scale-105'
                  }`}
                >
                  <MoonIcon className="w-[18px] h-[18px]" />
                </span>
              </button>

              <a
                href={SITE_CONFIG.githubRepoUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 h-9 px-2.5 rounded-sm border border-border-subtle text-text-secondary text-sm font-medium transition-colors hover:text-text-primary hover:bg-subtle hover:border-border-default"
                aria-label={
                  githubStars !== null
                    ? `AI Subs on GitHub (${githubStars} stars)`
                    : 'AI Subs on GitHub'
                }
              >
                <GitHubMark className="w-4 h-4" />
                {githubStars !== null && (
                  <span className="tabular-nums">{githubStars.toLocaleString()}</span>
                )}
              </a>

              {!isAuthenticated && (
                <Link
                  to="/login"
                  className="text-sm font-medium text-text-secondary hover:text-text-primary whitespace-nowrap transition-colors"
                >
                  Sign in
                </Link>
              )}

              <Link to={primaryCtaTo} className={`${CTA_BASE} h-9 px-4`}>
                {primaryCtaLabel}
              </Link>
            </div>
          </div>
        </header>

        {/* Monumental centered hero + wide interactive studio workbench */}
        <main>
          <section className="pt-10 sm:pt-16 pb-16 sm:pb-24">
            <div className="w-full max-w-page mx-auto px-5 sm:px-10">
              <div className="max-w-[920px] mx-auto text-center">
                <h1 className="font-serif text-[clamp(3rem,6.8vw,5.75rem)] font-medium leading-[0.98] tracking-[-0.035em] text-text-primary m-0 [text-wrap:balance] lp-hero-enter">
                  Video that remembers everything.
                </h1>
                <p className="text-base leading-relaxed text-text-secondary max-w-[54ch] mx-auto mt-5 mb-7 lp-hero-enter lp-hero-enter--delay-1">
                  Who spoke, what appeared on screen, and when the room laughed.
                  Upload once, then search or ask anything with clickable
                  timestamps.
                </p>
                <div className="inline-flex flex-wrap items-center justify-center gap-x-6 gap-y-3 lp-hero-enter lp-hero-enter--delay-2">
                  <Link to={primaryCtaTo} className={`${CTA_BASE} h-11 px-5`}>
                    <span>{primaryCtaLabel}</span>
                    <ArrowRightIcon
                      className="w-[15px] h-[15px] shrink-0 transition-transform duration-150 group-hover:translate-x-0.5"
                      aria-hidden="true"
                    />
                  </Link>
                  <Link
                    to="/demo"
                    className="text-sm font-medium text-text-secondary hover:text-accent py-2 px-1 transition-colors"
                  >
                    Explore the Apollo 11 demo →
                  </Link>
                </div>
                <p className="text-sm text-text-tertiary mt-3.5 m-0 lp-hero-enter lp-hero-enter--delay-2">
                  Free to try · No credit card · Handles files up to{' '}
                  {SITE_CONFIG.betaMaxFileHours} hours
                </p>
              </div>

              <div className="mt-10 sm:mt-14 lp-hero-enter lp-hero-enter--delay-3">
                <StudioWorkbench />
              </div>

              {/* Who it's for strip */}
              <div
                className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-6 lg:gap-8 mt-10 sm:mt-14 pt-8 border-t border-border-subtle"
                aria-label="Who AI Subs is for"
              >
                {AUDIENCE_USE_CASES.map((item) => (
                  <div key={item.audience} className="flex flex-col gap-1.5">
                    <h2 className="text-sm font-semibold text-text-primary m-0">
                      {item.audience}
                    </h2>
                    <p className="text-sm leading-snug text-text-secondary m-0">
                      {item.useCase}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Interactive 4-step workflow stage */}
          <section
            id="workflow"
            className="py-16 sm:py-24 border-t border-border-subtle scroll-mt-[72px]"
          >
            <div className="w-full max-w-page mx-auto px-5 sm:px-10 lp-reveal">
              <h2 className="font-serif text-[clamp(1.875rem,3.2vw,2.5rem)] font-medium leading-[1.08] tracking-[-0.028em] text-text-primary m-0 [text-wrap:balance]">
                Upload once. Walk away.
              </h2>
              <p className="text-base text-text-secondary max-w-[58ch] mt-4 m-0">
                Drop in a multi-hour recording and close the tab. Progress is
                saved as it goes, so long files never restart from zero.
              </p>

              <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] gap-8 lg:gap-16 mt-12 items-start">
                <div
                  className="relative flex flex-col border-t border-border-subtle"
                  role="tablist"
                  aria-label="How AI Subs works"
                >
                  <animated.span
                    data-no-theme-fade
                    className="absolute -left-3 top-0 w-0.5 rounded bg-accent pointer-events-none will-change-transform"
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
                        className="group grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-3 items-baseline w-full py-4 px-1 border-b border-border-subtle bg-transparent text-left cursor-pointer"
                        onClick={() => setActiveStageId(stage.id)}
                      >
                        <span
                          className={`text-sm font-semibold tabular-nums ${
                            selected ? 'text-accent' : 'text-text-tertiary'
                          }`}
                        >
                          {stage.stepNumber}
                        </span>
                        <span
                          className={`text-base font-semibold transition-colors ${
                            selected
                              ? 'text-text-primary'
                              : 'text-text-secondary group-hover:text-text-primary'
                          }`}
                        >
                          {stage.title}
                        </span>
                        <span
                          className={`col-start-2 grid transition-all duration-200 ${
                            selected
                              ? 'grid-rows-[1fr] opacity-100'
                              : 'grid-rows-[0fr] opacity-0'
                          }`}
                          aria-hidden={!selected}
                        >
                          <span className="overflow-hidden text-base text-text-secondary pt-1">
                            {stage.summary}
                          </span>
                        </span>
                      </button>
                    );
                  })}
                </div>

                <div>
                  <div className="grid rounded-lg bg-surface border border-border-subtle">
                    {PIPELINE_STAGES.map((stage) => {
                      const isActive = stage.id === activeStage.id;
                      return (
                        <div
                          key={stage.id}
                          className={`col-start-1 row-start-1 p-6 sm:p-9 flex flex-col transition-opacity duration-200 ${
                            isActive
                              ? 'opacity-100 visible pointer-events-auto'
                              : 'opacity-0 invisible pointer-events-none'
                          }`}
                          role="tabpanel"
                          aria-hidden={!isActive}
                        >
                          <h3 className="text-base font-semibold text-text-primary m-0 mb-3">
                            {stage.heading}
                          </h3>
                          <p className="text-base text-text-secondary m-0 mb-6 max-w-[56ch]">
                            {stage.description}
                          </p>
                          <ul className="list-none m-0 mt-auto p-0 border-t border-border-subtle">
                            {stage.details.map((detail) => (
                              <li
                                key={detail.label}
                                className="flex justify-between gap-6 py-3.5 border-b border-border-subtle text-base"
                              >
                                <span className="text-text-secondary">
                                  {detail.label}
                                </span>
                                <span className="text-text-primary font-medium text-right tabular-nums">
                                  {detail.value}
                                </span>
                              </li>
                            ))}
                          </ul>
                        </div>
                      );
                    })}
                  </div>
                  <p className="text-sm text-text-tertiary mt-4 m-0">
                    Under the hood: Cloud Run L4 GPUs, Supabase Realtime,{' '}
                    <a
                      href={SITE_CONFIG.githubRepoUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className={INLINE_LINK}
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
          <section
            id="capabilities"
            className="py-16 sm:py-24 border-t border-border-subtle scroll-mt-[72px]"
          >
            <div className="w-full max-w-page mx-auto px-5 sm:px-10 lp-reveal">
              <h2 className="font-serif text-[clamp(1.875rem,3.2vw,2.5rem)] font-medium leading-[1.08] tracking-[-0.028em] text-text-primary m-0 [text-wrap:balance]">
                Find any moment by what was said, shown or heard.
              </h2>
              <p className="text-base text-text-secondary max-w-[58ch] mt-4 m-0">
                Face detection, scene indexing, and sound cues run alongside
                speech recognition so you can search every layer of a recording.
              </p>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-8 mt-11">
                {MULTIMODAL_CAPABILITIES.map((cap) => (
                  <div
                    key={cap.title}
                    className="pt-4 border-t border-border-default"
                  >
                    <h3 className="text-base font-semibold text-text-primary m-0 mb-2">
                      {cap.title}
                    </h3>
                    <p className="text-sm leading-relaxed text-text-secondary m-0">
                      {cap.description}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Agentic multimodal retrieval storytelling */}
          <section
            id="retrieval"
            className="py-16 sm:py-24 border-t border-border-subtle scroll-mt-[72px]"
          >
            <div className="w-full max-w-page mx-auto px-5 sm:px-10 lp-reveal">
              <h2 className="font-serif text-[clamp(1.875rem,3.2vw,2.5rem)] font-medium leading-[1.08] tracking-[-0.028em] text-text-primary m-0 [text-wrap:balance]">
                It knows where to look.
              </h2>
              <p className="text-base text-text-secondary max-w-[58ch] mt-4 m-0">
                Some answers are spoken. Others are hidden in a frame, a silent
                moment, or the wider story. The AI knows when to look further.
              </p>

              <AgenticRagShowcase />
            </div>
          </section>

          {/* AI model provider band */}
          <section
            id="models"
            className="py-16 sm:py-24 border-t border-border-subtle scroll-mt-[72px]"
          >
            <div className="w-full max-w-page mx-auto px-5 sm:px-10 lp-reveal">
              <h2 className="font-serif text-[clamp(1.875rem,3.2vw,2.5rem)] font-medium leading-[1.08] tracking-[-0.028em] text-text-primary m-0 [text-wrap:balance]">
                Choose the AI that answers your questions.
              </h2>
              <p className="text-base text-text-secondary max-w-[58ch] mt-4 m-0">
                Works right away with Grok, no setup needed. Prefer another
                model? Add your own key for Anthropic, OpenAI, Groq, or
                DeepSeek, or run it locally with Ollama.
              </p>

              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 border border-border-subtle rounded-lg bg-surface overflow-hidden mt-10 divide-x divide-y lg:divide-y-0 divide-border-subtle">
                {LLM_PROVIDERS.map((provider) => (
                  <div
                    key={provider.id}
                    className="group p-5 flex flex-col gap-1 transition-colors hover:bg-base"
                  >
                    <span className="inline-flex items-center justify-center w-[34px] h-[34px] rounded-sm border border-border-subtle bg-base text-text-primary mb-3 transition-colors group-hover:border-accent-border group-hover:text-accent">
                      <ProviderLogo id={provider.id} className="w-[18px] h-[18px] block" />
                    </span>
                    <span className="text-base font-semibold text-text-primary">
                      {provider.name}
                    </span>
                    <span className="text-sm text-text-secondary">
                      {provider.role}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* FAQ accordion */}
          <section
            id="faq"
            className="py-16 sm:py-24 border-t border-border-subtle scroll-mt-[72px]"
          >
            <div className="w-full max-w-page mx-auto px-5 sm:px-10 lp-reveal">
              <h2 className="font-serif text-[clamp(1.875rem,3.2vw,2.5rem)] font-medium leading-[1.08] tracking-[-0.028em] text-text-primary m-0 [text-wrap:balance]">
                Frequently asked questions.
              </h2>
              <p className="text-base text-text-secondary max-w-[58ch] mt-4 m-0">
                Cost, privacy, file limits, and self-hosting details.
              </p>

              <div className="mt-10 border-t border-border-subtle max-w-[780px]">
                {FAQ_ITEMS.map((item) => {
                  const isOpen = openFaqId === item.id;
                  const panelId = `faq-panel-${item.id}`;
                  return (
                    <div key={item.id} className="border-b border-border-subtle">
                      <button
                        type="button"
                        className="flex items-center justify-between gap-5 w-full py-5 bg-transparent text-text-primary text-base font-semibold text-left cursor-pointer transition-colors hover:text-accent"
                        aria-expanded={isOpen}
                        aria-controls={panelId}
                        onClick={() =>
                          setOpenFaqId((prev) => (prev === item.id ? null : item.id))
                        }
                      >
                        <span className="flex-1">{item.question}</span>
                        <ChevronDownIcon
                          className={`w-[18px] h-[18px] shrink-0 transition-transform duration-200 ${
                            isOpen ? 'rotate-180 text-accent' : 'text-text-tertiary'
                          }`}
                          aria-hidden="true"
                        />
                      </button>
                      <div
                        id={panelId}
                        className={`grid transition-all duration-200 ${
                          isOpen
                            ? 'grid-rows-[1fr] opacity-100'
                            : 'grid-rows-[0fr] opacity-0'
                        }`}
                        aria-hidden={!isOpen}
                      >
                        <p
                          className={`overflow-hidden text-base leading-relaxed text-text-secondary m-0 max-w-[64ch] ${
                            isOpen ? 'pb-5' : 'pb-0'
                          }`}
                        >
                          {item.answer}
                        </p>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </section>

          {/* Closing CTA */}
          <section className="text-center py-20 sm:py-28 border-t border-border-subtle">
            <div className="w-full max-w-page mx-auto px-5 sm:px-10 lp-reveal">
              <h2 className="font-serif text-[clamp(1.875rem,3.2vw,2.5rem)] font-medium leading-[1.08] tracking-[-0.028em] text-text-primary m-0 [text-wrap:balance]">
                Upload your first video.
              </h2>
              <p className="text-base text-text-secondary max-w-[48ch] mx-auto mt-4 mb-8">
                Transcribe a recording, separate speakers, and export SRT or
                WebVTT subtitles — or explore the Apollo 11 demo first.
              </p>
              <div className="inline-flex flex-wrap items-center justify-center gap-x-6 gap-y-3">
                <Link to={primaryCtaTo} className={`${CTA_BASE} h-11 px-5`}>
                  <span>{primaryCtaLabel}</span>
                  <ArrowRightIcon
                    className="w-[15px] h-[15px] shrink-0 transition-transform duration-150 group-hover:translate-x-0.5"
                    aria-hidden="true"
                  />
                </Link>
                <Link
                  to="/demo"
                  className="text-sm font-medium text-text-secondary hover:text-accent py-2 px-1 transition-colors"
                >
                  Explore the Apollo 11 demo →
                </Link>
              </div>
            </div>
          </section>
        </main>
      </div>

      {/* 4-column footer + sign-off */}
      <footer className="border-t border-border-subtle pt-14 pb-10">
        <div className="w-full max-w-page mx-auto px-5 sm:px-10">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-8 pb-10 border-b border-border-subtle">
            <div className="flex flex-col gap-3">
              <h3 className="text-sm font-semibold text-text-primary m-0">
                Product
              </h3>
              <ul className="list-none m-0 p-0 flex flex-col gap-2">
                <li>
                  <a
                    href="#workflow"
                    onClick={(e) => handleSectionLinkClick(e, 'workflow')}
                    className="text-sm text-text-secondary hover:text-text-primary transition-colors"
                  >
                    How it works
                  </a>
                </li>
                <li>
                  <a
                    href="#capabilities"
                    onClick={(e) => handleSectionLinkClick(e, 'capabilities')}
                    className="text-sm text-text-secondary hover:text-text-primary transition-colors"
                  >
                    Features
                  </a>
                </li>
                <li>
                  <a
                    href="#faq"
                    onClick={(e) => handleSectionLinkClick(e, 'faq')}
                    className="text-sm text-text-secondary hover:text-text-primary transition-colors"
                  >
                    FAQ
                  </a>
                </li>
                <li>
                  <Link
                    to="/demo"
                    className="text-sm text-text-secondary hover:text-text-primary transition-colors"
                  >
                    Apollo 11 demo
                  </Link>
                </li>
              </ul>
            </div>

            <div className="flex flex-col gap-3">
              <h3 className="text-sm font-semibold text-text-primary m-0">
                Open source
              </h3>
              <ul className="list-none m-0 p-0 flex flex-col gap-2">
                <li>
                  <a
                    href={SITE_CONFIG.githubRepoUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-sm text-text-secondary hover:text-text-primary transition-colors"
                  >
                    GitHub repo
                  </a>
                </li>
                <li>
                  <a
                    href={SITE_CONFIG.selfHostingGuideUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-sm text-text-secondary hover:text-text-primary transition-colors"
                  >
                    Self-hosting guide
                  </a>
                </li>
                <li>
                  <a
                    href={SITE_CONFIG.reportIssueUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-sm text-text-secondary hover:text-text-primary transition-colors"
                  >
                    Report an issue
                  </a>
                </li>
              </ul>
            </div>

            <div className="flex flex-col gap-3">
              <h3 className="text-sm font-semibold text-text-primary m-0">
                Built by
              </h3>
              <ul className="list-none m-0 p-0 flex flex-col gap-2">
                <li>
                  <a
                    href={SITE_CONFIG.authorSiteUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-sm text-text-secondary hover:text-text-primary transition-colors"
                  >
                    ugurertas.nl
                  </a>
                </li>
                <li>
                  <a
                    href={SITE_CONFIG.linkedinUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-sm text-text-secondary hover:text-text-primary transition-colors"
                  >
                    LinkedIn
                  </a>
                </li>
                <li>
                  <a
                    href={`mailto:${SITE_CONFIG.contactEmail}`}
                    className="text-sm text-text-secondary hover:text-text-primary transition-colors"
                  >
                    Contact
                  </a>
                </li>
              </ul>
            </div>

            <div className="flex flex-col gap-3">
              <h3 className="text-sm font-semibold text-text-primary m-0">
                Legal
              </h3>
              <ul className="list-none m-0 p-0 flex flex-col gap-2">
                <li>
                  <Link
                    to="/privacy"
                    className="text-sm text-text-secondary hover:text-text-primary transition-colors"
                  >
                    Privacy policy
                  </Link>
                </li>
                <li>
                  <Link
                    to="/terms"
                    className="text-sm text-text-secondary hover:text-text-primary transition-colors"
                  >
                    Terms
                  </Link>
                </li>
              </ul>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-5 pt-7">
            <Link
              to="/"
              className="inline-flex items-center gap-2 text-text-primary text-lg font-bold tracking-[-0.025em] whitespace-nowrap"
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
            <p className="text-sm text-text-tertiary m-0">
              Built in Rotterdam by Ugur Ertas ·{' '}
              <a
                href={SITE_CONFIG.githubRepoUrl}
                target="_blank"
                rel="noopener noreferrer"
                className={INLINE_LINK}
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
