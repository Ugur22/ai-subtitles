import React, { Fragment } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Menu, Transition } from '@headlessui/react';
import {
  ArrowRightStartOnRectangleIcon,
  ClockIcon,
  Cog6ToothIcon,
  FilmIcon,
  MoonIcon,
  ShieldCheckIcon,
  SunIcon,
  UserIcon,
} from '@heroicons/react/24/outline';
import { useAuth } from '../../hooks/useAuth';
import { useSettings } from '../../hooks/useSettings';
import { useJobs } from '../../hooks/useJobs';
import { useTheme } from '../../hooks/useTheme';

interface RailItemProps {
  active?: boolean;
  icon: React.ReactNode;
  label: string;
  tooltip?: string;
  count?: number;
  onClick?: () => void;
  to?: string;
}

const BrandMark: React.FC = () => (
  <img className="brand-mark" src="/subtitle-icon.svg?v=2" width="28" height="28" alt="" aria-hidden="true" />
);

const RailItem: React.FC<RailItemProps> = ({ active, icon, label, tooltip, count, onClick, to }) => {
  const hasCount = typeof count === 'number' && count > 0;
  const accessibleLabel = hasCount ? `${label} (${count} active)` : label;
  const tip = tooltip ?? accessibleLabel;
  const badgeText = hasCount ? (count > 9 ? '9+' : String(count)) : null;

  const inner = (
    <>
      <span className="nav-item-icon">{icon}</span>
      {badgeText && (
        <span className="nav-item-badge mono" aria-hidden="true">
          {badgeText}
        </span>
      )}
    </>
  );

  const baseClass = `nav-item rail-tip ${active ? 'is-active' : ''}`;

  if (to) {
    return (
      <Link
        to={to}
        className={baseClass}
        aria-label={accessibleLabel}
        data-tooltip={tip}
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
      data-tooltip={tip}
    >
      {inner}
    </button>
  );
};

export const Sidebar: React.FC = () => {
  const { user, logout } = useAuth();
  const { openSettings } = useSettings();
  const { activeJobCount, setShowJobPanel } = useJobs();
  const { theme, toggleTheme } = useTheme();
  const location = useLocation();

  const onVideosRoute = location.pathname === '/';
  const isAdmin = location.pathname.startsWith('/admin');
  const themeLabel = theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode';

  const initials = (user?.display_name || user?.email || 'U')
    .split(/\s+/)
    .map((s) => s.charAt(0).toUpperCase())
    .slice(0, 2)
    .join('');

  return (
    <aside className="sidebar" aria-label="Primary navigation">
      <div className="sidebar-top">
        <Link
          to="/"
          className="brand rail-tip"
          aria-label="AI Subs — All videos"
          data-tooltip="AI Subs"
        >
          <BrandMark />
        </Link>
      </div>

      <nav className="sidebar-nav" aria-label="Main">
        <RailItem
          to="/"
          active={onVideosRoute}
          label="All videos"
          icon={<FilmIcon aria-hidden="true" />}
        />

        <RailItem
          onClick={() => setShowJobPanel(true)}
          label="Jobs"
          count={activeJobCount}
          icon={<ClockIcon aria-hidden="true" />}
        />

        {user?.is_admin && (
          <RailItem
            to="/admin"
            active={isAdmin}
            label="Admin"
            icon={<ShieldCheckIcon aria-hidden="true" />}
          />
        )}
      </nav>

      <div style={{ flex: 1 }} />

      <div className="sidebar-foot">
        <button
          type="button"
          className="sidebar-icon-btn rail-tip"
          onClick={() => openSettings()}
          aria-label="Settings"
          data-tooltip="Settings"
        >
          <Cog6ToothIcon aria-hidden="true" />
        </button>

        <button
          type="button"
          className="sidebar-icon-btn rail-tip"
          onClick={toggleTheme}
          aria-label={themeLabel}
          data-tooltip={theme === 'dark' ? 'Light mode' : 'Dark mode'}
        >
          {theme === 'dark' ? (
            <SunIcon aria-hidden="true" />
          ) : (
            <MoonIcon aria-hidden="true" />
          )}
        </button>

        <Menu as="div" className="user-menu">
          <Menu.Button
            className="user-card rail-tip"
            aria-label="Account menu"
            data-tooltip={user?.display_name || 'Account'}
          >
            <div className="user-avatar">{initials}</div>
          </Menu.Button>
          <Transition
            as={Fragment}
            enter="transition ease-out duration-100"
            enterFrom="transform opacity-0 scale-95"
            enterTo="transform opacity-100 scale-100"
            leave="transition ease-in duration-75"
            leaveFrom="transform opacity-100 scale-100"
            leaveTo="transform opacity-0 scale-95"
          >
            <Menu.Items
              className="sidebar-user-menu-items"
              style={{
                backgroundColor: 'var(--bg-overlay)',
                border: '1px solid var(--border-subtle)',
                boxShadow: 'var(--shadow-lg)',
              }}
            >
              <div
                className="px-3 py-2 mb-1"
                style={{ borderBottom: '1px solid var(--border-subtle)' }}
              >
                <p
                  className="truncate"
                  style={{ fontSize: '13px', fontWeight: 500, color: 'var(--text-primary)' }}
                >
                  {user?.display_name || 'User'}
                </p>
                {user?.email && (
                  <p
                    className="truncate"
                    style={{ fontSize: '12px', color: 'var(--text-tertiary)' }}
                  >
                    {user.email}
                  </p>
                )}
              </div>

              <Menu.Item>
                {({ active }) => (
                  <button
                    type="button"
                    onClick={() => openSettings('profile')}
                    className="sidebar-user-menu-item flex items-center gap-2 w-full text-left px-3 py-1.5 text-sm transition-colors duration-100"
                    style={{
                      color: 'var(--text-secondary)',
                      backgroundColor: active ? 'var(--bg-surface)' : 'transparent',
                    }}
                  >
                    <UserIcon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                    Profile
                  </button>
                )}
              </Menu.Item>

              <div style={{ borderTop: '1px solid var(--border-subtle)', marginTop: '4px', paddingTop: '4px' }}>
                <Menu.Item>
                  {({ active }) => (
                    <button
                      type="button"
                      onClick={() => logout()}
                      className="sidebar-user-menu-item flex items-center gap-2 w-full text-left px-3 py-1.5 text-sm transition-colors duration-100"
                      style={{
                        color: 'var(--text-secondary)',
                        backgroundColor: active ? 'var(--bg-surface)' : 'transparent',
                      }}
                    >
                      <ArrowRightStartOnRectangleIcon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                      Sign out
                    </button>
                  )}
                </Menu.Item>
              </div>
            </Menu.Items>
          </Transition>
        </Menu>
      </div>
    </aside>
  );
};
