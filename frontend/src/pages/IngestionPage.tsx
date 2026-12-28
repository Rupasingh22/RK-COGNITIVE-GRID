import {
  AlertCircle,
  CheckCircle2,
  Database,
  Eye,
  FileText,
  Plus,
  RefreshCw,
  RotateCcw,
  UploadCloud,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { DocumentInspector } from '../components/ingestion/DocumentInspector';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import {
  createDataSource,
  fetchDataSources,
  fetchDocuments,
  fetchIngestionJobs,
  fetchIngestionStats,
  retryIngestionJob,
  uploadDocumentsBatch,
} from '../lib/api';
import type {
  BatchIngestionUploadResponse,
  DataSourceItem,
  DataSourceType,
  DocumentItem,
  IngestionJobItem,
  IngestionStatsResponse,
} from '../types/api';

const SUPPORTED_EXTENSIONS = ['.pdf', '.docx', '.txt', '.csv', '.xlsx', '.xls', '.json'];

function formatBytes(bytes: number): string {
  if (bytes === 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const idx = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / Math.pow(1024, idx)).toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}

function statusTone(status: string): 'emerald' | 'amber' | 'rose' | 'blue' | 'slate' {
  switch (status.toLowerCase()) {
    case 'completed':
    case 'ingested':
    case 'processed':
    case 'active':
      return 'emerald';
    case 'processing':
    case 'pending':
      return 'blue';
    case 'duplicate':
    case 'processed_with_warnings':
      return 'amber';
    case 'failed':
    case 'processing_failed':
      return 'rose';
    default:
      return 'slate';
  }
}

export function IngestionPage() {
  const [stats, setStats] = useState<IngestionStatsResponse | null>(null);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [jobs, setJobs] = useState<IngestionJobItem[]>([]);
  const [sources, setSources] = useState<DataSourceItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [selectedSourceId, setSelectedSourceId] = useState('');
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [validationErrors, setValidationErrors] = useState<string[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [lastBatchResult, setLastBatchResult] = useState<BatchIngestionUploadResponse | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [retryingJobId, setRetryingJobId] = useState<string | null>(null);
  const [inspectedDoc, setInspectedDoc] = useState<DocumentItem | null>(null);

  const [newSourceName, setNewSourceName] = useState('');
  const [newSourceType, setNewSourceType] = useState<DataSourceType>('file_upload');
  const [creatingSource, setCreatingSource] = useState(false);
  const [showSourceForm, setShowSourceForm] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const maxUploadBytes = stats?.max_upload_size_bytes ?? 25 * 1024 * 1024;
  const maxBatchFiles = stats?.max_batch_upload_files ?? 10;

  const loadAll = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const [statsRes, docsRes, jobsRes, sourcesRes] = await Promise.all([
        fetchIngestionStats(),
        fetchDocuments(),
        fetchIngestionJobs(),
        fetchDataSources(),
      ]);
      setStats(statsRes);
      setDocuments(docsRes.items);
      setJobs(jobsRes.items);
      setSources(sourcesRes.items);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : 'Failed to load ingestion data.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const validateSelectedFiles = useCallback(
    (incoming: File[]) => {
      const errors: string[] = [];
      const accepted: File[] = [];
      for (const file of incoming) {
        const lower = file.name.toLowerCase();
        const ext = lower.includes('.') ? `.${lower.split('.').pop()}` : '';
        if (!SUPPORTED_EXTENSIONS.includes(ext)) {
          errors.push(`${file.name}: unsupported format (${ext || 'none'})`);
          continue;
        }
        if (file.size === 0) {
          errors.push(`${file.name}: file is empty`);
          continue;
        }
        if (file.size > maxUploadBytes) {
          errors.push(`${file.name}: exceeds ${formatBytes(maxUploadBytes)} limit`);
          continue;
        }
        accepted.push(file);
      }
      if (accepted.length > maxBatchFiles) {
        errors.push(`Maximum ${maxBatchFiles} files per batch upload.`);
        setSelectedFiles(accepted.slice(0, maxBatchFiles));
      } else {
        setSelectedFiles(accepted);
      }
      setValidationErrors(errors);
    },
    [maxBatchFiles, maxUploadBytes],
  );

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files) return;
    validateSelectedFiles(Array.from(e.target.files));
    setUploadError(null);
    setLastBatchResult(null);
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    if (!e.dataTransfer.files?.length) return;
    validateSelectedFiles(Array.from(e.dataTransfer.files));
    setUploadError(null);
    setLastBatchResult(null);
  };

  const handleUpload = async () => {
    if (selectedFiles.length === 0) return;
    setUploading(true);
    setUploadProgress(0);
    setUploadError(null);
    setLastBatchResult(null);
    try {
      const result = await uploadDocumentsBatch(selectedFiles, {
        sourceId: selectedSourceId || undefined,
        onProgress: setUploadProgress,
      });
      setLastBatchResult(result);
      setSelectedFiles([]);
      setValidationErrors([]);
      if (fileInputRef.current) fileInputRef.current.value = '';
      await loadAll();
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setUploading(false);
    }
  };

  const handleCreateSource = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newSourceName.trim()) return;
    setCreatingSource(true);
    setUploadError(null);
    try {
      const created = await createDataSource({
        name: newSourceName.trim(),
        source_type: newSourceType,
      });
      setNewSourceName('');
      setShowSourceForm(false);
      setSelectedSourceId(created.id);
      await loadAll();
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Failed to register data source.');
    } finally {
      setCreatingSource(false);
    }
  };

  const handleRetry = async (jobId: string) => {
    setRetryingJobId(jobId);
    setUploadError(null);
    try {
      await retryIngestionJob(jobId);
      await loadAll();
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Retry failed.');
    } finally {
      setRetryingJobId(null);
    }
  };

  const sourceMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const s of sources) map[s.id] = s.name;
    return map;
  }, [sources]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-lg font-semibold text-slate-100">
              Enterprise Data Ingestion Engine
            </h2>
            <Badge tone="cyan">Phase 4 Active</Badge>
          </div>
          <p className="mt-1 text-sm text-slate-400">
            Upload, validate, deduplicate, and track enterprise documents ({SUPPORTED_EXTENSIONS.join(', ')}).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="secondary" onClick={() => setShowSourceForm((v) => !v)}>
            <Plus className="h-4 w-4" />
            Register Source
          </Button>
          <Button variant="secondary" onClick={() => void loadAll()} disabled={loading}>
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
        </div>
      </div>

      {loadError ? (
        <Card className="border-rose-500/30 bg-rose-500/5">
          <div className="flex items-center gap-2 text-sm text-rose-300">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{loadError}</span>
          </div>
        </Card>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <p className="text-xs font-medium uppercase tracking-wider text-slate-400">Documents</p>
          <p className="mt-2 text-2xl font-semibold text-white">{stats?.total_documents ?? 0}</p>
          <p className="mt-1 text-xs text-slate-500">
            Total size: {formatBytes(stats?.total_size_bytes ?? 0)}
          </p>
        </Card>
        <Card>
          <p className="text-xs font-medium uppercase tracking-wider text-slate-400">Completed Jobs</p>
          <p className="mt-2 text-2xl font-semibold text-emerald-300">
            {stats?.jobs_by_status?.completed ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Duplicates skipped: {stats?.duplicate_jobs ?? 0}
          </p>
        </Card>
        <Card>
          <p className="text-xs font-medium uppercase tracking-wider text-slate-400">Failed Jobs</p>
          <p className="mt-2 text-2xl font-semibold text-rose-300">
            {stats?.jobs_by_status?.failed ?? 0}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Pending/processing: {(stats?.jobs_by_status?.pending ?? 0) + (stats?.jobs_by_status?.processing ?? 0)}
          </p>
        </Card>
        <Card>
          <p className="text-xs font-medium uppercase tracking-wider text-slate-400">Data Sources</p>
          <p className="mt-2 text-2xl font-semibold text-cyan-300">{stats?.total_sources ?? 0}</p>
          <p className="mt-1 text-xs text-slate-500">
            Limit: {formatBytes(maxUploadBytes)} / file
          </p>
        </Card>
      </div>

      {showSourceForm ? (
        <Card>
          <form onSubmit={handleCreateSource} className="flex flex-wrap items-end gap-3">
            <div className="min-w-[220px] flex-1">
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Source Name
              </label>
              <input
                type="text"
                required
                value={newSourceName}
                onChange={(e) => setNewSourceName(e.target.value)}
                placeholder="e.g. Finance Reports Repository"
                className="w-full rounded-lg border border-slate-700 bg-obsidian-900 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500/60 focus:outline-none"
              />
            </div>
            <div className="w-48">
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Source Type
              </label>
              <select
                value={newSourceType}
                onChange={(e) => setNewSourceType(e.target.value as DataSourceType)}
                className="w-full rounded-lg border border-slate-700 bg-obsidian-900 px-3 py-2 text-sm text-slate-100 focus:border-cyan-500/60 focus:outline-none"
              >
                <option value="file_upload">File Upload</option>
                <option value="api">API</option>
                <option value="repository">Repository</option>
                <option value="database">Database</option>
                <option value="object_storage">Object Storage</option>
              </select>
            </div>
            <Button type="submit" variant="primary" disabled={creatingSource}>
              {creatingSource ? 'Saving...' : 'Save Source'}
            </Button>
          </form>
        </Card>
      ) : null}

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 pb-4">
          <div className="flex items-center gap-2">
            <UploadCloud className="h-5 w-5 text-cyan-300" />
            <h3 className="text-sm font-semibold text-slate-100">Upload Documents</h3>
          </div>
          <div className="flex items-center gap-2">
            <Database className="h-4 w-4 text-slate-400" />
            <select
              aria-label="Originating data source"
              value={selectedSourceId}
              onChange={(e) => setSelectedSourceId(e.target.value)}
              className="rounded-lg border border-slate-700 bg-obsidian-900 px-2.5 py-1.5 text-xs text-slate-200 focus:border-cyan-500/60 focus:outline-none"
            >
              <option value="">Default upload source</option>
              {sources.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} ({s.source_type})
                </option>
              ))}
            </select>
          </div>
        </div>

        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={handleDrop}
          className="rounded-xl border border-dashed border-slate-700 bg-obsidian-900/60 p-6 text-center transition-colors hover:border-cyan-500/50"
        >
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept={SUPPORTED_EXTENSIONS.join(',')}
            onChange={handleFileChange}
            className="hidden"
          />
          <p className="text-sm text-slate-300">
            Drag &amp; drop up to {maxBatchFiles} files here, or{' '}
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="font-medium text-cyan-300 underline decoration-cyan-500/40 underline-offset-4 hover:text-cyan-200"
            >
              browse files
            </button>
          </p>
          <p className="mt-1.5 text-xs text-slate-500">
            Supported: {SUPPORTED_EXTENSIONS.join(' · ')} — Max {formatBytes(maxUploadBytes)} each
          </p>
        </div>

        {validationErrors.length > 0 ? (
          <div className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
            <ul className="space-y-1">
              {validationErrors.map((err, i) => (
                <li key={i}>• {err}</li>
              ))}
            </ul>
          </div>
        ) : null}

        {selectedFiles.length > 0 ? (
          <div className="mt-4 space-y-3">
            <div className="flex flex-wrap gap-2">
              {selectedFiles.map((file) => (
                <Badge key={`${file.name}-${file.size}`} tone="blue">
                  <FileText className="h-3 w-3" />
                  {file.name} ({formatBytes(file.size)})
                </Badge>
              ))}
            </div>
            {uploading ? (
              <div className="space-y-1">
                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                  <div
                    className="h-full bg-gradient-to-r from-blue-500 to-cyan-400 transition-all"
                    style={{ width: `${uploadProgress}%` }}
                  />
                </div>
                <p className="text-xs text-slate-400">Uploading... {uploadProgress}%</p>
              </div>
            ) : null}
            <Button variant="primary" onClick={() => void handleUpload()} disabled={uploading}>
              <UploadCloud className="h-4 w-4" />
              {uploading ? 'Ingesting...' : `Ingest ${selectedFiles.length} file${selectedFiles.length > 1 ? 's' : ''}`}
            </Button>
          </div>
        ) : null}

        {uploadError ? (
          <div className="mt-3 flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{uploadError}</span>
          </div>
        ) : null}

        {lastBatchResult ? (
          <div className="mt-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
            <div className="flex items-center gap-2 font-medium">
              <CheckCircle2 className="h-4 w-4" />
              <span>
                Processed {lastBatchResult.total_files}: {lastBatchResult.succeeded} ingested,{' '}
                {lastBatchResult.duplicates} duplicate, {lastBatchResult.failed} failed.
              </span>
            </div>
            <ul className="mt-2 space-y-1 text-slate-300">
              {lastBatchResult.results.map((r) => (
                <li key={r.job.id}>
                  • {r.job.original_filename ?? r.job.id}:{' '}
                  <span className={r.accepted ? (r.is_duplicate ? 'text-amber-300' : 'text-emerald-300') : 'text-rose-300'}>
                    {r.message}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </Card>

      <Card>
        <h3 className="mb-3 text-sm font-semibold text-slate-100">Ingested Documents</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="pb-2 pr-4 font-medium">Filename</th>
                <th className="pb-2 pr-4 font-medium">Format</th>
                <th className="pb-2 pr-4 font-medium">Size</th>
                <th className="pb-2 pr-4 font-medium">Source</th>
                <th className="pb-2 pr-4 font-medium">Checksum</th>
                <th className="pb-2 pr-4 font-medium">Status</th>
                <th className="pb-2 pr-4 font-medium">Uploaded</th>
                <th className="pb-2 font-medium">Intelligence</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 text-slate-300">
              {documents.length === 0 ? (
                <tr>
                  <td colSpan={8} className="py-6 text-center text-slate-500">
                    No documents ingested yet.
                  </td>
                </tr>
              ) : (
                documents.map((doc) => (
                  <tr key={doc.id}>
                    <td className="py-2.5 pr-4 font-medium text-slate-100">{doc.filename}</td>
                    <td className="py-2.5 pr-4 uppercase">{doc.file_format ?? '-'}</td>
                    <td className="py-2.5 pr-4">{formatBytes(doc.size_bytes)}</td>
                    <td className="py-2.5 pr-4">
                      {doc.source_id ? sourceMap[doc.source_id] ?? doc.source_id : 'Default'}
                    </td>
                    <td className="py-2.5 pr-4 font-mono text-slate-400">
                      {doc.checksum_sha256.slice(0, 12)}...
                    </td>
                    <td className="py-2.5 pr-4">
                      <Badge tone={statusTone(doc.status)}>{doc.status}</Badge>
                    </td>
                    <td className="py-2.5 pr-4 text-slate-400">
                      {new Date(doc.created_at).toLocaleString()}
                    </td>
                    <td className="py-2.5">
                      <Button
                        variant="ghost"
                        onClick={() => setInspectedDoc(doc)}
                        className="px-2 py-1 text-xs"
                      >
                        <Eye className="h-3.5 w-3.5" />
                        Inspect
                      </Button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Card>

      {inspectedDoc ? (
        <DocumentInspector
          document={inspectedDoc}
          onClose={() => setInspectedDoc(null)}
          onProcessed={() => void loadAll()}
        />
      ) : null}

      <Card>
        <h3 className="mb-3 text-sm font-semibold text-slate-100">Ingestion Jobs</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="pb-2 pr-4 font-medium">File</th>
                <th className="pb-2 pr-4 font-medium">Stage</th>
                <th className="pb-2 pr-4 font-medium">Status</th>
                <th className="pb-2 pr-4 font-medium">Attempts</th>
                <th className="pb-2 pr-4 font-medium">Details</th>
                <th className="pb-2 font-medium">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 text-slate-300">
              {jobs.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-6 text-center text-slate-500">
                    No ingestion jobs recorded yet.
                  </td>
                </tr>
              ) : (
                jobs.map((job) => (
                  <tr key={job.id}>
                    <td className="py-2.5 pr-4 font-medium text-slate-100">
                      {job.original_filename ?? job.id}
                    </td>
                    <td className="py-2.5 pr-4">{job.stage}</td>
                    <td className="py-2.5 pr-4">
                      <Badge tone={job.is_duplicate ? 'amber' : statusTone(job.status)}>
                        {job.is_duplicate ? 'duplicate' : job.status}
                      </Badge>
                    </td>
                    <td className="py-2.5 pr-4">
                      {job.attempt_count}/{job.max_attempts}
                    </td>
                    <td className="py-2.5 pr-4 text-slate-400">
                      {job.error_message ?? (job.is_duplicate ? 'Matched existing checksum' : 'OK')}
                    </td>
                    <td className="py-2.5">
                      {job.status === 'failed' && job.attempt_count < job.max_attempts ? (
                        <Button
                          variant="ghost"
                          onClick={() => void handleRetry(job.id)}
                          disabled={retryingJobId === job.id}
                          className="px-2 py-1 text-xs"
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          Retry
                        </Button>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
