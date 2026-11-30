import React, { Fragment } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Menu, Transition } from '@headlessui/react';
import {
  ArrowRightStartOnRectangleIcon,
  Bars3Icon,
  Cog6ToothIcon,
  MoonIcon,
  ShieldCheckIcon,
  SunIcon,
  UserIcon,
} from '@heroicons/react/24/outline';
import { useAuth } from '../../hooks/useAuth';
import { useSettings } from '../../hooks/useSettings';
import { useTheme } from '../../hooks/useTheme';

export interface HeaderProps {
  onOpenMobileMenu?: () => void;
}

export const Header: React.FC<HeaderProps> = ({ onOpenMobileMenu }) => {
  const { user, logout } = useAuth();
  const { openSettings } = useSettings();
  const { theme, toggleTheme } = useTheme();
  const location = useLocation();

  const isAdminRoute = location.pathname.startsWith('/admin');
  const pageTitle = isAdminRoute ? 'Admin' : 'New transcription';
  const themeLabel = theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode';

  const initials = (user?.display_name || user?.email || 'U')
    .split(/\s+/)
    .map((s) => s.charAt(0).toUpperCase())
    .slice(0, 2)
    .join('');

  return (
    <header className="sticky top-0 z-20 h-14 shrink-0 border-b border-slate-200 bg-white dark:border-zinc-800 dark:bg-zinc-950">
      <div className="flex h-full items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <div className="flex min-w-0 items-center gap-3">
          {onOpenMobileMenu && (
            <button
              type="button"
              onClick={onOpenMobileMenu}
              aria-label="Open navigation menu"
              className="inline-flex h-9 w-9 items-center justify-center rounded-sm border border-slate-200 bg-white text-slate-700 transition-colors hover:border-black hover:text-black focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green active:bg-slate-100 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-zinc-600 dark:hover:text-white lg:hidden"
            >
              <Bars3Icon className="h-4 w-4" aria-hidden="true" />
            </button>
          )}

          <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-2 text-sm">
            <Link
              to="/"
              className="font-mono text-xs uppercase tracking-[0.1em] text-slate-500 transition-colors hover:text-black focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green rounded-sm dark:text-zinc-400 dark:hover:text-white"
            >
              Workspace
            </Link>
            <span className="font-mono text-xs text-slate-300 dark:text-zinc-700" aria-hidden="true">
              /
            </span>
            <span className="flex items-center gap-2 truncate font-medium text-black dark:text-white">
              <span className="h-1.5 w-1.5 shrink-0 bg-tech-green" aria-hidden="true" />
              <span className="truncate">{pageTitle}</span>
            </span>
          </nav>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => openSettings()}
            aria-label="Settings"
            title="Settings"
            className="inline-flex h-9 w-9 items-center justify-center rounded-sm border border-transparent text-slate-600 transition-colors duration-150 hover:border-slate-200 hover:bg-slate-50 hover:text-black active:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green dark:text-zinc-400 dark:hover:border-zinc-700 dark:hover:bg-zinc-900 dark:hover:text-white"
          >
            <Cog6ToothIcon className="h-4 w-4" aria-hidden="true" />
          </button>

          <button
            type="button"
            onClick={toggleTheme}
            aria-label={themeLabel}
            title={themeLabel}
            className="inline-flex h-9 w-9 items-center justify-center rounded-sm border border-transparent text-slate-600 transition-colors duration-150 hover:border-slate-200 hover:bg-slate-50 hover:text-black active:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green dark:text-zinc-400 dark:hover:border-zinc-700 dark:hover:bg-zinc-900 dark:hover:text-white"
          >
            {theme === 'dark' ? (
              <SunIcon className="h-4 w-4" aria-hidden="true" />
            ) : (
              <MoonIcon className="h-4 w-4" aria-hidden="true" />
            )}
          </button>

          <div className="mx-1 h-4 w-px bg-slate-200 dark:bg-zinc-800" aria-hidden="true" />

          <Menu as="div" className="relative">
            <Menu.Button
              aria-label="Account menu"
              className="group flex h-8 w-8 items-center justify-center rounded-full border border-black bg-black font-mono text-[11px] font-semibold tracking-tight text-tech-green transition-transform duration-150 hover:scale-105 active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tech-green focus-visible:ring-offset-2 dark:border-zinc-600"
            >
              {initials}
            </Menu.Button>

            <Transition
              as={Fragment}
              enter="transition ease-out duration-100"
              enterFrom="transform opacity-0 translate-y-1"
              enterTo="transform opacity-100 translate-y-0"
              leave="transition ease-in duration-75"
              leaveFrom="transform opacity-100 translate-y-0"
              leaveTo="transform opacity-0 translate-y-1"
            >
              <Menu.Items className="absolute right-0 mt-2 w-56 origin-top-right rounded-sm border border-black bg-white py-1 shadow-hard-sm focus:outline-none dark:border-zinc-700 dark:bg-zinc-950 z-50">
                <div className="border-b border-slate-200 px-3 py-2 dark:border-zinc-800">
                  <p className="truncate text-xs font-semibold text-black dark:text-white">
                    {user?.display_name || 'User'}
                  </p>
                  {user?.email && (
                    <p className="truncate font-mono text-[11px] text-slate-500 dark:text-zinc-400">
                      {user.email}
                    </p>
                  )}
                </div>

                {user?.is_admin && (
                  <Menu.Item>
                    {({ active }) => (
                      <Link
                        to="/admin"
                        className={[
                          'flex items-center gap-2 px-3 py-2 text-xs font-medium transition-colors',
                          active
                            ? 'bg-slate-100 text-black dark:bg-zinc-900 dark:text-tech-green'
                            : 'text-slate-700 dark:text-zinc-300',
                        ].join(' ')}
                      >
                        <ShieldCheckIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        Admin Dashboard
                      </Link>
                    )}
                  </Menu.Item>
                )}

                <Menu.Item>
                  {({ active }) => (
                    <button
                      type="button"
                      onClick={() => openSettings('profile')}
                      className={[
                        'flex w-full items-center gap-2 px-3 py-2 text-left text-xs font-medium transition-colors',
                        active
                          ? 'bg-slate-100 text-black dark:bg-zinc-900 dark:text-tech-green'
                          : 'text-slate-700 dark:text-zinc-300',
                      ].join(' ')}
                    >
                      <UserIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      Profile
                    </button>
                  )}
                </Menu.Item>

                <div className="mt-1 border-t border-slate-200 pt-1 dark:border-zinc-800">
                  <Menu.Item>
                    {({ active }) => (
                      <button
                        type="button"
                        onClick={() => logout()}
                        className={[
                          'flex w-full items-center gap-2 px-3 py-2 text-left text-xs font-medium transition-colors',
                          active
                            ? 'bg-slate-100 text-black dark:bg-zinc-900 dark:text-white'
                            : 'text-slate-700 dark:text-zinc-300',
                        ].join(' ')}
                      >
                        <ArrowRightStartOnRectangleIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        Sign out
                      </button>
                    )}
                  </Menu.Item>
                </div>
              </Menu.Items>
            </Transition>
          </Menu>
        </div>
      </div>
    </header>
  );
};
