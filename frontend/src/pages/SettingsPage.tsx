import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Settings, ShieldCheck } from 'lucide-react';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import { ErrorBanner } from '../components/ui/ErrorBanner';
import {
  fetchModelsStatus,
  fetchMultimodalCapabilities,
  fetchRagConfig,
  fetchSearchConfig,
  type ModelsStatusResponse,
} from '../lib/api';
import type {
  MultimodalCapabilitiesResponse,
  RagConfigResponse,
  SearchConfigResponse,
} from '../types/api';

export function SettingsPage() {
  const [searchCfg, setSearchCfg] = useState<SearchConfigResponse | null>(null);
  const [ragCfg, setRagCfg] = useState<RagConfigResponse | null>(null);
  const [mmCaps, setMmCaps] = useState<MultimodalCapabilitiesResponse | null>(null);
  const [modelsStatus, setModelsStatus] = useState<ModelsStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadConfigs = useCallback(async () => {
    setError(null);
    try {
      const [s, r, m, ms] = await Promise.all([
        fetchSearchConfig(),
        fetchRagConfig(),
        fetchMultimodalCapabilities(),
        fetchModelsStatus(),
      ]);
      setSearchCfg(s);
      setRagCfg(r);
      setMmCaps(m);
      setModelsStatus(ms);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load backend configuration.');
    }
  }, []);

  useEffect(() => {
    void loadConfigs();
  }, [loadConfigs]);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-sm text-slate-300">
          <Settings className="h-4 w-4 text-cyan-300" />
          Live read-only configuration profile (secrets are never exposed to the browser)
        </div>
        <Button variant="secondary" onClick={loadConfigs}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      {error ? <ErrorBanner message={error} onDismiss={() => setError(null)} /> : null}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <h3 className="text-sm font-semibold text-white">Search &amp; Embedding Profile</h3>
          <dl className="mt-3 space-y-2 text-xs">
            <div className="flex justify-between rounded-lg bg-obsidian-950 px-3 py-2">
              <dt className="text-slate-400">Embedding Provider</dt>
              <dd className="font-mono text-cyan-300">{searchCfg?.embedding_provider ?? '—'}</dd>
            </div>
            <div className="flex justify-between rounded-lg bg-obsidian-950 px-3 py-2">
              <dt className="text-slate-400">Model &amp; Dimensions</dt>
              <dd className="font-mono text-slate-200">
                {searchCfg?.embedding.model_name ?? '—'} ({searchCfg?.embedding.dimensions ?? 0}d)
              </dd>
            </div>
            <div className="flex justify-between rounded-lg bg-obsidian-950 px-3 py-2">
              <dt className="text-slate-400">Default Collection</dt>
              <dd className="font-mono text-slate-200">{searchCfg?.default_collection ?? '—'}</dd>
            </div>
            <div className="flex justify-between rounded-lg bg-obsidian-950 px-3 py-2">
              <dt className="text-slate-400">RRF Weights (Semantic / Keyword)</dt>
              <dd className="font-mono text-slate-200">
                {searchCfg?.semantic_weight ?? '—'} / {searchCfg?.keyword_weight ?? '—'}
              </dd>
            </div>
          </dl>
        </Card>

        <Card>
          <h3 className="text-sm font-semibold text-white">RAG &amp; LLM Profile</h3>
          <dl className="mt-3 space-y-2 text-xs">
            <div className="flex justify-between rounded-lg bg-obsidian-950 px-3 py-2">
              <dt className="text-slate-400">LLM Provider</dt>
              <dd className="font-mono text-violet-300">{ragCfg?.llm_provider ?? '—'}</dd>
            </div>
            <div className="flex justify-between rounded-lg bg-obsidian-950 px-3 py-2">
              <dt className="text-slate-400">Model Name</dt>
              <dd className="font-mono text-slate-200">{ragCfg?.llm_model_name ?? '—'}</dd>
            </div>
            <div className="flex justify-between rounded-lg bg-obsidian-950 px-3 py-2">
              <dt className="text-slate-400">Context Token Budget</dt>
              <dd className="font-mono text-slate-200">{ragCfg?.context_token_budget ?? '—'}</dd>
            </div>
            <div className="flex justify-between rounded-lg bg-obsidian-950 px-3 py-2">
              <dt className="text-slate-400">Prompt Version</dt>
              <dd className="font-mono text-slate-200">v{ragCfg?.prompt_version ?? '—'}</dd>
            </div>
          </dl>
        </Card>
      </div>

      <Card>
        <div className="flex items-center gap-2 text-sm font-semibold text-white">
          <ShieldCheck className="h-4 w-4 text-emerald-300" />
          Multimodal Runtime Capabilities
        </div>
        <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4 text-xs">
          {[
            ['OCR Engine', mmCaps?.ocr_available, mmCaps?.ocr_provider],
            ['Vision Model', mmCaps?.vision_available, mmCaps?.vision_provider],
            ['Transcription', mmCaps?.transcription_available, mmCaps?.transcription_provider],
            ['FFmpeg', mmCaps?.ffmpeg_available, mmCaps?.ffmpeg_available ? 'ready' : 'unavailable'],
          ].map(([label, ok, detail]) => (
            <div
              key={String(label)}
              className="flex items-center justify-between rounded-lg bg-obsidian-950 px-3 py-2.5"
            >
              <span className="text-slate-300">{String(label)}</span>
              <Badge tone={ok ? 'emerald' : 'amber'}>
                {ok ? String(detail) : 'unavailable'}
              </Badge>
            </div>
          ))}
        </div>
      </Card>

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-white">
            Local Model Management &amp; Ollama Runtime
          </h3>
          <Badge tone={modelsStatus?.ollama.reachable ? 'emerald' : 'amber'}>
            {modelsStatus?.ollama.reachable ? 'Ollama Online' : 'Ollama Offline'}
          </Badge>
        </div>
        <dl className="mt-3 grid gap-2 text-xs sm:grid-cols-2 lg:grid-cols-3">
          <div className="flex justify-between rounded-lg bg-obsidian-950 px-3 py-2">
            <dt className="text-slate-400">Hardware Profile</dt>
            <dd className="font-mono text-slate-200">
              {modelsStatus?.hardware_profile ?? 'cpu-lightweight'}
            </dd>
          </div>
          <div className="flex justify-between rounded-lg bg-obsidian-950 px-3 py-2">
            <dt className="text-slate-400">qwen2.5:1.5b (LLM)</dt>
            <dd>
              <Badge tone={modelsStatus?.recommended_local_models.llm.installed ? 'emerald' : 'amber'}>
                {modelsStatus?.recommended_local_models.llm.installed ? 'installed' : 'not detected'}
              </Badge>
            </dd>
          </div>
          <div className="flex justify-between rounded-lg bg-obsidian-950 px-3 py-2">
            <dt className="text-slate-400">moondream:latest (Vision)</dt>
            <dd>
              <Badge tone={modelsStatus?.recommended_local_models.vision.installed ? 'emerald' : 'amber'}>
                {modelsStatus?.recommended_local_models.vision.installed ? 'installed' : 'not detected'}
              </Badge>
            </dd>
          </div>
        </dl>
        <p className="mt-3 text-[11px] text-slate-500">
          Model cache path:{' '}
          <span className="font-mono text-slate-300">
            {modelsStatus?.models_cache_path ?? '—'}
          </span>
        </p>
        {modelsStatus?.ollama.models.length ? (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {modelsStatus.ollama.models.map((m) => (
              <Badge key={m.name} tone="cyan">
                {m.name}
              </Badge>
            ))}
          </div>
        ) : null}
      </Card>
    </div>
  );
}
