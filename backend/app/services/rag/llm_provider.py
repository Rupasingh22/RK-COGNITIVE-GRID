import httpx

from app.core.config import Settings
from app.infrastructure.ai.interfaces import LLMProvider


class LLMProviderUnavailableError(Exception):
    """Raised when no usable LLM provider is configured or credentials are missing."""


class LLMGenerationError(Exception):
    """Raised when an active LLM provider fails, times out, or returns invalid output."""


class DisabledLLMProvider(LLMProvider):
    """Explicit disabled provider — never fabricates answers."""

    provider_name = "none"
    model_name = "none"

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        raise LLMProviderUnavailableError(
            "No LLM provider is configured. Set LLM_PROVIDER=openai (with OPENAI_API_KEY) "
            "or LLM_PROVIDER=ollama in backend/.env to enable answer generation."
        )


class OpenAILLMProvider(LLMProvider):
    """Optional OpenAI Chat Completions adapter using env credentials only."""

    provider_name = "openai"

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "gpt-4o-mini",
        temperature: float = 0.1,
        max_tokens: int = 1024,
        timeout_seconds: int = 30,
    ) -> None:
        if not (api_key or "").strip():
            raise LLMProviderUnavailableError("OPENAI_API_KEY is missing for LLM_PROVIDER=openai.")
        self._api_key = api_key.strip()
        self.model_name = model_name or "gpt-4o-mini"
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._timeout = timeout_seconds

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json={
                        "model": self.model_name,
                        "messages": messages,
                        "temperature": self._temperature,
                        "max_tokens": self._max_tokens,
                    },
                )
            if resp.status_code == 429:
                raise LLMGenerationError("LLM provider rate limit exceeded.")
            if resp.status_code >= 400:
                raise LLMGenerationError(f"OpenAI returned HTTP {resp.status_code}.")
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            if not isinstance(text, str) or not text.strip():
                raise LLMGenerationError("LLM provider returned empty content.")
            return text.strip()
        except (LLMGenerationError, LLMProviderUnavailableError):
            raise
        except httpx.TimeoutException as exc:
            raise LLMGenerationError("LLM request timed out.") from exc
        except Exception as exc:
            raise LLMGenerationError(f"LLM generation failed: {type(exc).__name__}") from exc


class OllamaLLMProvider(LLMProvider):
    """Optional local Ollama HTTP adapter."""

    provider_name = "ollama"

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434",
        model_name: str = "llama3.2",
        temperature: float = 0.1,
        max_tokens: int = 1024,
        timeout_seconds: int = 30,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self.model_name = model_name or "llama3.2"
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._timeout = timeout_seconds

    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        full_prompt = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    f"{self._base_url}/api/generate",
                    json={
                        "model": self.model_name,
                        "prompt": full_prompt,
                        "stream": False,
                        "options": {
                            "temperature": self._temperature,
                            "num_predict": self._max_tokens,
                        },
                    },
                )
            if resp.status_code >= 400:
                raise LLMGenerationError(f"Ollama returned HTTP {resp.status_code}.")
            text = resp.json().get("response", "")
            if not isinstance(text, str) or not text.strip():
                raise LLMGenerationError("Ollama returned empty content.")
            return text.strip()
        except LLMGenerationError:
            raise
        except httpx.TimeoutException as exc:
            raise LLMGenerationError("Ollama request timed out.") from exc
        except Exception as exc:
            raise LLMGenerationError(f"Ollama generation failed: {type(exc).__name__}") from exc


def build_llm_provider(settings: Settings) -> LLMProvider:
    key = (settings.llm_provider or "none").strip().lower()
    if key == "openai":
        return OpenAILLMProvider(
            api_key=settings.openai_api_key,
            model_name=settings.llm_model_name or "gpt-4o-mini",
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    if key == "ollama":
        return OllamaLLMProvider(
            base_url=settings.ollama_base_url,
            model_name=settings.llm_model_name or "llama3.2",
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    return DisabledLLMProvider()
