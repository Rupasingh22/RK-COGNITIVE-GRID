import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  GitMerge,
  Layers,
  Network,
  RefreshCw,
  Search,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import {
  buildDocumentKnowledgeGraph,
  fetchAmbiguousEntities,
  fetchDocuments,
  fetchKGAnalyticsOverview,
  fetchKGEntities,
  fetchKGJobs,
  fetchKGRelationships,
  mergeKGEntities,
  reconcileNeo4jGraph,
  retryKGJob,
  traverseKnowledgeGraph,
} from '../lib/api';
import type {
  AmbiguousEntityCandidate,
  DocumentItem,
  GraphEdgeDTO,
  GraphNodeDTO,
  KGEntityItem,
  KGOverviewAnalyticsResponse,
  KGRelationshipItem,
  KnowledgeGraphJobItem,
} from '../types/api';

type TabId = 'overview' | 'explorer' | 'processing';

const TYPE_COLORS: Record<string, string> = {
  Person: '#38bdf8',
  Organization: '#a78bfa',
  Company: '#818cf8',
  Technology: '#34d399',
  Software: '#2dd4bf',
  Product: '#fbbf24',
  Location: '#fb7185',
  Concept: '#f472b6',
  Topic: '#60a5fa',
  Event: '#fb923c',
  Document: '#94a3b8',
};

function nodeColor(entityType: string): string {
  return TYPE_COLORS[entityType] ?? '#38bdf8';
}

export function KnowledgeGraphPage() {
  const [tab, setTab] = useState<TabId>('overview');
  const [overview, setOverview] = useState<KGOverviewAnalyticsResponse | null>(null);
  const [entities, setEntities] = useState<KGEntityItem[]>([]);
  const [relationships, setRelationships] = useState<KGRelationshipItem[]>([]);
  const [jobs, setJobs] = useState<KnowledgeGraphJobItem[]>([]);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [ambiguous, setAmbiguous] = useState<AmbiguousEntityCandidate[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  // Explorer state
  const [searchQuery, setSearchQuery] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [depth, setDepth] = useState(2);
  const [selectedEntity, setSelectedEntity] = useState<KGEntityItem | null>(null);
  const [selectedRel, setSelectedRel] = useState<KGRelationshipItem | null>(null);
  const [graphNodes, setGraphNodes] = useState<GraphNodeDTO[]>([]);
  const [graphEdges, setGraphEdges] = useState<GraphEdgeDTO[]>([]);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState<{ x: number; y: number } | null>(null);

  // Merge state
  const [mergeSourceId, setMergeSourceId] = useState('');
  const [mergeTargetId, setMergeTargetId] = useState('');

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, entRes, relRes, jobRes, docRes, ambRes] = await Promise.all([
        fetchKGAnalyticsOverview(),
        fetchKGEntities({ limit: 100 }),
        fetchKGRelationships({ limit: 200 }),
        fetchKGJobs(),
        fetchDocuments(),
        fetchAmbiguousEntities(),
      ]);
      setOverview(ov);
      setEntities(entRes.items);
      setRelationships(relRes.items);
      setJobs(jobRes.items);
      setDocuments(docRes.items);
      setAmbiguous(ambRes.items);

      setGraphNodes(
        entRes.items.slice(0, 40).map((e) => ({
          id: e.id,
          label: e.canonical_name,
          entity_type: e.entity_type,
          degree: e.degree,
          mention_count: e.mention_count,
          description: e.description,
          aliases: e.aliases_json,
          source_doc_ids: e.source_doc_ids_json,
        })),
      );
      const visibleIds = new Set(entRes.items.slice(0, 40).map((e) => e.id));
      setGraphEdges(
        relRes.items
          .filter((r) => visibleIds.has(r.source_entity_id) && visibleIds.has(r.target_entity_id))
          .map((r) => ({
            id: r.id,
            source: r.source_entity_id,
            target: r.target_entity_id,
            relation_type: r.relation_type,
            confidence: r.confidence,
            evidence_count: r.evidence_count,
          })),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load knowledge graph data.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const entityTypes = useMemo(() => {
    return Array.from(new Set(entities.map((e) => e.entity_type))).sort();
  }, [entities]);

  const filteredNodes = useMemo(() => {
    return graphNodes.filter((n) => {
      if (typeFilter && n.entity_type !== typeFilter) return false;
      if (searchQuery && !n.label.toLowerCase().includes(searchQuery.toLowerCase())) return false;
      return true;
    });
  }, [graphNodes, typeFilter, searchQuery]);

  const layoutPositions = useMemo(() => {
    const pos = new Map<string, { x: number; y: number }>();
    const count = filteredNodes.length || 1;
    const radius = Math.min(240, Math.max(120, count * 11));
    filteredNodes.forEach((node, idx) => {
      const angle = (2 * Math.PI * idx) / count - Math.PI / 2;
      pos.set(node.id, {
        x: 340 + radius * Math.cos(angle),
        y: 230 + radius * Math.sin(angle),
      });
    });
    return pos;
  }, [filteredNodes]);

  const handleExploreNeighbors = async (entityId: string) => {
    setActionMessage(null);
    try {
      const sub = await traverseKnowledgeGraph(entityId, depth, 60);
      setGraphNodes(sub.nodes);
      setGraphEdges(sub.edges);
      setActionMessage(`Loaded ${sub.nodes.length} nodes at depth ${depth}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Traversal failed.');
    }
  };

  const handleBuildDoc = async (docId: string, rebuild = false) => {
    setActionMessage(null);
    setError(null);
    try {
      const job = await buildDocumentKnowledgeGraph(docId, rebuild);
      setActionMessage(
        `${rebuild ? 'Rebuilt' : 'Built'} graph (${job.entity_count} entities, ${job.relationship_count} relationships).`,
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Graph construction failed.');
    }
  };

  const handleRetryJob = async (jobId: string) => {
    setActionMessage(null);
    try {
      await retryKGJob(jobId);
      setActionMessage('Retried graph construction job.');
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Retry failed.');
    }
  };

  const handleReconcile = async () => {
    setActionMessage(null);
    try {
      const res = await reconcileNeo4jGraph();
      setActionMessage(
        res.synced
          ? `Reconciled ${res.entities_synced} entities and ${res.relationships_synced} relationships to Neo4j.`
          : res.reason || 'Neo4j sync unavailable.',
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Reconciliation failed.');
    }
  };

  const handleMerge = async () => {
    if (!mergeSourceId || !mergeTargetId) return;
    setActionMessage(null);
    try {
      await mergeKGEntities(mergeSourceId, mergeTargetId);
      setMergeSourceId('');
      setMergeTargetId('');
      setActionMessage('Entities merged and audit record saved.');
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Entity merge failed.');
    }
  };

  const entityChartData = useMemo(
    () =>
      Object.entries(overview?.entities_by_type ?? {}).map(([name, count]) => ({
        name,
        count,
      })),
    [overview],
  );

  const relChartData = useMemo(
    () =>
      Object.entries(overview?.relationships_by_type ?? {}).map(([name, count]) => ({
        name,
        count,
      })),
    [overview],
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-obsidian-900 p-1">
          {([
            ['overview', 'Overview', Layers],
            ['explorer', 'Graph Explorer', Network],
            ['processing', 'Processing & Resolution', GitMerge],
          ] as const).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-medium transition ${
                tab === id
                  ? 'bg-gradient-to-r from-blue-600/30 to-cyan-500/20 text-cyan-200 border border-cyan-500/30'
                  : 'text-slate-400 hover:text-white'
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <Button variant="secondary" onClick={handleReconcile}>
            <RefreshCw className="h-3.5 w-3.5" />
            Reconcile Neo4j
          </Button>
          <Button variant="primary" onClick={loadAll}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
        </div>
      </div>

      {error ? (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      ) : null}
      {actionMessage ? (
        <div className="rounded-xl border border-cyan-500/30 bg-cyan-950/25 px-4 py-3 text-sm text-cyan-200">
          {actionMessage}
        </div>
      ) : null}

      {tab === 'overview' ? (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            <Card>
              <p className="text-xs uppercase tracking-wider text-slate-400">Entities</p>
              <p className="mt-2 text-2xl font-semibold text-white">
                {overview?.total_entities ?? 0}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Isolated: {overview?.isolated_entities ?? 0}
              </p>
            </Card>
            <Card>
              <p className="text-xs uppercase tracking-wider text-slate-400">Relationships</p>
              <p className="mt-2 text-2xl font-semibold text-cyan-300">
                {overview?.total_relationships ?? 0}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Components: {overview?.connected_components ?? 0}
              </p>
            </Card>
            <Card>
              <p className="text-xs uppercase tracking-wider text-slate-400">Build Jobs</p>
              <p className="mt-2 text-2xl font-semibold text-violet-300">
                {overview?.total_jobs ?? 0}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Completed: {overview?.jobs_by_status?.completed ?? 0}
              </p>
            </Card>
            <Card>
              <p className="text-xs uppercase tracking-wider text-slate-400">Coverage</p>
              <p className="mt-2 text-2xl font-semibold text-emerald-300">
                {overview?.coverage_percent ?? 0}%
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {overview?.covered_documents ?? 0} / {overview?.total_documents ?? 0} docs
              </p>
            </Card>
            <Card>
              <p className="text-xs uppercase tracking-wider text-slate-400">Neo4j Sync</p>
              <div className="mt-2">
                <Badge tone={overview?.neo4j_reachable ? 'emerald' : 'amber'}>
                  {overview?.neo4j_reachable ? 'Connected' : 'Deferred / Offline'}
                </Badge>
              </div>
              <p className="mt-2 text-xs text-slate-500">PostgreSQL authoritative</p>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <h3 className="text-sm font-semibold text-slate-200">Entity Distribution</h3>
              <div className="mt-4 space-y-3">
                {entityChartData.length === 0 ? (
                  <p className="py-12 text-center text-xs text-slate-500">
                    No entities extracted yet. Build a graph from a processed document.
                  </p>
                ) : (
                  entityChartData.map((item) => {
                    const maxVal = Math.max(...entityChartData.map((d) => d.count), 1);
                    const pct = Math.max(4, Math.round((item.count / maxVal) * 100));
                    return (
                      <div key={item.name} className="space-y-1">
                        <div className="flex items-center justify-between text-xs">
                          <span className="text-slate-300">{item.name}</span>
                          <span className="font-mono text-cyan-300">{item.count}</span>
                        </div>
                        <div className="h-2 w-full overflow-hidden rounded-full bg-obsidian-950">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-blue-500 to-cyan-400 transition-all"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </Card>

            <Card>
              <h3 className="text-sm font-semibold text-slate-200">Relationship Distribution</h3>
              <div className="mt-4 space-y-3">
                {relChartData.length === 0 ? (
                  <p className="py-12 text-center text-xs text-slate-500">
                    No relationships extracted yet.
                  </p>
                ) : (
                  relChartData.map((item) => {
                    const maxVal = Math.max(...relChartData.map((d) => d.count), 1);
                    const pct = Math.max(4, Math.round((item.count / maxVal) * 100));
                    return (
                      <div key={item.name} className="space-y-1">
                        <div className="flex items-center justify-between text-xs">
                          <span className="text-slate-300">{item.name}</span>
                          <span className="font-mono text-violet-300">{item.count}</span>
                        </div>
                        <div className="h-2 w-full overflow-hidden rounded-full bg-obsidian-950">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-violet-500 to-fuchsia-400 transition-all"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            </Card>
          </div>
        </div>
      ) : null}

      {tab === 'explorer' ? (
        <div className="grid gap-6 xl:grid-cols-3">
          <div className="space-y-4 xl:col-span-2">
            <Card>
              <div className="flex flex-wrap items-center gap-3 pb-4">
                <div className="relative flex-1 min-w-[180px]">
                  <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
                  <input
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Filter entities..."
                    className="w-full rounded-lg border border-slate-700 bg-obsidian-950 py-2 pl-9 pr-3 text-xs text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
                  />
                </div>
                <select
                  value={typeFilter}
                  onChange={(e) => setTypeFilter(e.target.value)}
                  className="rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-xs text-slate-100"
                >
                  <option value="">All Types</option>
                  {entityTypes.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
                <select
                  value={depth}
                  onChange={(e) => setDepth(Number(e.target.value))}
                  className="rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-xs text-slate-100"
                >
                  {[1, 2, 3, 4].map((d) => (
                    <option key={d} value={d}>
                      Depth {d}
                    </option>
                  ))}
                </select>
                <div className="flex items-center gap-1">
                  <Button
                    variant="secondary"
                    onClick={() => setZoom((z) => Math.max(0.5, Number((z - 0.15).toFixed(2))))}
                  >
                    <ZoomOut className="h-3.5 w-3.5" />
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={() => setZoom((z) => Math.min(2.2, Number((z + 0.15).toFixed(2))))}
                  >
                    <ZoomIn className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>

              <div
                className="relative h-[460px] w-full overflow-hidden rounded-xl border border-slate-800 bg-obsidian-950 cursor-grab active:cursor-grabbing"
                onMouseDown={(e) => setDragging({ x: e.clientX - pan.x, y: e.clientY - pan.y })}
                onMouseMove={(e) => {
                  if (dragging) {
                    setPan({ x: e.clientX - dragging.x, y: e.clientY - dragging.y });
                  }
                }}
                onMouseUp={() => setDragging(null)}
                onMouseLeave={() => setDragging(null)}
              >
                <svg viewBox="0 0 680 460" className="h-full w-full">
                  <g transform={`translate(${pan.x}, ${pan.y}) scale(${zoom})`}>
                    {graphEdges.map((edge) => {
                      const a = layoutPositions.get(edge.source);
                      const b = layoutPositions.get(edge.target);
                      if (!a || !b) return null;
                      const mx = (a.x + b.x) / 2;
                      const my = (a.y + b.y) / 2;
                      return (
                        <g
                          key={edge.id}
                          className="cursor-pointer"
                          onClick={(e) => {
                            e.stopPropagation();
                            const found = relationships.find((r) => r.id === edge.id) ?? null;
                            setSelectedRel(found);
                          }}
                        >
                          <line
                            x1={a.x}
                            y1={a.y}
                            x2={b.x}
                            y2={b.y}
                            stroke={selectedRel?.id === edge.id ? '#38bdf8' : '#334155'}
                            strokeWidth={selectedRel?.id === edge.id ? 2.5 : 1.4}
                          />
                          <text
                            x={mx}
                            y={my - 4}
                            textAnchor="middle"
                            fontSize="8"
                            fill="#94a3b8"
                          >
                            {edge.relation_type}
                          </text>
                        </g>
                      );
                    })}

                    {filteredNodes.map((node) => {
                      const p = layoutPositions.get(node.id);
                      if (!p) return null;
                      const isSelected = selectedEntity?.id === node.id;
                      const color = nodeColor(node.entity_type);
                      return (
                        <g
                          key={node.id}
                          className="cursor-pointer"
                          onClick={(e) => {
                            e.stopPropagation();
                            const full = entities.find((en) => en.id === node.id) ?? null;
                            setSelectedEntity(full);
                            setSelectedRel(null);
                          }}
                        >
                          <circle
                            cx={p.x}
                            cy={p.y}
                            r={isSelected ? 19 : 14 + Math.min(6, node.degree)}
                            fill={color}
                            fillOpacity={0.22}
                            stroke={color}
                            strokeWidth={isSelected ? 2.8 : 1.6}
                          />
                          <text
                            x={p.x}
                            y={p.y + 26}
                            textAnchor="middle"
                            fontSize="10"
                            fill="#e2e8f0"
                          >
                            {node.label.slice(0, 18)}
                          </text>
                        </g>
                      );
                    })}
                  </g>
                </svg>
                {filteredNodes.length === 0 ? (
                  <p className="pointer-events-none absolute inset-0 flex items-center justify-center text-xs text-slate-500">
                    No matching nodes. Try building a document graph first.
                  </p>
                ) : null}
              </div>
            </Card>
          </div>

          <div className="space-y-4">
            <Card>
              <h3 className="text-sm font-semibold text-white">Entity Inspector</h3>
              {selectedEntity ? (
                <div className="mt-3 space-y-2.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="text-base font-semibold text-cyan-200">
                      {selectedEntity.canonical_name}
                    </span>
                    <Badge tone="cyan">{selectedEntity.entity_type}</Badge>
                  </div>
                  {selectedEntity.description ? (
                    <p className="text-slate-400">{selectedEntity.description}</p>
                  ) : null}
                  <div className="grid grid-cols-2 gap-2 rounded-lg bg-obsidian-950 p-2.5">
                    <div>
                      <span className="text-slate-500">Mentions:</span>{' '}
                      <span className="text-slate-200">{selectedEntity.mention_count}</span>
                    </div>
                    <div>
                      <span className="text-slate-500">Degree:</span>{' '}
                      <span className="text-slate-200">{selectedEntity.degree}</span>
                    </div>
                  </div>
                  <div>
                    <p className="text-slate-500">Aliases</p>
                    <p className="mt-0.5 text-slate-300">
                      {selectedEntity.aliases_json.join(', ') || '—'}
                    </p>
                  </div>
                  <div>
                    <p className="text-slate-500">Source Documents</p>
                    <p className="mt-0.5 font-mono text-[11px] text-slate-300">
                      {selectedEntity.source_doc_ids_json.length} doc(s)
                    </p>
                  </div>
                  <Button
                    variant="secondary"
                    onClick={() => handleExploreNeighbors(selectedEntity.id)}
                  >
                    Expand Neighbors (Depth {depth})
                  </Button>
                </div>
              ) : (
                <p className="mt-3 text-xs text-slate-500">
                  Select a node in the graph canvas to inspect properties and provenance.
                </p>
              )}
            </Card>

            <Card>
              <h3 className="text-sm font-semibold text-white">Relationship Inspector</h3>
              {selectedRel ? (
                <div className="mt-3 space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <Badge tone="violet">{selectedRel.relation_type}</Badge>
                    <span className="text-slate-400">
                      Confidence: {selectedRel.confidence}%
                    </span>
                  </div>
                  <p className="text-slate-400">
                    Evidence count: <span className="text-slate-200">{selectedRel.evidence_count}</span>
                  </p>
                  <div className="max-h-40 space-y-2 overflow-y-auto">
                    {selectedRel.evidence_json.map((ev, i) => (
                      <div
                        key={i}
                        className="rounded-lg border border-slate-800 bg-obsidian-950 p-2 text-[11px] text-slate-300"
                      >
                        {String(ev.snippet ?? 'Source reference recorded')}
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <p className="mt-3 text-xs text-slate-500">
                  Click an edge in the graph to inspect supporting evidence.
                </p>
              )}
            </Card>
          </div>
        </div>
      ) : null}

      {tab === 'processing' ? (
        <div className="space-y-6">
          <Card>
            <h3 className="text-sm font-semibold text-white">Build / Rebuild Document Graphs</h3>
            <div className="mt-4 divide-y divide-slate-800">
              {documents.length === 0 ? (
                <p className="py-4 text-xs text-slate-500">
                  No documents found. Upload and process documents in Data Ingestion first.
                </p>
              ) : (
                documents.slice(0, 20).map((doc) => (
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
                      <Button variant="secondary" onClick={() => handleBuildDoc(doc.id, false)}>
                        Build Graph
                      </Button>
                      <Button variant="ghost" onClick={() => handleBuildDoc(doc.id, true)}>
                        Rebuild
                      </Button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <h3 className="text-sm font-semibold text-white">Controlled Entity Merge</h3>
              <div className="mt-3 space-y-3 text-xs">
                <select
                  value={mergeSourceId}
                  onChange={(e) => setMergeSourceId(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-slate-100"
                >
                  <option value="">Select source entity (will be merged)...</option>
                  {entities.map((e) => (
                    <option key={e.id} value={e.id}>
                      {e.canonical_name} ({e.entity_type})
                    </option>
                  ))}
                </select>
                <select
                  value={mergeTargetId}
                  onChange={(e) => setMergeTargetId(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-slate-100"
                >
                  <option value="">Select target canonical entity...</option>
                  {entities.map((e) => (
                    <option key={e.id} value={e.id}>
                      {e.canonical_name} ({e.entity_type})
                    </option>
                  ))}
                </select>
                <Button variant="primary" onClick={handleMerge}>
                  <GitMerge className="h-3.5 w-3.5" />
                  Merge Entities
                </Button>
              </div>

              {ambiguous.length > 0 ? (
                <div className="mt-5 border-t border-slate-800 pt-4">
                  <div className="flex items-center gap-2 text-xs font-medium text-amber-300">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    Ambiguous Candidates ({ambiguous.length})
                  </div>
                  <div className="mt-2 space-y-2 text-[11px] text-slate-300">
                    {ambiguous.slice(0, 6).map((c, idx) => (
                      <div key={idx} className="rounded-lg bg-obsidian-950 p-2">
                        {c.incoming_name} ↔ {c.existing_name} (sim {c.similarity})
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </Card>

            <Card>
              <h3 className="text-sm font-semibold text-white">Graph Build Jobs</h3>
              <div className="mt-3 max-h-80 divide-y divide-slate-800 overflow-y-auto text-xs">
                {jobs.length === 0 ? (
                  <p className="py-4 text-slate-500">No graph construction jobs yet.</p>
                ) : (
                  jobs.map((job) => (
                    <div key={job.id} className="flex items-center justify-between gap-2 py-2.5">
                      <div>
                        <p className="font-mono text-[11px] text-slate-200">{job.document_id}</p>
                        <p className="text-slate-500">
                          {job.entity_count} entities • {job.relationship_count} rels • Neo4j:{' '}
                          {job.neo4j_synced ? 'synced' : 'pending'}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <Badge
                          tone={
                            job.status === 'completed'
                              ? 'emerald'
                              : job.status === 'failed'
                                ? 'rose'
                                : 'amber'
                          }
                        >
                          {job.status}
                        </Badge>
                        {job.status === 'failed' || job.status === 'completed_unsynced' ? (
                          <Button variant="ghost" onClick={() => handleRetryJob(job.id)}>
                            Retry
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </Card>
          </div>
        </div>
      ) : null}
    </div>
  );
}
