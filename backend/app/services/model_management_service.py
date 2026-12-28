from pathlib import Path
from typing import Any

import httpx

from app.core.config import Settings
from app.services.multimodal.providers import detect_multimodal_capabilities


class ModelManagementService:
    """Live local/configured AI model registry and Ollama runtime discovery."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def fetch_ollama_models(self) -> dict[str, Any]:
        base_url = (self._settings.ollama_base_url or "http://127.0.0.1:11434").rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(f"{base_url}/api/tags")
            if resp.status_code != 200:
                return {
                    "reachable": False,
                    "base_url": base_url,
                    "models": [],
                    "error": f"Ollama returned HTTP {resp.status_code}",
                }
            payload = resp.json()
            models = [
                {
                    "name": str(m.get("name", "")),
                    "size_bytes": int(m.get("size", 0) or 0),
                    "modified_at": m.get("modified_at"),
                }
                for m in payload.get("models", [])
                if isinstance(m, dict) and m.get("name")
            ]
            return {
                "reachable": True,
                "base_url": base_url,
                "models": models,
                "error": None,
            }
        except Exception as exc:
            return {
                "reachable": False,
                "base_url": base_url,
                "models": [],
                "error": type(exc).__name__,
            }

    async def get_status(self) -> dict[str, Any]:
        ollama = await self.fetch_ollama_models()
        installed_names = {m["name"] for m in ollama["models"]}
        mm_caps = detect_multimodal_capabilities(self._settings)
        cache_dir = Path(self._settings.ai_models_cache_path)

        recommended_llm = "qwen2.5:1.5b"
        recommended_vision = "moondream:latest"

        return {
            "hardware_profile": "cpu-lightweight",
            "models_cache_path": str(cache_dir),
            "models_cache_exists": cache_dir.exists(),
            "ollama": ollama,
            "recommended_local_models": {
                "llm": {
                    "name": recommended_llm,
                    "installed": recommended_llm in installed_names,
                },
                "vision": {
                    "name": recommended_vision,
                    "installed": recommended_vision in installed_names,
                },
            },
            "active_bindings": {
                "rag_llm": {
                    "provider": self._settings.llm_provider,
                    "model": self._settings.llm_model_name or None,
                    "configured": bool(
                        (self._settings.llm_provider == "ollama" and self._settings.llm_model_name)
                        or (
                            self._settings.llm_provider == "openai"
                            and self._settings.openai_api_key
                        )
                    ),
                },
                "vision": {
                    "provider": mm_caps["vision_provider"],
                    "model": mm_caps["vision_model_name"],
                    "available": mm_caps["vision_available"],
                    "reason": mm_caps["vision_reason"],
                },
                "embedding": {
                    "provider": self._settings.embedding_provider,
                    "model": self._settings.embedding_model_name,
                    "dimensions": self._settings.embedding_dimensions,
                },
                "transcription": {
                    "provider": mm_caps["transcription_provider"],
                    "model": mm_caps["transcription_model_name"],
                    "available": mm_caps["transcription_available"],
                },
                "ocr": {
                    "provider": mm_caps["ocr_provider"],
                    "available": mm_caps["ocr_available"],
                },
                "video": {
                    "ffmpeg_available": mm_caps["ffmpeg_available"],
                    "ffprobe_available": mm_caps["ffprobe_available"],
                },
            },
        }
