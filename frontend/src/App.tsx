import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { BrowserRouter as Router, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { Toaster } from 'react-hot-toast';
import { AuthProvider } from './components/auth/AuthProvider';
import { useAuth } from './hooks/useAuth';
import { ThemeProvider } from './contexts/ThemeContext';
import { useTheme } from './hooks/useTheme';
import { SettingsProvider } from './components/settings/SettingsProvider';
import { JobsProvider } from './contexts/JobsContext';
import { ProtectedRoute } from './components/auth/ProtectedRoute';
import { AppLoader } from './components/auth/AppLoader';
import { LoginPage } from './components/auth/LoginPage';
import { RegisterPage } from './components/auth/RegisterPage';
import { PricingPage } from './components/pages/PricingPage';
import { LandingPage } from './components/pages/landing/LandingPage';
import { DemoWorkspacePage } from './components/pages/demo/DemoWorkspacePage';
import { PrivacyPage } from './components/pages/legal/PrivacyPage';
import { TermsPage } from './components/pages/legal/TermsPage';
import { VerifyEmailPage } from './components/auth/VerifyEmailPage';
import { ForgotPasswordPage } from './components/auth/ForgotPasswordPage';
import { ResetPasswordPage } from './components/auth/ResetPasswordPage';
import { MainLayout } from './components/layout/MainLayout';
import { TranscriptionUpload } from './components/features/transcription/TranscriptionUpload';
import { AdminDashboard } from './components/admin/AdminDashboard';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

function DynamicToaster() {
  const { theme } = useTheme();
  const isDark = theme === 'dark';
  return (
    <Toaster
      position="top-right"
      toastOptions={{
        duration: 4000,
        style: {
          background: 'var(--bg-subtle)',
          color: 'var(--text-primary)',
          border: '1px solid var(--border-default)',
          boxShadow: `0 4px 16px oklch(0% 0 0 / ${isDark ? '0.4' : '0.15'})`,
          fontFamily: "'DM Sans', system-ui, sans-serif",
          fontSize: '14px',
        },
        // Icon colors mirror --c-success / --c-error tokens.
        // Inlined as oklch because react-hot-toast doesn't resolve CSS vars in icon SVG fills.
        success: {
          iconTheme: {
            primary: isDark ? 'oklch(70% 0.15 145)' : 'oklch(38% 0.15 145)',
            secondary: isDark ? 'oklch(17% 0.010 250)' : 'oklch(93.5% 0.008 250)',
          },
        },
        error: {
          iconTheme: {
            primary: isDark ? 'oklch(65% 0.20 25)' : 'oklch(52% 0.22 25)',
            secondary: isDark ? 'oklch(17% 0.010 250)' : 'oklch(93.5% 0.008 250)',
          },
        },
      }}
    />
  );
}

function HomeRoute() {
  const { isAuthenticated, isLoading } = useAuth();
  const { search } = useLocation();

  const isDevPreview =
    import.meta.env.DEV && new URLSearchParams(search).get('preview') === '1';

  if (isDevPreview) {
    return (
      <MainLayout>
        <TranscriptionUpload />
      </MainLayout>
    );
  }

  if (isLoading) {
    return <AppLoader />;
  }

  if (isAuthenticated) {
    return (
      <MainLayout>
        <TranscriptionUpload />
      </MainLayout>
    );
  }

  return <LandingPage />;
}

function App() {
  return (
    <ThemeProvider>
    <QueryClientProvider client={queryClient}>
      <Router>
        <AuthProvider>
          <JobsProvider>
          <SettingsProvider>
            <DynamicToaster />
            <Routes>
              {/* Public routes */}
              <Route path="/" element={<HomeRoute />} />
              <Route path="/welcome" element={<LandingPage />} />
              <Route path="/demo" element={<DemoWorkspacePage />} />
              <Route path="/privacy" element={<PrivacyPage />} />
              <Route path="/terms" element={<TermsPage />} />
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route path="/verify-email" element={<VerifyEmailPage />} />
              <Route path="/forgot-password" element={<ForgotPasswordPage />} />
              <Route path="/reset-password" element={<ResetPasswordPage />} />
              <Route path="/pricing" element={<PricingPage />} />

              {/* Protected routes */}
              <Route element={<ProtectedRoute />}>
                <Route
                  path="/admin"
                  element={
                    <MainLayout>
                      <AdminDashboard />
                    </MainLayout>
                  }
                />
              </Route>

              {/* Catch all - redirect to home */}
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </SettingsProvider>
          </JobsProvider>
        </AuthProvider>
      </Router>
    </QueryClientProvider>
    </ThemeProvider>
  );
}

export default App;
