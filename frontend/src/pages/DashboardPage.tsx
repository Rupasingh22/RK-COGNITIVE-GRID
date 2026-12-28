import {
  AlertCircle,
  CheckCircle2,
  Cpu,
  HardDrive,
  Layers,
  Server,
  ShieldCheck,
} from 'lucide-react';
import type { HealthState } from '../hooks/useHealth';
import { API_BASE_URL } from '../lib/api';
import { Badge } from '../components/ui/Badge';
import { Card } from '../components/ui/Card';
import { StatusDot } from '../components/ui/StatusDot';

interface DashboardPageProps {
  health: HealthState;
}

function componentTone(status: string): 'emerald' | 'blue' | 'violet' | 'amber' | 'slate' {
  switch (status) {
    case 'ready':
      return 'emerald';
    case 'configured':
      return 'blue';
    case 'standby':
      return 'slate';
    case 'disabled':
      return 'amber';
    default:
      return 'violet';
  }
}

export function DashboardPage({ health }: DashboardPageProps) {
  const { data, loading, error, lastChecked } = health;

  return (
    <div className="space-y-6">
      {/* Hero Banner */}
      <Card className="relative overflow-hidden border-blue-500/20 bg-gradient-to-br from-obsidian-850 via-obsidian-850 to-obsidian-900">
        <div className="pointer-events-none absolute -right-20 -top-20 h-64 w-64 rounded-full bg-violet-600/10 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 left-1/3 h-64 w-64 rounded-full bg-cyan-500/10 blur-3xl" />
        <div className="relative flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <Badge tone="cyan" className="mb-3">
              System Architecture &amp; Foundation
            </Badge>
            <h2 className="text-2xl font-semibold tracking-tight text-white sm:text-3xl">
              RK-COGNITIVE-GRID Control Shell
            </h2>
            <p className="mt-2 max-w-2xl text-sm leading-relaxed text-slate-400">
              Modular FastAPI backend connected to a React + TypeScript + Tailwind CSS v3
              enterprise shell. No AI models, mock intelligence results, or heavy data
              services are loaded during Phase 2.
            </p>
          </div>
          <div className="shrink-0 rounded-xl border border-slate-800/90 bg-obsidian-900/90 px-4 py-3 text-xs">
            <p className="font-medium text-slate-400">Configured API Endpoint</p>
            <p className="mt-1 font-mono text-cyan-300">{API_BASE_URL}/api/v1/health</p>
            <p className="mt-1.5 text-slate-500">
              Last checked:{' '}
              {lastChecked ? lastChecked.toLocaleTimeString() : 'Not checked yet'}
            </p>
          </div>
        </div>
      </Card>

      {/* Summary Metrics */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <div className="flex items-start justify-between">
            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
                Backend Health
              </p>
              <p className="mt-2 text-2xl font-semibold text-white">
                {loading ? 'Checking' : data ? data.status.toUpperCase() : 'OFFLINE'}
              </p>
              <p className="mt-1 text-xs text-slate-400">
                {data
                  ? `${data.service} v${data.version}`
                  : error ?? 'Start FastAPI server to connect'}
              </p>
            </div>
            <div className="rounded-xl border border-blue-500/20 bg-blue-500/10 p-2.5 text-blue-300">
              <Server className="h-5 w-5" />
            </div>
          </div>
        </Card>

        <Card>
          <div className="flex items-start justify-between">
            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
                API Uptime
              </p>
              <p className="mt-2 text-2xl font-semibold text-white">
                {data ? `${data.uptime_seconds.toFixed(1)}s` : '—'}
              </p>
              <p className="mt-1 text-xs text-slate-400">
                {data ? `Environment: ${data.environment}` : 'Awaiting live response'}
              </p>
            </div>
            <div className="rounded-xl border border-cyan-500/20 bg-cyan-500/10 p-2.5 text-cyan-300">
              <Layers className="h-5 w-5" />
            </div>
          </div>
        </Card>

        <Card>
          <div className="flex items-start justify-between">
            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
                Compute Profile
              </p>
              <p className="mt-2 text-2xl font-semibold text-white">CPU Mode</p>
              <p className="mt-1 text-xs text-slate-400">
                Lightweight foundation (no CUDA)
              </p>
            </div>
            <div className="rounded-xl border border-violet-500/20 bg-violet-500/10 p-2.5 text-violet-300">
              <Cpu className="h-5 w-5" />
            </div>
          </div>
        </Card>

        <Card>
          <div className="flex items-start justify-between">
            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
                Security Posture
              </p>
              <p className="mt-2 text-2xl font-semibold text-white">Protected</p>
              <p className="mt-1 text-xs text-slate-400">
                .gitignore &amp; .env.example active
              </p>
            </div>
            <div className="rounded-xl border border-emerald-500/20 bg-emerald-500/10 p-2.5 text-emerald-300">
              <ShieldCheck className="h-5 w-5" />
            </div>
          </div>
        </Card>
      </div>

      {/* Live Backend Components */}
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <div className="flex items-center justify-between gap-2 border-b border-slate-800/80 pb-4">
            <div>
              <h3 className="text-base font-semibold text-white">
                Service &amp; Interface Boundaries
              </h3>
              <p className="mt-0.5 text-xs text-slate-400">
                Live status reported by <span className="font-mono">GET /api/v1/health</span>
              </p>
            </div>
            {data ? (
              <Badge tone="emerald">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Connected
              </Badge>
            ) : error ? (
              <Badge tone="rose">
                <AlertCircle className="h-3.5 w-3.5" />
                Disconnected
              </Badge>
            ) : null}
          </div>

          {data ? (
            <div className="mt-4 space-y-3">
              {data.components.map((component) => (
                <div
                  key={component.name}
                  className="flex flex-col gap-2 rounded-xl border border-slate-800/80 bg-obsidian-900/70 p-3.5 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="flex items-start gap-3">
                    <div className="mt-1.5">
                      <StatusDot
                        tone={component.status === 'ready' ? 'emerald' : component.configured ? 'cyan' : 'amber'}
                      />
                    </div>
                    <div>
                      <p className="text-sm font-medium capitalize text-slate-100">
                        {component.name.replace(/_/g, ' ')}
                      </p>
                      <p className="text-xs text-slate-400">{component.detail}</p>
                    </div>
                  </div>
                  <Badge tone={componentTone(component.status)}>
                    {component.status}
                  </Badge>
                </div>
              ))}
            </div>
          ) : (
            <div className="mt-4 rounded-xl border border-dashed border-slate-700/80 bg-obsidian-900/50 p-6 text-center">
              <p className="text-sm font-medium text-slate-300">
                {loading
                  ? 'Connecting to backend health endpoint...'
                  : 'Unable to retrieve live component status.'}
              </p>
              {error ? (
                <p className="mt-2 font-mono text-xs text-rose-300">{error}</p>
              ) : null}
              <p className="mt-3 text-xs text-slate-500">
                Run Uvicorn from <span className="font-mono">backend/</span> and click Refresh.
              </p>
            </div>
          )}
        </Card>

        <Card>
          <div className="border-b border-slate-800/80 pb-4">
            <h3 className="text-base font-semibold text-white">Architecture Layers</h3>
            <p className="mt-0.5 text-xs text-slate-400">
              Phase 2 foundation boundaries
            </p>
          </div>
          <ul className="mt-4 space-y-3 text-xs">
            {[
              { name: 'API Routing & Versioning', path: 'app/api/v1/', tone: 'blue' as const },
              { name: 'Config & Structured Logging', path: 'app/core/', tone: 'cyan' as const },
              { name: 'Service & Repository Layer', path: 'app/services, repositories/', tone: 'violet' as const },
              { name: 'DB & Cache Interfaces', path: 'app/infrastructure/database/', tone: 'blue' as const },
              { name: 'Background Task Interfaces', path: 'app/infrastructure/tasks/', tone: 'cyan' as const },
              { name: 'AI & Retrieval Interfaces', path: 'app/infrastructure/ai/', tone: 'violet' as const },
            ].map((layer) => (
              <li
                key={layer.name}
                className="rounded-xl border border-slate-800/70 bg-obsidian-900/60 p-3"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-slate-200">{layer.name}</span>
                  <Badge tone={layer.tone}>Ready</Badge>
                </div>
                <p className="mt-1 font-mono text-[11px] text-slate-500">{layer.path}</p>
              </li>
            ))}
          </ul>
          <div className="mt-4 flex items-center gap-2 rounded-xl border border-slate-800/80 bg-obsidian-900/80 p-3 text-[11px] text-slate-400">
            <HardDrive className="h-4 w-4 shrink-0 text-cyan-400" />
            <span>Project venv and node_modules remain stored on drive D:.</span>
          </div>
        </Card>
      </div>
    </div>
  );
}
