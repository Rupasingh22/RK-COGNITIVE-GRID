import { useCallback, useEffect, useState } from 'react';
import {
  FileAudio,
  FileImage,
  FileVideo,
  Layers,
  RefreshCw,
  Table2,
} from 'lucide-react';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import {
  fetchDocuments,
  fetchMultimodalAnalytics,
  fetchMultimodalCapabilities,
  fetchMultimodalContent,
  fetchMultimodalJobs,
  processMultimodalDocument,
  retryMultimodalJob,
} from '../lib/api';
import type {
  DocumentItem,
  MultimodalAnalyticsResponse,
  MultimodalCapabilitiesResponse,
  MultimodalContentItem,
  MultimodalJobItem,
} from '../types/api';

export function MultimodalIntelligencePage() {
  const [capabilities, setCapabilities] = useState<MultimodalCapabilitiesResponse | null>(null);
  const [analytics, setAnalytics] = useState<MultimodalAnalyticsResponse | null>(null);
  const [jobs, setJobs] = useState<MultimodalJobItem[]>([]);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [content, setContent] = useState<MultimodalContentItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [caps, ana, jobList, docRes] = await Promise.all([
        fetchMultimodalCapabilities(),
        fetchMultimodalAnalytics(),
        fetchMultimodalJobs(),
        fetchDocuments(),
      ]);
      setCapabilities(caps);
      setAnalytics(ana);
      setJobs(jobList);
      setDocuments(docRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load multimodal workspace.');
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleProcess = async (docId: string, reprocess = false) => {
    setError(null);
    setNotice(null);
    try {
      const job = await processMultimodalDocument(docId, reprocess);
      setNotice(
        `Processed ${job.media_type} document (${job.status})${job.warnings_json.length ? ` — ${job.warnings_json[0]}` : ''}.`,
      );
      setSelectedDocId(docId);
      const items = await fetchMultimodalContent(docId);
      setContent(items);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Multimodal processing failed.');
    }
  };

  const handleInspect = async (docId: string) => {
    setSelectedDocId(docId);
    try {
      const items = await fetchMultimodalContent(docId);
      setContent(items);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load extracted content.');
    }
  };

  const handleRetry = async (jobId: string) => {
    try {
      await retryMultimodalJob(jobId);
      setNotice('Retried multimodal processing job.');
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Retry failed.');
    }
  };

  const capList = capabilities
    ? [
        ['Image Metadata (Header)', capabilities.image_metadata, 'native'],
        ['Audio WAV Metadata', capabilities.audio_wav_metadata, 'stdlib wave'],
        ['Video Container Metadata', capabilities.video_container_metadata, 'native'],
        ['Office Table Extraction', capabilities.table_extraction_office, 'openpyxl / docx'],
        ['OCR Engine', capabilities.ocr_available, capabilities.ocr_provider],
        ['Vision Model', capabilities.vision_available, capabilities.vision_provider],
        ['Audio Transcription', capabilities.transcription_available, capabilities.transcription_provider],
        ['FFmpeg Frame Extraction', capabilities.ffmpeg_available, capabilities.ffmpeg_available ? 'ffmpeg' : 'not installed'],
      ]
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-sm text-slate-300">
          <Layers className="h-4 w-4 text-cyan-300" />
          Live multimodal capabilities & processing workspace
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
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Total Jobs</span>
            <Layers className="h-4 w-4 text-cyan-300" />
          </div>
          <p className="mt-2 text-2xl font-semibold text-white">{analytics?.total_jobs ?? 0}</p>
        </Card>
        <Card>
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Images</span>
            <FileImage className="h-4 w-4 text-violet-300" />
          </div>
          <p className="mt-2 text-2xl font-semibold text-violet-300">
            {analytics?.jobs_by_media_type?.image ?? 0}
          </p>
        </Card>
        <Card>
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Audio</span>
            <FileAudio className="h-4 w-4 text-emerald-300" />
          </div>
          <p className="mt-2 text-2xl font-semibold text-emerald-300">
            {analytics?.jobs_by_media_type?.audio ?? 0}
          </p>
        </Card>
        <Card>
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Video</span>
            <FileVideo className="h-4 w-4 text-amber-300" />
          </div>
          <p className="mt-2 text-2xl font-semibold text-amber-300">
            {analytics?.jobs_by_media_type?.video ?? 0}
          </p>
        </Card>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <h3 className="text-sm font-semibold text-white">Process & Inspect Documents</h3>
          <div className="mt-3 divide-y divide-slate-800 text-xs">
            {documents.length === 0 ? (
              <p className="py-6 text-slate-500">
                No documents available. Upload files in Data Ingestion first.
              </p>
            ) : (
              documents.slice(0, 20).map((doc) => (
                <div
                  key={doc.id}
                  className="flex flex-wrap items-center justify-between gap-2 py-3"
                >
                  <div>
                    <p className="font-medium text-slate-200">{doc.filename}</p>
                    <p className="text-slate-500">
                      {doc.file_format ?? 'unknown'} • {Math.round(doc.size_bytes / 1024)} KB
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button variant="secondary" onClick={() => handleProcess(doc.id, false)}>
                      Process
                    </Button>
                    <Button variant="ghost" onClick={() => handleInspect(doc.id)}>
                      Inspect
                    </Button>
                  </div>
                </div>
              ))
            )}
          </div>
        </Card>

        <Card>
          <h3 className="text-sm font-semibold text-white">Provider & Tool Capabilities</h3>
          <div className="mt-3 space-y-2 text-xs">
            {capList.map(([label, ok, detail]) => (
              <div
                key={String(label)}
                className="flex items-center justify-between rounded-lg bg-obsidian-950 px-3 py-2"
              >
                <span className="text-slate-300">{String(label)}</span>
                <Badge tone={ok ? 'emerald' : 'amber'}>
                  {ok ? String(detail) : 'unavailable'}
                </Badge>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Table2 className="h-4 w-4 text-cyan-300" />
            Extracted Content Inspector {selectedDocId ? `(${selectedDocId})` : ''}
          </div>
          <div className="mt-3 max-h-80 space-y-2 overflow-y-auto text-xs">
            {content.length === 0 ? (
              <p className="py-6 text-slate-500">
                Select Inspect on a processed document to view metadata, OCR text, or extracted tables.
              </p>
            ) : (
              content.map((item) => (
                <div key={item.id} className="rounded-lg border border-slate-800 bg-obsidian-950 p-3">
                  <div className="flex items-center justify-between">
                    <Badge tone="cyan">{item.content_type}</Badge>
                    <span className="text-[10px] text-slate-500">{item.provider_name}</span>
                  </div>
                  {item.extracted_text ? (
                    <p className="mt-2 whitespace-pre-wrap text-slate-300">{item.extracted_text}</p>
                  ) : (
                    <pre className="mt-2 max-h-36 overflow-auto text-[11px] text-slate-400">
                      {JSON.stringify(item.structured_content_json ?? item.metadata_json, null, 2)}
                    </pre>
                  )}
                </div>
              ))
            )}
          </div>
        </Card>

        <Card>
          <h3 className="text-sm font-semibold text-white">Processing History</h3>
          <div className="mt-3 max-h-80 divide-y divide-slate-800 overflow-y-auto text-xs">
            {jobs.length === 0 ? (
              <p className="py-6 text-slate-500">No multimodal jobs recorded yet.</p>
            ) : (
              jobs.map((job) => (
                <div key={job.id} className="flex items-center justify-between gap-2 py-2.5">
                  <div>
                    <p className="font-mono text-[11px] text-slate-200">{job.document_id}</p>
                    <p className="text-slate-500">
                      {job.media_type} • {job.execution_duration_ms ?? 0}ms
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
                    {(job.status === 'failed' || job.status === 'completed_with_warnings') ? (
                      <Button variant="ghost" onClick={() => handleRetry(job.id)}>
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
  );
}
