export interface ComponentStatus {
  name: string;
  status: string;
  configured: boolean;
  detail: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  timestamp: string;
  uptime_seconds: number;
  components: ComponentStatus[];
}

export type NavSectionId =
  | 'overview'
  | 'knowledge'
  | 'graph'
  | 'pipelines'
  | 'distributed'
  | 'agents'
  | 'multimodal'
  | 'realtime'
  | 'evaluations'
  | 'settings';

export type DataSourceType =
  | 'file_upload'
  | 'api'
  | 'repository'
  | 'database'
  | 'object_storage';

export interface DataSourceItem {
  id: string;
  workspace_id: string;
  owner_id: string;
  name: string;
  source_type: DataSourceType | string;
  description: string | null;
  config_json: Record<string, unknown>;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface DataSourceListResponse {
  items: DataSourceItem[];
  total: number;
}

export interface DataSourceCreatePayload {
  name: string;
  source_type: DataSourceType;
  description?: string | null;
}

export interface DocumentItem {
  id: string;
  workspace_id: string;
  owner_id: string;
  source_id: string | null;
  filename: string;
  file_format: string | null;
  content_type: string;
  size_bytes: number;
  checksum_sha256: string;
  status: string;
  latest_job_id: string | null;
  metadata_json: Record<string, unknown> | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentListResponse {
  items: DocumentItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface IngestionJobItem {
  id: string;
  workspace_id: string;
  owner_id: string;
  document_id: string | null;
  source_id: string | null;
  original_filename: string | null;
  status: string;
  stage: string;
  is_duplicate: boolean;
  attempt_count: number;
  max_attempts: number;
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface IngestionJobListResponse {
  items: IngestionJobItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface IngestionUploadResult {
  accepted: boolean;
  is_duplicate: boolean;
  message: string;
  job: IngestionJobItem;
  document: DocumentItem | null;
  error_code: string | null;
  error_message: string | null;
}

export interface BatchIngestionUploadResponse {
  total_files: number;
  succeeded: number;
  duplicates: number;
  failed: number;
  results: IngestionUploadResult[];
}

export interface IngestionRetryResponse {
  job: IngestionJobItem;
  document: DocumentItem | null;
  message: string;
}

export interface IngestionStatsResponse {
  workspace_id: string;
  total_documents: number;
  total_sources: number;
  total_size_bytes: number;
  documents_by_format: Record<string, number>;
  documents_by_status: Record<string, number>;
  jobs_by_status: Record<string, number>;
  duplicate_jobs: number;
  supported_formats: string[];
  max_upload_size_bytes: number;
  max_batch_upload_files: number;
}

export interface ProcessingRunItem {
  id: string;
  document_id: string;
  workspace_id: string;
  owner_id: string;
  status: string;
  file_format: string | null;
  processor_version: string;
  title: string | null;
  author: string | null;
  subject: string | null;
  language: string | null;
  source_created_at: string | null;
  source_modified_at: string | null;
  page_count: number;
  word_count: number;
  char_count: number;
  paragraph_count: number;
  table_count: number;
  sheet_count: number;
  section_count: number;
  chunk_count: number;
  ocr_required: boolean;
  is_empty_content: boolean;
  warnings_json: string[];
  stats_json: Record<string, unknown>;
  metadata_json: Record<string, unknown>;
  error_code: string | null;
  error_message: string | null;
  processing_duration_ms: number | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentSectionItem {
  id: string;
  processing_run_id: string;
  document_id: string;
  section_order: number;
  section_type: string;
  heading: string | null;
  level: number | null;
  page_number: number | null;
  sheet_name: string | null;
  row_start: number | null;
  row_end: number | null;
  content_text: string;
  structured_json: Record<string, unknown> | null;
  char_count: number;
  word_count: number;
  created_at: string;
}

export interface DocumentChunkItem {
  id: string;
  processing_run_id: string;
  document_id: string;
  chunk_index: number;
  chunk_type: string;
  heading: string | null;
  content_text: string;
  char_count: number;
  word_count: number;
  page_number: number | null;
  sheet_name: string | null;
  row_start: number | null;
  row_end: number | null;
  section_ids_json: string[];
  provenance_json: Record<string, unknown>;
  created_at: string;
}

export interface DocumentStructureResponse {
  document_id: string;
  processing_run_id: string;
  title: string | null;
  sections: DocumentSectionItem[];
  total_sections: number;
}

export interface DocumentChunkListResponse {
  document_id: string;
  items: DocumentChunkItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface ProcessingMetadataStatsResponse {
  document_id: string;
  latest_run: ProcessingRunItem | null;
  total_runs: number;
}

export interface DistributedJobItem {
  id: string;
  celery_task_id: string | null;
  document_id: string | null;
  workspace_id: string;
  owner_id: string;
  task_type: string;
  queue_name: string;
  priority: number;
  status: string;
  stage: string;
  progress_percent: number;
  attempt_count: number;
  max_attempts: number;
  next_retry_at: string | null;
  cancel_requested: boolean;
  worker_name: string | null;
  last_heartbeat_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  execution_duration_ms: number | null;
  error_category: string | null;
  error_message: string | null;
  result_summary_json: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface DistributedJobListResponse {
  items: DistributedJobItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface DistributedJobAttemptItem {
  id: string;
  job_id: string;
  attempt_number: number;
  celery_task_id: string | null;
  worker_name: string | null;
  status: string;
  error_category: string | null;
  error_message: string | null;
  execution_duration_ms: number | null;
  started_at: string;
  completed_at: string | null;
}

export interface DistributedJobAttemptListResponse {
  job_id: string;
  items: DistributedJobAttemptItem[];
}

export interface WorkerStatusItem {
  worker_name: string;
  status: string;
  queues_json: string[];
  concurrency: number;
  active_tasks: number;
  completed_tasks: number;
  failed_tasks: number;
  last_heartbeat_at: string;
  is_live: boolean;
}

export interface WorkersHealthResponse {
  total_workers: number;
  active_workers: number;
  available_workers: number;
  broker_reachable: boolean;
  workers: WorkerStatusItem[];
}

export interface QueueStatsResponse {
  queues: Record<string, Record<string, number>>;
  total_queued: number;
  total_running: number;
  total_retrying: number;
}

export interface DistributedMetricsResponse {
  workspace_id: string;
  total_jobs: number;
  jobs_by_status: Record<string, number>;
  total_completed: number;
  total_failed: number;
  total_retried_jobs: number;
  avg_execution_duration_ms: number | null;
  avg_queue_wait_ms: number | null;
  active_workers: number;
  total_workers: number;
}

// Phase 7 — Knowledge Graph Engine
export interface KnowledgeGraphJobItem {
  id: string;
  document_id: string;
  workspace_id: string;
  owner_id: string;
  celery_task_id: string | null;
  status: string;
  stage: string;
  neo4j_synced: boolean;
  entity_count: number;
  relationship_count: number;
  merged_entity_count: number;
  ambiguous_candidates_json: AmbiguousEntityCandidate[];
  error_message: string | null;
  execution_duration_ms: number | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeGraphJobListResponse {
  items: KnowledgeGraphJobItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface AmbiguousEntityCandidate {
  incoming_name: string;
  incoming_type: string;
  existing_entity_id: string;
  existing_name: string;
  existing_type: string;
  similarity: number;
  reason: string;
}

export interface KGEntityItem {
  id: string;
  workspace_id: string;
  owner_id: string;
  canonical_name: string;
  normalized_name: string;
  entity_type: string;
  description: string | null;
  aliases_json: string[];
  source_doc_ids_json: string[];
  source_chunk_ids_json: string[];
  mention_count: number;
  degree: number;
  status: string;
  merged_into_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface KGEntityListResponse {
  items: KGEntityItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface KGRelationshipItem {
  id: string;
  workspace_id: string;
  owner_id: string;
  source_entity_id: string;
  target_entity_id: string;
  relation_type: string;
  confidence: number;
  evidence_count: number;
  evidence_json: Record<string, unknown>[];
  status: string;
  created_at: string;
  updated_at: string;
}

export interface KGRelationshipListResponse {
  items: KGRelationshipItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface GraphNodeDTO {
  id: string;
  label: string;
  entity_type: string;
  degree: number;
  mention_count: number;
  description: string | null;
  aliases: string[];
  source_doc_ids: string[];
}

export interface GraphEdgeDTO {
  id: string;
  source: string;
  target: string;
  relation_type: string;
  confidence: number;
  evidence_count: number;
}

export interface SubgraphResponse {
  nodes: GraphNodeDTO[];
  edges: GraphEdgeDTO[];
  depth: number;
  truncated: boolean;
}

export interface KGOverviewAnalyticsResponse {
  workspace_id: string;
  total_entities: number;
  total_relationships: number;
  isolated_entities: number;
  connected_components: number;
  total_jobs: number;
  jobs_by_status: Record<string, number>;
  total_documents: number;
  covered_documents: number;
  coverage_percent: number;
  neo4j_reachable: boolean;
  most_connected: KGEntityItem[];
  entities_by_type: Record<string, number>;
  relationships_by_type: Record<string, number>;
}

export interface GraphSyncResponse {
  synced: boolean;
  entities_synced: number;
  relationships_synced: number;
  reason?: string | null;
}

// Phase 8 — Semantic & Hybrid Search Engine
export type SearchMode = 'keyword' | 'semantic' | 'hybrid';

export interface SearchFiltersPayload {
  document_ids?: string[];
  file_format?: string;
  chunk_type?: string;
  page_number?: number;
  sheet_name?: string;
  entity_name?: string;
}

export interface SearchRequestPayload {
  query: string;
  top_k?: number;
  offset?: number;
  score_threshold?: number;
  keyword_weight?: number;
  semantic_weight?: number;
  include_entities?: boolean;
  filters?: SearchFiltersPayload;
}

export interface SearchScoreExplanation {
  semantic_score?: number | null;
  keyword_score?: number | null;
  rrf_score?: number | null;
  hybrid_score?: number | null;
  heading_boost?: number;
  semantic_rank?: number | null;
  keyword_rank?: number | null;
  sources?: string[];
}

export interface SearchResultItem {
  document_id: string;
  chunk_id: string;
  document_title: string;
  content: string;
  excerpt: string;
  heading: string | null;
  chunk_type: string;
  file_format: string | null;
  page_number: number | null;
  sheet_name: string | null;
  row_start: number | null;
  row_end: number | null;
  section_ids: string[];
  score: number;
  retrieval_sources: string[];
  explanation: SearchScoreExplanation;
  related_entities: Array<{
    entity_id: string;
    canonical_name: string;
    entity_type: string;
  }>;
}

export interface SearchResponse {
  search_id: string;
  query: string;
  search_method: string;
  total_results: number;
  duration_ms: number;
  degraded_fallback: boolean;
  warning: string | null;
  results: SearchResultItem[];
}

export interface EmbeddingJobItem {
  id: string;
  document_id: string;
  embedding_model: string;
  embedding_version: string;
  vector_dimensions: number;
  collection_name: string;
  total_chunks: number;
  processed_chunks: number;
  skipped_chunks: number;
  failed_chunks: number;
  progress_percent: number;
  status: string;
  error_message: string | null;
  execution_duration_ms: number | null;
}

export interface SearchAnalyticsResponse {
  workspace_id: string;
  total_searches: number;
  searches_by_method: Record<string, number>;
  avg_duration_ms: number | null;
  failed_searches: number;
  total_chunks: number;
  embedded_chunks: number;
  embedding_coverage_percent: number;
  qdrant_reachable: boolean;
}

export interface VectorStatsResponse {
  reachable: boolean;
  collection: {
    name: string;
    exists: boolean;
    points_count: number;
    vector_size: number | null;
    status?: string;
  } | null;
  error?: string;
}

export interface SearchConfigResponse {
  embedding_provider: string;
  embedding: {
    model_name: string;
    dimensions: number;
    version: string;
    provider_class: string;
  };
  default_collection: string;
  default_top_k: number;
  rrf_k: number;
  semantic_weight: number;
  keyword_weight: number;
  batch_size: number;
}

// Phase 9 — Advanced RAG & AI Reasoning Engine
export interface RagCitationItem {
  citation_id: string;
  document_id: string;
  document_title: string;
  chunk_id: string;
  section_ids: string[];
  heading: string | null;
  page_number: number | null;
  sheet_name: string | null;
  excerpt: string;
  retrieval_score: number;
  evidence_relationship: string;
}

export interface RagConflictItem {
  topic: string;
  values: string[];
  document_ids: string[];
  description: string;
}

export interface RagAskResponse {
  execution_id: string;
  conversation_id: string | null;
  question: string;
  answer: string;
  answer_status: string;
  evidence_strength: string;
  retrieval_strategy: string;
  citations: RagCitationItem[];
  supporting_documents: string[];
  supporting_chunks: string[];
  conflicts: RagConflictItem[];
  warnings: string[];
  execution_statistics: Record<string, unknown>;
}

export interface RagConversationItem {
  id: string;
  workspace_id: string;
  owner_id: string;
  title: string;
  summary: string | null;
  created_at: string;
  updated_at: string;
}

export interface RagMessageItem {
  id: string;
  conversation_id: string;
  role: 'user' | 'assistant' | string;
  content: string;
  execution_id: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface RagConfigResponse {
  llm_provider: string;
  llm_model_name: string;
  context_token_budget: number;
  max_context_chunks: number;
  conversation_history_limit: number;
  prompt_version: string;
}

export interface RagAnalyticsResponse {
  workspace_id: string;
  total_executions: number;
  avg_retrieval_duration_ms: number | null;
  avg_generation_duration_ms: number | null;
  total_citations: number;
  provider_failures: number;
  executions_by_status: Record<string, number>;
  retrieval_strategy_distribution: Record<string, number>;
}

// Phase 10 — Multimodal Intelligence
export interface MultimodalCapabilitiesResponse {
  image_metadata: boolean;
  audio_wav_metadata: boolean;
  video_container_metadata: boolean;
  table_extraction_office: boolean;
  pillow_available: boolean;
  ocr_available: boolean;
  ocr_provider: string;
  vision_available: boolean;
  vision_provider: string;
  transcription_available: boolean;
  transcription_provider: string;
  ffmpeg_available: boolean;
}

export interface MultimodalJobItem {
  id: string;
  document_id: string;
  media_type: string;
  status: string;
  stage: string;
  progress_percent: number;
  provider_summary_json: Record<string, unknown>;
  warnings_json: string[];
  error_message: string | null;
  execution_duration_ms: number | null;
  created_at: string;
}

export interface MultimodalContentItem {
  id: string;
  document_id: string;
  media_type: string;
  content_type: string;
  extracted_text: string | null;
  structured_content_json: Record<string, unknown> | null;
  metadata_json: Record<string, unknown>;
  page_number: number | null;
  sheet_name: string | null;
  provider_name: string;
  extraction_status: string;
}

export interface MultimodalAnalyticsResponse {
  workspace_id: string;
  total_jobs: number;
  jobs_by_media_type: Record<string, number>;
  jobs_by_status: Record<string, number>;
  capabilities: MultimodalCapabilitiesResponse;
}

// Phase 11 — Real-Time Intelligence Pipeline
export interface DomainEventItem {
  event_id: string;
  sequence_number: number;
  event_type: string;
  event_version: string;
  aggregate_type: string;
  aggregate_id: string;
  correlation_id: string | null;
  payload_json: Record<string, unknown>;
  processing_status: string;
  occurred_at: string;
  published_at: string | null;
}

export interface OutboxEventItem {
  id: string;
  event_id: string;
  event_type: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  last_error: string | null;
  created_at: string;
}

export interface DeadLetterItem {
  id: string;
  event_id: string;
  event_type: string;
  handler_name: string | null;
  attempt_count: number;
  error_message: string;
  status: string;
  created_at: string;
}

export interface EventNotificationItem {
  id: string;
  event_id: string | null;
  category: string;
  severity: string;
  title: string;
  message: string;
  resource_type: string | null;
  resource_id: string | null;
  is_read: boolean;
  created_at: string;
}

export interface EventSubscriptionItem {
  id: string;
  enabled_categories_json: string[];
  enabled_event_types_json: string[];
  notifications_enabled: boolean;
  websocket_enabled: boolean;
}

export interface EventStatsResponse {
  workspace_id: string;
  total_events: number;
  published_events: number;
  pending_outbox: number;
  failed_publications: number;
  dead_letter_count: number;
  avg_publish_latency_ms: number | null;
  avg_processing_latency_ms: number | null;
  unread_notifications: number;
  websocket: {
    active_connections: number;
    active_workspaces: number;
    reconnect_count: number;
  };
}

// Phase 12 — AI Reliability & Evaluation Framework
export interface EvalDatasetItem {
  id: string;
  name: string;
  description: string | null;
  dataset_type: string;
  latest_version: number;
  created_at: string;
}

export interface EvalExperimentItem {
  id: string;
  name: string;
  dataset_id: string;
  dataset_version: number;
  evaluation_type: string;
  provider: string;
  model: string;
  status: string;
  summary_metrics_json: Record<string, unknown>;
  total_records: number;
  completed_records: number;
  failed_records: number;
  created_at: string;
}

export interface EvalBaselineItem {
  id: string;
  name: string;
  experiment_id: string;
  dataset_id: string;
  dataset_version: number;
  metrics_snapshot_json: Record<string, unknown>;
}

export interface EvalRegressionItem {
  id: string;
  baseline_id: string;
  experiment_id: string;
  metric_name: string;
  baseline_value: number;
  current_value: number;
  delta: number;
  severity: string;
}

export interface EvalAnalyticsResponse {
  workspace_id: string;
  total_datasets: number;
  total_experiments: number;
  experiments_by_status: Record<string, number>;
  total_regressions: number;
  total_reviews: number;
}
