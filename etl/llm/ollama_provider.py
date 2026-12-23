"""Local models through Ollama. No signal text leaves the machine.

num_ctx is fixed: sending a different value makes Ollama reload the model, which
is slow and was seen to crash the Gemma runner on an 8 GB GPU.
"""

from __future__ import annotations

import asyncio
import os

import httpx
from pydantic import BaseModel

from etl.llm.base import LLMProvider, LLMUnavailableError, strict_schema


class OllamaProvider(LLMProvider):
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        env = os.environ.get
        self.base_url = env("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        self.classifier_model = env("LLM_CLASSIFIER_MODEL", "qwen3:4b-instruct-2507-q4_K_M")
        self.verifier_model = env("LLM_VERIFIER_MODEL", "gemma4:26b-a4b-it-qat")
        self.embedding_model = env("EMBEDDING_MODEL", "bge-m3:latest")
        self.max_parallel = max(1, int(env("OLLAMA_MAX_PARALLEL", "2")))
        self._num_ctx = int(env("OLLAMA_NUM_CTX", "4096"))
        self._max_tokens = int(env("LLM_MAX_TOKENS", "512"))
        self._timeout = float(env("OLLAMA_TIMEOUT_SECONDS", "120"))
        self._retry_wait = 2.0
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> OllamaProvider:
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=httpx.Timeout(self._timeout, connect=5.0),
            transport=self._transport,
        )
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    async def complete_json(
        self, model: str, system: str, user: str, schema: type[BaseModel]
    ) -> str:
        data = await self._post(
            "/api/chat",
            {
                "model": model,
                "stream": False,
                "think": False,
                "format": strict_schema(schema),
                # The verifier is released quickly so the classifier can reclaim the GPU.
                "keep_alive": "30m" if model == self.classifier_model else "1m",
                "options": {
                    "temperature": 0,
                    "num_ctx": self._num_ctx,
                    "num_predict": self._max_tokens,
                },
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
        )
        return str(data["message"]["content"])

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed texts on the CPU, leaving the GPU to the classifier."""
        data = await self._post(
            "/api/embed",
            {
                "model": self.embedding_model,
                "input": texts,
                "keep_alive": "30m",
                "options": {"num_gpu": 0},
            },
        )
        return data["embeddings"]

    async def _post(self, path: str, body: dict) -> dict:
        """POST with one retry on server errors (Ollama restarts a crashed runner)."""
        if self._client is None:
            raise RuntimeError("OllamaProvider must be used inside 'async with'")
        for attempt in (1, 2):
            try:
                response = await self._client.post(path, json=body)
            except httpx.HTTPError as exc:
                raise LLMUnavailableError(f"Ollama unreachable: {type(exc).__name__}") from exc
            if response.status_code < 500:
                break
            if attempt == 1:
                await asyncio.sleep(self._retry_wait)
        if response.status_code >= 400:
            raise LLMUnavailableError(f"Ollama HTTP {response.status_code}: {response.text[:200]}")
        return response.json()
