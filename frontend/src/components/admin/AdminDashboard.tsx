import React from 'react';
import { Navigate } from 'react-router-dom';
import { useAuth } from '../../hooks/useAuth';
import { useAdmin } from '../../hooks/useAdmin';
import { StatsCards } from './StatsCards';
import { UsersList } from './UsersList';
import { InviteCodesList } from './InviteCodesList';

export const AdminDashboard: React.FC = () => {
  const { user } = useAuth();
  const {
    users,
    inviteCodes,
    stats,
    isLoading,
    createInviteCode,
    deleteInviteCode,
    deleteUser,
    invalidateUserKeys,
  } = useAdmin();

  if (user && !user.is_admin) {
    return <Navigate to="/" replace />;
  }

  return (
    <section className="mx-auto w-full max-w-6xl px-4 py-5 sm:px-6 lg:px-10 lg:py-6">
      <div className="mb-6">
        <h1 className="m-0 text-[28px] font-medium leading-tight tracking-[-0.025em] text-[#141418] dark:text-[#F5E8DC]">
          Admin Dashboard
        </h1>
        <p className="m-0 mt-1 text-sm text-[#6B6760] dark:text-[#98959E]">
          Manage users, invite codes, and platform usage
        </p>
      </div>

      <div className="space-y-6">
        <StatsCards stats={stats} isLoading={isLoading} />

        <InviteCodesList
          inviteCodes={inviteCodes}
          isLoading={isLoading}
          onCreate={createInviteCode}
          onDelete={deleteInviteCode}
        />

        <UsersList
          users={users}
          isLoading={isLoading}
          onDeleteUser={deleteUser}
          onInvalidateKeys={invalidateUserKeys}
        />
      </div>
    </section>
  );
};
