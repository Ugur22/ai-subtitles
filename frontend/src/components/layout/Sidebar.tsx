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
    'group relative flex items-center rounded-sm border text-sm font-medium transition-colors duration-150',
    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green focus-visible:ring-offset-1 focus-visible:ring-offset-zinc-950',
    'active:translate-y-px',
    collapsed ? 'h-10 w-10 justify-center mx-auto' : 'h-10 w-full gap-3 px-3',
    active
      ? 'border-zinc-700 bg-zinc-900 text-white'
      : 'border-transparent text-zinc-400 hover:border-zinc-800 hover:bg-zinc-900/70 hover:text-zinc-100',
  ].join(' ');

  const inner = (
    <>
      {active && (
        <span
          className="absolute left-0 top-1.5 bottom-1.5 w-[2px] bg-tech-green"
          aria-hidden="true"
        />
      )}
      <span
        className={[
          'inline-flex h-4 w-4 shrink-0 items-center justify-center transition-colors duration-150',
          active ? 'text-tech-green' : 'text-zinc-400 group-hover:text-tech-green',
        ].join(' ')}
      >
        {icon}
      </span>
      {!collapsed && (
        <span className="truncate tracking-[-0.01em]">{label}</span>
      )}
      {badgeText && (
        <span
          aria-hidden="true"
          className={[
            'font-mono text-[10px] font-semibold leading-none bg-tech-green text-black rounded-sm',
            collapsed
              ? 'absolute -top-1 -right-1 px-1 py-0.5 border border-zinc-950'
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
    <div className="flex h-full flex-col bg-zinc-950 text-zinc-100">
      <div
        className={[
          'flex h-14 shrink-0 items-center border-b border-zinc-800',
          compact ? 'justify-center px-2' : 'justify-between px-4',
        ].join(' ')}
      >
        <Link
          to="/"
          onClick={onCloseMobile}
          aria-label="AI Subs — All videos"
          title={compact ? 'AI Subs' : undefined}
          className="group flex items-center gap-2.5 rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green"
        >
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-sm border border-zinc-700 bg-black text-tech-green font-mono text-xs font-bold tracking-tighter transition-colors group-hover:border-tech-green">
            AS
          </span>
          {!compact && (
            <span className="flex flex-col leading-none">
              <span className="text-sm font-semibold tracking-tight text-white">
                AI Subs
              </span>
              <span className="mt-0.5 font-mono text-[10px] uppercase tracking-[0.14em] text-zinc-500">
                STUDIO v2
              </span>
            </span>
          )}
        </Link>

        {isMobileDrawer && onCloseMobile && (
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Close navigation menu"
            className="inline-flex h-8 w-8 items-center justify-center rounded-sm border border-zinc-800 text-zinc-400 transition-colors hover:border-zinc-600 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green active:bg-zinc-800"
          >
            <XMarkIcon className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>

      <nav
        aria-label="Main"
        className={[
          'flex flex-1 flex-col gap-1.5 py-4',
          compact ? 'px-2' : 'px-3',
        ].join(' ')}
      >
        {!compact && (
          <div className="mb-1 px-2 font-mono text-[10px] font-medium uppercase tracking-[0.14em] text-zinc-500">
            Workspace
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

      <div className="shrink-0 border-t border-zinc-800 p-3">
        {!compact && (
          <div className="mb-3 flex items-center justify-between rounded-sm border border-zinc-800 bg-black px-2.5 py-2">
            <span className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.12em] text-zinc-400">
              <span className="h-1.5 w-1.5 bg-tech-green" aria-hidden="true" />
              Whisper Ready
            </span>
            <span className="font-mono text-[10px] text-zinc-500">v3</span>
          </div>
        )}

        {!isMobileDrawer && (
          <button
            type="button"
            onClick={handleToggle}
            aria-expanded={!compact}
            aria-label={compact ? 'Expand sidebar' : 'Collapse sidebar'}
            title={compact ? 'Expand sidebar' : 'Collapse sidebar'}
            className={[
              'flex h-9 items-center rounded-sm border border-zinc-800 bg-zinc-900/60 text-xs font-medium text-zinc-400 transition-colors duration-150',
              'hover:border-zinc-600 hover:bg-zinc-900 hover:text-white active:translate-y-px',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green',
              compact ? 'mx-auto w-10 justify-center' : 'w-full justify-between px-3',
            ].join(' ')}
          >
            {!compact && (
              <span className="font-mono text-[11px] uppercase tracking-[0.08em]">
                Collapse
              </span>
            )}
            {compact ? (
              <ChevronDoubleRightIcon className="h-4 w-4 text-tech-green" aria-hidden="true" />
            ) : (
              <ChevronDoubleLeftIcon className="h-4 w-4" aria-hidden="true" />
            )}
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
          'hidden lg:block sticky top-0 h-screen shrink-0 border-r border-zinc-800 bg-zinc-950 transition-[width] duration-150 ease-out z-30',
          isCollapsed ? 'w-16' : 'w-60',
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
            className="fixed inset-0 bg-black/50 backdrop-blur-sm animate-fade-in"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-10 h-full w-64 max-w-[80vw] border-r border-zinc-800 bg-zinc-950">
            {renderContent(false, true)}
          </aside>
        </div>
      )}
    </>
  );
};
