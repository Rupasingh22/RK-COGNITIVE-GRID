from abc import ABC, abstractmethod
import asyncio
import base64
import importlib.util
import io
import os
from pathlib import Path
import shutil
from typing import Any

import httpx

from app.core.config import Settings


class CapabilityUnavailableError(Exception):
    """Raised when an optional OCR, vision, transcription, or video tool is unavailable."""


def resolve_executable(name: str, configured_path: str = "") -> str | None:
    """Resolve a system binary via explicit config, PATH, or standard Windows install paths."""
    cleaned = (configured_path or "").strip()
    if cleaned and Path(cleaned).is_file():
        return str(Path(cleaned))

    found = shutil.which(name)
    if found:
        return found

    if os.name == "nt":
        local_appdata = os.environ.get("LOCALAPPDATA", "")
        exe = name if name.lower().endswith(".exe") else f"{name}.exe"
        candidates: list[Path] = []
        if name.lower().startswith("tesseract"):
            candidates.extend(
                [
                    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
                    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
                ]
            )
            if local_appdata:
                candidates.append(Path(local_appdata) / "Programs" / "Tesseract-OCR" / "tesseract.exe")
        elif name.lower().startswith(("ffmpeg", "ffprobe")):
            candidates.extend(
                [
                    Path(r"C:\ffmpeg\bin") / exe,
                    Path(r"C:\Program Files\ffmpeg\bin") / exe,
                ]
            )
            if local_appdata:
                candidates.append(Path(local_appdata) / "Microsoft" / "WinGet" / "Links" / exe)
                winget_pkgs = Path(local_appdata) / "Microsoft" / "WinGet" / "Packages"
                if winget_pkgs.is_dir():
                    for match in winget_pkgs.glob(f"Gyan.FFmpeg*/**/bin/{exe}"):
                        if match.is_file():
                            return str(match)
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
    return None


def _ensure_cache_dir(base_cache_path: str, subdir: str) -> Path:
    target = Path(base_cache_path) / subdir
    target.mkdir(parents=True, exist_ok=True)
    return target


class OCRProvider(ABC):
    provider_name: str = "none"
    provider_version: str = "0.0.0"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True only when the real OCR backend is usable."""

    @abstractmethod
    async def extract_text(self, image_bytes: bytes, *, language: str = "eng") -> dict[str, Any]:
        """Run OCR on image bytes and return {'text', 'confidence', 'language'}."""


class TesseractOCRProvider(OCRProvider):
    provider_name = "tesseract"
    provider_version = "local"

    def __init__(self, *, tesseract_cmd: str = "") -> None:
        self._tesseract_cmd = resolve_executable("tesseract", tesseract_cmd)

    def is_available(self) -> bool:
        return bool(
            self._tesseract_cmd
            and importlib.util.find_spec("pytesseract")
            and importlib.util.find_spec("PIL")
        )

    def _run_ocr_sync(self, image_bytes: bytes, language: str) -> dict[str, Any]:
        from PIL import Image
        import pytesseract

        if self._tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = self._tesseract_cmd

        img = Image.open(io.BytesIO(image_bytes))
        text = pytesseract.image_to_string(img, lang=language) or ""
        avg_confidence: float | None = None
        try:
            data = pytesseract.image_to_data(
                img, lang=language, output_type=pytesseract.Output.DICT
            )
            confs = [
                float(c)
                for c, w in zip(data.get("conf", []), data.get("text", []))
                if str(w).strip() and str(c) not in {"-1", ""}
            ]
            if confs:
                avg_confidence = round(sum(confs) / len(confs) / 100.0, 4)
        except Exception:
            avg_confidence = None

        return {
            "text": text.strip(),
            "confidence": avg_confidence,
            "language": language,
        }

    async def extract_text(self, image_bytes: bytes, *, language: str = "eng") -> dict[str, Any]:
        if not self.is_available():
            raise CapabilityUnavailableError(
                "Tesseract OCR (tesseract binary, pytesseract, Pillow) is not installed."
            )
        return await asyncio.to_thread(self._run_ocr_sync, image_bytes, language)


class DisabledOCRProvider(OCRProvider):
    provider_name = "none"
    provider_version = "0.0.0"

    def is_available(self) -> bool:
        return False

    async def extract_text(self, image_bytes: bytes, *, language: str = "eng") -> dict[str, Any]:
        raise CapabilityUnavailableError(
            "OCR provider is unavailable. Install Tesseract OCR (tesseract + pytesseract + Pillow) to enable OCR."
        )


class VisionProvider(ABC):
    provider_name: str = "none"
    provider_version: str = "0.0.0"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True only when a vision model provider is configured."""

    @abstractmethod
    async def describe_image(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        prompt: str = "Describe this image accurately, noting any text, charts, or entities.",
    ) -> dict[str, Any]:
        """Return {'description', 'model', 'provider'} from a real vision model."""


class OpenAIVisionProvider(VisionProvider):
    provider_name = "openai"
    provider_version = "api"

    def __init__(self, *, api_key: str, model_name: str, timeout_seconds: int = 45) -> None:
        self._api_key = (api_key or "").strip()
        self._model_name = (model_name or "").strip()
        self._timeout = timeout_seconds

    def is_available(self) -> bool:
        return bool(self._api_key and self._model_name)

    async def describe_image(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        prompt: str = "Describe this image accurately, noting any text, charts, or entities.",
    ) -> dict[str, Any]:
        if not self.is_available():
            raise CapabilityUnavailableError(
                "OpenAI vision provider requires OPENAI_API_KEY and VISION_MODEL_NAME."
            )
        b64 = base64.b64encode(image_bytes).decode("ascii")
        payload = {
            "model": self._model_name,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{mime_type};base64,{b64}"},
                        },
                    ],
                }
            ],
            "max_tokens": 512,
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json=payload,
            )
        if resp.status_code >= 400:
            raise CapabilityUnavailableError(f"OpenAI vision request failed with HTTP {resp.status_code}.")
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return {
            "description": str(text).strip(),
            "model": self._model_name,
            "provider": self.provider_name,
        }


class OllamaVisionProvider(VisionProvider):
    provider_name = "ollama"
    provider_version = "local"

    def __init__(self, *, base_url: str, model_name: str, timeout_seconds: int = 45) -> None:
        self._base_url = (base_url or "http://127.0.0.1:11434").rstrip("/")
        self._model_name = (model_name or "").strip()
        self._timeout = timeout_seconds

    def is_available(self) -> bool:
        return bool(self._base_url and self._model_name)

    async def describe_image(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        prompt: str = "Describe this image accurately, noting any text, charts, or entities.",
    ) -> dict[str, Any]:
        if not self.is_available():
            raise CapabilityUnavailableError(
                "Ollama vision provider requires OLLAMA_BASE_URL and VISION_MODEL_NAME."
            )
        b64 = base64.b64encode(image_bytes).decode("ascii")
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._base_url}/api/generate",
                json={
                    "model": self._model_name,
                    "prompt": prompt,
                    "images": [b64],
                    "stream": False,
                },
            )
        if resp.status_code >= 400:
            raise CapabilityUnavailableError(f"Ollama vision request failed with HTTP {resp.status_code}.")
        data = resp.json()
        return {
            "description": str(data.get("response", "")).strip(),
            "model": self._model_name,
            "provider": self.provider_name,
        }


class DisabledVisionProvider(VisionProvider):
    provider_name = "none"
    provider_version = "0.0.0"

    def is_available(self) -> bool:
        return False

    async def describe_image(
        self,
        image_bytes: bytes,
        *,
        mime_type: str = "image/png",
        prompt: str = "Describe this image.",
    ) -> dict[str, Any]:
        raise CapabilityUnavailableError(
            "Vision provider is disabled. Configure VISION_PROVIDER=ollama or VISION_PROVIDER=openai "
            "with VISION_MODEL_NAME (and OPENAI_API_KEY for OpenAI) to enable image descriptions."
        )


class TranscriptionProvider(ABC):
    provider_name: str = "none"
    provider_version: str = "0.0.0"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True only when an audio transcription backend is usable."""

    @abstractmethod
    async def transcribe(self, file_path: str) -> dict[str, Any]:
        """Return {'text', 'segments', 'language', 'duration_ms'} from real audio transcription."""


_whisper_model_cache: dict[tuple[str, str, str, str], Any] = {}


class FasterWhisperTranscriptionProvider(TranscriptionProvider):
    provider_name = "faster_whisper"
    provider_version = "local"

    def __init__(
        self,
        *,
        model_name: str = "base",
        device: str = "cpu",
        compute_type: str = "int8",
        cache_dir: str = r"D:\new-project\RK-COGNITIVE-GRID\storage\models",
    ) -> None:
        self._model_name = (model_name or "base").strip()
        self._device = (device or "cpu").strip()
        self._compute_type = (compute_type or "int8").strip()
        self._cache_dir = cache_dir

    def is_available(self) -> bool:
        return bool(importlib.util.find_spec("faster_whisper"))

    def _get_model(self):
        download_root = str(_ensure_cache_dir(self._cache_dir, "whisper"))
        key = (self._model_name, self._device, self._compute_type, download_root)
        if key not in _whisper_model_cache:
            from faster_whisper import WhisperModel

            _whisper_model_cache[key] = WhisperModel(
                self._model_name,
                device=self._device,
                compute_type=self._compute_type,
                download_root=download_root,
            )
        return _whisper_model_cache[key]

    @staticmethod
    def _decode_audio_compat(file_path: str, sampling_rate: int = 16000):
        """Decode audio to 16kHz mono float32 numpy array without removed PyAV kwargs."""
        import gc

        import av
        import numpy as np

        resampler = av.audio.resampler.AudioResampler(
            format="s16",
            layout="mono",
            rate=sampling_rate,
        )
        raw_buffer = io.BytesIO()
        dtype = None
        with av.open(file_path, mode="r") as container:
            for frame in container.decode(audio=0):
                for resampled in resampler.resample(frame):
                    array = resampled.to_ndarray()
                    dtype = array.dtype
                    raw_buffer.write(array)
            for resampled in resampler.resample(None):
                array = resampled.to_ndarray()
                dtype = array.dtype
                raw_buffer.write(array)
        del resampler
        gc.collect()
        if dtype is None:
            return np.zeros(0, dtype=np.float32)
        return np.frombuffer(raw_buffer.getbuffer(), dtype=dtype).astype(np.float32) / 32768.0

    def _transcribe_sync(self, file_path: str) -> dict[str, Any]:
        model = self._get_model()
        try:
            segments_iter, info = model.transcribe(file_path, beam_size=5)
        except TypeError as exc:
            if "metadata_errors" not in str(exc):
                raise
            # PyAV 19+ removed metadata_errors kwarg still passed by faster-whisper 1.2.x.
            audio = self._decode_audio_compat(file_path)
            segments_iter, info = model.transcribe(audio, beam_size=5)
        segments: list[dict[str, Any]] = []
        texts: list[str] = []
        for seg in segments_iter:
            cleaned = (seg.text or "").strip()
            if cleaned:
                texts.append(cleaned)
            segments.append(
                {
                    "text": cleaned,
                    "start_ms": int(float(seg.start) * 1000),
                    "end_ms": int(float(seg.end) * 1000),
                }
            )
        duration_ms = int(float(getattr(info, "duration", 0.0) or 0.0) * 1000)
        return {
            "text": " ".join(texts).strip(),
            "segments": segments,
            "language": getattr(info, "language", None),
            "duration_ms": duration_ms,
        }

    async def transcribe(self, file_path: str) -> dict[str, Any]:
        if not self.is_available():
            raise CapabilityUnavailableError(
                "faster-whisper is not installed in the backend environment."
            )
        return await asyncio.to_thread(self._transcribe_sync, file_path)


class DisabledTranscriptionProvider(TranscriptionProvider):
    provider_name = "none"
    provider_version = "0.0.0"

    def is_available(self) -> bool:
        return False

    async def transcribe(self, file_path: str) -> dict[str, Any]:
        raise CapabilityUnavailableError(
            "Audio transcription provider is unavailable. Install faster-whisper to enable speech-to-text."
        )


def detect_multimodal_capabilities(settings: Settings) -> dict[str, Any]:
    """Return honest live capability report for all optional multimodal backends."""
    tesseract_path = resolve_executable("tesseract", settings.tesseract_cmd)
    has_tesseract = bool(
        tesseract_path
        and importlib.util.find_spec("pytesseract")
        and importlib.util.find_spec("PIL")
    )
    ffmpeg_path = resolve_executable("ffmpeg", settings.ffmpeg_cmd)
    ffprobe_path = resolve_executable("ffprobe", settings.ffprobe_cmd)
    has_faster_whisper = bool(importlib.util.find_spec("faster_whisper"))
    has_pil = bool(importlib.util.find_spec("PIL"))

    vp = (settings.vision_provider or "none").strip().lower()
    vision_model = (settings.vision_model_name or "").strip()
    if vp == "openai":
        has_vision = bool(settings.openai_api_key.strip() and vision_model)
        vision_reason = (
            None if has_vision else "Set OPENAI_API_KEY and VISION_MODEL_NAME in backend/.env."
        )
    elif vp == "ollama":
        has_vision = bool(settings.ollama_base_url.strip() and vision_model)
        vision_reason = None if has_vision else "Set VISION_MODEL_NAME (e.g. llava) in backend/.env."
    else:
        has_vision = False
        vision_reason = "Set VISION_PROVIDER=openai or VISION_PROVIDER=ollama and VISION_MODEL_NAME."

    return {
        "image_metadata": True,
        "audio_wav_metadata": True,
        "video_container_metadata": True,
        "table_extraction_office": bool(
            importlib.util.find_spec("openpyxl") and importlib.util.find_spec("docx")
        ),
        "pillow_available": has_pil,
        "ocr_available": has_tesseract,
        "ocr_provider": "tesseract" if has_tesseract else "none",
        "tesseract_path": tesseract_path,
        "vision_available": has_vision,
        "vision_provider": vp if has_vision else "none",
        "vision_model_name": vision_model or None,
        "vision_reason": vision_reason,
        "transcription_available": has_faster_whisper,
        "transcription_provider": "faster_whisper" if has_faster_whisper else "none",
        "transcription_model_name": settings.transcription_model_name,
        "ffmpeg_available": bool(ffmpeg_path),
        "ffmpeg_path": ffmpeg_path,
        "ffprobe_available": bool(ffprobe_path),
        "ffprobe_path": ffprobe_path,
        "models_cache_path": settings.ai_models_cache_path,
    }


def get_ocr_provider(settings: Settings) -> OCRProvider:
    if settings.ocr_provider.lower() in {"auto", "tesseract"}:
        tess = TesseractOCRProvider(tesseract_cmd=settings.tesseract_cmd)
        if tess.is_available():
            return tess
    return DisabledOCRProvider()


def get_vision_provider(settings: Settings) -> VisionProvider:
    vp = (settings.vision_provider or "none").strip().lower()
    if vp == "openai":
        provider = OpenAIVisionProvider(
            api_key=settings.openai_api_key,
            model_name=settings.vision_model_name,
            timeout_seconds=settings.vision_timeout_seconds,
        )
        if provider.is_available():
            return provider
    elif vp == "ollama":
        provider = OllamaVisionProvider(
            base_url=settings.ollama_base_url,
            model_name=settings.vision_model_name,
            timeout_seconds=settings.vision_timeout_seconds,
        )
        if provider.is_available():
            return provider
    return DisabledVisionProvider()


def get_transcription_provider(settings: Settings) -> TranscriptionProvider:
    tp = (settings.transcription_provider or "auto").strip().lower()
    if tp in {"auto", "faster_whisper", "whisper"}:
        provider = FasterWhisperTranscriptionProvider(
            model_name=settings.transcription_model_name,
            device=settings.transcription_device,
            compute_type=settings.transcription_compute_type,
            cache_dir=settings.ai_models_cache_path,
        )
        if provider.is_available():
            return provider
    return DisabledTranscriptionProvider()
