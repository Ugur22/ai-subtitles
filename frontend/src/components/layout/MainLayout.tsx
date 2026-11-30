import React, { useCallback, useState } from 'react';
import { useLocation, useSearchParams } from 'react-router-dom';
import { Sidebar } from './Sidebar';
import { Header } from './Header';
import { AcousticBackdrop } from './AcousticBackdrop';
import { SettingsPanel } from '../settings/SettingsPanel';

const SIDEBAR_STORAGE_KEY = 'ai-subs-sidebar-collapsed';

function readInitialCollapsed(): boolean {
  try {
    return localStorage.getItem(SIDEBAR_STORAGE_KEY) === 'true';
  } catch {
    return false;
  }
}

interface MainLayoutProps {
  children: React.ReactNode;
}

export const MainLayout: React.FC<MainLayoutProps> = ({ children }) => {
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(readInitialCollapsed);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const isWatchingVideo = location.pathname === '/' && searchParams.has('job');

  const handleToggleCollapse = useCallback(() => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(SIDEBAR_STORAGE_KEY, String(next));
      } catch {
        // Ignore storage quota / private mode errors
      }
      return next;
    });
  }, []);

  return (
    <div className="relative flex min-h-screen bg-[#F3F0EB] text-[#141418] dark:bg-[#09090C] dark:text-[#F4EFE9]">
      <AcousticBackdrop />

      <Sidebar
        collapsed={sidebarCollapsed}
        onToggleCollapse={handleToggleCollapse}
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
      />

      <div className="relative z-10 flex min-w-0 flex-1 flex-col">
        {!isWatchingVideo && <Header onOpenMobileMenu={() => setMobileNavOpen(true)} />}
        <main className="flex-1 min-w-0">{children}</main>
      </div>

      <SettingsPanel />
    </div>
  );
};
