import {
  ErrorBoundary,
  LoadingBlock,
  RvProvider,
  isApiError,
  selectIsAuthenticated,
  useAuthStore,
  useLogout,
  useMe,
} from '@rv/shared';
import { useEffect, type ReactNode } from 'react';
import { BrowserRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom';
import { AlertsPage } from './pages/AlertsPage';
import { HostPage } from './pages/HostPage';
import { LoginPage } from './pages/LoginPage';
import { PrivacyIntro, PrivacyPage } from './pages/PrivacyPage';
import { SettingsPage } from './pages/SettingsPage';
import { SitePickerPage } from './pages/SitePickerPage';
import { useWaiterSettings } from './lib/settings';

function RequireAuth() {
  const signedIn = useAuthStore(selectIsAuthenticated);
  const me = useMe();
  const logout = useLogout();
  const privacySeen = useWaiterSettings((s) => s.privacySeen);
  const authFailed = isApiError(me.error) && me.error.status === 401;
  useEffect(() => {
    if (authFailed) logout();
  }, [authFailed, logout]);
  if (!signedIn || authFailed) return <Navigate to="/login" replace />;
  if (me.isLoading) return <LoadingBlock />;
  // First use on this phone: explain what is (and is not) measured before the first alert.
  if (!privacySeen) return <PrivacyIntro />;
  return <Outlet />;
}

function PublicOnly({ children }: { children: ReactNode }) {
  const signedIn = useAuthStore(selectIsAuthenticated);
  return signedIn ? <Navigate to="/" replace /> : <>{children}</>;
}

export function WaiterRoutes() {
  return (
    <Routes>
      <Route
        path="/login"
        element={
          <PublicOnly>
            <LoginPage />
          </PublicOnly>
        }
      />
      <Route element={<RequireAuth />}>
        <Route index element={<AlertsPage />} />
        <Route path="/host" element={<HostPage />} />
        <Route path="/sites" element={<SitePickerPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/privacy" element={<PrivacyPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export function App() {
  return (
    <RvProvider>
      <ErrorBoundary>
        <BrowserRouter
          // Served under a sub-path in production (/waiter/): routes are relative to it.
          basename={import.meta.env.BASE_URL.replace(/\/+$/, '') || '/'}
          future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
        >
          <WaiterRoutes />
        </BrowserRouter>
      </ErrorBoundary>
    </RvProvider>
  );
}
