import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import type { AuthenticatedUser } from '../types/auth';
import {
  fetchCurrentUserApi,
  loginApi,
  logoutApi,
  registerUnauthorizedHandler,
  setAuthToken,
} from '../services/api';

interface AuthContextValue {
  user: AuthenticatedUser | null;
  loading: boolean;
  login: (identifier: string, password: string) => Promise<AuthenticatedUser>;
  logout: () => Promise<void>;
  hasPermission: (permission: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthenticatedUser | null>(null);
  const [loading, setLoading] = useState(true);

  const redirectToLoginPath = useCallback(() => {
    if (window.location.pathname !== '/login') {
      window.history.replaceState(null, '', '/login');
    }
  }, []);

  const redirectToRoleDestination = useCallback((authenticatedUser: AuthenticatedUser) => {
    const path = window.location.pathname;
    if (authenticatedUser.role === 'cashier') {
      if (path !== '/pos') {
        window.history.replaceState(null, '', '/pos');
      }
      return;
    }
    if (
      authenticatedUser.role === 'owner_admin' &&
      authenticatedUser.workspace_status &&
      authenticatedUser.workspace_status !== 'Approved'
    ) {
      if (path !== '/verification') {
        window.history.replaceState(null, '', '/verification');
      }
      return;
    }
    if (authenticatedUser.role === 'branch_manager') {
      if (path !== '/branch-dashboard') {
        window.history.replaceState(null, '', '/branch-dashboard');
      }
      return;
    }
    if (path === '/login' || path === '/' || path === '/pos' || path === '/branch-dashboard') {
      window.history.replaceState(null, '', '/dashboard');
    }
  }, []);

  useEffect(() => {
    registerUnauthorizedHandler(() => {
      setUser(null);
      redirectToLoginPath();
    });
  }, [redirectToLoginPath]);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const currentUser = await fetchCurrentUserApi();
        if (active) {
          setUser(currentUser);
          redirectToRoleDestination(currentUser);
        }
      } catch {
        if (active) {
          setUser(null);
          redirectToLoginPath();
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [redirectToRoleDestination, redirectToLoginPath]);

  const login = useCallback(
    async (identifier: string, password: string) => {
      const response = await loginApi(identifier, password);
      setAuthToken(response.access_token);
      setUser(response.user);
      redirectToRoleDestination(response.user);
      return response.user;
    },
    [redirectToRoleDestination]
  );

  const logout = useCallback(async () => {
    await logoutApi();
    setUser(null);
    redirectToLoginPath();
  }, [redirectToLoginPath]);

  const hasPermission = useCallback(
    (permission: string) => Boolean(user?.permissions.includes(permission)),
    [user]
  );

  const value = useMemo(
    () => ({
      user,
      loading,
      login,
      logout,
      hasPermission,
    }),
    [user, loading, login, logout, hasPermission]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return ctx;
}
