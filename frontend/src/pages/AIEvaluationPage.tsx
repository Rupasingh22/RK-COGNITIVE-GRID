import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Database,
  FlaskConical,
  Play,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import {
  createEvalBaseline,
  fetchEvalAnalytics,
  fetchEvalBaselines,
  fetchEvalDatasets,
  fetchEvalExperiments,
  fetchEvalRegressions,
  startEvalExperiment,
} from '../lib/api';
import type {
  EvalAnalyticsResponse,
  EvalBaselineItem,
  EvalDatasetItem,
  EvalExperimentItem,
  EvalRegressionItem,
} from '../types/api';

type TabId = 'overview' | 'datasets' | 'experiments' | 'regressions';

export function AIEvaluationPage() {
  const [tab, setTab] = useState<TabId>('overview');
  const [analytics, setAnalytics] = useState<EvalAnalyticsResponse | null>(null);
  const [datasets, setDatasets] = useState<EvalDatasetItem[]>([]);
  const [experiments, setExperiments] = useState<EvalExperimentItem[]>([]);
  const [baselines, setBaselines] = useState<EvalBaselineItem[]>([]);
  const [regressions, setRegressions] = useState<EvalRegressionItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [ana, ds, exps, bases, regs] = await Promise.all([
        fetchEvalAnalytics(),
        fetchEvalDatasets(),
        fetchEvalExperiments(),
        fetchEvalBaselines(),
        fetchEvalRegressions(),
      ]);
      setAnalytics(ana);
      setDatasets(ds);
      setExperiments(exps);
      setBaselines(bases);
      setRegressions(regs);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load evaluation workspace.');
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleStart = async (expId: string) => {
    try {
      const exp = await startEvalExperiment(expId);
      setNotice(`Experiment '${exp.name}' finished (${exp.status}).`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to run experiment.');
    }
  };

  const handleSaveBaseline = async (exp: EvalExperimentItem) => {
    try {
      await createEvalBaseline(`${exp.name} Baseline`, exp.id);
      setNotice(`Saved baseline for '${exp.name}'.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save baseline.');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-obsidian-900 p-1">
          {([
            ['overview', 'Overview', ShieldCheck],
            ['datasets', 'Datasets', Database],
            ['experiments', 'Experiments', FlaskConical],
            ['regressions', 'Baselines & Regressions', AlertTriangle],
          ] as const).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-medium transition ${
                tab === id
                  ? 'border border-cyan-500/30 bg-gradient-to-r from-blue-600/30 to-cyan-500/20 text-cyan-200'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          ))}
        </div>
        <Button variant="secondary" onClick={loadAll}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      {error ? (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      ) : null}
      {notice ? (
        <div className="rounded-xl border border-cyan-500/30 bg-cyan-950/25 px-4 py-3 text-sm text-cyan-200">
          {notice}
        </div>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <p className="text-xs uppercase tracking-wider text-slate-400">Datasets</p>
          <p className="mt-2 text-2xl font-semibold text-white">{analytics?.total_datasets ?? 0}</p>
        </Card>
        <Card>
          <p className="text-xs uppercase tracking-wider text-slate-400">Experiments</p>
          <p className="mt-2 text-2xl font-semibold text-cyan-300">
            {analytics?.total_experiments ?? 0}
          </p>
        </Card>
        <Card>
          <p className="text-xs uppercase tracking-wider text-slate-400">Regressions</p>
          <p className="mt-2 text-2xl font-semibold text-amber-300">
            {analytics?.total_regressions ?? 0}
          </p>
        </Card>
        <Card>
          <p className="text-xs uppercase tracking-wider text-slate-400">Human Reviews</p>
          <p className="mt-2 text-2xl font-semibold text-emerald-300">
            {analytics?.total_reviews ?? 0}
          </p>
        </Card>
      </div>

      {tab === 'overview' ? (
        <Card>
          <h3 className="text-sm font-semibold text-white">Evaluation Reliability Overview</h3>
          <p className="mt-2 text-xs text-slate-400">
            Deterministic retrieval, RAG citation, Knowledge Graph, multimodal CER/WER, and safety
            evaluators are active. Optional LLM-as-judge defaults to disabled (no fabricated scores).
          </p>
        </Card>
      ) : null}

      {tab === 'datasets' ? (
        <Card>
          <h3 className="text-sm font-semibold text-white">Versioned Evaluation Datasets</h3>
          <div className="mt-3 divide-y divide-slate-800 text-xs">
            {datasets.length === 0 ? (
              <p className="py-8 text-center text-slate-500">
                No datasets created yet. Use POST /api/v1/evaluations/datasets to register one.
              </p>
            ) : (
              datasets.map((d) => (
                <div key={d.id} className="flex items-center justify-between py-3">
                  <div>
                    <p className="font-medium text-white">{d.name}</p>
                    <p className="text-slate-500">
                      Type: {d.dataset_type} • v{d.latest_version}
                    </p>
                  </div>
                  <Badge tone="cyan">{d.dataset_type}</Badge>
                </div>
              ))
            )}
          </div>
        </Card>
      ) : null}

      {tab === 'experiments' ? (
        <Card>
          <h3 className="text-sm font-semibold text-white">Evaluation Experiments</h3>
          <div className="mt-3 divide-y divide-slate-800 text-xs">
            {experiments.length === 0 ? (
              <p className="py-8 text-center text-slate-500">No experiments recorded yet.</p>
            ) : (
              experiments.map((exp) => (
                <div key={exp.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                  <div>
                    <p className="font-medium text-white">{exp.name}</p>
                    <p className="text-slate-500">
                      {exp.evaluation_type} • {exp.completed_records}/{exp.total_records} records
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone={exp.status === 'completed' ? 'emerald' : 'amber'}>
                      {exp.status}
                    </Badge>
                    {exp.status === 'created' ? (
                      <Button variant="secondary" onClick={() => handleStart(exp.id)}>
                        <Play className="h-3.5 w-3.5" />
                        Run
                      </Button>
                    ) : null}
                    {exp.status === 'completed' ? (
                      <Button variant="ghost" onClick={() => handleSaveBaseline(exp)}>
                        Save Baseline
                      </Button>
                    ) : null}
                  </div>
                </div>
              ))
            )}
          </div>
        </Card>
      ) : null}

      {tab === 'regressions' ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <h3 className="text-sm font-semibold text-white">Saved Baselines</h3>
            <div className="mt-3 divide-y divide-slate-800 text-xs">
              {baselines.length === 0 ? (
                <p className="py-6 text-slate-500">No baselines saved.</p>
              ) : (
                baselines.map((b) => (
                  <div key={b.id} className="py-2.5">
                    <p className="font-medium text-slate-200">{b.name}</p>
                    <p className="text-slate-500">
                      dataset {b.dataset_id} (v{b.dataset_version})
                    </p>
                  </div>
                ))
              )}
            </div>
          </Card>

          <Card>
            <h3 className="text-sm font-semibold text-white">Detected Regressions</h3>
            <div className="mt-3 divide-y divide-slate-800 text-xs">
              {regressions.length === 0 ? (
                <p className="py-6 text-slate-500">No regressions detected.</p>
              ) : (
                regressions.map((r) => (
                  <div key={r.id} className="flex items-center justify-between py-2.5">
                    <div>
                      <p className="font-mono text-slate-200">{r.metric_name}</p>
                      <p className="text-slate-500">
                        {r.baseline_value} → {r.current_value} (Δ {r.delta})
                      </p>
                    </div>
                    <Badge tone={r.severity === 'failure' ? 'rose' : 'amber'}>{r.severity}</Badge>
                  </div>
                ))
              )}
            </div>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
