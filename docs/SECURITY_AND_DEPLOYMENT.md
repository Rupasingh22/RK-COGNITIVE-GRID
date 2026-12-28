# RK-COGNITIVE-GRID — Security, Threat Model & Production Deployment Guide

## 1. Threat Model Summary

| Asset | Threat | Likelihood | Impact | Mitigation | Residual Risk |
| --- | --- | --- | --- | --- | --- |
| Workspace documents & chunks | Cross-workspace access via forged headers | Medium | Critical | Global `get_current_user` JWT dependency + `workspace_members` validation on all 9 protected API modules | Low |
| Uploaded files | Spoofed MIME / path traversal / decompression bomb | Medium | High | Magic-byte validation, filename sanitization, workspace storage isolation, pixel-count limits | Low |
| Knowledge Graph (Neo4j) | Cypher injection | Low | Critical | Parameterized Cypher + strict label/rel-type allowlists | Low |
| RAG & LLM Pipeline | Prompt injection in retrieved documents / OCR | High | High | `<EVIDENCE>` isolation, explicit untrusted-data system rules, citation validation against retrieved pool | Medium (inherent to LLMs) |
| WebSocket & Events | Cross-workspace eavesdropping / secret leak | Medium | High | Workspace-scoped `WorkspaceEventHub`, bounded queues, payload credential redaction, JWT WebSocket handshake (`1008` on reject) | Low |
| Security & Governance | Untracked auth/admin actions | Low | Medium | Immutable `audit_logs` table (migration `0012_audit_logs`) with secret redaction & Owner/Admin-only endpoint | Low |
| Production Secrets | Weak/default secret keys | Low | Critical | `validate_production_secret()` enforces >=32 char `JWT_SECRET_KEY` when `APP_ENV=production` | Low |

## 2. Deployment Sequence

1. Back up existing PostgreSQL database (`pg_dump`) and D: storage volumes.
2. Create `.env.prod` from `backend/.env.example` with strong unique secrets (`APP_ENV=production`, `DEBUG=false`, `JWT_SECRET_KEY>=32 chars`).
3. Validate database migrations against a disposable staging DB first.
4. Run `alembic upgrade head` (applies `0001` through `0012_audit_logs`).
5. Start services via `docker compose -f docker/docker-compose.prod.yml up -d`.
6. Verify `/api/v1/health/live`, `/api/v1/health/ready`, and `/api/v1/health/storage`.
7. Configure TLS certificates (e.g., Let's Encrypt) and enable HTTPS server block in `docker/nginx.prod.conf`.

## 3. Rollback Procedure

1. Stop traffic at the reverse proxy (`nginx`).
2. Restore the previous container image tag.
3. If required, roll back Alembic migration: `alembic downgrade -1` (never run on production without verified backup).
4. Restore PostgreSQL dump if schema/data rollback is needed.
5. Verify `/api/v1/health/ready`.

## 4. Backup & Recovery

| Store | Backup Method | Suggested Frequency |
| --- | --- | --- |
| PostgreSQL | `pg_dump -Fc` encrypted off-host | Daily |
| Uploads / Processed / Multimodal (`/data`) | Snapshot / rsync | Daily |
| Qdrant (`qdrantdata`) | Qdrant snapshots API | Daily |
| Neo4j (`neo4jdata`) | `neo4j-admin database dump` | Daily |
| Evaluation datasets & reports | Stored in PostgreSQL | Covered by PG backup |

## 5. Final 14-Phase Status Matrix

| Phase | Module | Implementation | Unit Tests / Build | Live Infra Verified |
| --- | --- | --- | --- | --- |
| 1 | Foundation & FastAPI Core | PASS | PASS | NOT VERIFIED (sandbox) |
| 2 | Frontend Foundation (Obsidian UI) | PASS | PASS | NOT VERIFIED (sandbox) |
| 3 | Storage Adapters (PG/Neo4j/Redis/Qdrant) | PASS | PASS | NOT VERIFIED (sandbox) |
| 4 | Data Ingestion Engine | PASS | PASS | NOT VERIFIED (sandbox) |
| 5 | Document Intelligence & Chunking | PASS | PASS | NOT VERIFIED (sandbox) |
| 6 | Distributed Processing (Celery + Redis) | PASS | PASS | NOT VERIFIED (sandbox) |
| 7 | Enterprise Knowledge Graph Engine | PASS | PASS | NOT VERIFIED (sandbox) |
| 8 | Semantic & Hybrid Search Engine | PASS | PASS | NOT VERIFIED (sandbox) |
| 9 | Advanced RAG & AI Reasoning | PASS | PASS | NOT VERIFIED (sandbox) |
| 10 | Multimodal Intelligence Engine | PASS (Tesseract OCR, faster-whisper D: cache, FFmpeg/FFprobe frame extraction, OpenAI/Ollama Vision adapters) | PASS | PASS (OCR + FFmpeg + FFprobe live verified; Whisper pkg verified) |
| 11 | Real-Time Intelligence Pipeline | PASS | PASS | NOT VERIFIED (sandbox) |
| 12 | AI Reliability & Evaluation Framework | PASS | PASS | NOT VERIFIED (sandbox) |
| 13 | Frontend Enterprise Experience | PASS (Auth pages, routing, opaque Topbar, live Model Management & Audit Log UI) | PASS | PASS (production Vite build + Vitest) |
| 14 | Security, Testing & Production Deployment | PASS (JWT enforcement on all routes + WS, RBAC, refresh rotation, logout revocation, `audit_logs`, `/api/v1/models/*`) | PASS | NOT VERIFIED (sandbox PostgreSQL unreachable) |
