# RK-COGNITIVE-GRID

Enterprise Intelligence & Knowledge Discovery Platform — **14-Phase Roadmap Complete**.

## Architecture

- **`backend/`**: Modular FastAPI backend (`core`, `api/v1`, `schemas`, `services`, `repositories`, `infrastructure/{database,tasks,ai}`).
  - JWT authentication, rotating refresh tokens, RBAC (`owner`, `admin`, `editor`, `analyst`, `viewer`), workspace membership isolation, WebSocket JWT handshake, and immutable `audit_logs`.
  - Real multimodal integrations: **Tesseract OCR 5.4**, **`faster-whisper`** audio transcription (D:-drive model cache), **FFmpeg / FFprobe** video metadata & frame extraction, and configurable **Vision** (`ollama` / `openai`) adapters.
  - **Model Management API** (`/api/v1/models/status`, `/api/v1/models/ollama`) inspecting live local Ollama models (`qwen2.5:1.5b`, `moondream:latest`) and active bindings.
- **`frontend/`**: React 19 + TypeScript + Vite + Tailwind CSS v3 enterprise dark obsidian/navy UI with `react-router-dom`, `AuthContext`, `ProtectedRoute`, Login/Register/Profile/Account Settings pages, opaque account menu, live Model Management panel, and Security Audit Log view.
- **`docker/`**: Local (`docker-compose.yml`) and production (`docker-compose.prod.yml`, `nginx.prod.conf`) blueprints.
- **`docs/`**: Threat model, deployment sequence, rollback guide, and 14-phase completion matrix in [SECURITY_AND_DEPLOYMENT.md](docs/SECURITY_AND_DEPLOYMENT.md).

## Hardware & Storage Policy

- Target local profile: **Intel i3-1115G4, 8 GB RAM (CPU-only lightweight)**.
- Recommended local Ollama models: `qwen2.5:1.5b` (RAG LLM) and `moondream:latest` (Vision).
- Virtual environment (`backend/.venv`), `node_modules` (`frontend/node_modules`), uploads, processed artifacts, extracted video frames, and AI model caches (`D:\new-project\RK-COGNITIVE-GRID\storage\models`) reside on `D:`.

## Quick Start

### Backend
```powershell
cd D:\new-project\RK-COGNITIVE-GRID\backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
```
Health check: `http://127.0.0.1:8000/api/v1/health`

### Optional Local Ollama Env Settings (`backend/.env`)
```env
LLM_PROVIDER=ollama
LLM_MODEL_NAME=qwen2.5:1.5b
VISION_PROVIDER=ollama
VISION_MODEL_NAME=moondream:latest
OLLAMA_BASE_URL=http://127.0.0.1:11434
```

### Frontend
```powershell
cd D:\new-project\RK-COGNITIVE-GRID\frontend
npm run dev
```
App URL: `http://localhost:5173`

### Verification
```powershell
# Backend tests
cd D:\new-project\RK-COGNITIVE-GRID\backend
.\.venv\Scripts\pytest.exe -q

# Frontend checks
cd D:\new-project\RK-COGNITIVE-GRID\frontend
npm run build
npx vitest run
```
