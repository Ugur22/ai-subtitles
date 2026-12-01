import React, { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  ChevronDoubleLeftIcon,
  ChevronDoubleRightIcon,
  ClockIcon,
  FilmIcon,
  ShieldCheckIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { useAuth } from '../../hooks/useAuth';
import { useJobs } from '../../hooks/useJobs';

interface NavItemProps {
  active?: boolean;
  collapsed: boolean;
  icon: React.ReactNode;
  label: string;
  count?: number;
  onClick?: () => void;
  to?: string;
}

const NavItem: React.FC<NavItemProps> = ({
  active,
  collapsed,
  icon,
  label,
  count,
  onClick,
  to,
}) => {
  const hasCount = typeof count === 'number' && count > 0;
  const accessibleLabel = hasCount ? `${label} (${count} active)` : label;
  const badgeText = hasCount ? (count > 9 ? '9+' : String(count)) : null;

  const baseClass = [
    'group relative flex items-center rounded-md border text-[13px] font-medium transition-colors duration-150',
    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E8B27A]/50',
    collapsed ? 'h-9 w-9 justify-center mx-auto' : 'h-9 w-full gap-2.5 px-3',
    active
      ? 'border-black/[0.08] bg-white/80 text-[#171512] dark:border-white/[0.08] dark:bg-white/[0.07] dark:text-[#F5F2EC]'
      : 'border-transparent text-[#6E6961] hover:bg-black/[0.04] hover:text-[#171512] dark:text-[#969088] dark:hover:bg-white/[0.04] dark:hover:text-[#F5F2EC]',
  ].join(' ');

  const inner = (
    <>
      {active && !collapsed && (
        <span
          className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded-full bg-[#171512] dark:bg-[#F5F2EC]"
          aria-hidden="true"
        />
      )}
      <span
        className={[
          'inline-flex h-4 w-4 shrink-0 items-center justify-center transition-colors duration-150',
          active
            ? 'text-[#141412] dark:text-[#F2F0EC]'
            : 'text-[#8A867D] group-hover:text-[#141412] dark:text-[#6B6860] dark:group-hover:text-[#F2F0EC]',
        ].join(' ')}
      >
        {icon}
      </span>
      {!collapsed && <span className="truncate tracking-[-0.01em]">{label}</span>}
      {badgeText && (
        <span
          aria-hidden="true"
          className={[
            'font-mono text-[10px] font-medium leading-none rounded-full bg-[#141412] text-[#F4F2ED] dark:bg-[#F2F0EC] dark:text-[#11110F]',
            collapsed
              ? 'absolute -top-1 -right-1 px-1.5 py-0.5'
              : 'ml-auto px-1.5 py-0.5',
          ].join(' ')}
        >
          {badgeText}
        </span>
      )}
    </>
  );

  if (to) {
    return (
      <Link
        to={to}
        onClick={onClick}
        className={baseClass}
        aria-label={accessibleLabel}
        title={collapsed ? accessibleLabel : undefined}
        aria-current={active ? 'page' : undefined}
      >
        {inner}
      </Link>
    );
  }

  return (
    <button
      type="button"
      onClick={onClick}
      className={baseClass}
      aria-label={accessibleLabel}
      title={collapsed ? accessibleLabel : undefined}
    >
      {inner}
    </button>
  );
};

export interface SidebarProps {
  collapsed?: boolean;
  onToggleCollapse?: () => void;
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  collapsed: controlledCollapsed,
  onToggleCollapse,
  mobileOpen = false,
  onCloseMobile,
}) => {
  const [internalCollapsed, setInternalCollapsed] = useState(false);
  const { user } = useAuth();
  const { activeJobCount, setShowJobPanel } = useJobs();
  const location = useLocation();

  const isCollapsed = controlledCollapsed ?? internalCollapsed;

  useEffect(() => {
    if (!mobileOpen || !onCloseMobile) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onCloseMobile();
      }
    };
    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
      document.body.style.overflow = originalOverflow;
    };
  }, [mobileOpen, onCloseMobile]);

  const handleToggle = () => {
    if (onToggleCollapse) {
      onToggleCollapse();
    } else {
      setInternalCollapsed((prev) => !prev);
    }
  };

  const onVideosRoute = location.pathname === '/';
  const isAdmin = location.pathname.startsWith('/admin');

  const handleJobsClick = () => {
    setShowJobPanel(true);
    onCloseMobile?.();
  };

  const renderContent = (compact: boolean, isMobileDrawer: boolean) => (
    <div className="flex h-full flex-col overflow-hidden bg-[#EBE7E0]/80 backdrop-blur-xl text-[#141418] dark:bg-[#0D0D11]/82 dark:text-[#F4EFE9]">
      <div className="flex h-16 shrink-0 items-center pl-5 pr-3 border-b border-black/[0.06] dark:border-white/[0.06]">
        <Link
          to="/"
          onClick={onCloseMobile}
          aria-label="AI Subs — All videos"
          title={compact ? 'AI Subs' : undefined}
          className="group flex shrink-0 items-center gap-2.5 whitespace-nowrap rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E29F6E]/50"
        >
          <svg
            className="h-6 w-6 shrink-0 text-[#B86B35] dark:text-[#E29F6E]"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth={1.6}
            strokeLinecap="round"
            aria-hidden="true"
          >
            <path d="M3 10v4" />
            <path d="M6.5 7v10" />
            <path d="M10 4v16" />
            <path d="M13.5 8v8" />
            <path d="M17 6v12" />
            <path d="M20.5 10v4" />
          </svg>
          {!compact && (
            <span className="whitespace-nowrap text-sm font-medium tracking-[0.14em] text-[#141418] dark:text-[#F2E2D2]">
              AI SUBS
            </span>
          )}
        </Link>

        {!isMobileDrawer && !compact && (
          <button
            type="button"
            onClick={handleToggle}
            aria-expanded="true"
            aria-label="Collapse sidebar"
            title="Collapse sidebar"
            className="ml-auto inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-[#8A867D] transition-colors duration-150 hover:bg-black/[0.05] hover:text-[#141412] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 dark:text-[#6B6860] dark:hover:bg-white/[0.06] dark:hover:text-[#F2F0EC] dark:focus-visible:ring-[#F2F0EC]/40"
          >
            <ChevronDoubleLeftIcon className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        )}

        {isMobileDrawer && onCloseMobile && (
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Close navigation menu"
            className="ml-auto inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-black/[0.08] text-[#6E6B64] transition-colors hover:text-[#141412] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 dark:border-white/[0.1] dark:text-[#8E8B82] dark:hover:text-[#F2F0EC]"
          >
            <XMarkIcon className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>

      <nav
        aria-label="Main"
        className={[
          'flex flex-1 flex-col gap-1 py-4',
          compact ? 'px-2' : 'px-3',
        ].join(' ')}
      >
        {!compact && (
          <div className="mb-1.5 px-3 font-mono text-[10px] uppercase tracking-[0.18em] text-[#8A867D] dark:text-[#5F5C55]">
            Studio
          </div>
        )}

        <NavItem
          to="/"
          active={onVideosRoute}
          collapsed={compact}
          label="All videos"
          icon={<FilmIcon className="h-4 w-4" aria-hidden="true" />}
          onClick={onCloseMobile}
        />

        <NavItem
          onClick={handleJobsClick}
          collapsed={compact}
          label="Jobs"
          count={activeJobCount}
          icon={<ClockIcon className="h-4 w-4" aria-hidden="true" />}
        />

        {user?.is_admin && (
          <NavItem
            to="/admin"
            active={isAdmin}
            collapsed={compact}
            label="Admin"
            icon={<ShieldCheckIcon className="h-4 w-4" aria-hidden="true" />}
            onClick={onCloseMobile}
          />
        )}
      </nav>

      <div className="shrink-0 border-t border-black/[0.07] p-3 dark:border-white/[0.07]">
        {!compact && (
          <div className="flex items-center justify-between px-2 py-1">
            <span className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.14em] text-[#6B6760] dark:text-[#8E8C94]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#D98C56]" aria-hidden="true" />
              Whisper v3
            </span>
            <span className="font-mono text-[10px] text-[#8A857C] dark:text-[#63616A]">Ready</span>
          </div>
        )}

        {!isMobileDrawer && compact && (
          <button
            type="button"
            onClick={handleToggle}
            aria-expanded="false"
            aria-label="Expand sidebar"
            title="Expand sidebar"
            className="mx-auto flex h-9 w-9 items-center justify-center rounded-md border border-black/[0.08] text-[#6E6B64] transition-colors duration-150 hover:bg-black/[0.05] hover:text-[#141412] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 dark:border-white/[0.08] dark:text-[#8E8B82] dark:hover:bg-white/[0.06] dark:hover:text-[#F2F0EC]"
          >
            <ChevronDoubleRightIcon className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>
    </div>
  );

  return (
    <>
      <aside
        aria-label="Primary navigation"
        data-collapsed={isCollapsed ? 'true' : 'false'}
        className={[
          'hidden lg:block sticky top-0 h-screen shrink-0 overflow-hidden border-r border-black/[0.07] bg-transparent transition-[width] duration-150 ease-out dark:border-white/[0.08] z-30',
          isCollapsed ? 'w-16' : 'w-52',
        ].join(' ')}
      >
        {renderContent(isCollapsed, false)}
      </aside>

      {mobileOpen && (
        <div
          className="fixed inset-0 z-50 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Mobile navigation"
        >
          <div
            className="fixed inset-0 bg-black/55 backdrop-blur-sm animate-fade-in"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-10 h-full w-60 max-w-[80vw] border-r border-black/[0.08] dark:border-white/[0.08]">
            {renderContent(false, true)}
          </aside>
        </div>
      )}
    </>
  );
};
