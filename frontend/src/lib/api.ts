import type {
  BatchIngestionUploadResponse,
  DataSourceCreatePayload,
  DataSourceItem,
  DataSourceListResponse,
  DistributedJobAttemptListResponse,
  DistributedJobItem,
  DistributedJobListResponse,
  DistributedMetricsResponse,
  DocumentChunkListResponse,
  DocumentListResponse,
  DocumentStructureResponse,
  HealthResponse,
  IngestionJobListResponse,
  IngestionRetryResponse,
  IngestionStatsResponse,
  KGEntityItem,
  KGEntityListResponse,
  KGOverviewAnalyticsResponse,
  KGRelationshipListResponse,
  KnowledgeGraphJobItem,
  KnowledgeGraphJobListResponse,
  ProcessingMetadataStatsResponse,
  ProcessingRunItem,
  QueueStatsResponse,
  SubgraphResponse,
  GraphSyncResponse,
  AmbiguousEntityCandidate,
  EmbeddingJobItem,
  SearchAnalyticsResponse,
  SearchConfigResponse,
  SearchMode,
  SearchRequestPayload,
  SearchResponse,
  VectorStatsResponse,
  RagAnalyticsResponse,
  RagAskResponse,
  RagConfigResponse,
  RagConversationItem,
  RagMessageItem,
  MultimodalAnalyticsResponse,
  MultimodalCapabilitiesResponse,
  MultimodalContentItem,
  MultimodalJobItem,
  DeadLetterItem,
  DomainEventItem,
  EventNotificationItem,
  EventStatsResponse,
  EventSubscriptionItem,
  OutboxEventItem,
  EvalAnalyticsResponse,
  EvalBaselineItem,
  EvalDatasetItem,
  EvalExperimentItem,
  EvalRegressionItem,
  WorkersHealthResponse,
} from '../types/api';

import {
  clearAuthTokens,
  getAccessToken,
  getActiveWorkspaceId,
  getRefreshToken,
  setAuthTokens,
} from './authStorage';

export interface WorkspaceMembershipSummary {
  workspace_id: string;
  workspace_name: string;
  role: string;
  is_default: boolean;
}

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  is_verified: boolean;
  default_workspace_id: string | null;
  workspace_id: string;
  role: string;
  workspaces: WorkspaceMembershipSummary[];
  last_login_at: string | null;
  created_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: AuthUser;
}

export interface WorkspaceMemberItem {
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  created_at: string;
}

const DEFAULT_BASE_URL = 'http://127.0.0.1:8000';

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL?.trim() || DEFAULT_BASE_URL
).replace(/\/+$/, '');

export class ApiClientError extends Error {
  readonly status: number | null;
  readonly code: string | null;

  constructor(message: string, status: number | null = null, code: string | null = null) {
    super(message);
    this.name = 'ApiClientError';
    this.status = status;
    this.code = code;
  }
}

let onUnauthorizedCallback: (() => void) | null = null;
let refreshPromise: Promise<boolean> | null = null;

export function registerUnauthorizedHandler(cb: (() => void) | null): void {
  onUnauthorizedCallback = cb;
}

async function attemptTokenRefresh(): Promise<boolean> {
  const refreshToken = getRefreshToken();
  if (!refreshToken) return false;

  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const res = await fetch(`${API_BASE_URL}/api/v1/auth/refresh`, {
          method: 'POST',
          headers: {
            Accept: 'application/json',
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({ refresh_token: refreshToken }),
        });
        if (!res.ok) {
          clearAuthTokens();
          return false;
        }
        const data = (await res.json()) as AuthTokenResponse;
        setAuthTokens(data.access_token, data.refresh_token, data.user.workspace_id);
        return true;
      } catch {
        return false;
      } finally {
        refreshPromise = null;
      }
    })();
  }
  return refreshPromise;
}

async function requestJson<T>(
  path: string,
  options: RequestInit = {},
  config: { skipAuth?: boolean; _retried?: boolean } = {},
): Promise<T> {
  const url = `${API_BASE_URL}${path.startsWith('/') ? path : `/${path}`}`;
  const headers: Record<string, string> = {
    Accept: 'application/json',
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers as Record<string, string> | undefined),
  };

  if (!config.skipAuth) {
    const token = getAccessToken();
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
    const workspaceId = getActiveWorkspaceId();
    if (workspaceId && !headers['X-Workspace-Id']) {
      headers['X-Workspace-Id'] = workspaceId;
    }
  }

  const response = await fetch(url, {
    ...options,
    headers,
  });

  if (response.status === 401 && !config.skipAuth && !config._retried) {
    const refreshed = await attemptTokenRefresh();
    if (refreshed) {
      return requestJson<T>(path, options, { ...config, _retried: true });
    }
    if (onUnauthorizedCallback) {
      onUnauthorizedCallback();
    }
  }

  if (!response.ok) {
    let message = `API request failed with HTTP ${response.status}`;
    let code: string | null = null;
    try {
      const err = (await response.json()) as {
        message?: string;
        code?: string;
        details?: string[];
      };
      if (err?.message) {
        message = err.details?.length ? `${err.message}: ${err.details[0]}` : err.message;
      }
      if (err?.code) {
        code = err.code;
      }
    } catch {
      // Keep default HTTP message
    }
    throw new ApiClientError(message, response.status, code);
  }

  return (await response.json()) as T;
}

// Phase 14 — Authentication API
export function registerUser(payload: {
  full_name: string;
  email: string;
  password: string;
  workspace_name?: string;
}): Promise<AuthTokenResponse> {
  return requestJson<AuthTokenResponse>(
    '/api/v1/auth/register',
    { method: 'POST', body: JSON.stringify(payload) },
    { skipAuth: true },
  );
}

export function loginUser(payload: {
  email: string;
  password: string;
}): Promise<AuthTokenResponse> {
  return requestJson<AuthTokenResponse>(
    '/api/v1/auth/login',
    { method: 'POST', body: JSON.stringify(payload) },
    { skipAuth: true },
  );
}

export function refreshTokens(refresh_token: string): Promise<AuthTokenResponse> {
  return requestJson<AuthTokenResponse>(
    '/api/v1/auth/refresh',
    { method: 'POST', body: JSON.stringify({ refresh_token }) },
    { skipAuth: true },
  );
}

export function logoutUser(refresh_token: string | null): Promise<{ status: string; message: string }> {
  return requestJson<{ status: string; message: string }>(
    '/api/v1/auth/logout',
    { method: 'POST', body: JSON.stringify({ refresh_token }) },
    { _retried: true },
  );
}

export function fetchCurrentUser(signal?: AbortSignal): Promise<AuthUser> {
  return requestJson<AuthUser>('/api/v1/auth/me', { method: 'GET', signal });
}

export function updateCurrentUser(payload: {
  full_name?: string;
  default_workspace_id?: string;
}): Promise<AuthUser> {
  return requestJson<AuthUser>('/api/v1/auth/me', {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export function changePassword(payload: {
  current_password: string;
  new_password: string;
}): Promise<{ status: string; message: string }> {
  return requestJson<{ status: string; message: string }>('/api/v1/auth/change-password', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function fetchWorkspaceMembers(signal?: AbortSignal): Promise<WorkspaceMemberItem[]> {
  return requestJson<WorkspaceMemberItem[]>('/api/v1/auth/workspace/members', {
    method: 'GET',
    signal,
  });
}

export interface AuditLogItem {
  id: string;
  workspace_id: string | null;
  user_id: string | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  status: string;
  detail_json: Record<string, unknown>;
  created_at: string;
}

export function fetchAuditLogs(signal?: AbortSignal): Promise<AuditLogItem[]> {
  return requestJson<AuditLogItem[]>('/api/v1/auth/audit-logs?limit=25', {
    method: 'GET',
    signal,
  });
}

export interface ModelsStatusResponse {
  hardware_profile: string;
  models_cache_path: string;
  models_cache_exists: boolean;
  ollama: {
    reachable: boolean;
    base_url: string;
    models: Array<{ name: string; size_bytes: number; modified_at: string | null }>;
    error: string | null;
  };
  recommended_local_models: {
    llm: { name: string; installed: boolean };
    vision: { name: string; installed: boolean };
  };
  active_bindings: {
    rag_llm: { provider: string; model: string | null; configured: boolean };
    vision: { provider: string; model: string | null; available: boolean; reason: string | null };
    embedding: { provider: string; model: string; dimensions: number };
    transcription: { provider: string; model: string | null; available: boolean };
    ocr: { provider: string; available: boolean };
    video: { ffmpeg_available: boolean; ffprobe_available: boolean };
  };
}

export function fetchModelsStatus(signal?: AbortSignal): Promise<ModelsStatusResponse> {
  return requestJson<ModelsStatusResponse>('/api/v1/models/status', {
    method: 'GET',
    signal,
  });
}

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/v1/health', { method: 'GET', signal });
}

export function fetchIngestionStats(signal?: AbortSignal): Promise<IngestionStatsResponse> {
  return requestJson<IngestionStatsResponse>('/api/v1/ingestion/stats', { method: 'GET', signal });
}

export function fetchDocuments(signal?: AbortSignal): Promise<DocumentListResponse> {
  return requestJson<DocumentListResponse>('/api/v1/ingestion/documents?limit=50', {
    method: 'GET',
    signal,
  });
}

export function fetchIngestionJobs(signal?: AbortSignal): Promise<IngestionJobListResponse> {
  return requestJson<IngestionJobListResponse>('/api/v1/ingestion/jobs?limit=50', {
    method: 'GET',
    signal,
  });
}

export function fetchDataSources(signal?: AbortSignal): Promise<DataSourceListResponse> {
  return requestJson<DataSourceListResponse>('/api/v1/ingestion/sources?limit=100', {
    method: 'GET',
    signal,
  });
}

export function createDataSource(payload: DataSourceCreatePayload): Promise<DataSourceItem> {
  return requestJson<DataSourceItem>('/api/v1/ingestion/sources', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function retryIngestionJob(jobId: string): Promise<IngestionRetryResponse> {
  return requestJson<IngestionRetryResponse>(`/api/v1/ingestion/jobs/${encodeURIComponent(jobId)}/retry`, {
    method: 'POST',
  });
}

export function uploadDocumentsBatch(
  files: File[],
  options: {
    sourceId?: string;
    onProgress?: (percent: number) => void;
  } = {},
): Promise<BatchIngestionUploadResponse> {
  return new Promise((resolve, reject) => {
    const formData = new FormData();
    for (const file of files) {
      formData.append('files', file);
    }
    if (options.sourceId) {
      formData.append('source_id', options.sourceId);
    }

    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${API_BASE_URL}/api/v1/ingestion/upload/batch`);
    xhr.setRequestHeader('Accept', 'application/json');
    const token = getAccessToken();
    if (token) {
      xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    }
    const workspaceId = getActiveWorkspaceId();
    if (workspaceId) {
      xhr.setRequestHeader('X-Workspace-Id', workspaceId);
    }

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && options.onProgress) {
        options.onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };

    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        // ignore parse errors
      }
      if (xhr.status >= 200 && xhr.status < 300 && body) {
        resolve(body as BatchIngestionUploadResponse);
      } else {
        const msg =
          (body as { message?: string } | null)?.message ||
          `Upload failed with HTTP ${xhr.status}`;
        reject(new ApiClientError(msg, xhr.status));
      }
    };

    xhr.onerror = () => {
      reject(new ApiClientError('Network error while uploading files.'));
    };

    xhr.send(formData);
  });
}

export function processDocument(documentId: string): Promise<ProcessingRunItem> {
  return requestJson<ProcessingRunItem>(
    `/api/v1/processing/documents/${encodeURIComponent(documentId)}/process`,
    { method: 'POST', body: JSON.stringify({}) },
  );
}

export function reprocessDocument(documentId: string): Promise<ProcessingRunItem> {
  return requestJson<ProcessingRunItem>(
    `/api/v1/processing/documents/${encodeURIComponent(documentId)}/reprocess`,
    { method: 'POST', body: JSON.stringify({}) },
  );
}

export function fetchProcessingStatus(
  documentId: string,
  signal?: AbortSignal,
): Promise<ProcessingMetadataStatsResponse> {
  return requestJson<ProcessingMetadataStatsResponse>(
    `/api/v1/processing/documents/${encodeURIComponent(documentId)}/status`,
    { method: 'GET', signal },
  );
}

export function fetchDocumentStructure(
  documentId: string,
  signal?: AbortSignal,
): Promise<DocumentStructureResponse> {
  return requestJson<DocumentStructureResponse>(
    `/api/v1/processing/documents/${encodeURIComponent(documentId)}/structure`,
    { method: 'GET', signal },
  );
}

export function fetchDocumentChunks(
  documentId: string,
  signal?: AbortSignal,
): Promise<DocumentChunkListResponse> {
  return requestJson<DocumentChunkListResponse>(
    `/api/v1/processing/documents/${encodeURIComponent(documentId)}/chunks?limit=100`,
    { method: 'GET', signal },
  );
}

export function fetchDistributedJobs(
  params: { status?: string; queue_name?: string; limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<DistributedJobListResponse> {
  const qs = new URLSearchParams();
  if (params.status) qs.set('status', params.status);
  if (params.queue_name) qs.set('queue_name', params.queue_name);
  qs.set('limit', String(params.limit ?? 50));
  qs.set('offset', String(params.offset ?? 0));
  return requestJson<DistributedJobListResponse>(`/api/v1/distributed/jobs?${qs.toString()}`, {
    method: 'GET',
    signal,
  });
}

export function fetchDistributedJobAttempts(
  jobId: string,
  signal?: AbortSignal,
): Promise<DistributedJobAttemptListResponse> {
  return requestJson<DistributedJobAttemptListResponse>(
    `/api/v1/distributed/jobs/${encodeURIComponent(jobId)}/attempts`,
    { method: 'GET', signal },
  );
}

export function retryDistributedJob(jobId: string): Promise<DistributedJobItem> {
  return requestJson<DistributedJobItem>(
    `/api/v1/distributed/jobs/${encodeURIComponent(jobId)}/retry`,
    { method: 'POST' },
  );
}

export function cancelDistributedJob(jobId: string): Promise<DistributedJobItem> {
  return requestJson<DistributedJobItem>(
    `/api/v1/distributed/jobs/${encodeURIComponent(jobId)}/cancel`,
    { method: 'POST' },
  );
}

export function recoverStaleDistributedJobs(): Promise<{ recovered_count: number; recovered_job_ids: string[] }> {
  return requestJson<{ recovered_count: number; recovered_job_ids: string[] }>(
    '/api/v1/distributed/jobs/recover-stale',
    { method: 'POST' },
  );
}

export function fetchQueueStats(signal?: AbortSignal): Promise<QueueStatsResponse> {
  return requestJson<QueueStatsResponse>('/api/v1/distributed/queues/stats', {
    method: 'GET',
    signal,
  });
}

export function fetchWorkersHealth(signal?: AbortSignal): Promise<WorkersHealthResponse> {
  return requestJson<WorkersHealthResponse>('/api/v1/distributed/workers', {
    method: 'GET',
    signal,
  });
}

export function fetchDistributedMetrics(signal?: AbortSignal): Promise<DistributedMetricsResponse> {
  return requestJson<DistributedMetricsResponse>('/api/v1/distributed/metrics', {
    method: 'GET',
    signal,
  });
}

// Phase 7 — Knowledge Graph API
export function fetchKGAnalyticsOverview(signal?: AbortSignal): Promise<KGOverviewAnalyticsResponse> {
  return requestJson<KGOverviewAnalyticsResponse>('/api/v1/knowledge-graph/analytics/overview', {
    method: 'GET',
    signal,
  });
}

export function fetchKGEntities(
  params: { q?: string; entity_type?: string; limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<KGEntityListResponse> {
  const qs = new URLSearchParams();
  if (params.q) qs.set('q', params.q);
  if (params.entity_type) qs.set('entity_type', params.entity_type);
  qs.set('limit', String(params.limit ?? 100));
  qs.set('offset', String(params.offset ?? 0));
  return requestJson<KGEntityListResponse>(`/api/v1/knowledge-graph/entities?${qs.toString()}`, {
    method: 'GET',
    signal,
  });
}

export function fetchKGEntity(entityId: string, signal?: AbortSignal): Promise<KGEntityItem> {
  return requestJson<KGEntityItem>(
    `/api/v1/knowledge-graph/entities/${encodeURIComponent(entityId)}`,
    { method: 'GET', signal },
  );
}

export function fetchKGRelationships(
  params: { relation_type?: string; entity_id?: string; limit?: number } = {},
  signal?: AbortSignal,
): Promise<KGRelationshipListResponse> {
  const qs = new URLSearchParams();
  if (params.relation_type) qs.set('relation_type', params.relation_type);
  if (params.entity_id) qs.set('entity_id', params.entity_id);
  qs.set('limit', String(params.limit ?? 100));
  return requestJson<KGRelationshipListResponse>(`/api/v1/knowledge-graph/relationships?${qs.toString()}`, {
    method: 'GET',
    signal,
  });
}

export function fetchKGJobs(signal?: AbortSignal): Promise<KnowledgeGraphJobListResponse> {
  return requestJson<KnowledgeGraphJobListResponse>('/api/v1/knowledge-graph/jobs?limit=50', {
    method: 'GET',
    signal,
  });
}

export function buildDocumentKnowledgeGraph(
  documentId: string,
  rebuild = false,
): Promise<KnowledgeGraphJobItem> {
  const path = rebuild
    ? `/api/v1/knowledge-graph/rebuild/${encodeURIComponent(documentId)}`
    : `/api/v1/knowledge-graph/build/${encodeURIComponent(documentId)}`;
  return requestJson<KnowledgeGraphJobItem>(path, { method: 'POST' });
}

export function retryKGJob(jobId: string): Promise<KnowledgeGraphJobItem> {
  return requestJson<KnowledgeGraphJobItem>(
    `/api/v1/knowledge-graph/jobs/${encodeURIComponent(jobId)}/retry`,
    { method: 'POST' },
  );
}

export function reconcileNeo4jGraph(): Promise<GraphSyncResponse> {
  return requestJson<GraphSyncResponse>('/api/v1/knowledge-graph/sync/reconcile', {
    method: 'POST',
  });
}

export function traverseKnowledgeGraph(
  startEntityId: string,
  depth = 2,
  limit = 50,
): Promise<SubgraphResponse> {
  return requestJson<SubgraphResponse>('/api/v1/knowledge-graph/traverse', {
    method: 'POST',
    body: JSON.stringify({ start_entity_id: startEntityId, depth, limit }),
  });
}

export function fetchAmbiguousEntities(
  signal?: AbortSignal,
): Promise<{ items: AmbiguousEntityCandidate[]; total: number }> {
  return requestJson<{ items: AmbiguousEntityCandidate[]; total: number }>(
    '/api/v1/knowledge-graph/entities/ambiguous',
    { method: 'GET', signal },
  );
}

export function mergeKGEntities(
  sourceEntityId: string,
  targetEntityId: string,
  reason?: string,
): Promise<unknown> {
  return requestJson('/api/v1/knowledge-graph/entities/merge', {
    method: 'POST',
    body: JSON.stringify({
      source_entity_id: sourceEntityId,
      target_entity_id: targetEntityId,
      reason: reason || 'Manual controlled merge',
    }),
  });
}

// Phase 8 — Semantic & Hybrid Search API
export function runSearch(mode: SearchMode, payload: SearchRequestPayload): Promise<SearchResponse> {
  return requestJson<SearchResponse>(`/api/v1/search/${mode}`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function embedDocumentChunks(documentId: string, rebuild = false): Promise<EmbeddingJobItem> {
  const path = rebuild
    ? `/api/v1/search/embeddings/rebuild/${encodeURIComponent(documentId)}`
    : `/api/v1/search/embeddings/documents/${encodeURIComponent(documentId)}`;
  return requestJson<EmbeddingJobItem>(path, { method: 'POST' });
}

export function fetchSearchAnalytics(signal?: AbortSignal): Promise<SearchAnalyticsResponse> {
  return requestJson<SearchAnalyticsResponse>('/api/v1/search/analytics', { method: 'GET', signal });
}

export function fetchVectorStats(signal?: AbortSignal): Promise<VectorStatsResponse> {
  return requestJson<VectorStatsResponse>('/api/v1/search/vectors/stats', { method: 'GET', signal });
}

export function fetchSearchConfig(signal?: AbortSignal): Promise<SearchConfigResponse> {
  return requestJson<SearchConfigResponse>('/api/v1/search/config', { method: 'GET', signal });
}

// Phase 9 — Advanced RAG API
export function askRagQuestion(payload: {
  question: string;
  conversation_id?: string | null;
  retrieval_strategy?: SearchMode;
  top_k?: number;
  include_graph_expansion?: boolean;
}): Promise<RagAskResponse> {
  return requestJson<RagAskResponse>('/api/v1/rag/ask', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function fetchRagConversations(
  signal?: AbortSignal,
): Promise<{ items: RagConversationItem[]; total: number }> {
  return requestJson('/api/v1/rag/conversations?limit=50', { method: 'GET', signal });
}

export function createRagConversation(title: string): Promise<RagConversationItem> {
  return requestJson<RagConversationItem>('/api/v1/rag/conversations', {
    method: 'POST',
    body: JSON.stringify({ title }),
  });
}

export function fetchRagMessages(conversationId: string): Promise<RagMessageItem[]> {
  return requestJson<RagMessageItem[]>(
    `/api/v1/rag/conversations/${encodeURIComponent(conversationId)}/messages`,
    { method: 'GET' },
  );
}

export function deleteRagConversation(conversationId: string): Promise<{ deleted: boolean }> {
  return requestJson(`/api/v1/rag/conversations/${encodeURIComponent(conversationId)}`, {
    method: 'DELETE',
  });
}

export function fetchRagConfig(signal?: AbortSignal): Promise<RagConfigResponse> {
  return requestJson<RagConfigResponse>('/api/v1/rag/config', { method: 'GET', signal });
}

export function fetchRagAnalytics(signal?: AbortSignal): Promise<RagAnalyticsResponse> {
  return requestJson<RagAnalyticsResponse>('/api/v1/rag/analytics', { method: 'GET', signal });
}

// Phase 10 — Multimodal Intelligence API
export function fetchMultimodalCapabilities(
  signal?: AbortSignal,
): Promise<MultimodalCapabilitiesResponse> {
  return requestJson<MultimodalCapabilitiesResponse>('/api/v1/multimodal/capabilities', {
    method: 'GET',
    signal,
  });
}

export function fetchMultimodalAnalytics(signal?: AbortSignal): Promise<MultimodalAnalyticsResponse> {
  return requestJson<MultimodalAnalyticsResponse>('/api/v1/multimodal/analytics', {
    method: 'GET',
    signal,
  });
}

export function fetchMultimodalJobs(signal?: AbortSignal): Promise<MultimodalJobItem[]> {
  return requestJson<MultimodalJobItem[]>('/api/v1/multimodal/jobs?limit=50', {
    method: 'GET',
    signal,
  });
}

export function processMultimodalDocument(
  documentId: string,
  reprocess = false,
): Promise<MultimodalJobItem> {
  const path = reprocess
    ? `/api/v1/multimodal/documents/${encodeURIComponent(documentId)}/reprocess`
    : `/api/v1/multimodal/documents/${encodeURIComponent(documentId)}/process`;
  return requestJson<MultimodalJobItem>(path, { method: 'POST' });
}

export function fetchMultimodalContent(documentId: string): Promise<MultimodalContentItem[]> {
  return requestJson<MultimodalContentItem[]>(
    `/api/v1/multimodal/documents/${encodeURIComponent(documentId)}/content`,
    { method: 'GET' },
  );
}

export function retryMultimodalJob(jobId: string): Promise<MultimodalJobItem> {
  return requestJson<MultimodalJobItem>(
    `/api/v1/multimodal/jobs/${encodeURIComponent(jobId)}/retry`,
    { method: 'POST' },
  );
}

// Phase 11 — Real-Time Intelligence Pipeline API
export function fetchEventStats(signal?: AbortSignal): Promise<EventStatsResponse> {
  return requestJson<EventStatsResponse>('/api/v1/events/stats', { method: 'GET', signal });
}

export function fetchEventHistory(signal?: AbortSignal): Promise<DomainEventItem[]> {
  return requestJson<DomainEventItem[]>('/api/v1/events/history?limit=50', { method: 'GET', signal });
}

export function fetchEventOutbox(signal?: AbortSignal): Promise<OutboxEventItem[]> {
  return requestJson<OutboxEventItem[]>('/api/v1/events/outbox?limit=50', { method: 'GET', signal });
}

export function publishEventOutbox(): Promise<{ claimed: number; published: number; failed: number }> {
  return requestJson('/api/v1/events/outbox/publish', { method: 'POST' });
}

export function fetchDeadLetters(signal?: AbortSignal): Promise<DeadLetterItem[]> {
  return requestJson<DeadLetterItem[]>('/api/v1/events/dead-letters?limit=50', { method: 'GET', signal });
}

export function retryDomainEvent(eventId: string): Promise<unknown> {
  return requestJson(`/api/v1/events/${encodeURIComponent(eventId)}/retry`, { method: 'POST' });
}

export function fetchNotifications(signal?: AbortSignal): Promise<EventNotificationItem[]> {
  return requestJson<EventNotificationItem[]>('/api/v1/events/notifications?limit=50', {
    method: 'GET',
    signal,
  });
}

export function markNotificationRead(notificationId: string): Promise<EventNotificationItem> {
  return requestJson<EventNotificationItem>(
    `/api/v1/events/notifications/${encodeURIComponent(notificationId)}/read`,
    { method: 'POST' },
  );
}

export function markAllNotificationsRead(): Promise<{ marked_read: number }> {
  return requestJson('/api/v1/events/notifications/read-all', { method: 'POST' });
}

export function fetchEventSubscriptions(signal?: AbortSignal): Promise<EventSubscriptionItem> {
  return requestJson<EventSubscriptionItem>('/api/v1/events/subscriptions', {
    method: 'GET',
    signal,
  });
}

export function updateEventSubscriptions(
  payload: Omit<EventSubscriptionItem, 'id'>,
): Promise<EventSubscriptionItem> {
  return requestJson<EventSubscriptionItem>('/api/v1/events/subscriptions', {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

// Phase 12 — AI Reliability & Evaluation API
export function fetchEvalAnalytics(signal?: AbortSignal): Promise<EvalAnalyticsResponse> {
  return requestJson<EvalAnalyticsResponse>('/api/v1/evaluations/analytics', { method: 'GET', signal });
}

export function fetchEvalDatasets(signal?: AbortSignal): Promise<EvalDatasetItem[]> {
  return requestJson<EvalDatasetItem[]>('/api/v1/evaluations/datasets', { method: 'GET', signal });
}

export function fetchEvalExperiments(signal?: AbortSignal): Promise<EvalExperimentItem[]> {
  return requestJson<EvalExperimentItem[]>('/api/v1/evaluations/experiments', { method: 'GET', signal });
}

export function startEvalExperiment(experimentId: string): Promise<EvalExperimentItem> {
  return requestJson<EvalExperimentItem>(
    `/api/v1/evaluations/experiments/${encodeURIComponent(experimentId)}/start`,
    { method: 'POST' },
  );
}

export function fetchEvalBaselines(signal?: AbortSignal): Promise<EvalBaselineItem[]> {
  return requestJson<EvalBaselineItem[]>('/api/v1/evaluations/baselines', { method: 'GET', signal });
}

export function fetchEvalRegressions(signal?: AbortSignal): Promise<EvalRegressionItem[]> {
  return requestJson<EvalRegressionItem[]>('/api/v1/evaluations/regressions', { method: 'GET', signal });
}

export function createEvalBaseline(name: string, experimentId: string): Promise<unknown> {
  return requestJson('/api/v1/evaluations/baselines', {
    method: 'POST',
    body: JSON.stringify({ name, experiment_id: experimentId }),
  });
}
