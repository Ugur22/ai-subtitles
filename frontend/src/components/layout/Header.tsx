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
    <header className="sticky top-0 z-20 shrink-0 px-4 pt-3 pb-2 sm:px-6 lg:px-10">
      <div className="mx-auto flex h-12 max-w-6xl items-center justify-between gap-4 rounded-lg border border-black/[0.08] bg-white/75 px-4 backdrop-blur-xl dark:border-white/[0.09] dark:bg-[#141419]/75">
        <div className="flex min-w-0 items-center gap-3">
          {onOpenMobileMenu && (
            <button
              type="button"
              onClick={onOpenMobileMenu}
              aria-label="Open navigation menu"
              className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-black/[0.09] text-[#5F5C55] transition-colors hover:bg-black/[0.04] hover:text-[#141412] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 dark:border-white/[0.1] dark:text-[#9A978F] dark:hover:bg-white/[0.05] dark:hover:text-[#F2F0EC] lg:hidden"
            >
              <Bars3Icon className="h-4 w-4" aria-hidden="true" />
            </button>
          )}

          <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-2 text-sm">
            <Link
              to="/"
              className="font-mono text-[11px] uppercase tracking-[0.16em] text-[#8A867D] transition-colors hover:text-[#141412] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 rounded-sm dark:text-[#6B6860] dark:hover:text-[#F2F0EC]"
            >
              Workspace
            </Link>
            <span className="font-mono text-[11px] text-black/20 dark:text-white/20" aria-hidden="true">
              /
            </span>
            <span className="truncate text-[13px] font-medium text-[#141412] dark:text-[#F2F0EC]">
              {pageTitle}
            </span>
          </nav>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => openSettings()}
            aria-label="Settings"
            title="Settings"
            className="inline-flex h-8 w-8 items-center justify-center rounded-full text-[#6E6B64] transition-colors duration-150 hover:bg-black/[0.05] hover:text-[#141412] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 dark:text-[#8E8B82] dark:hover:bg-white/[0.06] dark:hover:text-[#F2F0EC] dark:focus-visible:ring-[#F2F0EC]/40"
          >
            <Cog6ToothIcon className="h-4 w-4" aria-hidden="true" />
          </button>

          <button
            type="button"
            onClick={toggleTheme}
            aria-label={themeLabel}
            title={themeLabel}
            className="inline-flex h-8 w-8 items-center justify-center rounded-full text-[#6E6B64] transition-colors duration-150 hover:bg-black/[0.05] hover:text-[#141412] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 dark:text-[#8E8B82] dark:hover:bg-white/[0.06] dark:hover:text-[#F2F0EC] dark:focus-visible:ring-[#F2F0EC]/40"
          >
            {theme === 'dark' ? (
              <SunIcon className="h-4 w-4" aria-hidden="true" />
            ) : (
              <MoonIcon className="h-4 w-4" aria-hidden="true" />
            )}
          </button>

          <div className="mx-1 h-4 w-px bg-black/[0.08] dark:bg-white/[0.08]" aria-hidden="true" />

          <Menu as="div" className="relative">
            <Menu.Button
              aria-label="Account menu"
              className="flex h-8 w-8 items-center justify-center rounded-full border border-black/[0.12] bg-[#141412] font-mono text-[11px] font-medium tracking-tight text-[#F2F0EC] transition-opacity duration-150 hover:opacity-85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#141412]/40 focus-visible:ring-offset-2 dark:border-white/[0.16] dark:bg-[#F2F0EC] dark:text-[#11110F] dark:focus-visible:ring-[#F2F0EC]/40 dark:focus-visible:ring-offset-[#11110F]"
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
              <Menu.Items className="absolute right-0 mt-2 w-56 origin-top-right rounded-lg border border-black/[0.1] bg-[#FAF9F6] py-1 shadow-lg focus:outline-none dark:border-white/[0.1] dark:bg-[#1A1A17] z-50">
                <div className="border-b border-black/[0.07] px-3 py-2 dark:border-white/[0.07]">
                  <p className="truncate text-xs font-medium text-[#141412] dark:text-[#F2F0EC]">
                    {user?.display_name || 'User'}
                  </p>
                  {user?.email && (
                    <p className="truncate font-mono text-[11px] text-[#8A867D] dark:text-[#7E7B73]">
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
                            ? 'bg-black/[0.05] text-[#141412] dark:bg-white/[0.06] dark:text-[#F2F0EC]'
                            : 'text-[#5F5C55] dark:text-[#9A978F]',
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
                          ? 'bg-black/[0.05] text-[#141412] dark:bg-white/[0.06] dark:text-[#F2F0EC]'
                          : 'text-[#5F5C55] dark:text-[#9A978F]',
                      ].join(' ')}
                    >
                      <UserIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      Profile
                    </button>
                  )}
                </Menu.Item>

                <div className="mt-1 border-t border-black/[0.07] pt-1 dark:border-white/[0.07]">
                  <Menu.Item>
                    {({ active }) => (
                      <button
                        type="button"
                        onClick={() => logout()}
                        className={[
                          'flex w-full items-center gap-2 px-3 py-2 text-left text-xs font-medium transition-colors',
                          active
                            ? 'bg-black/[0.05] text-[#141412] dark:bg-white/[0.06] dark:text-[#F2F0EC]'
                            : 'text-[#5F5C55] dark:text-[#9A978F]',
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
