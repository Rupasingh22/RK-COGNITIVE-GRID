import type { ReactNode } from 'react';
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import type { NavSectionId } from '../../types/api';
import { CommandPalette } from '../ui/CommandPalette';
import { Sidebar } from './Sidebar';
import { Topbar } from './Topbar';

interface AppShellProps {
  title: string;
  activeSection: NavSectionId;
  onSelectSection: (id: NavSectionId) => void;
  apiOnline: boolean;
  loading: boolean;
  onRefresh: () => void;
  children: ReactNode;
}

export function AppShell({
  title,
  activeSection,
  onSelectSection,
  apiOnline,
  loading,
  onRefresh,
  children,
}: AppShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const { logout } = useAuth();
  const navigate = useNavigate();

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const handleLogout = () => {
    void logout().then(() => {
      navigate('/login', { replace: true });
    });
  };

  return (
    <div className="bg-grid-surface flex min-h-screen bg-obsidian-950 text-slate-100">
      <Sidebar
        activeSection={activeSection}
        onSelect={onSelectSection}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar
          title={title}
          apiOnline={apiOnline}
          loading={loading}
          onRefresh={onRefresh}
          onOpenMobileMenu={() => setMobileOpen(true)}
          onOpenCommandPalette={() => setPaletteOpen(true)}
          onOpenNotifications={() => onSelectSection('realtime')}
          onOpenProfile={() => navigate('/profile')}
          onOpenAccountSettings={() => navigate('/account-settings')}
          onLogout={handleLogout}
        />
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        onSelect={onSelectSection}
      />
    </div>
  );
}
