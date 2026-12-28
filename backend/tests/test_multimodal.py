import io
import struct
import wave

import pytest

from app.core.config import Settings
from app.services.multimodal.media_detector import detect_and_validate_media
from app.services.multimodal.metadata_extractor import (
    extract_audio_metadata,
    extract_image_metadata,
    extract_video_metadata,
)
from app.services.multimodal.models import MediaType
from app.services.multimodal.providers import (
    CapabilityUnavailableError,
    DisabledOCRProvider,
    DisabledTranscriptionProvider,
    DisabledVisionProvider,
    detect_multimodal_capabilities,
)
from app.services.multimodal.table_extractor import extract_tables_from_csv


def _fake_png(width: int = 320, height: int = 240) -> bytes:
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + ihdr_data + b"\x00\x00\x00\x00"


def _fake_wav(sample_rate: int = 16000, channels: int = 1, frames: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * frames * channels)
    return buf.getvalue()


def test_media_detection_and_mismatch_rejection() -> None:
    png = _fake_png()
    det = detect_and_validate_media("photo.png", png)
    assert det.is_valid is True
    assert det.media_type == MediaType.IMAGE
    assert det.detected_format == "png"

    # Mismatch: PNG bytes disguised as .jpg or .mp4
    bad_img = detect_and_validate_media("spoof.jpg", png)
    assert bad_img.is_valid is False
    bad_vid = detect_and_validate_media("spoof.mp4", png)
    assert bad_vid.is_valid is False

    # Valid WAV
    wav_bytes = _fake_wav()
    det_wav = detect_and_validate_media("meeting.wav", wav_bytes)
    assert det_wav.is_valid is True
    assert det_wav.media_type == MediaType.AUDIO

    # Unsupported extension
    unsup = detect_and_validate_media("malware.exe", b"MZ\x90\x00")
    assert unsup.is_valid is False


def test_image_audio_video_metadata_extraction() -> None:
    png = _fake_png(width=640, height=480)
    im = extract_image_metadata(png)
    assert im["format"] == "png"
    assert im["width"] == 640
    assert im["height"] == 480
    assert im["decompression_bomb_risk"] is False

    huge_png = _fake_png(width=10000, height=10000)
    assert extract_image_metadata(huge_png, max_pixels=40_000_000)["decompression_bomb_risk"] is True

    wav_bytes = _fake_wav(sample_rate=16000, channels=2, frames=16000)
    am = extract_audio_metadata(wav_bytes, "wav")
    assert am["channels"] == 2
    assert am["sample_rate_hz"] == 16000
    assert am["duration_ms"] == 1000

    mp4_header = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00"
    vm = extract_video_metadata(mp4_header, "mp4")
    assert vm["format"] == "mp4"
    assert vm["container_brand"] == "isom"


def test_csv_table_extraction() -> None:
    data = b"Name,Score\nAlice,95\nBob,88\n"
    tables = extract_tables_from_csv(data)
    assert len(tables) == 1
    assert tables[0]["headers"] == ["Name", "Score"]
    assert tables[0]["row_count"] == 2


@pytest.mark.asyncio
async def test_disabled_providers_never_fabricate() -> None:
    with pytest.raises(CapabilityUnavailableError):
        await DisabledOCRProvider().extract_text(b"fake")
    with pytest.raises(CapabilityUnavailableError):
        await DisabledVisionProvider().describe_image(b"fake")
    with pytest.raises(CapabilityUnavailableError):
        await DisabledTranscriptionProvider().transcribe("fake.wav")


def test_capabilities_report_keys() -> None:
    caps = detect_multimodal_capabilities(Settings())
    assert caps["image_metadata"] is True
    assert caps["audio_wav_metadata"] is True
    assert "ocr_available" in caps
    assert "ffmpeg_available" in caps
    assert "ffprobe_available" in caps
    assert "transcription_available" in caps
    assert "vision_reason" in caps
    assert "models_cache_path" in caps


def test_vision_provider_requires_model_and_credentials() -> None:
    from app.services.multimodal.providers import (
        OllamaVisionProvider,
        OpenAIVisionProvider,
        get_vision_provider,
    )

    assert OpenAIVisionProvider(api_key="", model_name="gpt-4o-mini").is_available() is False
    assert OpenAIVisionProvider(api_key="test-key", model_name="").is_available() is False
    assert OpenAIVisionProvider(api_key="test-key", model_name="gpt-4o-mini").is_available() is True
    assert OllamaVisionProvider(base_url="http://127.0.0.1:11434", model_name="").is_available() is False
    assert OllamaVisionProvider(base_url="http://127.0.0.1:11434", model_name="llava").is_available() is True

    default_provider = get_vision_provider(Settings(vision_provider="none"))
    assert default_provider.is_available() is False
    assert default_provider.provider_name == "none"


def test_transcription_provider_uses_d_drive_cache_and_is_available() -> None:
    from app.services.multimodal.providers import get_transcription_provider

    s = Settings(transcription_provider="auto")
    provider = get_transcription_provider(s)
    assert provider.provider_name == "faster_whisper"
    assert provider.is_available() is True
    assert "storage" in s.ai_models_cache_path.lower()


def test_multimodal_routes_and_celery_task_registered() -> None:
    import app.infrastructure.tasks.tasks  # noqa: F401
    from app.infrastructure.tasks.celery_app import TASK_ROUTES, celery_app
    from app.main import app

    paths = set(app.openapi()["paths"].keys())
    expected = {
        "/api/v1/multimodal/capabilities",
        "/api/v1/multimodal/providers",
        "/api/v1/multimodal/config",
        "/api/v1/multimodal/documents/{document_id}/process",
        "/api/v1/multimodal/documents/{document_id}/reprocess",
        "/api/v1/multimodal/documents/{document_id}/status",
        "/api/v1/multimodal/documents/{document_id}/content",
        "/api/v1/multimodal/documents/{document_id}/assets",
        "/api/v1/multimodal/documents/{document_id}/segments",
        "/api/v1/multimodal/documents/{document_id}/transcript",
        "/api/v1/multimodal/documents/{document_id}/tables",
        "/api/v1/multimodal/documents/{document_id}/frames",
        "/api/v1/multimodal/jobs",
        "/api/v1/multimodal/jobs/{job_id}",
        "/api/v1/multimodal/jobs/{job_id}/retry",
        "/api/v1/multimodal/jobs/{job_id}/cancel",
        "/api/v1/multimodal/analytics",
    }
    missing = expected - paths
    assert not missing, f"Missing multimodal routes: {missing}"
    assert "rk_grid.tasks.process_multimodal_document" in TASK_ROUTES
    assert "rk_grid.tasks.process_multimodal_document" in celery_app.tasks
