import { useEffect, useState, type FormEvent } from 'react';
import { Building2, CheckCircle2, Loader2, Mail, Shield, UserCheck } from 'lucide-react';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import { ErrorBanner } from '../components/ui/ErrorBanner';
import { useAuth } from '../context/AuthContext';
import { fetchWorkspaceMembers, updateCurrentUser, type WorkspaceMemberItem } from '../lib/api';

function getInitials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? '')
    .join('') || 'U';
}

export function ProfilePage() {
  const { user, refreshProfile, switchWorkspace } = useAuth();
  const [fullName, setFullName] = useState(user?.full_name ?? '');
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [members, setMembers] = useState<WorkspaceMemberItem[]>([]);

  useEffect(() => {
    setFullName(user?.full_name ?? '');
  }, [user?.full_name]);

  useEffect(() => {
    let active = true;
    fetchWorkspaceMembers()
      .then((rows) => {
        if (active) setMembers(rows);
      })
      .catch(() => {
        // Non-fatal if workspace members endpoint cannot load
      });
    return () => {
      active = false;
    };
  }, [user?.workspace_id]);

  if (!user) return null;

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSavedMsg(null);
    if (fullName.trim().length < 2) {
      setError('Full name must be at least 2 characters.');
      return;
    }
    setSaving(true);
    try {
      await updateCurrentUser({ full_name: fullName.trim() });
      await refreshProfile();
      setSavedMsg('Profile updated successfully.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update profile.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <Card>
        <div className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-4">
            <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-600 via-violet-600 to-cyan-500 text-xl font-bold text-white shadow-lg shadow-blue-900/40">
              {getInitials(user.full_name)}
            </div>
            <div>
              <h2 className="text-lg font-semibold text-white">{user.full_name}</h2>
              <p className="flex items-center gap-1.5 text-sm text-slate-400">
                <Mail className="h-3.5 w-3.5" />
                {user.email}
              </p>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <Badge tone="cyan">
                  <Shield className="mr-1 h-3 w-3" />
                  {user.role.toUpperCase()}
                </Badge>
                <Badge tone={user.is_active ? 'emerald' : 'rose'}>
                  {user.is_active ? 'Active Account' : 'Disabled'}
                </Badge>
              </div>
            </div>
          </div>
          <div className="text-xs text-slate-400">
            <p>User ID</p>
            <p className="font-mono text-slate-200">{user.id}</p>
            <p className="mt-2">Active Workspace</p>
            <p className="font-mono text-cyan-300">{user.workspace_id}</p>
          </div>
        </div>
      </Card>

      {error ? <ErrorBanner message={error} onDismiss={() => setError(null)} /> : null}
      {savedMsg ? (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-500/40 bg-emerald-950/40 px-4 py-2.5 text-sm text-emerald-200">
          <CheckCircle2 className="h-4 w-4 text-emerald-400" />
          {savedMsg}
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
            <UserCheck className="h-4 w-4 text-cyan-400" />
            Edit Profile
          </h3>
          <form onSubmit={handleSave} className="mt-4 space-y-4">
            <div>
              <label htmlFor="profile-name" className="mb-1.5 block text-xs font-medium text-slate-300">
                Full name
              </label>
              <input
                id="profile-name"
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full rounded-xl border border-slate-700 bg-obsidian-950 px-3.5 py-2.5 text-sm text-slate-100 outline-none focus:border-cyan-500/70"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-400">
                Email address (read-only)
              </label>
              <input
                type="email"
                value={user.email}
                disabled
                className="w-full rounded-xl border border-slate-800 bg-obsidian-950/60 px-3.5 py-2.5 text-sm text-slate-500"
              />
            </div>
            <Button type="submit" disabled={saving}>
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Save Changes
            </Button>
          </form>
        </Card>

        <Card>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
            <Building2 className="h-4 w-4 text-violet-400" />
            Workspace Memberships
          </h3>
          <div className="mt-4 space-y-2.5">
            {user.workspaces.map((ws) => {
              const isCurrent = ws.workspace_id === user.workspace_id;
              return (
                <div
                  key={ws.workspace_id}
                  className="flex items-center justify-between rounded-xl border border-slate-800 bg-obsidian-950/80 px-3.5 py-3"
                >
                  <div>
                    <p className="text-sm font-medium text-slate-100">{ws.workspace_name}</p>
                    <p className="font-mono text-[11px] text-slate-500">{ws.workspace_id}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone="cyan">{ws.role}</Badge>
                    {!isCurrent ? (
                      <Button
                        variant="secondary"
                        onClick={() => void switchWorkspace(ws.workspace_id)}
                        className="px-2.5 py-1 text-xs"
                      >
                        Switch
                      </Button>
                    ) : (
                      <Badge tone="emerald">Active</Badge>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </Card>
      </div>

      <Card>
        <h3 className="text-sm font-semibold text-white">Active Workspace Members</h3>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 text-slate-400">
              <tr>
                <th className="py-2 pr-4 font-medium">Member</th>
                <th className="py-2 pr-4 font-medium">Email</th>
                <th className="py-2 font-medium">Role</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {members.map((m) => (
                <tr key={m.user_id}>
                  <td className="py-2.5 pr-4 font-medium text-slate-200">{m.full_name}</td>
                  <td className="py-2.5 pr-4 text-slate-400">{m.email}</td>
                  <td className="py-2.5">
                    <Badge tone="cyan">{m.role}</Badge>
                  </td>
                </tr>
              ))}
              {members.length === 0 ? (
                <tr>
                  <td colSpan={3} className="py-4 text-center text-slate-500">
                    No members loaded yet.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
