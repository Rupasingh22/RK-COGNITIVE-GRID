import { useEffect, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { CheckCircle2, KeyRound, Loader2, LogOut, ShieldCheck } from 'lucide-react';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import { ErrorBanner } from '../components/ui/ErrorBanner';
import { useAuth } from '../context/AuthContext';
import { ApiClientError, changePassword, fetchAuditLogs, type AuditLogItem } from '../lib/api';

export function AccountSettingsPage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);

  useEffect(() => {
    if (!user || !['owner', 'admin'].includes(user.role.toLowerCase())) return;
    let active = true;
    fetchAuditLogs()
      .then((rows) => {
        if (active) setAuditLogs(rows);
      })
      .catch(() => {
        // Non-fatal if audit log endpoint is unavailable
      });
    return () => {
      active = false;
    };
  }, [user]);

  if (!user) return null;

  const handleChangePassword = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);

    if (!currentPassword) {
      setError('Enter your current password.');
      return;
    }
    if (newPassword.length < 8 || !/[A-Z]/.test(newPassword) || !/[a-z]/.test(newPassword) || !/\d/.test(newPassword)) {
      setError('New password must be at least 8 characters and include uppercase, lowercase, and a number.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('New password and confirmation do not match.');
      return;
    }

    setSubmitting(true);
    try {
      const res = await changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setSuccess(res.message);
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err.message
          : 'Unable to update password. Please try again.',
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleSignOut = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  return (
    <div className="space-y-6">
      {error ? <ErrorBanner message={error} onDismiss={() => setError(null)} /> : null}
      {success ? (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-500/40 bg-emerald-950/40 px-4 py-2.5 text-sm text-emerald-200">
          <CheckCircle2 className="h-4 w-4 text-emerald-400" />
          {success}
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
            <KeyRound className="h-4 w-4 text-cyan-400" />
            Change Password
          </h3>
          <p className="mt-1 text-xs text-slate-400">
            Changing your password revokes all existing refresh tokens across other sessions.
          </p>

          <form onSubmit={handleChangePassword} className="mt-4 space-y-4">
            <div>
              <label
                htmlFor="current-password"
                className="mb-1.5 block text-xs font-medium text-slate-300"
              >
                Current password
              </label>
              <input
                id="current-password"
                type="password"
                autoComplete="current-password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="w-full rounded-xl border border-slate-700 bg-obsidian-950 px-3.5 py-2.5 text-sm text-slate-100 outline-none focus:border-cyan-500/70"
              />
            </div>
            <div>
              <label
                htmlFor="new-password"
                className="mb-1.5 block text-xs font-medium text-slate-300"
              >
                New password
              </label>
              <input
                id="new-password"
                type="password"
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="w-full rounded-xl border border-slate-700 bg-obsidian-950 px-3.5 py-2.5 text-sm text-slate-100 outline-none focus:border-cyan-500/70"
              />
            </div>
            <div>
              <label
                htmlFor="confirm-new-password"
                className="mb-1.5 block text-xs font-medium text-slate-300"
              >
                Confirm new password
              </label>
              <input
                id="confirm-new-password"
                type="password"
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className="w-full rounded-xl border border-slate-700 bg-obsidian-950 px-3.5 py-2.5 text-sm text-slate-100 outline-none focus:border-cyan-500/70"
              />
            </div>
            <Button type="submit" disabled={submitting}>
              {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Update Password
            </Button>
          </form>
        </Card>

        <Card>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
            <ShieldCheck className="h-4 w-4 text-emerald-400" />
            Security &amp; Session
          </h3>
          <dl className="mt-4 space-y-2.5 text-xs">
            <div className="flex items-center justify-between rounded-lg bg-obsidian-950 px-3.5 py-2.5">
              <dt className="text-slate-400">Account Email</dt>
              <dd className="text-slate-200">{user.email}</dd>
            </div>
            <div className="flex items-center justify-between rounded-lg bg-obsidian-950 px-3.5 py-2.5">
              <dt className="text-slate-400">Assigned Role</dt>
              <dd>
                <Badge tone="cyan">{user.role.toUpperCase()}</Badge>
              </dd>
            </div>
            <div className="flex items-center justify-between rounded-lg bg-obsidian-950 px-3.5 py-2.5">
              <dt className="text-slate-400">Active Workspace</dt>
              <dd className="font-mono text-cyan-300">{user.workspace_id}</dd>
            </div>
            <div className="flex items-center justify-between rounded-lg bg-obsidian-950 px-3.5 py-2.5">
              <dt className="text-slate-400">Authentication</dt>
              <dd className="text-emerald-300">JWT Access + Rotating Refresh</dd>
            </div>
          </dl>

          <div className="mt-6 border-t border-slate-800 pt-5">
            <Button variant="secondary" onClick={handleSignOut} className="w-full justify-center">
              <LogOut className="h-4 w-4" />
              Sign out &amp; revoke refresh token
            </Button>
          </div>
        </Card>
      </div>

      {['owner', 'admin'].includes(user.role.toLowerCase()) ? (
        <Card>
          <h3 className="text-sm font-semibold text-white">Security Audit Log</h3>
          <p className="mt-1 text-xs text-slate-400">
            Recent authentication and governance events for this workspace (secrets redacted).
          </p>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-4 font-medium">Action</th>
                  <th className="py-2 pr-4 font-medium">Status</th>
                  <th className="py-2 pr-4 font-medium">User</th>
                  <th className="py-2 font-medium">Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {auditLogs.map((log) => (
                  <tr key={log.id}>
                    <td className="py-2 pr-4 font-mono text-cyan-300">{log.action}</td>
                    <td className="py-2 pr-4">
                      <Badge tone={log.status === 'success' ? 'emerald' : 'rose'}>
                        {log.status}
                      </Badge>
                    </td>
                    <td className="py-2 pr-4 font-mono text-slate-400">{log.user_id ?? '—'}</td>
                    <td className="py-2 text-slate-400">
                      {new Date(log.created_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
                {auditLogs.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="py-4 text-center text-slate-500">
                      No audit events recorded yet.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </Card>
      ) : null}
    </div>
  );
}
