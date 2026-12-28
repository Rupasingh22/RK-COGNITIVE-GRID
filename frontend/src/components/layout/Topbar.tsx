import { useEffect, useRef, useState } from 'react';
import { Bell, ChevronDown, LogOut, Menu, RefreshCw, Search, Settings, User } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { StatusDot } from '../ui/StatusDot';

interface TopbarProps {
  title: string;
  apiOnline: boolean;
  loading: boolean;
  onRefresh: () => void;
  onOpenMobileMenu: () => void;
  onOpenCommandPalette: () => void;
  onOpenNotifications: () => void;
  onOpenProfile: () => void;
  onOpenAccountSettings: () => void;
  onLogout: () => void;
}

function getInitials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? '')
    .join('') || 'U';
}

export function Topbar({
  title,
  apiOnline,
  loading,
  onRefresh,
  onOpenMobileMenu,
  onOpenCommandPalette,
  onOpenNotifications,
  onOpenProfile,
  onOpenAccountSettings,
  onLogout,
}: TopbarProps) {
  const { user } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, []);

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-slate-800/80 bg-obsidian-950/90 px-4 backdrop-blur-xl sm:px-6">
      <div className="flex items-center gap-3">
        <button
          type="button"
          aria-label="Open navigation menu"
          className="rounded-lg p-2 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden"
          onClick={onOpenMobileMenu}
        >
          <Menu className="h-5 w-5" />
        </button>
        <div>
          <h1 className="text-base font-semibold tracking-tight text-slate-100 sm:text-lg">
            {title}
          </h1>
          <p className="hidden text-xs text-slate-500 sm:block">
            RK-COGNITIVE-GRID • Enterprise Cognitive Intelligence Platform
          </p>
        </div>
      </div>

      <div className="flex items-center gap-2 sm:gap-3">
        <button
          type="button"
          onClick={onOpenCommandPalette}
          className="hidden items-center gap-2 rounded-xl border border-slate-800 bg-obsidian-900/90 px-3 py-1.5 text-xs text-slate-400 transition hover:border-slate-700 hover:text-slate-200 md:flex"
          aria-label="Open command palette"
        >
          <Search className="h-3.5 w-3.5" />
          <span>Jump to...</span>
          <kbd className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-mono text-slate-400">
            Ctrl+K
          </kbd>
        </button>

        <button
          type="button"
          onClick={onOpenNotifications}
          aria-label="Open notifications and real-time events"
          className="rounded-lg border border-slate-800 bg-obsidian-900 p-2 text-slate-400 transition hover:border-cyan-500/40 hover:text-cyan-300"
        >
          <Bell className="h-4 w-4" />
        </button>

        <div className="hidden sm:flex">
          <Badge tone={loading ? 'cyan' : apiOnline ? 'emerald' : 'rose'}>
            <StatusDot
              tone={loading ? 'cyan' : apiOnline ? 'emerald' : 'rose'}
              pulse={loading || apiOnline}
            />
            {loading ? 'Checking API...' : apiOnline ? 'Backend Online' : 'Backend Offline'}
          </Badge>
        </div>

        <Button
          variant="secondary"
          onClick={onRefresh}
          disabled={loading}
          className="px-2.5 py-1.5 text-xs sm:px-3"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span className="hidden sm:inline">Refresh</span>
        </Button>

        {user ? (
          <div className="relative" ref={menuRef}>
            <button
              type="button"
              onClick={() => setMenuOpen((prev) => !prev)}
              aria-label="Open user account menu"
              className="flex items-center gap-2 rounded-xl border border-slate-800 bg-obsidian-900 px-2.5 py-1.5 text-left transition hover:border-cyan-500/40"
            >
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-gradient-to-br from-blue-600 via-violet-600 to-cyan-500 text-xs font-bold text-white">
                {getInitials(user.full_name)}
              </div>
              <div className="hidden max-w-[140px] sm:block">
                <p className="truncate text-xs font-medium text-slate-100">{user.full_name}</p>
                <p className="truncate text-[10px] uppercase tracking-wider text-cyan-400/90">
                  {user.role}
                </p>
              </div>
              <ChevronDown className="hidden h-3.5 w-3.5 text-slate-500 sm:block" />
            </button>

            {menuOpen ? (
              <div
                role="menu"
                aria-label="User account menu"
                className="absolute right-0 z-50 mt-2 w-60 rounded-xl border border-slate-700 bg-[#080D1A] p-1.5 opacity-100 shadow-2xl shadow-black/80 ring-1 ring-white/5"
              >
                <div className="border-b border-slate-800 px-3 py-2.5">
                  <p className="truncate text-xs font-semibold text-white">{user.full_name}</p>
                  <p className="truncate text-[11px] text-slate-400">{user.email}</p>
                </div>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenuOpen(false);
                    onOpenProfile();
                  }}
                  className="mt-1 flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-slate-200 transition hover:bg-slate-800 hover:text-white"
                >
                  <User className="h-3.5 w-3.5 text-cyan-400" />
                  Profile
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenuOpen(false);
                    onOpenAccountSettings();
                  }}
                  className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-slate-200 transition hover:bg-slate-800 hover:text-white"
                >
                  <Settings className="h-3.5 w-3.5 text-violet-400" />
                  Account settings
                </button>
                <div className="my-1 border-t border-slate-800" />
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMenuOpen(false);
                    onLogout();
                  }}
                  className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-rose-300 transition hover:bg-rose-950/80 hover:text-rose-200"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  Logout
                </button>
              </div>
            ) : null}
          </div>
        ) : null}
      </div>
    </header>
  );
}
