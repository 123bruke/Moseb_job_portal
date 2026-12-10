import { createContext, useContext, useState, type ReactNode } from "react";
import { Navigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Spinner } from "@/components/ui";
import { api, getStoredToken, setStoredToken } from "@/lib/api";
import type { Me, Role } from "@/lib/types";

export interface UserSession {
  token: string;
  user: {
    id: string;
    email?: string;
  };
}

interface AuthState {
  session: UserSession | null;
  me: Me | null;
  loading: boolean;
  signOut: () => Promise<void>;
  saveAuth: (token: string, user: { id: string; email?: string; role?: Role; full_name?: string }) => void;
}

const Ctx = createContext<AuthState>({
  session: null,
  me: null,
  loading: true,
  signOut: async () => {},
  saveAuth: () => {},
});

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => getStoredToken());
  const [session, setSession] = useState<UserSession | null>(() => {
    const t = getStoredToken();
    const storedUser = localStorage.getItem("user");
    if (t && storedUser) {
      try {
        return { token: t, user: JSON.parse(storedUser) };
      } catch {
        return { token: t, user: { id: "" } };
      }
    }
    return t ? { token: t, user: { id: "" } } : null;
  });
  const qc = useQueryClient();

  const meQ = useQuery({
    queryKey: ["me", session?.user?.id || token],
    queryFn: () => api.get<Me>("/me"),
    enabled: !!token,
    retry: 1,
    retryDelay: 500,
  });

  const saveAuth = (newToken: string, user: { id: string; email?: string; role?: Role; full_name?: string }) => {
    setStoredToken(newToken);
    localStorage.setItem("user", JSON.stringify(user));
    setToken(newToken);
    setSession({ token: newToken, user });
    qc.invalidateQueries({ queryKey: ["me"] });
  };

  const signOut = async () => {
    setStoredToken(null);
    localStorage.removeItem("user");
    setToken(null);
    setSession(null);
    qc.clear();
  };

  const value: AuthState = {
    session,
    me: meQ.data ?? null,
    loading: !!token && meQ.isLoading,
    signOut,
    saveAuth,
  };

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useAuth = () => useContext(Ctx);

export const homeFor = (r: Role) => (r === "company" ? "/company" : r === "admin" ? "/admin/users" : "/candidate");

export function RequireRole({ role, children }: { role: Role; children: ReactNode }) {
  const { me, session, loading } = useAuth();
  if (loading) return <Spinner />;
  if (!session || !me) return <Navigate to="/login" replace />;
  if (me.role !== role && me.role !== "admin") return <Navigate to={homeFor(me.role)} replace />;
  return <>{children}</>;
}
