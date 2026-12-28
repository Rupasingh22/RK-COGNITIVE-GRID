import {
  AlertCircle,
  Ban,
  Cpu,
  History,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import {
  cancelDistributedJob,
  fetchDistributedJobAttempts,
  fetchDistributedJobs,
  fetchDistributedMetrics,
  fetchQueueStats,
  fetchWorkersHealth,
  recoverStaleDistributedJobs,
  retryDistributedJob,
} from '../lib/api';
import type {
  DistributedJobAttemptItem,
  DistributedJobItem,
  DistributedMetricsResponse,
  QueueStatsResponse,
  WorkersHealthResponse,
} from '../types/api';

function jobTone(status: string): 'emerald' | 'amber' | 'rose' | 'blue' | 'slate' | 'violet' {
  switch (status) {
    case 'completed':
      return 'emerald';
    case 'running':
      return 'blue';
    case 'queued':
    case 'pending':
      return 'violet';
    case 'retrying':
      return 'amber';
    case 'failed':
      return 'rose';
    case 'cancelled':
      return 'slate';
    default:
      return 'slate';
  }
}

export function DistributedProcessingPage() {
  const [jobs, setJobs] = useState<DistributedJobItem[]>([]);
  const [metrics, setMetrics] = useState<DistributedMetricsResponse | null>(null);
  const [queues, setQueues] = useState<QueueStatsResponse | null>(null);
  const [workers, setWorkers] = useState<WorkersHealthResponse | null>(null);
  const [statusFilter, setStatusFilter] = useState('');
  const [queueFilter, setQueueFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [autoPoll, setAutoPoll] = useState(false);

  const [selectedJob, setSelectedJob] = useState<DistributedJobItem | null>(null);
  const [attempts, setAttempts] = useState<DistributedJobAttemptItem[]>([]);
  const [busyJobId, setBusyJobId] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [jobsRes, metricsRes, queueRes, workersRes] = await Promise.all([
        fetchDistributedJobs({
          status: statusFilter || undefined,
          queue_name: queueFilter || undefined,
        }),
        fetchDistributedMetrics(),
        fetchQueueStats(),
        fetchWorkersHealth(),
      ]);
      setJobs(jobsRes.items);
      setMetrics(metricsRes);
      setQueues(queueRes);
      setWorkers(workersRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load distributed processing state.');
    } finally {
      setLoading(false);
    }
  }, [queueFilter, statusFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!autoPoll) return;
    const id = window.setInterval(() => void loadAll(), 10000);
    return () => window.clearInterval(id);
  }, [autoPoll, loadAll]);

  const handleInspectAttempts = async (job: DistributedJobItem) => {
    setSelectedJob(job);
    try {
      const res = await fetchDistributedJobAttempts(job.id);
      setAttempts(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load job attempt history.');
    }
  };

  const handleRetry = async (jobId: string) => {
    setBusyJobId(jobId);
    setError(null);
    try {
      await retryDistributedJob(jobId);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Retry failed.');
    } finally {
      setBusyJobId(null);
    }
  };

  const handleCancel = async (jobId: string) => {
    setBusyJobId(jobId);
    setError(null);
    try {
      await cancelDistributedJob(jobId);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Cancellation failed.');
    } finally {
      setBusyJobId(null);
    }
  };

  const handleRecoverStale = async () => {
    setError(null);
    try {
      await recoverStaleDistributedJobs();
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Stale recovery failed.');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-lg font-semibold text-slate-100">
              Distributed Data Processing Engine
            </h2>
            <Badge tone="cyan">Phase 6 Active</Badge>
            <Badge tone={workers?.broker_reachable ? 'emerald' : 'rose'}>
              Broker: {workers?.broker_reachable ? 'Online' : 'Offline'}
            </Badge>
          </div>
          <p className="mt-1 text-sm text-slate-400">
            Celery + Redis asynchronous job queues, worker health, retries, and execution history.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 text-xs text-slate-400">
            <input
              type="checkbox"
              checked={autoPoll}
              onChange={(e) => setAutoPoll(e.target.checked)}
              className="rounded border-slate-700 bg-obsidian-900"
            />
            Auto-refresh (10s)
          </label>
          <Button variant="secondary" onClick={() => void handleRecoverStale()}>
            <ShieldAlert className="h-4 w-4" />
            Recover Stale
          </Button>
          <Button variant="secondary" onClick={() => void loadAll()} disabled={loading}>
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
        </div>
      </div>

      {error ? (
        <Card className="border-rose-500/30 bg-rose-500/5">
          <div className="flex items-center gap-2 text-sm text-rose-300">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        </Card>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
        <Card>
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Total Jobs</p>
          <p className="mt-1.5 text-2xl font-semibold text-white">{metrics?.total_jobs ?? 0}</p>
        </Card>
        <Card>
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Queued</p>
          <p className="mt-1.5 text-2xl font-semibold text-violet-300">{queues?.total_queued ?? 0}</p>
        </Card>
        <Card>
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Running</p>
          <p className="mt-1.5 text-2xl font-semibold text-blue-300">{queues?.total_running ?? 0}</p>
        </Card>
        <Card>
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Completed</p>
          <p className="mt-1.5 text-2xl font-semibold text-emerald-300">{metrics?.total_completed ?? 0}</p>
        </Card>
        <Card>
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Failed</p>
          <p className="mt-1.5 text-2xl font-semibold text-rose-300">{metrics?.total_failed ?? 0}</p>
        </Card>
        <Card>
          <p className="text-[11px] uppercase tracking-wider text-slate-400">Active Workers</p>
          <p className="mt-1.5 text-2xl font-semibold text-cyan-300">
            {workers?.active_workers ?? 0}/{workers?.total_workers ?? 0}
          </p>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <div className="mb-3 flex items-center gap-2">
            <Cpu className="h-4 w-4 text-cyan-300" />
            <h3 className="text-sm font-semibold text-slate-100">Worker Monitoring</h3>
          </div>
          {workers && workers.workers.length > 0 ? (
            <div className="space-y-2">
              {workers.workers.map((w) => (
                <div
                  key={w.worker_name}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-obsidian-900/70 p-3 text-xs"
                >
                  <div>
                    <p className="font-medium text-slate-100">{w.worker_name}</p>
                    <p className="text-slate-500">
                      Queues: {w.queues_json.join(', ')} · Concurrency: {w.concurrency}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-slate-400">
                      Active: {w.active_tasks} · Done: {w.completed_tasks} · Failed: {w.failed_tasks}
                    </span>
                    <Badge tone={w.is_live ? 'emerald' : 'slate'}>
                      {w.is_live ? 'live' : 'stale'}
                    </Badge>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="py-4 text-xs text-slate-500">
              No worker heartbeats recorded yet. Start a Celery worker to process queued tasks.
            </p>
          )}
        </Card>

        <Card>
          <h3 className="mb-3 text-sm font-semibold text-slate-100">Queue Statistics</h3>
          <div className="grid grid-cols-2 gap-3 text-xs">
            {Object.entries(queues?.queues ?? {}).map(([qName, counts]) => (
              <div
                key={qName}
                className="rounded-lg border border-slate-800 bg-obsidian-900/70 p-3"
              >
                <p className="font-medium uppercase tracking-wider text-slate-200">{qName}</p>
                <p className="mt-1 text-slate-400">
                  Queued: {counts.queued ?? 0} · Running: {counts.running ?? 0} · Done: {counts.completed ?? 0}
                </p>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <Card>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-100">Distributed Jobs</h3>
          <div className="flex items-center gap-2">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-700 bg-obsidian-900 px-2.5 py-1 text-xs text-slate-200"
            >
              <option value="">All statuses</option>
              <option value="queued">queued</option>
              <option value="running">running</option>
              <option value="retrying">retrying</option>
              <option value="completed">completed</option>
              <option value="failed">failed</option>
              <option value="cancelled">cancelled</option>
            </select>
            <select
              value={queueFilter}
              onChange={(e) => setQueueFilter(e.target.value)}
              className="rounded-lg border border-slate-700 bg-obsidian-900 px-2.5 py-1 text-xs text-slate-200"
            >
              <option value="">All queues</option>
              <option value="processing">processing</option>
              <option value="priority">priority</option>
              <option value="ingestion">ingestion</option>
              <option value="default">default</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="pb-2 pr-3 font-medium">Job / Document</th>
                <th className="pb-2 pr-3 font-medium">Queue</th>
                <th className="pb-2 pr-3 font-medium">Status</th>
                <th className="pb-2 pr-3 font-medium">Stage / Progress</th>
                <th className="pb-2 pr-3 font-medium">Attempts</th>
                <th className="pb-2 pr-3 font-medium">Duration</th>
                <th className="pb-2 font-medium">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 text-slate-300">
              {jobs.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-6 text-center text-slate-500">
                    No distributed jobs found.
                  </td>
                </tr>
              ) : (
                jobs.map((job) => (
                  <tr key={job.id}>
                    <td className="py-2.5 pr-3">
                      <p className="font-mono text-[11px] text-slate-200">{job.id.slice(0, 14)}...</p>
                      <p className="text-[11px] text-slate-500">{job.document_id ?? '—'}</p>
                    </td>
                    <td className="py-2.5 pr-3 uppercase">{job.queue_name}</td>
                    <td className="py-2.5 pr-3">
                      <Badge tone={jobTone(job.status)}>{job.status}</Badge>
                    </td>
                    <td className="py-2.5 pr-3">
                      <p className="text-slate-300">
                        {job.stage} ({job.progress_percent}%)
                      </p>
                      <div className="mt-1 h-1.5 w-24 overflow-hidden rounded-full bg-slate-800">
                        <div
                          className="h-full bg-cyan-400 transition-all"
                          style={{ width: `${job.progress_percent}%` }}
                        />
                      </div>
                    </td>
                    <td className="py-2.5 pr-3">
                      {job.attempt_count}/{job.max_attempts}
                    </td>
                    <td className="py-2.5 pr-3">
                      {job.execution_duration_ms !== null ? `${job.execution_duration_ms} ms` : '—'}
                    </td>
                    <td className="py-2.5">
                      <div className="flex items-center gap-1">
                        <Button
                          variant="ghost"
                          className="px-2 py-1 text-xs"
                          onClick={() => void handleInspectAttempts(job)}
                        >
                          <History className="h-3.5 w-3.5" />
                        </Button>
                        {(job.status === 'failed' || job.status === 'cancelled') &&
                        job.attempt_count < job.max_attempts ? (
                          <Button
                            variant="ghost"
                            className="px-2 py-1 text-xs"
                            disabled={busyJobId === job.id}
                            onClick={() => void handleRetry(job.id)}
                          >
                            <RotateCcw className="h-3.5 w-3.5" />
                          </Button>
                        ) : null}
                        {['queued', 'pending', 'running', 'retrying'].includes(job.status) ? (
                          <Button
                            variant="ghost"
                            className="px-2 py-1 text-xs text-rose-300 hover:text-rose-200"
                            disabled={busyJobId === job.id}
                            onClick={() => void handleCancel(job.id)}
                          >
                            <Ban className="h-3.5 w-3.5" />
                          </Button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Card>

      {selectedJob ? (
        <Card className="border-cyan-500/30">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-white">
                Job Execution History — <span className="font-mono">{selectedJob.id}</span>
              </h3>
              {selectedJob.error_message ? (
                <p className="mt-1 text-xs text-rose-300">
                  {selectedJob.error_category}: {selectedJob.error_message}
                </p>
              ) : null}
            </div>
            <Button variant="ghost" onClick={() => setSelectedJob(null)}>
              Close
            </Button>
          </div>
          {attempts.length === 0 ? (
            <p className="text-xs text-slate-500">No execution attempts recorded yet.</p>
          ) : (
            <div className="space-y-2 text-xs">
              {attempts.map((a) => (
                <div
                  key={a.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-obsidian-900/70 p-2.5"
                >
                  <div className="flex items-center gap-2">
                    <Badge tone={jobTone(a.status)}>Attempt #{a.attempt_number}</Badge>
                    <span className="text-slate-300">{a.status}</span>
                    <span className="text-slate-500">{a.worker_name ?? '—'}</span>
                  </div>
                  <div className="text-slate-400">
                    {a.execution_duration_ms !== null ? `${a.execution_duration_ms} ms` : '—'}
                    {a.error_message ? ` · ${a.error_message}` : ''}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      ) : null}
    </div>
  );
}
