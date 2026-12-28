import {
  AlertTriangle,
  Layers,
  Play,
  RefreshCw,
  RotateCcw,
  SplitSquareVertical,
  X,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Card } from '../ui/Card';
import {
  fetchDocumentChunks,
  fetchDocumentStructure,
  fetchProcessingStatus,
  processDocument,
  reprocessDocument,
} from '../../lib/api';
import type {
  DocumentChunkItem,
  DocumentItem,
  DocumentSectionItem,
  ProcessingMetadataStatsResponse,
} from '../../types/api';

interface DocumentInspectorProps {
  document: DocumentItem;
  onClose: () => void;
  onProcessed: () => void;
}

function runTone(status: string): 'emerald' | 'amber' | 'rose' | 'blue' | 'slate' {
  switch (status) {
    case 'completed':
      return 'emerald';
    case 'completed_with_warnings':
      return 'amber';
    case 'failed':
      return 'rose';
    case 'processing':
      return 'blue';
    default:
      return 'slate';
  }
}

export function DocumentInspector({
  document: doc,
  onClose,
  onProcessed,
}: DocumentInspectorProps) {
  const [statusData, setStatusData] = useState<ProcessingMetadataStatsResponse | null>(null);
  const [sections, setSections] = useState<DocumentSectionItem[]>([]);
  const [chunks, setChunks] = useState<DocumentChunkItem[]>([]);
  const [activeTab, setActiveTab] = useState<'structure' | 'chunks'>('structure');
  const [sectionFilter, setSectionFilter] = useState<string>('all');
  const [loading, setLoading] = useState(true);
  const [processing, setProcessing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDetails = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const status = await fetchProcessingStatus(doc.id);
      setStatusData(status);
      if (status.latest_run && status.latest_run.status !== 'failed') {
        const [structRes, chunksRes] = await Promise.all([
          fetchDocumentStructure(doc.id),
          fetchDocumentChunks(doc.id),
        ]);
        setSections(structRes.sections);
        setChunks(chunksRes.items);
      } else {
        setSections([]);
        setChunks([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load document intelligence.');
    } finally {
      setLoading(false);
    }
  }, [doc.id]);

  useEffect(() => {
    void loadDetails();
  }, [loadDetails]);

  const handleRun = async (isReprocess: boolean) => {
    setProcessing(true);
    setError(null);
    try {
      if (isReprocess) {
        await reprocessDocument(doc.id);
      } else {
        await processDocument(doc.id);
      }
      await loadDetails();
      onProcessed();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Processing request failed.');
    } finally {
      setProcessing(false);
    }
  };

  const latest = statusData?.latest_run ?? null;
  const filteredSections = useMemo(() => {
    if (sectionFilter === 'all') return sections;
    return sections.filter((s) => s.section_type === sectionFilter);
  }, [sectionFilter, sections]);

  const sectionTypes = useMemo(() => {
    const types = new Set(sections.map((s) => s.section_type));
    return ['all', ...Array.from(types)];
  }, [sections]);

  return (
    <Card className="border-cyan-500/30 bg-obsidian-900/95">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-semibold text-white">{doc.filename}</h3>
            <Badge tone="blue">{(doc.file_format ?? 'unknown').toUpperCase()}</Badge>
            {latest ? (
              <Badge tone={runTone(latest.status)}>{latest.status}</Badge>
            ) : (
              <Badge tone="slate">not processed</Badge>
            )}
            {latest?.ocr_required ? <Badge tone="amber">OCR required (Phase 10)</Badge> : null}
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Document ID: <span className="font-mono">{doc.id}</span>
            {statusData ? ` · Runs: ${statusData.total_runs}` : ''}
          </p>
        </div>

        <div className="flex items-center gap-2">
          {latest ? (
            <Button
              variant="secondary"
              disabled={processing}
              onClick={() => void handleRun(true)}
            >
              <RotateCcw className={`h-4 w-4 ${processing ? 'animate-spin' : ''}`} />
              {processing ? 'Reprocessing...' : 'Reprocess'}
            </Button>
          ) : (
            <Button
              variant="primary"
              disabled={processing}
              onClick={() => void handleRun(false)}
            >
              <Play className="h-4 w-4" />
              {processing ? 'Processing...' : 'Process Document'}
            </Button>
          )}
          <Button variant="ghost" onClick={() => void loadDetails()} disabled={loading}>
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          </Button>
          <Button variant="ghost" onClick={onClose} aria-label="Close inspector">
            <X className="h-4 w-4" />
          </Button>
        </div>
      </div>

      {error ? (
        <div className="mt-4 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200">
          {error}
        </div>
      ) : null}

      {latest?.error_message ? (
        <div className="mt-4 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200">
          <span className="font-semibold">{latest.error_code ?? 'ERROR'}:</span>{' '}
          {latest.error_message}
        </div>
      ) : null}

      {latest && latest.warnings_json.length > 0 ? (
        <div className="mt-4 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
          <div className="mb-1 flex items-center gap-1.5 font-medium">
            <AlertTriangle className="h-3.5 w-3.5" />
            Extraction Warnings ({latest.warnings_json.length})
          </div>
          <ul className="space-y-0.5 text-amber-100/90">
            {latest.warnings_json.map((w, idx) => (
              <li key={idx}>• {w}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {latest ? (
        <>
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
            <div className="rounded-lg border border-slate-800 bg-obsidian-850 p-2.5">
              <p className="text-[10px] uppercase tracking-wider text-slate-500">Words</p>
              <p className="mt-0.5 text-sm font-semibold text-white">{latest.word_count}</p>
            </div>
            <div className="rounded-lg border border-slate-800 bg-obsidian-850 p-2.5">
              <p className="text-[10px] uppercase tracking-wider text-slate-500">Sections</p>
              <p className="mt-0.5 text-sm font-semibold text-white">{latest.section_count}</p>
            </div>
            <div className="rounded-lg border border-slate-800 bg-obsidian-850 p-2.5">
              <p className="text-[10px] uppercase tracking-wider text-slate-500">Chunks</p>
              <p className="mt-0.5 text-sm font-semibold text-cyan-300">{latest.chunk_count}</p>
            </div>
            <div className="rounded-lg border border-slate-800 bg-obsidian-850 p-2.5">
              <p className="text-[10px] uppercase tracking-wider text-slate-500">Pages / Sheets</p>
              <p className="mt-0.5 text-sm font-semibold text-white">
                {latest.page_count} / {latest.sheet_count}
              </p>
            </div>
            <div className="rounded-lg border border-slate-800 bg-obsidian-850 p-2.5">
              <p className="text-[10px] uppercase tracking-wider text-slate-500">Tables</p>
              <p className="mt-0.5 text-sm font-semibold text-white">{latest.table_count}</p>
            </div>
            <div className="rounded-lg border border-slate-800 bg-obsidian-850 p-2.5">
              <p className="text-[10px] uppercase tracking-wider text-slate-500">Duration</p>
              <p className="mt-0.5 text-sm font-semibold text-white">
                {latest.processing_duration_ms ?? 0} ms
              </p>
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
            <div className="flex items-center gap-2">
              <Button
                variant={activeTab === 'structure' ? 'secondary' : 'ghost'}
                onClick={() => setActiveTab('structure')}
                className="px-3 py-1.5 text-xs"
              >
                <Layers className="h-3.5 w-3.5" />
                Structure ({sections.length})
              </Button>
              <Button
                variant={activeTab === 'chunks' ? 'secondary' : 'ghost'}
                onClick={() => setActiveTab('chunks')}
                className="px-3 py-1.5 text-xs"
              >
                <SplitSquareVertical className="h-3.5 w-3.5" />
                Chunks ({chunks.length})
              </Button>
            </div>

            {activeTab === 'structure' && sectionTypes.length > 2 ? (
              <select
                value={sectionFilter}
                onChange={(e) => setSectionFilter(e.target.value)}
                className="rounded-lg border border-slate-700 bg-obsidian-900 px-2.5 py-1 text-xs text-slate-200 focus:outline-none"
              >
                {sectionTypes.map((t) => (
                  <option key={t} value={t}>
                    {t === 'all' ? 'All types' : t}
                  </option>
                ))}
              </select>
            ) : null}
          </div>

          {activeTab === 'structure' ? (
            <div className="mt-3 max-h-96 space-y-2.5 overflow-y-auto pr-1">
              {filteredSections.length === 0 ? (
                <p className="py-4 text-center text-xs text-slate-500">
                  No extracted sections available.
                </p>
              ) : (
                filteredSections.map((sec) => {
                  const tableData =
                    sec.structured_json &&
                    Array.isArray(sec.structured_json.headers) &&
                    Array.isArray(sec.structured_json.rows)
                      ? (sec.structured_json as { headers: string[]; rows: string[][] })
                      : null;

                  return (
                    <div
                      key={sec.id}
                      className="rounded-lg border border-slate-800 bg-obsidian-850/70 p-3 text-xs"
                    >
                      <div className="mb-1.5 flex flex-wrap items-center gap-2">
                        <Badge tone="blue">{sec.section_type}</Badge>
                        {sec.heading ? (
                          <span className="font-medium text-slate-200">{sec.heading}</span>
                        ) : null}
                        {sec.page_number ? (
                          <span className="text-slate-500">Page {sec.page_number}</span>
                        ) : null}
                        {sec.sheet_name ? (
                          <span className="text-slate-500">Sheet: {sec.sheet_name}</span>
                        ) : null}
                        {sec.row_start ? (
                          <span className="text-slate-500">
                            Rows {sec.row_start}–{sec.row_end ?? sec.row_start}
                          </span>
                        ) : null}
                      </div>

                      {tableData ? (
                        <div className="mt-2 overflow-x-auto">
                          <table className="w-full border-collapse text-left text-[11px]">
                            <thead>
                              <tr className="border-b border-slate-700 text-slate-300">
                                {tableData.headers.map((h, i) => (
                                  <th key={i} className="px-2 py-1 font-medium">
                                    {h}
                                  </th>
                                ))}
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-800 text-slate-400">
                              {tableData.rows.slice(0, 10).map((row, ri) => (
                                <tr key={ri}>
                                  {row.map((cell, ci) => (
                                    <td key={ci} className="px-2 py-1">
                                      {cell}
                                    </td>
                                  ))}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                          {tableData.rows.length > 10 ? (
                            <p className="mt-1 text-[11px] text-slate-500">
                              Showing first 10 of {tableData.rows.length} rows.
                            </p>
                          ) : null}
                        </div>
                      ) : (
                        <pre className="whitespace-pre-wrap font-sans leading-relaxed text-slate-300">
                          {sec.content_text}
                        </pre>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          ) : (
            <div className="mt-3 max-h-96 space-y-2.5 overflow-y-auto pr-1">
              {chunks.length === 0 ? (
                <p className="py-4 text-center text-xs text-slate-500">
                  No chunks generated yet.
                </p>
              ) : (
                chunks.map((chk) => (
                  <div
                    key={chk.id}
                    className="rounded-lg border border-slate-800 bg-obsidian-850/70 p-3 text-xs"
                  >
                    <div className="mb-1.5 flex flex-wrap items-center gap-2">
                      <Badge tone="cyan">#{chk.chunk_index}</Badge>
                      <Badge tone="slate">{chk.chunk_type}</Badge>
                      <span className="font-mono text-[10px] text-slate-500">{chk.id}</span>
                      {chk.page_number ? (
                        <span className="text-slate-500">p.{chk.page_number}</span>
                      ) : null}
                      {chk.sheet_name ? (
                        <span className="text-slate-500">{chk.sheet_name}</span>
                      ) : null}
                      {chk.row_start ? (
                        <span className="text-slate-500">
                          rows {chk.row_start}-{chk.row_end ?? chk.row_start}
                        </span>
                      ) : null}
                      <span className="ml-auto text-slate-500">
                        {chk.word_count} words · {chk.char_count} chars
                      </span>
                    </div>
                    <pre className="whitespace-pre-wrap font-sans leading-relaxed text-slate-300">
                      {chk.content_text}
                    </pre>
                  </div>
                ))
              )}
            </div>
          )}
        </>
      ) : (
        <div className="py-6 text-center text-sm text-slate-400">
          {loading
            ? 'Loading processing status...'
            : 'This document has not been processed yet. Click "Process Document" to extract structure, metadata, and semantic chunks.'}
        </div>
      )}
    </Card>
  );
}
