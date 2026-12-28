import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Database,
  Layers,
  RefreshCw,
  Search,
  Sparkles,
} from 'lucide-react';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import {
  embedDocumentChunks,
  fetchDocuments,
  fetchSearchAnalytics,
  fetchSearchConfig,
  fetchVectorStats,
  runSearch,
} from '../lib/api';
import type {
  DocumentItem,
  SearchAnalyticsResponse,
  SearchConfigResponse,
  SearchMode,
  SearchResponse,
  SearchResultItem,
  VectorStatsResponse,
} from '../types/api';

type TabId = 'search' | 'embeddings' | 'analytics';

function highlightExcerpt(text: string, query: string): string {
  if (!query.trim()) return text;
  return text;
}

export function SearchPage() {
  const [tab, setTab] = useState<TabId>('search');
  const [mode, setMode] = useState<SearchMode>('hybrid');
  const [query, setQuery] = useState('');
  const [topK, setTopK] = useState(10);
  const [fileFormat, setFileFormat] = useState('');
  const [entityFilter, setEntityFilter] = useState('');
  const [searching, setSearching] = useState(false);
  const [searchResult, setSearchResult] = useState<SearchResponse | null>(null);
  const [selectedHit, setSelectedHit] = useState<SearchResultItem | null>(null);

  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [analytics, setAnalytics] = useState<SearchAnalyticsResponse | null>(null);
  const [vectorStats, setVectorStats] = useState<VectorStatsResponse | null>(null);
  const [config, setConfig] = useState<SearchConfigResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadMeta = useCallback(async () => {
    try {
      const [docs, ana, vec, cfg] = await Promise.all([
        fetchDocuments(),
        fetchSearchAnalytics(),
        fetchVectorStats(),
        fetchSearchConfig(),
      ]);
      setDocuments(docs.items);
      setAnalytics(ana);
      setVectorStats(vec);
      setConfig(cfg);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load search metadata.');
    }
  }, []);

  useEffect(() => {
    void loadMeta();
  }, [loadMeta]);

  const handleSearch = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const cleaned = query.trim();
    if (!cleaned) return;
    setSearching(true);
    setError(null);
    setNotice(null);
    try {
      const res = await runSearch(mode, {
        query: cleaned,
        top_k: topK,
        include_entities: true,
        filters: {
          ...(fileFormat ? { file_format: fileFormat } : {}),
          ...(entityFilter.trim() ? { entity_name: entityFilter.trim() } : {}),
        },
      });
      setSearchResult(res);
      setSelectedHit(res.results[0] ?? null);
      void loadMeta();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Search request failed.');
    } finally {
      setSearching(false);
    }
  };

  const handleEmbedDoc = async (docId: string, rebuild = false) => {
    setError(null);
    setNotice(null);
    try {
      const job = await embedDocumentChunks(docId, rebuild);
      setNotice(
        `${rebuild ? 'Re-embedded' : 'Embedded'} document: ${job.processed_chunks} processed, ${job.skipped_chunks} skipped (${job.status}).`,
      );
      await loadMeta();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Embedding job failed.');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-obsidian-900 p-1">
          {([
            ['search', 'Search & Discovery', Search],
            ['embeddings', 'Embedding Pipeline', Database],
            ['analytics', 'Vectors & Analytics', Activity],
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

        <Button variant="secondary" onClick={loadMeta}>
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

      {tab === 'search' ? (
        <div className="space-y-6">
          <Card>
            <form onSubmit={handleSearch} className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                {(['hybrid', 'semantic', 'keyword'] as SearchMode[]).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setMode(m)}
                    className={`flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium capitalize transition ${
                      mode === m
                        ? 'border-cyan-500/40 bg-cyan-500/15 text-cyan-200'
                        : 'border-slate-800 bg-obsidian-950 text-slate-400 hover:text-white'
                    }`}
                  >
                    {m === 'hybrid' ? <Layers className="h-3 w-3" /> : null}
                    {m === 'semantic' ? <Sparkles className="h-3 w-3" /> : null}
                    {m === 'keyword' ? <Search className="h-3 w-3" /> : null}
                    {m}
                  </button>
                ))}
              </div>

              <div className="flex flex-wrap gap-3">
                <div className="relative flex-1 min-w-[240px]">
                  <Search className="absolute left-3.5 top-3 h-4 w-4 text-slate-500" />
                  <input
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder='Search documents, chunks, phrases ("exact phrase")...'
                    className="w-full rounded-xl border border-slate-700 bg-obsidian-950 py-2.5 pl-10 pr-4 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
                  />
                </div>
                <Button variant="primary" type="submit" disabled={searching}>
                  {searching ? 'Searching...' : 'Search'}
                </Button>
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <select
                  value={fileFormat}
                  onChange={(e) => setFileFormat(e.target.value)}
                  className="rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-xs text-slate-100"
                >
                  <option value="">All Formats</option>
                  <option value="pdf">PDF</option>
                  <option value="docx">DOCX</option>
                  <option value="txt">TXT</option>
                  <option value="csv">CSV</option>
                  <option value="xlsx">XLSX</option>
                  <option value="json">JSON</option>
                </select>
                <input
                  value={entityFilter}
                  onChange={(e) => setEntityFilter(e.target.value)}
                  placeholder="Filter by KG entity..."
                  className="rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-xs text-slate-100 placeholder-slate-500"
                />
                <select
                  value={topK}
                  onChange={(e) => setTopK(Number(e.target.value))}
                  className="rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-xs text-slate-100"
                >
                  {[5, 10, 20, 50].map((k) => (
                    <option key={k} value={k}>
                      Top {k} results
                    </option>
                  ))}
                </select>
              </div>
            </form>
          </Card>

          {searchResult?.warning ? (
            <div className="rounded-xl border border-amber-500/40 bg-amber-950/25 px-4 py-3 text-xs text-amber-200">
              {searchResult.warning}
            </div>
          ) : null}

          <div className="grid gap-6 xl:grid-cols-3">
            <div className="space-y-3 xl:col-span-2">
              {searchResult ? (
                <>
                  <div className="flex items-center justify-between text-xs text-slate-400">
                    <span>
                      {searchResult.total_results} result(s) via{' '}
                      <span className="capitalize text-cyan-300">{searchResult.search_method}</span>{' '}
                      in {searchResult.duration_ms} ms
                    </span>
                    {searchResult.degraded_fallback ? (
                      <Badge tone="amber">Keyword Fallback</Badge>
                    ) : null}
                  </div>
                  {searchResult.results.length === 0 ? (
                    <Card>
                      <p className="py-10 text-center text-xs text-slate-500">
                        No matching chunks found. Ensure documents are processed (Phase 5) and embedded for semantic search.
                      </p>
                    </Card>
                  ) : (
                    searchResult.results.map((hit) => (
                      <button
                        key={hit.chunk_id}
                        type="button"
                        onClick={() => setSelectedHit(hit)}
                        className={`w-full text-left rounded-2xl border p-4 transition ${
                          selectedHit?.chunk_id === hit.chunk_id
                            ? 'border-cyan-500/50 bg-obsidian-850'
                            : 'border-slate-800 bg-obsidian-900 hover:border-slate-700'
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-sm font-semibold text-white">{hit.document_title}</p>
                          <div className="flex items-center gap-1.5">
                            {hit.retrieval_sources.map((src) => (
                              <Badge key={src} tone={src === 'semantic' ? 'violet' : 'cyan'}>
                                {src}
                              </Badge>
                            ))}
                            <span className="font-mono text-xs text-emerald-300">
                              {hit.score.toFixed(3)}
                            </span>
                          </div>
                        </div>
                        {hit.heading ? (
                          <p className="mt-1 text-xs font-medium text-blue-300">{hit.heading}</p>
                        ) : null}
                        <p className="mt-2 text-xs leading-relaxed text-slate-300">
                          {highlightExcerpt(hit.excerpt, query)}
                        </p>
                        <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-slate-500">
                          {hit.page_number ? <span>Page {hit.page_number}</span> : null}
                          {hit.sheet_name ? <span>Sheet {hit.sheet_name}</span> : null}
                          <span className="font-mono">{hit.chunk_id}</span>
                        </div>
                      </button>
                    ))
                  )}
                </>
              ) : (
                <Card>
                  <p className="py-12 text-center text-xs text-slate-500">
                    Enter a query above to run Keyword, Semantic, or Hybrid RRF search.
                  </p>
                </Card>
              )}
            </div>

            <div>
              <Card>
                <h3 className="text-sm font-semibold text-white">Score Breakdown & Provenance</h3>
                {selectedHit ? (
                  <div className="mt-3 space-y-3 text-xs">
                    <div className="grid grid-cols-2 gap-2 rounded-lg bg-obsidian-950 p-3">
                      <div>
                        <p className="text-slate-500">Semantic</p>
                        <p className="font-mono text-violet-300">
                          {selectedHit.explanation.semantic_score ?? '—'}
                        </p>
                      </div>
                      <div>
                        <p className="text-slate-500">Keyword</p>
                        <p className="font-mono text-cyan-300">
                          {selectedHit.explanation.keyword_score ?? '—'}
                        </p>
                      </div>
                      <div>
                        <p className="text-slate-500">RRF Score</p>
                        <p className="font-mono text-blue-300">
                          {selectedHit.explanation.rrf_score ?? '—'}
                        </p>
                      </div>
                      <div>
                        <p className="text-slate-500">Hybrid</p>
                        <p className="font-mono text-emerald-300">
                          {selectedHit.explanation.hybrid_score ?? selectedHit.score.toFixed(4)}
                        </p>
                      </div>
                    </div>

                    {selectedHit.related_entities.length > 0 ? (
                      <div>
                        <p className="text-slate-400">Related KG Entities</p>
                        <div className="mt-1.5 flex flex-wrap gap-1.5">
                          {selectedHit.related_entities.map((ent) => (
                            <Badge key={ent.entity_id} tone="blue">
                              {ent.canonical_name}
                            </Badge>
                          ))}
                        </div>
                      </div>
                    ) : null}

                    <div>
                      <p className="text-slate-400">Chunk Provenance</p>
                      <p className="mt-1 font-mono text-[11px] text-slate-300">
                        doc: {selectedHit.document_id}
                      </p>
                      <p className="font-mono text-[11px] text-slate-300">
                        chunk: {selectedHit.chunk_id}
                      </p>
                    </div>
                  </div>
                ) : (
                  <p className="mt-3 text-xs text-slate-500">
                    Select a search result to inspect its ranking components and entity links.
                  </p>
                )}
              </Card>
            </div>
          </div>
        </div>
      ) : null}

      {tab === 'embeddings' ? (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-2 pb-4">
            <div>
              <h3 className="text-sm font-semibold text-white">Document Embedding Pipeline</h3>
              <p className="text-xs text-slate-400">
                Active Model: {config?.embedding.model_name ?? '—'} ({config?.embedding.dimensions ?? 0}d)
              </p>
            </div>
            <Badge tone={vectorStats?.reachable ? 'emerald' : 'amber'}>
              Qdrant: {vectorStats?.reachable ? 'Connected' : 'Offline'}
            </Badge>
          </div>
          <div className="divide-y divide-slate-800">
            {documents.length === 0 ? (
              <p className="py-6 text-xs text-slate-500">
                No documents available yet. Upload and process documents in Data Ingestion.
              </p>
            ) : (
              documents.slice(0, 25).map((doc) => (
                <div
                  key={doc.id}
                  className="flex flex-wrap items-center justify-between gap-3 py-3 text-xs"
                >
                  <div>
                    <p className="font-medium text-slate-200">{doc.filename}</p>
                    <p className="text-slate-500">
                      Status: {doc.status} • Format: {doc.file_format ?? 'unknown'}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button variant="secondary" onClick={() => handleEmbedDoc(doc.id, false)}>
                      Embed Chunks
                    </Button>
                    <Button variant="ghost" onClick={() => handleEmbedDoc(doc.id, true)}>
                      Rebuild
                    </Button>
                  </div>
                </div>
              ))
            )}
          </div>
        </Card>
      ) : null}

      {tab === 'analytics' ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Card>
            <p className="text-xs uppercase tracking-wider text-slate-400">Total Searches</p>
            <p className="mt-2 text-2xl font-semibold text-white">
              {analytics?.total_searches ?? 0}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Failed: {analytics?.failed_searches ?? 0}
            </p>
          </Card>
          <Card>
            <p className="text-xs uppercase tracking-wider text-slate-400">Avg Latency</p>
            <p className="mt-2 text-2xl font-semibold text-cyan-300">
              {analytics?.avg_duration_ms ?? 0} ms
            </p>
          </Card>
          <Card>
            <p className="text-xs uppercase tracking-wider text-slate-400">Embedding Coverage</p>
            <p className="mt-2 text-2xl font-semibold text-emerald-300">
              {analytics?.embedding_coverage_percent ?? 0}%
            </p>
            <p className="mt-1 text-xs text-slate-500">
              {analytics?.embedded_chunks ?? 0} / {analytics?.total_chunks ?? 0} chunks
            </p>
          </Card>
          <Card>
            <p className="text-xs uppercase tracking-wider text-slate-400">Qdrant Vectors</p>
            <p className="mt-2 text-2xl font-semibold text-violet-300">
              {vectorStats?.collection?.points_count ?? 0}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Collection: {config?.default_collection ?? '—'}
            </p>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
