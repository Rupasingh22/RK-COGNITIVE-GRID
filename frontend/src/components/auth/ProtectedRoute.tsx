import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { Activity } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated, isLoading } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return (
      <div className="bg-grid-surface flex min-h-screen items-center justify-center bg-obsidian-950 text-slate-200">
        <div className="flex flex-col items-center gap-4 rounded-2xl border border-slate-800/80 bg-obsidian-900/90 px-8 py-6 shadow-2xl">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 via-violet-500 to-cyan-400 text-white shadow-lg shadow-blue-900/40">
            <Activity className="h-6 w-6 animate-pulse" />
          </div>
          <div className="text-center">
            <p className="text-sm font-medium text-slate-100">Verifying session…</p>
            <p className="mt-0.5 text-xs text-slate-500">RK-COGNITIVE-GRID Security Gate</p>
          </div>
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  return <>{children}</>;
}
