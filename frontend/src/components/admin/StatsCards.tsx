/**
 * StatsCards - Usage statistics cards for admin dashboard
 */

import React from 'react';
import type { AdminStats } from '../../services/admin';

interface StatsCardsProps {
  stats: AdminStats | undefined;
  isLoading: boolean;
}

export const StatsCards: React.FC<StatsCardsProps> = ({ stats, isLoading }) => {
  const cards = [
    { name: 'Total Users', value: stats?.total_users ?? 0, icon: UsersIcon },
    { name: 'Active Today', value: stats?.active_today ?? 0, icon: ActiveIcon },
    { name: 'Uploads Today', value: stats?.uploads_today ?? 0, icon: UploadIcon },
    { name: 'Chat Messages Today', value: stats?.chat_messages_today ?? 0, icon: ChatIcon },
  ];

  if (isLoading) {
    return (
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[...Array(4)].map((_, i) => (
          <div
            key={i}
            className="overflow-hidden rounded-md animate-pulse p-4"
            style={{ backgroundColor: 'var(--bg-surface)', border: '1px solid var(--border-subtle)' }}
          >
            <div className="h-4 rounded w-1/2 mb-3" style={{ backgroundColor: 'var(--bg-overlay)' }}></div>
            <div className="h-8 rounded w-2/3" style={{ backgroundColor: 'var(--bg-overlay)' }}></div>
          </div>
        ))}
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {cards.map((card) => {
        const Icon = card.icon;
        return (
          <div
            key={card.name}
            className="overflow-hidden rounded-xl border border-black/[0.08] bg-white/75 p-4 backdrop-blur-xl dark:border-white/[0.09] dark:bg-[#141419]/75 dark:shadow-[inset_0_1px_0_rgba(255,255,255,0.05)]"
          >
            <div className="flex items-center gap-3">
              <div
                className="flex-shrink-0 rounded-md p-2.5"
                style={{ backgroundColor: 'var(--accent-dim)', color: 'var(--accent)' }}
              >
                <Icon className="h-5 w-5" />
              </div>
              <div className="min-w-0 flex-1">
                <p className="text-xs font-medium truncate" style={{ color: 'var(--text-secondary)' }}>{card.name}</p>
                <p className="text-2xl font-semibold" style={{ color: 'var(--text-primary)' }}>{card.value}</p>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
};

// Icon components
const UsersIcon: React.FC<{ className?: string }> = ({ className }) => (
  <svg className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor">
    <path
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth={2}
      d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z"
    />
  </svg>
);

const ActiveIcon: React.FC<{ className?: string }> = ({ className }) => (
  <svg className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor">
    <path
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth={2}
      d="M5.636 18.364a9 9 0 010-12.728m12.728 0a9 9 0 010 12.728m-9.9-2.829a5 5 0 010-7.07m7.072 0a5 5 0 010 7.07M13 12a1 1 0 11-2 0 1 1 0 012 0z"
    />
  </svg>
);

const UploadIcon: React.FC<{ className?: string }> = ({ className }) => (
  <svg className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor">
    <path
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth={2}
      d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"
    />
  </svg>
);

const ChatIcon: React.FC<{ className?: string }> = ({ className }) => (
  <svg className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor">
    <path
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth={2}
      d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z"
    />
  </svg>
);
